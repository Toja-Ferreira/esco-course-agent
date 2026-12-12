"""The review design in a real browser against the real server (fake models): the step indicator, the cards,
a reload and a language switch in the middle, a page with 40 suggestions, one with none, and a first turn
that fails. Skipped without Playwright's Chromium."""

import asyncio
import json
import socket
import threading
import time
from pathlib import Path

import pytest
import uvicorn
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver
from test_assistant import FAKE_ESCO, Agent, call
from test_review import BigJudge

from esco_agent import names
from esco_agent.names import name as esco_name
from esco_agent.assistant import Esco, build_assistant
from esco_agent.web.app import Sessions, create_app
from pt_spelling import NOT_PORTUGUESE

sync_api = pytest.importorskip("playwright.sync_api")

PAGE_DOCS = Path(__file__).parent.parent / "docs"
LONG = "It covers methods, tools and practices used in laboratories, in the field and in industry. " * 4


@pytest.fixture(scope="module")
def browser():
    pw = sync_api.sync_playwright().start()
    try:
        b = pw.chromium.launch()
    except Exception as exc:
        pw.stop()
        pytest.skip(f"Chromium not available: {exc}")
    yield b
    b.close()
    pw.stop()


@pytest.fixture
def app(tmp_path, monkeypatch):
    """start(n suggestions, the assistant's replies) -> (address, the server's sessions, the judge)."""
    monkeypatch.setenv("REVIEW_DESIGN", "1")
    monkeypatch.delenv("CONTRAST_STEP", raising=False)
    monkeypatch.setattr(names, "name", lambda i, label, lang: f"tema {i[1:]}" if lang == "pt" else label)
    running = []

    def start(n=20, *replies):
        async def link(text, k):
            return [{"id": f"t{i}", "label": f"topic {i}", "type": "knowledge", "score": 0.5,
                     "description": f"About topic {i}. {LONG}"} for i in range(1, max(n, 5) + 1)]
        judge = BigJudge()
        judge.n = n
        graph = build_assistant(Esco(link, FAKE_ESCO.search_occupations, FAKE_ESCO.get_occupation_skills),
                                Agent(*replies), judge, InMemorySaver())
        sessions = Sessions(graph=graph, model="fake", results_dir=str(tmp_path))
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(create_app(sessions, False, False), port=port, log_level="error"))
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        while not server.started:
            time.sleep(0.02)
        running.append((server, thread))
        return f"http://127.0.0.1:{port}/", sessions, judge
    yield start
    for server, thread in running:
        server.should_exit = True
        thread.join(5)


def lines(n):
    return "\n".join(f"Students practise topic number {i} in the laboratory." for i in range(1, n + 1))


def open_page(browser, url, lang="pt", n=20, **kw):
    """The start screen filled in and the course page pasted."""
    pg = browser.new_page(**{"viewport": {"width": 1366, "height": 768}, **kw})
    pg.set_default_timeout(8000)
    pg.goto(url)
    if "embed=1" not in url:                        # inside POF the site's own switch is used
        pg.locator(f'#langs button[data-lang="{lang}"]').click()
    assert phase(pg) == 1
    pg.fill("#email", "t@ua.pt")
    pg.check('input[name="esco-used"][value="no"]')
    pg.fill("#uc-name", "Topics")
    pg.fill("#expected-list input >> nth=0", "practise topics")
    pg.click("#start")
    pg.wait_for_selector("#s2.on")
    assert phase(pg) == 1 and not pg.is_visible("#finish")
    pg.fill("#box", f"Learning outcomes\n{lines(n)}\nContents\nNothing more is said about these topics here.")
    pg.click("#send")
    return pg


def phase(pg) -> int:
    """The current step, from the indicator, which must be in view."""
    # failed twice on 11 Dec: Chromium cut /api/me (ERR_NETWORK_CHANGED), which the page now asks again
    state = "() => JSON.stringify({ me, stage, session, body: document.body.className, hint: document.querySelector('#phases p').textContent })"
    assert pg.is_visible("#phases") and pg.text_content("#phases p").strip(), pg.evaluate(state)
    return [x == "step" for x in pg.eval_on_selector_all("#phases li", "e => e.map(x => x.getAttribute('aria-current'))")].index(True) + 1


def count(pg) -> str:
    return pg.text_content("#cardwrap .top .n")


def answer(pg, key):
    with pg.expect_response("**/api/review"):
        pg.check(f"#a-{key}")


def record(sessions) -> dict:
    (s,) = sessions.sessions.values()
    return json.loads(s["path"].read_text(encoding="utf-8"))


