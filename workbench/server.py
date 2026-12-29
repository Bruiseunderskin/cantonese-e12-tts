"""Local Cantonese TTS listening bench.

The web page talks to one stable interface: list available voices and ask a
voice to synthesize text.  The current adapter shells out to the local Qwen
teacher.  A future distilled student can be installed through student.json
without changing the browser UI.
"""

from __future__ import annotations

import argparse
import atexit
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import uuid
import webbrowser
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import urlparse


WORKBENCH_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = WORKBENCH_DIR.parent
STATIC_DIR = WORKBENCH_DIR / "static"
AUDIO_DIR = WORKBENCH_DIR / "audio"
STUDENT_CONFIG = WORKBENCH_DIR / "student.json"
STUDENT_HQ_CONFIG = WORKBENCH_DIR / "student-hq.json"
STUDENT_MIXED_CONFIG = WORKBENCH_DIR / "student-mixed.json"

MAX_TEXT_CODEPOINTS = 35
MAX_REQUEST_BYTES = 64 * 1024


class BackendError(RuntimeError):
    """An error that is safe and useful to show in the browser."""


@dataclass(frozen=True)
class VoiceDescriptor:
    id: str
    label: str
    role: str
    model_label: str
    description: str
    available: bool
    reason: str | None = None
    accent: str = "orange"

    def public(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "label": self.label,
            "role": self.role,
            "model_label": self.model_label,
            "description": self.description,
            "available": self.available,
            "reason": self.reason,
            "accent": self.accent,
        }


class VoiceBackend(Protocol):
    descriptor: VoiceDescriptor

    def synthesize(
        self,
        text: str,
        seed: int,
        output: Path,
        timing: Path,
    ) -> dict[str, Any]:
        """Render one utterance and return normalized metadata."""


def _offline_process_flags() -> int:
    return int(getattr(subprocess, "CREATE_NO_WINDOW", 0))


class QwenTeacherBackend:
    id = "teacher-qwen"

    def __init__(self) -> None:
        runtime_root = PROJECT_ROOT / "local_teachers" / "ggtts-runtime"
        renderers = sorted(runtime_root.glob("ggtts-*/ggtts-render.exe"))
        model_root = PROJECT_ROOT / "local_teachers" / "qwen3-cantonese"
        self.renderer = renderers[-1] if renderers else runtime_root / "missing"
        self.talker = model_root / "qwen-talker-hk-cantonese-cc0-v0.0.6-q4_0.gguf"
        self.codec = model_root / "qwen-tokenizer-12hz-q8_0.gguf"
        missing = [
            path.name
            for path in (self.renderer, self.talker, self.codec)
            if not path.is_file()
        ]
        available = not missing
        reason = None if available else f"Missing local teacher files: {', '.join(missing)}"
        self.descriptor = VoiceDescriptor(
            id=self.id,
            label="Qwen 粵語 Teacher",
            role="teacher",
            model_label="1.7B · Q4",
            description="自然度基準。離線生成，較慢，但最適合判斷文字應該點讀。",
            available=available,
            reason=reason,
            accent="orange",
        )

    def synthesize(
        self,
        text: str,
        seed: int,
        output: Path,
        timing: Path,
    ) -> dict[str, Any]:
        if not self.descriptor.available:
            raise BackendError(self.descriptor.reason or "Teacher is unavailable")

        threads = max(1, min(8, os.cpu_count() or 4))
        command = [
            str(self.renderer),
            "--model",
            str(self.talker),
            "--codec",
            str(self.codec),
            "--offline",
            "--profile",
            "desktop-cpu",
            "--threads",
            str(threads),
            "--language",
            "zh",
            "--speaker",
            "hk_voice_343",
            "--seed",
            str(seed),
            "--text",
            text,
            "--out",
            str(output),
            "--timing-report",
            str(timing),
        ]
        return run_blocking_command(command, output, timing)


