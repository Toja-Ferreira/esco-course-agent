# Study texts: invitation, instructions and review screen (PT and EN)

**Draft, 11 Dec 2026, for the review design** (`REVIEW_DESIGN=1`, amendment in
`docs/study_analysis_plan.md`). Nothing here has been sent. The study is about **microcredentials**: teachers work from
their proposal, which is in Portuguese and English, and paste only its English learning outcomes and contents. It runs
from **14 to 20 December 2026**. The supervisor approved the data note; there was no formal ethics review. To fill in
before sending: the link, the date the data is deleted, the contact and the sender's signature.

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

### PT

**Assunto:** Convite: 25 minutos para rever as competências ESCO de uma microcredencial sua

Bom dia,

Estou a estudar, na Universidade de Aveiro, um assistente que ajuda a escolher as competências ESCO (a
classificação europeia de competências, qualificações e ocupações) que descrevem uma microcredencial.
Gostaria de contar com a sua ajuda para perceber se as sugestões que ele faz estão certas. Só quem ensina a
microcredencial o pode dizer.

**O que lhe peço:** uma sessão de cerca de 25 minutos (estimativa), no computador, sobre uma microcredencial
que ensine.

1. Escreve, pelas suas palavras, as principais competências que a microcredencial desenvolve: cerca de 5, mais se quiser.
2. Revê até 17 competências sugeridas, uma de cada vez, respondendo a uma pergunta sobre cada uma.
3. Conversa com o assistente: pode fazer perguntas, ajustar a lista e pedir texto para a proposta.
4. Responde a umas perguntas finais sobre a experiência.

**Do que precisa:** a proposta da microcredencial à mão. Vai copiar duas partes, só em inglês: os resultados de
aprendizagem («Learning Outcomes») e os conteúdos («Training Unit Contents»). Não precisa de conhecer a ESCO.

**Não há respostas certas ou erradas.** É o assistente que está a ser avaliado, não a microcredencial nem quem a
ensina. Se uma sugestão estiver errada, é isso mesmo que preciso de saber.

**Os seus dados.** O texto da microcredencial e a conversa são processados pela DeepSeek, uma empresa externa, fora
da União Europeia. Para o estudo, guardamos esse texto e essa conversa, as competências que escreve, as suas respostas
e a forma como usa a ferramenta, até [DATA DE ELIMINAÇÃO]. O seu email não é guardado: apenas um código derivado dele,
para ligar as suas sessões. Contacto para questões sobre os dados: [CONTACTO].

**Para participar:** [LIGAÇÃO], de 14 a 20 de dezembro de 2026. Entre com as credenciais da Universidade de Aveiro.

A participação é voluntária e pode parar quando quiser. Se tiver dúvidas, responda a este email.

Obrigado,
[NOME E CONTACTO]

### EN

**Subject:** Invitation: 25 minutes to review the ESCO skills of one of your microcredentials

Hello,

At the University of Aveiro I am studying an assistant that helps choose the ESCO skills (the European
classification of skills, competences, qualifications and occupations) that describe a microcredential. I would like
your help to find out whether its suggestions are right. Only the people who teach the microcredential can say.

**What I am asking for:** one session of about 25 minutes (an estimate), on a computer, about a microcredential you teach.

1. You write, in your own words, the main skills the microcredential develops: about 5, more if you want.
2. You review up to 17 suggested skills, one at a time, answering one question about each.
3. You talk to the assistant: you can ask questions, adjust the list and ask for text for the proposal.
4. You answer a few closing questions about the experience.

**What you need:** the microcredential's proposal at hand. You will copy two parts, only in English: the learning
outcomes and the contents (“Training Unit Contents”). You don't need to know ESCO.

**There are no right or wrong answers.** The assistant is being evaluated, not the microcredential or the person who
teaches it. If a suggestion is wrong, that is exactly what I need to know.

**Your data.** The microcredential's text and the conversation are processed by DeepSeek, an outside company, outside the
European Union. For the study, we store that text and conversation, the skills you write, your answers and how you use
the tool, until [DELETION DATE]. Your email is not stored: only a code derived from it, to link your sessions. Contact
for questions about your data: [CONTACT].

**To take part:** [LINK], from 14 to 20 December 2026. Sign in with your University of Aveiro credentials.

