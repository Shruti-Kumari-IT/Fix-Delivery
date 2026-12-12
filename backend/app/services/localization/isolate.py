"""Bug Region Isolation: rank code blocks by suspiciousness and cut out only the buggy ones.

Pipeline (all local, deterministic):
  1. line spectra from traced test runs in the Error Twin        (sbfl.line_spectra)
  2. suspiciousness score for every executed line                  (Ochiai by default)
  3. AST segmentation of each file into blocks ("paragraphs")      (blocks.split_blocks)
  4. block score = highest line score inside it; ties broken by stack-trace evidence, then by the
     share of the block's executed lines that are suspicious, then by smaller size
  5. the top-k blocks are the isolated bug region handed to the repair engine
"""
from __future__ import annotations

import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .blocks import Block, split_blocks
from .sbfl import FORMULAS, line_spectra, score_lines

TOP_K = 3
SKIP_TOP = {"_fd_twin", ".deps", ".twin_home", ".twin_tmp", ".fd_reports", "venv", ".venv", "node_modules"}


@dataclass
class Region:
    rank: int
    file: str
    function: str
    kind: str
    start: int
    end: int
    score: float
    stack_trace_hit: bool
    suspicious_lines: list[dict]   # [{"line": n, "score": s}]
    code: list[dict]               # [{"line": n, "text": "...", "score": s|None}]


@dataclass
class LocalizationResult:
    status: str                    # ok | no_failing_test | no_coverage
    formula: str = "ochiai"
    failing_tests: int = 0
    passing_tests: int = 0
    regions: list[Region] = field(default_factory=list)
    functions: list[dict] = field(default_factory=list)
    top_lines: list[dict] = field(default_factory=list)
    ranked_lines: list[dict] = field(default_factory=list)  # every suspicious line (score > 0), best first
    app_lines_total: int = 0
    lines_executed_by_failing: int = 0
    isolated_lines: int = 0
    reduction_pct: float = 0.0
    duration_ms: int = 0
    message: str = ""

    def to_dict(self) -> dict:
        return asdict(self)

    def focus_text(self, max_regions: int = TOP_K) -> str:
        """The isolated code, formatted for a repair engine prompt."""
        parts = []
        for r in self.regions[:max_regions]:
            parts.append(f"# Region {r.rank}: {r.file} :: {r.function} (lines {r.start}-{r.end}, "
                         f"suspiciousness {r.score:.2f})")
            for c in r.code:
                mark = "  <-- suspicious" if c["score"] is not None and c["score"] >= r.score and r.score > 0 else ""
                parts.append(f"{c['line']:>4}: {c['text']}{mark}")
            parts.append("")
        return "\n".join(parts)


def _is_app_file(rel: str) -> bool:
    parts = rel.split("/")
    base = parts[-1]
    if parts[0] in SKIP_TOP or not base.endswith(".py"):
        return False
    return not (base.startswith("test_") or base.endswith("_test.py") or base == "conftest.py"
                or any(p in ("tests", "test") for p in parts[:-1]))


def _count_app_lines(root: Path) -> int:
    total = 0
    for f in root.rglob("*.py"):
        rel = f.relative_to(root).as_posix()
        if not _is_app_file(rel):
            continue
        try:
            total += sum(1 for ln in f.read_text(encoding="utf-8", errors="replace").splitlines()
                         if ln.strip() and not ln.strip().startswith("#"))
        except OSError:
            continue
    return total


