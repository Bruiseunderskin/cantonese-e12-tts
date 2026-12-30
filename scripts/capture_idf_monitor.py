#!/usr/bin/env python3
"""Run `idf.py monitor`, reset the board, capture a sanitized serial log.

Requires an ESP-IDF environment on PATH (source export.sh first). Stops when
--done-regex matches or --timeout expires, then sends Ctrl+] / terminates.
"""

from __future__ import annotations

import argparse
import os
import re
import select
import signal
import subprocess
import sys
import time
from pathlib import Path

ANSI_RE = re.compile(rb"\x1b\[[0-9;?]*[ -/]*[@-~]")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", default="/dev/cu.usbmodem1101")
    parser.add_argument("--build-dir", required=True)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--timeout", type=float, default=60.0)
    parser.add_argument("--done-regex", default=r"m0_sequence_done rc=")
    parser.add_argument("--echo", action="store_true")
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
    out = bytearray()
    start = time.time()
    done = False
    done_re = re.compile(args.done_regex.encode())
    try:
        while time.time() - start < args.timeout:
            r, _, _ = select.select([fd], [], [], 0.25)
            if r:
                chunk = os.read(fd, 4096)
                if not chunk:
                    break
                out.extend(chunk)
                if args.echo:
                    sys.stdout.buffer.write(chunk)
                    sys.stdout.buffer.flush()
                if done_re.search(out):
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
        text = ANSI_RE.sub(b"", bytes(out)).decode("utf-8", "replace")
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8")
    print(
        f"captured {len(text)} chars -> {args.out} (done={done}, elapsed={time.time()-start:.1f}s)"
    )
    return 0 if done else 2


if __name__ == "__main__":
    raise SystemExit(main())
