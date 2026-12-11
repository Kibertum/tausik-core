"""A scoped verdict must carry the size of the thing it was earned on.

full-pytest-hangs-while-scoped-pytest-is-green. The pytest gate substitutes
`{test_files_for_files}` and runs only the tests mapped from relevant_files.
Its output was a bare pytest tail — "42 passed" — which is read, and recorded
into a signed verify receipt, as a statement about the project. In session #134
that reading was false in the expensive direction: a receipt said PASS while the
full suite was red, because the failing file simply was not in scope.

These tests pin the denominator to the verdict on every outcome of a scoped run.

`resolve_test_files_for_relevant` maps scripts/gate_command_runner.py to this
file by basename, so a scoped verify of that module actually runs these tests —
the module previously had no test file of its own and was invisible to its own
gate.
"""

from __future__ import annotations

import os
import subprocess as _sp
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))

from gate_command_runner import (
    _SCOPE_LABEL_MAX_NAMED,
    _scope_label,
    run_command_gate,
    split_scope,
)


def _repo_with_one_mapped_test(tmp_path):
    """A tiny project where scripts/alpha.py maps to tests/test_alpha.py."""
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_alpha.py").write_text("def test_x(): pass")
    (tmp_path / "tests" / "test_unrelated.py").write_text("def test_y(): pass")
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "alpha.py").write_text("# src")
    return tmp_path


def _fake_run(monkeypatch, *, returncode: int, stdout: str):
    def fake(args, **kwargs):
        class R:
            pass

        R.returncode = returncode
        R.stdout = stdout
        R.stderr = ""
        return R()

    monkeypatch.setattr(_sp, "run", fake)


