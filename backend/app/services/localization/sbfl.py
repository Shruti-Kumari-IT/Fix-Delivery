"""Spectrum-based fault localization (SBFL).

For every executed line we count, over all tests:
    ef = failing tests that execute the line      nf = failing tests that do not
    ep = passing tests that execute the line      np = passing tests that do not
A suspiciousness formula turns these four numbers into a score: lines executed mostly by failing tests
score high. Ochiai is the default because it is one of the most accurate formulas in published studies.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

Line = tuple[str, int]  # (project-relative file, line number)


@dataclass(frozen=True)
class Spectrum:
    ef: int
    ep: int
    nf: int
    np: int


def ochiai(s: Spectrum) -> float:
    denom = math.sqrt((s.ef + s.nf) * (s.ef + s.ep))
    return s.ef / denom if denom else 0.0


def tarantula(s: Spectrum) -> float:
    tf, tp = s.ef + s.nf, s.ep + s.np
    if s.ef == 0 or tf == 0:
        return 0.0
    fail_ratio = s.ef / tf
    pass_ratio = s.ep / tp if tp else 0.0
    return fail_ratio / (fail_ratio + pass_ratio)


def dstar(s: Spectrum, star: int = 2) -> float:
    denom = s.ep + s.nf
    if denom == 0:
        return float(s.ef ** star) if s.ef else 0.0
    return (s.ef ** star) / denom


def op2(s: Spectrum) -> float:
    return s.ef - s.ep / (s.ep + s.np + 1)


FORMULAS = {"ochiai": ochiai, "tarantula": tarantula, "dstar": dstar, "op2": op2}


def line_spectra(tests: list[dict]) -> tuple[dict[Line, Spectrum], int, int]:
    """Build the (ef, ep, nf, np) spectrum of every executed line from traced test runs.

    `tests` items look like {"test": nodeid, "outcome": "passed"|"failed"|"skipped", "lines": {file: [n, ...]}}.
    Skipped tests carry no evidence and are ignored.
    """
    runs = [t for t in tests if t.get("outcome") in ("passed", "failed")]
    total_failed = sum(1 for t in runs if t["outcome"] == "failed")
    total_passed = len(runs) - total_failed
    ef: dict[Line, int] = {}
    ep: dict[Line, int] = {}
    for t in runs:
        bucket = ef if t["outcome"] == "failed" else ep
        for f, lines in (t.get("lines") or {}).items():
            for n in set(lines):
                key = (f, int(n))
                bucket[key] = bucket.get(key, 0) + 1
    spectra = {}
    for key in set(ef) | set(ep):
        e_f, e_p = ef.get(key, 0), ep.get(key, 0)
        spectra[key] = Spectrum(ef=e_f, ep=e_p, nf=total_failed - e_f, np=total_passed - e_p)
    return spectra, total_failed, total_passed


def score_lines(spectra: dict[Line, Spectrum], formula: str = "ochiai") -> dict[Line, float]:
    fn = FORMULAS[formula]
    return {k: round(fn(s), 4) for k, s in spectra.items()}
