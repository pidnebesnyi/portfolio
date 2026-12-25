"""PreToolUse hook for Bash: refuse commands that destroy work, data or secrets.

Claude Code sends the tool call as JSON on stdin. A refused command gets a JSON answer with
permissionDecision "deny" and the rule it broke, which the agent reads; any other command gets
no output, so the normal permission settings decide. The engineer can still run a refused
command by hand: the hook stops the agent, not the person.

Two passes. RULES search the whole line as text, which also catches SQL inside quotes. The second
pass splits the line into commands and words the way a shell would, so quoting, option order and
`&&` without spaces do not hide what a command does.
"""

import json
import os
import re
import shlex
import subprocess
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


PROTECTED_BRANCHES = ("main", "master")
READERS = ("cat", "less", "more", "head", "tail", "bat", "strings")
SEARCHERS = ("grep", "egrep", "fgrep", "rg", "sed")  # the first word is a pattern, not a file
# `docker compose config` with one of these lists names only, not the values from .env.
CONFIG_NAMES_ONLY = {"-q", "--quiet", "--services", "--volumes", "--profiles", "--images"}


def split_commands(line: str) -> list[list[str]]:
    """The words of each command on the line, quotes removed and redirections dropped.
    Empty when the line cannot be split (an unbalanced quote); RULES still apply to it."""
    text = line.replace("\\\n", " ").replace("\n", " ; ")
    lexer = shlex.shlex(text, posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    try:
        tokens = list(lexer)
    except ValueError:
        return []
    commands: list[list[str]] = [[]]
    skip = False
    for token in tokens:
        if skip:  # the target of a redirection
            skip = False
        elif re.fullmatch(r"[<>&]*[<>][<>&]*", token):
            skip = True
            if commands[-1] and commands[-1][-1].isdigit():
                commands[-1].pop()  # the descriptor in `2>&1`
        elif re.fullmatch(r"[();&|]+", token):
            commands.append([])
        else:
            commands[-1].append(token)
    return [words for words in commands if words]


def current_branch(directory: str) -> str | None:
    try:
        result = subprocess.run(  # noqa: S603 (fixed argument list, no shell)
            ["git", "-C", directory, "branch", "--show-current"],  # noqa: S607 (git from PATH)
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return result.stdout.strip() or None


def check_push(args: list[str], directory: str) -> str | None:
    """`args` are the words after `git push`."""
    flags = [word for word in args if word.startswith("-")]
    refspecs = [word for word in args if not word.startswith("-")][1:]  # the first is the remote
    if any(re.fullmatch(r"-[a-zA-Z]*f[a-zA-Z]*|--force(-with-lease)?(=.*)?", f) for f in flags):
        return "force-push rewrites history others have pulled"
    if "--mirror" in flags:
        return "git push --mirror overwrites every branch on the remote"
    if any(spec.startswith("+") for spec in refspecs):
        return "a '+' refspec is a force-push"
    targets = [spec.split(":")[-1].removeprefix("refs/heads/") for spec in refspecs]
    plain = all(target == "HEAD" for target in targets)  # no branch named: the current one
    if any(target in PROTECTED_BRANCHES for target in targets) or (
        plain and current_branch(directory) in PROTECTED_BRANCHES
    ):
        return "changes reach main only through a pull request"
    return None


def check_git(args: list[str], directory: str) -> str | None:
    """Skip git's own options (`-C dir`, `-c key=value`) to find the subcommand."""
    while args and args[0].startswith("-"):
        if args[0] == "-C" and len(args) > 1:
            directory = os.path.join(directory, args[1])
        args = args[2:] if args[0] in ("-C", "-c") else args[1:]
    if args and args[0] == "push":
        return check_push(args[1:], directory)
    return None


def reads_env_file(program: str, args: list[str]) -> bool:
    files = [word for word in args if not word.startswith("-")]
    if program in SEARCHERS and not {"-e", "-f"} & set(args):
        files = files[1:]
    return any(os.path.basename(word) == ".env" for word in files)


def check_words(words: list[str], directory: str) -> str | None:
    """One command, already split into words."""
    if words[0] == "sudo":
        words = words[1:] or words
    program, args = os.path.basename(words[0]), words[1:]
    if program == "git":
        return check_git(args, directory)
    if program == "rm":
        recursive = any(re.fullmatch(r"-[a-zA-Z]*[rR][a-zA-Z]*|--recursive", a) for a in args)
        wide = r"(/|~|\$HOME|\$\{HOME\}|\.\.?)(/?\*?)"
        if recursive and any(re.fullmatch(wide, a) for a in args):
            return "recursive delete of the root, home, current or parent directory"
    if program in READERS + SEARCHERS and reads_env_file(program, args):
        return "the .env file holds this run's credentials"
    compose = program == "docker-compose" or (program == "docker" and args[:1] == ["compose"])
    if compose and "config" in args and not CONFIG_NAMES_ONLY & set(args):
        return "docker compose config prints every value from .env"
    return None


def check(command: str, directory: str = ".") -> str | None:
    """Why this command is refused, or None when it may go on to the normal permission check."""
    for pattern, reason in RULES:
        if re.search(pattern, command, re.IGNORECASE):
            return reason
    for words in split_commands(command):
        if reason := check_words(words, directory):
            return reason
    return None


def answer(call: dict) -> dict | None:
    """The hook's JSON answer to one tool call, or None to stay silent."""
    reason = check(call.get("tool_input", {}).get("command", ""), call.get("cwd") or ".")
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