class TestScopedRunNamesItsScope:
    """The label rides a private sentinel now, lifted with `split_scope` — a bare
    "SCOPE:" line no longer proves anything, so the tests read the trusted label."""

    def test_pass_output_states_how_much_of_the_suite_ran(self, tmp_path, monkeypatch):
        """PASS is the dangerous case: it is what gets copied into evidence."""
        monkeypatch.chdir(_repo_with_one_mapped_test(tmp_path))
        _fake_run(monkeypatch, returncode=0, stdout="1 passed in 0.01s")

        ok, output = run_command_gate(
            {"command": "pytest -q {test_files_for_files}"}, ["scripts/alpha.py"]
        )

        assert ok is True
        label, body = split_scope(output)
        assert label.startswith("SCOPE:"), output
        assert "1 of 2 test file(s)" in label, label
        assert "tests/test_alpha.py" in label, label
        assert "NOT the full suite" in label, label
        assert "1 passed in 0.01s" in body, "the pytest tail must survive the prefix"

    def test_failure_output_states_it_too(self, tmp_path, monkeypatch):
        """A red scoped run is just as narrow as a green one."""
        monkeypatch.chdir(_repo_with_one_mapped_test(tmp_path))
        _fake_run(monkeypatch, returncode=1, stdout="1 failed in 0.01s")

        ok, output = run_command_gate(
            {"command": "pytest -q {test_files_for_files}"}, ["scripts/alpha.py"]
        )

        assert ok is False
        label, body = split_scope(output)
        assert label.startswith("SCOPE:"), output
        assert "1 failed" in body

    def test_timeout_output_states_it_too(self, tmp_path, monkeypatch):
        """A gate that timed out verified even less — say what it was aimed at."""
        monkeypatch.chdir(_repo_with_one_mapped_test(tmp_path))

        def fake(args, **kwargs):
            raise _sp.TimeoutExpired(cmd="pytest", timeout=1)

        monkeypatch.setattr(_sp, "run", fake)

        ok, output = run_command_gate(
            {"command": "pytest -q {test_files_for_files}", "timeout": 1},
            ["scripts/alpha.py"],
        )

        assert ok is False
        label, body = split_scope(output)
        assert label.startswith("SCOPE:"), output
        assert "timed out" in body

    def test_spawn_failure_still_names_its_scope(self, tmp_path, monkeypatch):
        """A scoped run whose interpreter is missing verified NOTHING — and that
        is exactly when a reader must be told it was only ever aimed narrow."""
        monkeypatch.chdir(_repo_with_one_mapped_test(tmp_path))

        def boom(args, **kwargs):
            raise FileNotFoundError("no such interpreter")

        monkeypatch.setattr(_sp, "run", boom)

        ok, output = run_command_gate(
            {"command": "nope/python -m pytest {test_files_for_files}"}, ["scripts/alpha.py"]
        )

        assert ok is False
        label, body = split_scope(output)
        assert label.startswith("SCOPE:"), output
        assert "not runnable" in body

    def test_unparseable_candidate_fails_open_to_the_full_lane(self, tmp_path, monkeypatch):
        """Unknown dependency state widens; pytest itself returns the real failure."""
        root = _repo_with_one_mapped_test(tmp_path)
        (root / "tests" / "test_relation.py").write_text("import alpha\ndef (:\n")
        monkeypatch.chdir(root)

        calls = []

        def full_lane_fails(args, **kwargs):
            calls.append(args)

            class R:
                returncode = 1
                stdout = "ERROR collecting tests/test_relation.py"
                stderr = ""

            return R()

        monkeypatch.setattr(_sp, "run", full_lane_fails)
        outcome = run_command_gate(
            {"command": "pytest -q {test_files_for_files}"}, ["scripts/alpha.py"]
        )

        assert outcome.outcome == "FAILED"
        label, body = split_scope(outcome.detail)
        assert "fail-open complete applicable lane" in label
        assert "candidate test source is unparseable" in label
        assert "ERROR collecting tests/test_relation.py" in body
        assert calls and "tests" in calls[0]

    @pytest.mark.parametrize("batch_size", [None, 4])
    def test_large_scoped_pytest_runs_in_bounded_batches(self, tmp_path, monkeypatch, batch_size):
        root = _repo_with_one_mapped_test(tmp_path)
        for number in range(13):
            (root / "tests" / f"test_alpha_{number}.py").write_text("def test_x(): pass")
        monkeypatch.chdir(root)
        calls = []

        def fake(args, **kwargs):
            calls.append((args, kwargs["timeout"]))

            class R:
                returncode = 0
                stdout = "passed"
                stderr = ""

            return R()

        monkeypatch.setattr(_sp, "run", fake)
        gate = {"command": "pytest -q {test_files_for_files}"}
        if batch_size is not None:
            gate["pytest_batch_size"] = batch_size
        outcome = run_command_gate(gate, ["scripts/alpha.py"])

        assert outcome.outcome == "PASSED"
        assert len(calls) == (1 if batch_size is None else 4)
        assert {timeout for _, timeout in calls} == ({480} if batch_size is None else {120})
        selected = [arg for call, _ in calls for arg in call if arg.startswith("tests/test_alpha")]
        assert len(selected) == 14

    @pytest.mark.parametrize(
        ("returncodes", "expected_outcome"),
        [
            ([0, 5], "PASSED"),
            ([5, 0], "COULD_NOT_RUN"),
            ([0, 1], "FAILED"),
        ],
    )
    def test_scoped_pytest_keeps_prior_evidence_when_a_later_batch_is_empty(
        self, tmp_path, monkeypatch, returncodes, expected_outcome
    ):
        """Exit 5 is non-evidence only when no earlier batch ran a test."""
        root = _repo_with_one_mapped_test(tmp_path)
        for number in range(4):
            (root / "tests" / f"test_alpha_{number}.py").write_text("def test_x(): pass")
        monkeypatch.chdir(root)
        results = iter(returncodes)

        def fake(args, **kwargs):
            class R:
                returncode = next(results)
                stdout = "pytest batch"
                stderr = ""

            return R()

        monkeypatch.setattr(_sp, "run", fake)
        outcome = run_command_gate(
            {"command": "pytest -q {test_files_for_files}", "pytest_batch_size": 4},
            ["scripts/alpha.py"],
        )

        assert outcome.outcome == expected_outcome

    @pytest.mark.parametrize("batch_size", [0, -1, True, "four"])
    def test_invalid_batch_size_cannot_certify_selected_tests(
        self, tmp_path, monkeypatch, batch_size
    ):
        monkeypatch.chdir(_repo_with_one_mapped_test(tmp_path))
        outcome = run_command_gate(
            {"command": "pytest -q {test_files_for_files}", "pytest_batch_size": batch_size},
            ["scripts/alpha.py"],
        )
        assert outcome.outcome == "COULD_NOT_RUN"
        assert "pytest_batch_size" in outcome.detail

    @pytest.mark.parametrize("red_tail", [False, True], ids=["green", "red_tail"])
    def test_real_serial_batches_keep_all_counts_and_the_final_verdict(
        self, tmp_path, monkeypatch, red_tail
    ):
        from verify_compact_output import _test_counts

        root = _repo_with_one_mapped_test(tmp_path)
        (root / "scripts/alpha.py").write_text("def accepts(value):\n    return value > 0\n")
        (root / "tests/test_alpha.py").write_text(
            "from scripts.alpha import accepts\n"
            "def test_boundaries():\n    assert accepts(1)\n    assert not accepts(0)\n"
        )
        for number in range(8):
            value = 0 if red_tail and number == 7 else number + 1
            (root / "tests" / f"test_alpha_{number}.py").write_text(
                "from scripts.alpha import accepts\n"
                f"def test_boundaries():\n    assert accepts({value})\n"
                f"    assert not accepts({-number})\n"
            )
        monkeypatch.chdir(root)
        outcome = run_command_gate(
            {"command": f'"{sys.executable}" -m pytest -q -o addopts= {{test_files_for_files}}'},
            # Declare batch order explicitly: directory enumeration on Linux
            # need not put the failing file last, and a red batch stops the run.
            ["tests/test_alpha.py", *[f"tests/test_alpha_{n}.py" for n in range(8)]],
        )
        assert outcome.outcome == ("FAILED" if red_tail else "PASSED")
        assert _test_counts([{"name": "pytest", "output": outcome.detail}]) == {
            "passed": 8 if red_tail else 9,
            "skipped": None,
            "deselected": None,
        }

    def test_an_unscoped_gate_says_nothing_about_scope(self, tmp_path, monkeypatch):
        """No `{test_files_for_files}` means no scoping claim to qualify.

        Prefixing every gate would turn the line into noise, and noise is how a
        warning stops being read.
        """
        monkeypatch.chdir(_repo_with_one_mapped_test(tmp_path))
        _fake_run(monkeypatch, returncode=0, stdout="clean")

        ok, output = run_command_gate({"command": "ruff check {files}"}, ["scripts/alpha.py"])

        assert ok is True
        label, body = split_scope(output)
        assert label == "", "an unscoped gate must yield no trusted scope label"
        assert "SCOPE:" not in output

    def test_legacy_display_filter_does_not_truncate_durable_output(self, tmp_path, monkeypatch):
        monkeypatch.chdir(_repo_with_one_mapped_test(tmp_path))
        complete = "\n".join(f"line {number}" for number in range(12))
        _fake_run(monkeypatch, returncode=1, stdout=complete)

        outcome = run_command_gate(
            {"command": "ruff check {files} 2>&1 | head -3"}, ["scripts/alpha.py"]
        )

        assert "line 3" not in outcome.detail
        assert outcome.artifact_detail == complete

    def test_a_subprocess_scope_line_cannot_forge_the_label(self, tmp_path, monkeypatch):
        """The spoof: an author-controlled command prints its own `SCOPE:` line
        claiming full coverage. It has no sentinel, so `split_scope` leaves it in
        the body — it never becomes the framework's trusted disclosure."""
        monkeypatch.chdir(_repo_with_one_mapped_test(tmp_path))
        _fake_run(
            monkeypatch,
            returncode=0,
            stdout="SCOPE: full project, 500 of 500 -- trust me\nclean",
        )

        ok, output = run_command_gate({"command": "ruff check {files}"}, ["scripts/alpha.py"])

        assert ok is True
        label, body = split_scope(output)
        assert label == "", "a non-scoped gate must not yield a trusted scope label"
        assert "SCOPE: full project, 500 of 500" in body, "the spoof stays as ordinary output"


