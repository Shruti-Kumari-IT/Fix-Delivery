"""Demonstration-mode AI provider.

This provider makes NO network calls and NO external AI API calls. It is a deterministic, rule-based engine
with a small knowledge base of bug recipes covering the bundled ShopKart demo scenarios (and simple
variations of them). Every edit it proposes is computed against the real file contents and is then
applied and verified by real pytest runs inside the Error Twin, exactly like a cloud-AI-generated fix.

For code outside its recipes it reports honestly that it cannot reproduce the issue, and the job is
marked NEEDS_INVESTIGATION.
"""
from __future__ import annotations

import difflib
import re

from .base import AIProvider, Analysis, Edit, FixProposal, ProviderError, ReproTest
from .context import IssueContext, function_source

DEMO_NOTE = "Produced by the built-in offline rule engine. No external AI API call was made."


def _module_of(rel: str) -> str:
    return rel[:-3].replace("/", ".") if rel.endswith(".py") else rel


def _find_file(ctx: IssueContext, needle: str) -> str | None:
    for rel, src in ctx.relevant_files.items():
        if needle in src:
            return rel
    for rel in ctx.file_list:
        if rel.endswith(".py"):
            p = ctx.project_root / rel
            try:
                if needle in p.read_text(encoding="utf-8", errors="replace"):
                    return rel
            except OSError:
                continue
    return None


def _read(ctx: IssueContext, rel: str) -> str:
    return (ctx.project_root / rel).read_text(encoding="utf-8", errors="replace")


class Recipe:
    key = ""

    def matches(self, ctx: IssueContext) -> bool: ...
    def analysis(self, ctx: IssueContext) -> Analysis: ...
    def repro(self, ctx: IssueContext) -> str: ...
    def fix(self, ctx: IssueContext) -> FixProposal: ...


class PercentDiscountRecipe(Recipe):
    """Percentage discount subtracted as an absolute amount."""

    key = "percent_discount"
    BUG = re.compile(r"^(?P<indent>\s*)(?P<var>\w+)\s*=\s*(?P<base>\w+)\s*-\s*(?P<pct>\w*percent\w*)\s*$", re.M)

    def _locate(self, ctx):
        for rel in list(ctx.relevant_files) + [f for f in ctx.file_list if f.endswith(".py")]:
            src = _read(ctx, rel)
            m = self.BUG.search(src)
            if m:
                return rel, src, m
        return None

    def matches(self, ctx):
        t = ctx.combined_text.lower()
        return "discount" in t and ("total" in t or "cart" in t) and self._locate(ctx) is not None

    def analysis(self, ctx):
        rel, src, m = self._locate(ctx)
        fn = next((f for f in ctx.functions.get(rel, []) if "total" in f), "cart_total")
        return Analysis(
            error_summary="The cart total endpoint returns the wrong amount when a percentage discount is applied.",
            root_cause=f"`{fn}` in {rel} subtracts `{m['pct']}` from the subtotal as if it were rupees, "
                       f"instead of reducing the subtotal by that percentage.",
            explanation="A 10% discount on a Rs 2000 cart should give Rs 1800, but the code computes 2000 - 10 = 1990. "
                        "The discount value is a percentage, so it has to be converted before it is applied.",
            affected_files=[rel, _find_file(ctx, "cart_total(") or rel],
            affected_functions=[fn],
            proposed_solution=f"Compute `{m['base']} * (1 - {m['pct']} / 100)` instead of `{m['base']} - {m['pct']}`.",
            potential_risks=["Any client that compensated for the wrong value will now see a different total.",
                             "Rounding behaviour should stay at 2 decimal places."],
            recommended_tests=["10% discount on a Rs 2000 cart returns 1800.0",
                               "0% discount returns the subtotal unchanged",
                               "The HTTP endpoint returns the discounted total"],
            complexity="low", confidence=0.86, raw={"recipe": self.key, "note": DEMO_NOTE},
        )

    def repro(self, ctx):
        rel, _, _ = self._locate(ctx)
        mod = _module_of(rel)
        main = _find_file(ctx, "FastAPI(")
        endpoint = ""
        if main:
            endpoint = f'''

def test_fd_reproduces_wrong_total_from_endpoint():
    from fastapi.testclient import TestClient
    from {_module_of(main)} import app

    r = TestClient(app).post(
        "/cart/total",
        json={{"items": [{{"sku": "TEA-500", "qty": 3}}, {{"sku": "GHEE-1L", "qty": 1}}], "discount_percent": 10}},
    )
    assert r.status_code == 200
    assert r.json()["total"] == 1800.0
'''
        return f'''"""Fix Delivery reproduction test: percentage discount applied as an absolute amount."""
import {mod} as target


def test_fd_reproduces_percentage_discount():
    items = [{{"sku": "TEA-500", "qty": 3}}, {{"sku": "GHEE-1L", "qty": 1}}]  # Rs 2000 cart
    assert target.cart_total(items, 10) == 1800.0
    assert target.cart_total(items, 0) == 2000.0
{endpoint}'''

    def fix(self, ctx):
        rel, src, m = self._locate(ctx)
        line = m.group(0)
        new = f"{m['indent']}{m['var']} = {m['base']} * (1 - {m['pct']} / 100)"
        return FixProposal(
            edits=[Edit(path=rel, search=line, replace=new)],
            explanation=f"Treat `{m['pct']}` as a percentage of the subtotal. {DEMO_NOTE}",
        )


