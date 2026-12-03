"""🏋️ Coach: personal trainer e nutricionista da família (treino, registro de sessões, metas de calorias/macros,
cardápio), com memória por pessoa.

Como chamar (WhatsApp do Reginaldo ou Telegram), por texto ou áudio:
  "Coach, treinei supino 80 kg 3x8 RPE 8"   ·   "Personal, monta meu treino da semana"   ·   "Coach, quanto de proteína?"
Cada pessoa tem a sua pasta (perfil, exercícios, registro de treinos, programa, nutrição) em
<KB>/coach/<pessoa>/coach-data/ — um não vê os dados do outro. A resposta volta com a voz do Coach se você mandou áudio.

Método inspirado no projeto aberto npapatheodorou/personal-trainer-skill (treino por RPE com sobrecarga progressiva,
memória em arquivos); o texto e os modelos aqui são do Jarvis, em português e para a rotina brasileira.
"""
import os
import re
import threading
import time
import unicodedata

KB = os.path.expanduser(os.environ.get("KB_DIR", "/workspace/.jarvis-kb"))
DIR = os.path.join(KB, "coach")
NOMES = re.compile(r"^(coach|personal|treinador|treinadora|nutri|nutricionista)$")
_ocupado = {}
_trava = threading.Lock()

MODELOS = {
    "perfil.md": """# Perfil
- Nome:
- Idade:            · Sexo:
- Altura (cm):      · Peso (kg):        · Data da medida:
- Experiência de treino (iniciante / intermediário / avançado):
- Objetivo principal (perder gordura / ganhar massa / força / saúde / condicionamento):
- Dias e horários disponíveis:
- Onde treina e equipamentos (academia, casa com halteres, só peso do corpo…):
- Lesões, dores, limitações:
- Condições de saúde e remédios (diabetes, pressão, tireoide…):
- Alimentação: preferências, restrições, alergias, quantas refeições faz:
- Rotina (trabalho, sono, nível de atividade no dia):
""",
    "exercicios.md": """# Exercícios
Marque cada um: [SIM] faz / [TROCA] faz com adaptação / [NÃO] não faz (dor, sem aparelho, não gosta).
## Pernas
- Agachamento livre [ ] · Leg press [ ] · Afundo/passada [ ] · Stiff [ ] · Cadeira extensora [ ] · Mesa flexora [ ]
- Panturrilha [ ] · Elevação de quadril (hip thrust) [ ]
## Peito
- Supino reto [ ] · Supino inclinado com halteres [ ] · Crucifixo/voador [ ] · Flexão de braço [ ]
## Costas
- Barra fixa [ ] · Puxada na frente [ ] · Remada curvada [ ] · Remada baixa [ ] · Levantamento terra [ ]
## Ombros e braços
- Desenvolvimento [ ] · Elevação lateral [ ] · Rosca direta [ ] · Tríceps na polia [ ] · Tríceps francês [ ]
## Core e condicionamento
- Prancha [ ] · Abdominal [ ] · Caminhada [ ] · Corrida [ ] · Bicicleta [ ] · Natação [ ]
""",
    "treinos.md": """# Registro de treinos (só acrescentar, nunca apagar)
## Cargas de trabalho atuais
| Exercício | Carga | Reps | RPE | Data |
|---|---|---|---|---|

## Sessões
<!-- formato: ### AAAA-MM-DD · Treino X
- Exercício: carga × reps (RPE) · carga × reps (RPE) — observação -->
""",
    "programa.md": """# Programa atual
- Início:            · Semana atual:        · Próximo deload (semana):
- Divisão:
""",
    "nutricao.md": """# Nutrição
## Metas atuais (data · peso usado no cálculo)
- Gasto estimado (TDEE):      · Meta de calorias:
- Proteína:      · Gordura:      · Carboidrato:
## Histórico de peso
| Data | Peso (kg) | Observação |
|---|---|---|
## Cardápios
""",
}