class ConfiguredCommandBackend:
    """Adapter slot for the future distilled student host renderer."""

    def __init__(self, config: dict[str, Any]) -> None:
        self.id = str(config.get("id") or "student-e12")
        command_template = config.get("command")
        if not isinstance(command_template, list) or not command_template:
            raise ValueError("student.json command must be a non-empty list")
        self.command_template = [str(part) for part in command_template]
        self.persistent = bool(config.get("persistent", False))
        worker_template = config.get("worker_command")
        if self.persistent and (
            not isinstance(worker_template, list) or not worker_template
        ):
            raise ValueError(
                "student.json worker_command must be a non-empty list "
                "when persistent is enabled"
            )
        self.worker_command = (
            [str(part) for part in worker_template]
            if self.persistent
            else None
        )
        self.output_suffix = str(config.get("output_suffix") or ".flac")
        if not self.output_suffix.startswith("."):
            self.output_suffix = "." + self.output_suffix

        enabled = bool(config.get("enabled", True))
        missing = find_missing_program(self.command_template[0])
        if missing is None and self.worker_command is not None:
            missing = find_missing_program(self.worker_command[0])
        available = enabled and missing is None
        reason = None
        if not enabled:
            reason = str(config.get("reason") or "Student adapter is disabled")
        elif missing:
            reason = f"Student renderer not found: {missing}"

        self.descriptor = VoiceDescriptor(
            id=self.id,
            label=str(config.get("label") or "Cantonese E12 Student"),
            role="student",
            model_label=str(config.get("model_label") or "294k · E12"),
            description=str(
                config.get("description")
                or "最終 ESP32-S3 路線的 host 試聽 adapter。"
            ),
            available=available,
            reason=reason,
            accent="teal",
        )

    def synthesize(
        self,
        text: str,
        seed: int,
        output: Path,
        timing: Path,
    ) -> dict[str, Any]:
        if not self.descriptor.available:
            raise BackendError(self.descriptor.reason or "Student is unavailable")
        replacements = {
            "{text}": text,
            "{seed}": str(seed),
            "{output}": str(output),
            "{timing}": str(timing),
        }
        command = []
        for part in self.command_template:
            for marker, value in replacements.items():
                part = part.replace(marker, value)
            command.append(part)
        return run_blocking_command(command, output, timing)


def find_missing_program(program: str) -> str | None:
    candidate = Path(program)
    if candidate.is_absolute() or candidate.parent != Path("."):
        return None if candidate.is_file() else str(candidate)
    return None if shutil.which(program) else program


def run_blocking_command(
    command: list[str],
    output: Path,
    timing: Path,
) -> dict[str, Any]:
    try:
        result = subprocess.run(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            creationflags=_offline_process_flags(),
        )
    except OSError as exc:
        raise BackendError(f"Could not start renderer: {exc}") from exc

    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip()
        if len(detail) > 1600:
            detail = detail[-1600:]
        raise BackendError(
            f"Renderer exited with code {result.returncode}"
            + (f": {detail}" if detail else "")
        )
    if not output.is_file() or output.stat().st_size == 0:
        raise BackendError("Renderer succeeded but did not write an audio file")

    metadata: dict[str, Any] = {
        "audio_seconds": None,
        "compute_ms": None,
        "load_ms": None,
        "rtf": None,
        "engine": None,
        "backend": None,
        "parity": None,
        "log": (result.stdout or "").strip()[-2400:],
    }
    if timing.is_file():
        try:
            raw = json.loads(timing.read_text(encoding="utf-8"))
            metadata.update(
                {
                    "audio_seconds": raw.get("audio_seconds"),
                    "compute_ms": raw.get("render_ms"),
                    "load_ms": raw.get("load_ms"),
                    "rtf": raw.get("render_rtf"),
                    "engine": raw.get("engine"),
                    "backend": raw.get("backend"),
                    "parity": raw.get("parity"),
                }
            )
        except (OSError, json.JSONDecodeError):
            pass
    return metadata


