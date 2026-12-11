"""采集本机信息与资源占用（Python 标准库，Windows / Linux / macOS 尽力而为）。"""
from __future__ import annotations

import ctypes
import os
import platform
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any


# ───────────────────────── CPU ─────────────────────────


def _cpu_times() -> tuple[int, int] | None:
    """返回 (busy, total) 计数；取不到返回 None。"""
    if sys.platform == "win32":
        try:
            class FILETIME(ctypes.Structure):
                _fields_ = [
                    ("dwLowDateTime", ctypes.c_ulong),
                    ("dwHighDateTime", ctypes.c_ulong),
                ]

            idle, kernel, user = FILETIME(), FILETIME(), FILETIME()
            if not ctypes.windll.kernel32.GetSystemTimes(
                ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)
            ):
                return None

            def to_int(ft: "FILETIME") -> int:
                return (ft.dwHighDateTime << 32) | ft.dwLowDateTime

            idle_t, kernel_t, user_t = to_int(idle), to_int(kernel), to_int(user)
            return (kernel_t - idle_t) + user_t, kernel_t + user_t
        except Exception:  # noqa: BLE001
            return None

    if sys.platform.startswith("linux"):
        try:
            line = Path("/proc/stat").read_text().splitlines()[0]
            values = [int(v) for v in line.split()[1:]]
            idle = values[3] + (values[4] if len(values) > 4 else 0)
            total = sum(values)
            return total - idle, total
        except (OSError, ValueError, IndexError):
            return None

    return None


def cpu_usage(interval: float = 0.15) -> float | None:
    """采样两次 CPU 时间，返回使用率百分比。"""
    first = _cpu_times()
    if first is None:
        return None
    time.sleep(interval)
    second = _cpu_times()
    if second is None:
        return None
    busy_delta = second[0] - first[0]
    total_delta = second[1] - first[1]
    if total_delta <= 0:
        return None
    return round(max(0.0, min(100.0, busy_delta / total_delta * 100)), 1)


# ───────────────────────── 内存 ─────────────────────────


def memory() -> dict[str, Any] | None:
    if sys.platform == "win32":
        try:
            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            stat = MEMORYSTATUSEX()
            stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
            if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
                return None
            total = int(stat.ullTotalPhys)
            available = int(stat.ullAvailPhys)
            used = total - available
            return {
                "totalBytes": total,
                "usedBytes": used,
                "availableBytes": available,
                "usagePct": round(used / total * 100, 1) if total else 0,
            }
        except Exception:  # noqa: BLE001
            return None

    if sys.platform.startswith("linux"):
        try:
            info: dict[str, int] = {}
            for line in Path("/proc/meminfo").read_text().splitlines():
                key, _, rest = line.partition(":")
                info[key] = int(rest.strip().split()[0]) * 1024
            total = info.get("MemTotal", 0)
            available = info.get("MemAvailable", info.get("MemFree", 0))
            used = total - available
            return {
                "totalBytes": total,
                "usedBytes": used,
                "availableBytes": available,
                "usagePct": round(used / total * 100, 1) if total else 0,
            }
        except (OSError, ValueError, IndexError):
            return None

    # 其他平台：只能拿到总量
    try:
        total = os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE")
        return {"totalBytes": total, "usedBytes": None, "availableBytes": None, "usagePct": None}
    except (ValueError, OSError, AttributeError):
        return None


# ───────────────────────── GPU ─────────────────────────


def gpu() -> dict[str, Any] | None:
    """有 NVIDIA 显卡时用 nvidia-smi 读取；否则返回 None。"""
    try:
        out = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=name,utilization.gpu,memory.used,memory.total",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=3,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if out.returncode != 0 or not out.stdout.strip():
        return None
    line = out.stdout.strip().splitlines()[0]
    parts = [p.strip() for p in line.split(",")]
    if len(parts) < 4:
        return None
    try:
        return {
            "name": parts[0],
            "usagePct": float(parts[1]),
            "memUsedMb": int(float(parts[2])),
            "memTotalMb": int(float(parts[3])),
        }
    except ValueError:
        return None


# ───────────────────────── 汇总 ─────────────────────────


def collect(
    root: Path,
    *,
    pid: int,
    uptime_seconds: int,
    version: str,
    tasks: dict[str, Any] | None = None,
    platform_info: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """采集系统信息 + Controller 状态 + 任务数。"""
    disk = shutil.disk_usage(str(root))

    load_avg: list[float] | None = None
    try:
        load_avg = [round(v, 2) for v in os.getloadavg()]
    except (AttributeError, OSError):
        load_avg = None

    return {
        "ok": True,
        "os": {
            "system": platform.system(),
            "release": platform.release(),
            "version": platform.version(),
            "machine": platform.machine(),
            "hostname": platform.node(),
            "processor": platform.processor(),
            "python": platform.python_version(),
            "cpuCount": os.cpu_count() or 0,
        },
        "cpu": {"usagePct": cpu_usage(), "loadAvg": load_avg},
        "memory": memory(),
        "disk": {
            "path": str(root),
            "totalBytes": disk.total,
            "usedBytes": disk.used,
            "freeBytes": disk.free,
            "usagePct": round(disk.used / disk.total * 100, 1) if disk.total else 0,
        },
        "gpu": gpu(),
        "controller": {
            "pid": pid,
            "uptimeSeconds": uptime_seconds,
            "version": version,
            "startedAt": time.strftime(
                "%Y-%m-%dT%H:%M:%S%z", time.localtime(time.time() - uptime_seconds)
            ),
        },
        "tasks": tasks or {},
        "platform": platform_info or {},
    }