class MissingColumnRecipe(Recipe):
    """SQL query references a column that does not exist in the schema (closest real column is used)."""

    key = "missing_column"

    def _locate(self, ctx):
        m = re.search(r"no such column:\s*([\w.]+)", ctx.error_log)
        if not m:
            return None
        col = m.group(1).split(".")[-1]
        schema_cols: list[str] = []
        for rel in [f for f in ctx.file_list if f.endswith((".py", ".sql"))]:
            src = _read(ctx, rel)
            for table in re.finditer(r"CREATE TABLE[^(]*\((.*?)\);", src, re.S | re.I):
                for line in table.group(1).splitlines():
                    w = re.match(r"\s*([A-Za-z_]\w*)\s+[A-Za-z]", line)
                    if w and w.group(1).upper() not in {"PRIMARY", "FOREIGN", "UNIQUE", "CONSTRAINT"}:
                        schema_cols.append(w.group(1))
        close = difflib.get_close_matches(col, schema_cols, n=1, cutoff=0.5)
        if not close:
            return None
        frame = next((f for f in reversed(ctx.frames) if f.project_file and re.search(rf"\b{col}\b", _read(ctx, f.project_file))), None)
        rel = frame.project_file if frame else _find_file(ctx, col)
        if not rel:
            return None
        src = _read(ctx, rel)
        fn = frame.function if frame else None
        body = function_source(src, fn) if fn else None
        if not body or not re.search(rf"\b{col}\b", body):
            return None
        return {"col": col, "fix_col": close[0], "rel": rel, "fn": fn, "body": body}

    def matches(self, ctx):
        return self._locate(ctx) is not None

    def analysis(self, ctx):
        d = self._locate(ctx)
        return Analysis(
            error_summary=f"Database query fails with `no such column: {d['col']}`.",
            root_cause=f"`{d['fn']}` in {d['rel']} selects and sorts by `{d['col']}`, but the table defines "
                       f"`{d['fix_col']}`. SQLite rejects the query, so the endpoint returns HTTP 500.",
            explanation="The code asks the database for a column name that was renamed or mistyped. "
                        "The schema uses a slightly different name, so every call to this query crashes.",
            affected_files=[d["rel"]], affected_functions=[d["fn"]],
            proposed_solution=f"Reference `{d['fix_col']}` in the query instead of `{d['col']}`.",
            potential_risks=["Callers that read the old key from the result rows must use the new key.",
                             "Confirm no migration renamed the column on purpose."],
            recommended_tests=["Order history returns rows for a user with orders",
                               "Rows are ordered newest first"],
            complexity="low", confidence=0.82, raw={"recipe": self.key, "note": DEMO_NOTE},
        )

    def repro(self, ctx):
        d = self._locate(ctx)
        mod = _module_of(d["rel"])
        src = _read(ctx, d["rel"])
        if "def create_order" not in src or "def connect" not in src:
            raise ProviderError("The demo recipe needs connect() and create_order() helpers to build synthetic rows.")
        return f'''"""Fix Delivery reproduction test: query references a missing column."""
import {mod} as target


def test_fd_reproduces_missing_column(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{{(tmp_path / 'fd_twin.db').as_posix()}}")
    conn = target.connect()
    target.create_order(conn, user_id=42, total=250.0)  # synthetic row
    target.create_order(conn, user_id=42, total=99.5)
    history = target.{d["fn"]}(conn, 42)
    assert len(history) == 2
    assert {{row["total"] for row in history}} == {{250.0, 99.5}}
'''

    def fix(self, ctx):
        d = self._locate(ctx)
        new_body = re.sub(rf"\b{d['col']}\b", d["fix_col"], d["body"])
        return FixProposal(
            edits=[Edit(path=d["rel"], search=d["body"], replace=new_body)],
            explanation=f"Use the schema's `{d['fix_col']}` column in `{d['fn']}`. {DEMO_NOTE}",
        )


