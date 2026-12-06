"""The direction of imports between the packages of `app` (plan/standards.md).

`app/services` may import `app/workflow`. The workflow imports neither the
services nor the routers: the rules both sides use live in `app/rules.py`."""

import ast
import pathlib

APP = pathlib.Path(__file__).parent.parent / "app"


def imported_modules(package: str) -> set[str]:
    """Every module that the files of one package of `app` import."""
    files = sorted((APP / package).glob("*.py"))
    assert files, f"no file found in app/{package}"
    found: set[str] = set()
    for file in files:
        for node in ast.walk(ast.parse(file.read_text())):
            if isinstance(node, ast.ImportFrom) and node.module:
                found.add(node.module)
                found.update(f"{node.module}.{alias.name}" for alias in node.names)
            elif isinstance(node, ast.Import):
                found.update(alias.name for alias in node.names)
    return found


def imports_from(package: str, target: str) -> set[str]:
    return {module for module in imported_modules(package) if module.startswith(target)}


def test_the_workflow_imports_neither_the_services_nor_the_routers() -> None:
    assert imports_from("workflow", "app.services") == set()
    assert imports_from("workflow", "app.api") == set()


def test_the_services_do_import_the_workflow() -> None:
    """The control: the same probe finds an import that is allowed."""
    assert "app.workflow.runner" in imports_from("services", "app.workflow")


def test_the_shared_rules_import_nothing_above_them() -> None:
    rules = ast.parse((APP / "rules.py").read_text())
    imported = {
        node.module
        for node in ast.walk(rules)
        if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("app")
    }

    assert imported == {"app.models"}
