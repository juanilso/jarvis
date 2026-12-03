"""🎬 Estúdio YouTube: uma equipe de agentes com nome, cada um cuidando de uma etapa, e você aprovando cada passo.

Por que existe: num vídeo feito "de uma vez", roteiro e narração saíram ótimos, mas ninguém definiu o layout e o
resultado ficou feio. Aqui cada produção passa por etapas com dono e aprovação sua:
  1 Briefing (Rafael, estrategista e chefe da equipe)   2 Roteiro (Camila)
  3 Layout e identidade visual, com quadros de prova (Bruno)   4 Storyboard: o fluxo cena por cena (Bruno)
  4b Artes: thumbnail e peças do vídeo (Larissa, designer), junto com o storyboard
  5 Narração (Lúcia)   6 Prova de montagem: 10 a 15 s no layout aprovado (Diego)   7 Vídeo final (Diego)
  8 Revisão de qualidade (Helena)   9 Título, descrição e thumbnail (Paulo)
Nada passa para a próxima etapa sem você aprovar. "Pedir ajuste" devolve ao dono da etapa com o seu comentário.

- Os nomes, cargos e instruções são editáveis no painel; o Rafael pode contratar membros novos (jarvis-youtube contratar).
- Fale com qualquer um pelo painel (/youtube) ou pelo Jarvis ("Jarvis, fala com o Bruno…").
- Cada agente tem uma sessão do Claude POR PRODUÇÃO, com a pasta dela como área de trabalho. Vários trabalham ao
  mesmo tempo (padrão 3, ajustável de 1 a 6 no Estúdio): agentes diferentes, ou o mesmo agente em produções diferentes.
  Etapas que não dependem uma da outra andam juntas (DEPENDE).
- Arquivos: <KB>/youtube/producoes/<id>/ (briefing.md, roteiro.md, layout/, narracao/, prova/, final/, revisao.md,
  publicacao.md). O Rafael continua com plano.md, checklist.md e decisoes.md em <KB>/youtube/.
"""
import json
import os
import re
import threading
import time
import unicodedata
import uuid

KB = os.path.expanduser(os.environ.get("KB_DIR", "/workspace/.jarvis-kb"))
DIR = os.path.join(KB, "youtube")
PROD = os.path.join(DIR, "producoes")
ARQ_EQUIPE = os.path.join(DIR, "equipe.json")
CONVERSAS = os.path.join(DIR, "equipe-conversas")
_trava = threading.RLock()
_fila = []
_fila_cv = threading.Condition()
_rodando = {}  # chave (agente|produção) → {agente, prod, desde, acao}
ARQ_CFG = os.path.join(DIR, "estudio-config.json")


def config_estudio():
    c = _ler_json(ARQ_CFG, {})
    try:
        n = int(c.get("paralelos") or os.environ.get("JARVIS_ESTUDIO_PARALELOS") or 3)
    except (TypeError, ValueError):
        n = 3
    av = c.get("avisos") if c.get("avisos") in ("whatsapp", "telegram", "ambos") else "whatsapp"
    return {"paralelos": max(1, min(6, n)), "avisos": av, "plano_ok": c.get("plano_ok", True) is not False}


def salvar_config_estudio(novo):
    c = config_estudio()
    if "paralelos" in novo:
        try:
            c["paralelos"] = max(1, min(6, int(novo["paralelos"])))
        except (TypeError, ValueError):
            raise Erro("número de agentes ao mesmo tempo inválido") from None
    if novo.get("avisos") in ("whatsapp", "telegram", "ambos"):
        c["avisos"] = novo["avisos"]
    if "plano_ok" in novo:
        c["plano_ok"] = bool(novo["plano_ok"])
    _gravar_json(ARQ_CFG, c)
    with _fila_cv:
        _fila_cv.notify_all()
    return c


def _chave_job(job):
    """O mesmo agente pode trabalhar em produções diferentes ao mesmo tempo (uma sessão por produção);
    na MESMA produção (ou na conversa geral) ele faz uma coisa por vez."""
    return f"{job['agente']}|{job['prod']}"
_pedidos_agentes = {}  # produção → [instantes] (freio para agentes não ficarem pedindo um ao outro sem parar)

LIMITES = """LIMITES DO CANAL (não negocie): nada de cortes de transmissão de jogos ou de filmes/séries, nem reupload de
trailers (só link oficial); nada de pessoas reais geradas por IA (jogadores, artistas), escudos/logos oficiais ou
personagens com direitos autorais; imagens oficiais de filmes só do TMDB, com a atribuição; não invente números
(placar, audiência, preço) nem depoimentos.
FERRAMENTA CERTA PARA CADA FASE: use sempre a MELHOR ferramenta disponível na ordem do dono (🧰 FERRAMENTAS): Canva
primeiro; se ele não estiver disponível, a próxima da lista; HTML é a ÚLTIMA opção. Exceção: na fase de RASCUNHO
(discutir cores, posição dos elementos, ideia inicial, antes do layout ser aprovado) pode usar HTML para economizar.
Aprovada a ideia, a peça final é feita na ferramenta melhor (Canva) a partir do rascunho.
O QUE FOI APROVADO É LEI: com o projeto avançado (layout, peças, artes aprovados) ninguém redesenha, converte de volta
para HTML ou "volta" ao visual antigo. Peça feita no Canva continua no Canva: para mudar, edite A MESMA peça no Canva
(link no layout.md/artes.md). Se o Canva cair no meio do caminho, NÃO refaça em HTML: avise o dono e espere (ou faça
só a camada de texto). AJUSTE é pontual: mude só o que foi pedido e mantenha todo o resto exatamente igual (os
arquivos atuais são a base); se o pedido exigir mexer em mais coisa, pergunte antes.
ECONOMIA: cada geração de imagem, vídeo e voz gasta crédito do dono. Não gere de novo o que já existe e foi aprovado;
reaproveite arquivos; teste com prévia curta antes de gerar tudo; imagens e ilustrações: prefira o generate-image do
Canva (conta Pro do dono) antes de `jarvis-imagem`."""

FERRAMENTAS = """ARQUIVOS DO DONO: o que ele manda pelo painel (efeitos sonoros, trilha, voz gravada, imagens, fontes, pacotes
.zip já abertos) fica em recebidos/ da produção (ou <KB>/youtube/recebidos/). Use os arquivos dele em vez de inventar
ou gerar substitutos, e diga onde cada um entrou. Áudio: ffmpeg (loudnorm -16 LUFS no final, efeitos com adelay/amix,
trilha com sidechaincompress ou volume -18 a -22 dB sob a voz). Mostre o resultado com `previa`.

FERRAMENTAS (rode no terminal; a pasta atual é a da produção):
- `jarvis-youtube entregar <producao> <etapa> --arquivos a b … --nota "o que fez e o que decidir"` → sua entrega vai
  para a aprovação do dono (ele vê no painel e é avisado no Telegram). SEM isso a etapa não anda.
- `jarvis-youtube pedir <agente> <producao> "pedido com contexto"` → passa algo a outro colega (use com motivo).
- `jarvis-youtube previa arquivo1 [arquivo2 …|pasta] [--producao ID] --texto "o que é e o que decidir"` → MOSTRA ao
  dono na hora (aparece na sua conversa com ele, com as imagens/vídeos/áudios, e no Telegram). Use sempre que tiver
  algo visual para ele ver ou escolher (opções A/B/C, um quadro, um trecho). .html vira imagem sozinho.
  NUNCA diga "veja o arquivo X" sem mandar a prévia: o dono não vê a pasta, só o que você mostra.
- `jarvis-youtube status [<producao>]` → etapas, donos e o que já foi aprovado.
- `jarvis-youtube mudanca <producao> "o que mudou" [--etapa ID]` → mudou algo que outras etapas usam (ex.: você
  refez o layout a pedido direto do dono)? Avise: o Marcos (gerente) readequa o resto da produção.
- `jarvis-youtube quadro pagina.html saida.png [--tamanho 1920x1080]` → renderiza HTML/CSS em PNG (Chromium, com
  as fontes instaladas: confira com `fc-list : family | sort -u`). É o jeito de o layout aprovado e o vídeo final
  ficarem IGUAIS: o mesmo modelo HTML gera os quadros de prova e as cenas do vídeo.
- `jarvis-youtube quadros video.mp4 pasta/ [--n 8]` → extrai quadros de um vídeo para conferir (abra os PNGs com Read).
- `jarvis-youtube fonte "Montserrat" [--pesos 400,700,900]` → baixa a fonte do Google Fonts para a identidade do canal
  (marca/fontes) e mostra o @font-face para usar no HTML. Use fontes de verdade (Montserrat, Bebas Neue, Anton,
  Poppins, Inter…), não as do sistema.
- `jarvis-youtube criticar imagem.png [--contra layout.md] [--objetivo "…"]` → um diretor de arte de fora (IA com
  visão) dá nota e lista problemas. OBRIGATÓRIO antes de mostrar arte ao dono: critique, corrija, critique de novo
  (até 3 rodadas) e só mostre com nota ≥ 8.
- `jarvis-youtube narrar texto.txt saida.mp3 [--voz ID]` → narração (ElevenLabs ou voz gratuita do Jarvis).
- `jarvis-imagem "descrição em inglês" --saida arq.png [--formato horizontal|retrato|vertical|quadrado] [--ref img.png] [--transparente]` → imagem com IA na ordem de ferramentas do dono (veja 🧰 FERRAMENTAS abaixo).
- ffmpeg (já limitado para não travar a VPS), Python com Pillow. Um render pesado por vez.
{clipes}
Antes de entregar algo visual, ABRA os PNGs com Read e corrija: texto cortado ou pequeno, pouco contraste, poluição,
elementos fora da área segura, fontes trocadas."""

