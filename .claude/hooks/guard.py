#!/usr/bin/env python3
"""A guard that Claude Code runs before a tool call (PreToolUse hook).

It refuses two kinds of action:

1. Reading, printing or overwriting the `.env` file or the API key. No override.
2. A short list of commands that destroy work or publish it. Each can be run on
   purpose by prefixing the command with `GUARD_ACK=1`.

A bug in this guard must never block work: on any error it stays silent and the
tool call goes ahead. It is a seat belt, not a security boundary. A script that
opens `.env` itself is not seen.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import sys
from dataclasses import dataclass
from itertools import pairwise
from pathlib import PurePosixPath

ACK = "GUARD_ACK=1"
KEY = "OPENROUTER_API_KEY"

FILE_TOOLS = {"Read", "Edit", "Write", "NotebookEdit"}
# Commands that may name `.env` because they do not show what is in it.
MAY_NAME_ENV_FILE = {
    ".",
    "source",
    "test",
    "[",
    "ls",
    "chmod",
    "stat",
    "touch",
    "git",
    "gitleaks",
    "docker",
    "docker-compose",
}
# Words that run another command; the guard looks at the command they run.
WRAPPERS = {"sudo", "command", "exec", "time", "nohup", "rtk", "proxy"}
TEMP_ROOTS = ("/tmp", "/private/tmp", "/var/folders", "/private/var/folders")

ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
OPERATOR = re.compile(r"^[;&|()]+$")
HEREDOC = re.compile(r"(?<!<)<<(?!<)-?\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1")


@dataclass(frozen=True)
class Decision:
    rule: str
    reason: str
    can_acknowledge: bool = True


def is_env_file(token: str) -> bool:
    name = PurePosixPath(token).name
    return name == ".env" or (name.startswith(".env.") and name != ".env.example")


def strip_heredocs(command: str) -> str:
    """Drop the body of each here-document: it is text, not commands."""
    kept: list[str] = []
    waiting: list[str] = []
    for line in command.split("\n"):
        if waiting:
            if line.strip() == waiting[0]:
                waiting.pop(0)
            continue
        kept.append(line)
        waiting.extend(match.group(2) for match in HEREDOC.finditer(line))
    return "\n".join(kept)


def segments(command: str) -> list[list[str]]:
    """Split a command line into simple commands, each a list of words."""
    lexer = shlex.shlex(
        strip_heredocs(command).replace("\n", " ; "), posix=True, punctuation_chars=True
    )
    lexer.whitespace_split = True
    lexer.commenters = ""
    result: list[list[str]] = [[]]
    for token in lexer:
        if OPERATOR.match(token):
            result.append([])
        else:
            result[-1].append(token)
    return [words for words in result if words]


def split_segment(words: list[str]) -> tuple[bool, str, list[str]]:
    """Return (acknowledged, command word, arguments), past assignments and wrappers."""
    acknowledged = False
    rest = list(words)
    while rest:
        word = rest[0]
        if ASSIGNMENT.match(word):
            acknowledged = acknowledged or word == ACK
            rest.pop(0)
        elif word in WRAPPERS:
            rest.pop(0)
        elif (
            word == "env"
            and len(rest) > 1
            and any(not w.startswith("-") and not ASSIGNMENT.match(w) for w in rest[1:])
        ):
            rest.pop(0)
            while rest and (rest[0].startswith("-") or ASSIGNMENT.match(rest[0])):
                rest.pop(0)
        else:
            break
    if not rest:
        return acknowledged, "", []
    return acknowledged, PurePosixPath(rest[0]).name if "/" in rest[0] else rest[0], rest[1:]


def short_flags(args: list[str]) -> str:
    """The letters of every short option cluster, such as `-rf`."""
    return "".join(a[1:] for a in args if a.startswith("-") and not a.startswith("--"))


def git_subcommand(args: list[str]) -> tuple[str, list[str]]:
    rest = list(args)
    while rest:
        word = rest.pop(0)
        if word in ("-C", "-c"):
            if rest:
                rest.pop(0)
        elif not word.startswith("-"):
            return word, rest
    return "", []


def inside(path: str, root: str) -> bool:
    return path.startswith(root.rstrip("/") + "/")


def rm_is_dangerous(args: list[str], cwd: str, project: str) -> bool:
    if "--recursive" not in args and not set(short_flags(args)) & {"r", "R"}:
        return False
    targets = [a for a in args if not a.startswith("-")]
    for target in targets:
        if "$" in target or "`" in target or target.startswith("~"):
            return True
        path = os.path.normpath(os.path.join(cwd, target))
        if any(char in target for char in "*?["):
            path = os.path.dirname(path)
            if path == project:
                return True
        if path == project or path == os.path.join(project, ".git"):
            return True
        if not inside(path, project) and not any(inside(path, root) for root in TEMP_ROOTS):
            return True
    return not targets


def check_segment(cmd: str, args: list[str], cwd: str, project: str) -> Decision | None:
    if cmd == "git":
        sub, rest = git_subcommand(args)
        if sub == "push":
            return Decision(
                "git-push",
                "Pushing publishes the work, and that is the author's step. Commit locally and tell the author.",
            )
        if (sub == "reset" and "--hard" in rest) or (
            sub == "clean" and ("f" in short_flags(rest) or "--force" in rest)
        ):
            return Decision(
                "git-discard",
                "This throws away work that is not committed. Use `git stash`, or `git reset --soft`, or look at `git status` first.",
            )
        if sub == "commit" and ("--no-verify" in rest or "n" in short_flags(rest)):
            return Decision(
                "git-no-verify",
                "Every commit passes the checks. Fix what the hook reports instead of skipping it.",
            )
    if cmd == "rm" and rm_is_dangerous(args, cwd, project):
        return Decision(
            "rm-recursive",
            "A recursive delete outside the project, of the project itself, or of a path that is not expanded. Name one folder inside the project.",
        )
    if cmd in ("docker", "docker-compose"):
        compose = cmd == "docker-compose" or "compose" in args
        if compose and "down" in args and ("-v" in args or "--volumes" in args):
            return Decision(
                "compose-volumes",
                "`down -v` deletes the database volume. Use `docker compose down`, which keeps the data.",
            )
        if args[:2] in (["volume", "rm"], ["volume", "prune"], ["system", "prune"]):
            return Decision(
                "compose-volumes",
                "This deletes Docker volumes, which may belong to other projects. Remove one named volume by hand.",
            )
    if cmd in ("pkill", "killall"):
        return Decision(
            "kill-pattern",
            "Killing by name can stop other programs. Kill by port or by id: `lsof -ti :8000 | xargs kill`.",
        )
    if cmd == "find" and (
        "-delete" in args
        or any(
            a in ("-exec", "-execdir") and PurePosixPath(b).name == "rm" for a, b in pairwise(args)
        )
    ):
        return Decision(
            "find-delete",
            "Run the same `find` with `-print` first, read the list, then delete those paths by name.",
        )
    return None


def check_key(cmd: str, args: list[str], mentions_key: bool) -> Decision | None:
    never = "The API key is never printed. Load it without showing it: `set -a; . ./.env; set +a`."
    if cmd in ("echo", "printf") and any(f"${KEY}" in a or f"${{{KEY}" in a for a in args):
        return Decision("key-print", never, can_acknowledge=False)
    if cmd == "printenv" and (KEY in args or (not args and mentions_key)):
        return Decision("key-print", never, can_acknowledge=False)
    if not mentions_key:
        return None
    if cmd == "env" and all(a.startswith("-") or ASSIGNMENT.match(a) for a in args):
        return Decision("key-print", never, can_acknowledge=False)
    if cmd == "set" and (any(a.startswith("-") and "x" in a for a in args) or "xtrace" in args):
        return Decision(
            "key-print",
            "Tracing prints each command with the key filled in. " + never,
            can_acknowledge=False,
        )
    if cmd in ("bash", "sh", "zsh") and "x" in short_flags(args):
        return Decision(
            "key-print",
            "Tracing prints each command with the key filled in. " + never,
            can_acknowledge=False,
        )
    if cmd == "curl" and (
        "v" in short_flags(args)
        or any(a in ("--verbose", "--trace", "--trace-ascii") for a in args)
    ):
        return Decision(
            "key-print",
            "A verbose request prints the Authorization header. Use `curl -s`.",
            can_acknowledge=False,
        )
    return None


def decide_bash(command: str, cwd: str, project: str) -> Decision | None:
    try:
        parsed = [split_segment(words) for words in segments(command)]
    except ValueError:
        return None
    mentions_key = any(is_env_file(w) or KEY in w for _, cmd, args in parsed for w in [cmd, *args])
    for _, cmd, args in parsed:
        if cmd not in MAY_NAME_ENV_FILE and any(is_env_file(a) for a in args):
            return Decision(
                "env-file",
                "The key lives in `.env`, which is never read, printed, copied or overwritten. The variable names are in `.env.example`.",
                can_acknowledge=False,
            )
        found = check_key(cmd, args, mentions_key)
        if found:
            return found
    for acknowledged, cmd, args in parsed:
        if not acknowledged:
            found = check_segment(cmd, args, cwd, project)
            if found:
                return found
    return None


def decide(payload: dict, project: str) -> Decision | None:
    tool = payload.get("tool_name", "")
    tool_input = payload.get("tool_input") or {}
    if tool in FILE_TOOLS:
        path = str(tool_input.get("file_path") or tool_input.get("notebook_path") or "")
        if path and is_env_file(path):
            return Decision(
                "env-file",
                "The key lives in `.env`, which is never read or written by the assistant. The variable names are in `.env.example`.",
                can_acknowledge=False,
            )
        return None
    if tool == "Bash":
        command = str(tool_input.get("command") or "")
        return decide_bash(command, str(payload.get("cwd") or project), project)
    return None


def main() -> None:
    try:
        payload = json.loads(sys.stdin.read())
        project = os.environ.get("CLAUDE_PROJECT_DIR") or str(payload.get("cwd") or os.getcwd())
        decision = decide(payload, project)
    except Exception:  # a bug in the guard never blocks work
        return
    if decision is None:
        return
    reason = f"[guard: {decision.rule}] {decision.reason}"
    if decision.can_acknowledge:
        reason += f" To run it on purpose, prefix the command with {ACK}."
    json.dump(
        {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": reason,
            }
        },
        sys.stdout,
    )


if __name__ == "__main__":
    main()
