"""排查：adapter 进程启动后 runtime 一直 warming 的问题。"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "backend" / "src"
FIXTURE = ROOT / "backend" / "tests" / "fixtures" / "ocr"
PY = os.environ.get("DIAG_PYTHON") or r"E:\Anaconda\envs\local-ocr\python.exe"

env = os.environ.copy()
env["PYTHONPATH"] = str(SRC)
env["PYTHONIOENCODING"] = "utf-8"

proc = subprocess.Popen(
    [PY, "-u", "-m", "skillhub_sdk.runner", "--adapter-dir", str(FIXTURE), "--adapter-id", "ocr", "--port", "0"],
    cwd=str(FIXTURE),
    stdin=subprocess.PIPE,
    stdout=subprocess.PIPE,
    stderr=subprocess.PIPE,
    env=env,
)

line = proc.stdout.readline().decode("utf-8", "replace").strip()
print("HANDSHAKE:", line)
port = json.loads(line)["port"]

for i in range(10):
    time.sleep(1)
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/v1/health", timeout=2) as resp:
            print(i + 1, resp.read().decode("utf-8"))
    except Exception as exc:  # noqa: BLE001
        print(i + 1, "ERR", exc)

proc.terminate()
try:
    out, err = proc.communicate(timeout=5)
except subprocess.TimeoutExpired:
    proc.kill()
    out, err = proc.communicate()
print("--- stderr ---")
print(err.decode("utf-8", "replace")[-3000:])