import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "eval"))
import subject_area as sa  # noqa: E402


def test_only_listed_fields_are_accepted():
    assert len(sa.fields()) > 70 and sa.fields()["0533"] == "physics"
    assert sa.field_of('{"field": "0533"}') == "0533"
    for bad in ('{"field": "0530"}', '{"field": 533}', '{"field": ["0533"]}', "[]", "physics", "{}"):
        assert sa.field_of(bad) is None


def test_the_model_sees_no_name():
    assert sa.message({"Learning outcomes": "a", "Contents": "b"}) == "Learning outcomes:\na\n\nContents:\nb"


def test_the_check_sheet_is_10_dev_area_and_20_other_units():
    units = {"d1": {"group": "dev", "field": "0613"}, "d2": {"group": "dev", "field": "0542"},
             "h": {"group": "held-out", "field": "0613"}, "one": {"group": "unused", "field": "0541"}}
    units |= {f"p{i}": {"group": "unused", "field": "0612"} for i in range(30)}     # 061, as d1
    units |= {f"o{i}": {"group": "unused", "field": "0421"} for i in range(50)}
    chosen = sa.pick(units)
    got = [units[k]["field"] for k in chosen]
    assert len(set(chosen)) == 30 and all(units[k]["group"] == "unused" for k in chosen)
    assert (got.count("0612"), got.count("0541"), got.count("0421")) == (9, 1, 20)
    assert chosen == sa.pick(units)


def test_the_draw_takes_2_per_dev_area_and_12_outside():
    units = {f"d{i}": {"group": "dev", "field": f} for i, f in enumerate(("0613", "0541"))}
    units |= {f"{f}{i}": {"group": "unused", "field": f} for f in ("0612", "0542", "0421", "0912") for i in range(20)}
    units["h"] = {"group": "held-out", "field": "0421"}
    arms = sa.draw(units)
    assert [units[k]["field"] for k in arms["D"]] == ["0542", "0542", "0612", "0612"]
    assert len(set(arms["E"])) == 12 and {units[k]["field"] for k in arms["E"]} <= {"0421", "0912"} and "h" not in arms["E"]
    assert arms == sa.draw(dict(reversed(units.items())))