def test_a_whole_review_then_text_for_a_skill_the_page_does_not_show(browser, app):
    url, sessions, _ = app(20, AIMessage("Claro."))
    pg = open_page(browser, url)
    pg.wait_for_selector("#scards.on")
    assert phase(pg) == 2 and count(pg) == "1 de 16"
    card = pg.text_content("#cardwrap")
    assert "tema 1" in card and "About topic 1." in card and "Students practise topic number 1 in" in card
    assert "A UC ensina esta competência, tal como a ESCO a define?" in card
    assert "topic 1 " not in card.replace("About topic 1", "")                   # no second name
    # the chat, the list and Finish are out of reach, and the next card waits for an answer
    assert not any(pg.is_visible(x) for x in ("#box", "#panel", "#finish", "#page-error", "#flip"))
    assert pg.is_disabled("#card-next") and pg.is_disabled("#card-back")

    answer(pg, "no")
    assert "Não fica na lista" in pg.text_content(".onlist")
    with pg.expect_response("**/api/review"):
        pg.check("#page-error")
    pg.click("#card-next")
    assert count(pg) == "2 de 16" and not pg.is_visible("#page-error") and pg.is_disabled("#card-next")
    answer(pg, "yes_not_shown")
    assert "Fica na lista" in pg.text_content(".onlist")
    pg.click("#card-next")
    answer(pg, "partly")
    with pg.expect_response("**/api/review"):
        pg.click("#flip")
    assert pg.text_content(".onlist strong") == "Fica na lista"
    pg.click("#card-back")
    assert count(pg) == "2 de 16" and pg.is_checked("#a-yes_not_shown")
    pg.click("#card-next")
    pg.click("#card-next")
    for _ in range(4, 17):
        answer(pg, "not_sure")
        pg.wait_for_timeout(5)
        if pg.text_content("#card-next") == "Concluir a revisão":
            break
        pg.click("#card-next")
    assert count(pg) == "16 de 16"
    pg.click("#card-next")
    pg.wait_for_selector("#s2.on")
    assert phase(pg) == 3 and pg.is_visible("#box") and pg.is_visible("#finish")
    assert "A sua lista, à direita, tem 2 competências" in pg.text_content("#chat")
    panel = pg.text_content("#panel")
    assert "Mais sugestões (4)" in panel and "Fora da lista (1)" in panel and "A sua resposta: Não" in panel
    assert not pg.evaluate("document.querySelector('details.more-group').open")
    assert "Manter todas" not in pg.text_content("#chips")
    rec = record(sessions)["review"]["answers"]
    assert [a["answer"] for a in rec.values()] == ["no", "yes_not_shown", "partly"] + ["not_sure"] * 13
    assert all(a["seconds"] is not None and 0 <= a["seconds"] < 60 for a in rec.values())
    assert list(rec.values())[0]["page_error"] and list(rec.values())[2]["override"]

    # one click asks for text for the skill the page doesn't show, and only for that one
    assert pg.locator('[data-key="show_text"]').count() == 1
    card = pg.locator('#panel details.skill[data-n="1"]')                     # first on the list: now number 1
    assert "respondeu que o texto não a mostra" in card.text_content() and "não está no texto" not in card.text_content()
    assert card.locator(".label .tag.warn").count() == 1                      # under the name, not beside it
    card.locator("summary").click()
    assert "Students practise topic number 2 in" in card.text_content()
    pg.click('[data-key="show_text"]')
    pg.wait_for_function("document.querySelector('#chat').textContent.includes('Claro.')")
    sent = [m for m in record(sessions)["chat"] if m["role"] == "user"][-1]
    assert sent["content"] == "A UC já ensina «tema 2», mas o texto não o mostra. Sugira texto."
    assert sent["from_button"] == "show_text"

    # finishing offers the 13 "not sure" skills, to add or not, and nothing else from the review
    pg.click("#finish")
    assert pg.locator("#dialog .item").count() == pg.locator("#dialog [data-unsure]").count() == 13
    assert "respondeu «Não sei» a estas 13 competências" in pg.text_content("#dialog")
    assert pg.locator("#all-keep").count() == 0 and pg.locator("#dialog :checked").count() == 0
    pg.locator("#dialog [data-unsure]").first.check()
    pg.click("#d-go")
    pg.wait_for_selector("#s3.on")
    end = record(sessions)
    assert [x["added"] for x in end["review"]["not_sure_at_finish"].values()] == [True] + [False] * 12
    assert len(end["agent"]["skills"]) == 3
    assert [x["answer"] for x in end["review"]["answers"].values()].count("not_sure") == 13
    assert phase(pg) == 4
    pg.close()


def test_a_reload_and_a_language_switch_in_the_middle(browser, app):
    url, sessions, _ = app()
    pg = open_page(browser, url, "en")
    pg.wait_for_selector("#scards.on")
    for key in ("yes_shown", "partly"):
        answer(pg, key)
        pg.click("#card-next")
    assert count(pg) == "3 of 16"
    pg.reload()
    pg.wait_for_selector("#scards.on")
    assert count(pg) == "3 of 16" and phase(pg) == 2 and not pg.is_visible("#box")
    pg.click("#card-back")
    assert pg.is_checked("#a-partly")
    with pg.expect_response("**/api/language"):              # as POF's toggle does
        pg.evaluate("setLanguage('pt')")
    pg.wait_for_function("document.querySelector('#cardwrap h1').textContent === 'tema 2'")
    assert count(pg) == "2 de 16" and pg.is_checked("#a-partly")
    assert "Rever as sugestões" in pg.text_content("#phases") and "Only partly" not in pg.text_content("#cardwrap")
    data = record(sessions)
    assert data["language_switches"][0]["stage"] == "review" and len(data["resumed"]) == 1
    assert len(data["review"]["answers"]) == 2
    pg.close()


def test_every_phase_is_timed_across_a_reload_and_hidden_time_is_not(browser, app):
    url, sessions, judge = app(1)
    works = BigJudge.ainvoke

    async def takes_a_while(messages):
        await asyncio.sleep(0.1)
        return await works(judge, messages)
    judge.ainvoke = takes_a_while
    pg = open_page(browser, url, "en")
    pg.wait_for_selector("#scards.on")
    pg.wait_for_timeout(600)
    pg.reload()
    pg.wait_for_selector("#scards.on")
    pg.wait_for_timeout(600)
    # hidden: the clock stops
    hide = "h => { Object.defineProperty(document, 'hidden', { value: h, configurable: true }); document.dispatchEvent(new Event('visibilitychange')); }"
    pg.evaluate(hide, True)
    pg.wait_for_timeout(1500)
    pg.evaluate(hide, False)
    answer(pg, "yes_shown")
    pg.click("#card-next")
    pg.wait_for_selector("#s2.on")
    pg.wait_for_timeout(300)
    pg.click("#finish")
    pg.click("#d-go")
    pg.wait_for_selector("#s3.on")
    pg.evaluate("document.querySelectorAll('#form input[type=radio][value=\"4\"]').forEach(x => x.click())")
    pg.wait_for_timeout(200)
    with pg.expect_response(lambda r: r.url.endswith("/api/time") and r.request.post_data_json["phase"] == "questions"):
        pg.click("#submit")
    data = record(sessions)
    assert data["answers"] and set(data["phase_seconds"]) == {"start", "page", "review", "chat", "questions"}
    assert 1.1 <= data["phase_seconds"]["review"] < 2.6
    pg.close()