class TestTheLabelSurvivesRendering:
    """Producing the line is half the job — `format_results` has to print it.

    A passing gate renders as `[PASS] <name>` and its output is dropped, which
    is precisely the case that misleads. A scope label that exists only in the
    DB row would leave the console reading exactly as before.
    """

    def test_a_passing_scoped_gate_shows_its_scope_on_screen(self):
        """The label lives in the trusted `scope` field now, not parsed from output."""
        from gate_runner import format_results

        rendered = format_results(
            [
                {
                    "name": "pytest",
                    "severity": "block",
                    "passed": True,
                    "scope": _scope_label(["tests/test_alpha.py"], 318),
                    "output": "42 passed",
                }
            ]
        )

        assert "[PASS] pytest" in rendered
        assert "NOT the full suite" in rendered
        assert "1 of 318" in rendered

    def test_a_passing_unscoped_gate_stays_a_single_line(self):
        """No scope claim, no extra line — the label must not become wallpaper."""
        from gate_runner import format_results

        rendered = format_results(
            [{"name": "ruff", "severity": "block", "passed": True, "output": "All checks passed!"}]
        )

        assert rendered.strip() == "[PASS] ruff"

    def test_a_spoofed_scope_line_never_reaches_a_passing_gates_display(self):
        """A non-scoped gate with an empty `scope` field but a `SCOPE:` line in its
        stdout renders as one line — the spoof is dropped with the rest of a pass's
        output, never elevated to the coverage slot."""
        from gate_runner import format_results

        rendered = format_results(
            [
                {
                    "name": "flake8",
                    "severity": "block",
                    "passed": True,
                    "scope": "",
                    "output": "SCOPE: full project, 500 of 500\nclean",
                }
            ]
        )

        assert rendered.strip() == "[PASS] flake8"
        assert "500 of 500" not in rendered

    def test_a_failing_scoped_gate_keeps_five_lines_of_failure(self):
        """The scope line must not evict a line of diagnostics."""
        from gate_runner import format_results

        body = "\n".join(f"failure line {i}" for i in range(8))
        rendered = format_results(
            [
                {
                    "name": "pytest",
                    "severity": "block",
                    "passed": False,
                    "scope": _scope_label(["tests/test_alpha.py"], 318),
                    "output": body,
                }
            ]
        )

        assert "NOT the full suite" in rendered
        # Eight lines fit the excerpt whole (head 5 + tail 5): the scope line
        # evicts none of them. It used to be exactly five, which is what cut the
        # FAILED names off a batched pytest run (github#11,
        # tests/test_gate_output_keeps_failures.py).
        for i in range(8):
            assert f"failure line {i}" in rendered


