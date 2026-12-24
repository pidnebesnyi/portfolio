"""PreToolUse hook for Edit, MultiEdit and Write: no code change without a plan.

A file under app/ or tests/ can be changed only on a branch other than main, and only once the
branch has its plan in docs/plans/ (the branch name with "/" replaced by "-", e.g.
docs/plans/test-plain-api-db-compare.md). The plan is written with the plan-from-issue skill
and reviewed before any code. Docs, plans, workflows and .claude/ itself stay free to edit.

If the branch cannot be read (no git, a detached HEAD) the edit goes through: a broken hook must
not stop work, and CI still reviews the result.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

GUARDED = ("app/", "tests/")
PROTECTED_BRANCHES = frozenset({"main", "master"})


def plan_path(branch: str) -> str:
    return f"docs/plans/{branch.replace('/', '-')}.md"


def decide(relative_path: str, branch: str | None, plan_exists: bool) -> str | None:
    """Why this edit is refused, or None to let it through."""
    if not relative_path.startswith(GUARDED) or not branch:
        return None
    if branch in PROTECTED_BRANCHES:
        return (
            f"{relative_path} is code, and {branch} takes changes only through a pull request: "
            "create a branch and a plan first"
        )
    if not plan_exists:
        return (
            f"branch {branch} has no plan: write {plan_path(branch)} with the plan-from-issue "
            f"skill and get it approved before changing {relative_path}"
        )
    return None


def current_branch(root: Path) -> str | None:
    try:
        result = subprocess.run(  # noqa: S603 (fixed argument list, no shell)
            ["git", "-C", str(root), "branch", "--show-current"],  # noqa: S607 (git from PATH)
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return result.stdout.strip() or None


def answer(call: dict, root: Path) -> dict | None:
    """The hook's JSON answer to one tool call, or None to stay silent."""
    target = Path(call.get("tool_input", {}).get("file_path", ""))
    try:
        relative = target.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return None  # outside the repository
    branch = current_branch(root)
    plan_exists = bool(branch) and (root / plan_path(branch or "")).is_file()
    reason = decide(relative, branch, plan_exists)
    if reason is None:
        return None
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": f"Refused by .claude/hooks/require_plan.py: {reason}.",
        }
    }


def main() -> None:
    call = json.load(sys.stdin)
    root = Path(os.environ.get("CLAUDE_PROJECT_DIR") or call.get("cwd") or ".")
    reply = answer(call, root)
    if reply is not None:
        json.dump(reply, sys.stdout)


if __name__ == "__main__":
    main()
