"""Build the code context an AI provider sees for an issue: stack frames, relevant files, symbols."""
from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field
from pathlib import Path

from ..storage import is_secret_file, iter_source_files, read_text

FRAME_RE = re.compile(r'File "(?P<file>[^"]+)", line (?P<line>\d+), in (?P<func>[\w<>]+)')
EXC_RE = re.compile(r"^(?P<type>[A-Za-z_][\w.]*(Error|Exception|Exit|Interrupt|Warning)):\s*(?P<msg>.*)$", re.M)
ROUTE_RE = re.compile(r"\b(GET|POST|PUT|PATCH|DELETE)?\s*(/[A-Za-z0-9_\-/{}]+)")


@dataclass
class Frame:
    raw_file: str
    line: int
    function: str
    project_file: str | None = None
    code_line: str = ""


@dataclass
class IssueContext:
    title: str
    description: str
    error_log: str
    category: str
    severity: str
    project_root: Path
    framework: str
    frames: list[Frame] = field(default_factory=list)
    exception_type: str = ""
    exception_message: str = ""
    routes: list[str] = field(default_factory=list)
    relevant_files: dict[str, str] = field(default_factory=dict)  # rel path -> content
    file_list: list[str] = field(default_factory=list)
    functions: dict[str, list[str]] = field(default_factory=dict)  # rel path -> function names
    test_dir: str = ""
    bug_regions: str = ""  # isolated code blocks from Bug Region Isolation (fault localization)
    region_files: list[str] = field(default_factory=list)

    @property
    def combined_text(self) -> str:
        return f"{self.title}\n{self.description}\n{self.error_log}"


def _map_to_project(raw: str, files: list[str]) -> str | None:
    norm = raw.replace("\\", "/")
    best = None
    for rel in files:
        if norm.endswith("/" + rel) or norm == rel:
            if best is None or len(rel) > len(best):
                best = rel
    return best


def _functions_in(source: str) -> list[str]:
    try:
        tree = ast.parse(source)  # parse only; never executed
    except SyntaxError:
        return []
    return [n.name for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]


def function_source(source: str, name: str) -> str | None:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return None
    for n in ast.walk(tree):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == name:
            return ast.get_source_segment(source, n)
    return None


def build_context(
    project_root: Path, framework: str, title: str, description: str, error_log: str,
    category: str, severity: str, max_files: int = 8, char_budget: int = 60_000,
) -> IssueContext:
    ctx = IssueContext(
        title=title, description=description, error_log=error_log, category=category,
        severity=severity, project_root=project_root, framework=framework,
    )
    py_files = [p.relative_to(project_root).as_posix() for p in iter_source_files(project_root, {".py"})]
    py_files = [f for f in py_files if not is_secret_file(f)]
    ctx.file_list = [p.relative_to(project_root).as_posix() for p in iter_source_files(project_root)
                     if not is_secret_file(p.relative_to(project_root).as_posix())][:400]
    for d in ("tests", "test"):
        if (project_root / d).is_dir():
            ctx.test_dir = d
            break

    text = ctx.combined_text
    for m in FRAME_RE.finditer(text):
        rel = _map_to_project(m["file"], py_files)
        fr = Frame(raw_file=m["file"], line=int(m["line"]), function=m["func"], project_file=rel)
        if rel:
            lines = read_text(project_root / rel).splitlines()
            if 0 < fr.line <= len(lines):
                fr.code_line = lines[fr.line - 1].strip()
        ctx.frames.append(fr)
    excs = list(EXC_RE.finditer(error_log))
    if excs:
        ctx.exception_type = excs[-1]["type"]
        ctx.exception_message = excs[-1]["msg"].strip()
    ctx.routes = sorted({m.group(2) for m in ROUTE_RE.finditer(text) if len(m.group(2)) > 1})[:10]

    # Rank files: traceback frames first (deepest last frame most important), then route/keyword hits.
    ranked: list[str] = []
    for fr in reversed(ctx.frames):
        if fr.project_file and fr.project_file not in ranked:
            ranked.append(fr.project_file)
    words = {w.lower() for w in re.findall(r"[A-Za-z_]{5,}", text)}
    scores: dict[str, int] = {}
    for rel in py_files:
        if rel in ranked:
            continue
        src = read_text(project_root / rel)
        s = sum(3 for r in ctx.routes if r.split("{")[0].rstrip("/") and r.split("{")[0].rstrip("/") in src)
        funcs = _functions_in(src)
        s += sum(2 for f in funcs if f.lower() in words)
        if s:
            scores[rel] = s
    ranked += sorted(scores, key=lambda r: -scores[r])
    # Include files the main module imports from (e.g. app/main.py -> app/pricing.py) via the ranking above.
    used = 0
    for rel in ranked[:max_files]:
        src = read_text(project_root / rel)
        if used + len(src) > char_budget:
            src = src[: max(0, char_budget - used)]
        ctx.relevant_files[rel] = src
        ctx.functions[rel] = _functions_in(src)
        used += len(src)
        if used >= char_budget:
            break
    return ctx
