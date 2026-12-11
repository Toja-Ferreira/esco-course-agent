# Study texts: invitation, instructions and review screen (PT and EN)

**Draft, 11 Dec 2026, for the review design** (`REVIEW_DESIGN=1`, amendment in
`docs/study_analysis_plan.md`). Nothing here has been sent. **Open item: no invitation goes out before the ethics and
data-protection approval** (section 5). To fill in before sending: the link, the closing date, the date the data is
deleted, the contact and the sender's signature.

## 1. How long a session takes (an estimate)

**About 25 minutes** (20 to 30) for someone who lists about 5 skills; **up to about 35** for someone who lists a
dozen, as the teacher in pilot 1 did (13). This is an estimate: no teacher has done this version yet. Two scripted
sessions on the laptop (11 Dec, one per language, short pages of about 200 words, reranker on) gave the machine's
times; the people's times are assumptions. The pilot will measure them (every session now saves its time per phase).

| Part | Minutes | Where it comes from |
|---|---|---|
| Start: course unit, about 5 expected skills, paste the page | 3 to 5 | the start screen's "about 3 minutes" for 5 skills, plus the rest; not measured. At the same pace, 13 skills take about 8 minutes, so 8 to 10 in all |
| Wait for the suggestions | 0.5 | measured: 32 s (PT) and 36 s (EN); longer if another teacher is ahead |
| Review, up to 17 cards | 8 to 11 | estimated: about 64 (PT) and 90 (EN) words to read on a card without the repeated question and options, so 1,080 and 1,520 for 17 cards, at 200 words a minute, plus 8 to 12 s to decide on each |
| Conversation | 5 to 10 | assumed; each reply took 2 to 4 s; some teachers may skip it |
| Closing questions | 3 | the page's own "about 3 minutes"; not measured |

The PT page gave 13 cards; its 17 are scaled up. Pages with fewer than 21 suggestions have at most 16 cards.

## 2. Invitation email

### PT

**Assunto:** Convite: 25 minutos para rever as competências ESCO de uma unidade curricular sua

Bom dia,

Estou a estudar, na Universidade de Aveiro, um assistente que ajuda a escolher as competências ESCO (a
classificação europeia de competências, qualificações e ocupações) que descrevem uma unidade curricular.
Gostaria de contar com a sua ajuda para perceber se as sugestões que ele faz estão certas. Só quem ensina a
unidade curricular o pode dizer.

**O que lhe peço:** uma sessão de cerca de 25 minutos (estimativa), no computador, sobre uma unidade curricular
que ensine.

1. Escreve, pelas suas palavras, as principais competências que a unidade curricular desenvolve: cerca de 5, mais se quiser.
2. Revê até 17 competências sugeridas, uma de cada vez, respondendo a uma pergunta sobre cada uma.
3. Conversa com o assistente: pode fazer perguntas, ajustar a lista e pedir texto para a página.
4. Responde a umas perguntas finais sobre a experiência.

**Do que precisa:** o texto da página da unidade curricular em inglês (a página inteira, ou só os resultados de
aprendizagem e os conteúdos). Não precisa de conhecer a ESCO.

**Não há respostas certas ou erradas.** É o assistente que está a ser avaliado, não a unidade curricular nem quem a
ensina. Se uma sugestão estiver errada, é isso mesmo que preciso de saber.

**Os seus dados.** O texto da unidade curricular e a conversa são processados pela DeepSeek, uma empresa externa, fora
da União Europeia. Para o estudo, guardamos esse texto e essa conversa, as competências que escreve, as suas respostas
e a forma como usa a ferramenta, até [DATA DE ELIMINAÇÃO]. O seu email não é guardado: apenas um código derivado dele,
para ligar as suas sessões. Contacto para questões sobre os dados: [CONTACTO].

**Para participar:** [LIGAÇÃO], até [DATA]. Entre com as credenciais da Universidade de Aveiro.

A participação é voluntária e pode parar quando quiser. Se tiver dúvidas, responda a este email.

Obrigado,
[NOME E CONTACTO]

### EN

**Subject:** Invitation: 25 minutes to review the ESCO skills of one of your course units

Hello,

At the University of Aveiro I am studying an assistant that helps choose the ESCO skills (the European
classification of skills, competences, qualifications and occupations) that describe a course unit. I would like
your help to find out whether its suggestions are right. Only the people who teach the course unit can say.

**What I am asking for:** one session of about 25 minutes (an estimate), on a computer, about a course unit you teach.

1. You write, in your own words, the main skills the course unit develops: about 5, more if you want.
2. You review up to 17 suggested skills, one at a time, answering one question about each.
3. You talk to the assistant: you can ask questions, adjust the list and ask for text for the page.
4. You answer a few closing questions about the experience.

**What you need:** the text of the course unit's page in English (the whole page, or just the learning outcomes and
contents). You don't need to know ESCO.

**There are no right or wrong answers.** The assistant is being evaluated, not the course unit or the person who
teaches it. If a suggestion is wrong, that is exactly what I need to know.

