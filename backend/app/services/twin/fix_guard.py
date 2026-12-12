"""Safeguards applied to every AI-proposed change before it touches the twin workspace.

Rules (from the Fix Delivery business plan): at most N files and M changed lines, only existing
non-test source files, no dependency/CI/agent-config edits, no newly introduced dangerous calls,
and the result must still parse as Python. Edits are exact search/replace operations.
"""
from __future__ import annotations

import ast
import difflib
import re
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from ...config import get_settings
from ..ai.base import Edit
from ..storage import UnsafeArchiveError, is_secret_file, safe_join

settings = get_settings()

PROTECTED_PATTERNS = [
    (re.compile(r"(^|/)(tests?|testing)/"), "test files cannot be modified by a fix"),
    (re.compile(r"(^|/)(test_[^/]*|[^/]*_test)\.py$"), "test files cannot be modified by a fix"),
    (re.compile(r"(^|/)conftest\.py$"), "test configuration cannot be modified"),
    (re.compile(r"(^|/)\.(github|gitlab|circleci)/|(^|/)\.gitlab-ci\.yml$|(^|/)Jenkinsfile$"), "CI configuration is protected"),
    (re.compile(r"(^|/)(requirements[^/]*\.txt|pyproject\.toml|setup\.py|setup\.cfg|Pipfile(\.lock)?|poetry\.lock)$"),
     "dependency files cannot be changed by a repair fix"),
    (re.compile(r"(^|/)(Dockerfile|docker-compose[^/]*\.ya?ml)$"), "container configuration is protected"),
    (re.compile(r"(^|/)(CLAUDE\.md|AGENTS\.md|\.cursorrules|\.claude/|\.cursor/|\.mcp\.json)"), "AI agent configuration is protected"),
    (re.compile(r"(^|/)_fd_twin/"), "twin infrastructure is protected"),
]
DANGEROUS = [
    (r"\bos\.system\s*\(", "os.system call"),
    (r"\bsubprocess\b", "subprocess usage"),
    (r"(?<![\w.])eval\s*\(", "eval()"),
    (r"(?<![\w.])exec\s*\(", "exec()"),
    (r"__import__\s*\(", "dynamic import"),
    (r"\bshutil\.rmtree\b", "recursive deletion"),
    (r"\bos\.(remove|unlink|rmdir|removedirs)\s*\(", "file deletion"),
    (r"\bsocket\b", "raw socket usage"),
    (r"\bpickle\.loads?\b", "pickle deserialisation"),
    (r"\bctypes\b", "ctypes"),
    (r"https?://", "new URL / network endpoint"),
    (r"\bb64decode\b", "encoded payload"),
    (r"\bimport\s+(requests|httpx|urllib|aiohttp)\b|from\s+(requests|httpx|urllib|aiohttp)\b", "new network client import"),
    (r"\bos\.environ\b", "environment / credential access"),
]


class FixRejected(ValueError):
    pass


@dataclass
class AppliedChange:
    path: str
    before: str
    after: str
    diff: str
    added: int
    removed: int


def _check_path(rel: str, allow_dependency_files: bool) -> str:
    norm = rel.replace("\\", "/")
    while norm.startswith("./"):
        norm = norm[2:]
    norm = PurePosixPath(norm).as_posix()
    if is_secret_file(norm):
        raise FixRejected(f"{rel}: secret/credential files cannot be modified")
    for rx, why in PROTECTED_PATTERNS:
        if rx.search(norm):
            if allow_dependency_files and "dependency files" in why:
                continue
            raise FixRejected(f"{rel}: {why}")
    return norm


def unified_diff(path: str, before: str, after: str) -> str:
    return "".join(
        difflib.unified_diff(
            before.splitlines(keepends=True), after.splitlines(keepends=True),
            fromfile=f"a/{path}", tofile=f"b/{path}",
        )
    )


def validate_and_apply(workspace: Path, edits: list[Edit], allow_dependency_files: bool = False) -> list[AppliedChange]:
    if not edits:
        raise FixRejected("the proposal contains no edits")
    by_file: dict[str, list[Edit]] = {}
    for e in edits:
        by_file.setdefault(_check_path(e.path, allow_dependency_files), []).append(e)
    if len(by_file) > settings.max_fix_files:
        raise FixRejected(f"fix touches {len(by_file)} files; the limit is {settings.max_fix_files}")

    planned: list[AppliedChange] = []
    total_changed = 0
    for rel, file_edits in by_file.items():
        try:
            target = safe_join(workspace, rel)
        except UnsafeArchiveError as e:
            raise FixRejected(str(e)) from e
        if not target.is_file():
            raise FixRejected(f"{rel}: only existing files can be modified")
        before = target.read_text(encoding="utf-8")
        after = before
        for e in file_edits:
            if not e.search:
                raise FixRejected(f"{rel}: empty search text")
            count = after.count(e.search)
            if count != 1:
                raise FixRejected(f"{rel}: search text must match exactly once (matched {count} times)")
            after = after.replace(e.search, e.replace, 1)
        if after == before:
            raise FixRejected(f"{rel}: edit produces no change")
        if rel.endswith(".py"):
            try:
                ast.parse(after)  # syntax check only; nothing is executed here
            except SyntaxError as err:
                raise FixRejected(f"{rel}: fixed file does not parse ({err.msg} line {err.lineno})") from err
            for rx, label in DANGEROUS:
                if len(re.findall(rx, after)) > len(re.findall(rx, before)):
                    raise FixRejected(f"{rel}: fix introduces a blocked pattern ({label})")
        diff = unified_diff(rel, before, after)
        added = sum(1 for l in diff.splitlines() if l.startswith("+") and not l.startswith("+++"))
        removed = sum(1 for l in diff.splitlines() if l.startswith("-") and not l.startswith("---"))
        total_changed += added + removed
        planned.append(AppliedChange(rel, before, after, diff, added, removed))
    if total_changed > settings.max_fix_changed_lines:
        raise FixRejected(f"fix changes {total_changed} lines; the limit is {settings.max_fix_changed_lines}")

    # All checks passed: write the changes (inside the twin workspace only).
    for ch in planned:
        safe_join(workspace, ch.path).write_text(ch.after, encoding="utf-8")
    return planned


def revert(workspace: Path, changes: list[AppliedChange]) -> None:
    for ch in changes:
        safe_join(workspace, ch.path).write_text(ch.before, encoding="utf-8")


REPRO_BLOCKED = [
    (r"\bos\.system\s*\(", "os.system"), (r"\bsubprocess\b", "subprocess"), (r"\bshutil\.rmtree\b", "rmtree"),
    (r"(?<![\w.])eval\s*\(", "eval"), (r"(?<![\w.])exec\s*\(", "exec"), (r"\bsocket\b", "socket"),
    (r"\bctypes\b", "ctypes"), (r"https?://(?!testserver|localhost|127\.0\.0\.1)", "external URL"),
]


def validate_repro_test(content: str) -> None:
    if len(content) > 30_000:
        raise FixRejected("reproduction test is too large")
    try:
        tree = ast.parse(content)
    except SyntaxError as e:
        raise FixRejected(f"reproduction test does not parse: {e.msg}") from e
    if not any(isinstance(n, ast.FunctionDef) and n.name.startswith("test") for n in ast.walk(tree)):
        raise FixRejected("reproduction test defines no test functions")
    for rx, label in REPRO_BLOCKED:
        if re.search(rx, content):
            raise FixRejected(f"reproduction test uses a blocked construct ({label})")
