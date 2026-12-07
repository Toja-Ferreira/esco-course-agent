"""The page's own JavaScript (static/index.html), run in headless Chromium.

The page is served from disk with every request to the server answered with an
error, so only its functions are used: the tests set the panel's state, put a
reply in the chat and look at what the page draws. Skipped without Playwright's
Chromium.
"""

from contextlib import contextmanager
from pathlib import Path

import pytest

from pt_spelling import NOT_PORTUGUESE

PAGE = Path(__file__).parent.parent / "src/esco_agent/web/static/index.html"
sync_api = pytest.importorskip("playwright.sync_api")


@pytest.fixture(scope="module")
def page():
    pw = sync_api.sync_playwright().start()
    try:
        browser = pw.chromium.launch()
    except Exception as exc:          # no browser installed
        pw.stop()                     # else its event loop stays running and later asyncio tests fail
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


def test_chat_links_match_the_names_shown_in_the_session_language(page):
    show(page, {"skills": [skill(1, "genética")], "occupations": [{**GENETICIST, "label": "Geneticista"}]},
         ["A lista cobre **genética** (1) (genetics).\n\n1. **Geneticista** (2131) - genética"])
    assert links(page) == [("genética", "1"), ("Geneticista", "o1")]   # never "genetics"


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
    inner = width - 96
    chat_w = min(max(520, 0.52 * inner), 780)
    assert box["chat"] == 48 and box["chatW"] == pytest.approx(chat_w, abs=1)   # 48 px sides
    assert box["panelL"] - (48 + box["chatW"]) == pytest.approx(44, abs=1)       # the gap
    assert box["panelR"] == pytest.approx(width - 48, abs=1)          # the list takes the rest
    assert box["panelR"] - box["panelL"] >= 440
    assert box["cols"] == (2 if box["panelR"] - box["panelL"] >= 880 else 1)
    assert not box["over"] and box["page"] <= width                  # nothing overflows
    if box["cols"] == 2:      # a card keeps its own height, at the top of its row
        page.evaluate("document.querySelector('#panel .occ').open = true")
        tops = page.evaluate("""() => [...document.querySelectorAll('#panel .cards')].pop().children""" 
                             """ && [...[...document.querySelectorAll('#panel .cards')].pop().children]"""
                             """.slice(0, 2).map(e => [e.getBoundingClientRect().top, e.getBoundingClientRect().height])""")
        assert tops[0][0] == tops[1][0] and tops[0][1] > tops[1][1]
    page.set_viewport_size({"width": 1280, "height": 720})


def test_no_second_language_name_anywhere_on_the_panel(page):
    occ = {**GENETICIST, "label": "Geneticista"}
    show(page, {"skills": [skill(1, "genética")], "occupations": [occ]}, [])
    assert page.locator("#panel small.en").count() == 0
    assert page.text_content('#panel details.skill[data-n="1"] summary .label') == "genética"
    assert page.text_content('#panel details.occ[data-o="1"] summary .label') == "Geneticista"


def test_the_pof_toggle_switches_a_running_session_at_once(page):
    show(page, {"skills": [skill(1, "genética")]}, [])
    page.evaluate("session = 's1'; stage = 'chat'")
    en = {"session": "s1", "language": "en", "stage": "chat", "chips": [{"key": "jobs", "send": True,
          "text": "Which occupations does this list relate to?"}],
          "skills": [skill(1, "genetics")], "text_changes": [], "occupations": []}
    page.route("**/api/language", lambda route: route.fulfill(json=en))
    with page.expect_request(lambda r: r.url.endswith("api/language")) as req:
        page.evaluate("setLanguage('en')")
    assert req.value.post_data_json == {"session": "s1", "language": "en"}
    page.wait_for_function("document.querySelector('#chips .chip')?.textContent.startsWith('Which')")
    assert page.text_content('#panel details.skill[data-n="1"] summary .label') == "genetics"
    assert page.text_content("#send + *, #keys") is not None and "Enter to send" in page.text_content("#keys")
    page.unroute("**/api/language")
    page.evaluate("session = null; lang = 'pt'; applyLang()")


