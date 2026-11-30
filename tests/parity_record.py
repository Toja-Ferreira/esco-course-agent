"""The parity tests' results, written to results/<date>_parity_<host>.json.

Written only with PARITY_WRITE=1 (the VM checklist sets it), so an ordinary test run
leaves results/ alone; otherwise sections are kept in memory only.
<host> is PARITY_HOST, or the hostname (a container's is random: set PARITY_HOST there).
Each test merges its section, with its own environment block, into the day's file. A results/ that
cannot be written only warns: the record must never fail a parity test.
"""

import json
import os
import socket
import warnings
from datetime import date
from pathlib import Path

from esco_core.run_info import environment

RESULTS = Path(__file__).parent.parent / "results"
_unwritten: dict = {}   # this run's sections when PARITY_WRITE is not 1


def path() -> Path:
    host = os.environ.get("PARITY_HOST", "").strip() or socket.gethostname()
    return RESULTS / f"{date.today().isoformat()}_parity_{host}.json"


def record(section: str, **fields) -> dict:
    """Merge `fields` into `section`; return the section as it now stands."""
    if os.environ.get("PARITY_WRITE", "").strip() != "1":
        _unwritten.setdefault(section, {}).update(fields, environment=environment())
        return _unwritten[section]
    p = path()
    try:
        data = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    except (OSError, ValueError):
        data = {}
    data.pop("environment", None)   # a file from before per-section environments
    # each section keeps the environment it ran in (sections may come from different runs)
    data.setdefault(section, {}).update(fields, environment=environment())
    try:
        p.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    except OSError as exc:
        warnings.warn(f"parity result not written to {p}: {exc}")
        print(f"WARNING: parity result not written to {p}: {exc}")
    return data[section]
