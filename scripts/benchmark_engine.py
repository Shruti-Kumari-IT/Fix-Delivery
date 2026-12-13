"""Benchmark of Fix Delivery's free built-in engine on seeded bugs (mutation-based fault injection).

For three sample projects (ShopKart, MediReport, CityCare) single faults are injected into application code,
the same way fault-localization research builds benchmarks from mutants. Faults include kinds the repair
engine has fix patterns for AND kinds it has none for (deleted statements, wrong return values, wrong text),
so the repair rate is not measured only on bugs it was designed for.

For every seeded bug that the project's own tests catch, the script measures:
  * Bug Region Isolation: rank of the faulty line, top-1/3/5 hit, EXAM score
  * Repair: verified fix found? exact (same code as before the fault) or different-but-passing?
  * time for each stage

Run from the fix-delivery folder:  .venv/bin/python scripts/benchmark_engine.py   (Windows: .venv\\Scripts\\python.exe)
"""
from __future__ import annotations

import ast
import json
import os
import random
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
_tmp = tempfile.mkdtemp(prefix="fd-bench-")
os.environ.update({"FD_IGNORE_DOTENV": "1", "STORAGE_DIR": str(Path(_tmp, "storage")), "AI_PROVIDER": "builtin",
                   "DATABASE_URL": f"sqlite:///{Path(_tmp, 'bench.db').as_posix()}", "TWIN_RUNNER": "local",
                   "SECRET_KEY": "bench-only-secret-key-0123456789-abcdefghij"})
sys.path.insert(0, str(BACKEND))

from app.services.localization import isolate_bug_regions  # noqa: E402
from app.services.pipeline import _failing_node_ids  # noqa: E402
from app.services.repair.operators import candidates_for_file  # noqa: E402
from app.services.repair.search import search_repair  # noqa: E402
from app.services.twin.engine import create_twin  # noqa: E402
from app.services.twin.runners import LocalRunner  # noqa: E402

PROJECTS = {"ShopKart": BACKEND / "demo_projects" / "shopkart",
            "MediReport": BACKEND / "tests" / "fixtures" / "medireport",
            "CityCare": BACKEND / "tests" / "fixtures" / "citycare"}
PER_PROJECT = int(os.environ.get("BENCH_PER_PROJECT", "16"))
SEED = 2026


def app_files(root: Path) -> list[str]:
    return sorted(p.relative_to(root).as_posix() for p in root.rglob("*.py")
                  if "tests" not in p.relative_to(root).parts and p.name != "__init__.py"
                  and "__pycache__" not in p.parts)


def executed_lines(root: Path) -> dict[str, set[int]]:
    twin = create_twin(root, LocalRunner())
    target = twin.test_dir or "."
    _, trace = twin.run_traced([target], ignore=["_fd_twin", ".deps"])
    lines: dict[str, set[int]] = {}
    for t in trace.get("tests", []):
        for f, ns in (t.get("lines") or {}).items():
            lines.setdefault(f, set()).update(int(n) for n in ns)
    shutil.rmtree(twin.workspace.parent, ignore_errors=True)
    return lines


def other_faults(rel: str, text: str, lines: set[int]) -> list[dict]:
    """Faults the engine has NO fix pattern for."""
    out = []
    tree = ast.parse(text)
    src = text.splitlines(keepends=True)
    for n in ast.walk(tree):
        if not hasattr(n, "lineno") or n.lineno not in lines or n.lineno != getattr(n, "end_lineno", -1):
            continue
        line = src[n.lineno - 1]
        indent = line[: len(line) - len(line.lstrip())]
        if isinstance(n, ast.Return) and n.value is not None:
            new = indent + "return None\n"
            out.append({"kind": "wrong return value (no pattern)", "line": n.lineno, "new_line": new})
        elif isinstance(n, ast.AugAssign) or (isinstance(n, ast.Expr) and isinstance(n.value, ast.Call)):
            out.append({"kind": "missing statement (no pattern)", "line": n.lineno, "new_line": indent + "pass\n"})
    for f in out:
        s = list(src)
        s[f["line"] - 1] = f["new_line"]
        f["source"] = "".join(s)
        f["file"] = rel
    return [f for f in out if _parses(f["source"])]


def _parses(t: str) -> bool:
    try:
        ast.parse(t)
        return True
    except SyntaxError:
        return False


def seed_faults(root: Path, rng: random.Random) -> list[dict]:
    covered = executed_lines(root)
    faults = []
    for rel in app_files(root):
        text = (root / rel).read_text(encoding="utf-8")
        lines = covered.get(rel, set())
        if not lines:
            continue
        for c in candidates_for_file(rel, text, {n: 1.0 for n in lines}):
            if c.pattern in ("wrong_variable", "swap_args", "missing_statement", "return_value"):
                continue  # crash-prone, or seeded separately below as faults with no direct fix pattern
            faults.append({"kind": c.info.title, "file": rel, "line": c.line, "source": c.new_source,
                           "fault": f"{c.after} (was {c.before})"})
        for f in other_faults(rel, text, lines):
            f["fault"] = f["new_line"].strip()
            faults.append(f)
    rng.shuffle(faults)
    # keep a mix: at most 4 of any one kind per project
    picked, per_kind = [], {}
    for f in faults:
        if per_kind.get(f["kind"], 0) >= 4:
            continue
        per_kind[f["kind"]] = per_kind.get(f["kind"], 0) + 1
        picked.append(f)
    return picked


