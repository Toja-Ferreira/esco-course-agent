"""POF roles of the invited teachers, for docs/study_runbook.md. Runs on the VM, inside POF's backend container,
and prints no email. Invited = ESCO_INVITED_EMAILS, as the container has it.

Why: POF opens the assistant only to the roles esco_test and administrator, and the invite gives esco_test only on
a person's FIRST login. Someone who already has an account (pending, teacher or staff) must be switched.

ACTION=count    how many accounts per role, in all and among the invited
ACTION=switch   invited accounts that are pending, teacher or staff become esco_test; prints "id role" for the
                teachers and staff, to restore later
ACTION=restore  reads those "id role" lines from stdin and gives the roles back
"""

import os
import sys
from collections import Counter

from api.models import User

action = os.environ.get("ACTION")
invited = {e.strip().lower() for e in os.environ.get("ESCO_INVITED_EMAILS", "").split(",") if e.strip()}
users = [u for u in User.objects.all() if (u.ua_email or "").strip().lower() in invited]
if action == "count":
    print("all accounts:", dict(Counter(User.objects.values_list("role", flat=True))))
    print("invited:", len(invited), "| with an account:", dict(Counter(u.role for u in users)),
          "| no account yet:", len(invited) - len(users))
elif action == "switch":
    todo = [u for u in users if u.role in ("pending", "teacher", "staff")]
    for u in todo:
        if u.role != "pending":
            print(u.id, u.role, flush=True)          # before the change: a role is never lost
        u.role = "esco_test"
        u.save(update_fields=["role"])
    print(len(todo), "switched to esco_test", file=sys.stderr)
elif action == "restore":
    done = 0
    for line in sys.stdin:
        if line.strip():
            uid, role = line.split()
            done += User.objects.filter(id=uid, role="esco_test").update(role=role)
    print(done, "restored", file=sys.stderr)
else:
    sys.exit("set ACTION to count, switch or restore")
