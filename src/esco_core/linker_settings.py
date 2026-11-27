"""Which linker profile runs: one server-wide setting, and a per-session
override for testers. Environment variables (see .env.example):

    LINKER_PROFILE        default | course_lines | course_lines_rerank (default: default)
    LINKER_TESTER_ROLES   comma-separated POF roles allowed to choose a profile per
                          session with ?linker=<profile> (default: empty, nobody)
    LINKER_NAMES_INDEX    the names index file (default: ESCO_DATA_DIR/<NAMES_FILE>)
    LINKER_RERANKER_PATH  a local directory with Qwen3-Reranker-4B (default: the
                          Hugging Face cache, pinned revision, never downloaded)
    LINKER_RERANK_DEVICE  the GPU for the reranker (default: cuda:0)

The role check for an override runs in the agent's backend, on the role POF's
backend returned for the logged-in user (pof_auth.current_user), never on
anything the page sends.
"""

from __future__ import annotations

import os

from esco_core.linker import PROFILES, needs

DEFAULT = "default"
# What a profile runs as when its resources are missing: rerank -> course_lines -> default.
FALLBACK = {"course_lines_rerank": "course_lines", "course_lines": DEFAULT}


def server_profile() -> tuple[str, str | None]:
    """(the server-wide profile, a warning if the setting was invalid)."""
    p = (os.environ.get("LINKER_PROFILE") or DEFAULT).strip()
    if p not in PROFILES:
        return DEFAULT, f"LINKER_PROFILE={p!r} is not one of {list(PROFILES)}; using {DEFAULT!r}"
    return p, None


def tester_roles() -> frozenset[str]:
    return frozenset(r.strip() for r in os.environ.get("LINKER_TESTER_ROLES", "").split(",")
                     if r.strip())


def usable_profiles() -> set[str]:
    """Profiles a session can run with: the server's and what it falls back to,
    or all of them once some role may override. Only their resources are loaded."""
    if tester_roles():
        return set(PROFILES)
    out, p = {DEFAULT}, server_profile()[0]
    while p != DEFAULT:
        out.add(p)
        p = FALLBACK[p]
    return out


def resources_needed() -> set[str]:
    """Resources of the usable profiles (the rerank profile falls back to
    course_lines, so with it the names index is loaded too)."""
    return set().union(*(needs(p) for p in usable_profiles()))


def choose(requested: str | None, role: str | None) -> dict:
    """A session's profile. requested: the ?linker= value (None if absent).
    role: the POF role from the backend's own check of the login (None without a
    POF login). Returns {"requested", "profile", "chosen_by", "override_refused"}:
    profile is what the session asks the linker for; override_refused says why a
    requested override was ignored (it is then logged)."""
    server = server_profile()[0]
    requested = (requested or "").strip() or None
    out = {"requested": requested or server, "profile": server, "chosen_by": "server",
           "override_refused": None}
    if requested is None or requested == server:
        return out
    roles = tester_roles()
    if requested not in PROFILES:
        out["override_refused"] = f"unknown profile {requested!r}"
    elif not roles:
        out["override_refused"] = "LINKER_TESTER_ROLES is empty"
    elif not role or role not in roles:
        out["override_refused"] = f"role {role!r} is not in LINKER_TESTER_ROLES"
    else:
        out.update(profile=requested, chosen_by="tester override")
    return out