**Your data.** The course unit's text and the conversation are processed by DeepSeek, an outside company, outside the
European Union. For the study, we store that text and conversation, the skills you write, your answers and how you use
the tool, until [DELETION DATE]. Your email is not stored: only a code derived from it, to link your sessions. Contact
for questions about your data: [CONTACT].

**To take part:** [LINK], until [DATE]. Sign in with your University of Aveiro credentials.

Taking part is voluntary and you can stop whenever you like. If you have any questions, reply to this email.

Thank you,
[NAME AND CONTACT]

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

**Above the expected skills** (3 empty fields, and a button to add more).

- PT: Indique as principais competências, cerca de 5; mais, se quiser. Pelas suas palavras, uma por campo (cerca de 3 minutos). O assistente não vê esta lista: serve só para comparar, depois, com a lista final.
- EN: List the main skills, about 5; more if you want. In your own words, one per field (about 3 minutes). The assistant does not see this list: it is only used afterwards, for comparison with the final list.

**Time and language, on the start screen.**

- PT: Duração: cerca de 25 minutos. Língua: o texto da página da unidade curricular tem de estar em inglês. Na conversa, escreva em português ou em inglês; o assistente responde na língua do site (PT ou EN).
- EN: Time: about 25 minutes. Language: the text of the course unit's page must be in English. In the conversation, write in Portuguese or English; the assistant answers in the site's language (PT or EN).

**The data note on the start screen.** The date and the contact come from `STUDY_DATA_UNTIL` and `STUDY_CONTACT`.

- PT: Os seus dados. O texto da unidade curricular e a conversa são processados pela DeepSeek, uma empresa externa, fora da União Europeia. Para o estudo, guardamos esse texto e essa conversa, as competências que escreve, as suas respostas e a forma como usa a ferramenta, até [DATA]. O email não é guardado: apenas um código derivado dele, para ligar as suas sessões. Contacto: [CONTACTO].
- EN: Your data. The course unit's text and the conversation are processed by DeepSeek, an outside company, outside the European Union. For the study, we store that text and conversation, the skills you write, your answers and how you use the tool, until [DATE]. Your email is not stored: only a code derived from it, to link your sessions. Contact: [CONTACT].

## 4. The review screen

| Where | PT | EN |
|---|---|---|
| Counter | 7 de 17 | 7 of 17 |
| Under the skill's name | Definição ESCO / No texto da unidade curricular | ESCO definition / In the course unit's text |
| Question | A unidade curricular ensina esta competência, tal como a ESCO a define? | Does the course unit teach this skill, as ESCO defines it? |
| Option 1 | Sim, e a página mostra-o | Yes, and the page shows it |
| Option 2 | Sim, mas a página não o mostra | Yes, but the page doesn't show it |
| Option 3 | Só em parte: ensina algo próximo | Only partly: it teaches something close |
| Option 4 | Não | No |
| Smaller option | Não sei | Not sure |
| Tick, only after "Não" / "No" | A página diz que sim, mas está errada ou desatualizada | The page says so, but it is wrong or out of date |
| Status, after an answer | Fica na lista / Não fica na lista | On the list / Not on the list |
| Its button | Tirar da lista / Pôr na lista | Take off the list / Put on the list |
| Buttons | ← Anterior / Seguinte → / Concluir a revisão | ← Back / Next → / Complete the review |

After the review, beside the conversation:

| Where | PT | EN |
|---|---|---|
| Under the list, collapsed | Mais sugestões (n): Também sugeridas pelo assistente; não teve de as rever. | More suggestions (n): Also suggested by the assistant; you didn't have to review them. |
| Off the list | Fora da lista | Not on the list |
| Label on a skill answered "Yes, but the page doesn't show it" | respondeu que a página não a mostra | you answered that the page doesn't show it |
| Its button | Sugerir texto para a página | Suggest text for the page |
| What that button sends | A UC já ensina «X», mas a página não o mostra. Sugira texto. | The course unit already teaches “X”, but the page doesn't show it. Suggest text. |

At Finish, if some skills were answered "Não sei" / "Not sure" and are still undecided, the dialog offers them once:

| Where | PT | EN |
|---|---|---|
| Above them | Na revisão, respondeu «Não sei» a estas 3 competências. Se quiser, pode acrescentá-las à lista. | In the review, you answered “Not sure” to these 3 skills. You can add them to the list if you like. |
| Box beside each | Acrescentar à lista | Add to the list |
| If a text change is undecided | Há uma alteração de texto por decidir. Se terminar agora, não é aplicada. Para a aceitar ou rejeitar, carregue em Voltar. | One text change is still undecided. If you finish now, it is not applied. To accept or reject it, press Back. |

## 5. Open before sending

- **OPEN ITEM: ethics and data-protection approval,** before any invitation. With it: whether a consent box is needed,
  how someone asks for their data to be deleted, and what DeepSeek keeps under its own terms.
- **The deletion date and the contact,** here and in the settings.
- **"Can stop whenever you like".** True of the tool, but what was done until then stays saved, and incomplete
  reviews are counted as such. Say so if the approval requires it.
