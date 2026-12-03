"""🎥 Clipes com IA no Estúdio YouTube (o "Flow dentro do painel").

- Motor Gemini: Gemini Omni Flash pela API do Gemini (Interactions API, a mesma família de modelos do Google Flow).
  Tenta o modelo configurado; se ele não existir na sua conta, cai para o seguinte da lista (1.2 → 1.1).
  Primeiro quadro (e último) por imagem, com as marcações <FIRST_FRAME>/<LAST_FRAME>.
  Editar um clipe pronto ("mais lento", "câmera de cima") usa previous_interaction_id, como no Flow.
- Motor ChatGPT: o /videos do seu gateway (chatgpt.video_bytes), se ele tiver modelo de vídeo.
- SEM limite de gasto (decisão do dono, 29/11/2026). O painel só mostra uma estimativa do mês, para acompanhar.
- Cada clipe fica com um .json ao lado (prompt, motor, modelo, id da interação) para poder ser editado depois.
"""
import base64
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request

KB = os.path.expanduser(os.environ.get("KB_DIR", "/workspace/.jarvis-kb"))
DIR_YT = os.path.join(KB, "youtube")
ARQ_CFG = os.path.join(DIR_YT, "clipes-config.json")
ARQ_GASTO = os.path.join(DIR_YT, "clipes-gasto.json")
UA = "jarvis-clipes/1.0"
MODELOS_GEMINI = ["gemini-omni-1.2-flash", "gemini-omni-1.1-flash"]
CUSTO_SEG = {"gemini-omni-1.2-flash": 0.07, "gemini-omni-1.1-flash": 0.10}  # estimativa US$/s em 720p (só informativo)
PADRAO = {"motor": "gemini", "modelo_gemini": "", "modelo_grok": "grok-imagine-video-1.5", "resolucao": "720p", "segundos": 8}
MOTORES = {"gemini": "gemini_video", "chatgpt": "chatgpt_video", "grok": "grok_video"}
_trava = threading.Lock()
_tarefas = {}  # id → {estado, texto, arquivo, erro, desde}


class Erro(RuntimeError):
    pass


def config():
    try:
        with open(ARQ_CFG, encoding="utf-8") as f:
            c = json.load(f)
    except (OSError, ValueError):
        c = {}
    return {**PADRAO, **{k: v for k, v in c.items() if k in PADRAO}}


def salvar_config(novo):
    c = config()
    if novo.get("motor") in MOTORES:
        c["motor"] = novo["motor"]
    if "modelo_grok" in novo:
        m = str(novo["modelo_grok"] or "").strip() or PADRAO["modelo_grok"]
        if not re.fullmatch(r"[a-z0-9][a-z0-9.\-]{2,60}", m):
            raise Erro("nome de modelo inválido")
        c["modelo_grok"] = m
    if "modelo_gemini" in novo:
        m = str(novo["modelo_gemini"] or "").strip()
        if m and not re.fullmatch(r"[a-z0-9][a-z0-9.\-]{2,60}", m):
            raise Erro("nome de modelo inválido")
        c["modelo_gemini"] = m
    if novo.get("resolucao") in ("360p", "720p", "1080p", "4k"):
        c["resolucao"] = novo["resolucao"]
    if "segundos" in novo:
        try:
            c["segundos"] = max(3, min(15, int(novo["segundos"])))
        except (TypeError, ValueError):
            pass
    os.makedirs(DIR_YT, exist_ok=True)
    with open(ARQ_CFG, "w", encoding="utf-8") as f:
        json.dump(c, f, ensure_ascii=False)
    return c


# ------------------------------------------------------------------ gasto (só para acompanhar; não bloqueia nada)
def _somar(modelo, segundos, resolucao):
    fator = {"1080p": 1.5, "4k": 3.0}.get(resolucao, 1.0)
    valor = CUSTO_SEG.get(modelo, 0.10) * float(segundos or 8) * fator
    with _trava:
        try:
            with open(ARQ_GASTO, encoding="utf-8") as f:
                g = json.load(f)
        except (OSError, ValueError):
            g = {}
        mes = time.strftime("%Y-%m")
        g[mes] = round(float(g.get(mes, 0)) + valor, 2)
        g[mes + "-clipes"] = int(g.get(mes + "-clipes", 0)) + 1
        os.makedirs(DIR_YT, exist_ok=True)
        with open(ARQ_GASTO, "w", encoding="utf-8") as f:
            json.dump(g, f)


