"""Verified search over fix patterns (the built-in repair engine).

1. Bug Region Isolation ranks every application line executed by the failing test (Ochiai score).
2. `operators.candidates_for_file` proposes small fixes on those lines (fix patterns).
3. Candidates are tried best-first inside the Error Twin. A candidate is kept only if
   (a) the failing reproduction test now passes and
   (b) every test that passed before still passes (full regression suite).
4. The first candidate that meets both is returned; the pipeline then re-applies it through the normal
   safeguards and runs the formal before/after verification again, so the search never marks a fix verified.

Everything runs locally: no AI service, no network, no cost.
"""
from __future__ import annotations

import ast
import difflib
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from ..ai.base import Edit
from ..twin.engine import PytestRun, Twin
from .operators import Candidate, candidates_for_file

MAX_CANDIDATES = 300
MAX_SECONDS = 720
MAX_FILES = 8
MAX_PLAUSIBLE = 6
BATCH = 15


@dataclass
class SearchResult:
    found: Candidate | None = None
    tried: int = 0
    generated: int = 0
    seconds: float = 0.0
    stopped: str = ""                       # why the search ended without a fix
    log: list[dict] = field(default_factory=list)
    alternatives: list[dict] = field(default_factory=list)  # other plausible patches, ranked lower
    confidence: str = ""                    # "high" | "low"
    confidence_reasons: list[str] = field(default_factory=list)
    site_probes: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        d = {"tried": self.tried, "generated": self.generated, "seconds": round(self.seconds, 1),
             "stopped": self.stopped, "attempts": self.log[:80], "alternatives": self.alternatives[:5],
             "confidence": self.confidence, "confidence_reasons": self.confidence_reasons,
             "site_probes": self.site_probes}
        if self.found:
            c = self.found
            d["fix"] = {"file": c.file, "line": c.line, "function": c.function, "pattern": c.pattern,
                        "pattern_title": c.info.title, "before": c.before, "after": c.after,
                        "suspiciousness": round(c.score, 3)}
        return d


def _passing(run: PytestRun) -> set[str]:
    return {t["classname"] + "::" + t["name"] for t in run.tests if t["outcome"] == "passed"}


def build_candidates(workspace: Path, ranked_lines: list[dict]) -> list[Candidate]:
    by_file: dict[str, dict[int, float]] = {}
    for item in ranked_lines:
        f, n, s = item.get("file"), int(item.get("line", 0)), float(item.get("score", 0.0))
        if not f or not f.endswith(".py") or s <= 0:
            continue
        if f not in by_file and len(by_file) >= MAX_FILES:
            continue
        by_file.setdefault(f, {})[n] = max(s, by_file.get(f, {}).get(n, 0.0))
    out: list[Candidate] = []
    for rel, scores in by_file.items():
        path = workspace / rel
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        out.extend(candidates_for_file(rel, text, scores))
    out.sort(key=lambda c: c.sort_key())
    return out


def _tokens(text: str) -> set[str]:
    words = re.findall(r"[A-Za-z][a-z]+|[A-Z]+(?![a-z])|\d+", text.replace("_", " "))
    return {w.lower() for w in words if len(w) > 2} - STOP_WORDS


STOP_WORDS = {"the", "and", "for", "not", "with", "this", "that", "from", "self", "return", "none", "true",
              "false", "def", "get", "set", "when", "are", "was", "but", "has", "have", "into"}


def _line_map(before: str, after: str) -> dict[int, int]:
    """new line number -> old line number, for lines the change did not touch."""
    sm = difflib.SequenceMatcher(a=before.splitlines(), b=after.splitlines(), autojunk=False)
    out: dict[int, int] = {}
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            for k in range(i2 - i1):
                out[j1 + k + 1] = i1 + k + 1
    return out


def _per_test_lines(trace: dict, remap: dict[str, dict[int, int]] | None = None) -> dict[str, set]:
    out: dict[str, set] = {}
    for t in (trace or {}).get("tests", []):
        if t.get("outcome") != "passed":
            continue
        lines = set()
        for f, ns in (t.get("lines") or {}).items():
            m = (remap or {}).get(f)
            for n in ns:
                n = int(n)
                if m is not None:
                    if n not in m:
                        continue
                    n = m[n]
                lines.add((f, n))
        out[t["test"]] = lines
    return out


