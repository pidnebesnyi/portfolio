"""The agent's hooks in .claude/hooks: what they refuse, what they let through, what they report."""

import importlib.util
import json
from pathlib import Path
from types import ModuleType

import allure
import pytest

pytestmark = pytest.mark.regression

HOOKS = Path(__file__).resolve().parents[2] / ".claude" / "hooks"


def load(name: str) -> ModuleType:
    """A hook is a standalone script, not a package module, so it is loaded from its path."""
    spec = importlib.util.spec_from_file_location(f"hook_{name}", HOOKS / f"{name}.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


guard = load("guard_commands")
plan = load("require_plan")
lint = load("lint_after_write")


@allure.title("The command guard refuses: {command}")
@pytest.mark.parametrize(
    "command",
    [
        "git push --force origin docs/agent-workflow",
        "git push -f",
        "git push --force-with-lease",
        "git push origin +docs/agent-workflow",
        "git push origin main",
        "git push -u origin HEAD:main",
        "git reset --hard origin/main",
        "git clean -fdx",
        "git checkout -- .",
        "git restore .",
        "git branch -D main",
        "rm -rf /",
        "rm -rf ~",
        "rm -rf .",
        "rm -rf ../",
        "rm -r -f ..",
        'docker compose exec db psql -c "DROP TABLE payments"',
        "psql -c 'truncate table refunds'",
        'psql -c "DELETE FROM payments"',
        "psql -c 'update payments set status = 1'",
        "cat .env",
        "grep -n x README.md; tail -5 .env",
        "echo $ADMIN_PASSWORD",
        'printf "%s" "${ADMIN_TOTP_SECRET}"',
        "printenv",
        "env",
        'git push origin "main"',
        "git push origin 'HEAD:main'",
        "git push origin HEAD:refs/heads/main",
        "git push origin main&&git status",
        "git push origin main;git status",
        "git push -uf origin docs/agent-workflow",
        "git push origin docs/agent-workflow -fu",
        "git -C ../other push --force",
        "git -c push.default=current push -f",
        "git -C ../other push origin main",
        "git push --mirror",
        'rm -rf "$HOME"',
        "rm -rf ${HOME}",
        'cat ".env"',
        "cat '.env'",
        "grep PASSWORD .env",
        "grep -e PASSWORD ./.env",
        "sed -n p .env",
        "docker compose config",
        "docker compose -f docker-compose.yml config --format json",
    ],
)
def test_guard_refuses_destructive_and_secret_commands(command: str) -> None:
    assert guard.check(command) is not None


@allure.title("The command guard lets through: {command}")
@pytest.mark.parametrize(
    "command",
    [
        "git push -u origin docs/agent-workflow",
        "git push origin feature/main-menu",
        "git status --short",
        "git restore --staged tests/unit/test_agent_hooks.py",
        "git branch -d docs/old-branch",
        "rm -rf load-report",
        "rm -rf /tmp/allure-results",
        'psql -c "DELETE FROM payments WHERE merchant_id = 1"',
        "psql -c \"UPDATE payments SET status = 'voided' WHERE id = 7\"",
        "cat .env.example",
        "scripts/make_env.sh --force",
        "env TARGET_ENV=staging pytest -m smoke",
        "docker compose run --rm tests pytest -n auto",
        "git commit -m 'docs: never git push origin \"main\" by hand'",
        "grep -r .env docs",
        "sed -n p .env.example",
        "docker compose config --services",
    ],
)
def test_guard_lets_ordinary_commands_through(command: str) -> None:
    assert guard.check(command) is None


@allure.title("On main, a push that names no other branch is refused: {command}")
@pytest.mark.parametrize(
    "command",
    ["git push", "git push origin", "git push origin HEAD", "git push -u origin HEAD 2>&1"],
)
def test_guard_refuses_a_plain_push_on_main(command: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(guard, "current_branch", lambda root: "main")  # no git in the test image

    assert guard.check(command) is not None


@allure.title("On another branch a plain push goes through: {command}")
@pytest.mark.parametrize("command", ["git push", "git push origin HEAD"])
def test_guard_lets_a_plain_push_through_elsewhere(
    command: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(guard, "current_branch", lambda root: "docs/agent-workflow")

    assert guard.check(command) is None


@allure.title("A refused command is answered with deny and the rule it broke")
def test_guard_answer_is_a_deny_with_the_reason() -> None:
    reply = guard.answer({"tool_input": {"command": "git push --force"}})

    output = reply["hookSpecificOutput"]
    assert output["hookEventName"] == "PreToolUse"
    assert output["permissionDecision"] == "deny"
    assert "force-push" in output["permissionDecisionReason"]
    assert json.loads(json.dumps(reply)) == reply  # what the hook prints is plain JSON


@allure.title("An allowed command gets no answer, so the normal permission rules decide")
def test_guard_stays_silent_for_an_allowed_command() -> None:
    assert guard.answer({"tool_input": {"command": "git status"}}) is None


@allure.title("A branch's plan file replaces '/' with '-'")
def test_plan_path_flattens_the_branch_name() -> None:
    assert plan.plan_path("docs/agent-workflow") == "docs/plans/docs-agent-workflow.md"
    assert plan.plan_path("main") == "docs/plans/main.md"


@allure.title("Code on main is refused, with or without a plan")
@pytest.mark.parametrize("plan_exists", [False, True])
def test_code_on_main_is_refused(plan_exists: bool) -> None:
    reason = plan.decide("tests/api/test_refunds.py", "main", plan_exists)

    assert reason is not None
    assert "pull request" in reason


@allure.title("Code on a branch without its plan is refused and the reason names the plan file")
def test_code_without_a_plan_is_refused() -> None:
    reason = plan.decide("app/routers/payments.py", "fix/refund-race", plan_exists=False)

    assert reason is not None
    assert "docs/plans/fix-refund-race.md" in reason


@allure.title("Code on a branch with its plan goes through")
def test_code_with_a_plan_goes_through() -> None:
    assert plan.decide("tests/db/checks.py", "fix/refund-race", plan_exists=True) is None


@allure.title("Files outside app/ and tests/ are never guarded: {path}")
@pytest.mark.parametrize(
    "path", ["README.md", "docs/plans/fix-refund-race.md", ".claude/hooks/guard_commands.py"]
)
def test_non_code_files_are_free_to_edit(path: str) -> None:
    assert plan.decide(path, "main", plan_exists=False) is None


@allure.title("When the branch cannot be read the edit goes through")
def test_unknown_branch_fails_open() -> None:
    assert plan.decide("tests/api/test_refunds.py", None, plan_exists=False) is None


@allure.title("The plan gate looks for the branch's plan file in the working tree")
def test_plan_gate_answers_from_the_working_tree(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(plan, "current_branch", lambda root: "fix/x")  # no git in the test image
    call = {"tool_input": {"file_path": str(tmp_path / "tests" / "test_x.py")}}

    refused = plan.answer(call, tmp_path)
    (tmp_path / "docs" / "plans").mkdir(parents=True)
    (tmp_path / "docs" / "plans" / "fix-x.md").write_text("# Plan\n")
    allowed = plan.answer(call, tmp_path)

    assert refused["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert allowed is None


@allure.title("Only Python files are linted after a write")
def test_lint_runs_only_on_python_files() -> None:
    assert lint.lint_commands("README.md") == []
    assert [command[:2] for command in lint.lint_commands("tests/db/checks.py")] == [
        ["ruff", "check"],
        ["ruff", "format"],
    ]


@allure.title("Lint findings go back to the agent as a block with every finding")
def test_lint_findings_become_a_block_decision() -> None:
    reply = lint.report(["$ ruff check x.py\nF401 unused import", "$ ruff format --check x.py"])

    assert reply["decision"] == "block"
    assert "F401 unused import" in reply["reason"]
    assert "ruff format --check x.py" in reply["reason"]


@allure.title("A clean file produces no answer")
def test_clean_file_gets_no_answer() -> None:
    assert lint.report([]) is None