def test_about_five_expected_skills_and_more_if_wanted(browser, app):
    url, _, _ = app()
    pg = browser.new_page()
    pg.goto(url)
    pg.wait_for_selector("#s1.on")
    pg.click('#langs button[data-lang="pt"]')            # English is the default (pilot, 12 Dec)
    assert pg.locator("#expected-list input").count() == 3 and "cerca de 5; mais, se quiser" in pg.text_content("#t-expected-hint")
    for _ in range(10):
        pg.click("#expected-add")
    assert pg.locator("#expected-list input").count() == 13 and pg.is_enabled("#expected-add")     # pilot 1: 13
    pg.close()


def test_a_refused_answer_shows_what_the_server_has(browser, app):
    url, _, _ = app()
    pg = open_page(browser, url, "en")
    pg.wait_for_selector("#scards.on")
    pg.route("**/api/review", lambda r: r.fulfill(status=503, body="{}"), times=1)
    pg.evaluate("document.getElementById('a-no').click()")       # one click: check() clicks again when the card is redrawn
    pg.wait_for_selector("#toast:visible")
    pg.wait_for_function("!document.querySelector('#a-no').checked")
    assert pg.is_disabled("#card-next") and pg.is_visible("#toast")
    answer(pg, "no")
    assert pg.is_enabled("#card-next")
    pg.close()


def test_forty_suggestions_are_seventeen_cards(browser, app):
    url, _, _ = app(40)
    pg = open_page(browser, url, "en", n=40)
    pg.wait_for_selector("#scards.on")
    assert count(pg) == "1 of 17"
    for i in range(17):
        answer(pg, "yes_shown")
        pg.click("#card-next")
    pg.wait_for_selector("#s2.on")
    assert "More suggestions (23)" in pg.text_content("#panel")
    pg.click("details.more-group > summary")
    pg.locator("details.more-group details.skill summary").first.click()
    with pg.expect_response("**/api/skill"):
        pg.locator('details.more-group [data-act="accept"]').first.click()
    pg.wait_for_function("document.querySelector('details.more-group > summary').textContent === 'More suggestions (22)'")
    assert pg.text_content("#panel h2 .count") == "18"
    pg.close()


def test_nothing_suggested_says_so_and_the_contents_open_the_review(browser, app):
    url, _, judge = app(0)
    pg = open_page(browser, url, "pt")
    pg.wait_for_function("document.querySelector('#chat').textContent.includes('não há nada para rever')")
    assert phase(pg) == 1 and pg.is_visible("#box") and not pg.is_visible("#scards")
    judge.n = 3
    pg.fill("#box", lines(20))
    pg.click("#send")
    pg.wait_for_selector("#scards.on")
    assert count(pg) == "1 de 3"
    pg.close()


def test_nothing_suggested_and_no_contents_goes_to_the_conversation(browser, app):
    url, _, _ = app(0)
    pg = open_page(browser, url, "pt")
    pg.wait_for_function("document.querySelector('#chat').textContent.includes('não há nada para rever')")
    pg.fill("#box", "não tem")
    pg.click("#send")
    pg.wait_for_selector("#finish:visible")
    assert phase(pg) == 3 and pg.is_visible("#box")
    pg.close()


def test_a_first_turn_that_fails_offers_to_try_again_then_the_review(browser, app):
    url, _, judge = app(5)
    works = BigJudge.ainvoke

    async def stalls(messages):
        raise asyncio.TimeoutError
    judge.ainvoke = stalls
    pg = open_page(browser, url, "en")
    pg.wait_for_selector("#chips .chip")
    assert pg.text_content("#chips") == "Try again" and phase(pg) == 1 and not pg.is_visible("#scards")
    judge.ainvoke = lambda messages: works(judge, messages)
    pg.click("#chips .chip")
    pg.wait_for_selector("#scards.on")
    assert count(pg) == "1 of 5"
    pg.close()


@pytest.mark.parametrize("lang", ["pt", "en"])
@pytest.mark.parametrize("width, height, embed", [(1366, 700, True), (1366, 768, False), (1920, 1080, True), (390, 844, False)])
def test_the_question_and_its_buttons_fit_the_window(browser, app, width, height, embed, lang):
    url, _, _ = app()
    pg = open_page(browser, url, lang, viewport={"width": width, "height": height})
    pg.wait_for_selector("#scards.on")
    if embed:
        pg.evaluate("document.body.classList.add('embed')")
    answer(pg, "no")                                        # the tallest: the tick and the list's status
    assert pg.evaluate("document.documentElement.scrollWidth") <= width
    if width > 1000:
        assert pg.evaluate("document.getElementById('card-next').getBoundingClientRect().bottom") <= height
    pg.close()