def gasto_mes():
    try:
        with open(ARQ_GASTO, encoding="utf-8") as f:
            g = json.load(f)
    except (OSError, ValueError):
        g = {}
    mes = time.strftime("%Y-%m")
    return {"estimado": g.get(mes, 0), "clipes": g.get(mes + "-clipes", 0)}


# ------------------------------------------------------------------ Gemini Omni
def _chave():
    try:
        import chaves
        chaves.aplicar()
    except Exception:  # noqa: BLE001
        pass
    import chaves
    k = chaves.gemini_atual()  # a conta fixada nesta geração (a espera do vídeo fica na mesma conta)
    if not k:
        raise Erro("sem chave do Gemini (cadastre GEMINI_API_KEY em 🔑 Chaves)")
    return k


def _base():
    return os.environ.get("JARVIS_GEMINI_URL", "https://generativelanguage.googleapis.com/v1beta").rstrip("/")


def _http(url, corpo=None, tempo=600, bruto=False):
    req = urllib.request.Request(url, data=json.dumps(corpo).encode() if corpo is not None else None,
                                 headers={"Content-Type": "application/json", "User-Agent": UA,
                                          "x-goog-api-key": _chave()})
    try:
        with urllib.request.urlopen(req, timeout=tempo) as r:
            dados = r.read()
    except urllib.error.HTTPError as e:
        msg = e.read().decode(errors="replace")[:400]
        try:
            msg = json.loads(msg).get("error", {}).get("message") or msg
        except (ValueError, AttributeError):
            pass
        err = Erro(f"Gemini HTTP {e.code}: {str(msg)[:300]}")
        err.codigo = e.code
        raise err from None
    except urllib.error.URLError as e:
        raise Erro(f"sem conexão com o Gemini ({e.reason})") from None
    return dados if bruto else json.loads(dados.decode() or "{}")


def _video(r):
    for passo in r.get("steps") or []:
        for c in passo.get("content") or []:
            if c.get("type") == "video" or str(c.get("mime_type", "")).startswith("video"):
                return c
    for c in r.get("outputs") or []:
        if isinstance(c, dict) and (c.get("type") == "video" or str(c.get("mime_type", "")).startswith("video")):
            return c
    v = r.get("output_video")
    return v if isinstance(v, dict) else None


# ------------------------------------------------------------------ Grok Imagine (xAI)
def grok(texto, proporcao="16:9", resolucao="720p", primeiro=None, segundos=None):
    """Grok Imagine na 1ª conta do xAI fora do limite (reserva automática: 🔑 Chaves → Grok · conta 2…4)."""
    import chaves
    try:
        return chaves.com_conta("xai", _grok_uma, texto, proporcao, resolucao, primeiro, segundos)
    except RuntimeError as e:
        if isinstance(e, Erro):
            raise
        raise Erro(str(e)) from None


def _grok_uma(texto, proporcao="16:9", resolucao="720p", primeiro=None, segundos=None):
    """Vídeo pelo Grok Imagine (API do xAI, cobrada por segundo em console.x.ai; a assinatura SuperGrok não vale aqui).
    POST /v1/videos/generations → request_id → GET /v1/videos/{id} até "done" → video.url. Devolve (mp4, id, modelo)."""
    try:
        import chaves
        chaves.aplicar()
    except Exception:  # noqa: BLE001
        pass
    chave = chaves.atual("xai")
    if not chave:
        raise Erro("sem chave do xAI (🔑 Chaves › Grok (xAI): XAI_API_KEY, com créditos em console.x.ai)")
    base = os.environ.get("JARVIS_XAI_URL", "https://api.x.ai/v1").rstrip("/")
    modelo = config().get("modelo_grok") or PADRAO["modelo_grok"]
    cab = {"Authorization": f"Bearer {chave}", "Content-Type": "application/json", "User-Agent": UA}

    def pedir(url, corpo=None, tempo=60):
        req = urllib.request.Request(url, data=json.dumps(corpo).encode() if corpo is not None else None, headers=cab)
        try:
            with urllib.request.urlopen(req, timeout=tempo) as r:
                return json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            msg = e.read().decode(errors="replace")[:400]
            raise Erro(f"Grok HTTP {e.code}: {msg}") from None
    corpo = {"model": modelo, "prompt": texto, "aspect_ratio": proporcao,
             "resolution": "480p" if resolucao == "360p" else "720p",
             "duration": max(1, min(15, int(segundos or 8)))}
    if primeiro:
        mime = "image/png" if primeiro[:4] == b"\x89PNG" else "image/jpeg"
        corpo["image"] = {"url": f"data:{mime};base64," + base64.b64encode(primeiro).decode()}
    rid = pedir(f"{base}/videos/generations", corpo).get("request_id")
    if not rid:
        raise Erro("o Grok não devolveu o pedido (request_id)")
    fim = time.time() + 900
    while time.time() < fim:
        time.sleep(6)
        r = pedir(f"{base}/videos/{rid}")
        st = str(r.get("status") or "").lower()
        if st == "done" or (r.get("video") or {}).get("url"):
            url = (r.get("video") or {}).get("url")
            if not url:
                raise Erro("o Grok terminou sem vídeo (pode ter sido barrado pela moderação): " + json.dumps(r)[:200])
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=300) as v:
                return v.read(), rid, r.get("model") or modelo
        if st in ("failed", "expired", "error"):
            raise Erro(f"o Grok não gerou o vídeo ({st}): {json.dumps(r.get('error') or r)[:200]}")
    raise Erro("o Grok demorou mais de 15 min")