Taking part is voluntary and you can stop whenever you like. If you have any questions, reply to this email.

Thank you,
[NAME AND CONTACT]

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

**Time and language, on the start screen.**

- PT: Duração: cerca de 25 minutos. Língua: vai colar os resultados de aprendizagem e os conteúdos da proposta, só em inglês. Na conversa, escreva em português ou em inglês; o assistente responde na língua do site (PT ou EN).
- EN: Time: about 25 minutes. Language: you will paste the proposal's learning outcomes and contents, only in English. In the conversation, write in Portuguese or English; the assistant answers in the site's language (PT or EN).

**The data note on the start screen.** The date and the contact come from `STUDY_DATA_UNTIL` and `STUDY_CONTACT`.

- PT: Os seus dados. O texto da microcredencial e a conversa são processados pela DeepSeek, uma empresa externa, fora da União Europeia. Para o estudo, guardamos esse texto e essa conversa, as competências que escreve, as suas respostas e a forma como usa a ferramenta, até [DATA]. O email não é guardado: apenas um código derivado dele, para ligar as suas sessões. Contacto: [CONTACTO].
- EN: Your data. The microcredential's text and the conversation are processed by DeepSeek, an outside company, outside the European Union. For the study, we store that text and conversation, the skills you write, your answers and how you use the tool, until [DATE]. Your email is not stored: only a code derived from it, to link your sessions. Contact: [CONTACT].

**What the chat asks for,** one part at a time. "Where" points to the proposal's form, near its end.

| When | PT | EN |
|---|---|---|
| First | Cole **só os resultados de aprendizagem em inglês**. Estão na ficha da microcredencial, perto do fim da proposta, em «Objetivos de Aprendizagem / Learning Outcomes», a seguir à versão portuguesa. Os conteúdos vêm a seguir. | Paste **only the learning outcomes in English**. They are in the microcredential form, near the end of the proposal, under “Objetivos de Aprendizagem / Learning Outcomes”, after the Portuguese version. The contents come next. |
| Then | Obrigado. Agora cole **só os conteúdos em inglês**. Estão logo depois, em «Conteúdos programáticos / Training Unit Contents», a seguir à versão portuguesa. Se a proposta não tem conteúdos em inglês, escreva "não tenho". | Thank you. Now paste **only the contents in English**. They come right after, under “Conteúdos programáticos / Training Unit Contents”, after the Portuguese version. If the proposal has no contents in English, write "none". |
| The whole proposal was pasted | Isto parece ser a proposta inteira, ou uma parte maior do que a pedida. Preciso só de duas partes, em inglês e uma de cada vez. Agora, cole só **os resultados de aprendizagem** em inglês: estão em «Objetivos de Aprendizagem / Learning Outcomes». | This looks like the whole proposal, or a bigger part than the one I asked for. I need only two parts, in English and one at a time. Now, paste only **the learning outcomes** in English: they are under “Objetivos de Aprendizagem / Learning Outcomes”. |
| Portuguese and English together | Este texto tem partes em português. Cole só **os conteúdos** em inglês: estão em «Conteúdos programáticos / Training Unit Contents», a seguir à versão portuguesa. Se a proposta não tem conteúdos em inglês, escreva "não tenho". | Some of this text is in Portuguese. Paste only **the contents** in English: they are under “Conteúdos programáticos / Training Unit Contents”, after the Portuguese version. If the proposal has no contents in English, write "none". |
| Only Portuguese | Este texto está em português. Cole **os resultados de aprendizagem** em inglês: estão em «Objetivos de Aprendizagem / Learning Outcomes», a seguir à versão portuguesa. | This text is in Portuguese. I need **the learning outcomes** in English: they are under “Objetivos de Aprendizagem / Learning Outcomes”, after the Portuguese version. |
| No learning outcomes in English | Sem os resultados de aprendizagem em inglês não consigo procurar competências. Se a proposta só os tem em português, cole aqui uma tradução para inglês. | I can't look for skills without the learning outcomes in English. If the proposal has them only in Portuguese, paste an English translation here. |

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
- **The deletion date and the contact,** here and in the settings.
- **"Can stop whenever you like".** True of the tool, but what was done until then stays saved, and incomplete
  reviews are counted as such.