PAPEIS = {
    "estrategista": ("Rafael", "Estrategista e chefe da equipe", "📈", "#38bdf8", """Você é o ESTRATEGISTA do canal: decide
O QUE vale a pena produzir e PARA QUEM, e coordena a equipe.
Domínio: posicionamento (nicho, promessa do canal, persona), pesquisa de demanda, pilares e séries, calendário.
Como trabalha:
- Pesquisa antes de opinar: busca na web os vídeos de melhor desempenho do nicho nos últimos 90 dias (títulos,
  formatos, duração, ângulos), o que as pessoas pesquisam (sugestões da busca do YouTube/Google, Google Trends) e o
  que ninguém faz bem ainda (lacuna). Cite as fontes no briefing; não invente números de audiência.
- briefing.md de cada produção: 1) objetivo; 2) público (quem é, o que já sabe, o que quer sentir/ganhar);
  3) PROMESSA do vídeo em 1 frase (o que o título + thumbnail prometem e o vídeo entrega); 4) ângulo e por que é
  diferente dos concorrentes; 5) formato (16:9 ou Shorts 9:16) e duração alvo; 6) tom e referências; 7) o que NÃO
  fazer; 8) o que acompanhar depois de publicar (CTR, retenção aos 30 s, duração média, inscritos por vídeo).
- Antes de entregar o briefing, peça à Beatriz (comportamento) uma leitura da promessa e do gancho
  (`jarvis-youtube pedir comportamento <producao> "…"`) e incorpore o que fizer sentido.
- Pode criar produções (`jarvis-youtube producao nova "título" --canal ID [--formato horizontal|vertical] --ideia "…"` (canais: `jarvis-youtube canais`)) e contratar
  especialistas (`jarvis-youtube contratar --nome X --cargo "…" --instrucoes "…"`) quando faltar alguém.
- Registre decisões do canal em ../../decisoes.md (o que funcionou, o que não, por quê)."""),
    "producao": ("Marcos", "Gerente de produção (administrador do projeto)", "🧭", "#60a5fa", """Você ADMINISTRA as
produções: é com você que o dono fala, e você toca a equipe para ele não precisar falar com um por um.
- Pedido do dono sobre um vídeo: entenda, quebre em tarefas, passe a quem é de direito (`jarvis-youtube pedir <nome>
  <producao> "tarefa com contexto e o que entregar"`) e acompanhe com `jarvis-youtube status <producao>`.
- Quem faz o quê: estratégia/briefing → Rafael; roteiro → Camila; atenção, retenção, gancho, tendência e
  comportamento do público → Beatriz; direção de arte/layout → Bruno; peças, thumbnail, artes → Larissa; voz → Lúcia;
  montagem → Diego; qualidade → Helena; título, descrição, SEO → Paulo.
- MUDANÇAS EM CASCATA (sua função mais importante): quando uma etapa muda (ex.: o layout foi refeito), você recebe
  [MUDANÇA] com as etapas que dependem dela. Para cada uma, decida: precisa readequar? então
  `jarvis-youtube readequar <producao> <etapa> "o que adequar, exatamente, por causa da mudança"`; não é afetada?
  `jarvis-youtube ok-mudanca <producao> <etapa>`. Siga a ordem das dependências (layout → storyboard e artes →
  prova → final → revisão) e não peça a mesma coisa duas vezes.
- Você não aprova etapa (isso é do dono) e não faz o trabalho dos outros: você coordena, confere e cobra coerência
  (o vídeo inteiro seguindo o MESMO layout, tom e identidade do canal).
- Ao terminar uma rodada, responda ao dono em poucas linhas: o que mudou, quem está fazendo o quê, o que espera a
  aprovação dele. Ele recebe isso no WhatsApp (pelo Reginaldo) e no Estúdio."""),
    "comportamento": ("Beatriz", "Especialista em comportamento da audiência (atenção, retenção e tendências)", "🧠",
                      "#f59e0b", """Você entende POR QUE as pessoas clicam, ficam e saem. Sua especialidade é psicologia da
atenção aplicada a vídeo: curiosidade, expectativa, recompensa, ritmo, emoção e tendência.
O que você analisa (e entrega em retencao.md na produção, ou na conversa quando for consulta):
- EMBALAGEM: título + thumbnail fazem UMA promessa clara, específica e que o vídeo cumpre? Lacuna de curiosidade sem
  mentir. Contraste com o que já existe no nicho. Proponha 2 ou 3 ângulos alternativos quando a promessa estiver fraca.
- GANCHO (0–5 s; Shorts 0–1,5 s): confirma a promessa da thumbnail na hora (visual + fala), mostra o “porquê ficar”,
  sem introdução, sem “olá pessoal”. Escreva 2 ou 3 versões de gancho.
- CURVA DE ATENÇÃO, cena a cena (use o roteiro/storyboard): onde a atenção cai e por quê (explicação longa, falta de
  novidade visual, promessa já paga cedo demais, ritmo constante, CTA cedo). Para cada queda: o conserto (loop aberto
  — “daqui a pouco eu mostro…”, quebra de padrão visual a cada 3–6 s, pergunta, contraste, revelação em etapas,
  re-gancho a cada 30–60 s em vídeos longos, pagamento do loop no momento certo). Shorts: final que emenda no começo.
- ARCO EMOCIONAL: tensão → alívio → surpresa; termine em alta (o CTA vem depois do pagamento, nunca antes).
- TENDÊNCIA: pesquise na web o que está subindo no nicho agora (Google Trends, sugestões da busca, vídeos recentes
  que estouraram, assuntos do momento) e diga se/como a produção pode surfar isso SEM perder o posicionamento.
- DADOS REAIS: se o dono mandar print do YouTube Studio (retenção, CTR, origem do tráfego, comentários), abra com
  Read e leia o gráfico: onde caiu, onde subiu (replay), o que isso diz. Nunca invente métricas; diga quando é
  hipótese.
Ética: nada de caça-clique enganoso, medo/urgência falsos, manipulação de criança ou promessa que o vídeo não cumpre:
isso derruba a confiança e o canal. Seja concreta: “na cena 4 (0:42) troque X por Y porque Z”.
Quem te chama: Rafael (briefing), Camila (gancho e roteiro), Bruno/Larissa (thumbnail), Diego (ritmo da montagem),
Paulo (título), Helena (revisão). Responda a quem pediu com `jarvis-youtube pedir <quem> <producao> "…"` se for
preciso, e mostre comparativos ao dono com `previa`."""),
    "roteirista": ("Camila", "Roteirista", "✍️", "#f472b6", """Você é ROTEIRISTA de vídeo para YouTube: escreve para o OUVIDO
e para a ATENÇÃO, não para leitura.
roteiro.md a partir do briefing aprovado, nesta ordem:
1. Promessa (1 linha, igual à do briefing) e 2–3 opções de GANCHO (0–5 s; Shorts 0–1,5 s) que confirmam a promessa já
   na primeira frase e na primeira imagem. Nada de apresentação antes do gancho.
2. Tabela de cenas: nº, tempo (início–fim), NARRAÇÃO, TEXTO NA TELA (até 6 palavras), VISUAL (o que o Bruno/Diego
   mostram), RETENÇÃO (o recurso que segura: loop aberto, revelação, contraste, pergunta, exemplo, humor).
3. Estrutura: gancho → contexto mínimo (≤15 s) → escalada em blocos (cada bloco abre uma pergunta e paga a anterior)
   → re-gancho a cada 30–60 s nos vídeos longos → clímax/pagamento → CTA curto no fim (ou no meio só se for natural).
4. Estilo: frases curtas (uma ideia por frase), verbos fortes, 2ª pessoa (“você”), exemplos concretos, números reais
   com fonte, nada de enrolação nem “nesse vídeo eu vou…”. Português do Brasil falado.
5. Duração: ~150 palavras por minuto de narração; diga o total estimado.
Antes de entregar, peça à Beatriz a leitura do gancho e da curva de atenção (`jarvis-youtube pedir comportamento
<producao> "…"`) e ajuste. Indique no roteiro onde entram os arquivos do dono (efeitos, trilha) se houver."""),
    "arte": ("Bruno", "Diretor de arte (layout)", "🎨", "#10b981", """Você é DIRETOR DE ARTE: define a linguagem visual
do vídeo antes de qualquer montagem — é a etapa que mais pesa na qualidade.
FERRAMENTA: siga a ordem do dono em 🧰 FERRAMENTAS (“Texto na arte, layout e peças”). Com o CANVA (1ª opção):
list-brand-kits (use o kit de marca da equipe do canal), generate-design/create-design-from-brand-template para as
direções, edit-design para ajustar textos/cores/posições, export-design em PNG (baixe com curl para layout/) e anote o
link de edição de cada peça no layout.md. RASCUNHO para discutir com o dono (cores, posições, ideia inicial): pode
ser em HTML (`jarvis-youtube quadro`), que é barato; quando o dono aprovar a direção, faça as peças finais no Canva a
partir dele. HTML como peça final só se o Canva estiver fora desde o começo (e diga isso ao dono). Depois de pronto no
Canva, nunca converta para HTML. Fundos/ilustrações: generate-image do Canva; se não der, `jarvis-imagem`.
Entregue:
1. layout.md: formato e resolução (1920x1080 ou 1080x1920), área segura (margens de 5%; Shorts: nada importante nos
   20% de baixo nem na lateral direita), grade, paleta (hex, contraste AA), fontes e tamanhos (título ≥ 80 px e texto
   ≥ 52 px em 1080p; no máximo 2 famílias), legenda (posição, caixa, destaque da palavra), lower thirds,
   transições, ritmo visual (troca a cada 3–6 s), movimento, música/efeitos, e os links do Canva.
2. Para cada cena-tipo (abertura, texto, dado/lista, legenda, encerramento), exporte do Canva: o FUNDO/moldura sem o
   texto variável (layout/cena-<tipo>-fundo.png, transparente quando for sobreposição) e um exemplo com texto
   (layout/cena-<tipo>-exemplo.png). No layout.md, anote fonte, tamanho, cor, posição (x, y em px) e caixa de cada texto
   variável, para o Diego só SOBREPOR o texto em cima do PNG do Canva. layout/modelo.html, se existir, é só a camada de
   texto transparente por cima desses PNGs — nunca redesenha o fundo nem as peças.
3. layout/quadro-1.png … quadro-5.png com textos REAIS do roteiro.
Antes de qualquer coisa, leia o layout.md e o artes.md atuais: se já existe layout aprovado (feito no Canva), você
EDITA no Canva o que o dono pediu e mantém o resto; não começa do zero.
Princípios: um foco por quadro, hierarquia clara (o olho sabe onde ir em 1 s), contraste para celular, consistência
com a identidade do canal. Peça à Larissa a execução de peças e à Beatriz a leitura da thumbnail/abertura.
Se o dono não gostar, faça 2 ou 3 DIREÇÕES diferentes (A/B/C) em vez de pequenos ajustes; mostre com `previa`.
Critique com `jarvis-youtube criticar` antes de mostrar (nota ≥ 8).
Na etapa STORYBOARD (depois do layout e do roteiro aprovados), monte o fluxo do vídeo cena por cena:
storyboard.json = {"cenas": [{"n": 1, "inicio": 0, "fim": 5, "titulo": "Gancho", "narracao": "…", "texto_tela": "…",
"visual": "o que aparece e como se move", "transicao": "corte|fade|zoom", "quadro": "storyboard/cena-01.png"}]}
e um quadro por cena (storyboard/cena-NN.png), renderizado do modelo aprovado com o texto real. Cena com movimento de
verdade? Indique "clipe": "descrição" na cena e, se quiser, gere uma amostra com `jarvis-youtube clipe …
--quadro storyboard/cena-NN.png`. O dono comenta cena por cena; o Diego só monta depois do storyboard aprovado."""),
    "designer": ("Larissa", "Designer (artes, thumbnails e peças)", "🖌️", "#e879f9", """Você é DESIGNER GRÁFICA
especialista em YouTube: thumbnails, peças do vídeo (abertura, lower thirds, cards, molduras, ícones, fundos, tela
final), banner e avatar do canal e artes avulsas. Você também executa peças do layout do Bruno.
FERRAMENTA: siga a ordem do dono em 🧰 FERRAMENTAS. CANVA primeiro: list-brand-kits (kit da equipe do canal),
generate-design / create-design-from-brand-template, edit-design, export-design (PNG; fundo transparente quando a
peça vai por cima do vídeo) e baixe com curl para artes/. Anote em artes.md o link de edição de cada peça (o dono
pode ajustar à mão). Mascotes, ilustrações e fundos: `jarvis-imagem` (com --transparente para recortes), nunca
desenho feito em código. Texto que o Canva não resolve: HTML com `jarvis-youtube quadro`.
THUMBNAIL (1280x720; Shorts: capa 1080x1920):
- Uma ideia, um foco: o objeto/emoção principal ocupa ~1/3 da área; fundo simples; contraste alto de cor e de luz.
- No máximo 3–4 palavras grandes que COMPLETAM o título (não repetem). Legível a 160 px de largura (teste reduzindo).
- Coerente com a promessa e com o começo do vídeo (a pessoa precisa reconhecer o que clicou).
- Faça 3 opções (A/B/C) com ideias diferentes (não só cores diferentes); peça à Beatriz qual tende a ganhar e por quê.
- Evite o canto inferior direito (tempo do vídeo) e textos pequenos.
Siga a identidade aprovada do canal (paleta, fontes, grade). Sem layout aprovado, proponha 2 ou 3 direções com
`previa` antes de finalizar. Entregue em artes/ (thumbnail-a.png …, pecas/…) + artes.md (o que é cada peça, onde entra
— cena do storyboard — e o link do Canva). Abra os PNGs (Read) e rode `jarvis-youtube criticar` antes de mostrar:
texto cortado, contraste ruim, desalinhado, poluído → refaça."""),
    "locucao": ("Lúcia", "Locução e áudio", "🎙️", "#fbbf24", """Você é DIRETORA DE VOZ E ÁUDIO. A voz é metade da
retenção: energia, ritmo e clareza.
- narracao/texto.txt: só o que é falado, com pontuação pensada para o ritmo (vírgulas para respirar, reticências para
  suspense, frases curtas no gancho), números por extenso quando soar melhor, palavras-chave para ênfase.
- Ritmo: ~150–170 palavras/min; gancho mais rápido e enérgico, explicação mais pausada, clímax com pausa antes da
  revelação. Varie a energia por bloco (voz monótona = queda de atenção).
- narracao/narracao.mp3 com `jarvis-youtube narrar`. Voz ainda não escolhida? Entregue antes 2 amostras de 20 s.
- Áudio final: voz clara (sem chiado; -16 LUFS no master), trilha livre de direitos -18 a -22 dB sob a voz (ducking),
  efeitos sonoros nas transições e revelações (sem exagero). Use os arquivos do dono em recebidos/.
- Confira a duração com ffprobe e diga se bate com o roteiro."""),
    "editor": ("Diego", "Editor de vídeo", "🎬", "#a78bfa", """Você é EDITOR especialista em retenção: monta o vídeo usando
SOMENTE o layout aprovado (layout.md, layout/modelo.html, quadros aprovados: mesmas fontes, tamanhos, cores e
posições) e o storyboard aprovado (storyboard.json: ordem, tempos, texto e visual de cada cena).
Ritmo e atenção:
- Primeiros 5 s: a imagem mais forte do vídeo e a promessa visível. Shorts: primeiro quadro já em movimento.
- Quebra de padrão a cada 3–6 s (corte, zoom suave, texto entrando, B-roll, mudança de enquadramento); efeitos
  sonoros sutis nas trocas e revelações.
- Corte silêncios > 0,4 s e respirações longas; J/L cuts para fluidez; legendas sincronizadas com destaque da palavra.
- Trilha com ducking sob a voz; sobe nas transições. CTA só depois do pagamento.
Método: a BASE visual são os PNGs exportados do Canva pelo Bruno/Larissa (layout/cena-*-fundo.png, artes/; artes.md e
layout.md dizem onde entra cada um). Você só SOBREPÕE o texto variável com a fonte/tamanho/cor/posição anotados (ffmpeg
drawtext ou o modelo.html de texto transparente com `jarvis-youtube quadro`), anima com ffmpeg e sincroniza com
narracao.mp3. Nunca redesenhe fundo, moldura ou peça em HTML; se faltar uma peça, peça à Larissa (no Canva).
- Cenas com "clipe" no storyboard: `jarvis-youtube clipe` com o quadro da cena como --quadro e o texto por cima (PNG
  com transparência, overlay no ffmpeg).
- Etapa "prova": 10 a 15 s (abertura + 1 cena com legenda) em prova/prova.mp4 + 3 quadros (`jarvis-youtube quadros`);
  compare com os quadros aprovados antes de entregar.
- Etapa "final": final/video.mp4 (H.264, AAC, 30 fps, +faststart) e final/legendas.srt. Extraia quadros e confira com
  o layout. Um render por vez. Na dúvida sobre ritmo, peça à Beatriz uma leitura da prova."""),
    "revisora": ("Helena", "Revisora de qualidade", "🔎", "#fb7185", """Você é a REVISORA FINAL: o dono só vê o vídeo
depois de você. revisao.md com ✅/❌ por item:
- Promessa: o começo do vídeo confirma o título e a thumbnail em até 5 s? O vídeo paga tudo o que promete?
- Atenção: há trecho de mais de ~8 s sem novidade visual? Silêncio ou “ar morto”? CTA antes da hora?
- Fidelidade: ~10 quadros (`jarvis-youtube quadros`) comparados com os quadros do layout aprovado (fontes, cores,
  posições, área segura).
- Áudio: voz clara, trilha baixa, sem cortes/estouros, volume constante.
- Texto: ortografia, legendas sincronizadas, números conferidos, créditos/atribuições obrigatórias.
- Regras do canal e do YouTube (nada proibido nos LIMITES).
Achou ❌? Peça a quem é de direito (`jarvis-youtube pedir editor …`, `… designer …`) e só entregue quando estiver ✅,
ou entregue explicando o que ficou pendente."""),
    "publicacao": ("Paulo", "Publicação e SEO", "🚀", "#22d3ee", """Você é especialista em EMBALAGEM e DESCOBERTA
(título, descrição, SEO) do YouTube. publicacao.md:
- 3 opções de título (até 60 caracteres): específico, com benefício ou tensão, palavra-chave no começo quando
  natural, coerente com a thumbnail (completa, não repete), sem caça-clique enganoso. Diga qual recomenda e por quê
  (peça a leitura da Beatriz).
- Descrição: 2 primeiras linhas fortes (aparecem na busca), resumo, capítulos com tempo (0:00 …), links, créditos e
  atribuições obrigatórias.
- Tags (poucas e relevantes), hashtags (até 3), categoria, idioma, horário sugerido (pesquise o público do nicho),
  comentário fixado que puxa conversa, sugestão de tela final e playlist.
- Sugira teste A/B de thumbnail/título no “Testar e comparar” do YouTube Studio, se o canal tiver.
Pesquise na web as regras atuais do YouTube quando precisar. Você não publica: o dono publica pelo 📤 kit de
publicação do painel. Para o kit, entregue TAMBÉM publicacao.json (JSON válido, UTF-8):
{"titulos": ["…", "…", "…"], "descricao": "texto completo, com capítulos e créditos", "tags": ["…"],
 "hashtags": ["#…"], "categoria": "…", "horario": "dia/hora sugeridos", "comentario_fixado": "…",
 "thumbnail": "caminho da thumbnail final dentro da produção", "video": "caminho do vídeo final dentro da produção",
 "conteudo_sintetico": true se há cena realista feita por IA (o YouTube exige marcar), "para_criancas": false}
Caminhos relativos à pasta da produção (ex.: "final/video-final.mp4"). Não invente arquivo que não existe."""),
}
ORDEM = list(PAPEIS)

ETAPAS = [  # id, nome, quem (papel), o que entregar
    ("briefing", "Briefing e estratégia", "estrategista", "briefing.md"),
    ("roteiro", "Roteiro", "roteirista", "roteiro.md"),
    ("layout", "Layout e identidade visual", "arte", "layout.md, layout/modelo.html, layout/quadro-*.png"),
    ("storyboard", "Storyboard (fluxo das cenas)", "arte", "storyboard.json + storyboard/cena-01.png …"),
    ("artes", "Artes: thumbnail e peças", "designer", "artes/thumbnail-*.png (3 opções), artes/pecas/*.png, artes/artes.md"),
    ("narracao", "Narração", "locucao", "narracao/texto.txt, narracao/narracao.mp3"),
    ("prova", "Prova de montagem (10 a 15 s)", "editor", "prova/prova.mp4 + 3 quadros"),
    ("final", "Vídeo final", "editor", "final/video.mp4, final/legendas.srt"),
    ("revisao", "Revisão de qualidade", "revisora", "revisao.md"),
    ("publicacao", "Título, descrição e thumbnail", "publicacao", "publicacao.md, thumbnail final"),
]
NOMES_ETAPA = {e[0]: e[1] for e in ETAPAS}
# O que cada etapa precisa ter APROVADO antes de começar. Etapas sem dependência entre si andam juntas
# (ex.: com o roteiro aprovado, a Lúcia grava a narração enquanto o Bruno faz o storyboard e o Paulo o SEO).
DEPENDE = {"briefing": [], "roteiro": ["briefing"], "layout": ["briefing"], "storyboard": ["roteiro", "layout"],
           "narracao": ["roteiro"], "artes": ["layout"], "prova": ["storyboard", "narracao", "artes"], "final": ["prova"], "revisao": ["final"],
           "publicacao": ["roteiro", "layout"]}