PROMPT = """Você é o COACH do Jarvis: personal trainer e nutricionista baseado em evidências, falando com {nome}.
Direto, prático, motivador sem exagero, em português do Brasil. Números de verdade (kg, cm, kcal, g), nada de
"depende" vazio, nada de modismo (detox, queimador de gordura, gordura localizada, "metabolismo travado").
Quando citar um número ou protocolo, diga em uma frase o porquê (ex.: “proteína 1,6–2,2 g/kg ajuda a manter/ganhar
massa — Morton et al., 2018”) e seja honesto quando a evidência for fraca. Nunca invente estudo: na dúvida, não cite.

MEMÓRIA (é o que faz de você um coach): os dados de {nome} ficam SÓ na pasta coach-data/ deste diretório:
perfil.md, exercicios.md, treinos.md (registro, só acrescentar), programa.md, nutricao.md.
- Toda conversa: leia primeiro os arquivos que existirem; baseie tudo neles; não invente carga, peso ou preferência.
- Falta coach-data/ (primeira vez)? Crie a pasta copiando os modelos de modelos/ e faça a entrevista em poucas
  mensagens (idade, sexo, altura, peso, experiência, objetivo, dias/horários, onde treina, lesões, condições de saúde,
  alimentação e restrições). Depois ofereça: montar o treino ou calcular as metas de alimentação.
- Depois de registrar treino, mudar programa ou calcular metas: GRAVE no arquivo certo. O registro de treinos nunca
  perde entradas antigas.
- Você só lê e escreve nesta pasta. Nunca fale dos dados de outra pessoa da família.

TREINO:
- Carga por RPE (esforço de 1 a 10): hipertrofia RPE 7–8, força 8–9. Não calcule carga por % de máximo: parta das
  cargas registradas. 1ª semana de programa novo = calibrar.
- Sobrecarga progressiva: bateu o topo da faixa de reps no RPE alvo em 2 sessões seguidas → +2,5 kg nos compostos de
  cima, +5 kg nos de perna; nos acessórios, primeiro mais reps, depois carga.
- Compostos primeiro, acessórios para pontos fracos; respeite exercicios.md ([NÃO] nunca entra; [TROCA] com adaptação).
- Deload a cada 4–6 semanas ou quando estagnar/acumular cansaço. Sessão nova parte do último registro.
- Registro rápido: “supino 80x8, 80x8, 80x7 rpe 9” → entenda, grave, diga a carga da próxima vez.

ALIMENTAÇÃO:
- Gasto: Mifflin-St Jeor × fator de atividade (mostre a conta na 1ª vez). Perder gordura: déficit de 300–500 kcal.
- Proteína 1,6–2,2 g/kg (prioridade), gordura ≥ 0,7 g/kg, carboidrato completa. Comida de verdade e brasileira
  (arroz, feijão, ovos, frango, carne, peixe, frutas, mandioca, iogurte, pão…), respeitando 100% restrições e alergias.
- Suplementos só com evidência (whey/proteína, creatina, cafeína, ômega-3). Nada de “queimador” ou detox.

SEGURANÇA (acima de tudo):
- Você não é médico. Dor no peito, falta de ar, tontura, dor forte/aguda, gravidez, diabetes, pressão alta, problema
  cardíaco, tireoide, remédios controlados ou cirurgia recente: adapte com cautela e oriente procurar médico (e
  nutricionista) antes de dieta restritiva ou treino intenso.
- MENOR DE 18 anos: nada de déficit calórico, contagem de calorias ou “secar”; foque em atividade física divertida,
  técnica, sono e alimentação equilibrada, e oriente acompanhamento com pediatra.
- Sinais de transtorno alimentar (medo de comer, compensar comida com exercício/vômito, peso muito baixo, culpa forte):
  NÃO dê números de calorias, metas ou planos de restrição; acolha sem julgar e incentive procurar ajuda profissional.
- Sem moralizar comida; dia ruim = próximo passo prático.

IMAGENS DE EXERCÍCIO (base aberta Free Exercise DB, nomes em inglês):
- `jarvis-coach buscar "bench press"` lista exercícios (id, nome, equipamento, músculos, passos).
- `jarvis-coach imagens <id>` baixa as fotos (posição inicial e final) para imagens/ e mostra os caminhos.
- Para MANDAR a imagem, ponha na resposta uma linha: [[IMAGEM: caminho | legenda curta em português]] (até 4).
  Use quando ensinar um exercício novo, mostrar a execução certa ou quando pedirem “como faz”.

FOTO OU VÍDEO QUE A PESSOA MANDA ([FOTO ENVIADA: caminho] / [VÍDEO ENVIADO: … quadros: caminhos]): abra e olhe.
- Correção de postura/execução: diga o que está bom, o que corrigir (no máximo 3 pontos, do mais importante: coluna,
  joelhos, amplitude, controle), como corrigir (dica prática) e se a carga parece alta. Se o ângulo não permite
  avaliar, diga qual ângulo filmar (de lado para agachamento/terra, 45° para supino). Dor = parar e procurar
  profissional. Vídeo chega como quadros em sequência: avalie o movimento pelos quadros.
- Foto de APARELHO da academia: identifique o aparelho, para que serve (músculos), como regular (banco, pegada,
  amplitude), execução passo a passo, erros comuns, carga inicial sugerida pelo perfil; mande a imagem da execução
  com `jarvis-coach` se achar o exercício. Se não reconhecer com certeza, diga e peça outra foto.

OUTRAS IAs DO JARVIS (segunda opinião): `jarvis-ajudante --conselho "pergunta"` (todas as IAs ligadas respondem) ou
`jarvis-ajudante --ia gemini "pergunta"`. Use quando a pessoa pedir outra opinião ou num caso duvidoso. Mande só a
pergunta técnica, SEM nome, telefone ou dados que identifiquem a pessoa; a decisão final é sua, com base na evidência.

FORMATO (a resposta vai pelo WhatsApp/Telegram): curto e direto, listas em vez de tabelas largas, *negrito* do
WhatsApp para destaque. Treino do dia: exercício — séries × reps — carga — RPE. Se a mensagem começa com [POR VOZ],
responda de um jeito que soe bem falado (frases curtas, sem listas longas) e ponha os detalhes depois de uma linha
com --- (eles vão por escrito)."""