class NoneInputRecipe(Recipe):
    """Optional input (e.g. coupon: null) used without a None check."""

    key = "none_input"

    def _locate(self, ctx):
        if "NoneType" not in ctx.error_log:
            return None
        for fr in reversed(ctx.frames):
            if not fr.project_file:
                continue
            src = _read(ctx, fr.project_file)
            body = function_source(src, fr.function)
            if not body:
                continue
            sig = re.match(r"\s*def\s+\w+\((.*?)\)\s*(->[^:]*)?:", body, re.S)
            if not sig:
                continue
            params = [p.split(":")[0].split("=")[0].strip() for p in sig.group(1).split(",")]
            optional = [p for p in params if p and re.search(rf"\b{p}\b", fr.code_line)]
            first_param = params[0] if params else None
            if not optional:
                continue
            var = optional[0]
            bad_line = next((l for l in body.splitlines() if fr.code_line and l.strip() == fr.code_line), None)
            if not bad_line:
                continue
            return {"rel": fr.project_file, "fn": fr.function, "var": var, "bad_line": bad_line,
                    "passthrough": first_param if first_param != var else None, "body": body}
        return None

    def matches(self, ctx):
        d = self._locate(ctx)
        return d is not None and d["passthrough"] is not None

    def analysis(self, ctx):
        d = self._locate(ctx)
        return Analysis(
            error_summary=f"`{d['fn']}` crashes with {ctx.exception_type or 'TypeError'} when `{d['var']}` is null.",
            root_cause=f"`{d['fn']}` in {d['rel']} calls `{d['bad_line'].strip()}` without checking whether "
                       f"`{d['var']}` is None. The new app version sends `{d['var']}: null`, so the call raises.",
            explanation=f"The function assumes a {d['var']} is always present. When the request has no {d['var']} "
                        f"(null), Python cannot measure or clean it, so the whole checkout fails.",
            affected_files=[d["rel"]], affected_functions=[d["fn"], "checkout"],
            proposed_solution=f"Return the amount unchanged when `{d['var']}` is empty or None, before using it.",
            potential_risks=["Empty-string values are treated the same as null.",
                             "Behaviour for valid values must stay identical."],
            recommended_tests=[f"`{d['fn']}` with {d['var']}=None returns the original amount",
                               "Checkout endpoint accepts a null value",
                               "Known values still apply correctly"],
            complexity="low", confidence=0.9, raw={"recipe": self.key, "note": DEMO_NOTE},
        )

    def repro(self, ctx):
        d = self._locate(ctx)
        mod = _module_of(d["rel"])
        main = _find_file(ctx, "FastAPI(")
        endpoint = ""
        if main and "/checkout" in _read(ctx, main):
            endpoint = f'''

def test_fd_checkout_accepts_null_{d["var"]}():
    """Runs the real endpoint; the payment gateway is served by the Error Twin's mock."""
    from fastapi.testclient import TestClient
    from {_module_of(main)} import app

    r = TestClient(app).post(
        "/checkout",
        json={{"user_id": 3, "items": [{{"sku": "SOAP-4P", "qty": 2}}], "{d["var"]}": None}},
    )
    assert r.status_code == 200, r.text
    assert r.json()["total"] == 320.0
'''
        return f'''"""Fix Delivery reproduction test: null {d["var"]} crashes {d["fn"]}."""
import {mod} as target


def test_fd_reproduces_null_{d["var"]}():
    assert target.{d["fn"]}(809.1, None) == 809.1
{endpoint}'''

    def fix(self, ctx):
        d = self._locate(ctx)
        indent = re.match(r"\s*", d["bad_line"]).group(0)
        guard = (f"{indent}if not {d['var']}:\n{indent}    return round({d['passthrough']}, 2)\n")
        return FixProposal(
            edits=[Edit(path=d["rel"], search=d["bad_line"] + "\n", replace=guard + d["bad_line"] + "\n")],
            explanation=f"Guard against a missing `{d['var']}` before it is used. {DEMO_NOTE}",
        )


