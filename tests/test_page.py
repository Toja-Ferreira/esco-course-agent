"""The page's own JavaScript (static/index.html), run in headless Chromium.

The page is served from disk with every request to the server answered with an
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
    # served from a made-up address: the page itself, and an error for every API call
    pg.route("http://page.test/**", lambda route: route.fulfill(
        status=503, body="{}") if "/api/" in route.request.url else route.fulfill(
        body=PAGE.read_text(encoding="utf-8"), content_type="text/html"))
    pg.goto("http://page.test/")
    yield pg
    browser.close()
    pw.stop()


def show(page, state: dict, replies: list[str], lang: str = "pt") -> None:
    """Set the panel's state and put the replies in the chat, as the page would."""
    page.evaluate("""([state, replies, l]) => {
        lang = l; showChat();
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


GENETICIST = {"rank": 1, "label": "geneticist", "isco_group": "2131", "matched_on": ["genetics"],
              "url": "https://esco", "gap": None,
              "description": "Geneticists research the field of genetics.",
              "essential": [{"label": "genetics", "number": 1, "on_list": True},
                            {"label": "medical genetics", "number": None, "on_list": False}]}


def test_an_occupation_card_shows_its_description_and_essential_skills(page):
    show(page, {**GENETICS, "occupations": [GENETICIST]}, [])
    card = page.locator('#panel details.occ[data-o="1"]')
    text = card.text_content()
    assert "Geneticists research the field of genetics." in text
    assert "Competências essenciais na ESCO: 1 de 2 na lista" in text
    assert card.locator("ul.ess li.on").text_content() == "genetics na lista"
    assert "Para ver o que falta" not in text


def test_the_occupation_button_sends_the_gap_check_and_logs_it(page):
    show(page, {**GENETICS, "occupations": [GENETICIST]}, [])
    page.evaluate("session = 's1'")
    page.locator('#panel details.occ[data-o="1"] summary').click()
    with page.expect_request(lambda r: r.url.endswith("api/ui") and "button" in (r.post_data or "")) as ui:
        page.get_by_role("button", name="Aproximar a UC desta ocupação").click()
    assert ui.value.post_data_json == {"session": "s1", "event": "button",
                                       "kind": "occupation_gap", "number": 1}
    assert page.locator("#chat .msg.user").last.text_content() == "O que falta para geneticist?"


def test_a_portuguese_name_on_the_panel_still_links_the_english_name_in_the_reply(page):
    show(page, {"skills": [skill(1, "genética", label_en="genetics")]},
         ["A lista cobre **genetics** (1)."])
    assert links(page) == [("genetics", "1")]
    assert "genética" in page.text_content('#panel details.skill[data-n="1"] summary')


@pytest.mark.parametrize("width", [1366, 1920, 2560])
def test_the_chat_keeps_a_reading_width_and_the_list_takes_the_rest(page, width):
    page.set_viewport_size({"width": width, "height": 900})
    many = {**GENETICS, "occupations": [{**GENETICIST, "rank": r, "label": "a very long occupation name " * 3}
                                        for r in (1, 2, 3)]}
    show(page, many, ["A lista cobre **genetics** (1)."])
    box = page.evaluate("""() => { const r = id => document.getElementById(id).getBoundingClientRect();
        const p = r('panel'), cols = getComputedStyle(document.querySelector('#panel .cards')).gridTemplateColumns;
        const over = [...document.querySelectorAll('#panel *')].some(e => e.getBoundingClientRect().right > p.right + 1);
        return { chat: r('chat').left, chatW: document.querySelector('.chatcol').getBoundingClientRect().width,
                 panelL: p.left, panelR: p.right, cols: cols.split(' ').length, over,
                 page: document.documentElement.scrollWidth }; }""")
    assert box["chat"] == 48 and box["chatW"] == 780                 # full width, 48 px sides
    assert box["panelL"] - (48 + 780) == pytest.approx(44, abs=1)    # the gap
    assert box["panelR"] == pytest.approx(width - 48, abs=1)          # the list takes the rest
    assert box["cols"] == (2 if box["panelR"] - box["panelL"] > 1100 else 1)
    assert not box["over"] and box["page"] <= width                  # nothing overflows
    page.set_viewport_size({"width": 1280, "height": 720})


def test_a_portuguese_panel_shows_the_english_esco_name_under_the_portuguese_one(page):
    occ = {**GENETICIST, "label": "Geneticista", "label_en": "geneticist"}
    show(page, {"skills": [skill(1, "genética", label_en="genetics"),
                           skill(2, "Haskell", label_en="Haskell")],       # same name: shown once
                "occupations": [occ]}, [])
    en = lambda sel: page.locator(f"#panel {sel} summary .label small.en").all_text_contents()
    assert en('details.skill[data-n="1"]') == ["genetics"]
    assert page.text_content('#panel details.skill[data-n="1"] summary .label').startswith("genética")
    assert en('details.skill[data-n="2"]') == []
    assert en('details.occ[data-o="1"]') == ["geneticist"]


@pytest.mark.parametrize("lang,slow,queued,plain", [
    ("pt", "A procurar competências na ESCO (pode demorar até um minuto e meio)",
     "Outro docente está a usar o assistente: a resposta pode demorar um pouco mais.",
     "A pesquisar na ESCO (20 pesquisas)"),
    ("en", "Searching ESCO skills (may take up to a minute and a half)",
     "Another teacher is using the assistant, so this may take a little longer.",
     "Searching ESCO (20 searches)"),
])
def test_a_reranked_first_turn_says_how_long_the_search_may_take(page, lang, slow, queued, plain):
    show(page, {}, [], lang=lang)
    def step(detail):
        return page.evaluate("""(d) => {
            steps = []; typing(true);
            showStep({ stage: "reading" }); showStep({ stage: "searching", n: 20, ...d });
            const li = document.querySelector(".msg.typing .steps li:last-child");
            const out = [li.querySelector(":scope > span:not(.ic)").firstChild.textContent,
                         li.querySelector(".note")?.textContent || null];
            typing(false); return out; }""", detail)
    assert step({"slow": True}) == [slow + "…", None]
    # another session's phrases are queued ahead: a note under the step
    assert step({"slow": True, "queued": True}) == [slow + "…", queued]
    # other profiles (no "slow"): the usual step
    assert step({}) == [plain + "…", None]


def test_skills_from_an_accepted_change_show_where_they_come_from(page):
    target = skill(23, "células estaminais", in_text=False, from_change=1, change_evidence={
        "change": 1, "section": "Contents", "text": "THEME VII. Stem cells and pluripotency."})
    after = skill(24, "bioética", status="pending", after_change=1)
    show(page, {"skills": [target, after, skill(1, "genética")]}, [])
    pills = lambda n: page.locator(f'#panel details.skill[data-n="{n}"] summary .pills .tag').all_text_contents()
    assert pills(23) == ["Da alteração 1 (por aplicar na página)"]
    assert pills(24) == ["Sugerida após a alteração 1"]
    assert pills(1) == []
    show(page, {"skills": [target, after]}, [], lang="en")
    assert pills(23) == ["From change 1 (not yet on the page)"]
    assert pills(24) == ["Suggested after change 1"]


def test_finish_lists_each_accepted_change_to_apply_with_its_section_and_text(page):
    page.evaluate("""() => { lang = 'pt'; renderReview({ expected: 'x', chat: [], questions: { sus: [], statements: [],
        open: [], scale: ['a', 'b'] }, skills: [{ label: 'células estaminais', in_text: false, from_change: 1,
        change_evidence: { change: 1 } }],
        text_changes: [{ number: 1, section: 'Contents', text: 'THEME VII. Stem cells and pluripotency.' }] }); }""")
    recap = page.text_content("#recap")
    assert "Alterações aceites, por aplicar na página da UC" in recap
    assert "Alteração 1 · secção «Contents»" in recap and "THEME VII. Stem cells and pluripotency." in recap
    assert "Da alteração 1 (por aplicar na página)" in recap and "não está no texto" not in recap