def test_a_topic_chip_shows_the_portuguese_topic_and_sends_the_english_phrase(page):
    show(page, {}, [])
    page.evaluate("""() => { session = 's1'; stage = 'chat'; panelState.chips = [{ key: 'topic',
        text: 'Procurar na ESCO: «manipular ADN»', send: true, topic: 'manipulate DNA' }]; renderChips(); }""")
    page.route("**/api/message/stream", lambda route: route.fulfill(status=503, body="{}"))
    with page.expect_request(lambda r: r.url.endswith("api/message/stream")) as req:
        page.locator("#chips .chip").first.click()
    body = req.value.post_data_json
    assert body["text"] == "Procurar na ESCO: «manipular ADN»"
    assert (body["from_button"], body["topic"]) == ("topic", "manipulate DNA")
    page.unroute("**/api/message/stream")
    page.evaluate("session = null; busy = false")


def test_a_search_step_never_shows_the_english_phrase_without_a_translation(page):
    assert page.evaluate("STEPS.pt.find_skills({})") == "A pesquisar na ESCO e a verificar no texto"
    assert page.evaluate("STEPS.pt.find_skills({topic: 'sistemas operativos'})").startswith(
        "A pesquisar “sistemas operativos”")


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


NAME = {"kind": "name_not_in_session_language", "text": "genetics", "expected": "genética"}
QUOTE = {"kind": "quote_not_found", "text": "Students build robots."}
PAGE_SAID = {"kind": "says_page_changed", "text": "foi acrescentado"}


@pytest.mark.parametrize("issues,notes", [
    ([QUOTE], ["flagged"]),
    ([{"kind": "unknown_skill_number", "text": "number 40"}], ["flagged"]),
    ([PAGE_SAID], ["flaggedPage"]),                      # a factual error the teacher can act on
    ([NAME], []),                                        # names in another language: logged only
    ([NAME, QUOTE], ["flagged"]),
    ([NAME, PAGE_SAID, QUOTE], ["flaggedPage", "flagged"]),
])
def test_the_teacher_sees_a_note_for_grounding_problems_and_a_change_said_to_be_on_the_page(page, issues, notes):
    show(page, {"skills": [skill(1, "genética")]}, [])
    page.evaluate("(issues) => addMessage({ role: 'assistant', content: 'A lista cobre genetics.', grounding_issues: issues })",
                  issues)
    flags = page.locator("#chat .msg.assistant").last.locator(".flag").all_text_contents()
    expected = [page.evaluate(f"T.pt.{k}") for k in notes]
    assert sorted(flags) == sorted(expected)
    if "flaggedPage" in notes:
        assert "ainda não está na página da UC" in page.evaluate("T.pt.flaggedPage")


def test_the_english_interface_never_says_uc(page):
    import re
    texts = page.evaluate("""() => { const out = [];
        const walk = v => typeof v === 'string' ? out.push(v) : typeof v === 'function' ? out.push(String((() => { try { return v(1, 'S', 'A'); } catch (e) { return v(['X']); } })()))
            : v && typeof v === 'object' ? Object.values(v).forEach(walk) : null;
        walk(T.en); walk(STEPS.en); return out; }""")
    assert not [x for x in texts if re.search(r"\bUC\b", x)]
    assert "Bring the course unit closer to this occupation" in texts


@pytest.mark.parametrize("lang,kept,removed", [("pt", "✓ Mantida", "Removida: A UC não ensina isto"),
                                               ("en", "✓ Kept", "Removed: The course doesn't teach it")])
def test_kept_suggested_and_removed_read_without_colour(page, lang, kept, removed):
    show(page, {"skills": [
        skill(1, "genética", from_change=1),
        skill(2, "bioética", status="pending", after_change=1),
        skill(3, "biologia", status="rejected", reject_reason="not_taught", after_change=1),
        skill(4, "trabalho em equipa", reuse="transversal")]}, [], lang=lang)
    card = lambda n: page.locator(f'#panel details.skill[data-n="{n}"]')
    assert card(1).locator("summary .state").text_content() == kept
    assert card(4).locator("summary .state").text_content() == kept          # transversal too
    assert card(2).locator(".state").count() == 0 and card(2).locator(".removed-line").count() == 0
    assert card(3).locator("summary .removed-line").text_content() == removed
    # the text-change pills on every state
    assert card(1).locator(".pills .tag").count() == card(2).locator(".pills .tag").count() == 1
    page.evaluate("document.querySelector('details.removed-group').open = true")
    assert card(3).locator(".pills .tag").is_visible()
    # no side bar: the same border all round
    widths = page.evaluate("""() => { const c = getComputedStyle(document.querySelector('#panel details.skill.accepted'));
        return [c.borderLeftWidth, c.borderRightWidth]; }""")
    assert widths[0] == widths[1] == "1px"