def test_the_review_texts_follow_the_house_rules(browser, app):
    import re
    url, _, _ = app()
    pg = browser.new_page()
    pg.goto(url)
    pg.wait_for_function("me.design === 'review'")
    texts = pg.evaluate("""() => ['phases', 'phaseHint', 'phasePaste', 'reviewSteps', 'question', 'answers', 'pageError', 'onList',
        'offList', 'putOn', 'takeOff', 'reviewDone', 'moreHint', 'notOnList', 'askText'].map(k => [T.pt[k], T.en[k]])""")
    flat = lambda x: [z for y in (x.values() if isinstance(x, dict) else x) for z in flat(y)] if not isinstance(x, str) else [x]  # noqa: E731
    pt, en = flat([p for p, _ in texts]), flat([e for _, e in texts])
    assert len(pt) == len(en)
    assert not [x for x in en if re.search(r"\bUC\b", x)]
    assert not [x for x in pt if re.search(NOT_PORTUGUESE, x, re.I)]
    # docs/study_texts.md quotes the page (the help dialog's long steps aside)
    doc = (PAGE_DOCS / "study_texts.md").read_text(encoding="utf-8")
    notes = pg.evaluate("""() => [T.pt.reviewPrivacy('[CONTACTO]'), T.en.reviewPrivacy('[CONTACT]'),
                                    T.pt.reviewPrivacyShort, T.en.reviewPrivacyShort]
        .map(x => x.replace(/<[^>]+>/g, '')).concat([T.pt.notSureLead(3), T.en.notSureLead(3), T.pt.addToList, T.en.addToList,
                T.pt.expectedFew, T.en.expectedFew])
                .concat([T.pt.reviewSteps[2], T.en.reviewSteps[2]].map(x => x.replace(/^.*?\\. (?=[EW]\\w+ (em|in) )/, '')))""")
    assert not [x for x in notes if x not in doc]
    assert not [x for x in pt + en if "<b>" not in x and x not in doc]
    assert not re.search(NOT_PORTUGUESE, doc, re.I)
    pg.close()


def test_a_cut_first_request_is_asked_again(browser, app):
    url, _, _ = app()
    pg = browser.new_page()
    cut = []
    pg.route("**/api/me", lambda r: (cut.append(1), r.abort("internetdisconnected")) if len(cut) < 2 else r.continue_())
    pg.goto(url)
    pg.wait_for_selector("#s1.on")
    assert len(cut) == 2 and phase(pg) == 1 and "DeepSeek" in pg.text_content("#t-privacy")
    pg.close()


@pytest.mark.parametrize("lang", ["pt", "en"])
@pytest.mark.parametrize("width, height, embed", [(1366, 768, True), (1366, 768, False), (1920, 1080, True), (390, 844, True)])
def test_the_start_screen_shows_the_data_note_and_continue_without_scrolling(browser, app, monkeypatch, width, height, embed, lang):
    monkeypatch.setenv("STUDY_CONTACT", "a.long.contact.address@example.org")
    url, _, _ = app()
    pg = browser.new_page(viewport={"width": width, "height": height})
    pg.goto(url + ("?embed=1" if embed else ""))
    pg.wait_for_selector("#s1.on")
    pg.evaluate(f"lang = '{lang}'; applyLang()")
    if embed:                                              # inside POF the login gives the email
        pg.evaluate("document.getElementById('email-block').style.display = 'none'")
    box = lambda x: pg.evaluate(f"(({{top, bottom, left, right}}) => ({{top, bottom, left, right}}))(document.getElementById('{x}').getBoundingClientRect())")  # noqa: E731
    start, note, field = box("start"), box("t-privacy"), box("uc-name")
    assert start["top"] > note["bottom"]                                       # "Continue" on its own row, under the data line
    assert abs(start["right"] - field["right"]) <= 1                           # flush with the fields' right edge
    assert pg.evaluate("document.querySelector('#s1 .intro').contains(document.getElementById('t-esco-credit'))")
    if width < 1000:                                                           # one column: full width, at the end
        assert abs(start["left"] - field["left"]) <= 1
        return pg.close()
    for x in ("t-privacy", "start"):
        assert box(x)["bottom"] <= height - 8, x                               # CI's fonts are a little taller
    pg.close()


@pytest.mark.parametrize("lang, until, says", [("pt", "até à publicação dos resultados", "processados pela DeepSeek, uma empresa externa, fora da União Europeia"),
                                               ("en", "until the results are published", "processed by DeepSeek, an outside company, outside the European Union")])
def test_the_start_screen_says_who_processes_the_data_until_when_and_whom_to_ask(browser, app, monkeypatch, lang, until, says):
    monkeypatch.setenv("STUDY_CONTACT", "<b>study@example.org</b>")
    url, _, _ = app()
    pg = browser.new_page(viewport={"width": 1366, "height": 768})
    pg.goto(url)
    pg.wait_for_selector("#s1.on")
    pg.evaluate(f"lang = '{lang}'; applyLang()")
    note = pg.text_content("#t-privacy")
    assert says in note and until in note and "<b>study@example.org</b>" in note       # shown as text, not as HTML
    monkeypatch.delenv("STUDY_CONTACT")
    pg.reload()
    pg.wait_for_selector("#s1.on")
    pg.evaluate(f"lang = '{lang}'; applyLang()")
    assert pg.text_content("#t-privacy").count("[por preencher]" if lang == "pt" else "[to fill in]") == 1
    pg.close()


def test_off_the_page_has_no_step_indicator(browser, app, monkeypatch):
    url, _, _ = app()
    monkeypatch.delenv("REVIEW_DESIGN")
    pg = browser.new_page()
    pg.goto(url)
    pg.wait_for_selector("#s1.on")
    assert not pg.is_visible("#phases") and "Mantenha ou remova" in pg.text_content("#t-s1-steps")
    pg.close()


# --- the closing questions (technical dry run, 11 Dec) -------------------------------------------------