def behaviour_change(base: dict[str, set], patched: dict[str, set]) -> float:
    """Mean Jaccard distance between the lines each passing test executes before and after a patch.

    Correct patches tend to leave the behaviour of passing tests unchanged (Xiong et al., ICSE 2018,
    "Identifying Patch Correctness in Test-Based Program Repair"); 0.0 means no passing test behaves differently.
    """
    common = [t for t in base if t in patched]
    if not common:
        return 0.0
    total = 0.0
    for t in common:
        a, b = base[t], patched[t]
        union = a | b
        total += (1 - len(a & b) / len(union)) if union else 0.0
    return round(total / len(common), 4)


def search_repair(twin: Twin, ranked_lines: list[dict], repro_targets: list[str], reg_targets: list[str],
                  ignore: list[str], regression_before: PytestRun, repro_seconds: float, issue_text: str = "",
                  progress=None, max_candidates: int = MAX_CANDIDATES, max_seconds: int = MAX_SECONDS) -> SearchResult:
    """Test candidates best-first, keep every plausible one, then rank the plausible ones.

    Ranking of plausible patches (a patch is plausible when the failing test passes and nothing regresses):
      1. precise fix patterns before patterns that invert a condition or flag (anti-overfitting)
      2. smallest change in what the passing tests execute (behavioural similarity)
      3. most words shared with the bug report (title, description, error log)
      4. the simplest patch (adds the fewest characters)
      5. highest suspiciousness of the changed line, then the pattern's own priority
    """
    t0 = time.monotonic()
    res = SearchResult()
    cands = build_candidates(twin.workspace, ranked_lines)
    res.generated = len(cands)
    if not cands:
        res.stopped = "no fix pattern applies to the suspicious lines"
        return res
    must_pass = _passing(regression_before)
    per_run_timeout = int(max(20, min(120, repro_seconds * 6 + 15)))
    reg_timeout = max(per_run_timeout, 90)
    originals: dict[str, str] = {}
    plausible: list[tuple[Candidate, dict]] = []
    queue = list(cands[:max_candidates])
    while queue:
        left = max_seconds - (time.monotonic() - t0)
        if left <= 5:
            res.stopped = f"time budget of {max_seconds}s used"
            break
        if plausible and (queue[0].tier > min(p.tier for p, _ in plausible) or len(plausible) >= MAX_PLAUSIBLE):
            break  # every candidate of the best tier that produced a fix has been tested
        tier = queue[0].tier
        batch = [c for c in queue[:BATCH] if c.tier == tier]
        queue = queue[len(batch):]
        for c in batch:
            if c.file not in originals:
                originals[c.file] = (twin.workspace / c.file).read_text(encoding="utf-8")
        ids = {res.tried + i + 1: c for i, c in enumerate(batch)}
        results = twin.run_batch([(i, c.file, c.new_source) for i, c in ids.items()], repro_targets, reg_targets,
                                 ignore, per_run_timeout, reg_timeout, int(left))
        if not results:  # the batch could not run at all: stop rather than loop
            res.stopped = "the twin could not run the candidate tests"
            break
        for row in results:
            c = ids[row["id"]]
            res.tried += 1
            entry = {"n": row["id"], "file": c.file, "line": c.line, "pattern": c.pattern,
                     "before": c.before[:120], "after": c.after[:120]}
            run, reg = row["repro"], row["regression"]
            if not (run and run.executed and run.outcome == "passed"):
                entry["result"] = "timed out" if run and run.timed_out else "reproduction test still fails"
            elif reg is None or not reg.executed:
                entry["result"] = "regression suite did not run"
            else:
                broken = sorted(must_pass - _passing(reg))
                if broken or reg.timed_out:
                    entry["result"] = f"breaks {len(broken)} existing test(s)" if broken else "regression timed out"
                else:
                    entry["result"] = "plausible: reproduction passes, no regression"
                    plausible.append((c, entry))
            res.log.append(entry)
        if len(results) < len(batch):  # budget ran out inside the batch
            res.stopped = f"time budget of {max_seconds}s used"
            break
        if progress:
            progress(res.tried, len(cands))
    if not plausible and not res.stopped:
        if len(cands) > max_candidates:
            res.stopped = (f"the {max_candidates} most likely of {len(cands)} candidate fixes were tested; "
                           "none passed the reproduction test without breaking an existing test")
        else:
            res.stopped = (f"all {res.tried} candidate fixes were tested; none passed the reproduction test "
                           "without breaking an existing test")
    if plausible:
        _rank_plausible(twin, plausible, reg_targets, ignore, originals, issue_text, res)
        _assess_confidence(twin, res, repro_targets, reg_targets, ignore, must_pass, per_run_timeout, reg_timeout,
                           max(60, int(max_seconds - (time.monotonic() - t0))))
    res.seconds = time.monotonic() - t0
    return res