def test_the_help_dialog_and_the_toast_have_no_accent_bar(page):
    widths = page.evaluate("""() => ['.dialog', '.toast'].map(sel => { const c = getComputedStyle(document.querySelector(sel));
        return [c.borderTopWidth, c.borderRightWidth, c.borderBottomWidth, c.borderLeftWidth]; })""")
    assert all(len(set(w)) == 1 and w[0] == "1px" for w in widths)


def test_resuming_inside_pof_the_toggle_wins_over_the_sessions_language(page):
    """The page in a frame of a same-origin POF page set to EN; the stored session is
    Portuguese: on resume the session switches to English (and the list comes back in it)."""
    saved_key = __import__("re").search(r'const SAVED = "([^"]+)"', PAGE.read_text(encoding="utf-8")).group(1)
    resume = {"session": "s1", "language": "pt", "stage": "chat", "course_name": "Genetics",
              "answered": False, "chat": [{"role": "assistant", "content": "Olá."}],
              "skills": [skill(1, "genética")], "text_changes": [], "occupations": [], "chips": []}
    english = {**resume, "language": "en", "skills": [skill(1, "genetics")]}
    calls = []

    def route(r):
        url = r.request.url
        if url.endswith("/pof/"):
            return r.fulfill(content_type="text/html", body=(
                f"<script>localStorage.setItem('pof-language', 'en'); localStorage.setItem('{saved_key}', 's1');"
                "</script><iframe src='/esco/?embed=1' style='width:1300px;height:800px'></iframe>"))
        if "/esco/api/" in url:
            calls.append((url.rsplit("/", 1)[1], r.request.post_data_json))
            body = {"resume": resume, "language": english}.get(url.rsplit("/", 1)[1])
            return r.fulfill(json=body) if body else r.fulfill(status=503, body="{}")
        return r.fulfill(body=PAGE.read_text(encoding="utf-8"), content_type="text/html")

    pg = page.context.browser.new_page()      # a page of its own: POF's, with the frame
    try:
        pg.route("http://pof.test/**", route)
        pg.goto("http://pof.test/pof/")
        frame = pg.frame_locator("iframe")
        frame.locator('#panel details.skill[data-n="1"] summary .label').get_by_text("genetics").wait_for()
        assert ("language", {"session": "s1", "language": "en"}) in calls
        assert frame.locator("#keys").text_content().startswith("Enter to send")
    finally:
        pg.close()


def test_an_accepted_changes_target_cites_the_change_and_says_it_is_not_on_the_page_yet(page):
    target = skill(3, "usar programação automática", from_change=1, evidence=[
        {"section": "Contents (accepted change 1)", "text": "Code generation from specifications."}])
    show(page, {"skills": [target]}, [])
    card = page.locator('#panel details.skill[data-n="3"]')
    assert card.locator("summary .pills .tag").all_text_contents() == ["Da alteração 1 (por aplicar na página)"]
    assert card.locator("summary .tag.warn").count() == 0                  # not "não está no texto"
    assert "Code generation from specifications." in card.locator(".quote").text_content()


@pytest.mark.parametrize("lang,heading", [("pt", "Competências que indicou antes de começar"),
                                          ("en", "Skills you listed before starting")])
def test_finish_names_the_skills_listed_before_starting(page, lang, heading):
    page.evaluate("""(l) => { lang = l; renderReview({ expected: 'compiladores', chat: [], skills: [], text_changes: [],
        questions: { sus: [], statements: [], open: [], scale: ['a', 'b'] } }); }""", lang)
    assert page.locator("#recap h2").first.text_content() == heading


# spellings that are never Portuguese: ç before e or i, and common Spanish or Catalan
# forms that slip into Portuguese text ("començar" for "começar")


def test_the_portuguese_interface_has_no_non_portuguese_spellings(page):
    import re
    texts = page.evaluate("""() => { const out = [];
        const walk = v => typeof v === 'string' ? out.push(v) : typeof v === 'function'
            ? out.push(String((() => { try { return v(1, 'S', 'A'); } catch (e) { return v(['X']); } })()))
            : v && typeof v === 'object' ? Object.values(v).forEach(walk) : null;
        walk(T.pt); walk(STEPS.pt); return out; }""")
    assert len(texts) > 100
    bad = [x for x in texts if re.search(NOT_PORTUGUESE, x, re.I)]
    assert bad == []
    assert not re.search(NOT_PORTUGUESE, "Antes de começar", re.I)       # the right spelling passes
    assert re.search(NOT_PORTUGUESE, "Antes de començar", re.I)          # the typo is caught


