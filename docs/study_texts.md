# Study texts: invitation, instructions and review screen (PT and EN)

**Draft, 11 Dec 2026, for the review design** (`REVIEW_DESIGN=1`, amendment in
`docs/study_analysis_plan.md`). Nothing here has been sent. The study is about **course units** (unidades curriculares, UC; back from microcredentials on
12 Dec 2026): teachers paste their course unit's page in English, the whole page or only its learning outcomes and contents. It runs
from **14 to 20 December 2026**. The supervisor approved the data note; there was no formal ethics review. To fill in
before sending: the link, the contact and the sender's signature. The data is kept until the results are published
(no date).

## 1. How long a session takes (an estimate)

**About 25 minutes** (20 to 30) for someone who lists about 5 skills; **up to about 35** for someone who lists a
dozen, as the teacher in pilot 1 did (13). This is an estimate: no teacher has done this version yet. Two scripted
sessions on the laptop (11 Dec, one per language, short pages of about 200 words, reranker on) gave the machine's
times; the people's times are assumptions. The pilot will measure them (every session now saves its time per phase).

| Part | Minutes | Where it comes from |
|---|---|---|
| Start: course unit, about 5 expected skills, paste the page | 3 to 5 | the start screen's "about 3 minutes" for 5 skills, plus the rest; not measured. At the same pace, 13 skills take about 8 minutes, so 8 to 10 in all |
| Wait for the suggestions | 0.5 | measured: 32 s (PT) and 36 s (EN); longer if another teacher is ahead |
| Review, up to 17 cards (top 12, up to 4 from ranks 13–20, up to 1 from 21+) | 8 to 11 | estimated: about 64 (PT) and 90 (EN) words to read on a card without the repeated question and options, so 1,080 and 1,520 for 17 cards (the most), at 200 words a minute, plus 8 to 12 s to decide on each |
| Conversation | 5 to 10 | assumed; each reply took 2 to 4 s; some teachers may skip it |
| Closing questions | 3 | the page's own "about 3 minutes"; not measured |

The PT page gave 13 cards; its 17 are scaled up. The review shows up to 17 cards (top 12, up to 4 from ranks 13–20, up to 1 from 21+): pages with fewer than 21 suggestions have at most 16 cards, and with 16 suggestions or fewer every suggestion is a card (pilot of 12 Dec: 16 cards, ranks 1–16).

## 2. Invitation email

Sent by the project director. To fill in: [nome do projeto], [endereço do POF], [contacto],
[Nome], [Cargo].

### PT

**Assunto:** Convite: avaliação do assistente de competências ESCO para unidades curriculares

Caros Professores,

No âmbito do projeto [nome do projeto], a Universidade de Aveiro está a avaliar um assistente que sugere as
competências ESCO (a classificação europeia de competências, qualificações e ocupações) de uma unidade curricular. Só quem
ensina a unidade curricular pode dizer se as sugestões estão certas, pelo que venho convidar-vos a participar neste estudo.

Pedimos a cada docente uma única sessão, de cerca de 25 minutos, com uma das suas unidades curriculares, em qualquer momento
até domingo, 20 de dezembro de 2026. Pedimos que não a deixem para o último dia.

**Como participar.** Entre no POF, em [endereço do POF], com a sua conta da Universidade de Aveiro. O assistente de
competências é a única opção disponível: abra-o e siga os passos indicados no ecrã. Tenha à mão o texto da página da
unidade curricular em inglês (a página inteira, ou só os resultados de aprendizagem e os conteúdos). Não é necessário conhecer a ESCO.

**Os seus dados.** O acesso é feito com a autenticação da Universidade de Aveiro: a sua palavra-passe nunca passa pelo
POF nem pelo assistente. A conversa, as suas respostas e a utilização do assistente ficam registadas, associadas a um
código e não ao seu email. O texto da unidade curricular e a conversa são processados pela DeepSeek, uma empresa externa,
fora da União Europeia. Os registos do estudo são guardados até à publicação dos resultados. Para qualquer questão sobre os seus
dados: [contacto].

A participação é voluntária e pode ser interrompida a qualquer momento. É o assistente que está a ser avaliado, não as
unidades curriculares nem quem as ensina.

Agradeço desde já a vossa colaboração.

Com os melhores cumprimentos,
[Nome]
[Cargo]

### EN

**Subject:** Invitation: evaluation of the ESCO skills assistant for course units

Dear Professors,

As part of the project [project name], the University of Aveiro is evaluating an assistant that suggests the ESCO skills
(the European classification of skills, competences, qualifications and occupations) of a course unit. Only the
people who teach a course unit can say whether the suggestions are right, so I am writing to invite you to take part
in this study.