class _DropPass(ast.NodeTransformer):
    def generic_visit(self, node):
        super().generic_visit(node)
        for field in ("body", "orelse", "finalbody"):
            body = getattr(node, field, None)
            if isinstance(body, list) and len(body) > 1:
                setattr(node, field, [s for s in body if not isinstance(s, ast.Pass)] or body[:1])
        return node


def same_code(a: str, b: str) -> bool:
    """Same program (formatting and redundant `pass` statements ignored)."""
    try:
        return ast.dump(_DropPass().visit(ast.parse(a))) == ast.dump(_DropPass().visit(ast.parse(b)))
    except SyntaxError:
        return False


def run_one(project: str, root: Path, fault: dict) -> dict:
    work = Path(tempfile.mkdtemp(prefix="fd-mut-"))
    proj = work / "p"
    shutil.copytree(root, proj, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
    original = (proj / fault["file"]).read_text(encoding="utf-8")
    (proj / fault["file"]).write_text(fault["source"], encoding="utf-8")
    row = {"project": project, "kind": fault["kind"], "file": fault["file"], "line": fault["line"],
           "fault": fault.get("fault", "")[:90]}
    t0 = time.monotonic()
    twin = create_twin(proj, LocalRunner())
    target = [twin.test_dir or "."]
    ignore = ["_fd_twin", ".deps"]
    reg = twin.run_pytest(target, ignore=ignore, label="regression-before")
    failing = _failing_node_ids(twin.workspace, reg)
    row["t_detect"] = round(time.monotonic() - t0, 2)
    if not failing:
        row["status"] = "not caught by the project's tests"
        shutil.rmtree(work, ignore_errors=True)
        return row
    row["failing_tests"] = len(failing)
    t1 = time.monotonic()
    _, trace = twin.run_traced(target, ignore=ignore)
    loc = isolate_bug_regions(twin.workspace, trace, [])
    row["t_localize"] = round(time.monotonic() - t1, 2)
    ranked = loc.ranked_lines
    bug = (fault["file"], fault["line"])
    scores = {(r["file"], r["line"]): r["score"] for r in ranked}
    if bug in scores:
        s = scores[bug]
        higher = sum(1 for v in scores.values() if v > s)
        equal = sum(1 for v in scores.values() if v == s)
        row["rank"] = higher + (equal + 1) / 2
        row["exam"] = round(row["rank"] / max(1, loc.app_lines_total), 4)
    else:
        row["rank"] = None
    row["top_region_hit"] = any(r.file == bug[0] and r.start <= bug[1] <= r.end for r in loc.regions[:1])
    row["top3_region_hit"] = any(r.file == bug[0] and r.start <= bug[1] <= r.end for r in loc.regions[:3])
    t2 = time.monotonic()
    repro = twin.run_pytest(failing, label="repro-before")
    sr = search_repair(twin, ranked, failing, target, ignore, reg, repro.duration, issue_text="")
    row["t_repair"] = round(time.monotonic() - t2, 2)
    row["tried"] = sr.tried
    if sr.found:
        exact = same_code(sr.found.new_source, original)
        row["patch"] = f"{sr.found.before} -> {sr.found.after}"
        row["chosen"] = {"pattern": sr.found.pattern, "tier": sr.found.tier, "line": sr.found.line,
                         "file": sr.found.file, "score": round(sr.found.score, 3)}
        row["alternatives"] = [{k: a.get(k) for k in ("file", "line", "pattern", "before", "after",
                                                      "behaviour_change", "size_delta")} for a in sr.alternatives]
        row["chosen_entry"] = next((e for e in sr.log if e.get("chosen")), None)
        row["confidence"] = sr.confidence
        row["confidence_reasons"] = sr.confidence_reasons
        row["top_score"] = max((r["score"] for r in ranked), default=0)
        row["status"] = "fixed (exact)" if exact else "fixed (different code, tests pass)"
    else:
        row["status"] = "no verified fix"
    row["t_total"] = round(time.monotonic() - t0, 2)
    shutil.rmtree(work, ignore_errors=True)
    return row


def main() -> None:
    rng = random.Random(SEED)
    rows = []
    only = [p for p in os.environ.get("BENCH_PROJECTS", "").split(",") if p]
    for name, root in PROJECTS.items():
        if only and name not in only:
            continue
        faults = seed_faults(root, rng)
        done = 0
        for f in faults:
            if done >= PER_PROJECT:
                break
            r = run_one(name, root, f)
            rows.append(r)
            if r["status"] != "not caught by the project's tests":
                done += 1
            print(json.dumps(r), flush=True)
    out = ROOT / os.environ.get("BENCH_OUT", "benchmark-results.json")
    out.write_text(json.dumps(rows, indent=1), encoding="utf-8")
    print("saved", out)


if __name__ == "__main__":
    main()
