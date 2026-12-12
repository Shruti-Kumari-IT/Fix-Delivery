"""Encrypted project vault.

A customer's uploaded code is never left on disk as plain files. After upload it is packed into one archive,
encrypted with a key that belongs to that project alone (Fernet: AES-128-CBC + HMAC-SHA256), and the plain
files are overwritten and removed. The project key itself is stored only in wrapped (encrypted) form.

When a repair job, scan or file view needs the code, `source_workspace()` decrypts it into a temporary folder
that is overwritten and removed as soon as the work ends. Destroying the project key ("crypto-shredding") makes
any copy of the archive that might survive on disk or in a backup permanently unreadable.
"""
from __future__ import annotations

import contextlib
import io
import os
import shutil
import uuid
import zipfile
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

from ..config import get_settings
from ..models import Project
from ..security import decrypt_secret, encrypt_secret
from .storage import project_dir

settings = get_settings()


class VaultError(RuntimeError):
    pass


def vault_file(project_id: int) -> Path:
    return Path(settings.storage_dir) / "projects" / str(project_id) / "source.enc"


def _work_root() -> Path:
    p = Path(settings.storage_dir) / "work"
    p.mkdir(parents=True, exist_ok=True)
    return p


def is_sealed(p: Project) -> bool:
    return bool(p.data_key_wrapped) and vault_file(p.id).exists()


def _fernet(p: Project) -> Fernet:
    key = decrypt_secret(p.data_key_wrapped) if p.data_key_wrapped else None
    if not key:
        raise VaultError("The encryption key for this project no longer exists; its data cannot be read.")
    return Fernet(key.encode())


# ---------------------------------------------------------------------------------------------- shredding
def shred_file(path: Path) -> int:
    """Overwrite a file with random bytes, then remove it. Returns the number of bytes removed.

    On SSDs the drive may keep old blocks internally, so overwriting is best effort; the real guarantee
    for vaulted data comes from destroying its encryption key.
    """
    try:
        if path.is_symlink():
            path.unlink()
            return 0
        size = path.stat().st_size
        with open(path, "r+b", buffering=0) as fh:
            remaining = size
            while remaining > 0:
                n = min(remaining, 1024 * 1024)
                fh.write(os.urandom(n))
                remaining -= n
            fh.flush()
            os.fsync(fh.fileno())
        path.unlink()
        return size
    except FileNotFoundError:
        return 0
    except OSError:
        with contextlib.suppress(OSError):
            os.chmod(path, 0o600)
            path.unlink()
        return 0


def shred_tree(root: Path) -> dict:
    """Shred every file under a folder and remove the folder. Returns {"files": n, "bytes": b}."""
    files = total = 0
    if not root.exists():
        return {"files": 0, "bytes": 0}
    if root.is_file():
        return {"files": 1, "bytes": shred_file(root)}
    for f in sorted(root.rglob("*"), reverse=True):
        if f.is_file() or f.is_symlink():
            total += shred_file(f)
            files += 1
    shutil.rmtree(root, ignore_errors=True)
    return {"files": files, "bytes": total}


# ---------------------------------------------------------------------------------------------- sealing
def seal(p: Project, root: Path | None = None) -> dict:
    """Encrypt the project's plain source folder into source.enc and shred the plain copy.

    The caller commits the session (a new wrapped key may have been created).
    """
    root = root or project_dir(p.id)
    if not root.exists():
        raise VaultError("Nothing to seal: the project has no source folder")
    if not p.data_key_wrapped:
        p.data_key_wrapped = encrypt_secret(Fernet.generate_key().decode())
    buf = io.BytesIO()
    count = 0
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in sorted(root.rglob("*")):
            if f.is_file() and not f.is_symlink():
                zf.write(f, f.relative_to(root).as_posix())
                count += 1
    token = _fernet(p).encrypt(buf.getvalue())
    out = vault_file(p.id)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    tmp.write_bytes(token)
    os.replace(tmp, out)
    shredded = shred_tree(root)
    return {"files": count, "encrypted_bytes": len(token), "plain_files_shredded": shredded["files"]}


@contextlib.contextmanager
def source_workspace(p: Project):
    """Yield a folder with the project's plain source code for the duration of one piece of work.

    Sealed projects are decrypted into a private temporary folder that is shredded afterwards.
    Unsealed projects (bundled demo apps, data from older versions) are used in place.
    """
    if not is_sealed(p):
        yield Path(p.storage_path) if p.storage_path else project_dir(p.id)
        return
    fernet = _fernet(p)
    try:
        data = fernet.decrypt(vault_file(p.id).read_bytes())
    except InvalidToken as e:
        raise VaultError("The encrypted project archive could not be decrypted") from e
    work = _work_root() / f"p{p.id}-{uuid.uuid4().hex[:10]}"
    work.mkdir(parents=True)
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            for info in zf.infolist():
                target = (work / info.filename).resolve()
                if not str(target).startswith(str(work.resolve()) + os.sep):
                    continue  # archive was written by us, but never trust paths
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info) as src, open(target, "wb") as dst:
                    shutil.copyfileobj(src, dst)
        del data
        yield work
    finally:
        shred_tree(work)


def destroy_key(p: Project) -> bool:
    """Crypto-shred: forget the project's key so the archive can never be decrypted again."""
    had = bool(p.data_key_wrapped)
    p.data_key_wrapped = None
    return had


# ---------------------------------------------------------------------------------------------- startup hygiene
def seal_legacy_sources(db, shred_work: bool = True) -> dict:
    """Run once at start-up so no customer code is left on disk in plain form.

    * Projects uploaded before the vault existed still have a plain ``source`` folder: encrypt them now.
    * Temporary decrypted work folders left behind by a crash or power cut are shredded.
    Bundled demo apps (outside the storage folder) are never touched.
    """
    storage_root = (Path(settings.storage_dir) / "projects").resolve()
    sealed, failed = 0, 0
    for p in db.query(Project).filter(Project.data_deleted_at.is_(None)).all():
        if is_sealed(p):
            continue
        root = project_dir(p.id)
        try:
            inside = root.exists() and str(root.resolve()).startswith(str(storage_root) + os.sep)
        except OSError:
            inside = False
        if not inside:
            continue
        try:
            seal(p, root)
            db.commit()
            sealed += 1
        except Exception:  # noqa: BLE001 - one bad project must not stop the server
            db.rollback()
            failed += 1
    leftovers = 0
    work = Path(settings.storage_dir) / "work"
    if shred_work and work.exists():
        for d in work.iterdir():
            if d.is_dir():
                shred_tree(d)
                leftovers += 1
    return {"sealed": sealed, "failed": failed, "work_folders_shredded": leftovers}
