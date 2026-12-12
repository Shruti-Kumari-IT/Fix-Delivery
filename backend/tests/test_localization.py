"""Bug Region Isolation: SBFL formulas, AST blocks, ranking, and the end-to-end result on the demo bugs."""
import math

import pytest

from app.services.localization.blocks import split_blocks
from app.services.localization.isolate import isolate_bug_regions
from app.services.localization.sbfl import Spectrum, dstar, line_spectra, ochiai, score_lines, tarantula
from .conftest import wait_for_job
from .test_workflow import demo, submit  # noqa: F401  (fixture re-used)


def test_formulas():
    s = Spectrum(ef=2, ep=1, nf=0, np=6)
    assert ochiai(s) == pytest.approx(2 / math.sqrt(2 * 3))
    assert tarantula(s) == pytest.approx(1 / (1 + 1 / 7))
    assert dstar(s) == pytest.approx(4 / 1)
    assert ochiai(Spectrum(0, 5, 2, 0)) == 0.0          # never run by a failing test
    assert ochiai(Spectrum(1, 0, 0, 3)) == 1.0          # run only by the failing test


def test_line_spectra_counts_and_ignores_skipped():
    tests = [
        {"test": "a", "outcome": "failed", "lines": {"m.py": [1, 2, 3]}},
        {"test": "b", "outcome": "passed", "lines": {"m.py": [1, 2]}},
        {"test": "c", "outcome": "skipped", "lines": {"m.py": [3]}},
    ]
    spectra, nf, np_ = line_spectra(tests)
    assert (nf, np_) == (1, 1)
    assert spectra[("m.py", 3)] == Spectrum(ef=1, ep=0, nf=0, np=1)
    scores = score_lines(spectra)
    assert scores[("m.py", 3)] > scores[("m.py", 1)]


SRC = '''def f(x):
    a = x + 1
    b = a * 2
    if b > 10:
        return b
    return a


class K:
    def g(self, y):
        for i in range(y):
            y += i
        return y
'''


def test_split_blocks_partitions_function_bodies():
    blocks = split_blocks(SRC, "m.py")
    spans = [(b.function, b.kind, b.start, b.end) for b in blocks]
    assert ("f", "statements", 2, 3) in spans
    assert ("f", "if", 4, 5) in spans
    assert ("f", "statements", 6, 6) in spans
    assert ("K.g", "for", 11, 12) in spans
    assert split_blocks("def broken(:\n", "x.py") == []


def test_isolate_ranks_the_failing_only_block_first(tmp_path):
    (tmp_path / "m.py").write_text(SRC)
    trace = {"tests": [
        {"test": "t_fail", "outcome": "failed", "lines": {"m.py": [2, 3, 4, 5]}},
        {"test": "t_pass", "outcome": "passed", "lines": {"m.py": [2, 3, 4, 6]}},
        {"test": "t_pass2", "outcome": "passed", "lines": {"m.py": [11, 12, 13]}},
    ]}
    res = isolate_bug_regions(tmp_path, trace)
    assert res.status == "ok" and res.failing_tests == 1 and res.passing_tests == 2
    top = res.regions[0]
    assert (top.function, top.start, top.end) == ("f", 4, 5)     # line 5 runs only in the failing test
    assert top.score == pytest.approx(1.0)
    assert res.reduction_pct > 0 and "Region 1" in res.focus_text()


def test_isolate_without_failing_test(tmp_path):
    (tmp_path / "m.py").write_text(SRC)
    res = isolate_bug_regions(tmp_path, {"tests": [{"test": "t", "outcome": "passed", "lines": {"m.py": [2]}}]})
    assert res.status == "no_failing_test" and res.regions == []


# Real bug line for each seeded ShopKart scenario: (file, line)
BUG_LINES = {
    "wrong-response": ("app/pricing.py", 32),
    "database-error": ("app/db.py", 46),
    "invalid-input": ("app/pricing.py", 38),
}


@pytest.mark.parametrize("key", list(BUG_LINES))
def test_demo_bug_is_in_the_top_ranked_region(client, demo, key):
    headers, project, scenarios = demo
    job = wait_for_job(client, headers, submit(client, headers, project, scenarios[key]))
    loc = job["localization"]
    assert loc and loc["status"] == "ok", loc
    top = loc["regions"][0]
    f, line = BUG_LINES[key]
    assert top["file"] == f and top["start"] <= line <= top["end"], top
    assert loc["passing_tests"] >= 1 and loc["failing_tests"] >= 1
    assert loc["context_chars_focused"] < loc["context_chars_full"]
    assert any(e["stage"] == "LOCALIZING" for e in job["events"])
