"""Secure handling of customer source code: ZIP extraction, path safety, project inspection.

Uploaded code is treated as untrusted data. It is never imported or executed by the platform;
it is only read as text, scanned statically, and copied into isolated Error Twins.
"""
from __future__ import annotations

import os
import re
import shutil
import stat
import zipfile
from pathlib import Path, PurePosixPath

from ..config import BACKEND_DIR, get_settings

settings = get_settings()

DEMO_ROOT = BACKEND_DIR / "demo_projects"

IGNORED_DIRS = {
    ".git", "__pycache__", ".venv", "venv", "env", "node_modules", ".mypy_cache",
    ".pytest_cache", ".tox", "dist", "build", ".idea", ".vscode", ".fixdelivery_twin",
}
# Files that must never be copied into a twin or shown to the AI (secrets / credentials).
SECRET_FILE_PATTERNS = [
    re.compile(p, re.I)
    for p in [
        r"(^|/)\.env(\..*)?$", r"\.pem$", r"\.key$", r"\.p12$", r"\.pfx$", r"(^|/)id_rsa",
        r"(^|/)id_ed25519", r"credentials(\.json)?$", r"(^|/)\.netrc$", r"(^|/)\.pypirc$",
        r"secrets?\.(ya?ml|json|toml)$", r"\.sqlite3?$", r"\.db$", r"(^|/)\.aws/", r"(^|/)\.ssh/",
    ]
]
TEXT_EXTENSIONS = {
    ".py", ".txt", ".md", ".toml", ".cfg", ".ini", ".json", ".yaml", ".yml", ".html", ".jinja",
    ".jinja2", ".j2", ".sql", ".rst", ".csv", ".lock", ".in",
}


class UnsafeArchiveError(ValueError):
    pass


def project_dir(project_id: int) -> Path:
    return Path(settings.storage_dir) / "projects" / str(project_id) / "source"


def is_secret_file(rel_path: str) -> bool:
    return any(p.search(rel_path) for p in SECRET_FILE_PATTERNS)


def safe_join(root: Path, rel: str) -> Path:
    """Join a relative path to root, refusing traversal, absolute paths and drive letters."""
    if not rel or "\x00" in rel:
        raise UnsafeArchiveError("empty or invalid path")
    norm = rel.replace("\\", "/")
    p = PurePosixPath(norm)
    if p.is_absolute() or re.match(r"^[a-zA-Z]:", norm) or any(part == ".." for part in p.parts):
        raise UnsafeArchiveError(f"unsafe path: {rel}")
    target = (root / Path(*p.parts)).resolve()
    root_resolved = root.resolve()
    if target != root_resolved and root_resolved not in target.parents:
        raise UnsafeArchiveError(f"path escapes root: {rel}")
    return target