We ask each teacher for a single session of about 25 minutes, with one of their course units, at any time until
Sunday, 20 December 2026. Please don't leave it to the last day.

**How to take part.** Sign in to POF, at [POF address], with your University of Aveiro account. The skills assistant is
the only option available: open it and follow the steps on the screen. Have the text of the course unit's page in
English at hand (the whole page, or just the learning outcomes and contents). You don't need to know ESCO.

**Your data.** You sign in through the University of Aveiro's own authentication: your password never passes through POF
or the assistant. The conversation, your answers and your use of the assistant are recorded, linked to a code and not to
your email. The course unit's text and the conversation are processed by DeepSeek, an outside company, outside the
European Union. The study's records are kept until the results are published. For any question about your data: [contact].

Taking part is voluntary and you can stop at any time. The assistant is being evaluated, not the course units or the
people who teach them.

Thank you in advance for your help.

Yours sincerely,
[Name]
[Position]

## 3. Short instructions, per step

These are the lines the page shows: under the step indicator (the "now" line) and in "Precisa de ajuda?" / "Need
help?".

| Step | PT | EN |
|---|---|---|
| 1 | **Unidade curricular e competências esperadas.** Indique a unidade curricular e escreva as competências que espera que desenvolva. | **Course unit and expected skills.** Name the course unit and write the skills you expect it to develop. |
| 1, after "Continuar" | Cole o texto da página da unidade curricular, em inglês. | Paste the text of the course unit's page, in English. |
| 2 | **Rever as sugestões.** Responda a uma pergunta sobre cada competência. A conversa abre quando acabar. | **Review the suggestions.** Answer one question about each skill. The conversation opens when you are done. |
| 3 | **Conversar com o assistente.** Pergunte o que precisar e ajuste a lista. Quando acabar, carregue em Terminar. | **Talk to the assistant.** Ask what you need and adjust the list. When you are done, press Finish. |
| 4 | **Terminar.** Responda às perguntas finais. | **Finish.** Answer the closing questions. |

**The language.** The assistant opens in **English** unless the teacher chose Portuguese (12 Dec 2026, from the pilot). The
PT/EN switch is in POF's top bar inside POF, and on the start screen outside it; the choice is remembered in the browser.

**Above the expected skills** (3 empty fields, and a button to add more). Label: "Que competências desenvolve esta UC?" /
"Which skills does this course unit develop?".

- PT: Indique as principais competências, cerca de 5; mais, se quiser. Pelas suas palavras, uma por campo (cerca de 3 minutos). O assistente não vê esta lista: serve só para comparar, depois, com a lista final.
- EN: List the main skills, about 5; more if you want. In your own words, one per field (about 3 minutes). The assistant does not see this list: it is only used afterwards, for comparison with the final list.

**The language of the conversation,** at the end of step 3 ("Na conversa" / "In the conversation") of "How it works".
The time and the English-only pasting are in the invitation and the first step; the intake enforces English.

- PT: Escreva em português ou em inglês; o assistente responde na língua do site.
- EN: Write in Portuguese or English; the assistant answers in the site's language.

**The data note on the start screen.** The contact comes from `STUDY_CONTACT`; the note gives no date.

- PT, always shown: Os seus dados. Guardamos a conversa e as respostas com um código, não com o seu email.
- PT, under "Detalhes": Os seus dados. O texto da unidade curricular e a conversa são processados pela DeepSeek, uma empresa externa, fora da União Europeia. Para o estudo, guardamos esse texto e essa conversa, as competências que escreve, as suas respostas e a forma como usa a ferramenta, até à publicação dos resultados. O email não é guardado: apenas um código derivado dele, para ligar as suas sessões. Contacto: [CONTACTO].
- EN, always shown: Your data. We keep the conversation and answers under a code, not your email.
- EN, under "Details": Your data. The course unit's text and the conversation are processed by DeepSeek, an outside company, outside the European Union. For the study, we store that text and conversation, the skills you write, your answers and how you use the tool, until the results are published. Your email is not stored: only a code derived from it, to link your sessions. Contact: [CONTACT].

