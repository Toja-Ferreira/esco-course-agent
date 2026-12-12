# Study texts: invitation, instructions and review screen (PT and EN)

**Draft, 11 Dec 2026, for the review design** (`REVIEW_DESIGN=1`, amendment in
`docs/study_analysis_plan.md`). Nothing here has been sent. The study is about **microcredentials**: teachers work from
their proposal, which is in Portuguese and English, and paste only its English learning outcomes and contents. It runs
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
| Start: the microcredential's name, about 5 expected skills, paste the learning outcomes and the contents | 3 to 5 | the start screen's "about 3 minutes" for 5 skills, plus the rest; not measured. At the same pace, 13 skills take about 8 minutes, so 8 to 10 in all |
| Wait for the suggestions | 0.5 | measured: 32 s (PT) and 36 s (EN); longer if another teacher is ahead |
| Review, up to 17 cards | 8 to 11 | estimated: about 64 (PT) and 90 (EN) words to read on a card without the repeated question and options, so 1,080 and 1,520 for 17 cards, at 200 words a minute, plus 8 to 12 s to decide on each |
| Conversation | 5 to 10 | assumed; each reply took 2 to 4 s; some teachers may skip it |
| Closing questions | 3 | the page's own "about 3 minutes"; not measured |

The PT page gave 13 cards; its 17 are scaled up. Pages with fewer than 21 suggestions have at most 16 cards.

## 2. Invitation email

Sent by the project director. To fill in: [nome do projeto], [endereço do POF], [contacto],
[Nome], [Cargo].

### PT

**Assunto:** Convite: avaliação do assistente de competências ESCO para microcredenciais

Caros Professores,

No âmbito do projeto [nome do projeto], a Universidade de Aveiro está a avaliar um assistente que sugere as
competências ESCO (a classificação europeia de competências, qualificações e ocupações) de uma microcredencial. Só quem
ensina a microcredencial pode dizer se as sugestões estão certas, pelo que venho convidar-vos a participar neste estudo.

Pedimos a cada docente uma única sessão, de cerca de 25 minutos, com uma das suas microcredenciais, em qualquer momento
até domingo, 20 de dezembro de 2026. Pedimos que não a deixem para o último dia.

**Como participar.** Entre no POF, em [endereço do POF], com a sua conta da Universidade de Aveiro. O assistente de
competências é a única opção disponível: abra-o e siga os passos indicados no ecrã. Tenha à mão os resultados de
aprendizagem e os conteúdos da microcredencial em inglês, que constam da proposta. Não é necessário conhecer a ESCO.

**Os seus dados.** O acesso é feito com a autenticação da Universidade de Aveiro: a sua palavra-passe nunca passa pelo
POF nem pelo assistente. A conversa, as suas respostas e a utilização do assistente ficam registadas, associadas a um
código e não ao seu email. O texto da microcredencial e a conversa são processados pela DeepSeek, uma empresa externa,
fora da União Europeia. Os registos do estudo são guardados até à publicação dos resultados. Para qualquer questão sobre os seus
dados: [contacto].

A participação é voluntária e pode ser interrompida a qualquer momento. É o assistente que está a ser avaliado, não as
microcredenciais nem quem as ensina.

Agradeço desde já a vossa colaboração.

Com os melhores cumprimentos,
[Nome]
[Cargo]

### EN

**Subject:** Invitation: evaluation of the ESCO skills assistant for microcredentials

Dear Professors,

As part of the project [project name], the University of Aveiro is evaluating an assistant that suggests the ESCO skills
(the European classification of skills, competences, qualifications and occupations) of a microcredential. Only the
people who teach a microcredential can say whether the suggestions are right, so I am writing to invite you to take part
in this study.

We ask each teacher for a single session of about 25 minutes, with one of their microcredentials, at any time until
Sunday, 20 December 2026. Please don't leave it to the last day.

**How to take part.** Sign in to POF, at [POF address], with your University of Aveiro account. The skills assistant is
the only option available: open it and follow the steps on the screen. Have the microcredential's learning outcomes and
contents in English at hand; they are in the proposal. You don't need to know ESCO.

**Your data.** You sign in through the University of Aveiro's own authentication: your password never passes through POF
or the assistant. The conversation, your answers and your use of the assistant are recorded, linked to a code and not to
your email. The microcredential's text and the conversation are processed by DeepSeek, an outside company, outside the
European Union. The study's records are kept until the results are published. For any question about your data: [contact].

Taking part is voluntary and you can stop at any time. The assistant is being evaluated, not the microcredentials or the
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
| 1 | **Microcredencial e competências esperadas.** Indique a microcredencial e escreva as competências que espera que desenvolva. | **Microcredential and expected skills.** Name the microcredential and write the skills you expect it to develop. |
| 1, after "Continuar" | Cole os resultados de aprendizagem e depois os conteúdos, só em inglês. | Paste the learning outcomes and then the contents, only in English. |
| 2 | **Rever as sugestões.** Responda a uma pergunta sobre cada competência. A conversa abre quando acabar. | **Review the suggestions.** Answer one question about each skill. The conversation opens when you are done. |
| 3 | **Conversar com o assistente.** Pergunte o que precisar e ajuste a lista. Quando acabar, carregue em Terminar. | **Talk to the assistant.** Ask what you need and adjust the list. When you are done, press Finish. |
| 4 | **Terminar.** Responda às perguntas finais. | **Finish.** Answer the closing questions. |

