"""PostToolUse hook for Edit, MultiEdit and Write: lint the Python file just written.

Runs `ruff check` and `ruff format --check` on that one file, the same two checks as the PR's
lint job. Findings go back to the agent as the reason of a "block" decision, so it fixes them
before the next step instead of after a red pipeline; a clean file produces no output.

Test collection (markers, Allure titles, requirement ids; tests/conftest.py) needs the settings
of the compose stack, so it is not run here: the pre-pr-review skill runs it. If ruff is not
installed (requirements-dev.txt) the hook does nothing.
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

MAX_LINES = 30  # per command, so a broken file does not flood the agent's context


def lint_commands(relative_path: str) -> list[list[str]]:
    """The checks for one written file; none for a file that is not Python."""
    if not relative_path.endswith(".py"):
        return []
    return [
        ["ruff", "check", "--quiet", relative_path],
        ["ruff", "format", "--check", "--quiet", relative_path],
    ]


def run(command: list[str], root: Path) -> str | None:
    """The command and the tail of its output if it failed, else None (also when not installed)."""
    executable = shutil.which(command[0])
    if executable is None:
        return None
    result = subprocess.run(  # noqa: S603 (fixed argument list, no shell)
        [executable, *command[1:]],
        cwd=root,
        capture_output=True,
        text=True,
        timeout=50,
        check=False,
    )
    if result.returncode == 0:
        return None
    lines = (result.stdout + result.stderr).strip().splitlines()
    return "\n".join([f"$ {' '.join(command)}", *lines[-MAX_LINES:]])


def report(findings: list[str]) -> dict | None:
    """The hook's JSON answer: findings for the agent to fix, or None when the file is clean."""
    if not findings:
        return None
    return {
        "decision": "block",
        "reason": "Fix these before the next step (.claude/hooks/lint_after_write.py):\n\n"
        + "\n\n".join(findings),
    }


def main() -> None:
    call = json.load(sys.stdin)
    root = Path(os.environ.get("CLAUDE_PROJECT_DIR") or call.get("cwd") or ".")
    target = Path(call.get("tool_input", {}).get("file_path", ""))
    try:
        relative = target.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return  # outside the repository
    findings = [found for command in lint_commands(relative) if (found := run(command, root))]
    reply = report(findings)
    if reply is not None:
        json.dump(reply, sys.stdout)


if __name__ == "__main__":
    main()