def _baixar(r):
    fim = time.time() + 900
    while r.get("status") not in (None, "completed") and time.time() < fim:  # rodando em segundo plano
        if r.get("status") in ("failed", "cancelled", "incomplete"):
            raise Erro(f"o Gemini não gerou o vídeo ({r.get('status')}): {str(r.get('error'))[:200]}")
        time.sleep(10)
        r = _http(f"{_base()}/interactions/{r['id']}", tempo=60)
    v = _video(r)
    if not v:
        raise Erro("o Gemini respondeu sem vídeo (pode ter sido barrado pelas regras de segurança): "
                   + json.dumps(r)[:200])
    if v.get("data"):
        return base64.b64decode(v["data"]), r.get("id", "")
    uri = v.get("uri") or ""
    nome = re.search(r"(files/[^:/?]+)", uri)
    if not nome:
        raise Erro("vídeo sem dados nem link")
    while time.time() < fim:
        st = _http(f"{_base()}/{nome.group(1)}", tempo=60)
        if st.get("state") in (None, "ACTIVE"):
            break
        if st.get("state") == "FAILED":
            raise Erro("o arquivo do vídeo falhou no Google")
        time.sleep(6)
    return _http(f"{_base()}/{nome.group(1)}:download?alt=media", tempo=300, bruto=True), r.get("id", "")


_indisponivel = {}  # modelo → até quando pular (a conta não tem esse modelo)


def _modelos():
    c = config()
    lista = [c["modelo_gemini"], os.environ.get("JARVIS_VIDEO_MODELO", "")] + MODELOS_GEMINI
    lista = [m for i, m in enumerate(lista) if m and m not in lista[:i]]
    agora = time.time()
    return [m for m in lista if _indisponivel.get(m, 0) < agora] or lista


_conta = threading.local()


def gemini(texto, proporcao="16:9", resolucao="720p", primeiro=None, ultimo=None, anterior="", segundos=None,
           modelo_fixo="", conta=""):
    """Devolve (mp4, id_da_interacao, modelo). Usa a 1ª conta do Gemini fora do limite e passa para a próxima se der
    limite. conta (env, ex. GEMINI_API_KEY_2): editar um clipe só funciona na conta que o fez."""
    import chaves
    fixa = os.environ.get(conta, "") if conta else None

    def uma():
        r = _gemini_uma(texto, proporcao, resolucao, primeiro, ultimo, anterior, segundos, modelo_fixo)
        _conta.env = chaves.gemini_env(chaves.gemini_atual())
        return r
    try:
        return chaves.com_gemini(uma, chave=fixa, uso="video")
    except RuntimeError as e:
        if isinstance(e, Erro):
            raise
        raise Erro(str(e)) from None


def ultima_conta():
    return getattr(_conta, "env", "")


