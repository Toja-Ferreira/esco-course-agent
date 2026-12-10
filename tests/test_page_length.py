import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "eval"))
import page_length as pl  # noqa: E402

PAGE = {"Learning outcomes": "01. Apply gel methods. O2. Write lab reports.\nDiscuss sources of error.",
        "Contents": "C1. C2. Protein extraction.\nCell culture.\nWrite lab reports.\nBlotting methods."}


def test_cut_keeps_n_real_sentences_in_page_order_with_their_labels():
    full = [s["text"] for s in pl.real(PAGE)]
    assert len(full) == 6                   # labels and the repeated sentence don't count
    for seed in range(50):
        short = pl.cut(PAGE, 4, random.Random(seed))
        kept = [s["text"] for s in pl.real(short)]
        assert kept == [s for s in full if s in kept] and len(kept) == 4
        assert [len(pl.real({k: v})) for k, v in short.items()] == [2, 2]
        assert ("C1. C2." in short["Contents"]) == ("Protein extraction." in kept)


def test_a_page_shorter_than_the_length_is_left_as_it_is():
    assert pl.cut(PAGE, 16, random.Random(0)) == PAGE


def test_rule_1_thresholds():
    assert pl.verdict(0.135, 2.0).startswith("thin pages cause")
    assert pl.verdict(0.134, -3).startswith("not shown")
    assert pl.verdict(0.3, 2.1).startswith("not the held-out pattern")