@pytest.mark.parametrize("lang,credit", [("pt", "Este serviço utiliza a classificação ESCO da Comissão Europeia."),
                                         ("en", "This service uses the ESCO classification of the European Commission.")])
def test_the_start_screen_credits_esco(page, lang, credit):
    """ESCO's reuse terms ask services to publish this statement (esco.ec.europa.eu, FAQ)."""
    assert page.evaluate("""l => { lang = l; applyLang();
        return document.querySelector("#s1 #t-esco-credit").textContent; }""", lang) == credit
    # "ESCO" links to ESCO's site, in a new tab, and is the footer's only link
    assert page.evaluate("""() => [...document.querySelectorAll("#t-esco-credit a")].map(a =>
        [a.textContent, a.href, a.target, a.rel])""") == [
        ["ESCO", "https://esco.ec.europa.eu/", "_blank", "noopener noreferrer"]]
    # the questions about ESCO (familiarity) stay plain text
    assert page.evaluate("""() => document.querySelectorAll("#s1 fieldset a").length""") == 0


# The font teachers see on Windows. Linux has no font of that name (Chromium falls back to the
# wider DejaVu Sans), so where Windows' copy is reachable (WSL) it is served under that name.
WINDOWS_FONT = Path("/mnt/c/Windows/Fonts/SegUIVar.ttf")
FONT_FACE = """<style>@font-face { font-family: "Segoe UI Variable Display"; src: url(/font.ttf);
    font-weight: 300 700; } body.embed { font-variation-settings: "opsz" 36; }</style>"""


@contextmanager
def pof_page(page, width: int, height: int, scale: int = 1, segoe: bool = True):
    """The start screen as teachers see it: inside POF (?embed=1), logged in, its font loaded
    (segoe=False: the fallback font, as in CI)."""
    html = PAGE.read_text(encoding="utf-8")
    if segoe and WINDOWS_FONT.exists():
        html = html.replace("</head>", FONT_FACE + "</head>")

    def serve(route):
        url = route.request.url
        if url.endswith("/font.ttf"):
            return route.fulfill(body=WINDOWS_FONT.read_bytes(), content_type="font/ttf")
        if url.endswith("/api/me"):
            return route.fulfill(json={"mode": "ua", "login_required": True, "logged_in": True, "allowed": True})
        if "/api/" in url:
            return route.fulfill(status=503, body="{}")
        return route.fulfill(body=html, content_type="text/html")
    pg = page.context.browser.new_page(viewport={"width": width, "height": height}, device_scale_factor=scale)
    pg.route("http://page.test/**", serve)
    try:
        pg.goto("http://page.test/?embed=1")
        pg.wait_for_selector("#s1.on")
        pg.evaluate("document.fonts.ready.then(() => null)")
        yield pg
    finally:
        pg.close()


@pytest.mark.parametrize("lang", ["pt", "en"])
@pytest.mark.parametrize("width,height,scale", [(1104, 895, 2), (1366, 700, 1), (1536, 768, 1), (1920, 1080, 1)])
def test_the_start_screen_fits_a_laptop_window(page, width, height, scale, lang):
    """With the 3 empty skill fields and the steps open beside the form, Continuar and the
    footer show without scrolling; at 1366x700 the steps are no taller than the form."""
    if not WINDOWS_FONT.exists():
        pytest.skip("measured in the font teachers see (Segoe UI Variable), not a fallback")
    with pof_page(page, width, height, scale) as pg:
        pg.evaluate(f"lang = '{lang}'; applyLang()")
        assert pg.evaluate("""() => document.querySelectorAll("#expected-list input").length""") == 3
        assert pg.evaluate("document.querySelector('.how-steps').open")
        bottoms = pg.evaluate("""() => ["start", "t-esco-credit"].map(id =>
            document.getElementById(id).getBoundingClientRect().bottom)""")
        assert max(bottoms) <= height
        assert pg.evaluate("document.documentElement.scrollHeight") <= height
        if (width, height) == (1366, 700):
            left, right = pg.evaluate("""() => ["#s1 .intro", "#s1 .form-side"].map(s =>
                document.querySelector(s).getBoundingClientRect().height)""")
            assert left <= right