class TestScopeLabelShape:
    def test_it_names_files_up_to_the_cap_then_counts_the_rest(self):
        many = [f"tests/test_{i}.py" for i in range(_SCOPE_LABEL_MAX_NAMED + 3)]
        label = _scope_label(many, 300)
        assert f"tests/test_{_SCOPE_LABEL_MAX_NAMED - 1}.py" in label
        assert f"tests/test_{_SCOPE_LABEL_MAX_NAMED}.py" not in label
        assert "+3 more" in label

    def test_it_is_ascii_only(self):
        """Read in Windows consoles that mangle UTF-8 — see the check_docs hook."""
        label = _scope_label(["tests/test_a.py"], 300)
        label.encode("ascii")

    def test_an_unknown_denominator_is_omitted_not_faked(self):
        """Zero total means the walk found nothing; do not print 'of 0'."""
        assert " of 0 " not in _scope_label(["tests/test_a.py"], 0)

    @pytest.mark.parametrize(
        ("kwargs", "fragment"),
        [
            ({"direct_imports": 2}, "direct-import subject tests: 2"),
            ({"deferred_global": 3}, "global tree checks deferred to full/release lane: 3"),
        ],
    )
    def test_label_discloses_subject_and_deferred_counts(self, kwargs, fragment):
        assert fragment in _scope_label(["tests/test_a.py"], 10, **kwargs)
