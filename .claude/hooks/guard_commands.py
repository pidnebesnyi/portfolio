"""PreToolUse hook for Bash: refuse commands that destroy work, data or secrets.

Claude Code sends the tool call as JSON on stdin. A refused command gets a JSON answer with
permissionDecision "deny" and the rule it broke, which the agent reads; any other command gets
no output, so the normal permission settings decide. The engineer can still run a refused
command by hand: the hook stops the agent, not the person.
"""

import json
import re
import sys

# (pattern, why it is refused). Matched case-insensitively against the whole command line.
RULES: tuple[tuple[str, str], ...] = (
    (
        r"\bgit\s+push\b[^;&|]*\s(--force(-with-lease)?|-f)\b",
        "force-push rewrites history others have pulled",
    ),
    (r"\bgit\s+push\b[^;&|]*\s\+\S", "a '+' refspec is a force-push"),
    (
        r"\bgit\s+push\b[^;&|]*[\s:](main|master)(\s|$)",
        "changes reach main only through a pull request",
    ),
    (r"\bgit\s+reset\s+--hard\b", "git reset --hard throws away uncommitted work"),
    (r"\bgit\s+clean\s+-\w*f", "git clean -f deletes untracked files for good"),
    (r"\bgit\s+(checkout|restore)\s+(--\s+)?\.(\s|$)", "this discards every uncommitted change"),
    (r"\bgit\s+branch\s+-[dD]\s+(main|master)\b", "main is never deleted"),
    (
        r"\brm\s+(-\w+\s+)*-\w*r\w*\s+(-\w+\s+)*(/|~|\$HOME|\.\.?)/?(\*|\s|$)",
        "recursive delete of the root, home, current or parent directory",
    ),
    (r"\bdrop\s+(table|database|schema)\b", "DROP removes data every test and worker relies on"),
    (r"\btruncate\s+table\b", "TRUNCATE empties a table every test and worker relies on"),
    (r"\bdelete\s+from\s+[\w.\"]+\s*(;|'|\"|$)", "DELETE without WHERE empties the table"),
    (
        r"\bupdate\s+[\w.\"]+\s+set\b(?![^;]*\bwhere\b)",
        "UPDATE without WHERE changes every row",
    ),
    (
        r"\b(cat|less|more|head|tail|bat|strings)\b[^;&|]*(^|[\s/])\.env(\s|$|;|\|)",
        "the .env file holds this run's credentials",
    ),
    (
        r"\b(echo|printf)\b[^;&|]*\$\{?\w*(password|secret|token|totp)",
        "this prints a secret into the transcript",
    ),
    (r"(^|[;&|]\s*)(printenv|env)\s*($|[;&|])", "this prints every variable, secrets included"),
)


def check(command: str) -> str | None:
    """Why this command is refused, or None when it may go on to the normal permission check."""
    for pattern, reason in RULES:
        if re.search(pattern, command, re.IGNORECASE):
            return reason
    return None


def answer(call: dict) -> dict | None:
    """The hook's JSON answer to one tool call, or None to stay silent."""
    reason = check(call.get("tool_input", {}).get("command", ""))
    if reason is None:
        return None
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": (
                f"Refused by .claude/hooks/guard_commands.py: {reason}. "
                "If it is really needed, ask the engineer to run it."
            ),
        }
    }


def main() -> None:
    reply = answer(json.load(sys.stdin))
    if reply is not None:
        json.dump(reply, sys.stdout)


if __name__ == "__main__":
    main()
