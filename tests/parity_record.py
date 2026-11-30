"""The parity tests' results, written to results/<date>_parity_<hostname>.json.

Each test merges its section into the day's file for this machine. A results/ that
cannot be written only warns: the record must never fail a parity test.
"""

import json
import socket
import warnings
from datetime import date
from pathlib import Path

from esco_core.run_info import environment

RESULTS = Path(__file__).parent.parent / "results"


def path() -> Path:
    return RESULTS / f"{date.today().isoformat()}_parity_{socket.gethostname()}.json"


def record(section: str, **fields) -> dict:
    """Merge `fields` into `section`; return the section as it now stands."""
    p = path()
    try:
        data = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    except (OSError, ValueError):
        data = {}
    data["environment"] = environment()
    data.setdefault(section, {}).update(fields)
    try:
        p.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    except OSError as exc:
        warnings.warn(f"parity result not written to {p}: {exc}")
        print(f"WARNING: parity result not written to {p}: {exc}")
    return data[section]
