"""Tests of the guard hook. Run with: python3 -m unittest discover -s .claude/hooks"""

import json
import pathlib
import subprocess
import sys
import typing
import unittest

HERE = pathlib.Path(__file__).parent
sys.path.insert(0, str(HERE))

import guard  # noqa: E402

PROJECT = "/work/project"


def bash(command: str) -> guard.Decision | None:
    return guard.decide(
        {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": PROJECT}, PROJECT
    )


def file_tool(tool: str, path: str) -> guard.Decision | None:
    return guard.decide(
        {"tool_name": tool, "tool_input": {"file_path": path}, "cwd": PROJECT}, PROJECT
    )


class EnvFile(unittest.TestCase):
    def test_file_tools_never_touch_the_env_file(self) -> None:
        for tool in ("Read", "Edit", "Write"):
            for path in (f"{PROJECT}/.env", ".env", f"{PROJECT}/.env.local"):
                with self.subTest(tool=tool, path=path):
                    decision = file_tool(tool, path)
                    self.assertIsNotNone(decision)
                    self.assertFalse(decision.can_acknowledge)

    def test_the_template_and_other_files_are_allowed(self) -> None:
        for path in (
            f"{PROJECT}/.env.example",
            f"{PROJECT}/app/main.py",
            f"{PROJECT}/environment.md",
        ):
            with self.subTest(path=path):
                self.assertIsNone(file_tool("Read", path))

    def test_shell_readers_of_the_env_file_are_denied(self) -> None:
        for command in (
            "cat .env",
            "head -3 ./.env",
            "grep KEY .env",
            "cat < .env",
            "cd /tmp && cat /work/project/.env",
            "wc -c .env | cat",
            "cp .env /tmp/copy",
            "while read l; do echo $l; done < .env",
        ):
            with self.subTest(command=command):
                decision = bash(command)
                self.assertIsNotNone(decision)
                self.assertEqual(decision.rule, "env-file")

    def test_acknowledgement_does_not_open_the_env_file(self) -> None:
        self.assertIsNotNone(bash("GUARD_ACK=1 cat .env"))

    def test_loading_the_env_file_without_printing_is_allowed(self) -> None:
        for command in (
            "set -a; . ./.env; set +a; curl -s https://example.com",
            "source .env && uv run pytest",
            "test -f .env && echo present",
            "ls -la .env",
            "chmod 600 .env",
            "git check-ignore -v .env",
            "cat .env.example",
            'git commit -m "Ignore .env and add its template"',
        ):
            with self.subTest(command=command):
                self.assertIsNone(bash(command))

    def test_heredoc_bodies_are_text_not_commands(self) -> None:
        command = "git commit -q -F - <<'EOF'\nIgnore .env and add its template\n\nrm -rf / is never run. cat .env neither.\nEOF\ngit log --oneline"
        self.assertIsNone(bash(command))

    def test_a_command_after_a_heredoc_is_still_checked(self) -> None:
        command = "python3 - <<'EOF'\nprint('hello')\nEOF\ncat .env"
        self.assertIsNotNone(bash(command))


class KeyPrinting(unittest.TestCase):
    def test_printing_the_key_is_denied(self) -> None:
        for command in (
            "echo $OPENROUTER_API_KEY",
            'echo "key: ${OPENROUTER_API_KEY}"',
            "printenv OPENROUTER_API_KEY",
            "set -a; . ./.env; env",
            "set -a; . ./.env; printenv | sort",
            "set -x; . ./.env; curl https://example.com",
            'curl -v https://openrouter.ai/api/v1/models -H "Authorization: Bearer $OPENROUTER_API_KEY"',
            'curl --trace-ascii - https://openrouter.ai -H "Authorization: Bearer $OPENROUTER_API_KEY"',
        ):
            with self.subTest(command=command):
                decision = bash(command)
                self.assertIsNotNone(decision)
                self.assertEqual(decision.rule, "key-print")
                self.assertFalse(decision.can_acknowledge)

    def test_using_the_key_without_printing_is_allowed(self) -> None:
        for command in (
            'set -a; . ./.env; set +a; curl -s https://openrouter.ai/api/v1/models -H "Authorization: Bearer $OPENROUTER_API_KEY"',
            'test -n "$OPENROUTER_API_KEY" && echo set',
            "env FOO=1 uv run pytest",
            "echo OPENROUTER_API_KEY= > .env.example",
        ):
            with self.subTest(command=command):
                self.assertIsNone(bash(command))


class DangerousCommands(unittest.TestCase):
    CASES: typing.ClassVar[dict[str, list[str]]] = {
        "git-push": [
            "git push",
            "git push origin main",
            "git push --force",
            "git -C . push -f origin main",
        ],
        "git-discard": [
            "git reset --hard",
            "git reset --hard HEAD~1",
            "git clean -fd",
            "git clean -xdf",
        ],
        "git-no-verify": ["git commit --no-verify -m x", "git commit -n -m x"],
        "rm-recursive": [
            "rm -rf /",
            "rm -rf ~",
            "rm -rf ..",
            "rm -rf /work/other",
            "rm -r $DIR/build",
            "rm -rf .",
            "rm -rf .git",
            "rm -rf *",
        ],
        "compose-volumes": [
            "docker compose down -v",
            "docker compose down --volumes",
            "docker-compose down -v",
            "docker volume rm x_pgdata",
            "docker system prune -af",
        ],
        "kill-pattern": ["pkill -f uvicorn", "killall python"],
        "find-delete": ["find . -name '*.pyc' -delete", "find . -name x -exec rm {} ;"],
    }

    def test_each_dangerous_command_is_denied_with_its_rule(self) -> None:
        for rule, commands in self.CASES.items():
            for command in commands:
                with self.subTest(rule=rule, command=command):
                    decision = bash(command)
                    self.assertIsNotNone(decision, command)
                    self.assertEqual(decision.rule, rule)
                    self.assertTrue(decision.can_acknowledge)

    def test_an_acknowledgement_lets_a_dangerous_command_through(self) -> None:
        for commands in self.CASES.values():
            for command in commands:
                with self.subTest(command=command):
                    self.assertIsNone(bash("GUARD_ACK=1 " + command))

    def test_the_acknowledgement_only_counts_as_a_real_assignment(self) -> None:
        self.assertIsNotNone(bash('echo "GUARD_ACK=1" && pkill -f uvicorn'))

    def test_ordinary_commands_are_allowed(self) -> None:
        for command in (
            "git status",
            "git commit -m 'Add the seed'",
            "git reset --soft HEAD~1",
            "git log --oneline | head",
            "rm -rf .venv",
            "rm -rf /work/project/build",
            "rm -rf /tmp/scratch-x",
            "rm notes.txt",
            "docker compose down",
            "docker compose up -d",
            "kill 1234",
            "lsof -ti :8000 | xargs kill",
            "find . -name '*.py' -print",
            "grep -rn 'pkill' docs/",
            "echo 'rm -rf / is dangerous'",
        ):
            with self.subTest(command=command):
                self.assertIsNone(bash(command))


class NeverBlocksOnItsOwnBug(unittest.TestCase):
    def test_a_command_that_cannot_be_parsed_is_allowed(self) -> None:
        self.assertIsNone(bash("echo 'unbalanced"))

    def test_other_tools_and_empty_payloads_are_allowed(self) -> None:
        self.assertIsNone(
            guard.decide({"tool_name": "Glob", "tool_input": {"pattern": "**/.env"}}, PROJECT)
        )
        self.assertIsNone(guard.decide({}, PROJECT))

    def test_the_script_denies_through_the_hook_protocol(self) -> None:
        payload = {
            "tool_name": "Bash",
            "tool_input": {"command": "pkill -f uvicorn"},
            "cwd": PROJECT,
        }
        done = subprocess.run(
            [sys.executable, str(HERE / "guard.py")],
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(done.returncode, 0)
        out = json.loads(done.stdout)["hookSpecificOutput"]
        self.assertEqual(out["hookEventName"], "PreToolUse")
        self.assertEqual(out["permissionDecision"], "deny")
        self.assertIn("GUARD_ACK=1", out["permissionDecisionReason"])

    def test_the_script_is_silent_for_an_allowed_command_and_for_bad_input(self) -> None:
        for stdin in (
            json.dumps({"tool_name": "Bash", "tool_input": {"command": "ls"}}),
            "not json",
        ):
            done = subprocess.run(
                [sys.executable, str(HERE / "guard.py")],
                input=stdin,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(done.returncode, 0)
            self.assertEqual(done.stdout, "")


if __name__ == "__main__":
    unittest.main()