def extract_zip_safely(zip_path: Path, dest: Path) -> dict:
    """Extract a ZIP with protection against zip-slip, zip bombs, symlinks and secret files."""
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    max_total = settings.max_archive_uncompressed_mb * 1024 * 1024
    skipped: list[str] = []
    extracted = 0
    total = 0
    try:
        zf = zipfile.ZipFile(zip_path)
    except zipfile.BadZipFile as e:
        raise UnsafeArchiveError("not a valid ZIP archive") from e
    with zf:
        infos = zf.infolist()
        if len(infos) > settings.max_archive_files:
            raise UnsafeArchiveError(f"archive has too many entries ({len(infos)})")
        # Strip a single common top-level folder (e.g. "myproject-main/").
        names = [i.filename.replace("\\", "/") for i in infos if not i.is_dir()]
        prefix = ""
        tops = {n.split("/", 1)[0] for n in names if "/" in n}
        if len(tops) == 1 and all("/" in n for n in names):
            prefix = tops.pop() + "/"
        for info in infos:
            name = info.filename.replace("\\", "/")
            if info.is_dir():
                continue
            # Reject symlinks stored in the archive (unix mode in external_attr).
            mode = (info.external_attr >> 16) & 0o170000
            if mode == stat.S_IFLNK:
                skipped.append(f"{name} (symlink)")
                continue
            rel = name[len(prefix):] if prefix and name.startswith(prefix) else name
            parts = PurePosixPath(rel).parts
            if any(part in IGNORED_DIRS for part in parts[:-1]):
                continue
            if is_secret_file(rel):
                skipped.append(f"{rel} (possible secret, excluded)")
                continue
            if info.file_size > 5 * 1024 * 1024:
                skipped.append(f"{rel} (file larger than 5 MB)")
                continue
            if info.compress_size and info.file_size / max(info.compress_size, 1) > 200:
                raise UnsafeArchiveError(f"suspicious compression ratio for {rel}")
            total += info.file_size
            if total > max_total:
                raise UnsafeArchiveError("archive exceeds the uncompressed size limit")
            target = safe_join(dest, rel)
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info) as src, open(target, "wb") as out:
                remaining = info.file_size + 1
                while True:
                    chunk = src.read(65536)
                    if not chunk:
                        break
                    remaining -= len(chunk)
                    if remaining < 0:
                        raise UnsafeArchiveError(f"{rel} is larger than declared")
                    out.write(chunk)
            os.chmod(target, 0o644)
            extracted += 1
    return {"extracted": extracted, "skipped": skipped, "bytes": total}


def copy_tree_filtered(src: Path, dest: Path) -> dict:
    """Copy a source tree, excluding VCS/venv folders and secret files."""
    copied, excluded = 0, []
    for root, dirs, files in os.walk(src):
        dirs[:] = [d for d in dirs if d not in IGNORED_DIRS]
        for f in files:
            full = Path(root) / f
            if full.is_symlink():
                excluded.append(str(full.relative_to(src)) + " (symlink)")
                continue
            rel = full.relative_to(src).as_posix()
            if is_secret_file(rel):
                excluded.append(rel + " (secret)")
                continue
            target = dest / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(full, target)
            copied += 1
    return {"copied": copied, "excluded": excluded}


def iter_source_files(root: Path, exts: set[str] | None = None):
    for dirpath, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in IGNORED_DIRS)
        for f in sorted(files):
            p = Path(dirpath) / f
            if p.is_symlink():
                continue
            if exts is None or p.suffix.lower() in exts:
                yield p


def read_text(path: Path, limit: int = 200_000) -> str:
    try:
        data = path.read_bytes()[:limit]
        return data.decode("utf-8", errors="replace")
    except OSError:
        return ""


def inspect_project(root: Path) -> dict:
    """Return framework, language, file and line counts for a project directory."""
    py_files = list(iter_source_files(root, {".py"}))
    lines = 0
    framework = "python"
    fw_scores = {"fastapi": 0, "flask": 0, "django": 0}
    for f in py_files:
        txt = read_text(f)
        lines += txt.count("\n")
        if re.search(r"^\s*(from fastapi|import fastapi)", txt, re.M):
            fw_scores["fastapi"] += 1
        if re.search(r"^\s*(from flask|import flask)", txt, re.M):
            fw_scores["flask"] += 1
        if re.search(r"^\s*(from django|import django)", txt, re.M):
            fw_scores["django"] += 1
    best = max(fw_scores, key=fw_scores.get)
    if fw_scores[best] > 0:
        framework = best
    all_files = list(iter_source_files(root))
    return {
        "language": "python" if py_files else "unknown",
        "framework": framework,
        "file_count": len(all_files),
        "python_files": len(py_files),
        "total_lines": lines,
        "has_tests": any("test" in f.name for f in py_files),
        "has_requirements": (root / "requirements.txt").exists() or (root / "pyproject.toml").exists(),
    }


def file_tree(root: Path, max_entries: int = 500) -> list[dict]:
    out = []
    for p in iter_source_files(root):
        rel = p.relative_to(root).as_posix()
        out.append({"path": rel, "size": p.stat().st_size})
        if len(out) >= max_entries:
            break
    return out