class Registry:
    def __init__(self) -> None:
        self.backends: OrderedDict[str, VoiceBackend] = OrderedDict()
        teacher = QwenTeacherBackend()
        self.backends[teacher.id] = teacher

        if STUDENT_CONFIG.is_file():
            try:
                config = json.loads(STUDENT_CONFIG.read_text(encoding="utf-8"))
                student = ConfiguredCommandBackend(config)
                self.backends[student.id] = student
            except (OSError, ValueError, json.JSONDecodeError) as exc:
                placeholder = VoiceDescriptor(
                    id="student-e12",
                    label="Cantonese E12 Student",
                    role="student",
                    model_label="294k · E12",
                    description="最終 ESP32-S3 路線的 host 試聽 adapter。",
                    available=False,
                    reason=f"student.json is invalid: {exc}",
                    accent="teal",
                )
                self.backends[placeholder.id] = _StaticBackend(placeholder)
        else:
            placeholder = VoiceDescriptor(
                id="student-e12",
                label="Cantonese E12 Student",
                role="student",
                model_label="294k · E12",
                description="最終 ESP32-S3 路線的 host 試聽 adapter。",
                available=False,
                reason="尚未蒸餾。模型完成後建立 workbench/student.json 即可啟用。",
                accent="teal",
            )
            self.backends[placeholder.id] = _StaticBackend(placeholder)

        if STUDENT_HQ_CONFIG.is_file():
            try:
                config = json.loads(
                    STUDENT_HQ_CONFIG.read_text(encoding="utf-8")
                )
                student = ConfiguredCommandBackend(config)
                self.backends[student.id] = student
            except (OSError, ValueError, json.JSONDecodeError) as exc:
                placeholder = VoiceDescriptor(
                    id="student-e12-vocos",
                    label="Cantonese E12 · Vocos 高質素監聽",
                    role="student",
                    model_label="299k acoustic + Vocos decoder",
                    description="去除 143k decoder 相位電音的上限監聽版本。",
                    available=False,
                    reason=f"student-hq.json is invalid: {exc}",
                    accent="teal",
                )
                self.backends[placeholder.id] = _StaticBackend(placeholder)

        if STUDENT_MIXED_CONFIG.is_file():
            try:
                config = json.loads(
                    STUDENT_MIXED_CONFIG.read_text(encoding="utf-8")
                )
                student = ConfiguredCommandBackend(config)
                self.backends[student.id] = student
            except (OSError, ValueError, json.JSONDecodeError) as exc:
                placeholder = VoiceDescriptor(
                    id="student-e12-mixed",
                    label="Cantonese-English 雙 Front",
                    role="student",
                    model_label="粵 299k + 英 294k + Vocos",
                    description="雙 front 粵英混合高質素監聽。",
                    available=False,
                    reason=f"student-mixed.json is invalid: {exc}",
                    accent="teal",
                )
                self.backends[placeholder.id] = _StaticBackend(placeholder)

    def voices(self) -> list[dict[str, Any]]:
        return [backend.descriptor.public() for backend in self.backends.values()]


class _StaticBackend:
    def __init__(self, descriptor: VoiceDescriptor) -> None:
        self.descriptor = descriptor

    def synthesize(
        self,
        text: str,
        seed: int,
        output: Path,
        timing: Path,
    ) -> dict[str, Any]:
        raise BackendError(self.descriptor.reason or "Voice is unavailable")