def closing(browser, app):
    url, sessions, _ = app(1)
    pg = open_page(browser, url, "en")
    pg.wait_for_selector("#scards.on")
    answer(pg, "yes_shown")
    pg.click("#card-next")
    pg.click("#finish")
    pg.click("#d-go")
    pg.wait_for_selector("#s3.on")
    return pg, sessions


def in_view(pg, selector) -> bool:
    return pg.evaluate("""s => { const r = document.querySelector(s).getBoundingClientRect();
                                 return r.top >= 0 && r.bottom <= innerHeight; }""", selector)


RATE = "document.querySelectorAll('#form .likert input[value=\"4\"]').forEach(x => x.click())"


def test_a_missing_answer_and_then_the_thanks_are_brought_into_view(browser, app):
    pg, _ = closing(browser, app)
    pg.evaluate(RATE)
    pg.evaluate("document.querySelector('input[name=sus4]:checked').checked = false")
    pg.click("#submit")
    pg.wait_for_selector(".q.missing")
    assert pg.locator(".q.missing").count() == 1 and in_view(pg, ".q.missing")
    pg.evaluate(RATE)
    pg.click("#submit")
    pg.wait_for_selector("#form .done")
    assert in_view(pg, "#form .done h1") and not pg.is_visible("#toast")
    assert pg.locator("#phases li.done").count() == 4 and pg.text_content("#phases p") == ""
    pg.close()


def test_the_ratings_can_be_given_with_the_keyboard(browser, app):
    pg, _ = closing(browser, app)
    pg.focus("input[name=sus0][value='1']")
    pg.keyboard.press("ArrowRight")
    assert pg.evaluate("formValues().sus0") == "2"
    pg.keyboard.press("Tab")
    assert pg.evaluate("document.activeElement.name") == "sus1"
    pg.close()


def test_a_reload_keeps_the_closing_answers_until_they_are_sent(browser, app):
    pg, sessions = closing(browser, app)
    pg.evaluate("document.querySelector('input[name=sus0][value=\"3\"]').click()")
    pg.fill("#form textarea >> nth=0", "A comment.")
    pg.reload()
    pg.wait_for_selector("#s3.on")
    assert pg.evaluate("formValues().sus0") == "3" and pg.input_value("#form textarea >> nth=0") == "A comment."
    pg.evaluate(RATE)
    pg.click("#submit")
    pg.wait_for_selector("#form .done")
    assert pg.evaluate("Object.keys(sessionStorage).length") == 0 and "A comment." in str(record(sessions)["answers"])
    pg.close()


# --- fixes after pilot 1 and the dry run (11 Dec) ------------------------------------------------------

@pytest.mark.parametrize("w, h, embed", [(1104, 895, True), (1366, 700, True), (1366, 700, False)])
def test_next_is_in_view_on_a_laptop_whatever_the_card(browser, app, w, h, embed):
    url, _, _ = app(5)
    pg = open_page(browser, url + ("?embed=1" if embed else ""), "pt", viewport={"width": w, "height": h})
    pg.wait_for_selector("#scards.on")
    pg.evaluate("cards()[0].evidence = Array(14).fill(cards()[0].evidence[0]); renderCard()")       # a very long card
    assert pg.evaluate("document.documentElement.scrollHeight > innerHeight")
    for where in ("0", "document.documentElement.scrollHeight"):
        pg.evaluate(f"window.scrollTo(0, {where})")
        assert in_view(pg, "#card-next") and in_view(pg, "#card-back")
    pg.close()


def test_the_start_screen_gives_no_time_and_says_the_conversation_takes_either_language(browser, app):
    url, _, _ = app()
    pg = browser.new_page()
    served = pg.goto(url).text()
    assert "25 minutos" not in served and "25 minutes" not in served         # the time is in the invitation
    pg.wait_for_selector("#s1.on")
    pg.click('#langs button[data-lang="pt"]')            # English is the default (pilot, 12 Dec)
    assert "Escreva em português ou em inglês" in pg.text_content("#t-s1-steps")
    left = pg.evaluate("""() => { const out = []; const walk = (x, k) => typeof x === 'string' ? (/\\bcourses?\\b(?! unit)/i.test(x) && out.push(k + ': ' + x))
        : x && typeof x === 'object' && Object.entries(x).forEach(([i, v]) => walk(v, k + '.' + i)); walk(T.en, 'en'); walk(STEPS.en, 'steps'); return out; }""")
    assert left == []
    pg.close()


def test_nothing_to_review_is_not_ticked_and_the_empty_list_names_no_buttons(browser, app):
    url, _, _ = app(0)
    pg = open_page(browser, url, "en")
    pg.wait_for_function("document.querySelector('#chat').textContent.includes('nothing to review')")
    assert "after you paste" in pg.text_content("#panel")
    pg.fill("#box", "none")
    pg.click("#send")
    pg.wait_for_selector("#finish:visible")
    second = pg.locator("#phases li >> nth=1")
    assert second.get_attribute("class") == "skipped" and second.locator("b").text_content() == "–"
    assert "name a topic" in pg.text_content("#panel") and "buttons" not in pg.text_content("#panel")
    pg.close()


