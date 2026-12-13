"""Sandbox runners that execute commands inside an Error Twin.

DockerRunner  - real isolation: separate container, no network, CPU/memory/PID limits, read-only root
                filesystem, all capabilities dropped, non-root user. Required for uploaded customer code.
LocalRunner   - restricted subprocess for the platform's own bundled demo projects when Docker is not
                available: scrubbed environment, temporary home, socket-level network guard,
                resource limits (POSIX), hard timeout. It is NOT a security boundary for untrusted code.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from ...config import get_settings

settings = get_settings()


@dataclass
class RunResult:
    exit_code: int
    stdout: str
    duration: float
    timed_out: bool = False


def _truncate(s: str, limit: int = 40_000) -> str:
    return s if len(s) <= limit else s[: limit // 2] + "\n... [output truncated] ...\n" + s[-limit // 2 :]


class BaseRunner:
    name = "base"
    isolation = ""

    def run(self, workspace: Path, args: list[str], env: dict[str, str], timeout: int, network: bool = False) -> RunResult:
        raise NotImplementedError

    def destroy(self, twin_id: str) -> None:
        pass


class LocalRunner(BaseRunner):
    name = "local"
    isolation = "restricted local subprocess (demo projects only)"

    def run(self, workspace, args, env, timeout, network=False):
        home = workspace / ".twin_home"
        tmp = workspace / ".twin_tmp"
        home.mkdir(exist_ok=True)
        tmp.mkdir(exist_ok=True)
        clean_env = {
            "PATH": os.environ.get("PATH", ""),
            "HOME": str(home),
            "USERPROFILE": str(home),
            "TMPDIR": str(tmp),
            "TEMP": str(tmp),
            "TMP": str(tmp),
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONHASHSEED": "0",
            "PYTHONIOENCODING": "utf-8",
            "PYTHONNOUSERSITE": "1",
        }
        if os.name == "nt":  # Python on Windows needs these to start
            for k in ("SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT"):
                if k in os.environ:
                    clean_env[k] = os.environ[k]
        if network:  # dependency-install step only: honour proxy / index / CA settings of the host
            for k, v in os.environ.items():
                if k.upper() in ("HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "SSL_CERT_FILE", "REQUESTS_CA_BUNDLE",
                                 "PIP_INDEX_URL", "PIP_EXTRA_INDEX_URL", "PIP_CERT", "PIP_TRUSTED_HOST"):
                    clean_env[k] = v
        clean_env.update(env)
        # Inside the twin, paths are relative to the workspace (Docker mounts it at /twin).
        clean_env["FD_TWIN_DIR"] = str(workspace)
        pp = [str(workspace / "_fd_twin"), str(workspace / ".deps"), str(workspace)]
        clean_env["PYTHONPATH"] = os.pathsep.join(pp)

        preexec = None
        if os.name == "posix":
            import resource

            def preexec():  # pragma: no cover - runs in child
                os.setsid()
                mem = 1536 * 1024 * 1024
                try:
                    resource.setrlimit(resource.RLIMIT_AS, (mem, mem))
                except (ValueError, OSError):
                    pass
                resource.setrlimit(resource.RLIMIT_CPU, (timeout, timeout + 5))
                resource.setrlimit(resource.RLIMIT_FSIZE, (50 * 1024 * 1024, 50 * 1024 * 1024))

        cmd = [sys.executable if a == "{python}" else a for a in args]
        start = time.monotonic()
        try:
            proc = subprocess.run(
                cmd, cwd=workspace, env=clean_env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                timeout=timeout, preexec_fn=preexec, shell=False, stdin=subprocess.DEVNULL,
            )
            out = proc.stdout.decode("utf-8", errors="replace")
            return RunResult(proc.returncode, _truncate(out), time.monotonic() - start)
        except subprocess.TimeoutExpired as e:
            out = (e.stdout or b"").decode("utf-8", errors="replace")
            return RunResult(124, _truncate(out + f"\n[Error Twin] killed after {timeout}s timeout"), time.monotonic() - start, True)


class DockerRunner(BaseRunner):
    name = "docker"
    isolation = "Docker container (no network, resource limits, read-only rootfs, non-root, caps dropped)"

    def __init__(self, twin_id: str = ""):
        self.twin_id = twin_id

    @staticmethod
    def available() -> bool:
        if not shutil.which("docker"):
            return False
        try:
            r = subprocess.run(["docker", "info", "--format", "{{.ServerVersion}}"], capture_output=True, timeout=8)
            return r.returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            return False

    @staticmethod
    def image_present(image: str) -> bool:
        try:
            r = subprocess.run(["docker", "image", "inspect", image], capture_output=True, timeout=15)
            return r.returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            return False

    def run(self, workspace, args, env, timeout, network=False, tmp_size: str = "64m", cpus: str | None = None,
            memory: str | None = None):
        name = f"fdtwin-{self.twin_id or 'x'}-{int(time.time() * 1000) % 100000}"
        cmd = [
            "docker", "run", "--rm", "--name", name,
            "--network", "bridge" if network else "none",
            "--cpus", cpus or settings.twin_cpu_limit,
            "--memory", memory or settings.twin_memory_limit, "--memory-swap", memory or settings.twin_memory_limit,
            "--pids-limit", str(settings.twin_pids_limit),
            "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
            "--read-only", "--tmpfs", f"/tmp:rw,size={tmp_size},exec",
            "--user", "10001:10001",
            "-v", f"{workspace.resolve()}:/twin:rw",
            "-w", "/twin",
            "-e", "HOME=/twin/.twin_home", "-e", "TMPDIR=/tmp",
            "-e", "PYTHONPATH=/twin/_fd_twin:/twin/.deps:/twin",
            "-e", "FD_TWIN_DIR=/twin", "-e", "PYTHONDONTWRITEBYTECODE=1", "-e", "PYTHONHASHSEED=0",
            "--label", "fixdelivery.twin=1",
        ]
        for k, v in env.items():
            cmd += ["-e", f"{k}={v}"]
        cmd.append(settings.twin_image)
        cmd += ["python" if a == "{python}" else a for a in args]
        start = time.monotonic()
        # Output goes to a file (not a pipe) and the deadline uses the wall clock too: if the computer sleeps,
        # or Docker stops answering, the container is removed and the job carries on instead of hanging.
        import tempfile

        deadline_wall = time.time() + timeout + 30
        with tempfile.TemporaryFile() as out:
            proc = subprocess.Popen(cmd, stdout=out, stderr=subprocess.STDOUT, shell=False)
            timed_out = False
            while proc.poll() is None:
                if time.monotonic() - start > timeout + 30 or time.time() > deadline_wall:
                    timed_out = True
                    try:
                        subprocess.run(["docker", "rm", "-f", name], capture_output=True, timeout=30)
                    except (OSError, subprocess.TimeoutExpired):
                        pass
                    proc.kill()
                    try:
                        proc.wait(timeout=15)
                    except subprocess.TimeoutExpired:
                        pass
                    break
                time.sleep(0.5)
            out.seek(0)
            text = out.read().decode("utf-8", errors="replace")
        if timed_out:
            return RunResult(124, _truncate(text + f"\n[Error Twin] container killed after {timeout}s"),
                             time.monotonic() - start, True)
        return RunResult(proc.returncode, _truncate(text), time.monotonic() - start)

    def destroy(self, twin_id: str) -> None:
        try:
            r = subprocess.run(["docker", "ps", "-aq", "--filter", f"name=fdtwin-{twin_id}"], capture_output=True, text=True, timeout=15)
            ids = r.stdout.split()
            if ids:
                subprocess.run(["docker", "rm", "-f", *ids], capture_output=True, timeout=30)
        except (OSError, subprocess.TimeoutExpired):
            pass


def runner_status() -> dict:
    docker = DockerRunner.available()
    image = DockerRunner.image_present(settings.twin_image) if docker else False
    return {
        "configured": settings.twin_runner,
        "docker_available": docker,
        "twin_image_present": image,
        "local_sandbox_for_uploads": settings.allow_local_sandbox_for_uploads,
    }


class RunnerUnavailable(RuntimeError):
    pass


def select_runner(is_demo_project: bool, twin_id: str) -> BaseRunner:
    pref = settings.twin_runner
    if pref in ("auto", "docker"):
        if DockerRunner.available():
            if not DockerRunner.image_present(settings.twin_image):
                if pref == "docker" or not is_demo_project:
                    raise RunnerUnavailable(
                        f"Docker is running but the twin image '{settings.twin_image}' is missing. "
                        "Build it with: docker build -t fixdelivery-twin:latest -f docker/twin.Dockerfile ."
                    )
            else:
                return DockerRunner(twin_id)
        elif pref == "docker":
            raise RunnerUnavailable("TWIN_RUNNER=docker but the Docker daemon is not reachable.")
    if is_demo_project or settings.allow_local_sandbox_for_uploads:
        return LocalRunner()
    raise RunnerUnavailable(
        "Uploaded code is untrusted and is only executed inside Docker-isolated Error Twins. "
        "Start Docker (and build the twin image) to repair this project. The local sandbox is reserved "
        "for the bundled demo projects."
    )