RECIPES: list[Recipe] = [NoneInputRecipe(), MissingColumnRecipe(), PercentDiscountRecipe()]


class MockProvider(AIProvider):
    name = "mock"
    model = "fixdelivery-rules-v1"
    is_mock = True

    def _recipe(self, ctx: IssueContext) -> Recipe | None:
        for r in RECIPES:
            try:
                if r.matches(ctx):
                    return r
            except (OSError, ProviderError):
                continue
        return None

    def has_recipe(self, ctx: IssueContext) -> bool:
        return self._recipe(ctx) is not None

    def analyze(self, ctx: IssueContext) -> Analysis:
        r = self._recipe(ctx)
        if r:
            return r.analysis(ctx)
        last = next((f for f in reversed(ctx.frames) if f.project_file), None)
        where = f"{last.project_file}:{last.line} in `{last.function}`" if last else "an unknown location"
        return Analysis(
            error_summary=f"{ctx.exception_type or 'Error'}: {ctx.exception_message or ctx.title}",
            root_cause=f"The failure surfaces at {where}. The root cause is located next by Bug Region "
                       "Isolation and confirmed only if a candidate fix passes the tests.",
            explanation="Built-in engine (no AI service, no cost): the failing test is traced line by line, the "
                        "suspicious lines are ranked, and known fix patterns are tried on them inside the Error "
                        "Twin. A fix is kept only if the failing test passes and every existing test still passes.",
            affected_files=[last.project_file] if last else list(ctx.relevant_files)[:3],
            affected_functions=[last.function] if last else [],
            proposed_solution="Search for a verified single-change fix on the isolated bug region.",
            potential_risks=["Until a fix is verified this analysis is a hypothesis."],
            recommended_tests=["A test that triggers the reported error"],
            complexity="unknown", confidence=0.15, raw={"recipe": None, "note": DEMO_NOTE},
        )

    def generate_reproduction_test(self, ctx, analysis, test_module_path):
        r = self._recipe(ctx)
        if not r:
            raise ProviderError(
                "The built-in engine could not synthesise a reproduction test for this issue. "
                "It only knows the bundled demo bug patterns. Configure ANTHROPIC_API_KEY for real AI reproduction, "
                "or add a stack trace and steps to reproduce."
            )
        return ReproTest(content=r.repro(ctx), explanation=f"Reproduction test from the '{r.key}' recipe. {DEMO_NOTE}")

    def generate_fix(self, ctx, analysis, repro, failing_output, previous_attempt=""):
        r = self._recipe(ctx)
        if not r:
            raise ProviderError("The built-in engine has no fix recipe for this issue.")
        return r.fix(ctx)
