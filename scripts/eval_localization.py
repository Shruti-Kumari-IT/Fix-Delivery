"""Evaluate Bug Region Isolation on the seeded ShopKart bugs (for the report, thesis and paper).

For each scenario it builds a real Error Twin, writes the reproduction test, traces every test, and
reports for each SBFL formula:
  * rank of the real bug line among all scored lines (1 = best)
  * EXAM score = share of executed application lines a developer would read before reaching the bug
  * whether the top-ranked block (region) contains the bug
  * how much application code was set aside

Run from the fix-delivery folder:
    .venv\\Scripts\\python.exe scripts\\eval_localization.py        (Windows)
    .venv/bin/python scripts/eval_localization.py                     (Linux / macOS)
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
_tmp = tempfile.mkdtemp(prefix="fd-eval-")
os.environ.update({"FD_IGNORE_DOTENV": "1", "STORAGE_DIR": str(Path(_tmp, "storage")), "AI_PROVIDER": "mock",
                   "DATABASE_URL": f"sqlite:///{Path(_tmp, 'eval.db').as_posix()}", "TWIN_RUNNER": "local",
                   "SECRET_KEY": "eval-only-secret-key-0123456789-abcdefghij"})
sys.path.insert(0, str(BACKEND))

from app.services.ai.context import build_context  # noqa: E402
from app.services.ai.mock_provider import MockProvider  # noqa: E402
from app.services.demo_scenarios import SCENARIOS  # noqa: E402
from app.services.localization import FORMULAS, isolate_bug_regions, line_spectra, score_lines  # noqa: E402
from app.services.twin.engine import create_twin  # noqa: E402
from app.services.twin.runners import LocalRunner  # noqa: E402

DEMO = BACKEND / "demo_projects" / "shopkart"
BUG_LINES = {"wrong-response": ("app/pricing.py", 32), "database-error": ("app/db.py", 46),
             "invalid-input": ("app/pricing.py", 38)}


def rank_of(scores: dict, bug: tuple[str, int]) -> tuple[float, int]:
    """Average rank of the bug line (ties share the mean position, the standard SBFL convention)."""
    if bug not in scores:
        return float("nan"), len(scores)
    s = scores[bug]
    higher = sum(1 for v in scores.values() if v > s)
    equal = sum(1 for v in scores.values() if v == s)
    return higher + (equal + 1) / 2, len(scores)


def main() -> None:
    provider = MockProvider()
    rows = []
    for sc in SCENARIOS:
        key = sc["key"]
        ctx = build_context(DEMO, "fastapi", sc["title"], sc["description"], sc["error_log"], sc["category"], sc["severity"])
        analysis = provider.analyze(ctx)
        twin = create_twin(DEMO, LocalRunner())
        repro_rel = f"{twin.test_dir}/test_fd_reproduction.py"
        repro = provider.generate_reproduction_test(ctx, analysis, repro_rel)
        (twin.workspace / repro_rel).write_text(repro.content, encoding="utf-8")
        run, trace = twin.run_traced([twin.test_dir], ignore=["_fd_twin", ".deps"])
        spectra, nf, np_ = line_spectra(trace.get("tests", []))
        for formula in FORMULAS:
            scores = {k: v for k, v in score_lines(spectra, formula).items()}
            rank, n = rank_of(scores, BUG_LINES[key])
            res = isolate_bug_regions(twin.workspace, trace, [(f.project_file, f.line) for f in ctx.frames if f.project_file],
                                      formula=formula)
            top = res.regions[0] if res.regions else None
            f, ln = BUG_LINES[key]
            hit = bool(top and top.file == f and top.start <= ln <= top.end)
            rows.append((key, formula, nf, np_, rank, n, rank / n if n else float("nan"), hit, res.reduction_pct))
        twin.destroy("eval")

    head = f"{'scenario':<16}{'formula':<11}{'fail':>5}{'pass':>5}{'rank':>7}{'lines':>7}{'EXAM':>7}  {'top-1 region':<13}{'code set aside':>15}"
    print(head)
    print("-" * len(head))
    for key, formula, nf, np_, rank, n, exam, hit, red in rows:
        print(f"{key:<16}{formula:<11}{nf:>5}{np_:>5}{rank:>7.1f}{n:>7}{exam:>7.2f}  {('yes' if hit else 'no'):<13}{red:>14.1f}%")
    print()
    for formula in FORMULAS:
        sub = [r for r in rows if r[1] == formula]
        print(f"{formula:<10} top-1 region accuracy {sum(r[7] for r in sub)}/{len(sub)}, "
              f"mean EXAM {sum(r[6] for r in sub) / len(sub):.3f}")


if __name__ == "__main__":
    main()
