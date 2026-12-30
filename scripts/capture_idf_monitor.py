#!/usr/bin/env python3
"""Run `idf.py monitor`, reset the board, capture a sanitized serial log.

Requires an ESP-IDF environment on PATH (source export.sh first). Stops when
--done-regex matches or --timeout expires, then sends Ctrl+] / terminates.
When --api-log is given, once the device logs Wi-Fi IP and `[WEB] api_status
listening`, a background thread polls GET /status every --api-interval-ms.
"""

from __future__ import annotations

import argparse
import os
import re
import select
import signal
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

ANSI_RE = re.compile(rb"\x1b\[[0-9;?]*[ -/]*[@-~]")
IP_RE = re.compile(rb"ip=([0-9]+\.[0-9]+\.[0-9]+\.[0-9]+)")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", default="/dev/cu.usbmodem1101")
    parser.add_argument("--build-dir", required=True)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--timeout", type=float, default=60.0)
    parser.add_argument("--done-regex", default=r"speed_task_done rc=")
    parser.add_argument("--echo", action="store_true")
    parser.add_argument("--api-log", type=Path)
    parser.add_argument("--api-interval-ms", type=int, default=200)
    parser.add_argument("--api-timeout", type=float, default=0.5)
    args = parser.parse_args()

    cmd = [
        "idf.py",
        "-B",
        args.build_dir,
        "-p",
        args.port,
        "monitor",
        "--disable-auto-color",
        "--timestamps",
        "--timestamp-format",
        "%H:%M:%S",
    ]
    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        bufsize=0,
        preexec_fn=os.setsid,
    )
    assert proc.stdout is not None and proc.stdin is not None
    fd = proc.stdout.fileno()
    raw = bytearray()
    start = time.time()
    done = False
    done_re = re.compile(args.done_regex.encode())

    api_stop = threading.Event()
    api_state = {"polls": 0, "fail": 0, "ip": None}
    api_file = None
    api_lock = threading.Lock()

    def poll_loop(ip: str) -> None:
        nonlocal api_file
        api_state["ip"] = ip
        if args.api_log is not None:
            args.api_log.parent.mkdir(parents=True, exist_ok=True)
            api_file = args.api_log.open("w", encoding="utf-8")
        interval = args.api_interval_ms / 1000.0
        while not api_stop.is_set():
            t0 = time.time()
            ok = False
            body = ""
            err = ""
            try:
                with urllib.request.urlopen(f"http://{ip}/status", timeout=args.api_timeout) as resp:
                    body = resp.read(4096).decode("utf-8", "replace")
                    ok = resp.status == 200
            except Exception as exc:  # noqa: BLE001
                err = str(exc)
            dt_ms = (time.time() - t0) * 1000.0
            with api_lock:
                api_state["polls"] += 1
                if not ok:
                    api_state["fail"] += 1
            line = f"{time.time()-start:8.3f}s ok={1 if ok else 0} ms={dt_ms:.1f} {body if ok else err}\n"
            if api_file is not None:
                api_file.write(line)
                api_file.flush()
            api_stop.wait(interval)

    api_thread: threading.Thread | None = None
    seen_ip: str | None = None
    seen_listen = False
    all_text = ""

    def maybe_start_api(new_text: str) -> None:
        nonlocal api_thread, seen_ip, seen_listen, all_text
        all_text += new_text
        if args.api_log is None or api_thread is not None:
            return
        m = IP_RE.search(all_text.encode("utf-8", "replace"))
        if m:
            seen_ip = m.group(1).decode()
        if "[WEB]" in all_text and "api_status listening" in all_text:
            seen_listen = True
        if seen_ip and seen_listen:
            api_thread = threading.Thread(target=poll_loop, args=(seen_ip,), daemon=True)
            api_thread.start()

    try:
        while time.time() - start < args.timeout:
            r, _, _ = select.select([fd], [], [], 0.25)
            if r:
                chunk = os.read(fd, 4096)
                if not chunk:
                    break
                raw.extend(chunk)
                if args.echo:
                    sys.stdout.buffer.write(chunk)
                    sys.stdout.buffer.flush()
                chunk_text = ANSI_RE.sub(b"", chunk).decode("utf-8", "replace")
                maybe_start_api(chunk_text)
                if done_re.search(raw):
                    done = True
                    break
            elif proc.poll() is not None:
                break
        # Ask monitor to exit cleanly; otherwise terminate the process group.
        try:
            proc.stdin.write(b"\x1d")
            proc.stdin.flush()
        except OSError:
            pass
        time.sleep(0.5)
        if proc.poll() is None:
            os.killpg(proc.pid, signal.SIGTERM)
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
    finally:
        api_stop.set()
        if api_thread is not None:
            api_thread.join(timeout=2)
        if api_file is not None:
            api_file.close()
        text = ANSI_RE.sub(b"", bytes(raw)).decode("utf-8", "replace")
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8")
    print(
        f"captured {len(text)} chars -> {args.out} (done={done}, elapsed={time.time()-start:.1f}s, "
        f"api_polls={api_state['polls']}, api_fail={api_state['fail']})"
    )
    return 0 if done else 2


if __name__ == "__main__":
    raise SystemExit(main())