def test_numbers_stay_to_the_end_and_the_finish_box_has_definitions_and_open_changes(browser, app):
    url, _, _ = app(20)
    pg = open_page(browser, url, "en")
    pg.wait_for_selector("#scards.on")
    for n in range(16):
        answer(pg, "no" if n % 2 else "yes_shown")
        pg.click("#card-next")
    pg.wait_for_selector("#s2.on")
    numbers = lambda: pg.evaluate("[...document.querySelectorAll('#panel > .cards details.accepted')].map(d => +d.dataset.n)")  # noqa: E731
    assert numbers() == list(range(1, 9))                                        # 8 on the list: 1 to 8
    pg.evaluate("document.querySelector('details.more-group').open = true")
    pg.evaluate("document.querySelector('details.more-group [data-act=accept]').click()")
    pg.wait_for_function("document.querySelector('#panel').textContent.includes('Added in the conversation')")
    assert numbers() == [*range(1, 9), 17]
    # an undecided skill and an undecided text change
    pg.evaluate("""() => { const s = panelState.skills.find(x => x.status === 'rejected');
        Object.assign(s, { status: 'pending', answer: undefined });
        panelState.text_changes = [{ number: 1, label: 'topic 3', text: 'A new line.', status: 'proposed', section: 'Contents', add_to_course: [], around: ['', ''] }]; }""")
    pg.click("#finish")
    box = pg.text_content("#dialog")
    assert "About topic" in box and "One text change is still undecided" in box and "A new line." in box and in_view(pg, "#d-go")
    pg.click("#d-go")
    pg.wait_for_selector("#s3.on")
    assert pg.evaluate("[...document.querySelectorAll('#recap ol li')].map(x => x.value)") == [*range(1, 9), 17]
    pg.close()


def test_the_warning_says_which_quote(browser, app):
    url, _, _ = app()
    pg = browser.new_page()
    pg.goto(url)
    pg.wait_for_selector("#s1.on")
    pg.click('#langs button[data-lang="pt"]')            # English is the default (pilot, 12 Dec)
    pg.evaluate("addMessage({ role: 'assistant', content: 'x', grounding_issues: [{ kind: 'quote_not_found', text: 'a made up <b>quote</b>' }, { kind: 'unknown_skill_number', text: 'número 99' }] })")
    flags = pg.locator("#chat .flag").all_text_contents()
    assert "«a made up <b>quote</b>»" in flags[0] and "«número 99»" in flags[1]
    pg.close()


def to_the_conversation(browser, url, lang="pt"):
    pg = open_page(browser, url, lang)
    pg.wait_for_function("document.querySelector('#chat').textContent.includes('não há nada para rever') && !busy")
    pg.fill("#box", "não tem")
    pg.click("#send")
    pg.wait_for_function("stage === 'chat' && !busy")
    return pg


def test_finish_pressed_during_a_reply_says_so_and_opens_after_it(browser, app):
    url, _, _ = app(0, AIMessage("Claro."))
    pg = to_the_conversation(browser, url)
    held = []
    pg.route("**/api/message/stream", lambda r: held.append(r))
    pg.fill("#box", "olá")
    pg.click("#send")
    pg.wait_for_function("busy")
    pg.click("#finish")
    assert "ainda está a responder" in pg.text_content("#toast")
    assert not pg.evaluate("document.querySelector('#overlay').classList.contains('on')")
    pg.wait_for_timeout(100)
    held[0].continue_()
    pg.wait_for_selector("#overlay.on #d-go")
    assert "Claro." in pg.text_content("#chat")
    pg.close()


def test_a_button_never_wipes_the_teachers_draft(browser, app):
    url, sessions, _ = app(0, AIMessage("Um."), AIMessage("Dois."))
    pg = to_the_conversation(browser, url)
    use = lambda **kw: pg.evaluate("([m, s]) => useText(m, s)", [{k: v for k, v in kw.items() if k != "sends"}, kw.get("sends", False)])  # noqa: E731
    pg.fill("#box", "a minha mensagem")
    use(key="show_text", text="Sugira texto.", sends=True)
    assert pg.input_value("#box") == "a minha mensagem"
    pg.wait_for_function("!busy")
    assert pg.input_value("#box") == "a minha mensagem"
    sent = [m for m in record(sessions)["chat"] if m["role"] == "user"][-1]
    assert (sent["content"], sent["from_button"]) == ("Sugira texto.", "show_text")
    use(key="search", text="Há algo sobre ")                              # a text to complete comes after the draft
    assert pg.input_value("#box") == "a minha mensagem\nHá algo sobre "
    pg.fill("#box", "")
    use(key="search", text="Há algo sobre ")
    use(key="rewrite", text="Quero reescrever: ")                         # an untouched text to complete is replaced
    assert pg.input_value("#box") == "Quero reescrever: "
    # a message that failed comes back, before what was written meanwhile
    held = []
    pg.route("**/api/message/stream", lambda r: held.append(r))
    pg.fill("#box", "primeira")
    pg.click("#send")
    pg.fill("#box", "segunda")
    pg.wait_for_timeout(100)
    held[0].abort()
    pg.wait_for_function("!busy")
    assert pg.input_value("#box") == "primeira\nsegunda"
    pg.close()


def test_an_answered_question_is_no_longer_red(browser, app):
    url, _, _ = app(0)
    pg = to_the_conversation(browser, url)
    pg.click("#finish")
    pg.click("#d-go")
    pg.wait_for_selector("#s3.on")
    pg.click("#submit")
    red = pg.locator(".q.missing").count()
    assert red > 10
    pg.locator('[data-q="sus0"] label').first.click()
    assert pg.locator(".q.missing").count() == red - 1 and pg.locator('[data-q="sus0"].missing').count() == 0
    pg.close()


@pytest.mark.parametrize("lang, short, more", [("pt", "com um código, não com o seu email", "Detalhes"),
                                               ("en", "under a code, not your email", "Details")])
