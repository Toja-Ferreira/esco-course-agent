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
RERANK = "course_lines_rerank"
# What a profile runs as when its resources are missing. A study session runs only
# default or course_lines_rerank, so the rerank profile falls back to default, never
# to course_lines.
FALLBACK = {RERANK: DEFAULT, "course_lines": DEFAULT}
# A first turn on course_lines_rerank links the whole course text on course_lines
# (only its search phrases are reranked): that call is part of the rerank version.
WHOLE_TEXT = "course_lines"


def needs_for(profile: str) -> set[str]:
    """Resources a profile needs to run as itself; the rerank profile also needs
    what its whole-text call (course_lines) needs."""
    return needs(profile) | (needs(WHOLE_TEXT) if profile == RERANK else set())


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
    if RERANK in out:
        out.add(WHOLE_TEXT)       # its whole-text call, not a version of its own
    return out


def resources_needed() -> set[str]:
    """Resources of the usable profiles (with the rerank profile, the names index
    too, for its whole-text call)."""
    return set().union(*(needs_for(p) for p in usable_profiles()))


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