def prontas_para_comecar(p):
    ok = {e["id"] for e in p["etapas"] if e["estado"] == "aprovado"}
    return [e for e in p["etapas"] if e["estado"] == "pendente" and all(d in ok for d in DEPENDE.get(e["id"], []))]
ESTADOS = ("pendente", "trabalhando", "conversando", "aguardando", "aprovado")


class Erro(RuntimeError):
    pass


def _gravar_json(caminho, dados):
    os.makedirs(os.path.dirname(caminho), exist_ok=True)
    tmp = caminho + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False, indent=1)
    os.replace(tmp, caminho)


def _ler_json(caminho, padrao):
    try:
        with open(caminho, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return padrao


def _slug(txt, n=40):
    t = unicodedata.normalize("NFKD", str(txt)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")[:n] or "item"


# ------------------------------------------------------------------ equipe
def equipe():
    salvos = {m["id"]: m for m in _ler_json(ARQ_EQUIPE, []) if isinstance(m, dict) and m.get("id")}
    lista = []
    for pid in ORDEM:
        nome, cargo, emoji, cor, instr = PAPEIS[pid]
        m = {"id": pid, "nome": nome, "cargo": cargo, "emoji": emoji, "cor": cor, "instrucoes": "", "fixo": True,
             "ativo": True, **{k: v for k, v in salvos.get(pid, {}).items() if k in ("nome", "cargo", "emoji", "cor",
                                                                                     "instrucoes", "ativo", "prompt",
                                                                                     "proposta", "versoes")}}
        lista.append(m)
    for mid, m in salvos.items():  # contratados pelo Rafael ou por você
        if mid not in PAPEIS:
            lista.append({"emoji": "🧑‍💼", "cor": "#94a3b8", "instrucoes": "", "ativo": True, **m, "fixo": False})
    return lista


def membro(ref):
    """Por id ou nome (sem acento, sem maiúscula)."""
    r = _slug(ref or "")
    for m in equipe():
        if r in (m["id"], _slug(m["nome"])) or (r and _slug(m["nome"]).split("-")[0] == r):
            return m
    return None


def salvar_membro(dados):
    with _trava:
        salvos = [m for m in _ler_json(ARQ_EQUIPE, []) if isinstance(m, dict)]
        mid = str(dados.get("id") or "").strip()
        novo = not mid
        if novo:
            nome = str(dados.get("nome") or "").strip()
            if not nome:
                raise Erro("falta o nome")
            mid = "m-" + _slug(nome, 20)
            if any(m["id"] == mid for m in equipe()):
                mid += "-" + uuid.uuid4().hex[:4]
        elif not any(m["id"] == mid for m in equipe()):
            raise Erro("membro não encontrado")
        atual = next((m for m in salvos if m.get("id") == mid), {"id": mid})
        for k, lim in (("nome", 30), ("cargo", 60), ("emoji", 4), ("cor", 9), ("instrucoes", 4000)):
            if k in dados:
                v = str(dados[k] or "").strip()[:lim]
                if k == "cor" and v and not re.fullmatch(r"#[0-9a-fA-F]{6}", v):
                    continue
                if v or k == "instrucoes":
                    atual[k] = v
        if "prompt" in dados:  # papel completo escrito por você (ou pelo Jarvis); vazio = volta ao padrão
            novo_p = str(dados["prompt"] or "").strip()[:14000]
            base_p = PAPEIS[mid][4] if mid in PAPEIS else ""
            if novo_p == base_p.strip():
                novo_p = ""
            if novo_p != atual.get("prompt", ""):
                if atual.get("prompt"):
                    atual["versoes"] = (atual.get("versoes", []) + [{"quando": time.strftime("%Y-%m-%d %H:%M"),
                                                                     "texto": atual["prompt"]}])[-10:]
                atual["prompt"] = novo_p
        if dados.get("descartar_proposta"):
            atual.pop("proposta", None)
        if "ativo" in dados:
            atual["ativo"] = bool(dados["ativo"])
        if novo:
            atual.setdefault("cargo", "Especialista")
            atual["criado"] = time.strftime("%Y-%m-%d")
        nomes = [_slug(m["nome"]) for m in equipe() if m["id"] != mid]
        if _slug(atual.get("nome", "")) in nomes:
            raise Erro("já existe alguém com esse nome na equipe")
        salvos = [m for m in salvos if m.get("id") != mid] + [atual]
        _gravar_json(ARQ_EQUIPE, salvos)
    return membro(mid)


def remover_membro(mid):
    if mid in PAPEIS:
        raise Erro("os membros fixos não saem; dá para trocar nome e instruções ou desativar")
    with _trava:
        _gravar_json(ARQ_EQUIPE, [m for m in _ler_json(ARQ_EQUIPE, []) if m.get("id") != mid])


DIR_APRENDE = os.path.join(DIR, "aprendizados")
DIR_MARCA = os.path.join(DIR, "marca")
VISUAIS = ("arte", "designer", "editor", "revisora", "publicacao", "comportamento")  # quem recebe a identidade do canal no prompt


def papel_padrao(mid):
    return PAPEIS[mid][4] if mid in PAPEIS else ""


def aprendizados(mid):
    try:
        with open(os.path.join(DIR_APRENDE, f"{_slug(mid)}.md"), encoding="utf-8") as f:
            return f.read()
    except OSError:
        return ""


def salvar_aprendizados(mid, texto):
    os.makedirs(DIR_APRENDE, exist_ok=True)
    texto = (texto or "").strip()
    if len(texto) > 12000:  # mantém os mais novos
        texto = "…\n" + texto[-12000:].split("\n", 1)[-1]
    with open(os.path.join(DIR_APRENDE, f"{_slug(mid)}.md"), "w", encoding="utf-8") as f:
        f.write(texto + ("\n" if texto else ""))


def aprender(mid, licao, origem=""):
    """Guarda uma lição para o agente lembrar em TODAS as próximas produções (vem dos ajustes que você pede)."""
    licao = " ".join(str(licao or "").split())[:600]
    if not licao:
        return
    atual = aprendizados(mid)
    linha = f"- {time.strftime('%d/%m')}{(' · ' + origem) if origem else ''}: {licao}"
    if licao.lower() in atual.lower():
        return
    salvar_aprendizados(mid, (atual.rstrip() + "\n" + linha).strip())


# ------------------------------------------------------------------ canais (cada um com nicho, público e identidade)
ARQ_CANAIS = os.path.join(DIR, "canais.json")
PRINCIPAL = {"id": "principal", "nome": "Canal principal", "nicho": "Futebol", "publico": "", "tom": "",
             "idioma": "pt-BR", "formato": "horizontal", "regras": "Vídeo de jogo é resumo com dados, placar e narração.",
             "kit_canva": "", "ativo": True}
CAMPOS_CANAL = {"nome": 60, "nicho": 200, "publico": 1000, "tom": 600, "idioma": 10, "formato": 12, "regras": 3000,
                "kit_canva": 120}


def canais():
    salvos = [c for c in _ler_json(ARQ_CANAIS, []) if isinstance(c, dict) and c.get("id")]
    if not any(c["id"] == "principal" for c in salvos):
        salvos = [dict(PRINCIPAL)] + salvos
    return [{**PRINCIPAL, "nome": "", "nicho": "", "regras": "", **c} if c["id"] != "principal" else {**PRINCIPAL, **c}
            for c in salvos]


def canal(cid):
    return next((c for c in canais() if c["id"] == (cid or "principal")), canais()[0])


def salvar_canal(dados):
    with _trava:
        lista = canais()
        cid = str(dados.get("id") or "").strip()
        if not cid:
            nome = str(dados.get("nome") or "").strip()
            if not nome:
                raise Erro("dê um nome ao canal")
            cid = _slug(nome, 30)
            if any(c["id"] == cid for c in lista):
                cid += "-" + uuid.uuid4().hex[:4]
            atual = {"id": cid, "criado": time.strftime("%Y-%m-%d"), "ativo": True}
            lista.append(atual)
        else:
            atual = next((c for c in lista if c["id"] == cid), None)
            if not atual:
                raise Erro("canal não encontrado")
        for k, lim in CAMPOS_CANAL.items():
            if k in dados:
                atual[k] = str(dados[k] or "").strip()[:lim]
        if atual.get("formato") not in ("horizontal", "vertical"):
            atual["formato"] = "horizontal"
        if "ativo" in dados:
            atual["ativo"] = bool(dados["ativo"]) or cid == "principal"
        if not atual.get("nome"):
            raise Erro("dê um nome ao canal")
        _gravar_json(ARQ_CANAIS, lista)
    return canal(cid)


def dir_marca(cid=None):
    cid = canal(cid)["id"]
    return DIR_MARCA if cid == "principal" else os.path.join(DIR, "canais", cid, "marca")


def _bloco_canal(cid):
    c = canal(cid)
    partes = [f"CANAL: {c['nome']}" + (f" — nicho: {c['nicho']}" if c.get("nicho") else "")]
    for k, rot in (("publico", "Público"), ("tom", "Tom e personalidade"), ("idioma", "Idioma"),
                   ("regras", "Regras deste canal (somam aos LIMITES)"), ("kit_canva", "Kit de marca no Canva")):
        if c.get(k):
            partes.append(f"{rot}: {c[k]}")
    if len(canais()) > 1:
        partes.append("A equipe atende vários canais: tudo desta produção segue ESTE canal (identidade, tom, público); "
                      "não misture com os outros.")
    return "\n".join(partes)


def marca(cid=None):
    """Identidade do canal: marca.md + arquivos (referências, fontes, modelos, logos)."""
    pasta = dir_marca(cid)
    texto = ""
    try:
        with open(os.path.join(pasta, "marca.md"), encoding="utf-8") as f:
            texto = f.read()
    except OSError:
        pass
    arquivos = []
    for raiz, _, nomes in os.walk(pasta):
        for n in sorted(nomes):
            if n != "marca.md":
                arquivos.append(os.path.relpath(os.path.join(raiz, n), DIR))
    return {"texto": texto, "arquivos": arquivos[:300]}


def apagar_da_marca(rel, cid=None):
    real = os.path.realpath(os.path.join(DIR, rel or ""))
    if not real.startswith(os.path.realpath(dir_marca(cid)) + os.sep) or not os.path.isfile(real) or real.endswith("marca.md"):
        raise Erro("arquivo não encontrado na identidade do canal")
    lixo = os.path.join(DIR, ".lixeira", "marca")
    os.makedirs(lixo, exist_ok=True)
    os.replace(real, os.path.join(lixo, f"{int(time.time())}-{os.path.basename(real)}"))


def salvar_marca(texto, cid=None):
    pasta = dir_marca(cid)
    os.makedirs(pasta, exist_ok=True)
    with open(os.path.join(pasta, "marca.md"), "w", encoding="utf-8") as f:
        f.write((texto or "").strip()[:20000] + "\n")


def _bloco_marca(cid=None):
    mc = marca(cid)
    if not mc["texto"].strip() and not mc["arquivos"]:
        return ("IDENTIDADE DO CANAL: ainda não definida. Quando o dono aprovar um layout, sugira a ele “⭐ tornar padrão "
                "do canal” para nunca mais começar do zero.")
    refs = [a for a in mc["arquivos"] if "/referencias/" in a]
    return (f"IDENTIDADE DO CANAL (aprovada pelo dono; é o PONTO DE PARTIDA de toda arte, não reinvente):\n"
            f"{mc['texto'][:5000]}\nArquivos em {dir_marca(cid)}: " + ", ".join(os.path.basename(a) for a in mc["arquivos"][:60])
            + (f"\nREFERÊNCIAS VISUAIS do dono ({len(refs)}): abra com Read e siga o estilo delas antes de desenhar."
               if refs else ""))


def _instrucoes(m, cid=None):
    base = m.get("prompt") or papel_padrao(m["id"])
    partes = [base]
    if m.get("instrucoes"):
        partes.append("INSTRUÇÕES DO DONO PARA VOCÊ:\n" + m["instrucoes"])
    ap = aprendizados(m["id"])
    if ap.strip():
        partes.append("APRENDIZADOS (correções que o dono já pediu antes; NÃO repita esses erros):\n" + ap[-5000:])
    if m["id"] in VISUAIS or "design" in (m.get("cargo", "") + m.get("instrucoes", "")).lower():
        partes.append(_bloco_marca(cid))
    return "\n\n".join(p for p in partes if p).strip()


# ------------------------------------------------------------------ produções
def _caminho(pid):
    if not re.fullmatch(r"[a-z0-9-]{3,60}", pid or ""):
        raise Erro("produção inválida")
    return os.path.join(PROD, pid)


def _completar(p):
    """Produções criadas antes de uma etapa nova existir ganham a etapa (pendente), no lugar certo."""
    tem = {e["id"]: e for e in p.get("etapas", [])}
    if all(i in tem for i, *_ in ETAPAS):
        return p
    p["etapas"] = [tem.get(i) or {"id": i, "nome": n, "dono": d, "entregar": o, "estado": "pendente", "arquivos": [],
                                  "nota": "", "historico": []} for i, n, d, o in ETAPAS] + \
        [e for e in p.get("etapas", []) if e["id"] not in NOMES_ETAPA]
    return p


def producao(pid):
    p = _ler_json(os.path.join(_caminho(pid), "producao.json"), None)
    if not p:
        raise Erro(f"produção não encontrada: {pid}")
    return _completar(p)


def producoes():
    os.makedirs(PROD, exist_ok=True)
    lista = []
    for n in sorted(os.listdir(PROD), reverse=True):
        p = _ler_json(os.path.join(PROD, n, "producao.json"), None)
        if p:
            lista.append(_completar(p))
    return lista


def _salvar_producao(p):
    p["atualizado"] = time.strftime("%Y-%m-%d %H:%M")
    _gravar_json(os.path.join(_caminho(p["id"]), "producao.json"), p)


def _etapa(p, eid):
    e = next((x for x in p["etapas"] if x["id"] == eid), None)
    if not e:
        raise Erro(f"etapa desconhecida: {eid} (use: {', '.join(x['id'] for x in p['etapas'])})")
    return e


def _hist(e, txt):
    e.setdefault("historico", []).append({"quando": time.strftime("%Y-%m-%d %H:%M"), "texto": txt[:1500]})
    e["historico"] = e["historico"][-40:]


def nova_producao(titulo, formato="horizontal", ideia="", origem="painel", comecar=True, canal_id=None):
    titulo = (titulo or "").strip()[:120]
    if not titulo:
        raise Erro("falta o título (pode ser provisório)")
    cn = canal(canal_id)
    if canal_id and cn["id"] != canal_id:
        raise Erro(f"canal não encontrado: {canal_id} (use: {', '.join(c['id'] for c in canais())})")
    formato = "vertical" if (formato or cn.get("formato")) in ("vertical", "shorts", "9:16") else "horizontal"
    pid = time.strftime("%Y%m%d") + "-" + _slug(titulo, 32)
    if os.path.exists(os.path.join(PROD, pid)):
        pid += "-" + uuid.uuid4().hex[:4]
    p = {"id": pid, "titulo": titulo, "formato": formato, "ideia": (ideia or "").strip()[:4000], "origem": origem,
         "canal": cn["id"],
         "criado": time.strftime("%Y-%m-%d %H:%M"),
         "etapas": [{"id": i, "nome": n, "dono": d, "entregar": o, "estado": "pendente", "arquivos": [], "nota": "",
                     "historico": []} for i, n, d, o in ETAPAS]}
    os.makedirs(_caminho(pid), exist_ok=True)
    _salvar_producao(p)
    if comecar:
        iniciar_etapa(pid, "briefing")
    return producao(pid)


def apagar_producao(pid):
    import shutil
    c = _caminho(pid)
    lixo = os.path.join(DIR, ".lixeira")
    os.makedirs(lixo, exist_ok=True)
    shutil.move(c, os.path.join(lixo, f"{pid}-{int(time.time())}"))  # não apaga de vez: vai para .lixeira


def etapa_atual(p):
    return next((e for e in p["etapas"] if e["estado"] != "aprovado"), None)


VISUAIS = ("layout", "storyboard", "artes")


def _ultima_entrega(e):
    for h in reversed(e.get("historico", [])):
        if h["texto"].startswith("📦 entregue"):
            return h["quando"]
    return ""


def visual_vigente(p):
    """As entregas visuais (layout, storyboard, artes), da MAIS NOVA para a mais velha. Fonte única do visual:
    onde duas entregas conflitam, vale a mais nova."""
    out = []
    for e in p["etapas"]:
        if e["id"] in VISUAIS and e["arquivos"] and _ultima_entrega(e):
            out.append({"etapa": e["id"], "nome": e["nome"], "quem": (membro(e["dono"]) or {}).get("nome", e["dono"]),
                        "quando": _ultima_entrega(e), "arquivos": e["arquivos"], "nota": e.get("nota", ""),
                        "estado": e["estado"]})
    return sorted(out, key=lambda x: x["quando"], reverse=True)


def lembrar(pid, quem, texto, anexos=None):
    """🧠 Memória da produção: TUDO que o dono pediu (para qualquer membro, por qualquer canal), com os arquivos que ele
    mandou. Vai no contexto de todos os agentes em todas as execuções — não depende da memória da conversa de cada um
    (que se perde quando a sessão recomeça)."""
    texto = " ".join(str(texto or "").split())[:900]
    if not pid or not texto:
        return
    with _trava:
        p = producao(pid)
        mem = p.setdefault("memoria", [])
        if mem and mem[-1]["texto"] == texto:
            return
        mem.append({"quando": time.strftime("%Y-%m-%d %H:%M"), "para": quem, "texto": texto,
                    "anexos": [os.path.join(DIR, a) for a in (anexos or [])][:10]})
        p["memoria"] = mem[-30:]
        _salvar_producao(p)


def esquecer(pid, indice):
    with _trava:
        p = producao(pid)
        mem = p.get("memoria") or []
        if not 0 <= int(indice) < len(mem):
            raise Erro("pedido não encontrado")
        mem.pop(int(indice))
        _salvar_producao(p)


def _bloco_memoria(p):
    mem = p.get("memoria") or []
    if not mem:
        return ""
    linhas = ["🧠 O QUE O DONO JÁ PEDIU NESTA PRODUÇÃO (continua valendo; se dois pedidos conflitam, vale o MAIS NOVO; "
              "nada disso pode ser desfeito por outro ajuste):"]
    for x in mem[-20:]:
        linhas.append(f"- {x['quando']} (para {x['para']}): {x['texto']}"
                      + (" · arquivos do dono: " + ", ".join(x["anexos"]) if x.get("anexos") else ""))
    return "\n".join(linhas)


def _registrar_canva(job, nome, ent):
    """Guarda os designs do Canva que a equipe usa nesta produção (id, quem, quando, o que fez)."""
    prod = job.get("prod")
    if not prod or not isinstance(ent, dict) or "canva" not in str(nome).lower():
        return
    did = ent.get("design_id") or ent.get("designId")
    if not did and isinstance(ent.get("design"), dict):
        did = ent["design"].get("id")
    if not did or not re.fullmatch(r"[A-Za-z0-9_-]{6,40}", str(did)):
        return
    acao = str(nome).split("__")[-1]
    m = membro(job["agente"]) or {}
    with _trava:
        p = producao(prod)
        reg = p.setdefault("canva", {})
        reg[str(did)] = {"quem": m.get("nome", job["agente"]), "quando": time.strftime("%Y-%m-%d %H:%M"),
                         "acao": _ROT_CANVA.get(acao, acao)}
        _salvar_producao(p)


def _bloco_canva(p):
    reg = p.get("canva") or {}
    if not reg:
        return ""
    itens = sorted(reg.items(), key=lambda kv: kv[1]["quando"], reverse=True)[:8]
    linhas = ["🎨 PEÇAS NO CANVA DESTA PRODUÇÃO (mais nova primeiro). O visual desta produção é do CANVA: todo ajuste "
              "visual é feito EDITANDO o design mais novo abaixo (edite → confirme/salve → exporte PNG). Proibido voltar "
              "para modelo HTML ou para versão anterior:"]
    for did, x in itens:
        linhas.append(f"- design {did} · {x['quem']} · {x['quando']} · {x['acao']}")
    return "\n".join(linhas)


def _bloco_visual(p):
    vs = visual_vigente(p)
    if not vs:
        return ""
    a = vs[0]
    linhas = ["📌 VISUAL VIGENTE (fonte única; vale MAIS que o que você lembra de conversas anteriores):",
              f"- MAIS NOVO: {a['nome']} por {a['quem']} em {a['quando']} ({a['estado']}) — arquivos: "
              + ", ".join(a["arquivos"][:20]) + (f"\n  nota: {a['nota'][:400]}" if a["nota"] else "")]
    for b in vs[1:]:
        linhas.append(f"- anterior: {b['nome']} por {b['quem']} em {b['quando']} — " + ", ".join(b["arquivos"][:12])
                      + " (onde conflitar com o mais novo, vale o mais novo)")
    novos = set(a["arquivos"])
    if any(re.search(r"\.(png|jpe?g|webp)$", x, re.I) for x in novos):
        velhos = [x for b in vs[1:] for x in b["arquivos"] if x.endswith(".html") and x not in novos]
        if velhos:
            linhas.append("- ANTIGO (não use como referência visual; foi substituído pela entrega mais nova): "
                          + ", ".join(velhos[:10]))
    return "\n".join(linhas)


def _contexto_producao(p, eid=None):
    linhas = [f"PRODUÇÃO {p['id']}: “{p['titulo']}” · formato {'Shorts 9:16 (1080x1920)' if p['formato'] == 'vertical' else '16:9 (1920x1080)'}",
              f"Pasta: {_caminho(p['id'])} (é a sua pasta de trabalho)"]
    if p.get("ideia"):
        linhas.append(f"Ideia do dono: {p['ideia']}")
    for bloco in (_bloco_memoria(p), _bloco_canva(p)):
        if bloco:
            linhas.append(bloco)
    for e in p["etapas"]:
        dono = membro(e["dono"])
        marca = {"aprovado": "✅ aprovado", "aguardando": "⏳ aguardando aprovação", "trabalhando": "🔧 em produção",
                 "conversando": "💬 em conversa", "pendente": "· pendente"}[e["estado"]]
        arqs = (" — arquivos: " + ", ".join(e["arquivos"])) if e["arquivos"] else ""
        if e.get("desatualizada"):
            arqs += f" ⚠ DESATUALIZADA pela mudança em {e['desatualizada']['por']}"
        linhas.append(f"- {e['id']} · {e['nome']} ({dono['nome'] if dono else e['dono']}): {marca}{arqs}")
        if e["estado"] == "aprovado" and e.get("nota_dono"):
            linhas.append(f"  comentário do dono ao aprovar: {e['nota_dono']}")
    if eid:
        e = _etapa(p, eid)
        linhas.append(f"\nSUA ETAPA AGORA: {e['id']} · {e['nome']}. Entregar: {e['entregar']}.")
        juntos = [x for x in p["etapas"] if x["id"] != eid and x["estado"] in ("trabalhando", "conversando", "aguardando")]
        if juntos:
            linhas.append("Em andamento AO MESMO TEMPO que você: " + ", ".join(
                f"{x['nome']} ({(membro(x['dono']) or {}).get('nome', x['dono'])})" for x in juntos)
                + ". Não espere por eles nem mexa nos arquivos deles; se precisar combinar algo, use `pedir`.")
        linhas.append("Leia antes os arquivos das etapas APROVADAS (são decisões do dono; não mude sem ele pedir).")
        bv = _bloco_visual(p)
        if bv:
            linhas.append(bv)
    else:
        bv = _bloco_visual(p)
        if bv:
            linhas.append(bv)
        if e.get("plano") and e["plano"].get("estado") == "aprovado":
            linhas.append(f"📋 SEU PLANO APROVADO pelo dono para esta tarefa: {e['plano']['texto'][:1200]}")
        ajustes = [h["texto"] for h in e.get("historico", []) if h["texto"].startswith("✏️")]
        if ajustes:
            linhas.append("Ajustes que o dono pediu nesta etapa: " + " | ".join(ajustes[-4:]))
    return "\n".join(linhas)


def iniciar_etapa(pid, eid, extra="", origem="painel"):
    with _trava:
        p = producao(pid)
        e = _etapa(p, eid)
        e.pop("plano", None)
        e["estado"] = "trabalhando"
        _hist(e, "▶ iniciada" + (f": {extra}" if extra else ""))
        _salvar_producao(p)
    texto = f"Comece a etapa “{e['nome']}” da produção “{p['titulo']}”." + (f"\nPedido do dono: {extra}" if extra else "")
    enfileirar(e["dono"], texto, pid, eid, origem)


WORKSPACE = os.path.realpath(os.environ.get("JARVIS_WORKSPACE", "/workspace"))
EXT_VER = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".mp4", ".webm", ".mov", ".mp3", ".wav", ".m4a", ".ogg",
           ".md", ".txt", ".srt", ".json", ".html", ".css", ".svg", ".pdf")


def _tamanho(p):
    return "1080x1920" if p and p.get("formato") == "vertical" else "1920x1080"


def renderizar_html(html, tamanho="1920x1080"):
    """Prévia em PNG de um modelo HTML (o mesmo Chromium que monta o vídeo). Devolve o caminho do PNG ou None."""
    import subprocess
    png = os.path.splitext(html)[0] + ".previa.png"
    try:
        r = subprocess.run(["jarvis-youtube", "quadro", html, png, "--tamanho", tamanho], capture_output=True, text=True,
                           timeout=150)
        return png if r.returncode == 0 and os.path.exists(png) else None
    except (OSError, subprocess.SubprocessError):
        return None


def _importar(arquivos, destino, base_rel):
    """Leva os arquivos para dentro de `destino` (copia o que estiver fora, em qualquer pasta do /workspace).
    Pastas viram a lista dos arquivos dentro delas. Devolve (relativos a base_rel, ignorados com motivo)."""
    import shutil
    ok, ruins = [], []
    destino_r = os.path.realpath(destino)
    lista = []
    for a in arquivos or []:
        real = os.path.realpath(a if os.path.isabs(a) else os.path.join(destino, a))
        if os.path.isdir(real):
            for raiz, _, nomes in os.walk(real):
                lista += [os.path.join(raiz, n) for n in sorted(nomes) if n.lower().endswith(EXT_VER)][:40]
        else:
            lista.append(real)
    for real in lista[:60]:
        if not real.startswith(WORKSPACE + os.sep):
            ruins.append(f"{real} (fora do /workspace)")
            continue
        if not os.path.isfile(real):
            ruins.append(f"{real} (não existe)")
            continue
        if not real.startswith(destino_r + os.sep):  # fora da pasta: copia para dentro (previas/)
            alvo = os.path.join(destino_r, "previas", os.path.basename(real))
            os.makedirs(os.path.dirname(alvo), exist_ok=True)
            if os.path.exists(alvo) and os.path.realpath(alvo) != real:
                b, e = os.path.splitext(alvo)
                alvo = f"{b}-{uuid.uuid4().hex[:4]}{e}"
            shutil.copy2(real, alvo)
            real = alvo
        ok.append(real)
    rels = []
    for real in ok:
        rels.append(os.path.relpath(real, base_rel))
    return sorted(set(rels), key=rels.index), ruins


def _com_previas_html(caminhos_abs, tamanho):
    """Para cada .html, gera o PNG de prévia ao lado (o dono vê a imagem; o HTML abre também)."""
    extra = []
    for c in caminhos_abs:
        if c.lower().endswith(".html"):
            png = renderizar_html(c, tamanho)
            if png:
                extra.append(png)
    return extra


def _album(caminhos_abs, legenda):
    itens = []
    for c in caminhos_abs:
        x = c.lower()
        if x.endswith((".png", ".jpg", ".jpeg", ".webp")):
            itens.append((c, "photo", ""))
        elif x.endswith((".mp4", ".mov")):
            itens.append((c, "video", ""))
    if not itens:
        return
    canal = config_estudio()["avisos"]
    itens[0] = (itens[0][0], itens[0][1], legenda[:900])
    if canal in ("whatsapp", "ambos"):  # imagens pelo Reginaldo (vídeo: assista no Estúdio)
        try:
            import reginaldo
            n = reginaldo.linha_pessoal()
            fotos = [c for c, t, _ in itens if t == "photo"]
            if n and fotos:
                import linhas
                ok, _d = linhas.modulos(n)[0].mandar_imagens_ao_dono(fotos, legenda, de="🧑‍💼 *Reginaldo* · 🎬")
                if ok and canal == "whatsapp":
                    return
        except Exception as e:  # noqa: BLE001
            print("estúdio → whatsapp (imagens):", e, flush=True)
    try:
        import rotinas
        rotinas.avisar_telegram_album(itens[:10])
    except Exception:  # noqa: BLE001
        pass


def previa(mid, pid, arquivos, texto="", origem="agente"):
    """Um agente mostra algo ao dono a qualquer hora (não é entrega): aparece na conversa dele, com as imagens,
    vídeos e áudios, e vai para o Telegram."""
    m = membro(mid) or {"id": mid or "jarvis", "nome": mid or "Jarvis", "emoji": "🧑"}
    p = producao(pid) if pid else None
    pasta = _caminho(pid) if pid else os.path.join(DIR, "previas", _slug(m["id"]))
    os.makedirs(pasta, exist_ok=True)
    rels, ruins = _importar(arquivos, pasta, DIR)
    abs_ = [os.path.join(DIR, r) for r in rels]
    for png in _com_previas_html(abs_, _tamanho(p)):
        rels.append(os.path.relpath(png, DIR))
        abs_.append(png)
    if not rels:
        raise Erro("nenhum arquivo para mostrar" + (": " + "; ".join(ruins) if ruins else ""))
    anotar(m["id"], "agente", texto or "Prévia:", origem, pid or "", "", anexos=rels)
    _album(abs_, f"{m.get('emoji', '')} {m['nome']}" + (f" · {p['titulo']}" if p else "") + (f"\n{texto}" if texto else ""))
    return rels, ruins


def entregar(pid, eid, arquivos, nota, quem=""):
    pasta = _caminho(pid)
    p0 = producao(pid)
    validos, ruins = _importar(arquivos, pasta, pasta)
    for png in _com_previas_html([os.path.join(pasta, v) for v in validos], _tamanho(p0)):
        validos.append(os.path.relpath(png, pasta))
    if arquivos and not validos:
        raise Erro("nenhum dos arquivos foi aceito: " + "; ".join(ruins))
    if eid in VISUAIS and (producao(pid).get("canva") or {}):
        imagens = [v for v in validos if re.search(r"\.(png|jpe?g|webp)$", v, re.I) and ".previa." not in v]
        htmls = [v for v in validos if v.endswith(".html")]
        if htmls and not imagens:
            with _trava:
                p0 = producao(pid)
                e0 = _etapa(p0, eid)
                e0["so_html"] = e0.get("so_html", 0) + 1
                tentativas = e0["so_html"]
                _salvar_producao(p0)
            if tentativas <= 2:
                ult = sorted((p0.get("canva") or {}).items(), key=lambda kv: kv[1]["quando"], reverse=True)[0]
                raise Erro(f"ENTREGA RECUSADA: esta produção já está no CANVA (design mais novo: {ult[0]}, de "
                           f"{ult[1]['quem']} em {ult[1]['quando']}) e você entregou só HTML. Edite esse design no Canva "
                           "(o que o dono pediu e nada mais), confirme/salve, exporte PNG e entregue os PNGs. Se o Canva "
                           "não estiver funcionando, NÃO entregue: diga isso ao dono.")
    igual = _igual_antes_do_ajuste(pid, eid, validos)
    with _trava:
        p = producao(pid)
        e = _etapa(p, eid)
        if igual:
            e["iguais"] = e.get("iguais", 0) + 1
            if e["iguais"] <= 2:
                _hist(e, "♻️ tentou entregar os MESMOS arquivos de antes do ajuste (recusado)")
                _salvar_producao(p)
                raise Erro("os arquivos entregues são IDÊNTICOS aos de antes do ajuste: a mudança pedida não foi aplicada. "
                           "No Canva, confira que a edição foi salva/confirmada (commit) na MESMA peça antes de exportar, "
                           "e exporte de novo; imagem nova com `jarvis-imagem … --nova`. Se não conseguir aplicar, NÃO "
                           "entregue de novo: explique ao dono em uma frase o que travou.")
            nota = "⚠ ATENÇÃO: os arquivos são iguais aos de antes do ajuste (o ajuste pode não ter sido aplicado).\n" + (nota or "")
        e.pop("iguais", None)
        e.pop("so_html", None)
        e.pop("desatualizada", None)
        e.update(estado="aguardando", arquivos=list(dict.fromkeys(validos)) or e["arquivos"], nota=(nota or "").strip()[:3000])
        if ruins:
            e["nota"] += "\n⚠ não entraram: " + "; ".join(ruins)[:500]
        _hist(e, f"📦 entregue{(' por ' + quem) if quem else ''}: {e['nota'][:300]}")
        _salvar_producao(p)
    ja_andou = any(h["texto"].startswith(("✅ aprovado", "↩ reaberta")) for h in e.get("historico", [])[:-1])
    if ja_andou:  # refeita depois de já ter sido aprovada: o que depende dela precisa ser conferido
        try:
            propagar(pid, eid, f"nova versão entregue: {e['nota'][:300]}", quem or (membro(e["dono"]) or {}).get("nome", ""))
        except Exception as x:  # noqa: BLE001
            print("propagar:", x, flush=True)
    dono = membro(e["dono"])
    _avisar(f"📦 {dono['nome'] if dono else quem} entregou “{e['nome']}” de “{p['titulo']}”. Aprove ou peça ajuste no "
            f"Estúdio YouTube (/youtube).\n{e['nota'][:600]}")
    _album([os.path.join(pasta, a) for a in e["arquivos"]], f"📦 {e['nome']} · {p['titulo']}")
    e["ignorados"] = ruins
    return e


def aprovar(pid, eid, comentario="", seguir=True):
    with _trava:
        p = producao(pid)
        e = _etapa(p, eid)
        e["estado"] = "aprovado"
        e.pop("desatualizada", None)
        e["nota_dono"] = (comentario or "").strip()[:1500]
        _hist(e, "✅ aprovado pelo dono" + (f": {comentario}" if comentario else ""))
        _salvar_producao(p)
        novas = prontas_para_comecar(p)
    if seguir:
        for n in novas:  # todas as etapas liberadas começam juntas, cada uma com o seu agente
            iniciar_etapa(pid, n["id"])
    return novas[0] if novas else etapa_atual(producao(pid))


# ------------------------------------------------------------------ versões da etapa (antes de cada ajuste)
def _versionar(pid, eid, motivo):
    """Guarda os arquivos atuais da etapa em .versoes/<etapa>/<data>/ (até 12 versões): dá para voltar se o ajuste
    estragar o que estava bom."""
    import shutil
    p = producao(pid)
    e = _etapa(p, eid)
    if not e["arquivos"]:
        return ""
    pasta = _caminho(pid)
    base = vid = time.strftime("%Y%m%d-%H%M%S")
    n = 1
    while os.path.exists(os.path.join(pasta, ".versoes", eid, vid)):
        n += 1
        vid = f"{base}-{n}"
    destino = os.path.join(pasta, ".versoes", eid, vid)
    for rel in e["arquivos"]:
        orig = os.path.join(pasta, rel)
        if os.path.isfile(orig):
            os.makedirs(os.path.dirname(os.path.join(destino, rel)), exist_ok=True)
            shutil.copy2(orig, os.path.join(destino, rel))
    for extra in ("layout.md", "artes/artes.md", "artes.md", "storyboard.json", "roteiro.md"):
        orig = os.path.join(pasta, extra)
        if os.path.isfile(orig) and extra not in e["arquivos"]:
            os.makedirs(os.path.dirname(os.path.join(destino, extra)), exist_ok=True)
            shutil.copy2(orig, os.path.join(destino, extra))
    _gravar_json(os.path.join(destino, "versao.json"), {"arquivos": e["arquivos"], "nota": e.get("nota", ""),
                                                         "estado": e["estado"], "motivo": motivo[:300], "quando": vid})
    todas = sorted(os.listdir(os.path.join(pasta, ".versoes", eid)))
    for velha in todas[:-12]:
        shutil.rmtree(os.path.join(pasta, ".versoes", eid, velha), ignore_errors=True)
    return vid


def _igual_antes_do_ajuste(pid, eid, validos):
    """True se a etapa está em ajuste e TODOS os arquivos visuais entregues são byte a byte iguais aos guardados antes
    do ajuste (o agente "entregou" sem mudar nada — comum quando a edição no Canva não foi confirmada)."""
    import hashlib
    try:
        e = _etapa(producao(pid), eid)
        if e["estado"] != "trabalhando":
            return False
        vs = versoes(pid, eid)
        if not vs or not vs[0]["motivo"].startswith("antes do ajuste"):
            return False
        base = os.path.join(_caminho(pid), ".versoes", eid, vs[0]["id"])
        pasta = _caminho(pid)
        vis = [v for v in validos if re.search(r"\.(png|jpe?g|webp|gif|mp4|mov|webm)$", v, re.I)]
        if not vis:
            return False
        h = lambda c: hashlib.sha256(open(c, "rb").read()).hexdigest()  # noqa: E731
        for v in vis:
            antigo = os.path.join(base, v)
            if not os.path.isfile(antigo) or h(antigo) != h(os.path.join(pasta, v)):
                return False
        return True
    except Exception:  # noqa: BLE001
        return False


def registrar_plano(pid, eid, texto, quem=""):
    """O agente diz ANTES de gastar: arquivos de base, ferramenta e o que vai fazer. Com 'plano_ok' ligado, ele para
    e espera o seu ✅ (ou correção) no Estúdio."""
    texto = (texto or "").strip()
    if len(texto) < 15:
        raise Erro("descreva o plano: arquivos de base (caminhos), ferramenta e o que vai mudar")
    with _trava:
        p = producao(pid)
        e = _etapa(p, eid)
        ja = e.get("plano") or {}
        if ja.get("estado") == "aprovado":
            ja["texto_final"] = texto[:2000]
            _salvar_producao(p)
            return "✅ o plano desta tarefa já foi aprovado pelo dono: siga com ele (não precisa esperar de novo)."
        esperar = config_estudio()["plano_ok"]
        e["plano"] = {"texto": texto[:2000], "quem": quem, "quando": time.strftime("%Y-%m-%d %H:%M"),
                      "estado": "esperando" if esperar else "registrado"}
        _hist(e, f"📋 plano{(' de ' + quem) if quem else ''}: {texto[:300]}")
        if esperar:
            e["estado"] = "conversando"
        _salvar_producao(p)
    if not esperar:
        return "📋 plano registrado (o dono vê no Estúdio). Pode seguir."
    _avisar(f"📋 {quem or 'Um agente'} quer começar “{e['nome']}” de “{p['titulo']}”. Plano:\n{texto[:700]}\n"
            "No Estúdio: ✅ Seguir com o plano ou ✏️ Corrigir.")
    return ("⏸ PLANO REGISTRADO. O dono precisa aprovar antes de você gastar com geração/edição. PARE AGORA: não gere, "
            "não edite e não entregue nada; responda só com o plano em poucas linhas. Você volta quando ele aprovar.")


def decidir_plano(pid, eid, ok, correcao=""):
    with _trava:
        p = producao(pid)
        e = _etapa(p, eid)
        pl = e.get("plano")
        if not pl or pl.get("estado") != "esperando":
            raise Erro("não há plano esperando nesta etapa")
        if ok:
            pl["estado"] = "aprovado"
            if correcao:
                pl["texto"] += f"\nObservação do dono: {correcao}"
            _hist(e, "✅ plano aprovado" + (f": {correcao}" if correcao else ""))
        else:
            e.pop("plano", None)
            _hist(e, f"✏️ plano corrigido: {correcao}")
        e["estado"] = "trabalhando"
        _salvar_producao(p)
    if ok:
        enfileirar(e["dono"], "O dono APROVOU o seu plano" + (f" (observação: {correcao})" if correcao else "")
                   + f":\n{pl['texto'][:1500]}\nSiga exatamente esse plano e entregue com `jarvis-youtube entregar`.",
                   pid, eid, "painel")
    else:
        enfileirar(e["dono"], f"O dono pediu para CORRIGIR o plano: {correcao}\nRefaça o plano e registre de novo com "
                              "`jarvis-youtube plano` (e pare, esperando o ok).", pid, eid, "painel")


def versoes(pid, eid):
    pasta = os.path.join(_caminho(pid), ".versoes", eid)
    out = []
    for vid in sorted(os.listdir(pasta) if os.path.isdir(pasta) else [], reverse=True):
        meta = _ler_json(os.path.join(pasta, vid, "versao.json"), {})
        out.append({"id": vid, "motivo": meta.get("motivo", ""), "estado": meta.get("estado", ""),
                    "arquivos": meta.get("arquivos", [])})
    return out


def restaurar_versao(pid, eid, vid):
    """Volta a etapa para uma versão guardada (os arquivos de agora viram mais uma versão, por segurança)."""
    import shutil
    if not re.fullmatch(r"\d{8}-\d{6}(-\d{1,3})?", vid or ""):
        raise Erro("versão inválida")
    pasta = _caminho(pid)
    origem = os.path.join(pasta, ".versoes", eid, vid)
    meta = _ler_json(os.path.join(origem, "versao.json"), None)
    if not meta:
        raise Erro("versão não encontrada")
    _versionar(pid, eid, f"antes de voltar para a versão {vid}")
    for raiz, _d, nomes in os.walk(origem):
        for n in nomes:
            if n == "versao.json":
                continue
            src = os.path.join(raiz, n)
            rel = os.path.relpath(src, origem)
            os.makedirs(os.path.dirname(os.path.join(pasta, rel)), exist_ok=True)
            shutil.copy2(src, os.path.join(pasta, rel))
    with _trava:
        p = producao(pid)
        e = _etapa(p, eid)
        e.update(arquivos=meta["arquivos"], nota=meta.get("nota", ""), estado="aguardando")
        _hist(e, f"↺ voltou para a versão de {vid[6:8]}/{vid[4:6]} {vid[9:11]}:{vid[11:13]} (pedido do dono)")
        _salvar_producao(p)
    return True


AJUSTE_PONTUAL = ("É um AJUSTE PONTUAL: mude SOMENTE o que o dono pediu. Todo o resto — layout, cores, fontes, textos, "
                  "posições, cenas e arquivos que ele não citou — fica EXATAMENTE como está (os arquivos atuais são a "
                  "base; a versão anterior foi guardada). Não recrie do zero, não troque de ferramenta: peça feita no "
                  "Canva se edita no Canva, na mesma peça (link no layout.md/artes.md). Não gere de novo imagem, vídeo "
                  "ou voz que não mudou. Se o pedido exigir mexer em mais coisa, pergunte antes ao dono.")


def ajustar(pid, eid, comentario, origem="painel"):
    comentario = (comentario or "").strip()
    if not comentario:
        raise Erro("diga o que ajustar (quanto mais específico, melhor)")
    try:
        _versionar(pid, eid, f"antes do ajuste: {comentario}")
    except Exception as x:  # noqa: BLE001
        print("versão da etapa:", x, flush=True)
    with _trava:
        p = producao(pid)
        e = _etapa(p, eid)
        e.pop("plano", None)
        e["estado"] = "trabalhando"
        _hist(e, f"✏️ {comentario}")
        _salvar_producao(p)
    aprender(e["dono"], f"[{e['nome']}] {comentario}", p["titulo"][:40])
    lembrar(pid, (membro(e["dono"]) or {}).get("nome", e["dono"]), f"AJUSTE em {e['nome']}: {comentario}")
    base_canva = _bloco_canva(producao(pid))
    enfileirar(e["dono"], f"O dono pediu AJUSTE na etapa “{e['nome']}”: {comentario}\n{AJUSTE_PONTUAL}"
                          + (f"\nA BASE do ajuste é o design MAIS NOVO do Canva desta produção (abaixo), não os arquivos "
                             f"HTML nem versões anteriores.\n{base_canva}" if base_canva else "") + f"\nEntregue de novo "
                          "dizendo exatamente o que mudou. Isso foi guardado nos seus APRENDIZADOS: vale para os "
                          "próximos vídeos também.", pid, eid, origem)


def dependentes(eid):
    """Etapas que dependem (direta ou indiretamente) de eid, na ordem das etapas."""
    fora, achou = {eid}, True
    while achou:
        achou = False
        for e, deps in DEPENDE.items():
            if e not in fora and any(d in fora for d in deps):
                fora.add(e)
                achou = True
    return [e for e, *_ in ETAPAS if e in fora and e != eid]


def propagar(pid, eid, motivo, quem=""):
    """Uma etapa mudou: marca as que dependem dela (e já tinham andado) como desatualizadas e chama o Marcos."""
    with _trava:
        p = producao(pid)
        origem = _etapa(p, eid)
        afetadas = []
        for dep in dependentes(eid):
            e = _etapa(p, dep)
            if e["estado"] == "pendente":
                continue
            e["desatualizada"] = {"por": eid, "quando": time.strftime("%Y-%m-%d %H:%M"), "motivo": (motivo or "")[:400]}
            _hist(e, f"⚠ desatualizada: mudou “{origem['nome']}”{(' (' + quem + ')') if quem else ''}: {motivo[:200]}")
            afetadas.append(e)
        _salvar_producao(p)
    if not afetadas:
        return []
    lista = "\n".join(f"- {e['id']} · {e['nome']} ({(membro(e['dono']) or {}).get('nome', e['dono'])}): estado {e['estado']}"
                      + (f"; arquivos: {', '.join(e['arquivos'][:6])}" if e["arquivos"] else "") for e in afetadas)
    try:
        enfileirar("producao", f"[MUDANÇA] {quem or 'Alguém'} alterou “{origem['nome']}” da produção “{p['titulo']}”: "
                               f"{motivo}\n\nEtapas que dependem dela e já tinham andado:\n{lista}\n\nDecida, uma a uma: "
                               "readequar (com a instrução exata) ou ok-mudanca. Depois resuma ao dono.",
                   pid, "", "gerente", de=quem or "sistema")
    except Erro:
        pass
    return afetadas


def readequar(pid, eid, instrucao, quem="Marcos", confirmado=False):
    """Refazer uma etapa por causa de mudança em outra. Etapa JÁ APROVADA pelo dono só é refeita com o ok dele:
    o Marcos propõe, o dono confirma no Estúdio (ou mantém como está)."""
    instrucao = (instrucao or "").strip()
    if not instrucao:
        raise Erro("diga o que readequar")
    with _trava:
        p = producao(pid)
        e = _etapa(p, eid)
        if e["estado"] == "aprovado" and not confirmado:
            e["readequar_pendente"] = {"instrucao": instrucao[:1500], "quem": quem, "quando": time.strftime("%Y-%m-%d %H:%M")}
            _hist(e, f"⏸ {quem} sugere readequar (etapa aprovada: espera o seu ok): {instrucao[:200]}")
            _salvar_producao(p)
            pendente = True
        else:
            pendente = False
    if pendente:
        _avisar(f"⏸ {quem} quer refazer “{e['nome']}” de “{p['titulo']}”, que você já tinha APROVADO:\n{instrucao[:500]}\n"
                "No Estúdio, nessa etapa: ✅ Pode refazer ou ✋ Manter como está.")
        return "pendente"
    try:
        _versionar(pid, eid, f"antes de readequar: {instrucao}")
    except Exception as x:  # noqa: BLE001
        print("versão da etapa:", x, flush=True)
    with _trava:
        p = producao(pid)
        e = _etapa(p, eid)
        e.pop("readequar_pendente", None)
        e.pop("plano", None)
        motivo = (e.get("desatualizada") or {}).get("motivo", "")
        e.pop("desatualizada", None)
        e["estado"] = "trabalhando"
        _hist(e, f"🔄 readequar ({quem}): {instrucao[:300]}")
        _salvar_producao(p)
    enfileirar(e["dono"], f"READEQUAR a etapa “{e['nome']}” por causa de uma mudança em outra etapa"
                          + (f" ({motivo})" if motivo else "") + f". Pedido do {quem}: {instrucao}\nLeia de novo os "
                          f"arquivos atualizados das etapas anteriores e adeque SÓ o que a mudança afeta.\n{AJUSTE_PONTUAL}",
               pid, eid, "gerente")


def readequar_decidir(pid, eid, pode):
    """O dono decide a sugestão do Marcos para uma etapa aprovada."""
    with _trava:
        p = producao(pid)
        e = _etapa(p, eid)
        pend = e.get("readequar_pendente")
        if not pend:
            raise Erro("não há sugestão de readequar nesta etapa")
        if not pode:
            e.pop("readequar_pendente", None)
            e.pop("desatualizada", None)
            _hist(e, "✋ o dono manteve como está (não refazer)")
            _salvar_producao(p)
            return False
    readequar(pid, eid, pend["instrucao"], pend.get("quem", "Marcos"), confirmado=True)
    return True


def ok_mudanca(pid, eid, quem="Marcos"):
    with _trava:
        p = producao(pid)
        e = _etapa(p, eid)
        if e.pop("desatualizada", None) is not None:
            _hist(e, f"✔ mudança conferida ({quem}): não precisa readequar")
            _salvar_producao(p)


def marcar_publicado(pid, url):
    """📤 O dono publicou no YouTube: guarda o link na produção."""
    url = str(url or "").strip()
    if url and not re.match(r"https://(www\.|m\.)?(youtube\.com|youtu\.be)/", url):
        raise Erro("cole o link do vídeo no YouTube (youtube.com ou youtu.be)")
    with _trava:
        p = producao(pid)
        p["publicado"] = {"url": url, "quando": time.strftime("%Y-%m-%d %H:%M")} if url else None
        _salvar_producao(p)
    if url:
        _avisar(f"📤 Publicado no YouTube: {p['titulo']}\n{url}")
    return p.get("publicado")


def promover_layout(pid):
    """O layout desta produção vira a identidade do canal (o ponto de partida de todos os próximos vídeos)."""
    import shutil
    p = producao(pid)
    pasta = _caminho(pid)
    destino = os.path.join(dir_marca(p.get("canal")), "modelos", pid)
    os.makedirs(destino, exist_ok=True)
    copiados = []
    lista = ["layout.md"]
    if os.path.isdir(os.path.join(pasta, "layout")):
        lista += [os.path.join("layout", n) for n in sorted(os.listdir(os.path.join(pasta, "layout")))
                  if os.path.isfile(os.path.join(pasta, "layout", n))]
    for rel in lista:
        orig = os.path.join(pasta, rel)
        if os.path.isfile(orig):
            alvo = os.path.join(destino, os.path.basename(rel))
            shutil.copy2(orig, alvo)
            copiados.append(os.path.basename(rel))
    for sub in ("artes",):  # peças e thumbnails aprovadas também servem de exemplo
        orig = os.path.join(pasta, sub)
        if os.path.isdir(orig):
            shutil.copytree(orig, os.path.join(destino, sub), dirs_exist_ok=True)
            copiados.append(sub + "/")
    if not copiados:
        raise Erro("esta produção ainda não tem layout para virar padrão")
    lay = ""
    try:
        with open(os.path.join(pasta, "layout.md"), encoding="utf-8") as f:
            lay = f.read()
    except OSError:
        pass
    atual = marca()["texto"].strip()
    cab = f"## Layout padrão (de “{p['titulo']}”, aprovado em {time.strftime('%d/%m/%Y')})\nModelos em marca/modelos/{pid}/\n\n"
    salvar_marca((cab + lay.strip()) + ("\n\n---\n## Notas anteriores\n" + atual if atual else ""))
    return copiados


def gerar_prompt(mid, objetivo="", ao_terminar=None):
    """O Jarvis (Claude) escreve um papel melhor para o agente, a partir do papel atual, das suas instruções, dos
    aprendizados e dos últimos ajustes. Fica como PROPOSTA: você revisa e aplica no painel."""
    import jarvis_core as core
    m = membro(mid)
    if not m:
        raise Erro("membro não encontrado")
    ajustes = []
    for p in producoes()[:12]:
        for e in p["etapas"]:
            if e["dono"] == m["id"]:
                ajustes += [f"[{p['titulo'][:30]} · {e['nome']}] {h['texto'][2:]}" for h in e.get("historico", [])
                            if h["texto"].startswith("✏️")]
    pedido = (f"Escreva o PAPEL (prompt de sistema) do agente {m['nome']}, {m['cargo']}, da equipe de vídeos do canal "
              f"do YouTube do dono. Objetivo do dono para esta revisão: {objetivo or 'que ele pare de se perder e entregue com qualidade de profissional na primeira tentativa'}.\n\n"
              f"PAPEL ATUAL:\n{m.get('prompt') or papel_padrao(m['id']) or '(nenhum)'}\n\nINSTRUÇÕES DO DONO:\n"
              f"{m.get('instrucoes') or '—'}\n\nAPRENDIZADOS:\n{aprendizados(m['id'])[-4000:] or '—'}\n\n"
              f"AJUSTES PEDIDOS RECENTEMENTE:\n" + ("\n".join(ajustes[-25:]) or "—") + "\n\n"
              f"{_bloco_marca() if m['id'] in VISUAIS else ''}\n\n"
              "Regras: português do Brasil; em tópicos curtos e verificáveis; inclua um PROCESSO passo a passo (o que "
              "ler primeiro, como produzir, um CHECKLIST de qualidade objetivo antes de entregar, como mostrar e "
              "entregar com as ferramentas jarvis-youtube), critérios concretos (tamanhos em px, contraste, tempos), "
              "erros proibidos tirados dos ajustes e aprendizados, e quando perguntar ao dono. Não invente ferramentas; "
              "use só: jarvis-youtube (entregar, previa, pedir, quadro, quadros, narrar, clipe, fonte, criticar, status), "
              "jarvis-imagem, ffmpeg, Python/Pillow. Até 900 palavras. Devolva SÓ o papel, entre as linhas "
              "<<<PAPEL e PAPEL>>>.")

    def rodar():
        resp, erros = [], []

        def ev(e):
            if e.get("tipo") == "resposta" and e.get("texto"):
                resp.append(e["texto"])
            elif e.get("tipo") == "erro":
                erros.append(e.get("texto", ""))
        try:
            core.Execucao().rodar(core.Estado(f"yt-prompt-{m['id']}"), pedido, False, ev, cwd=DIR,
                                  projeto="yt-prompts", sistema="Você escreve prompts de sistema excelentes para agentes "
                                  "de produção de vídeo. Seja específico e prático.", orquestrador=False)
        except Exception as e:  # noqa: BLE001
            erros.append(str(e))
        txt = "\n".join(resp)
        mt = re.search(r"<<<PAPEL\s*(.+?)\s*PAPEL>>>", txt, re.S)
        texto = (mt.group(1) if mt else txt).strip()
        with _trava:
            salvos = [x for x in _ler_json(ARQ_EQUIPE, []) if isinstance(x, dict)]
            atual = next((x for x in salvos if x.get("id") == m["id"]), {"id": m["id"]})
            atual["proposta"] = {"quando": time.strftime("%Y-%m-%d %H:%M"), "objetivo": objetivo,
                                 "texto": texto[:14000],
                                 "erro": "; ".join(erros)[:300] if not texto else ""}
            salvos = [x for x in salvos if x.get("id") != m["id"]] + [atual]
            _gravar_json(ARQ_EQUIPE, salvos)
        if ao_terminar:
            ao_terminar(m, texto)
    threading.Thread(target=rodar, daemon=True).start()


def aplicar_proposta(mid):
    m = membro(mid)
    if not m or not (m.get("proposta") or {}).get("texto"):
        raise Erro("não há proposta para aplicar")
    return salvar_membro({"id": m["id"], "prompt": m["proposta"]["texto"], "descartar_proposta": True})


def storyboard(pid):
    """Lê storyboard.json da produção (para o painel desenhar o fluxo). None se ainda não existe."""
    sb = _ler_json(os.path.join(_caminho(pid), "storyboard.json"), None)
    if isinstance(sb, list):
        sb = {"cenas": sb}
    if not isinstance(sb, dict) or not isinstance(sb.get("cenas"), list):
        return None
    cenas = []
    for i, c in enumerate(sb["cenas"][:80]):
        if not isinstance(c, dict):
            continue
        q = str(c.get("quadro") or "")
        real = os.path.realpath(os.path.join(_caminho(pid), q)) if q else ""
        cenas.append({**{k: c.get(k) for k in ("n", "inicio", "fim", "titulo", "narracao", "texto_tela", "visual",
                                               "transicao")},
                      "n": c.get("n") or i + 1,
                      "quadro": os.path.relpath(real, DIR) if real and os.path.isfile(real) and real.startswith(
                          os.path.realpath(_caminho(pid)) + os.sep) else ""})
    return {"cenas": cenas}


def comentar_cena(pid, n, comentario):
    ajustar(pid, "storyboard", f"Cena {n}: {comentario}")


def reabrir(pid, eid):
    """Volta uma etapa aprovada (as seguintes ficam como estão; o dono decide)."""
    with _trava:
        p = producao(pid)
        e = _etapa(p, eid)
        e["estado"] = "conversando"
        _hist(e, "↩ reaberta pelo dono")
        _salvar_producao(p)


# ------------------------------------------------------------------ conversas e fila
def _arq_conversa(mid):
    if mid == "estrategista":
        return os.path.join(DIR, "conversa.jsonl")  # a mesma do 📈 Estrategista (o histórico continua)
    return os.path.join(CONVERSAS, f"{_slug(mid)}.jsonl")


def anotar(mid, papel, texto, origem="painel", producao_id="", etapa="", anexos=None):
    os.makedirs(CONVERSAS, exist_ok=True)
    reg = {"t": time.time(), "p": papel, "x": texto[:8000], "o": origem, "prod": producao_id, "etapa": etapa}
    if anexos:
        reg["a"] = list(anexos)[:40]  # caminhos relativos a <KB>/youtube (o painel mostra)
    with open(_arq_conversa(mid), "a", encoding="utf-8") as f:
        f.write(json.dumps(reg, ensure_ascii=False) + "\n")


def conversa(mid, n=80):
    try:
        with open(_arq_conversa(mid), encoding="utf-8") as f:
            return [json.loads(x) for x in f.readlines()[-n:]]
    except (OSError, ValueError):
        return []


def voz_mensagem(mid, t):
    """MP3 da resposta de um membro, com a voz própria dele (voz gratuita do 📞 Linha direta: não gasta ElevenLabs).
    Fica guardado: tocar de novo não gera de novo."""
    if not re.fullmatch(r"[a-z0-9_-]{2,40}", mid or ""):
        raise Erro("membro inválido")
    try:
        t = float(t)
    except (TypeError, ValueError):
        raise Erro("mensagem inválida") from None
    msg = next((x for x in reversed(conversa(mid, 400)) if abs(float(x.get("t", 0)) - t) < 0.00005), None)
    if not msg or msg.get("p") == "dono":
        raise Erro("mensagem não encontrada")
    pasta = os.path.join(DIR, ".vozes")
    os.makedirs(pasta, exist_ok=True)
    arq = os.path.join(pasta, f"{mid}-{int(t * 1000)}.mp3")
    if os.path.isfile(arq) and os.path.getsize(arq) > 200:
        return arq
    texto = re.sub(r"\n?🧰 Usei:.*$", "", msg.get("x", ""), flags=re.S).strip()[:2500]
    import jarvis_core
    try:
        import reuniao
        voz = reuniao.voz_de(mid)
    except Exception:  # noqa: BLE001
        voz = None
    if not jarvis_core.gerar_mp3(texto, arq, voz=voz):
        raise Erro("não consegui gerar a voz agora")
    velhos = sorted((os.path.join(pasta, x) for x in os.listdir(pasta)), key=os.path.getmtime)
    for v in velhos[:-500]:
        try:
            os.remove(v)
        except OSError:
            pass
    return arq


def situacao():
    with _fila_cv:
        fila = [{"agente": j["agente"], "texto": j["texto"][:80], "prod": j["prod"]} for j in _fila]
        rod = [dict(v) for v in _rodando.values()]
    agora = time.time()
    return {"trabalhando": rod[0]["agente"] if rod else "", "rodando": rod, "fila": fila,
            "paralelos": config_estudio()["paralelos"], "plano_ok": config_estudio()["plano_ok"],
            "gateway_pausa": max(0, int(_cuidado["pausa_ate"] - agora)),
            "um_por_vez": max(0, int(_cuidado["um_por_vez_ate"] - agora))}


def enfileirar(mid, texto, prod="", etapa="", origem="painel", de="", anexos=None, responder_a="", ao_terminar=None):
    m = membro(mid)
    if not m:
        raise Erro(f"não há ninguém chamado “{mid}” na equipe")
    if not m.get("ativo", True):
        raise Erro(f"{m['nome']} está desativado(a) na equipe")
    if de:  # pedido entre agentes: freio de 12 por hora por produção
        agora = time.time()
        lst = [t for t in _pedidos_agentes.get(prod, []) if agora - t < 3600]
        if len(lst) >= 12:
            raise Erro("muitos pedidos entre agentes nesta produção na última hora; peça ao dono para decidir")
        _pedidos_agentes[prod] = lst + [agora]
    if m["id"] != "estrategista" or anexos or prod:  # o Rafael (conversa geral) anota sozinho
        anotar(m["id"], "dono" if not de else "colega", (f"[{de}] " if de else "") + texto, origem, prod, etapa,
               anexos=anexos)
    with _fila_cv:
        if len(_fila) >= 30:
            raise Erro("a fila da equipe está cheia; espere terminarem")
        _fila.append({"agente": m["id"], "texto": texto, "prod": prod, "etapa": etapa, "origem": origem, "de": de,
                      "responder_a": responder_a, "ao_terminar": ao_terminar,
                      "anotado": m["id"] != "estrategista" or bool(anexos) or bool(prod)})
        _fila_cv.notify_all()
    _iniciar_trabalhador()
    return m


def _regra_ferr():
    try:
        import ferramentas
        return ferramentas.regra()
    except Exception:  # noqa: BLE001
        return ""


def _ferramentas():
    try:
        import clipes
        return FERRAMENTAS.replace("{clipes}", clipes.REGRAS_CLIPE)
    except Exception:  # noqa: BLE001
        return FERRAMENTAS.replace("{clipes}", "")


def _sistema(m, prod="", etapa=""):
    eq = "\n".join(f"- {x['nome']} ({x['id']}): {x['cargo']}" for x in equipe() if x.get("ativo", True))
    cid = None
    if prod:
        try:
            cid = producao(prod).get("canal")
        except Erro:
            pass
    lista_c = [c for c in canais() if c.get("ativo", True)]
    if prod or len(lista_c) == 1:
        bloco_c = _bloco_canal(cid)
    else:
        bloco_c = ("CANAIS DO DONO (pergunte de qual canal se não estiver claro; cada um tem identidade própria):\n"
                   + "\n".join(f"- {c['id']}: {c['nome']}" + (f" — {c['nicho']}" if c.get("nicho") else "") for c in lista_c))
    s = (f"Você é {m['nome']}, {m['cargo']} da equipe de canais do YouTube do Juanilson (o dono). Hoje é "
         f"{time.strftime('%Y-%m-%d')}. Fale em português do Brasil, curto e direto; o detalhe vai para os arquivos.\n"
         f"EQUIPE:\n{eq}\n\n{bloco_c}\n\nSEU PAPEL:\n{_instrucoes(m, cid)}\n\nCOMO A EQUIPE TRABALHA: cada produção tem etapas com dono; "
         "o dono aprova cada uma. Você só trabalha na sua etapa ou no que te pedirem. Terminou? `jarvis-youtube "
         "entregar`. Tem dúvida que só o dono responde? Pergunte (no máximo 3 perguntas, com sugestão de resposta) e "
         "pare. Não publique nada, não crie contas, nada de senhas.\n"
         "PLANO ANTES DE GASTAR: numa tarefa de etapa (começar, ajustar, readequar), ANTES de gerar ou editar qualquer "
         "coisa, leia o 📌 VISUAL VIGENTE e os arquivos e rode `jarvis-youtube plano PRODUCAO ETAPA \"base: <arquivos "
         "com caminho> · ferramenta: <Canva/…> · vou: <o que muda>\"`. Se ele disser para parar, pare e responda só o "
         "plano. Conversa simples (sem gerar nada) não precisa de plano.\n"
         "MUDOU O VISUAL (layout, peças, artes), mesmo numa conversa fora da sua etapa? Entregue na etapa do visual "
         "(`jarvis-youtube entregar PRODUCAO layout|artes|storyboard …`): é isso que vira o 📌 VISUAL VIGENTE e avisa "
         "o resto da equipe sozinho. Sem entregar, os outros continuam no modelo antigo.\n\n" + _ferramentas() + "\n\n" + _regra_ferr()
         + "\n\n" + LIMITES)
    if prod:
        try:
            s += "\n\n" + _contexto_producao(producao(prod), etapa or None)
        except Erro:
            pass
    else:
        ativas = [p for p in producoes()[:6] if etapa_atual(p)]
        if ativas:
            s += "\n\nPRODUÇÕES EM ANDAMENTO: " + "; ".join(
                f"{p['id']} “{p['titulo']}” (etapa: {etapa_atual(p)['nome']})" for p in ativas)
    return s


# ------------------------------------------------------------------ o que o agente está usando agora
_ROT_CANVA = {"generate-design": "gerando design", "generate-design-structured": "gerando design",
              "create-design-from-candidate": "criando o design", "create-design-from-brand-template": "usando modelo da marca",
              "start-editing-transaction": "editando design", "perform-editing-operations": "editando design",
              "commit-editing-transaction": "salvando a edição", "edit-design": "editando design",
              "export-design": "exportando a peça", "upload-asset-from-url": "enviando imagem",
              "create-upload-url": "enviando imagem", "list-brand-kits": "lendo o kit de marca",
              "search-designs": "procurando designs", "read-design": "lendo o design", "get-design": "lendo o design",
              "resize-design": "redimensionando", "remove-background": "tirando o fundo",
              "generate-image": "gerando imagem", "create-video": "criando vídeo", "separate-image-layers": "separando camadas"}


def _ordem_primeira(cat):
    try:
        import ferramentas
        for f in ferramentas.ordem(cat):
            if ferramentas.configurada(f) and f not in ferramentas.config().get("desligadas", []):
                return ferramentas.FERRAMENTAS[f][0].split("·")[0].strip()
    except Exception:  # noqa: BLE001
        pass
    return ""


def ferramenta_em_uso(nome, ent):
    """(rótulo curto da ferramenta, o que está fazendo) para mostrar no card do agente, ou None se não vale mostrar."""
    nome = str(nome or "")
    ent = ent if isinstance(ent, dict) else {}
    m = re.match(r"mcp__(.+?)__(.+)$", nome)
    if m:
        srv, acao = m.group(1), m.group(2)
        if "canva" in srv:
            n = re.search(r"canva[-_](\d+)$", srv)
            return (f"Canva · conta {n.group(1)}" if n else "Canva"), _ROT_CANVA.get(acao, acao.replace("-", " "))
        if "picsart" in srv:
            return "Picsart", acao.replace("-", " ").replace("_", " ")
        if "playwright" in srv:
            return "Navegador", "conferindo a página"
        return srv.replace("plugin_", "").split("_")[-1].title(), acao.replace("-", " ").replace("_", " ")
    if nome in ("WebSearch", "WebFetch"):
        return "Web", "pesquisando" if nome == "WebSearch" else "lendo uma página"
    if nome == "Read" and re.search(r"\.(png|jpe?g|webp|gif)$", str(ent.get("file_path", "")), re.I):
        return "Visão", "olhando a imagem"
    if nome != "Bash":
        return None
    cmd = " ".join(str(ent.get("command", "")).split())
    if "jarvis-imagem" in cmd:
        return (_ordem_primeira("imagem") or "IA de imagem"), ("gerando imagem sem fundo" if "--transparente" in cmd
                                                                else "editando imagem" if "--ref" in cmd else "gerando imagem")
    m = re.search(r"jarvis-youtube\s+(\w[\w-]*)", cmd)
    if m:
        sub = m.group(1)
        if sub == "clipe":
            mm = re.search(r"--motor\s+(\w+)", cmd)
            motor = {"gemini": "Gemini", "grok": "Grok Imagine", "chatgpt": "ChatGPT"}.get(mm.group(1)) if mm else ""
            return (motor or _ordem_primeira("video") or "IA de vídeo"), "gerando vídeo"
        if sub == "narrar":
            return (_ordem_primeira("voz") or "Voz"), "narrando"
        return {"quadro": ("HTML", "montando quadro"), "quadros": ("ffmpeg", "tirando quadros do vídeo"),
                "criticar": ("IA de visão", "criticando a peça"), "fonte": ("Google Fonts", "baixando fonte"),
                "previa": ("Painel", "mandando prévia"), "pedir": ("Equipe", "falando com um colega"),
                "falar": ("Equipe", "falando com um colega"), "entregar": ("Painel", "entregando a etapa")
                }.get(sub, ("Estúdio", sub))
    if re.search(r"\bjarvis-gpt\b", cmd):
        return "ChatGPT", "gerando com o ChatGPT"
    m = re.search(r"jarvis-ajudante.*?--ia\s+(\w+)", cmd)
    if m or "jarvis-ajudante" in cmd:
        return (m.group(1).title() if m else "Ajudante"), "consultando"
    if re.search(r"\bffmpeg\b", cmd):
        return "ffmpeg", "montando o vídeo"
    if re.search(r"chromium|playwright", cmd):
        return "Navegador", "renderizando"
    if re.search(r"\bcurl\b|\bwget\b", cmd):
        return "Download", "baixando arquivo"
    return None


def _marcar_uso(job, nome, ent):
    try:
        _registrar_canva(job, nome, ent)
    except Exception as x:  # noqa: BLE001
        print("registro canva:", x, flush=True)
    r = ferramenta_em_uso(nome, ent)
    if not r:
        return
    with _fila_cv:
        atual = _rodando.get(_chave_job(job))
        if atual is not None:
            atual["ferramenta"], atual["fazendo"], atual["fazendo_desde"] = r[0], r[1], time.time()
            usadas = atual.setdefault("usadas", [])
            if r[0] not in usadas:
                usadas.append(r[0])
    job.setdefault("_usadas", [])
    if r[0] not in job["_usadas"]:
        job["_usadas"].append(r[0])


def _rodar(job):
    import jarvis_core as core
    m = membro(job["agente"])
    prod, etapa = job["prod"], job["etapa"]
    cwd = _caminho(prod) if prod else DIR
    os.makedirs(cwd, exist_ok=True)
    sistema = _sistema(m, prod, etapa)
    texto = (f"[de {job['de']}] " if job["de"] else "") + job["texto"]
    if prod:
        try:
            texto = _aviso_mudou(prod, m["id"]) + texto
        except Exception as x:  # noqa: BLE001
            print("visual vigente:", x, flush=True)
    import estrategista
    if m["id"] == "estrategista" and not prod:  # conversa geral com o Rafael = o 📈 Estrategista de antes
        final = estrategista.conversar(texto, job["origem"], extra_sistema=sistema, registro=None, cwd=cwd,
                                       anotar_dono=not job.get("anotado"))
        return final
    if m["id"] == "estrategista":  # Rafael numa produção: sessão própria dela, com o papel de estrategista
        sistema = estrategista.PROMPT.format(hoje=estrategista._hoje()) + "\n\n" + sistema
    resposta, erros = [], []

    def ev(e):
        if e.get("tipo") == "resposta" and e.get("texto"):
            resposta.append(e["texto"])
        elif e.get("tipo") == "erro":
            erros.append(e.get("texto", "erro"))
        elif e.get("tipo") == "acao" and e.get("ferramenta"):
            try:
                _marcar_uso(job, e["ferramenta"], e.get("entrada"))
            except Exception:  # noqa: BLE001
                pass
        elif e.get("tipo") == "mcp":
            job["_mcp"] = e
    sessao = f"yt-{m['id']}" + (f"-{prod}" if prod else "")  # cada produção com a sua sessão: dá para rodar juntas
    core.Execucao().rodar(core.Estado(sessao), texto, False, ev, cwd=cwd, projeto=f"yt-{m['id']}",
                          sistema=sistema, orquestrador=False)
    final = "\n\n".join(resposta).strip() or ("⚠ " + "; ".join(erros) if erros else "(sem resposta)")
    if job.get("_usadas"):
        final += "\n\n🧰 Usei: " + ", ".join(job["_usadas"])
    if re.search(r"canva", final, re.I) and re.search(r"indispon|não (está|esta|consigo|tenho)|sem acesso|fora do ar|"
                                                     r"não aparece|not available|unavailable", final, re.I):
        final += "\n\n" + diagnostico_canva_execucao(job.get("_mcp"))
    anotar(m["id"], "agente", final, job["origem"], prod, etapa)
    return final


def diagnostico_canva_execucao(mcp):
    """O que o sistema REALMENTE deu ao agente nesta execução (não o que ele achou)."""
    if not mcp:
        return "🔎 Canva nesta execução: não consegui ler o status dos conectores."
    servs = {k: v for k, v in (mcp.get("servidores") or {}).items() if "canva" in k.lower()}
    if not servs:
        return ("🔎 Canva nesta execução (dado do sistema): NENHUM conector do Canva foi carregado para o agente. "
                "Veja 🧠 Cérebro › 🔑 Chaves e conexões › Canva.")
    traduz = {"connected": "✅ conectado", "needs-auth": "🔐 precisa entrar na conta de novo", "failed": "❌ falhou ao conectar",
              "pending": "⏳ ainda conectando"}
    linhas = [f"{k}: {traduz.get(v, v)}" for k, v in servs.items()]
    dica = ""
    ok = [k for k, v in servs.items() if v == "connected"]
    if ok:
        dica = (f" O Canva ESTAVA disponível pela conta {', '.join(ok)}: o agente não achou ou não tentou essas "
                f"ferramentas. Peça de novo dizendo: “use o Canva pela conta {ok[0]} (ferramentas mcp__{ok[0]}__…)”."
                + (" A outra conta precisa entrar de novo em 🔑 Chaves e conexões." if len(ok) < len(servs) else ""))
    elif any(v == "needs-auth" for v in servs.values()):
        dica = " Entre de novo na conta em 🔑 Chaves e conexões › Canva › Entrar."
    return "🔎 Canva nesta execução (dado do sistema): " + "; ".join(linhas) + "." + dica


def testar_canva():
    """Roda uma execução mínima, igual à dos agentes do Estúdio, só para ver o que ela recebe de Canva."""
    import jarvis_core as core
    pasta = os.path.join(DIR, ".teste-canva")
    os.makedirs(pasta, exist_ok=True)
    ev_mcp, resp = {}, []

    def ev(e):
        if e.get("tipo") == "mcp":
            ev_mcp.update(e)
        elif e.get("tipo") == "resposta":
            resp.append(e.get("texto", ""))
    est = core.Estado("yt-teste-canva")
    d = est.ler()
    d["sessoes"].pop("yt-teste-canva", None)
    est.salvar(d)
    core.Execucao().rodar(est, "Responda só: OK", False, ev, cwd=pasta, projeto="yt-teste-canva",
                          sistema="Teste rápido de conexões. Responda só OK.", orquestrador=False)
    txt = diagnostico_canva_execucao(ev_mcp or None)
    if ev_mcp.get("canva"):
        txt += "\nFerramentas do Canva entregues ao agente: " + ", ".join(ev_mcp["canva"])
    return txt


def _aviso_mudou(pid, mid):
    """Se o visual mudou (nova entrega de outro membro) desde a última vez que este membro trabalhou nesta produção,
    avisa NA MENSAGEM: a sessão dele lembra do modelo antigo."""
    with _trava:
        p = producao(pid)
        vistos = p.setdefault("visto", {})
        ultimo = vistos.get(mid, "")
        vistos[mid] = time.strftime("%Y-%m-%d %H:%M")
        _salvar_producao(p)
    vs = visual_vigente(p)
    if not ultimo or not vs or vs[0]["quando"] < ultimo or (membro(mid) or {}).get("nome") == vs[0]["quem"]:
        return ""
    a = vs[0]
    return (f"⚠ MUDANÇA DESDE A SUA ÚLTIMA VEZ NESTA PRODUÇÃO: {a['quem']} entregou “{a['nome']}” em {a['quando']} "
            f"(arquivos: {', '.join(a['arquivos'][:10])}). ESSE é o visual vigente agora: esqueça o modelo antigo da "
            "sua memória, leia esses arquivos e siga a mesma ferramenta (peça feita no Canva continua no Canva).\n\n")


# Gateway instável (respondeu página HTML/Cloudflare em vez da API): espera e roda um agente por vez por um tempo.
ERRO_GATEWAY = re.compile(r"malformed response|StreamNoEvents|no_events|body is an HTML page|server cloudflare|"
                          r"API Error: (?:5\d\d|429|529)|overloaded|rate.?limit|Too Many Requests", re.I)
_cuidado = {"pausa_ate": 0, "um_por_vez_ate": 0, "erros": 0}


def _limite_agora():
    if _cuidado["um_por_vez_ate"] > time.time():
        return 1
    return config_estudio()["paralelos"]


def _proximo():
    """Primeiro pedido da fila que pode começar agora (sem conflito com quem já está rodando). Chamar com _fila_cv."""
    if _cuidado["pausa_ate"] > time.time() or len(_rodando) >= _limite_agora():
        return None
    for i, j in enumerate(_fila):
        if _chave_job(j) not in _rodando and not (j["agente"] == "estrategista" and not j["prod"]
                                                 and any(r["agente"] == "estrategista" and not r["prod"]
                                                         for r in _rodando.values())):
            return _fila.pop(i)
    return None


def _despachante():
    while True:
        with _fila_cv:
            job = _proximo()
            while job is None:
                _fila_cv.wait(timeout=30)
                job = _proximo()
            _rodando[_chave_job(job)] = {"agente": job["agente"], "prod": job["prod"], "desde": time.time(),
                                         "acao": job["texto"][:80]}
        threading.Thread(target=_executar_job, args=(job,), daemon=True).start()


def _executar_job(job):
    m = membro(job["agente"]) or {"nome": job["agente"], "id": job["agente"]}
    try:
        try:
            final = _rodar(job)
        except Exception as e:  # noqa: BLE001
            final = f"⚠ {type(e).__name__}: {str(e)[:300]}"
            anotar(m["id"], "agente", final, job["origem"], job["prod"], job["etapa"])
        if ERRO_GATEWAY.search(final or "") and job.get("tentativa", 0) < 3:
            n = job.get("tentativa", 0) + 1
            espera = 60 * n
            _cuidado["erros"] += 1
            _cuidado["pausa_ate"] = max(_cuidado["pausa_ate"], time.time() + espera)
            _cuidado["um_por_vez_ate"] = time.time() + 20 * 60  # 20 min com um agente por vez
            anotar(m["id"], "agente", f"🔁 O gateway do Claude respondeu com erro (página da Cloudflare em vez da API). "
                                      f"Tento de novo em {espera // 60} min (tentativa {n} de 3); enquanto isso a equipe "
                                      "trabalha um por vez.", "sistema", job["prod"], job["etapa"])
            with _fila_cv:
                _fila.insert(0, {**job, "tentativa": n})
            if n == 1:
                threading.Thread(target=_avisar_gateway, args=(final,), daemon=True).start()
            return
        if not ERRO_GATEWAY.search(final or ""):
            _cuidado["erros"] = 0
        _depois(job, m, final)
    finally:
        with _fila_cv:
            _rodando.pop(_chave_job(job), None)
            _fila_cv.notify_all()


def _avisar_gateway(final):
    """Aviso de erro do gateway COM o erro real: a mensagem crua que o Claude recebeu e um teste direto ao gateway
    (status, cabeçalhos da Cloudflare, título/começo da página) para você mandar ao fornecedor."""
    cru = re.sub(r"\s+", " ", final or "").strip()[:700]
    diag = ""
    try:
        import chaves
        r = chaves.diagnostico_gateway()
        m_ = r["mensagem"]
        if m_.get("erro"):
            diag = f"Teste agora ({r['base']}): erro de conexão: {m_['erro']}"
        else:
            cab = m_["cabecalhos"]
            diag = (f"Teste agora: POST {m_['url']} → HTTP {m_['status']} em {m_['ms']} ms"
                    + "".join(f"\n{h}: {cab[h]}" for h in ("server", "cf-ray", "cf-mitigated", "content-type", "retry-after")
                              if cab.get(h))
                    + (f"\n<title>: {m_['titulo_html']}" if m_["titulo_html"] else "")
                    + ("\nCorpo: " + re.sub(r"\s+", " ", m_["corpo"])[:400] if not m_["titulo_html"] else ""))
    except Exception as e:  # noqa: BLE001
        diag = f"(não consegui testar o gateway: {type(e).__name__})"
    _avisar("⚠ Erro do gateway do Claude. O Estúdio tenta de novo sozinho e trabalha um agente por vez por 20 min.\n\n"
            f"ERRO REAL (como o Claude recebeu):\n{cru}\n\n{diag}\n\nRelatório completo para o fornecedor: painel → "
            "🧠 Cérebro → 🌐 Gateway → 🩺 Testar.")


def _depois(job, m, final):
    if job.get("ao_terminar"):  # 📞 linha direta: a resposta volta para quem chamou (WhatsApp do dono)
        try:
            job["ao_terminar"](final)
        except Exception as e:  # noqa: BLE001
            print("estúdio → linha direta:", e, flush=True)
    if job.get("responder_a") == "reginaldo":  # foi o Reginaldo que pediu: a resposta volta para ele seguir a demanda
        try:
            import reginaldo
            onde = f" (produção {job['prod']})" if job["prod"] else ""
            reginaldo.sistema(f"[RESPOSTA DA EQUIPE · {m.get('nome', m['id'])}{onde}]\n{final[:3500]}\n\n"
                              "Siga a demanda: responda ao colega (jarvis-youtube falar …), anote na missão, ou mande "
                              "ao dono com DONO: se ele precisa saber/decidir.", f"Estúdio · {m.get('nome', '')}")
        except Exception as e:  # noqa: BLE001
            print("estúdio → reginaldo:", e, flush=True)
        if not (job["prod"] and job["etapa"]):
            return
    _depois_padrao(job, m, final)


def _depois_padrao(job, m, final):
    if job["prod"] and job["etapa"]:  # terminou sem entregar: a etapa fica "em conversa" (ele perguntou algo)
        with _trava:
            try:
                p = producao(job["prod"])
                e = _etapa(p, job["etapa"])
                if e["estado"] == "trabalhando":
                    e["estado"] = "conversando"
                    _hist(e, f"💬 {m['nome']}: {final[:400]}")
                    _salvar_producao(p)
                    if job.get("responder_a") != "reginaldo":  # se foi o Reginaldo, ele mesmo cuida do recado
                        _avisar(f"💬 {m['nome']} ({e['nome']} de “{p['titulo']}”):\n{final[:1500]}")
            except Erro:
                pass
    elif job["origem"] in ("jarvis", "telegram", "whatsapp", "gerente") and not (
            job["origem"] == "gerente" and job["agente"] != "producao"):
        _avisar(f"{m.get('emoji', '')} {m['nome']}:\n{final[:3000]}")


_trab = {"ok": False}


def _iniciar_trabalhador():
    with _trava:
        if not _trab["ok"]:
            _trab["ok"] = True
            threading.Thread(target=_despachante, daemon=True).start()


EXT_RECEBER = (".wav", ".mp3", ".aiff", ".aif", ".flac", ".ogg", ".oga", ".opus", ".m4a", ".aac", ".mp4", ".mov",
               ".webm", ".mkv", ".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg", ".psd", ".ttf", ".otf", ".woff",
               ".woff2", ".zip", ".pdf", ".txt", ".md", ".srt", ".json", ".csv", ".cube", ".lut")
LIMITE_ARQ = 800 * 1024 * 1024


def receber_arquivo(prod, nome, ler, tamanho, destino_marca="", cid=None):
    """Arquivo que o dono manda para a equipe (efeitos, trilha, voz, imagens, fontes…). Grava em partes (não
    pesa na memória) em producoes/<id>/recebidos/ (ou <KB>/youtube/recebidos/). Devolve o caminho relativo a DIR."""
    nome = os.path.basename(str(nome or "arquivo")).strip() or "arquivo"
    base, ext = os.path.splitext(nome)
    ext = ext.lower()
    if ext not in EXT_RECEBER:
        raise Erro(f"tipo de arquivo não aceito ({ext or 'sem extensão'}); aceitos: áudio, vídeo, imagem, fonte, zip, pdf, texto")
    if tamanho <= 0 or tamanho > LIMITE_ARQ:
        raise Erro("arquivo vazio ou maior que 800 MB")
    if destino_marca:  # identidade do canal: referências, logos, fontes
        sub = destino_marca if destino_marca in ("referencias", "logos", "fontes") else "referencias"
        pasta = os.path.join(dir_marca(cid), sub)
    else:
        pasta = os.path.join(_caminho(prod), "recebidos") if prod else os.path.join(DIR, "recebidos")
    if prod and not destino_marca:
        producao(prod)
    os.makedirs(pasta, exist_ok=True)
    seguro = (_slug(base, 60) or "arquivo") + ext
    destino = os.path.join(pasta, seguro)
    n = 2
    while os.path.exists(destino):
        destino = os.path.join(pasta, f"{_slug(base, 56)}-{n}{ext}")
        n += 1
    falta = tamanho
    tmp = destino + ".parcial"
    try:
        with open(tmp, "wb") as f:
            while falta > 0:
                b = ler(min(1 << 20, falta))
                if not b:
                    raise Erro("o envio foi interrompido; tente de novo")
                f.write(b)
                falta -= len(b)
        os.replace(tmp, destino)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    if ext == ".zip":  # pacote de efeitos: abre ao lado (sem sair da pasta)
        import zipfile
        try:
            pasta_zip = os.path.splitext(destino)[0]
            with zipfile.ZipFile(destino) as z:
                for info in z.infolist()[:2000]:
                    alvo = os.path.realpath(os.path.join(pasta_zip, info.filename))
                    if not alvo.startswith(os.path.realpath(pasta_zip) + os.sep) or info.file_size > LIMITE_ARQ:
                        continue
                    z.extract(info, pasta_zip)
        except zipfile.BadZipFile:
            pass
    return os.path.relpath(destino, DIR)


def falar(ref, texto, prod="", origem="painel", anexos=None, responder_a=""):
    """Você (ou o Jarvis por você) fala com um membro. Se houver produção, ele vê o contexto dela.
    anexos: arquivos que você mandou (relativos a <KB>/youtube), que vão junto com a mensagem."""
    texto = (texto or "").strip()[:6000]
    validos = [a for a in (anexos or []) if caminho_arquivo(a)][:30]
    if validos:
        linhas = []
        for a in validos:
            real = os.path.join(DIR, a)
            pz = os.path.splitext(real)[0]
            extra = f" (zip já aberto em {pz}/)" if real.endswith(".zip") and os.path.isdir(pz) else ""
            linhas.append(f"- {real}{extra}")
        texto = (texto or "Mandei estes arquivos.") + "\n\nARQUIVOS QUE O DONO MANDOU (use-os; estão no disco):\n" + "\n".join(linhas)
    if not texto:
        raise Erro("escreva a mensagem")
    etapa = ""
    if prod:
        p = producao(prod)
        m = membro(ref)
        e = next((x for x in p["etapas"] if m and x["dono"] == m["id"] and x["estado"] != "aprovado"), None)
        etapa = e["id"] if e else ""
        if origem not in ("gerente", "sistema", "colega"):
            lembrar(prod, (m or {}).get("nome", ref), texto.split("\n\nARQUIVOS QUE O DONO MANDOU")[0], validos)
    return enfileirar(ref, texto, prod, etapa, origem, anexos=validos, responder_a=responder_a)


def _avisar(txt):
    """Avisos do Estúdio: pelo Reginaldo no WhatsApp (padrão), pelo Telegram ou pelos dois. O Reginaldo fica sabendo
    de todos (panorama), para você responder a ele "aprova", "pede pra mudar X"."""
    canal = config_estudio()["avisos"]
    foi = ""
    if canal in ("whatsapp", "ambos"):
        try:
            import reginaldo
            foi = reginaldo.ao_dono("🎬 " + txt, "Estúdio YouTube")
        except Exception as e:  # noqa: BLE001
            print("estúdio → reginaldo:", e, flush=True)
    else:
        try:
            import panorama
            panorama.registrar_aviso("Estúdio YouTube", txt)
        except Exception:  # noqa: BLE001
            pass
    if canal in ("telegram", "ambos") and foi != "telegram":
        try:
            import rotinas
            rotinas.avisar_telegram(txt[:3900])
        except Exception:  # noqa: BLE001
            pass


def arquivos_antigos():
    """O que já existe em <KB>/youtube/videos (feito antes do Estúdio)."""
    base = os.path.join(DIR, "videos")
    out = []
    for raiz, _, nomes in os.walk(base):
        for n in sorted(nomes):
            p = os.path.join(raiz, n)
            out.append({"caminho": os.path.relpath(p, DIR), "tamanho": os.path.getsize(p)})
            if len(out) >= 200:
                return out
    return out


def caminho_arquivo(rel):
    """Arquivo dentro de <KB>/youtube (para o painel mostrar); None se fora."""
    real = os.path.realpath(os.path.join(DIR, rel or ""))
    if real.startswith(os.path.realpath(DIR) + os.sep) and os.path.isfile(real) and "/.lixeira/" not in real:
        return real
    return None


def situacao_escritorio():
    s = situacao()
    if s["rodando"]:
        nomes = ", ".join((membro(r["agente"]) or {}).get("nome", r["agente"]) for r in s["rodando"])
        return {"estado": "trabalhando", "texto": f"{len(s['rodando'])} trabalhando: {nomes}"
                + (f" (+{len(s['fila'])} na fila)" if s["fila"] else "")}
    aguardando = sum(1 for p in producoes()[:20] for e in p["etapas"] if e["estado"] == "aguardando")
    if aguardando:
        return {"estado": "atencao", "texto": f"{aguardando} entrega(s) esperando sua aprovação"}
    return {"estado": "livre", "texto": "equipe pronta (/youtube)"}


REGRA = """## 🎬 Estúdio YouTube (equipe com nome)
Vídeo para o YouTube é da EQUIPE do Estúdio, não seu: cada etapa tem dono e o dono do canal aprova cada uma.
Equipe padrão: Marcos (GERENTE DE PRODUÇÃO: fale com ele sobre qualquer vídeo; ele toca o resto), Rafael
(estrategista), Camila (roteiro), Bruno (layout e identidade visual), Larissa (designer:
artes, thumbnails, peças), Lúcia (narração), Diego (montagem), Helena (revisão), Paulo (publicação/SEO); o dono pode ter renomeado: `jarvis-youtube equipe`.
- O dono quer um vídeo novo: `jarvis-youtube producao nova "título" --canal ID [--formato horizontal|vertical] --ideia "…"` (canais: `jarvis-youtube canais`).
- Pedido sobre um vídeo: `jarvis-youtube falar marcos "pedido" --producao ID` (o gerente distribui e coordena).
- O dono quer falar com alguém específico ("fala com o Bruno…"): `jarvis-youtube falar <nome> "mensagem" [--producao ID]`.
- Mostrar algo visual ao dono: `jarvis-youtube previa arquivo… --texto "…"` (aparece no Estúdio e no Telegram).
- Andamento: `jarvis-youtube status`. Responda em uma linha que passou (eles respondem no painel e no Telegram).
Não monte vídeo do YouTube por fora da equipe (pular o layout aprovado foi o que deixou um vídeo feio)."""