**What the chat asks for** (the first design's intake, back on 12 Dec 2026). A whole page is split by its headings: the objectives, learning outcomes and contents are kept. Each part is checked for Portuguese.

| When | PT | EN |
|---|---|---|
| Name given on the start screen | Olá! Vamos escolher as competências ESCO de **X**. Para começar, cole o texto da página da unidade curricular **em inglês**: a página inteira, ou só os **resultados de aprendizagem**. | Hello! Let's choose the ESCO skills for **X**. To begin, paste the course unit page's text **in English**: the whole page, or just the **learning outcomes**. |
| A whole page | Usei objetivos, resultados de aprendizagem e conteúdos da página (deixei de fora avaliação e bibliografia, que não descrevem competências). A ler a unidade curricular e a procurar competências… | I used objectives, learning outcomes and contents from the page (I left out assessment and bibliography, which don't describe skills). Reading the course unit and looking for skills… |
| Only the learning outcomes: then | Agora cole os **conteúdos** (programa), também em inglês. Se a página não tiver conteúdos, escreva "não tenho". | Now paste the **contents** (syllabus), also in English. If the page has no contents section, write "none". |
| A page with none of the three sections | Vejo títulos da página, mas não encontrei objetivos, resultados de aprendizagem nem conteúdos. Pode colar os **resultados de aprendizagem**? | I can see the page's headings, but no objectives, learning outcomes or contents. Could you paste the **learning outcomes**? |
| Portuguese | Este texto parece estar em português. Preciso da versão **inglesa** da página da unidade curricular. Pode colá-la? | This text seems to be in Portuguese. I need the **English** version of the course unit page. Could you paste it? |
| A section over 6,000 characters | Este texto tem mais de 6000 caracteres. Pode colar só esta secção? | This text is over 6000 characters. Could you paste just this section? |
| Too short | Este texto é muito curto para encontrar competências. Pode colar a secção completa? | This text is too short to find skills in. Could you paste the whole section? |

**Your list, in the conversation** (right-hand panel, above the skill list).

| Where | PT | EN |
|---|---|---|
| Title | A sua lista (5) | Your list (5) |
| Under it | As competências que escreveu no início. O assistente só vê as que perguntar. | The skills you wrote at the start. The assistant only sees those you ask about. |
| Button | Perguntar à ESCO | Ask ESCO |
| After the click | Perguntado | Asked |
| The message it sends | A ESCO tem uma competência para "…"? | Does ESCO have a skill for "…"? |

## 4. The review screen

| Where | PT | EN |
|---|---|---|
| Counter | 7 de 17 | 7 of 17 |
| Under the skill's name | Definição ESCO / No texto da unidade curricular | ESCO definition / In the course unit's text |
| Question | A UC ensina esta competência, tal como a ESCO a define? | Does the course unit teach this skill, as ESCO defines it? |
| Option 1 | Sim, e o texto mostra-o | Yes, and the text shows it |
| Option 2 | Sim, mas o texto não o mostra | Yes, but the text doesn't show it |
| Option 3 | Só em parte: ensina algo próximo | Only partly: it teaches something close |
| Option 4 | Não | No |
| Smaller option | Não sei | Not sure |
| Tick, only after "Não" / "No" | O texto diz que sim, mas está errado ou desatualizado | The text says so, but it is wrong or out of date |
| Status, after an answer | Fica na lista / Não fica na lista | On the list / Not on the list |
| Its button | Tirar da lista / Pôr na lista | Take off the list / Put on the list |
| Buttons | ← Anterior / Seguinte → / Concluir a revisão | ← Back / Next → / Complete the review |

After the review, beside the conversation:

| Where | PT | EN |
|---|---|---|
| Under the list, collapsed | Mais sugestões (n): Também sugeridas pelo assistente; não teve de as rever. | More suggestions (n): Also suggested by the assistant; you didn't have to review them. |
| Off the list | Fora da lista | Not on the list |
| Label on a skill answered "Yes, but the text doesn't show it" | respondeu que o texto não a mostra | you answered that the text doesn't show it |
| Its button | Sugerir texto para a página | Suggest text for the page |
| What that button sends | A UC já ensina «X», mas o texto não o mostra. Sugira texto. | The course unit already teaches “X”, but the text doesn't show it. Suggest text. |

At Finish, if some skills were answered "Não sei" / "Not sure" and are still undecided, the dialog offers them once:

| Where | PT | EN |
|---|---|---|
| Above them | Na revisão, respondeu «Não sei» a estas 3 competências. Se quiser, pode acrescentá-las à lista. | In the review, you answered “Not sure” to these 3 skills. You can add them to the list if you like. |
| Box beside each | Acrescentar à lista | Add to the list |
| If a text change is undecided | Há uma alteração de texto por decidir. Se terminar agora, não é aplicada. Para a aceitar ou rejeitar, carregue em Voltar. | One text change is still undecided. If you finish now, it is not applied. To accept or reject it, press Back. |

## 5. Open before sending

- **Settled on 11 Dec 2026:** the supervisor approved the data note. There was no formal ethics review.
- **Still to answer if a teacher asks:** how to have their data deleted, and what DeepSeek keeps under its own terms.
- **The contact,** here and in the setting `STUDY_CONTACT`.
- **"Can stop whenever you like".** True of the tool, but what was done until then stays saved, and incomplete
  reviews are counted as such.