class JobManager:
    def __init__(self, registry: Registry) -> None:
        self.registry = registry
        self.jobs: OrderedDict[str, dict[str, Any]] = OrderedDict()
        self.processes: dict[str, subprocess.Popen[str]] = {}
        self.workers: dict[str, subprocess.Popen[str]] = {}
        self.worker_lock = threading.RLock()
        self.lock = threading.RLock()
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="tts")
        atexit.register(self._stop_workers)

    def warm_backends(self) -> None:
        for backend in self.registry.backends.values():
            if (
                isinstance(backend, ConfiguredCommandBackend)
                and backend.persistent
                and backend.descriptor.available
            ):
                self._ensure_worker(backend)

    def _ensure_worker(
        self, backend: ConfiguredCommandBackend
    ) -> subprocess.Popen[str]:
        with self.worker_lock:
            process = self.workers.get(backend.id)
            if process is not None and process.poll() is None:
                return process
            assert backend.worker_command is not None
            try:
                process = subprocess.Popen(
                    backend.worker_command,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    creationflags=_offline_process_flags(),
                )
            except OSError as exc:
                raise BackendError(
                    f"Could not start persistent renderer: {exc}"
                ) from exc
            assert process.stdout is not None
            ready_line = process.stdout.readline()
            if not ready_line:
                detail = ""
                if process.stderr is not None:
                    detail = process.stderr.read().strip()
                process.wait(timeout=5)
                raise BackendError(
                    "Persistent renderer exited before ready"
                    + (f": {detail[-1600:]}" if detail else "")
                )
            try:
                ready = json.loads(ready_line)
            except json.JSONDecodeError as exc:
                process.terminate()
                raise BackendError(
                    f"Persistent renderer returned invalid ready line: "
                    f"{ready_line!r}"
                ) from exc
            if ready.get("event") != "ready":
                process.terminate()
                raise BackendError(
                    f"Unexpected persistent renderer startup message: {ready!r}"
                )
            self.workers[backend.id] = process
            return process

    def _stop_workers(self) -> None:
        for process in list(self.workers.values()):
            if process.poll() is None:
                process.terminate()
        self.workers.clear()

    def submit(self, voice_id: str, text: str, seed: int) -> dict[str, Any]:
        backend = self.registry.backends[voice_id]
        job_id = uuid.uuid4().hex[:12]
        now = time.time()
        job = {
            "id": job_id,
            "voice_id": voice_id,
            "text": text,
            "seed": seed,
            "status": "queued",
            "message": "排隊中",
            "created_at": now,
            "started_at": None,
            "finished_at": None,
            "elapsed_ms": 0,
            "audio_url": None,
            "download_name": None,
            "result": None,
            "error": None,
        }
        with self.lock:
            self.jobs[job_id] = job
            self._trim_jobs()
        self.executor.submit(self._run, job_id, backend, text, seed)
        return self.public_job(job_id)

    def _run(self, job_id: str, backend: VoiceBackend, text: str, seed: int) -> None:
        AUDIO_DIR.mkdir(parents=True, exist_ok=True)
        suffix = getattr(backend, "output_suffix", ".flac")
        output = AUDIO_DIR / f"{job_id}{suffix}"
        timing = AUDIO_DIR / f"{job_id}.timing.json"
        with self.lock:
            job = self.jobs[job_id]
            if job["status"] == "cancelled":
                return
            job.update(
                status="running",
                message="模型生成中",
                started_at=time.time(),
            )

        started = time.perf_counter()
        try:
            # Run through Popen so cancellation can terminate the model process.
            result = self._run_interruptible(backend, job_id, text, seed, output, timing)
        except Exception as exc:  # noqa: BLE001 - surface a useful local job error
            with self.lock:
                job = self.jobs[job_id]
                if job["status"] == "cancelled":
                    return
                job.update(
                    status="error",
                    message="生成失敗",
                    finished_at=time.time(),
                    elapsed_ms=round((time.perf_counter() - started) * 1000),
                    error=str(exc),
                )
            return
        finally:
            with self.lock:
                self.processes.pop(job_id, None)

        with self.lock:
            job = self.jobs[job_id]
            if job["status"] == "cancelled":
                return
            job.update(
                status="done",
                message="生成完成",
                finished_at=time.time(),
                elapsed_ms=round((time.perf_counter() - started) * 1000),
                audio_url=f"/audio/{job_id}{suffix}",
                download_name=f"cantonese-{job_id}.flac",
                result=result,
            )

    def _run_interruptible(
        self,
        backend: VoiceBackend,
        job_id: str,
        text: str,
        seed: int,
        output: Path,
        timing: Path,
    ) -> dict[str, Any]:
        if isinstance(backend, ConfiguredCommandBackend):
            if not backend.descriptor.available:
                raise BackendError(backend.descriptor.reason or "Student is unavailable")
            if backend.persistent:
                return self._run_persistent(
                    backend,
                    text,
                    seed,
                    output,
                    timing,
                )
            replacements = {
                "{text}": text,
                "{seed}": str(seed),
                "{output}": str(output),
                "{timing}": str(timing),
            }
            command = []
            for part in backend.command_template:
                for marker, value in replacements.items():
                    part = part.replace(marker, value)
                command.append(part)
            return self._run_command(command, job_id, output, timing)
        if isinstance(backend, QwenTeacherBackend):
            if not backend.descriptor.available:
                raise BackendError(backend.descriptor.reason or "Teacher is unavailable")
            threads = max(1, min(8, os.cpu_count() or 4))
            command = [
                str(backend.renderer),
                "--model",
                str(backend.talker),
                "--codec",
                str(backend.codec),
                "--offline",
                "--profile",
                "desktop-cpu",
                "--threads",
                str(threads),
                "--language",
                "zh",
                "--speaker",
                "hk_voice_343",
                "--seed",
                str(seed),
                "--text",
                text,
                "--out",
                str(output),
                "--timing-report",
                str(timing),
            ]
            return self._run_command(command, job_id, output, timing)
        return backend.synthesize(text, seed, output, timing)

    def _run_persistent(
        self,
        backend: ConfiguredCommandBackend,
        text: str,
        seed: int,
        output: Path,
        timing: Path,
    ) -> dict[str, Any]:
        request = json.dumps(
            {
                "text": text,
                "seed": seed,
                "output": str(output),
                "timing": str(timing),
            },
            ensure_ascii=False,
        )
        with self.worker_lock:
            process = self._ensure_worker(backend)
            assert process.stdin is not None and process.stdout is not None
            try:
                process.stdin.write(request + "\n")
                process.stdin.flush()
            except (BrokenPipeError, OSError) as exc:
                self._stop_worker(backend.id)
                raise BackendError(
                    f"Persistent renderer pipe failed: {exc}"
                ) from exc
            response_line = process.stdout.readline()
            if not response_line:
                detail = ""
                if process.stderr is not None:
                    detail = process.stderr.read().strip()
                self._stop_worker(backend.id)
                raise BackendError(
                    "Persistent renderer exited without a response"
                    + (f": {detail[-1600:]}" if detail else "")
                )
            try:
                response = json.loads(response_line)
            except json.JSONDecodeError as exc:
                self._stop_worker(backend.id)
                raise BackendError(
                    f"Persistent renderer returned invalid JSON: "
                    f"{response_line!r}"
                ) from exc
            if not response.get("ok"):
                raise BackendError(
                    str(response.get("error") or "Persistent renderer failed")
                )
        return collect_metadata(
            output,
            timing,
            json.dumps(response.get("report"), ensure_ascii=False),
        )

    def _stop_worker(self, worker_id: str) -> None:
        process = self.workers.pop(worker_id, None)
        if process is not None and process.poll() is None:
            process.terminate()

    def _run_command(
        self,
        command: list[str],
        job_id: str,
        output: Path,
        timing: Path,
    ) -> dict[str, Any]:
        try:
            process = subprocess.Popen(
                command,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=_offline_process_flags(),
            )
        except OSError as exc:
            raise BackendError(f"Could not start renderer: {exc}") from exc
        with self.lock:
            self.processes[job_id] = process
        stdout, stderr = process.communicate()
        if process.returncode != 0:
            detail = (stderr or stdout or "").strip()
            if len(detail) > 1600:
                detail = detail[-1600:]
            raise BackendError(
                f"Renderer exited with code {process.returncode}"
                + (f": {detail}" if detail else "")
            )
        return collect_metadata(output, timing, stdout)

    def cancel(self, job_id: str) -> dict[str, Any] | None:
        with self.lock:
            job = self.jobs.get(job_id)
            if not job:
                return None
            if job["status"] in {"done", "error"}:
                return self.public_job(job_id)
            job.update(status="cancelled", message="已取消", finished_at=time.time())
            process = self.processes.get(job_id)
        if process and process.poll() is None:
            process.terminate()
        return self.public_job(job_id)

    def public_job(self, job_id: str) -> dict[str, Any]:
        with self.lock:
            job = dict(self.jobs[job_id])
        if job["status"] == "running" and job["started_at"]:
            job["elapsed_ms"] = round((time.time() - job["started_at"]) * 1000)
        return job

    def list_jobs(self) -> list[dict[str, Any]]:
        with self.lock:
            ids = list(reversed(self.jobs.keys()))[:50]
        return [self.public_job(job_id) for job_id in ids]

    def output_path(self, filename: str) -> Path | None:
        safe_name = Path(filename).name
        if safe_name != filename:
            return None
        with self.lock:
            job_id, suffix = Path(filename).stem, Path(filename).suffix
            job = self.jobs.get(job_id)
            if not job or job.get("status") != "done":
                return None
            expected = f"/audio/{job_id}{suffix}"
            if job.get("audio_url") != expected:
                return None
        candidate = (AUDIO_DIR / safe_name).resolve()
        if candidate.parent != AUDIO_DIR.resolve():
            return None
        return candidate if candidate.is_file() else None

    def _trim_jobs(self) -> None:
        while len(self.jobs) > 200:
            old_id, _ = self.jobs.popitem(last=False)
            self.processes.pop(old_id, None)