def _gemini_uma(texto, proporcao="16:9", resolucao="720p", primeiro=None, ultimo=None, anterior="", segundos=None,
                modelo_fixo=""):
    """Devolve (mp4, id_da_interacao, modelo). primeiro/ultimo: bytes de imagem; anterior: id para editar/estender."""
    seg = f" Duration: about {int(segundos)} seconds." if segundos else ""
    if primeiro or ultimo:
        entrada = []
        tags = []
        for img, tag in ((primeiro, "<FIRST_FRAME>"), (ultimo, "<LAST_FRAME>")):
            if img:
                entrada.append({"type": "image", "data": base64.b64encode(img).decode(),
                                "mime_type": "image/png" if img[:4] == b"\x89PNG" else "image/jpeg"})
                tags.append(tag)
        uso = ("Use this image as the starting frame." if tags == ["<FIRST_FRAME>"] else
               "Use these images as the first and last frames." if len(tags) == 2 else "Use this image as the last frame.")
        entrada.append({"type": "text", "text": f"{' '.join(tags)} {texto} {uso}{seg}"})
    else:
        entrada = texto + seg
    formato = {"type": "video", "aspect_ratio": proporcao, "resolution": resolucao}
    erros = []
    for modelo in ([modelo_fixo] if modelo_fixo else _modelos()):  # editar: o mesmo modelo que fez o clipe
        corpo = {"model": modelo, "input": entrada, "response_format": formato}
        if anterior:
            corpo = {"model": modelo, "previous_interaction_id": anterior, "input": texto + seg,
                     "response_format": formato}
        try:
            try:
                r = _http(f"{_base()}/interactions", corpo)
            except Erro as e:
                if getattr(e, "codigo", 0) == 400 and re.search(r"deliver|uri|4 ?MB|too large", str(e), re.I):
                    r = _http(f"{_base()}/interactions", {**corpo, "response_format": {**formato, "delivery": "uri"}})
                else:
                    raise
            mp4, iid = _baixar(r)
            _somar(modelo, segundos or 8, resolucao)
            return mp4, iid, modelo
        except Erro as e:
            erros.append(f"{modelo}: {e}")
            if anterior or not (getattr(e, "codigo", 0) in (400, 404) and re.search(
                    r"model|not found|not supported|unknown", str(e), re.I)):
                break  # erro que não é "modelo não existe": não adianta tentar outro modelo
            _indisponivel[modelo] = time.time() + 6 * 3600
    raise Erro(" | ".join(erros)[:600])