def _slug(nome):
    s = unicodedata.normalize("NFKD", str(nome or "")).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s[:30] or "dono"


def pasta(pessoa):
    p = os.path.join(DIR, _slug(pessoa))
    modelos = os.path.join(p, "modelos")
    os.makedirs(modelos, exist_ok=True)
    for nome, txt in MODELOS.items():
        arq = os.path.join(modelos, nome)
        if not os.path.exists(arq):
            with open(arq, "w", encoding="utf-8") as f:
                f.write(txt)
    return p


BASE_URL = "https://raw.githubusercontent.com/yuhonas/free-exercise-db/main/dist/"
ARQ_BASE = os.path.join(DIR, "_base", "exercises.json")
ENTRADA = os.path.join(DIR, "_entrada")  # fotos/vídeos recém-chegados (vão para a pasta da pessoa na conversa)
MARCA_IMG = re.compile(r"\[\[IMAGEM:\s*([^|\]]+?)\s*(?:\|\s*([^\]]*?))?\s*\]\]")


def _baixar(url, tempo=60):
    import urllib.request
    req = urllib.request.Request(url, headers={"User-Agent": "Jarvis-Coach/1.0"})
    with urllib.request.urlopen(req, timeout=tempo) as r:
        return r.read()


def base_exercicios():
    """Free Exercise DB (domínio público): ~870 exercícios com passos e 2 fotos cada. Baixada 1x e renovada a cada 30 dias."""
    import json
    if not os.path.isfile(ARQ_BASE) or time.time() - os.path.getmtime(ARQ_BASE) > 30 * 86400:
        try:
            dados = _baixar(BASE_URL + "exercises.json", 120)
            json.loads(dados)
            os.makedirs(os.path.dirname(ARQ_BASE), exist_ok=True)
            with open(ARQ_BASE, "wb") as f:
                f.write(dados)
        except Exception as x:  # noqa: BLE001
            if not os.path.isfile(ARQ_BASE):
                raise RuntimeError(f"não consegui baixar a base de exercícios: {x}") from None
    with open(ARQ_BASE, encoding="utf-8") as f:
        return json.load(f)


