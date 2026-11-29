"""The Dockerfile's GPU step, run in sh with every command it calls replaced by a
stub that only records it: the CPU build runs nothing, the GPU build installs a C
compiler (Triton needs one) before the CUDA torch."""

import re
import subprocess
from pathlib import Path

DOCKERFILE = Path(__file__).parent.parent / "Dockerfile"


def gpu_step() -> str:
    text = DOCKERFILE.read_text(encoding="utf-8")
    run = re.search(r'^RUN (if \[ "\$TORCH_VARIANT" != "cpu" \];.*?fi)\s*$', text, re.S | re.M).group(1)
    return run.replace("\\\n", " ")


def run_step(tmp_path, variant: str) -> list[str]:
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    log = tmp_path / "calls"
    # -f: no globbing, so "rm -rf /var/lib/apt/lists/*" is recorded as written
    for cmd in ("apt-get", "pip", "rm"):
        stub = bin_ / cmd
        stub.write_text(f'#!/bin/sh\necho "{cmd} $*" >> "{log}"\n')
        stub.chmod(0o755)
    subprocess.run(["sh", "-efc", gpu_step()], check=True,
                   env={"PATH": f"{bin_}:/usr/bin:/bin", "TORCH_VARIANT": variant})
    return log.read_text().splitlines() if log.exists() else []


def test_the_cpu_build_runs_nothing_in_the_gpu_step(tmp_path):
    assert run_step(tmp_path, "cpu") == []


def test_the_gpu_build_installs_a_c_compiler_before_the_cuda_torch(tmp_path):
    calls = run_step(tmp_path, "cu126")
    assert calls[:3] == ["apt-get update",
                         "apt-get install -y --no-install-recommends gcc libc6-dev",
                         "rm -rf /var/lib/apt/lists/*"]
    assert calls[3:5] == ["pip uninstall -y torch",
                          "pip install torch==2.14.0 --index-url https://download.pytorch.org/whl/cu126"]