@pytest.mark.parametrize("lang", ["pt", "en"])
def test_the_start_screen_fits_with_the_fallback_font(page, lang):
    """Without Segoe (CI), in the wider fallback font (DejaVu Sans) and with "Sim" answered (the
    familiarity question shown), Continuar and the footer show without scrolling from 1536x864 up.
    Measured on 7 Dec 2026, PT page height: 914 at 1104x895, 810 at 1366x768, 864 at 1536x864."""
    with pof_page(page, 1536, 864, segoe=False) as pg:
        pg.evaluate(f"lang = '{lang}'; applyLang()")
        pg.check("input[name=esco-used][value=yes]")
        assert pg.is_visible("#esco-level-set")
        assert pg.evaluate("""() => document.querySelectorAll("#expected-list input").length""") == 3
        bottoms = pg.evaluate("""() => ["start", "t-esco-credit"].map(id =>
            document.getElementById(id).getBoundingClientRect().bottom)""")
        assert max(bottoms) <= 864
        assert pg.evaluate("document.documentElement.scrollHeight") <= 864


@pytest.mark.parametrize("width,height,card_width", [(1366, 700, 1240), (1920, 1080, 1600), (2560, 1440, 1600)])
def test_the_start_card_grows_to_a_cap_and_is_centred(page, width, height, card_width):
    """The full width up to 1240 px, then 90% of it up to 1600 px; centred across, and centred
    down when the window is taller than the card."""
    with pof_page(page, width, height) as pg:
        card, bar = pg.evaluate("""() => [document.querySelector(".card.start").getBoundingClientRect().toJSON(),
            document.getElementById("embedbar").getBoundingClientRect().bottom]""")
        assert card["width"] == card_width
        assert abs(card["left"] - (width - card["right"])) <= 1
        if height >= 1080:            # at 700 the card fills the window (or overflows, in the fallback font)
            assert abs((card["top"] - bar) - (height - card["bottom"])) <= 1


def test_all_steps_use_the_intro_text_size(page):
    with pof_page(page, 1366, 700) as pg:
        sizes = pg.evaluate("""() => [document.getElementById("t-s1-lead"), ...document.querySelectorAll("#t-s1-steps li")]
            .map(e => getComputedStyle(e).fontSize)""")
        assert len(set(sizes)) == 1, sizes


def test_the_steps_start_folded_in_one_column_and_mark_the_current_one(page):
    with pof_page(page, 900, 700) as pg:
        assert not pg.evaluate("document.querySelector('.how-steps').open")
        assert pg.evaluate("""() => [...document.querySelectorAll("#t-s1-steps li")].map(li => li.className)""") \
            == ["now", "", "", ""]
        assert "Está aqui" in pg.text_content("#t-s1-steps li.now")
        assert "POF" not in pg.inner_text("#t-s1-lead")
        pg.evaluate("lang = 'en'; applyLang()")
        assert "POF" not in pg.inner_text("#t-s1-lead")


def test_the_gaps_between_question_groups_grow_on_taller_windows_up_to_a_cap(page):
    """Between groups: 10 px at 700 px high, more when taller, at most 58 px; inside a group
    (label to field) it stays 4 px. The steps' spacing grows by half as much."""
    gaps = {}
    for h in (700, 900, 1463):
        with pof_page(page, 1536, h) as pg:
            gaps[h] = pg.evaluate("""() => { const s = getComputedStyle(document.querySelector("label[for=uc-name]"));
                return [parseFloat(s.marginTop), parseFloat(s.marginBottom)]; }""")
            gaps[h].append(pg.evaluate("""() => parseFloat(getComputedStyle(document.querySelector("#t-s1-steps li")).marginTop)"""))
    assert gaps[700] == [10, 4, 6]
    assert 10 < gaps[900][0] < 58 and 6 < gaps[900][2] < 30
    assert gaps[1463] == [58, 4, 30]


def test_the_add_skill_button_is_readable_in_the_dark_theme(page):
    """POF's dark theme: '+ Adicionar competência' keeps WCAG AA contrast (4.5:1) with its background."""
    with pof_page(page, 1366, 700) as pg:
        # measured after the switch's colour transition (.btn animates its background) has ended
        fg, bg, ratio = pg.evaluate("""async () => {
            document.body.classList.add("dark");
            await Promise.all(document.getAnimations().map(a => a.finished));
            const s = getComputedStyle(document.getElementById("expected-add"));
            const lum = c => { const [r, g, b] = c.match(/[\\d.]+/g).slice(0, 3).map(v => { v /= 255;
                return v <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4; });
                return .2126 * r + .7152 * g + .0722 * b; };
            const [hi, lo] = [lum(s.color), lum(s.backgroundColor)].sort((x, y) => y - x);
            return [s.color, s.backgroundColor, (hi + .05) / (lo + .05)]; }""")
        assert fg != bg
        assert ratio >= 4.5, (fg, bg, ratio)
