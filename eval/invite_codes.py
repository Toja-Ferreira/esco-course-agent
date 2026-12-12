"""Participant codes of the invited teachers (plan amendment, A6): the app's own code for each email.

Runs on the VM, inside the app's container (that is where the salt is). Emails come from stdin, one per line,
and are never printed or saved; only their codes are added to results/invited_codes.txt, which git ignores.

    docker exec -i esco-assistant python -c "$(cat eval/invite_codes.py)"            # then the emails, Ctrl+D
    docker exec -i esco-assistant python -c "$(cat eval/invite_codes.py)" --pilot    # results/pilot_codes.txt
"""

import argparse
import os
import sys
from pathlib import Path

from esco_agent.web.app import hash_email, load_salt

ap = argparse.ArgumentParser(description="Adds participant codes for the emails on stdin.")
ap.add_argument("--pilot", action="store_true", help="people of the pilot, who are left out of the study")
ap.add_argument("--results", default="results")
a = ap.parse_args()

# load_salt would make a new salt, and codes that match no session
if not (os.environ.get("ESCO_SALT") or (Path(a.results) / ".salt").is_file()):
    sys.exit("No salt here: run this where the app runs. Nothing was added.")
emails = [(n, line.strip()) for n, line in enumerate(sys.stdin, 1) if line.strip()]
bad = [n for n, e in emails if e.count("@") != 1 or any(c in e for c in " ,;<>\t")]
if bad:                                    # line numbers only: an email is never printed
    sys.exit(f"Not one email per line, see line(s) {bad}. Nothing was added.")
out = Path(a.results) / ("pilot_codes.txt" if a.pilot else "invited_codes.txt")
have = set(out.read_text().split()) if out.exists() else set()
salt = load_salt(a.results)
new = {hash_email(e, salt) for _, e in emails} - have
with open(os.open(out, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600), "a") as fh:
    fh.writelines(f"{c}\n" for c in sorted(new))   # sorted: not the order the emails came in
print(f"{len(new)} added")
