"""What a timing or parity result was run on, recorded with it."""

from __future__ import annotations

import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path


def esco_version() -> str | None:
    """ESCO_VERSION (the commit, set in the image); outside the image, git's HEAD."""
    v = os.environ.get("ESCO_VERSION", "").strip()
    if v:
        return v
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=Path(__file__).parent,
                              capture_output=True, text=True, check=True).stdout.strip() or None
    except (OSError, subprocess.CalledProcessError):
        return None


def environment() -> dict:
    try:
        import torch
        torch_v, cuda_v = torch.__version__, torch.version.cuda
        gpu = torch.cuda.get_device_name(0) if torch.cuda.is_available() else None
    except Exception:   # no torch: still record the rest
        torch_v = cuda_v = gpu = None
    return {"esco_version": esco_version(), "torch": torch_v, "cuda": cuda_v, "gpu": gpu,
            "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds")}
