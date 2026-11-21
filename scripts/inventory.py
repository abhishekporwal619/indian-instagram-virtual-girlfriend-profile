#!/usr/bin/env python3
"""Hardware/software inventory for the local-stack audit (task t_a2ada28c).

Writes inventory.json next to this script and prints it. Read-only.
"""
from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import sys


def _run(cmd: list[str], timeout: int = 20) -> str | None:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        out = (r.stdout or r.stderr).strip()
        return out.splitlines()[0] if out else None
    except Exception:
        return None


def _win_cpu() -> dict:
    info: dict = {"logical_cpus": os.cpu_count(), "platform_processor": platform.processor()}
    info["platform_processor"] = platform.processor()
    try:
        r = subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-Command",
                "(Get-CimInstance Win32_Processor).Name.Trim()",
            ],
            capture_output=True,
            text=True,
            timeout=20,
        )
        if r.stdout.strip():
            info["model"] = r.stdout.strip().splitlines()[0]
    except Exception as exc:  # pragma: no cover
        info["model_error"] = str(exc)
    return info


def _win_ram() -> dict:
    try:
        import ctypes

        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_uint),
                ("dwMemoryLoad", ctypes.c_uint),
                ("dwTotalPhys", ctypes.c_uint64),
                ("dwAvailPhys", ctypes.c_uint64),
                ("dwTotalPageFile", ctypes.c_uint64),
                ("dwAvailPageFile", ctypes.c_uint64),
                ("dwTotalVirtual", ctypes.c_uint64),
                ("dwAvailVirtual", ctypes.c_uint64),
                ("dwAvailExtendedVirtual", ctypes.c_uint64),
            ]

        ms = MEMORYSTATUSEX()
        ms.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(ms))
        return {
            "total_gb": round(ms.dwTotalPhys / 1024**3, 1),
            "avail_gb": round(ms.dwAvailPhys / 1024**3, 1),
        }
    except Exception as exc:  # pragma: no cover
        return {"error": str(exc)}


def main() -> int:
    out: dict = {
        "os": {
            "system": platform.system(),
            "release": platform.release(),
            "version": platform.version(),
            "arch": platform.machine(),
            "hostname": platform.node(),
        }
    }
    if platform.system() == "Windows":
        out["cpu"] = _win_cpu()
        out["ram"] = _win_ram()
    else:
        out["cpu"] = {"logical_cpus": os.cpu_count(), "platform_processor": platform.processor()}
        try:
            with open("/proc/meminfo") as fh:
                for line in fh:
                    if line.startswith("MemTotal"):
                        out["ram"] = {"total_gb": round(int(line.split()[1]) / 1024 / 1024, 1)}
                        break
        except Exception as exc:  # pragma: no cover
            out["ram"] = {"error": str(exc)}

    total, used, free = shutil.disk_usage(os.environ.get("SystemDrive", "C:") + os.sep)
    out["disk_c"] = {"total_gb": round(total / 1024**3, 1), "free_gb": round(free / 1024**3, 1)}

    out["python"] = f"{sys.version.split()[0]} ({sys.executable})"
    out["node"] = _run(["node", "--version"])
    out["ffmpeg"] = _run(["ffmpeg", "-version"])
    out["git"] = _run(["git", "--version"])
    out["ollama"] = _run(["ollama", "--version"]) if shutil.which("ollama") else "not installed"

    # GPU / CUDA
    gpu: dict = {}
    smi = shutil.which("nvidia-smi")
    if smi:
        r = subprocess.run(
            [smi, "--query-gpu=name,memory.total,memory.free,driver_version",
             "--format=csv,noheader"],
            capture_output=True, text=True, timeout=20,
        )
        if r.stdout.strip():
            parts = [p.strip() for p in r.stdout.strip().splitlines()[0].split(",")]
            gpu = {
                "name": parts[0],
                "vram_total_mib": parts[1].split()[0] if len(parts) > 1 else None,
                "vram_free_mib": parts[2].split()[0] if len(parts) > 2 else None,
                "driver": parts[3] if len(parts) > 3 else None,
            }
        full = subprocess.run([smi], capture_output=True, text=True, timeout=20).stdout
        for line in full.splitlines():
            if "CUDA Version" in line:
                gpu["cuda_driver"] = line.split(":", 1)[1].strip()
                break
    out["gpu"] = gpu or {"detected": False}

    # torch (if importable)
    try:
        import torch  # type: ignore

        out["torch"] = {
            "version": torch.__version__,
            "cuda_available": torch.cuda.is_available(),
            "cuda_version": torch.version.cuda,
            "gpu": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None,
        }
    except Exception as exc:
        out["torch"] = f"not importable: {exc}"

    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "inventory.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=2)
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