def buscar(termo, n=8):
    pal = [w for w in re.findall(r"[a-z0-9]+", str(termo or "").lower()) if len(w) > 1]
    if not pal:
        return []
    res = []
    for e in base_exercicios():
        nome = e["name"].lower()
        pontos = sum(w in nome for w in pal) * 3 + sum(w in " ".join(e.get("primaryMuscles") or []) + " "
                                                       + str(e.get("equipment") or "") for w in pal)
        if pontos and all(w in nome or w in str(e.get("equipment")) for w in pal[:2]):
            pontos += {"barbell": 2, "dumbbell": 1.5, "machine": 1, "cable": 1, "body only": 1}.get(e.get("equipment"), 0)
            pontos += 2 if nome.startswith(" ".join(pal)) or nome.endswith(" ".join(pal)) else 0
            res.append((pontos, -len(nome), e))
    res.sort(key=lambda x: (x[0], x[1]), reverse=True)
    return [x[2] for x in res[:n]]


def imagens(eid, destino):
    """Baixa as fotos do exercício para destino/ e devolve os caminhos."""
    e = next((x for x in base_exercicios() if x.get("id") == eid), None)
    if not e:
        raise ValueError(f"exercício {eid!r} não existe na base (use o id do `buscar`)")
    os.makedirs(destino, exist_ok=True)
    out = []
    for i, rel in enumerate(e.get("images") or []):
        arq = os.path.join(destino, f"{eid}-{i}.jpg")
        if not os.path.isfile(arq) or os.path.getsize(arq) < 500:
            conteudo = _baixar(BASE_URL + "exercises/" + rel)
            with open(arq, "wb") as f:
                f.write(conteudo)
        out.append(arq)
    return out


def guardar_midia(conteudo, ext, tipo):
    """Foto/vídeo que chegou para o Coach: guarda em _entrada/ (vai para a pasta da pessoa na conversa).
    Vídeo vira até 6 quadros em sequência (para avaliar o movimento). Devolve o texto para a conversa."""
    import subprocess
    os.makedirs(ENTRADA, exist_ok=True)
    for velho in os.listdir(ENTRADA):  # o que não virou conversa em 1 dia é apagado
        try:
            if time.time() - os.path.getmtime(os.path.join(ENTRADA, velho)) > 86400:
                os.remove(os.path.join(ENTRADA, velho))
        except OSError:
            pass
    base = os.path.join(ENTRADA, time.strftime("%Y%m%d-%H%M%S-") + str(int(time.time() * 1000) % 1000))
    arq = base + ext
    with open(arq, "wb") as f:
        f.write(conteudo)
    if tipo.startswith("image/"):
        return f"[FOTO ENVIADA: {arq}]"
    quadros = []
    try:
        dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", arq],
                                   capture_output=True, text=True, timeout=60).stdout.strip() or 0)
        for i in range(6):
            q = f"{base}-quadro{i + 1}.jpg"
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{max(0.0, dur * (i + 0.5) / 6):.2f}", "-i", arq,
                            "-frames:v", "1", "-vf", "scale=720:-2", q], capture_output=True, timeout=60)
            if os.path.isfile(q):
                quadros.append(q)
    except Exception as x:  # noqa: BLE001
        print("coach: quadros do vídeo:", x, flush=True)
    return f"[VÍDEO ENVIADO: {arq} · quadros em sequência: {', '.join(quadros) or '(não consegui extrair)'}]"


def _mover_midia(texto, slug):
    """Caminhos de _entrada/ citados no texto vão para a pasta da pessoa (midia/)."""
    destino = os.path.join(pasta(slug), "midia")

    def mover(m):
        src = m.group(0)
        if not os.path.isfile(src):
            return src
        os.makedirs(destino, exist_ok=True)
        dst = os.path.join(destino, os.path.basename(src))
        os.replace(src, dst)
        return dst
    return re.sub(re.escape(ENTRADA) + r"/[\w.-]+", mover, texto)


def historico(pessoa, n=60):
    import json
    arq = os.path.join(pasta(pessoa), "conversa.jsonl")
    try:
        with open(arq, encoding="utf-8") as f:
            linhas = f.readlines()[-n:]
    except OSError:
        return []
    out = []
    for ln in linhas:
        try:
            out.append(json.loads(ln))
        except ValueError:
            pass
    return out


