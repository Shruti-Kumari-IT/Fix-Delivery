"""Split Python source into code blocks ("paragraphs") with the AST, without executing anything.

Each function body is partitioned into leaf blocks:
  * every compound statement (if / for / while / with / try / match) is one block, and is split
    further when it is long, so a block stays small enough to read at a glance;
  * consecutive simple statements (assignments, calls, returns ...) are merged into one block.
Module-level code outside functions is partitioned the same way.
"""
from __future__ import annotations

import ast
from dataclasses import dataclass

COMPOUND = (ast.If, ast.For, ast.AsyncFor, ast.While, ast.With, ast.AsyncWith, ast.Try)
if hasattr(ast, "TryStar"):
    COMPOUND = COMPOUND + (ast.TryStar,)
if hasattr(ast, "Match"):
    COMPOUND = COMPOUND + (ast.Match,)
FUNCS = (ast.FunctionDef, ast.AsyncFunctionDef)
MAX_BLOCK_LINES = 12


@dataclass
class Block:
    file: str
    function: str          # qualified name, e.g. "Cart.total" or "<module>"
    kind: str              # "statements" | "if" | "for" | ...
    start: int
    end: int

    @property
    def size(self) -> int:
        return self.end - self.start + 1

    def contains(self, line: int) -> bool:
        return self.start <= line <= self.end


def _kind(node: ast.stmt) -> str:
    return type(node).__name__.lower().replace("async", "")


def _children_bodies(node: ast.stmt) -> list[list[ast.stmt]]:
    bodies = []
    for name in ("body", "orelse", "finalbody"):
        b = getattr(node, name, None)
        if isinstance(b, list) and b and isinstance(b[0], ast.stmt):
            bodies.append(b)
    for h in getattr(node, "handlers", []) or []:
        bodies.append(h.body)
    for c in getattr(node, "cases", []) or []:
        bodies.append(c.body)
    return bodies


def _partition(stmts: list[ast.stmt], file: str, func: str, out: list[Block]) -> None:
    run: list[ast.stmt] = []

    def flush():
        if run:
            out.append(Block(file, func, "statements", run[0].lineno, run[-1].end_lineno or run[-1].lineno))
            run.clear()

    for st in stmts:
        if isinstance(st, FUNCS + (ast.ClassDef,)):
            flush()  # nested definitions are handled by the caller's walk
            continue
        if isinstance(st, COMPOUND):
            flush()
            end = st.end_lineno or st.lineno
            if end - st.lineno + 1 > MAX_BLOCK_LINES:
                # long compound statement: keep its header line as a block, split its bodies
                first_body_line = min(b[0].lineno for b in _children_bodies(st)) if _children_bodies(st) else end + 1
                out.append(Block(file, func, _kind(st), st.lineno, max(st.lineno, first_body_line - 1)))
                for body in _children_bodies(st):
                    _partition(body, file, func, out)
            else:
                out.append(Block(file, func, _kind(st), st.lineno, end))
        else:
            run.append(st)
    flush()


def split_blocks(source: str, file: str) -> list[Block]:
    """Return the leaf blocks of a source file. Unparseable files yield no blocks."""
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return []
    blocks: list[Block] = []

    def walk(body: list[ast.stmt], prefix: str) -> None:
        for st in body:
            if isinstance(st, ast.ClassDef):
                walk(st.body, f"{prefix}{st.name}.")
            elif isinstance(st, FUNCS):
                name = f"{prefix}{st.name}"
                _partition(st.body, file, name, blocks)
                walk(st.body, f"{name}.")  # nested functions / classes

    _partition(tree.body, file, "<module>", blocks)
    walk(tree.body, "")
    blocks.sort(key=lambda b: (b.start, b.end))
    return blocks


def function_spans(source: str) -> dict[str, tuple[int, int]]:
    """Qualified function name -> (first line, last line)."""
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return {}
    spans: dict[str, tuple[int, int]] = {}

    def walk(body, prefix):
        for st in body:
            if isinstance(st, ast.ClassDef):
                walk(st.body, f"{prefix}{st.name}.")
            elif isinstance(st, FUNCS):
                spans[f"{prefix}{st.name}"] = (st.lineno, st.end_lineno or st.lineno)
                walk(st.body, f"{prefix}{st.name}.")

    walk(tree.body, "")
    return spans