def _rank_plausible(twin: Twin, plausible: list, reg_targets, ignore, originals, issue_text: str,
                    res: SearchResult) -> None:
    report_words = _tokens(issue_text)
    base: dict[str, set] | None = None
    if len(plausible) > 1:
        try:
            _, trace = twin.run_traced(reg_targets, ignore=ignore)
            base = _per_test_lines(trace)
        except Exception:  # noqa: BLE001 - ranking aid only
            base = None
    scored = []
    for c, entry in plausible:
        dist = 0.0
        if base is not None:
            path = twin.workspace / c.file
            try:
                path.write_text(c.new_source, encoding="utf-8")
                _, trace = twin.run_traced(reg_targets, ignore=ignore)
                remap = {c.file: _line_map(originals[c.file], c.new_source)}
                dist = behaviour_change(base, _per_test_lines(trace, remap))
            except Exception:  # noqa: BLE001
                dist = 0.0
            finally:
                path.write_text(originals[c.file], encoding="utf-8")
        overlap = len(report_words & _tokens(f"{c.after} {c.before} {c.function} {c.file}"))
        entry["behaviour_change"] = dist
        entry["report_overlap"] = overlap
        size = len(c.new_source) - len(originals[c.file])  # simpler patches first (Occam's razor)
        entry["size_delta"] = size
        scored.append(((c.tier, dist, -overlap, size, -round(c.score, 4), c.info.cost, c.extra_cost), c, entry))
    scored.sort(key=lambda x: x[0])
    res.found = scored[0][1]
    scored[0][2]["chosen"] = True
    res.alternatives = [dict(e) for _, _, e in scored[1:]]


PROBE_PATTERNS = {"comparison", "off_by_one", "arithmetic", "boolean", "wrong_key", "constant", "negation"}  # type-preserving
MAX_PROBES = 16
# replacement patterns with many possible values: a passing test is weak evidence for them
GENERIC_PATTERNS = {"wrong_variable", "return_value", "missing_statement", "swap_args"}


def _function_lines(source: str, function: str, line: int) -> list[int]:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return [line]
    for n in ast.walk(tree):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == function \
                and n.lineno <= line <= (n.end_lineno or n.lineno):
            return list(range(n.body[0].lineno, (n.end_lineno or n.lineno) + 1))
    return [line]


def _assess_confidence(twin: Twin, res: SearchResult, repro_targets, reg_targets, ignore, must_pass: set,
                       timeout: int, reg_timeout: int, budget: int) -> None:
    """Decide whether the tests really pin down the chosen fix (mutation analysis of the fix site).

    The chosen patch is mutated again at the same line. If one of those extra changes ALSO passes every test,
    the tests cannot tell the right code from the wrong code at that line, so the fix is only a suggestion.
    The same holds when other plausible fixes exist at a different place. Only fixes that survive this check
    are delivered as verified; the rest go to a developer as a suggested fix with the evidence.
    """
    c = res.found
    reasons = []
    if c.pattern in GENERIC_PATTERNS:
        reasons.append(f"'{c.info.title}' is a generic change that tests often accept by accident")
    other_sites = {(a["file"], a["line"]) for a in res.alternatives} - {(c.file, c.line)}
    if other_sites:
        reasons.append(f"{len(other_sites)} other place(s) in the code can also be changed to pass all tests")
    # Mutation analysis of the fixed function: if large changes elsewhere in the same function also pass
    # every test, the tests do not check this code closely enough to confirm any fix in it.
    if c.pattern in GUARD_PATTERNS:
        # A guard only changes inputs that used to crash; every input that worked before behaves the same,
        # so the regression suite is the right proof and the rest of the function needs no extra probing.
        res.site_probes = {"tested": 0, "also_pass": [], "note": "crash guard: behaviour of working inputs unchanged"}
        res.confidence = "low" if reasons else "high"
        res.confidence_reasons = reasons
        return
    fn_lines = _function_lines(c.new_source, c.function, c.line)
    probes = [p for p in candidates_for_file(c.file, c.new_source, {n: 1.0 for n in fn_lines})
              if p.pattern in PROBE_PATTERNS and not same_program(p.new_source, twin.workspace / c.file)
              and p.pattern != "off_by_one"]  # boundary changes are often equivalent (x < n vs x <= n - 1)
    if c.pattern in INSERTION_PATTERNS:
        # changes to the guard/initialiser the fix itself added test the engine's own wording, not the tests
        original = (twin.workspace / c.file).read_text(encoding="utf-8")
        added = _new_char_ranges(original, c.new_source)
        probes = [p for p in probes if not _within(_changed_range(c.new_source, p.new_source), added)]
    probes.sort(key=lambda p: (p.line != c.line, p.info.cost, p.extra_cost, p.line))
    probes = probes[:MAX_PROBES]
    survivors = []
    if probes:
        ids = {i + 1: p for i, p in enumerate(probes)}
        rows = twin.run_batch([(i, p.file, p.new_source) for i, p in ids.items()], repro_targets, reg_targets,
                              ignore, timeout, reg_timeout, budget)
        for row in rows:
            run, reg = row["repro"], row["regression"]
            if run and run.executed and run.outcome == "passed" and reg and reg.executed and \
                    not (must_pass - _passing(reg)):
                p = ids[row["id"]]
                survivors.append(f"`{p.before}` -> `{p.after}`")
        res.site_probes = {"tested": len(rows), "also_pass": survivors[:5]}
        if survivors:
            reasons.append(f"{len(survivors)} of {len(rows)} other deliberate changes in {c.function}() also pass "
                           "every test, so the tests do not check this code closely enough to confirm a fix")
    else:
        res.site_probes = {"tested": 0, "also_pass": []}
    res.confidence = "low" if reasons else "high"
    res.confidence_reasons = reasons