def collect_metadata(output: Path, timing: Path, stdout: str) -> dict[str, Any]:
    if not output.is_file() or output.stat().st_size == 0:
        raise BackendError("Renderer succeeded but did not write an audio file")
    metadata: dict[str, Any] = {
        "audio_seconds": None,
        "compute_ms": None,
        "load_ms": None,
        "rtf": None,
        "engine": None,
        "backend": None,
        "parity": None,
        "log": stdout.strip()[-2400:],
    }
    if timing.is_file():
        try:
            raw = json.loads(timing.read_text(encoding="utf-8"))
            metadata.update(
                {
                    "audio_seconds": raw.get("audio_seconds"),
                    "compute_ms": raw.get("render_ms"),
                    "load_ms": raw.get("load_ms"),
                    "rtf": raw.get("render_rtf"),
                    "engine": raw.get("engine"),
                    "backend": raw.get("backend"),
                    "parity": raw.get("parity"),
                }
            )
        except (OSError, json.JSONDecodeError):
            pass
    return metadata


class Handler(BaseHTTPRequestHandler):
    registry: Registry
    manager: JobManager
    server_version = "CantoneseSoundLab/1.0"

    def do_GET(self) -> None:  # noqa: N802 - stdlib callback name
        path = urlparse(self.path).path
        if path == "/api/health":
            self._json({"ok": True, "service": "cantonese-sound-lab"})
            return
        if path == "/api/models":
            self._json({"voices": self.registry.voices()})
            return
        if path == "/api/jobs":
            self._json({"jobs": self.manager.list_jobs()})
            return
        if path.startswith("/api/jobs/"):
            job_id = path.removeprefix("/api/jobs/")
            try:
                self._json(self.manager.public_job(job_id))
            except KeyError:
                self._json({"error": "Job not found"}, HTTPStatus.NOT_FOUND)
            return
        if path.startswith("/audio/"):
            filename = path.removeprefix("/audio/")
            audio_path = self.manager.output_path(filename)
            if not audio_path:
                self._json({"error": "Audio not found"}, HTTPStatus.NOT_FOUND)
                return
            self._audio(audio_path)
            return
        if path == "/":
            self._file(STATIC_DIR / "index.html", "text/html; charset=utf-8")
            return
        if path.startswith("/static/"):
            relative = path.removeprefix("/static/")
            candidate = (STATIC_DIR / relative).resolve()
            if candidate.parent != STATIC_DIR.resolve() or not candidate.is_file():
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            content_type = {
                ".css": "text/css; charset=utf-8",
                ".js": "text/javascript; charset=utf-8",
                ".svg": "image/svg+xml",
            }.get(candidate.suffix, "application/octet-stream")
            self._file(candidate, content_type)
            return
        self.send_error(HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:  # noqa: N802 - stdlib callback name
        path = urlparse(self.path).path
        if path == "/api/synthesize":
            try:
                body = self._read_json()
                voice_id = str(body.get("voice_id") or "")
                text = str(body.get("text") or "").strip()
                seed_raw = body.get("seed")
                if voice_id not in self.registry.backends:
                    raise ValueError("Unknown voice")
                backend = self.registry.backends[voice_id]
                if not backend.descriptor.available:
                    self._json(
                        {"error": backend.descriptor.reason or "Voice is unavailable"},
                        HTTPStatus.CONFLICT,
                    )
                    return
                if not text:
                    raise ValueError("請輸入文字")
                if len(text) > MAX_TEXT_CODEPOINTS:
                    raise ValueError(
                        f"每段最多 {MAX_TEXT_CODEPOINTS} 個字元；請在標點位置分開。"
                    )
                seed = int(seed_raw) if seed_raw not in (None, "") else int(time.time_ns() % 2**31)
                if seed < 0 or seed > 2**63 - 1:
                    raise ValueError("Seed 必須介乎 0 至 2^63-1")
                self._json(self.manager.submit(voice_id, text, seed), HTTPStatus.ACCEPTED)
            except (ValueError, TypeError, json.JSONDecodeError) as exc:
                self._json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
            return
        if path.startswith("/api/cancel/"):
            job_id = path.removeprefix("/api/cancel/")
            try:
                self._json(self.manager.cancel(job_id))
            except KeyError:
                self._json({"error": "Job not found"}, HTTPStatus.NOT_FOUND)
            return
        self._json({"error": "Not found"}, HTTPStatus.NOT_FOUND)

    def _read_json(self) -> dict[str, Any]:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError as exc:
            raise ValueError("Invalid Content-Length") from exc
        if length <= 0 or length > MAX_REQUEST_BYTES:
            raise ValueError("Invalid request size")
        value = json.loads(self.rfile.read(length).decode("utf-8"))
        if not isinstance(value, dict):
            raise ValueError("JSON body must be an object")
        return value

    def _json(self, value: Any, status: HTTPStatus = HTTPStatus.OK) -> None:
        encoded = json.dumps(value, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(encoded)

    def _file(self, path: Path, content_type: str) -> None:
        data = path.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _audio(self, path: Path) -> None:
        size = path.stat().st_size
        self.send_response(HTTPStatus.OK)
        self.send_header(
            "Content-Type",
            "audio/flac" if path.suffix == ".flac" else "audio/wav",
        )
        self.send_header("Content-Length", str(size))
        self.send_header("Content-Disposition", f'inline; filename="{path.name}"')
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        with path.open("rb") as handle:
            while chunk := handle.read(128 * 1024):
                self.wfile.write(chunk)

    def log_message(self, format_string: str, *args: Any) -> None:
        sys.stdout.write(
            f"[{time.strftime('%H:%M:%S')}] {self.address_string()} "
            f"{format_string % args}\n"
        )
        sys.stdout.flush()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run the local Cantonese Sound Lab")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--open", action="store_true", help="open the page in a browser")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    registry = Registry()
    manager = JobManager(registry)
    try:
        manager.warm_backends()
    except Exception as exc:  # noqa: BLE001 - keep the lab usable for retry
        print(f"Worker warmup failed: {exc}", file=sys.stderr)
    handler = type(
        "BoundHandler",
        (Handler,),
        {"registry": registry, "manager": manager},
    )
    httpd = ThreadingHTTPServer((args.host, args.port), handler)
    url = f"http://{args.host}:{args.port}/"
    print(f"Cantonese Sound Lab: {url}")
    print("Press Ctrl+C to stop.")
    if args.open:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping.")
    finally:
        httpd.server_close()
        manager._stop_workers()
        manager.executor.shutdown(wait=False, cancel_futures=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