def test_the_start_screen_opens_how_it_works_and_keeps_the_data_details_one_click_away(browser, app, monkeypatch, lang, short, more):
    url, _, _ = app()
    pg = browser.new_page(viewport={"width": 1366, "height": 768})
    pg.goto(url)
    pg.wait_for_selector("#s1.on")
    pg.evaluate(f"lang = '{lang}'; applyLang()")
    assert pg.evaluate("document.querySelector('.how-steps').open")
    assert short in pg.inner_text("#t-privacy") and "DeepSeek" not in pg.inner_text("#t-privacy")
    pg.click(f"#t-privacy summary:text('{more}')")
    assert "DeepSeek" in pg.inner_text("#t-privacy") and pg.inner_text("#t-privacy").count("Os seus dados" if lang == "pt" else "Your data") == 1
    pg.evaluate("applyLang()")                             # a language switch keeps it open
    assert pg.evaluate("document.querySelector('#t-privacy details').open")
    pg.close()


def test_no_closing_answer_is_chosen_without_a_click_and_pointing_does_not_look_chosen(browser, app):
    url, sessions, _ = app(0)
    pg = to_the_conversation(browser, url)
    pg.click("#finish")
    pg.click("#d-go")
    pg.wait_for_selector("#s3.on")
    assert pg.locator("#form input:checked").count() == 0
    item = pg.locator('[data-q="st_vs_pof"] .likert span').nth(1)
    before = item.evaluate("e => getComputedStyle(e).backgroundColor")
    item.hover()
    assert item.evaluate("e => getComputedStyle(e).backgroundColor") == before
    assert pg.locator("#form input:checked").count() == 0
    pg.click("#submit")                                             # nothing answered: refused, nothing saved
    assert pg.locator(".q.missing").count() > 0
    assert record(sessions)["answers"] is None
    pg.close()


def test_the_teachers_own_list_comes_back_in_the_conversation_and_asks_one_item_per_click(browser, app):
    url, sessions, _ = app(0, AIMessage("Sim."))
    pg = to_the_conversation(browser, url)
    assert pg.is_visible("#panel details.mine[open]") and "practise topics" in pg.text_content("#panel details.mine")
    assert not record(sessions).get("ui")                                    # nothing asked: the assistant saw nothing
    pg.click('#panel button[data-ask="1"]')
    pg.wait_for_function("!busy && document.querySelector('#chat').textContent.includes('Sim.')")
    said = [m for m in record(sessions)["chat"] if m["role"] == "user"][-1]
    assert said["content"] == 'A ESCO tem uma competência para "practise topics"?' and said["from_button"] == "ask_expected"
    assert [(u["event"], u["kind"], u["number"]) for u in record(sessions)["ui"]] == [("button", "ask_expected", 1)]
    pg.reload()
    pg.wait_for_selector("#panel details.mine")
    assert pg.is_disabled('#panel button[data-ask="1"]') and pg.text_content('#panel button[data-ask="1"]') == "Perguntado"
    pg.close()


def test_the_review_design_opens_in_english_and_logs_a_switch(browser, app):
    """Pilot, 12 Dec 2026: English unless the teacher chose Portuguese; the switch is in view inside POF."""
    url, sessions, _ = app()
    pg = browser.new_page(viewport={"width": 1366, "height": 768})
    pg.goto(url + "?embed=1")
    pg.wait_for_selector("#s1.on")
    assert pg.evaluate("lang") == "en" and "Course unit and expected skills" in pg.text_content("#phases")
    assert pg.is_visible("#embedbar #langs")
    assert pg.evaluate("document.getElementById('langs').getBoundingClientRect().bottom") <= 768
    pg.click('#langs button[data-lang="pt"]')                       # the teacher's choice, kept in the browser
    assert pg.evaluate("lang") == "pt" and pg.evaluate("localStorage.getItem('esco-language')") == "pt"
    pg.fill("#email", "t@ua.pt")
    pg.check('input[name="esco-used"][value="no"]')
    pg.fill("#uc-name", "Topics")
    pg.fill("#expected-list input >> nth=0", "practise topics")
    pg.click("#start")
    pg.wait_for_selector("#s2.on")
    with pg.expect_response("**/api/language"):
        pg.click('#langs button[data-lang="en"]')
    data = record(sessions)
    assert data["language_at_start"] == "pt" and data["language"] == "en"
    assert [(x["from"], x["to"], x["stage"]) for x in data["language_switches"]] == [("pt", "en", "outcomes")]
    pg.reload()
    pg.wait_for_selector("#s2.on")
    assert pg.evaluate("lang") == "en"                                # the choice stays
    pg.close()


def test_the_review_question_is_the_one_the_analysis_plan_quotes(browser, app):
    import re
    from pathlib import Path
    plan = (Path(__file__).parent.parent / "docs" / "study_analysis_plan.md").read_text(encoding="utf-8")
    a3 = plan.split("#### A3. The review question", 1)[1].split("####", 1)[0]
    quoted = dict(re.findall(r'^- (PT|EN): "([^"]+)"', a3, re.M))
    url, _, _ = app()
    pg = browser.new_page()
    pg.goto(url)
    pg.wait_for_selector("#s1.on")
    assert quoted == {"PT": pg.evaluate("T.pt.question"), "EN": pg.evaluate("T.en.question")}
    pg.close()


