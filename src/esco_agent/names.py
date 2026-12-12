"""ESCO names in the session's language.

Everything the teacher sees, and every name the assistant is given, is in the session's
language (POF's PT/EN toggle). Search, the judge and the logs keep the English label and
the URI. Portuguese names and descriptions come from ESCO v1.2.1 (texts.parquet); where
ESCO has no Portuguese name, the English one is used.
"""

from __future__ import annotations

import functools
import html
import re

_TAG = re.compile(r"</?[A-Za-z][^>]*>")


def plain(text: str) -> str:
    """ESCO's text as plain text: Portuguese ESCO italicises foreign words with <i>...</i> (12 definitions and 2
    names), and 3 English definitions have &amp;. Pages escape what they show, so tags would appear literally."""
    return html.unescape(_TAG.sub("", text or "")).strip()


@functools.cache
def pt_names() -> dict[str, tuple[str, str]]:
    """ESCO id -> (Portuguese label, Portuguese description). Empty if the data isn't there."""
    import pandas as pd

    from esco_core.linker import data_dir
    try:
        t = pd.read_parquet(data_dir() / "texts.parquet",
                            columns=["conceptUri", "language", "preferredLabel", "description"])
    except Exception:
        return {}
    t = t[(t["language"] == "pt") & t["preferredLabel"].fillna("").str.strip().astype(bool)]
    return {u.rsplit("/", 1)[-1]: (lab, d or "")
            for u, lab, d in zip(t["conceptUri"], t["preferredLabel"], t["description"])}


def name(i: str | None, label: str, language: str | None) -> str:
    """The name to show for ESCO concept `i` (English `label`) in `language`."""
    if language == "pt" and i:
        pt = pt_names().get(i)
        if pt:
            return plain(pt[0])
    return plain(label)


def described(i: str | None, text: str, language: str | None) -> str:
    """The ESCO description to show in `language` (English `text` otherwise)."""
    if language == "pt" and i:
        pt = pt_names().get(i)
        if pt and pt[1]:
            return plain(pt[1])
    return plain(text)


def other_names(i: str | None, label: str, language: str | None) -> set[str]:
    """The concept's names in the languages other than `language` (for the reply check)."""
    shown = name(i, label, language)
    every = {label, name(i, label, "pt")}
    return {x for x in every if x and x.casefold() != shown.casefold()}