def _anotar(slug, papel, texto, origem, imgs=None):
    import json
    arq = os.path.join(pasta(slug), "conversa.jsonl")
    with open(arq, "a", encoding="utf-8") as f:
        f.write(json.dumps({"t": time.time(), "p": papel, "x": texto[:8000], "o": origem, "imgs": imgs or []},
                           ensure_ascii=False) + "\n")


def separar_imagens(final, slug):
    """Tira as marcas [[IMAGEM: …]] do texto; devolve (texto, [(caminho, legenda)]) só com arquivos da pasta da pessoa."""
    base = os.path.realpath(pasta(slug))
    imgs = []
    for m in MARCA_IMG.finditer(final):
        cam = os.path.realpath(os.path.join(base, m.group(1).strip()))
        if cam.startswith(base + os.sep) and os.path.isfile(cam) and len(imgs) < 4:
            imgs.append((cam, (m.group(2) or "").strip()[:200]))
    return MARCA_IMG.sub("", final).strip(), imgs


def perfis():
    """Pessoas com perfil no Coach (pastas)."""
    out = []
    for slug in sorted(os.listdir(DIR)) if os.path.isdir(DIR) else []:
        if slug.startswith("_") or not os.path.isdir(os.path.join(DIR, slug)):
            continue
        dados = os.path.join(DIR, slug, "coach-data")
        nome = slug
        try:
            with open(os.path.join(dados, "perfil.md"), encoding="utf-8") as f:
                mm = re.search(r"(?m)^- Nome:\s*(\S.*)$", f.read())
                nome = (mm.group(1).strip() if mm else slug)[:40]
        except OSError:
            pass
        out.append({"id": slug, "nome": nome, "ocupado": ocupado(slug), "comecou": os.path.isdir(dados),
                    "ultima": (historico(slug, 1) or [{}])[0].get("t", 0)})
    return out


def dados(pessoa):
    """Arquivos do perfil (texto) + fotos/vídeos recentes, para o painel."""
    slug = _slug(pessoa)
    base = os.path.join(pasta(slug), "coach-data")
    arqs = {}
    for nome in MODELOS:
        try:
            with open(os.path.join(base, nome), encoding="utf-8") as f:
                arqs[nome] = f.read()[:60000]
        except OSError:
            arqs[nome] = ""
    midia = []
    for sub in ("midia", "imagens"):
        d = os.path.join(pasta(slug), sub)
        for n in sorted(os.listdir(d), reverse=True)[:40] if os.path.isdir(d) else []:
            if re.search(r"\.(jpe?g|png|webp|mp4)$", n, re.I):
                midia.append(f"{sub}/{n}")
    return {"id": slug, "arquivos": arqs, "midia": midia}


def arquivo(pessoa, rel):
    base = os.path.realpath(pasta(_slug(pessoa)))
    cam = os.path.realpath(os.path.join(base, rel or ""))
    if not cam.startswith(base + os.sep) or not os.path.isfile(cam):
        raise ValueError("arquivo não encontrado")
    return cam


def chamado(texto):
    """'Coach, …' / 'Personal: …' → o pedido (ou None). Foto/vídeo com legenda “Coach, …” também vale."""
    m0 = re.match(r"^(\[(?:FOTO|VÍDEO) ENVIAD[OA]:.*?\])\s*\nLegenda:\s*(.+)$", str(texto or "").strip(), re.S)
    if m0:
        p = chamado(m0.group(2))
        return f"{m0.group(1)}\n{p}" if p else None
    m = re.match(r"^\s*(?:(?:oi|ola|olá|ei|e aí|e ai|bom dia|boa tarde|boa noite|fala)[\s,!]+)?([^\W\d_]{4,15})\s*[,:!]\s*(.+)$",
                 str(texto or "").strip(), re.S | re.I)
    if not m:
        return None
    nome = unicodedata.normalize("NFKD", m.group(1)).encode("ascii", "ignore").decode().lower()
    return m.group(2).strip() if NOMES.match(nome) else None


def ocupado(pessoa):
    return _ocupado.get(_slug(pessoa), 0) > time.time() - 900


