"""The page's own JavaScript (static/index.html), run in headless Chromium.

The page is opened from disk with every request to the server answered with an
error, so only its functions are used: the tests set the panel's state, put a
reply in the chat and look at what the page draws. Skipped without Playwright's
Chromium.
"""

from pathlib import Path

import pytest

PAGE = Path(__file__).parent.parent / "src/esco_agent/web/static/index.html"
sync_api = pytest.importorskip("playwright.sync_api")


@pytest.fixture(scope="module")
def page():
    try:
        pw = sync_api.sync_playwright().start()
        browser = pw.chromium.launch()
    except Exception as exc:          # no browser installed
        pytest.skip(f"Chromium not available: {exc}")
    pg = browser.new_page()
    pg.route("**/api/**", lambda route: route.fulfill(status=503, body="{}"))
    pg.goto(PAGE.as_uri())
    yield pg
    browser.close()
    pw.stop()


def show(page, state: dict, replies: list[str], lang: str = "pt") -> None:
    """Set the panel's state and put the replies in the chat, as the page would."""
    page.evaluate("""([state, replies, l]) => {
        lang = l;
        panelState = { skills: [], text_changes: [], occupations: [], ...state };
        document.getElementById("chat").innerHTML = "";
        lastStatus = {}; lastChanges = {}; lastOcc = "";
        renderPanel();
        for (const r of replies) addMessage({ role: "assistant", content: r });
    }""", [state, replies, lang])


def links(page) -> list[tuple[str, str]]:
    """(text, skill number or "o" + occupation rank) of every link in the chat."""
    return [tuple(x) for x in page.evaluate("""() => [...document.querySelectorAll("#chat button.ref")]
        .map(b => [b.textContent, b.dataset.n || "o" + b.dataset.o])""")]


def skill(n, label, **kw):
    return {"number": n, "label": label, "type": "knowledge", "status": "accepted",
            "reuse": "", "in_text": True, "definition": "", "evidence": [],
            "url": "https://esco", **kw}


GENETICS = {"skills": [skill(1, "genetics"), skill(7, "genetic engineering")]}


@pytest.mark.parametrize("reply", [
    "A lista cobre **genetics** (1) e **genetic engineering** (7).",
    "1. **genetics** - \"This course...\" (Objectives)",
    "- genetics: a base da UC",
    "Quer manter «genetics»?",
])
def test_a_skill_is_linked_where_the_reply_refers_to_the_list_item(page, reply):
    show(page, GENETICS, [reply])
    assert ("genetics", "1") in links(page)


@pytest.mark.parametrize("reply", [
    "A UC é uma introdução à genetics de vários organismos.",   # prose
    "Exemplos: medical genetics, tissue cytogenetics.",          # part of another name
    "the genetics of bacteria (2 sessions)",
    "genetics (3) is another item's number",
])
def test_the_same_word_in_prose_is_not_linked(page, reply):
    show(page, GENETICS, [reply])
    assert ("genetics", "1") not in links(page)


def test_a_list_of_numbered_items_links_each_one(page):
    show(page, GENETICS, ["Na lista:\n- 1. genetics\n- 7. genetic engineering"])
    assert links(page) == [("genetics", "1"), ("genetic engineering", "7")]


def test_a_skill_card_does_not_say_how_the_skill_was_found(page):
    show(page, {"skills": [skill(1, "genetics", evidence=[
        {"section": "Objectives", "text": "An introduction to modern genetics."}])]}, [])
    card = page.text_content('#panel details.skill[data-n="1"]')
    assert "No seu texto" in card and "Encontrada por" not in card and "pesquisa" not in card


def test_a_skill_shown_by_an_accepted_text_change_is_not_marked_not_in_the_text(page):
    accepted = skill(23, "stem cells", in_text=False, change_evidence={
        "change": 1, "section": "Contents", "text": "THEME VII. Stem cells and pluripotency."})
    show(page, {"skills": [accepted, skill(24, "bioethics", in_text=False)]}, [])
    card = page.text_content('#panel details.skill[data-n="23"]')
    assert "não está no texto" not in card
    assert "THEME VII. Stem cells and pluripotency." in card and "alteração 1 aceite" in card
    assert "não está no texto" in page.text_content('#panel details.skill[data-n="24"]')
