"""Preparation runs inside the check, and a failed preparation never becomes a green.

THE MEASUREMENT. Two gates go red for reasons known before the run and fixed by a fixed
command: `ruff_format` until `ruff format` has run, `bootstrap_drift` after any edit under
`scripts/` until the profile is redeployed. Neither is a judgement, and each cost its own
call — about a million tokens per task at the project's measured 482 000 tokens of prefix
re-sent per call, against roughly 400 closures a month.

AND WHAT IT MUST NOT TOUCH. The first version ran `ruff format .` and rewrote 90 files on
its first real use, including ones deliberately held on the `ruff_format.legacy_unformatted`
list — a ratchet that only shrinks, quietly emptied by a convenience. So a step that takes
files gets the declared scope and nothing else, and is skipped OUT LOUD when there is none.

WHAT THESE TESTS GUARD IS THE MEANING OF GREEN. Preparation changes the tree the gates are
about to judge, so the dangerous failure is not a crash — it is a green produced over a
tree the agent believed was prepared and was not. Hence the negative half: a failed step
stops the run before any gate looks at anything, and the step list stays closed to
anything that would need judgement.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

_REPO = Path(__file__).resolve().parents[1]
if str(_REPO / "scripts") not in sys.path:
    sys.path.insert(0, str(_REPO / "scripts"))

import verify_prepare as prep  # noqa: E402


@pytest.mark.parametrize("state", ["unborn", "unstaged", "staged"])
def test_real_formatter_accepts_tracked_deletion_but_still_refuses_a_missing_typo(tmp_path, state):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    removed = tmp_path / "removed.py"
    removed.write_text("x=1\n", encoding="utf-8")
    subprocess.run(["git", "add", "removed.py"], cwd=tmp_path, check=True)
    if state != "unborn":
        subprocess.run(
            [
                "git",
                "-c",
                "user.name=Test",
                "-c",
                "user.email=test@example.invalid",
                "commit",
                "-qm",
                "Initial fixture",
            ],
            cwd=tmp_path,
            check=True,
        )
    removed.unlink()
    if state == "staged":
        subprocess.run(["git", "add", "-u"], cwd=tmp_path, check=True)
    live = tmp_path / "live.py"
    live.write_text("x=1\n", encoding="utf-8")
    prep.run(tmp_path, ["removed.py", "live.py"])
    assert live.read_text(encoding="utf-8") == "x = 1\n"
    with pytest.raises(prep.PreparationFailed):
        prep.run(tmp_path, ["missing_typo.py", "live.py"])


def _runner(*, code=0, out="", err=""):
    """A recording stand-in for subprocess.run."""
    calls: list[list[str]] = []

    def run(argv, **kw):
        calls.append(list(argv))
        return subprocess.CompletedProcess(argv, code, out, err)

    run.calls = calls  # type: ignore[attr-defined]
    return run


class TestTheStepsAreDataAndStayClosed:
    def test_every_step_names_a_command_and_the_gate_it_answers(self):
        """AC-5. Assembling the list per run is how something that needs judgement gets in
        by looking convenient at the time; reading it as data is what lets a test refuse."""
        assert prep.STEPS, "an empty list would make --prepare a silent no-op"
        for step in prep.STEPS:
            assert step.argv, f"{step.name} runs nothing"
            assert len(step.because) > 40, f"{step.name} does not say why it is here"

    def test_the_list_is_exactly_formatting_and_redeployment(self):
        """Both operations produce a result that does not depend on what the code MEANS.
        A third kind would be a decision laundered through a flag, so this fails on one."""
        names = [s.name for s in prep.STEPS]
        assert names == ["ruff format", "bootstrap redeploy"], (
            "preparation is deterministic by definition; anything else belongs in a task, "
            f"not in a flag — found {names}"
        )

    def test_the_steps_cannot_be_edited_through_the_returned_objects(self):
        with pytest.raises(AttributeError):
            prep.STEPS[0].name = "something else"  # type: ignore[misc]


class TestAGreenIsNeverProducedOverAnUnpreparedTree:
    def test_a_failing_step_stops_the_run_and_carries_its_output(self):
        """NEGATIVE, AC-3. Going on would run the gates over a tree the caller believes was
        prepared and was not — and that green says the opposite of what it seems to."""
        run = _runner(code=1, err="ruff: cannot parse x.py")
        with pytest.raises(prep.PreparationFailed) as exc:
            prep.run(".", ["a.py"], runner=run)
        assert "ruff: cannot parse x.py" in str(exc.value)
        assert "NOT run" in str(exc.value), "the refusal says no gate looked at anything"
        assert len(run.calls) == 1, "it stopped at the first failure, not after all of them"  # type: ignore[attr-defined]

    def test_a_file_taking_step_is_given_the_declared_scope_and_nothing_else(self):
        """The whole lesson of the first run: `ruff format .` rewrote 90 files, among them
        ones the legacy ratchet holds unformatted on purpose."""
        run = _runner()
        prep.run(".", ["a.py", "b.py"], runner=run)
        assert run.calls[0] == ["ruff", "format", "a.py", "b.py"]  # type: ignore[attr-defined]
        assert "." not in run.calls[0][2:], "no tree-wide target sneaks in"  # type: ignore[attr-defined]

    def test_formatter_receives_only_python_files(self):
        """Ruff accepts other suffixes but may rewrite their syntax as if it were Python."""
        run = _runner()
        said = prep.run(".", ["a.py", "tausik/gates.json", "notes.md"], runner=run)
        assert run.calls[0] == ["ruff", "format", "a.py"]  # type: ignore[attr-defined]
        assert "gates.json" not in " ".join(" ".join(call) for call in run.calls)  # type: ignore[attr-defined]
        assert said[0].startswith("PREPARED: ruff format")

    def test_non_python_scope_skips_formatter_but_still_redeploys(self):
        run = _runner()
        said = prep.run(".", ["tausik/gates.json"], runner=run)
        assert said[0].startswith("NOT PREPARED: ruff format")
        assert len(run.calls) == 1  # type: ignore[attr-defined]
        assert "bootstrap.py" in " ".join(run.calls[0])  # type: ignore[attr-defined]

    def test_with_no_declared_scope_that_step_is_skipped_and_says_so(self):
        """NEGATIVE. Running it tree-wide instead would edit files nobody declared — Rule 2
        by another route — and skipping it in silence reads exactly like success."""
        run = _runner()
        said = prep.run(".", [], runner=run)
        assert said[0].startswith("NOT PREPARED: ruff format")
        assert all(c[:2] != ["ruff", "format"] for c in run.calls)  # type: ignore[attr-defined]
        assert len(run.calls) == 1, "the step that needs no files still ran"  # type: ignore[attr-defined]

    def test_the_steps_run_in_order(self):
        """Redeploying before formatting would deploy the unformatted copies, and the drift
        gate would then be red about exactly the files the formatter was about to change."""
        run = _runner()
        prep.run(".", ["a.py"], runner=run)
        argv = run.calls  # type: ignore[attr-defined]
        assert argv[0][:2] == ["ruff", "format"]
        assert "bootstrap.py" in " ".join(argv[1])

    def test_every_step_is_reported_by_name(self):
        """AC-2. Preparation changed the tree the gates then judged; a green that did not
        say so would quietly mean something narrower than a green without it."""
        said = prep.run(".", ["a.py"], runner=_runner(out="3 files reformatted"))
        assert len(said) == len(prep.STEPS)
        assert all(line.startswith("PREPARED: ") for line in said)
        assert "3 files reformatted" in said[0]

    def test_a_silent_step_still_reports_itself(self):
        """A command that prints nothing succeeded quietly; reporting nothing for it would
        read as though it had been skipped."""
        said = prep.run(".", ["a.py"], runner=_runner(out=""))
        assert said[0].endswith("ok")


class TestPreparationIsTheDefaultRatherThanAFlag:
    """It shipped behind `--prepare` first, and nothing ever named that flag — no skill, no
    CLAUDE.md line, no hint. This project has measured what a rule that is only ASKED for is
    worth: switched off the same week. A flag is weaker, because nobody even asks."""

    @staticmethod
    def _parsed(*argv):
        import argparse

        from project_parser_verify import add_verify_parsers

        parser = argparse.ArgumentParser()
        add_verify_parsers(parser.add_subparsers(dest="cmd"))
        return parser.parse_args(["verify", *argv])

    def test_opting_out_is_the_flag_now(self):
        """AC-1 and AC-2: nothing has to be remembered to get preparation."""
        assert self._parsed("--task", "t").no_prepare is False
        assert self._parsed("--task", "t", "--no-prepare").no_prepare is True

    def test_the_old_flag_is_still_accepted(self):
        """AC-6. A caller that already types it must not start failing."""
        assert self._parsed("--task", "t", "--prepare").prepare is True

    def test_the_handler_branches_on_the_opt_out_not_on_the_opt_in(self):
        text = (_REPO / "scripts" / "project_cli_verify.py").read_text(encoding="utf-8")
        assert 'if getattr(args, "no_prepare", False):' in text
        assert 'if getattr(args, "prepare", False):' not in text, "the opt-in gate is gone"

    def test_preparation_still_happens_before_anything_is_judged(self):
        text = (_REPO / "scripts" / "project_cli_verify.py").read_text(encoding="utf-8")
        assert text.index('if getattr(args, "no_prepare", False):') < text.index(
            "report = svc.run_verify_for_task("
        )

    @pytest.mark.parametrize(
        ("needle", "why"),
        [
            ("PREPARATION SKIPPED by --no-prepare", "the caller asked for it"),
            ("PREPARATION SKIPPED: no --task", "there is no declared scope to format"),
        ],
    )
    def test_every_skip_says_itself(self, needle, why):
        """AC-4 and AC-5. Silence about a skip reads exactly like "it ran", and the whole
        value of the default is that the reader knows which tree was judged."""
        text = (_REPO / "scripts" / "project_cli_verify.py").read_text(encoding="utf-8")
        assert needle in text, why

    def test_a_service_that_names_no_root_does_not_prepare_anything(self):
        """NEGATIVE. Preparation WRITES, so it must act on the project the service speaks
        for and no other. A fallback to the process's current directory made a verify held
        by a temporary service reformat and redeploy the LIVE tree — the suite's own guard
        caught it by the config file changing underneath 281 tests."""
        text = (_REPO / "scripts" / "project_cli_verify.py").read_text(encoding="utf-8")
        assert 'root_from_service(svc) or "."' not in text, "the cwd fallback is gone"
        assert "PREPARATION SKIPPED: this service names no project root" in text

    def test_a_run_without_a_task_does_not_format_the_tree(self):
        """NEGATIVE, AC-4. No task means no declared scope, and a tree-wide `ruff format`
        is what rewrote 90 files the first time this existed."""
        text = (_REPO / "scripts" / "project_cli_verify.py").read_text(encoding="utf-8")
        branch = text[text.index("elif not task_slug:") :]
        branch = branch[: branch.index("else:")]
        assert "run_preparation" not in branch


class TestConsumerDeployMapsToLibrarySource:
    """AC-1 / AC-2 / AC-3: format the library original; redeploy from .tausik-lib;
    never apply the product pyproject to deploy copies (oscillation)."""

    def test_deploy_script_path_formats_library_source(self, tmp_path):
        lib_scripts = tmp_path / ".tausik-lib" / "scripts"
        lib_scripts.mkdir(parents=True)
        (lib_scripts / "hook.py").write_text("x=1\n", encoding="utf-8")
        deploy = tmp_path / ".claude" / "scripts"
        deploy.mkdir(parents=True)
        (deploy / "hook.py").write_text("x=1\n", encoding="utf-8")
        (tmp_path / ".tausik-lib" / "bootstrap").mkdir(parents=True)
        (tmp_path / ".tausik-lib" / "bootstrap" / "bootstrap.py").write_text(
            "print('ok')\n", encoding="utf-8"
        )

        run = _runner()
        prep.run(tmp_path, [".claude/scripts/hook.py"], runner=run)
        format_argv = run.calls[0]  # type: ignore[attr-defined]
        assert format_argv[:2] == ["ruff", "format"]
        assert format_argv[2].replace("\\", "/").endswith(".tausik-lib/scripts/hook.py")
        assert ".claude/scripts/hook.py" not in format_argv[2]

    def test_consumer_redeploy_uses_tausik_lib_bootstrap(self, tmp_path):
        (tmp_path / ".tausik-lib" / "bootstrap").mkdir(parents=True)
        (tmp_path / ".tausik-lib" / "bootstrap" / "bootstrap.py").write_text(
            "print('ok')\n", encoding="utf-8"
        )
        run = _runner()
        said = prep.run(tmp_path, ["notes.md"], runner=run)
        assert said[0].startswith("NOT PREPARED: ruff format")
        argv = run.calls[0]  # type: ignore[attr-defined]
        joined = " ".join(argv).replace("\\", "/")
        assert ".tausik-lib/bootstrap/bootstrap.py" in joined
        assert argv[-2:] == ["--ide", "all"]

    def test_product_py_is_not_remapped_to_library(self, tmp_path):
        """NEGATIVE: product code keeps the product pyproject; only deploy copies map."""
        lib_scripts = tmp_path / ".tausik-lib" / "scripts"
        lib_scripts.mkdir(parents=True)
        (lib_scripts / "hook.py").write_text("x=1\n", encoding="utf-8")
        product = tmp_path / "app"
        product.mkdir()
        (product / "main.py").write_text("y=2\n", encoding="utf-8")
        (tmp_path / ".tausik-lib" / "bootstrap").mkdir(parents=True)
        (tmp_path / ".tausik-lib" / "bootstrap" / "bootstrap.py").write_text(
            "print('ok')\n", encoding="utf-8"
        )

        run = _runner()
        prep.run(tmp_path, ["app/main.py"], runner=run)
        assert run.calls[0] == ["ruff", "format", "app/main.py"]  # type: ignore[attr-defined]

    def test_absent_bootstrap_layouts_skip_out_loud(self, tmp_path):
        run = _runner()
        said = prep.run(tmp_path, [], runner=run)
        assert said[0].startswith("NOT PREPARED: ruff format")
        assert said[1].startswith("NOT PREPARED: bootstrap redeploy")
        assert run.calls == []  # type: ignore[attr-defined]