# ------------------------------------------------------------------ gerar e editar (arquivos + .json ao lado)
def _meta(caminho):
    try:
        with open(caminho + ".json", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def gerar(prompt, saida, formato="horizontal", quadro=None, quadro_final=None, segundos=None, resolucao=None,
          motor=None, editar_de=None):
    """Gera (ou edita, se editar_de = caminho de um clipe já feito) e grava `saida` (.mp4). Devolve a meta."""
    c = config()
    motor = motor or c["motor"]
    resolucao = resolucao or c["resolucao"]
    segundos = segundos or c["segundos"]
    prop = "9:16" if formato == "vertical" else "16:9"
    leia = (lambda p: open(p, "rb").read() if p else None)  # noqa: E731
    anterior, modelo_fixo, conta = "", "", ""
    if editar_de:
        m = _meta(editar_de)
        modelo_fixo = m.get("modelo", "")
        conta = m.get("conta") or "GEMINI_API_KEY"  # clipes antigos foram todos na conta principal
        if m.get("motor") != "gemini" or not m.get("interacao"):
            raise Erro("só dá para editar clipe do Gemini feito pelo Estúdio; para os outros, gere de novo")
        anterior, motor = m["interacao"], "gemini"
        formato = m.get("formato", formato)
        prop = "9:16" if formato == "vertical" else "16:9"
    import ferramentas
    # quem gera: o motor pedido; sem pedido, a ordem da 🧰 Central de ferramentas (vídeo) — e, fora do modo ESTRITO,
    # a próxima da lista se a primeira falhar
    if motor and (editar_de or motor != c["motor"]):
        motores = [motor]
    else:
        por_ordem = [m for f in ferramentas.ordem("video") for m, fm in MOTORES.items()
                     if fm == f and ferramentas.configurada(f)]
        motores = por_ordem or [motor]
        if ferramentas.config()["estrito"].get("video"):
            motores = motores[:1]
    erros = []
    for motor in motores:
        fid = MOTORES.get(motor, "gemini_video")
        try:
            if motor == "chatgpt":
                import chatgpt
                mp4, modelo = chatgpt.video_bytes(prompt, formato, segundos, quadro)
                iid = ""
            elif motor == "grok":
                mp4, iid, modelo = grok(prompt, prop, resolucao, leia(quadro), segundos)
            else:
                mp4, iid, modelo = gemini(prompt, prop, resolucao, leia(quadro), leia(quadro_final), anterior, segundos,
                                          modelo_fixo, conta)
                conta = ultima_conta()
            ferramentas.ok(fid)
            break
        except Exception as e:  # noqa: BLE001
            _tipo, explica = ferramentas.falhou(fid, e)
            erros.append(f"{ferramentas.FERRAMENTAS[fid][0]} falhou: {explica} ({str(e)[:250]}). Onde resolver: "
                         f"{ferramentas.FERRAMENTAS[fid][2]}")
    else:
        raise Erro(" | ".join(erros) + ". Avise o dono com esse erro real e espere; não improvise.")
    os.makedirs(os.path.dirname(os.path.abspath(saida)), exist_ok=True)
    with open(saida, "wb") as f:
        f.write(mp4)
    meta = {"prompt": prompt, "motor": motor, "modelo": modelo, "interacao": iid, "conta": conta, "formato": formato,
            "resolucao": resolucao, "segundos": segundos, "quando": time.strftime("%Y-%m-%d %H:%M"),
            "quadro": quadro or "", "editado_de": editar_de or "",
            "historico": (_meta(editar_de).get("historico", []) + [_meta(editar_de).get("prompt", "")]) if editar_de else []}
    with open(saida + ".json", "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
    return meta


def nome_livre(pasta, base="clipe"):
    os.makedirs(pasta, exist_ok=True)
    n = 1
    while os.path.exists(os.path.join(pasta, f"{base}-{n:02d}.mp4")):
        n += 1
    return os.path.join(pasta, f"{base}-{n:02d}.mp4")


def listar(pasta_producao):
    """Clipes de uma produção (pasta clipes/), do mais novo para o mais velho."""
    p = os.path.join(pasta_producao, "clipes")
    out = []
    try:
        nomes = sorted(os.listdir(p), reverse=True)
    except OSError:
        nomes = []
    for n in nomes:
        if n.endswith(".mp4"):
            caminho = os.path.join(p, n)
            out.append({"arquivo": f"clipes/{n}", **{k: v for k, v in _meta(caminho).items() if k != "historico"}})
    return out


# ------------------------------------------------------------------ tarefas em segundo plano (botões do painel)
def em_segundo_plano(pid, pasta, prompt, formato, quadro=None, editar_de=None, segundos=None, motor=None,
                     ao_terminar=None):
    tid = f"{pid}-{int(time.time() * 1000)}"
    saida = nome_livre(os.path.join(pasta, "clipes"))
    _tarefas[tid] = {"id": tid, "prod": pid, "estado": "gerando", "texto": prompt[:120], "desde": time.time(),
                     "editar": bool(editar_de)}

    def rodar():
        try:
            meta = gerar(prompt, saida, formato, quadro, None, segundos, None, motor, editar_de)
            _tarefas[tid].update(estado="pronto", arquivo=os.path.relpath(saida, pasta), modelo=meta["modelo"])
            if ao_terminar:
                ao_terminar(saida, meta, None)
        except Exception as e:  # noqa: BLE001
            _tarefas[tid].update(estado="erro", erro=str(e)[:400])
            if ao_terminar:
                ao_terminar(saida, None, e)
    threading.Thread(target=rodar, daemon=True).start()
    return tid


def tarefas(pid):
    agora = time.time()
    for k in [k for k, t in _tarefas.items() if agora - t["desde"] > 6 * 3600]:
        _tarefas.pop(k, None)
    return [t for t in _tarefas.values() if t["prod"] == pid][-10:]


REGRAS_CLIPE = """CLIPES COM IA (o "Flow" do Estúdio, sem limite de gasto):
- `jarvis-youtube clipe "descrição em inglês" --saida clipes/cena-03.mp4 [--quadro storyboard/cena-03.png]
  [--quadro-final fim.png] [--segundos 3-15] [--formato horizontal|vertical] [--resolucao 720p|1080p]` → gera um clipe
  (Gemini Omni; o motor pode ser trocado pelo dono para o ChatGPT). Leva de 1 a 5 minutos.
- `jarvis-youtube clipe-editar clipes/cena-03.mp4 "make the camera move slower, keep everything else"` → edita o clipe
  pronto, como no Flow (mesma cena, só a mudança pedida).
- O clipe aparece sozinho como prévia para o dono. Use para MOVIMENTO e fundo (estádio, cidade, objetos, natureza,
  abstrato); texto, números e legendas NÃO vão no prompt — vêm do modelo HTML por cima (ficam nítidos e certos).
- Use o quadro aprovado do storyboard como --quadro para o clipe seguir o layout. Sem pessoas reais, escudos/logos,
  personagens ou cenas de filmes/jogos reais."""