def test_a_language_switch_while_the_finish_dialog_is_open(browser, app):
    """POF's toggle (the dialog covers the page's own switch) while "Finish" is open: the dialog follows."""
    url, sessions, _ = app(20)
    pg = open_page(browser, url, "pt")
    pg.wait_for_selector("#scards.on")
    for n in range(1, 17):
        answer(pg, "not_sure")
        pg.click("#card-next")
    pg.wait_for_selector("#s2.on")
    pg.click("#finish")
    assert "respondeu «Não sei» a estas 16 competências" in pg.text_content("#dialog")
    pg.locator("#dialog [data-unsure]").first.check()
    with pg.expect_response("**/api/language"):
        pg.evaluate("chooseLanguage('en')")
    pg.wait_for_function("document.querySelector('#dialog').textContent.includes('topic 1')")
    text = pg.text_content("#dialog")
    assert "you answered “Not sure” to these 16 skills" in text and "Não sei" not in text and "tema" not in text
    assert pg.locator("#dialog [data-unsure]").first.is_checked()        # the choice made before the switch stays
    pg.click("#d-go")
    pg.wait_for_selector("#s3.on")
    data = record(sessions)
    assert [(x["from"], x["to"], x["stage"]) for x in data["language_switches"]] == [("pt", "en", "chat")]
    pg.close()


# ESCO v1.2.1's Portuguese text for "network standards" and "property management software", as written there
NETWORK_PT = ("Normas regulamentadas que fornecem as orientações técnicas, as especificações e os requisitos para garantir "
              "uma interoperabilidade segura e eficiente entre dispositivos, <i>software</i>, equipamento e organizações. "
              "As normas de ligação em rede regem o <i>software</i> e o equipamento informático que as utilizam.\n  ")


def test_esco_italics_are_not_shown_as_tags(browser, app, monkeypatch):
    """Release check of 12 Dec 2026: the card showed "<i>software</i>" in a Portuguese definition."""
    url, sessions, _ = app(20)
    monkeypatch.setattr(names, "name", esco_name)
    monkeypatch.setattr(names, "pt_names", lambda: {"t1": ("normas sobre redes", NETWORK_PT),
                                                    "t2": ("<i>software</i> de gestão imobiliária", "")})
    pg = open_page(browser, url, "pt")
    pg.wait_for_selector("#scards.on")
    card = pg.text_content("#cardwrap")
    assert "normas sobre redes" in card and "entre dispositivos, software, equipamento e organizações" in card
    for n in range(1, 17):
        answer(pg, "not_sure")
        pg.click("#card-next")
    pg.wait_for_selector("#s2.on")
    pg.click("#finish")
    shown = {x: pg.inner_html(x) for x in ("#cardwrap", "#panel", "#dialog", "#chat")}
    assert "software de gestão imobiliária" in pg.text_content("#dialog")
    assert "dispositivos, software, equipamento" in pg.text_content("#dialog")
    assert not any("<i>" in h or "&lt;i&gt;" in h for h in shown.values())
    pg.close()


def test_inside_pof_only_the_assistants_language_switch_is_shown(browser, app):
    """Release check of 12 Dec 2026: POF's sidebar toggle said PT while the assistant was in English. On the
    assistant's page POF's toggle is hidden; on POF's other pages it is back. POF's page here is a stand-in."""
    url, _, _ = app(20)
    pof = url + "pof"
    page = f"""<html lang="pt-PT"><head></head><body><nav><button aria-label="Idioma"><span>PT</span></button></nav>
      <main><iframe src="{url}?embed=1" style="width:1200px;height:700px"></iframe></main></body></html>"""
    pg = browser.new_page()
    pg.route(pof, lambda r: r.fulfill(status=200, content_type="text/html", body=page))
    pg.add_init_script("try { localStorage.setItem('pof-language', 'pt'); } catch (e) {}")
    pg.goto(pof)
    frame = pg.frame_locator("iframe")
    frame.locator("#embedbar #langs").wait_for()
    frame.locator('#langs button.on[data-lang="en"]').wait_for()                   # English, though POF says PT
    pg.wait_for_function("getComputedStyle(document.querySelector('nav button')).display === 'none'")
    pg.evaluate("document.querySelector('iframe').remove()")          # POF's next page: its toggle is back
    assert pg.is_visible("nav button")
    pg.close()


@pytest.mark.parametrize("motion", ["no-preference", "reduce"])
def test_a_cards_clock_starts_when_its_motion_ends(browser, app, motion):
    """Release check, 12 Dec 2026: a new card slides in (200 ms). Its "seconds" count from when it is fully shown,
    after the motion (at once under reduced motion, which has none); the answers can be given during it."""
    url, sessions, _ = app(20)
    pg = open_page(browser, url, "pt", reduced_motion=motion)
    pg.wait_for_selector("#scards.on")
    moving = motion == "no-preference"
    assert pg.evaluate("getComputedStyle(document.querySelector('.onecard')).animationName") == ("cardin" if moving else "none")
    answer(pg, "no")
    pg.evaluate("document.getElementById('card-next').click(); window.started = cardSince")    # card 2, just shown
    assert (pg.evaluate("window.started") is None) == moving
    pg.wait_for_timeout(300)
    assert pg.evaluate("cardSince") is not None
    pg.evaluate("document.getElementById('card-back').click()")                              # back: from the left
    assert pg.evaluate("document.querySelector('.onecard').className") == ("onecard enter back")
    pg.evaluate("document.getElementById('card-next').click()")
    pg.check("#a-no")                                     # nothing waits for the motion: an answer at once is taken
    pg.wait_for_function("document.querySelector('#card-next') && !document.querySelector('#card-next').disabled")
    pg.close()


def test_a_phase_clock_starts_when_its_transition_ends(browser, app):
    """The review's phase_seconds count from the end of its fade (200 ms), like a card's seconds."""
    url, _, _ = app(20)
    pg = open_page(browser, url, "pt")
    pg.wait_for_selector("#scards.on")
    assert pg.evaluate("clockKey") == "review"
    assert pg.evaluate("clockSince - performance.now()") <= 200
    pg.evaluate("clockKey = null; renderPhases(); window.lag = clockSince - performance.now()")
    assert 150 < pg.evaluate("window.lag") <= 200
    pg.close()