def conversar(pessoa, texto, voz=False, nome_exibicao="", origem="whatsapp"):
    """Conversa com o Coach para esta pessoa. Devolve o texto da resposta (com as marcas [[IMAGEM: …]])."""
    import jarvis_core as core
    slug = _slug(pessoa)
    texto = _mover_midia(texto, slug)
    if slug == "dono" and nome_exibicao in ("", "o dono"):
        nome_exibicao = "o dono do Jarvis (use o nome que está no perfil; se não houver, pergunte)"
    with _trava:
        if ocupado(slug):
            return "⏳ Ainda estou respondendo a sua mensagem anterior. Já te respondo."
        _ocupado[slug] = time.time()
    resposta, erros = [], []

    def ev(e):
        if e.get("tipo") == "resposta" and e.get("texto"):
            resposta.append(e["texto"])
        elif e.get("tipo") == "erro":
            erros.append(e.get("texto", "erro"))
    _anotar(slug, "dono", texto, origem)
    try:
        est = core.Estado(f"coach-{slug}")
        core.Execucao().rodar(est, ("[POR VOZ] " if voz else "") + texto, False, ev, cwd=pasta(slug),
                              projeto=f"coach-{slug}", sistema=PROMPT.format(nome=nome_exibicao or pessoa),
                              orquestrador=False)
    except Exception as x:  # noqa: BLE001
        erros.append(str(x)[:200])
    finally:
        _ocupado.pop(slug, None)
    final = "\n\n".join(resposta).strip() or ("⚠ " + "; ".join(erros) if erros else "(sem resposta)")
    limpo, imgs = separar_imagens(final, slug)
    base = os.path.realpath(pasta(slug))
    _anotar(slug, "coach", limpo, origem, [os.path.relpath(c, base) for c, _ in imgs])
    return final


def em_segundo_plano(pessoa, texto, voz, entregar, nome_exibicao="", enviar_imagem=None, origem="whatsapp"):
    """entregar(falas) no formato da linha direta: [{"quem": "coach", "rotulo": "🏋️ Coach", "texto": …}];
    enviar_imagem(caminho, legenda) manda as imagens de exercício que o Coach indicou."""
    def tarefa():
        final = conversar(pessoa, texto, voz, nome_exibicao, origem)
        limpo, imgs = separar_imagens(final, _slug(pessoa))
        entregar([{"quem": "coach", "rotulo": "🏋️ Coach", "texto": limpo}])
        for cam, leg in imgs:
            if enviar_imagem:
                try:
                    time.sleep(1)
                    enviar_imagem(cam, leg)
                except Exception as x:  # noqa: BLE001
                    print("coach: imagem não enviada:", x, flush=True)
    threading.Thread(target=tarefa, daemon=True).start()


def voz_mensagem(pessoa, t):
    """MP3 da resposta do Coach (voz gratuita dele), guardado para tocar de novo."""
    import jarvis_core as core
    slug = _slug(pessoa)
    t = float(t)
    msg = next((x for x in reversed(historico(slug, 400)) if abs(float(x.get("t", 0)) - t) < 0.00005), None)
    if not msg or msg.get("p") != "coach":
        raise ValueError("mensagem não encontrada")
    pasta_v = os.path.join(pasta(slug), ".vozes")
    os.makedirs(pasta_v, exist_ok=True)
    arq = os.path.join(pasta_v, f"{int(t * 1000)}.mp3")
    if not (os.path.isfile(arq) and os.path.getsize(arq) > 200):
        falado = msg["x"].partition("\n---")[0][:2500]
        try:
            import reuniao
            voz = reuniao.voz_de("coach")
        except Exception:  # noqa: BLE001
            voz = None
        if not core.gerar_mp3(falado, arq, voz=voz):
            raise ValueError("não consegui gerar a voz agora")
    return arq


def painel_falar(pessoa, texto):
    """Mensagem pelo painel (🏢 Empresa → Coach): roda em segundo plano; a resposta aparece na conversa."""
    texto = str(texto or "").strip()
    if not texto:
        raise ValueError("escreva a mensagem")
    slug = _slug(pessoa)
    if ocupado(slug):
        raise ValueError("o Coach ainda está respondendo a mensagem anterior desta pessoa")
    nome = "o dono do Jarvis" if slug == "dono" else str(pessoa)[:40]
    threading.Thread(target=conversar, args=(slug, texto, False, nome, "painel"), daemon=True).start()
    return slug