**Above the expected skills** (3 empty fields, and a button to add more).

- PT: Indique as principais competências, cerca de 5; mais, se quiser. Pelas suas palavras, uma por campo (cerca de 3 minutos). O assistente não vê esta lista: serve só para comparar, depois, com a lista final.
- EN: List the main skills, about 5; more if you want. In your own words, one per field (about 3 minutes). The assistant does not see this list: it is only used afterwards, for comparison with the final list.

**The language of the conversation,** at the end of step 3 ("Na conversa" / "In the conversation") of "How it works".
The time and the English-only pasting are in the invitation and the first step; the intake enforces English.

- PT: Escreva em português ou em inglês; o assistente responde na língua do site.
- EN: Write in Portuguese or English; the assistant answers in the site's language.

**The data note on the start screen.** The contact comes from `STUDY_CONTACT`; the note gives no date.

- PT, always shown: Os seus dados. Guardamos a conversa e as respostas com um código, não com o seu email.
- PT, under "Detalhes": Os seus dados. O texto da microcredencial e a conversa são processados pela DeepSeek, uma empresa externa, fora da União Europeia. Para o estudo, guardamos esse texto e essa conversa, as competências que escreve, as suas respostas e a forma como usa a ferramenta, até à publicação dos resultados. O email não é guardado: apenas um código derivado dele, para ligar as suas sessões. Contacto: [CONTACTO].
- EN, always shown: Your data. We keep the conversation and answers under a code, not your email.
- EN, under "Details": Your data. The microcredential's text and the conversation are processed by DeepSeek, an outside company, outside the European Union. For the study, we store that text and conversation, the skills you write, your answers and how you use the tool, until the results are published. Your email is not stored: only a code derived from it, to link your sessions. Contact: [CONTACT].

**What the chat asks for,** one part at a time. "Where" points to the proposal's form, near its end.

| When | PT | EN |
|---|---|---|
| First | Cole **só os resultados de aprendizagem em inglês**. Estão no documento da sua proposta (PDF ou Word), na ficha da microcredencial perto do fim, em «Objetivos de Aprendizagem / Learning Outcomes», a seguir à versão portuguesa. Os conteúdos vêm a seguir. | Paste **only the learning outcomes in English**. They are in your proposal document (PDF or Word), in the microcredential form near its end, under “Objetivos de Aprendizagem / Learning Outcomes”, after the Portuguese version. The contents come next. |
| Then | Obrigado. Agora cole **só os conteúdos em inglês**. Estão logo depois, em «Conteúdos programáticos / Training Unit Contents», a seguir à versão portuguesa. Se a proposta não tem conteúdos em inglês, escreva "não tenho". | Thank you. Now paste **only the contents in English**. They come right after, under “Conteúdos programáticos / Training Unit Contents”, after the Portuguese version. If the proposal has no contents in English, write "none". |
| The whole proposal was pasted | Isto parece ser a proposta inteira, ou uma parte maior do que a pedida. Preciso só de duas partes, em inglês e uma de cada vez. Agora, cole só **os resultados de aprendizagem** em inglês: estão em «Objetivos de Aprendizagem / Learning Outcomes». | This looks like the whole proposal, or a bigger part than the one I asked for. I need only two parts, in English and one at a time. Now, paste only **the learning outcomes** in English: they are under “Objetivos de Aprendizagem / Learning Outcomes”. |
| Portuguese and English together | Este texto tem partes em português (o formulário no POF pode misturar as duas línguas). Copie só **os conteúdos** da parte em inglês do documento da proposta (PDF ou Word): estão em «Conteúdos programáticos / Training Unit Contents». Se a proposta não tem conteúdos em inglês, escreva "não tenho". | Some of this text is in Portuguese (POF's form can mix the two languages). Copy only **the contents** from the English part of your proposal document (PDF or Word): they are under “Conteúdos programáticos / Training Unit Contents”. If the proposal has no contents in English, write "none". |
| Only Portuguese | Este texto está em português. Cole **os resultados de aprendizagem** em inglês: estão em «Objetivos de Aprendizagem / Learning Outcomes», a seguir à versão portuguesa. | This text is in Portuguese. I need **the learning outcomes** in English: they are under “Objetivos de Aprendizagem / Learning Outcomes”, after the Portuguese version. |
| No learning outcomes in English | Sem os resultados de aprendizagem em inglês não consigo procurar competências. Se a proposta só os tem em português, cole aqui uma tradução para inglês. | I can't look for skills without the learning outcomes in English. If the proposal has them only in Portuguese, paste an English translation here. |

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
| Under the skill's name | Definição ESCO / No texto da microcredencial | ESCO definition / In the microcredential's text |
| Question | A microcredencial ensina esta competência, tal como a ESCO a define? | Does the microcredential teach this skill, as ESCO defines it? |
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
| Its button | Sugerir texto para a proposta | Suggest text for the proposal |
| What that button sends | A microcredencial já ensina «X», mas o texto não o mostra. Sugira texto. | The microcredential already teaches “X”, but the text doesn't show it. Suggest text. |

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