GUARD_PATTERNS = {"none_check", "zero_division"}
INSERTION_PATTERNS = {"zero_division", "mutable_default", "shallow_copy", "missing_statement", "none_check"}


def _new_char_ranges(before: str, after: str) -> list[tuple[int, int]]:
    sm = difflib.SequenceMatcher(a=before, b=after, autojunk=False)
    return [(j1, j2) for tag, _, _, j1, j2 in sm.get_opcodes() if tag in ("insert", "replace")]


def _changed_range(base: str, other: str) -> tuple[int, int]:
    i = 0
    n = min(len(base), len(other))
    while i < n and base[i] == other[i]:
        i += 1
    j = 0
    while j < n - i and base[len(base) - 1 - j] == other[len(other) - 1 - j]:
        j += 1
    return i, len(base) - j


def _within(r: tuple[int, int], ranges: list[tuple[int, int]]) -> bool:
    a, b = r
    return any(lo <= a and b <= hi for lo, hi in ranges)


def same_program(text: str, path: Path) -> bool:
    try:
        return ast.dump(ast.parse(text)) == ast.dump(ast.parse(path.read_text(encoding="utf-8")))
    except (SyntaxError, OSError):
        return False


def edits_from_texts(rel: str, before: str, after: str) -> list[Edit]:
    """Turn a whole-file change into exact search/replace edits (each search text unique in the file)."""
    a = before.splitlines(keepends=True)
    b = after.splitlines(keepends=True)
    sm = difflib.SequenceMatcher(a=a, b=b, autojunk=False)
    blocks = [op for op in sm.get_opcodes() if op[0] != "equal"]
    # merge blocks that are close to each other
    merged: list[list[int]] = []
    for _, i1, i2, j1, j2 in blocks:
        if merged and i1 - merged[-1][1] <= 3:
            merged[-1][1], merged[-1][3] = i2, j2
        else:
            merged.append([i1, i2, j1, j2])
    edits: list[Edit] = []
    for i1, i2, j1, j2 in merged:
        ctx = 0
        while True:
            lo, hi = max(0, i1 - ctx), min(len(a), i2 + ctx)
            search = "".join(a[lo:hi])
            if search and before.count(search) == 1:
                replace = "".join(a[lo:i1]) + "".join(b[j1:j2]) + "".join(a[i2:hi])
                edits.append(Edit(path=rel, search=search, replace=replace))
                break
            if lo == 0 and hi == len(a):
                edits.append(Edit(path=rel, search=before, replace=after))
                return edits[-1:]
            ctx += 1
    return edits


def complexity(source: str, function: str) -> int | None:
    """McCabe cyclomatic complexity of one function (1 + decision points)."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return None
    for n in ast.walk(tree):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == function:
            c = 1
            for m in ast.walk(n):
                if isinstance(m, (ast.If, ast.For, ast.While, ast.IfExp, ast.ExceptHandler,
                                  ast.AsyncFor, ast.comprehension, ast.Assert)):
                    c += 1
                elif isinstance(m, ast.BoolOp):
                    c += len(m.values) - 1
                elif isinstance(m, ast.match_case):
                    c += 1
            return c
    return None