def isolate_bug_regions(root: Path, trace: dict, frames: list[tuple[str, int]] | None = None,
                        formula: str = "ochiai", top_k: int = TOP_K) -> LocalizationResult:
    t0 = time.monotonic()
    if formula not in FORMULAS:
        formula = "ochiai"
    tests = [t for t in (trace or {}).get("tests", []) if isinstance(t, dict)]
    spectra, n_fail, n_pass = line_spectra(tests)
    res = LocalizationResult(status="ok", formula=formula, failing_tests=n_fail, passing_tests=n_pass)
    res.app_lines_total = _count_app_lines(root)
    if n_fail == 0:
        res.status, res.message = "no_failing_test", "No failing test was traced, so there is no evidence to localize."
        return _done(res, t0)
    scores = {k: v for k, v in score_lines(spectra, formula).items() if _is_app_file(k[0])}
    if not scores:
        res.status, res.message = "no_coverage", "The failing tests did not execute any application code."
        return _done(res, t0)
    res.lines_executed_by_failing = sum(1 for s in spectra.values() if s.ef > 0)
    frame_set = {(f, int(n)) for f, n in (frames or []) if f}

    by_file: dict[str, dict[int, float]] = {}
    for (f, n), sc in scores.items():
        by_file.setdefault(f, {})[n] = sc

    candidates: list[tuple[tuple, Block, dict[int, float], str]] = []
    fn_scores: dict[tuple[str, str], float] = {}
    for f, line_scores in by_file.items():
        path = root / f
        try:
            source = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for b in split_blocks(source, f):
            inside = {n: s for n, s in line_scores.items() if b.contains(n)}
            if not inside:
                continue
            best = max(inside.values())
            if best <= 0:
                continue
            hit = any((f, n) in frame_set for n in range(b.start, b.end + 1))
            share = sum(1 for s in inside.values() if s >= best) / len(inside)
            key = (best, 1 if hit else 0, share, -b.size)
            candidates.append((key, b, inside, source))
            fk = (f, b.function)
            fn_scores[fk] = max(fn_scores.get(fk, 0.0), best)

    candidates = _merge_ties(candidates)
    candidates.sort(key=lambda c: c[0], reverse=True)
    for rank, (key, b, inside, source) in enumerate(candidates[:top_k], start=1):
        src_lines = source.splitlines()
        code = [{"line": n, "text": src_lines[n - 1] if n - 1 < len(src_lines) else "",
                 "score": inside.get(n)} for n in range(b.start, b.end + 1)]
        res.regions.append(Region(
            rank=rank, file=b.file, function=b.function, kind=b.kind, start=b.start, end=b.end,
            score=key[0], stack_trace_hit=bool(key[1]),
            suspicious_lines=[{"line": n, "score": s} for n, s in sorted(inside.items(), key=lambda x: -x[1])],
            code=code))
    res.functions = [{"file": f, "function": fn, "score": s}
                     for (f, fn), s in sorted(fn_scores.items(), key=lambda x: -x[1])[:5]]
    res.top_lines = [{"file": f, "line": n, "score": s}
                     for (f, n), s in sorted(scores.items(), key=lambda x: (-x[1], x[0]))[:10]]
    res.ranked_lines = [{"file": f, "line": n, "score": s}
                        for (f, n), s in sorted(scores.items(), key=lambda x: (-x[1], x[0])) if s > 0][:300]
    res.isolated_lines = sum(r.end - r.start + 1 for r in res.regions)
    if res.app_lines_total:
        res.reduction_pct = round(100.0 * max(0, res.app_lines_total - res.isolated_lines) / res.app_lines_total, 1)
    return _done(res, t0)


def _merge_ties(cands: list) -> list:
    """Join neighbouring blocks of the same function whose best scores are equal.

    Lines executed by exactly the same tests get identical scores, so SBFL cannot tell them apart; the
    honest answer is the whole tied stretch of the function (one "paragraph"), not several fragments.
    """
    cands = sorted(cands, key=lambda c: (c[1].file, c[1].start))
    merged: list = []
    for key, b, inside, src in cands:
        if merged:
            pk, pb, pin, psrc = merged[-1]
            if (pb.file == b.file and pb.function == b.function and abs(pk[0] - key[0]) < 1e-9
                    and b.start <= pb.end + 2):
                nb = Block(pb.file, pb.function, "statements" if pb.kind == b.kind == "statements" else "region",
                           pb.start, max(pb.end, b.end))
                nin = {**pin, **inside}
                share = sum(1 for s in nin.values() if s >= key[0]) / len(nin)
                merged[-1] = ((key[0], max(pk[1], key[1]), share, -nb.size), nb, nin, src)
                continue
        merged.append((key, b, inside, src))
    return merged


def _done(res: LocalizationResult, t0: float) -> LocalizationResult:
    res.duration_ms = int((time.monotonic() - t0) * 1000)
    return res
