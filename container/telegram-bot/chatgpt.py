"""ChatGPT: mais um agente do Jarvis, para criar imagem e vídeo (e texto) pela sua chave da OpenAI ou do seu gateway.

Tudo configurável no painel (🧠 Cérebro › 🎨 ChatGPT), sem terminal:
- Endereço do gateway (padrão: https://api.openai.com/v1), a chave e os modelos (texto, imagem, vídeo).
  A chave fica na central de chaves (OPENAI_API_KEY, arquivo 600). Trocar o endereço APAGA a chave salva: assim
  ninguém desvia a sua chave para outro servidor só mudando o endereço (cole a chave de novo junto).
- Imagem: POST /images/generations (ou /images/edits com imagens de referência). Se o gateway não tiver essa rota,
  tenta a ferramenta image_generation da Responses API.
- Vídeo: POST /videos (padrão OpenAI que gateways seguem). A API de vídeos da própria OpenAI (Sora 2) foi desligada em
  24/09/2026: o vídeo só sai se o SEU gateway oferecer um modelo de vídeo. Sem isso, "animar" faz um vídeo grátis a
  partir da imagem (zoom suave com ffmpeg).
- Agente: conversa com você pelo painel e pelo Jarvis ("Jarvis, pede ao ChatGPT…"); ele decide quando criar imagem,
  editar, gerar ou animar vídeo (ferramentas). Tudo vai para a galeria <KB>/chatgpt (o Jarvis e o Instagram usam daí).

Regras de conteúdo: nada de pessoas reais (jogadores, artistas, políticos), escudos/logos oficiais ou personagens com
direitos autorais. Artes de jogos usam jogadores genéricos com as cores dos times.
"""
import base64
import io
import ipaddress
import json
import os
import re
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

CONFIG_DIR = os.path.expanduser(os.environ.get("CLAUDE_CONFIG_DIR", "~/.claude"))
ARQ_CFG = os.path.join(CONFIG_DIR, "jarvis-chatgpt.json")
KB = os.path.expanduser(os.environ.get("KB_DIR", "/workspace/.jarvis-kb"))
DIR = os.path.join(KB, "chatgpt")
ENV_CHAVE = "OPENAI_API_KEY"
URL_PADRAO = "https://api.openai.com/v1"
UA = "jarvis-chatgpt/1.0"
NOME = "ChatGPT"
PADRAO = {"url": "", "modelo_texto": "", "modelo_imagem": "gpt-image-2", "modelo_video": "",
          "qualidade": "auto", "segundos": 8, "fonte": "propria"}
# fonte "claude": usa o MESMO gateway já configurado para o Claude (ANTHROPIC_BASE_URL + a chave dele, no .env.claude),
# pedindo os modelos GPT dele. Nada novo para cadastrar; a chave do Claude só vai para o endereço do próprio Claude.
TAMANHOS = {"quadrado": "1024x1024", "vertical": "1024x1536", "horizontal": "1536x1024", "retrato": "1024x1536"}  # noqa: E501
_trava = threading.Lock()
_ocupado = {"ate": 0, "acao": ""}
_auto = {}  # modelo de texto escolhido sozinho (por endereço)


class Erro(RuntimeError):
    pass


# ------------------------------------------------------------------ configuração
def config():
    try:
        with open(ARQ_CFG, encoding="utf-8") as f:
            c = json.load(f)
    except (OSError, ValueError):
        c = {}
    return {**PADRAO, **{k: v for k, v in c.items() if k in PADRAO}}


def _gravar_cfg(c):
    os.makedirs(CONFIG_DIR, exist_ok=True)
    tmp = ARQ_CFG + ".tmp"
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
        json.dump(c, f, ensure_ascii=False)
    os.replace(tmp, ARQ_CFG)


def validar_url(url):
    url = (url or "").strip().rstrip("/")
    if not url:
        return ""
    # colou o endereço completo do fornecedor (…/v1/chat/completions)? fica só a base (…/v1)
    url = re.sub(r"/(chat/completions|completions|responses|images/generations|videos(/generations)?)$", "", url, flags=re.I)
    p = urllib.parse.urlparse(url)
    if p.scheme not in ("https", "http") or not p.hostname or p.username or p.password or p.query or p.fragment:
        raise ValueError("endereço inválido (ex.: https://meu-gateway.com/v1)")
    if p.scheme == "http":  # http só dentro da VPS (contêiner do docker ou IP interno)
        host = p.hostname
        interno = "." not in host
        try:
            interno = interno or ipaddress.ip_address(host).is_private
        except ValueError:
            pass
        if not interno:
            raise ValueError("use https (http só para um gateway dentro da própria VPS)")
    return url


def _modelo_ok(m):
    m = str(m or "").strip()
    if m and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/@+-]{0,120}", m):
        raise ValueError(f"nome de modelo inválido: {m[:40]}")
    return m


def salvar_config(novo):
    """Devolve (config, url_mudou). Quem chama apaga a chave se o endereço mudou (ver web.py)."""
    c = config()
    mudou = False
    if "url" in novo:
        u = validar_url(novo.get("url"))
        u = "" if u == URL_PADRAO else u
        mudou = u != c["url"]
        c["url"] = u
    for k in ("modelo_texto", "modelo_imagem", "modelo_video"):
        if k in novo:
            c[k] = _modelo_ok(novo[k])
    if novo.get("qualidade") in ("auto", "low", "medium", "high"):
        c["qualidade"] = novo["qualidade"]
    if "segundos" in novo:
        try:
            c["segundos"] = max(4, min(20, int(novo["segundos"])))
        except (TypeError, ValueError):
            pass
    if novo.get("fonte") in ("propria", "claude"):
        if novo["fonte"] == "claude" and not gateway_claude()[0]:
            raise ValueError("não achei o gateway do Claude neste serviço (ANTHROPIC_BASE_URL e a chave no .env.claude)")
        c["fonte"] = novo["fonte"]
    _gravar_cfg(c)
    return c, mudou


def gateway_claude():
    """(base OpenAI-compatível, chave) do gateway do Claude, ou ("", "") se não houver gateway próprio."""
    b = (os.environ.get("ANTHROPIC_BASE_URL") or "").strip().rstrip("/")
    k = os.environ.get("ANTHROPIC_AUTH_TOKEN") or os.environ.get("ANTHROPIC_API_KEY") or ""
    if not b or "api.anthropic.com" in b or not k:
        return "", ""
    if not b.endswith("/v1"):
        b += "/v1"
    return b, k


def _do_claude():
    return config().get("fonte") == "claude"


def _chave():
    if _do_claude():
        return gateway_claude()[1]
    try:
        import chaves
        chaves.aplicar()
    except Exception:  # noqa: BLE001
        pass
    return os.environ.get(ENV_CHAVE, "")


def base():
    if _do_claude():
        return gateway_claude()[0] or URL_PADRAO
    u = config()["url"] or URL_PADRAO
    if urllib.parse.urlparse(u).path in ("", "/"):
        u += "/v1"
    return u


def configurado():
    return bool(_chave())


def motivo_sem_chave():
    """Por que não há chave (para o painel explicar em vez de só dizer "sem chave")."""
    if _do_claude():
        return "a opção “usar o gateway do Claude” está ligada, mas este serviço não tem ANTHROPIC_BASE_URL e a chave"
    try:
        import chaves
        no_painel = chaves._ler().get(ENV_CHAVE)
        original = chaves._original.get(ENV_CHAVE, "")
    except Exception:  # noqa: BLE001
        no_painel, original = None, ""
    if no_painel == "":
        return ("a chave foi desligada no painel (isso acontece quando o endereço do gateway é trocado sem colar a "
                "chave junto, ou quando ela é removida em 🔑 Chaves). Cole a chave de novo aqui, com a senha do painel"
                + (", ou use “voltar ao .env” em 🔑 Chaves (há uma no .env)" if original else ""))
    outras = [k for k in ("OPENAI_KEY", "CHATGPT_API_KEY", "GPT_API_KEY", "OPENAI_TOKEN", "JARVIS_VIDEO_GATEWAY_KEY")
              if os.environ.get(k)]
    if outras:
        return (f"achei uma chave com outro nome ({', '.join(outras)}), mas o ChatGPT usa OPENAI_API_KEY. Cole a chave "
                "aqui no painel (mais simples) ou renomeie no .env")
    return "nenhuma chave salva. Abra ⚙️ Configuração, cole a chave, digite a senha do painel e clique em 💾 Salvar"


def publico():
    c = config()
    k = _chave()
    gb, _gk = gateway_claude()
    return {**c, "url_efetiva": base(), "chave": ("···" + k[-4:]) if len(k) > 8 else ("definida" if k else ""),
            "gateway_claude": gb,
            "configurado": bool(k), "motivo": "" if k else motivo_sem_chave(), "ocupado": ocupado(), "acao": _ocupado.get("acao", "")}


# ------------------------------------------------------------------ HTTP
def _cab(tipo=None):
    k = _chave()
    if not k:
        raise Erro("ChatGPT sem chave: configure no painel (🧠 Cérebro › 🎨 ChatGPT)")
    c = {"Authorization": "Bearer " + k, "User-Agent": UA}
    if _do_claude():  # alguns gateways do Claude pedem a chave neste cabeçalho
        c["x-api-key"] = k
    if tipo:
        c["Content-Type"] = tipo
    return c


def _pedir(caminho, corpo=None, tipo="application/json", tempo=180, bruto=False, metodo=None):
    url = caminho if caminho.startswith("http") else base() + caminho
    dados = json.dumps(corpo).encode() if isinstance(corpo, (dict, list)) else corpo
    req = urllib.request.Request(url, data=dados, headers=_cab(tipo if dados is not None else None), method=metodo)
    try:
        with urllib.request.urlopen(req, timeout=tempo) as r:
            b = r.read()
    except urllib.error.HTTPError as e:
        msg = e.read().decode(errors="replace")[:400]
        try:
            msg = json.loads(msg).get("error", {}).get("message") or msg
        except (ValueError, AttributeError):
            pass
        err = Erro(f"HTTP {e.code}: {str(msg)[:300]}")
        err.codigo = e.code
        raise err from None
    except urllib.error.URLError as e:
        raise Erro(f"sem conexão com o gateway ({e.reason})") from None
    return b if bruto else json.loads(b.decode() or "{}")


def _multipart(campos, arquivos):
    """campos: {nome: valor}; arquivos: [(campo, nome_arquivo, bytes, mime)]."""
    b = "jarvis" + uuid.uuid4().hex
    partes = []
    for k, v in campos.items():
        partes.append(f"--{b}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode())
    for campo, nome, dados, mime in arquivos:
        partes.append(f"--{b}\r\nContent-Disposition: form-data; name=\"{campo}\"; filename=\"{nome}\"\r\n"
                      f"Content-Type: {mime}\r\n\r\n".encode() + dados + b"\r\n")
    partes.append(f"--{b}--\r\n".encode())
    return b"".join(partes), f"multipart/form-data; boundary={b}"


def modelos():
    """Lista do gateway, separada em texto / imagem / vídeo."""
    ids = sorted({m.get("id", "") for m in (_pedir("/models", tempo=40).get("data") or []) if m.get("id")})
    img = [m for m in ids if re.search(r"image|dall-e", m, re.I)]
    vid = [m for m in ids if re.search(r"sora|video|veo|kling|wan|hailuo|seedance|runway", m, re.I)]
    txt = [m for m in ids if m not in img and m not in vid
           and not re.search(r"embed|whisper|tts|audio|transcri|realtime|moderation|search", m, re.I)]
    if _do_claude():  # no gateway do Claude, mostra primeiro os GPT (os Claude continuam lá para quem quiser)
        txt = sorted(txt, key=lambda m: (not re.search(r"gpt|^o\d", m, re.I), m))
    return {"texto": txt, "imagem": img, "video": vid}


def modelo_texto():
    m = config()["modelo_texto"]
    if m:
        return m
    if base() in _auto:
        return _auto[base()]
    escolhido = "gpt-5"
    try:
        txt = modelos()["texto"]
        for rx in (r"^gpt-5(\.\d+)?$", r"^gpt-5(\.\d+)?-chat", r"^gpt-5", r"^gpt-4\.1$", r"^gpt-4o$", r"^gpt"):
            achou = [m for m in txt if re.search(rx, m) and "mini" not in m and "nano" not in m]
            if achou:
                escolhido = sorted(achou, key=lambda n: [-int(x) for x in re.findall(r"\d+", n)[:2]])[0]
                break
        else:
            escolhido = txt[0] if txt else escolhido
    except Exception:  # noqa: BLE001
        pass
    _auto[base()] = escolhido
    return escolhido


# ------------------------------------------------------------------ texto
def texto(mensagens, ferramentas=None, maximo=1500):
    corpo = {"model": modelo_texto(), "messages": mensagens}
    if ferramentas:
        corpo["tools"] = ferramentas
    r = _pedir("/chat/completions", corpo, tempo=240)
    try:
        return r["choices"][0]["message"]
    except (KeyError, IndexError, TypeError):
        raise Erro("resposta inesperada do gateway: " + json.dumps(r)[:200]) from None


def ver_imagem(pedido, imagens_b64, maximo=500):
    """Visão pelo gateway OpenAI do painel (reserva do robô do WhatsApp quando o Claude e o Gemini falham)."""
    if not configurado():
        raise RuntimeError("ChatGPT não configurado")
    conteudo = [{"type": "text", "text": pedido}] + [
        {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + b}} for b in imagens_b64[:4]]
    m = texto([{"role": "user", "content": conteudo}], maximo=maximo)
    t = (m or {}).get("content") if isinstance(m, dict) else m
    if not t:
        raise RuntimeError("o ChatGPT não respondeu sobre a imagem")
    return str(t).strip()


def transcrever(mp3, nome="audio.mp3"):
    """Transcrição pelo gateway OpenAI (/audio/transcriptions), reserva do robô do WhatsApp."""
    if not configurado():
        raise RuntimeError("ChatGPT não configurado")
    erros = []
    for modelo in ("gpt-4o-mini-transcribe", "whisper-1", "gpt-4o-transcribe"):
        corpo, tipo = _multipart({"model": modelo, "language": "pt", "response_format": "json"},
                                 [("file", nome, mp3, "audio/mpeg")])
        try:
            r = _pedir("/audio/transcriptions", corpo, tipo=tipo, tempo=180)
            return str(r.get("text") or "").strip()
        except Erro as e:
            erros.append(f"{modelo}: {e}")
            if getattr(e, "codigo", 0) not in (400, 404, 422):
                break
    raise RuntimeError(" | ".join(erros)[:300])


def testar():
    if not _chave():
        return {"ok": False, "texto": "chave não configurada"}
    try:
        m = texto([{"role": "user", "content": "Responda só: ok"}])
        return {"ok": True, "texto": f"funcionando ({modelo_texto()}): {str(m.get('content') or '')[:40]}"}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "texto": f"{type(e).__name__}: {str(e)[:250]}"}


# ------------------------------------------------------------------ galeria
def _idx():
    return os.path.join(DIR, "galeria.json")


def galeria(n=60):
    try:
        with open(_idx(), encoding="utf-8") as f:
            itens = json.load(f)
    except (OSError, ValueError):
        itens = []
    return [i for i in itens if os.path.exists(i.get("arquivo", ""))][-n:][::-1]


def item(gid):
    return next((i for i in galeria(400) if i["id"] == gid), None)


def guardar(dados, ext, tipo, prompt, origem, extra=None):
    os.makedirs(DIR, exist_ok=True)
    gid = time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]
    arq = os.path.join(DIR, f"{gid}.{ext}")
    with open(arq, "wb") as f:
        f.write(dados)
    reg = {"id": gid, "tipo": tipo, "prompt": prompt[:1500], "arquivo": arq, "quando": time.strftime("%Y-%m-%d %H:%M"),
           "origem": origem, **(extra or {})}
    with _trava:
        try:
            with open(_idx(), encoding="utf-8") as f:
                itens = json.load(f)
        except (OSError, ValueError):
            itens = []
        itens.append(reg)
        for velho in itens[:-300]:  # guarda as últimas 300
            try:
                os.remove(velho["arquivo"])
            except OSError:
                pass
        tmp = _idx() + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(itens[-300:], f, ensure_ascii=False)
        os.replace(tmp, _idx())
    return reg


def apagar(gid):
    with _trava:
        try:
            with open(_idx(), encoding="utf-8") as f:
                itens = json.load(f)
        except (OSError, ValueError):
            itens = []
        fica = []
        for i in itens:
            if i["id"] == gid:
                try:
                    os.remove(i["arquivo"])
                except OSError:
                    pass
            else:
                fica.append(i)
        with open(_idx(), "w", encoding="utf-8") as f:
            json.dump(fica, f, ensure_ascii=False)


# ------------------------------------------------------------------ imagem
def _bytes_da_resposta(r):
    for d in r.get("data") or []:
        if d.get("b64_json"):
            return base64.b64decode(d["b64_json"])
        if d.get("url"):
            if d["url"].startswith("data:"):
                return base64.b64decode(d["url"].split(",", 1)[1])
            with urllib.request.urlopen(urllib.request.Request(d["url"], headers={"User-Agent": UA}), timeout=120) as f:
                return f.read()
    return None


def _png(caminho, maximo=1536):
    from PIL import Image
    im = Image.open(caminho).convert("RGB")
    im.thumbnail((maximo, maximo))
    b = io.BytesIO()
    im.save(b, "PNG")
    return b.getvalue()


def imagem_bytes(prompt, formato="quadrado", referencias=None, qualidade=None, fundo=None):
    """Devolve (png_bytes, de_onde). referencias: caminhos de imagens (edição / referência de estilo).
    fundo="transparent": PNG com fundo transparente (mascote, ícone, recorte)."""
    c = config()
    tam = TAMANHOS.get(formato, formato if re.fullmatch(r"\d{3,4}x\d{3,4}|auto", str(formato)) else "1024x1024")
    q = qualidade or c["qualidade"]
    modelo = c["modelo_imagem"] or "gpt-image-2"
    erros = []
    try:
        if referencias:
            campos = {"model": modelo, "prompt": prompt[:30000], "size": tam, "n": "1"}
            if q != "auto":
                campos["quality"] = q
            if fundo:
                campos.update(background=fundo, output_format="png")
            arqs = [("image[]", f"ref{i}.png", _png(p), "image/png") for i, p in enumerate(referencias[:8])]
            corpo, tipo = _multipart(campos, arqs)
            r = _pedir("/images/edits", corpo, tipo, tempo=400)
        else:
            corpo = {"model": modelo, "prompt": prompt[:30000], "size": tam, "n": 1}
            if q != "auto":
                corpo["quality"] = q
            if fundo:
                corpo.update(background=fundo, output_format="png")
            r = _pedir("/images/generations", corpo, tempo=400)
        dados = _bytes_da_resposta(r)
        if dados:
            return dados, f"ChatGPT ({modelo})"
        erros.append("o gateway respondeu sem imagem")
    except Erro as e:
        erros.append(str(e))
        if getattr(e, "codigo", 0) not in (404, 405, 501):
            raise Erro("; ".join(erros)) from None
    # plano B: Responses API com a ferramenta image_generation (alguns gateways só têm essa)
    conteudo = [{"type": "input_text", "text": prompt[:30000]}]
    for p in (referencias or [])[:4]:
        conteudo.append({"type": "input_image", "image_url": "data:image/png;base64," + base64.b64encode(_png(p)).decode()})
    try:
        r = _pedir("/responses", {"model": modelo_texto(), "input": [{"role": "user", "content": conteudo}],
                                  "tools": [{"type": "image_generation", "size": tam}]}, tempo=400)
        for o in r.get("output") or []:
            if o.get("type") == "image_generation_call" and o.get("result"):
                return base64.b64decode(o["result"]), f"ChatGPT ({modelo_texto()} + image_generation)"
        erros.append("Responses API sem imagem")
    except Erro as e:
        erros.append(f"Responses: {e}")
    raise Erro("; ".join(erros)[:500])


def criar_imagem(prompt, formato="quadrado", referencias=None, origem="painel"):
    dados, de = imagem_bytes(prompt, formato, referencias)
    return guardar(dados, "png", "imagem", prompt, origem, {"formato": formato, "de": de,
                                                             "editada": bool(referencias)})


# ------------------------------------------------------------------ vídeo
def _tamanho_video(formato):
    return "1280x720" if formato == "horizontal" else "720x1280"


def video_bytes(prompt, formato="vertical", segundos=None, imagem=None, modelo=None):
    """MP4 pelo /videos do gateway. imagem: caminho de uma imagem para servir de primeiro quadro."""
    c = config()
    modelo = modelo or c["modelo_video"]
    if not modelo:
        raise Erro("escolha o modelo de vídeo do seu gateway no painel (🎨 ChatGPT). A API de vídeos da própria "
                   "OpenAI foi desligada em 24/09/2026; sem modelo de vídeo, use “animar imagem” (grátis).")
    seg = str(segundos or c["segundos"])
    tam = _tamanho_video(formato)
    campos = {"model": modelo, "prompt": prompt[:30000], "seconds": seg, "size": tam}
    try:
        if imagem:
            from PIL import Image
            w, h = (int(x) for x in tam.split("x"))
            im = Image.open(imagem).convert("RGB")
            esc = max(w / im.width, h / im.height)
            im = im.resize((int(im.width * esc) + 1, int(im.height * esc) + 1))
            x, y = (im.width - w) // 2, (im.height - h) // 2
            b = io.BytesIO()
            im.crop((x, y, x + w, y + h)).save(b, "PNG")
            corpo, tipo = _multipart(campos, [("input_reference", "quadro.png", b.getvalue(), "image/png")])
            job = _pedir("/videos", corpo, tipo, tempo=180)
        else:
            try:
                job = _pedir("/videos", campos, tempo=180)
            except Erro as e:
                if getattr(e, "codigo", 0) in (400, 415, 422) and re.search(r"multipart|form", str(e), re.I):
                    corpo, tipo = _multipart(campos, [])
                    job = _pedir("/videos", corpo, tipo, tempo=180)
                else:
                    raise
    except Erro as e:
        if getattr(e, "codigo", 0) in (404, 405, 501):
            raise Erro("o seu gateway não tem a API de vídeos (/videos). Use “animar imagem” (grátis) ou escolha "
                       "outro provedor de vídeo") from None
        raise
    vid = job.get("id")
    if not vid:
        raise Erro("o gateway não devolveu o id do vídeo: " + json.dumps(job)[:200])
    fim = time.time() + 900
    while job.get("status") not in ("completed", "succeeded") and time.time() < fim:
        if job.get("status") in ("failed", "cancelled", "error"):
            raise Erro(f"o gateway não gerou o vídeo: {str(job.get('error') or job)[:200]}")
        time.sleep(8)
        job = _pedir(f"/videos/{vid}", tempo=60)
    if job.get("status") not in ("completed", "succeeded"):
        raise Erro("o vídeo demorou mais de 15 minutos")
    return _pedir(f"/videos/{vid}/content", tempo=300, bruto=True), f"ChatGPT ({modelo})"


def animar_bytes(imagem, formato="vertical", segundos=8):
    """Vídeo grátis: a imagem com zoom suave (ffmpeg), MP4 H.264 com trilha muda (aceito pelo Instagram)."""
    w, h = (1920, 1080) if formato == "horizontal" else (1080, 1920)
    seg = max(3, min(30, int(segundos or 8)))
    saida = f"/tmp/jarvis-animar-{uuid.uuid4().hex[:8]}.mp4"
    filtro = (f"scale={w * 2}:{h * 2}:force_original_aspect_ratio=increase,crop={w * 2}:{h * 2},"
              f"zoompan=z='min(zoom+0.0009,1.15)':d={seg * 30}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
              f":s={w}x{h}:fps=30,format=yuv420p")
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-i", imagem, "-f", "lavfi", "-i",
           "anullsrc=channel_layout=stereo:sample_rate=44100", "-vf", filtro, "-t", str(seg), "-c:v", "libx264",
           "-preset", "veryfast", "-crf", "22", "-c:a", "aac", "-shortest", "-movflags", "+faststart", saida]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if r.returncode or not os.path.exists(saida):
        raise Erro("não consegui animar a imagem: " + (r.stderr or "")[-200:])
    with open(saida, "rb") as f:
        dados = f.read()
    os.remove(saida)
    return dados


def criar_video(prompt, formato="vertical", segundos=None, imagem=None, origem="painel"):
    dados, de = video_bytes(prompt, formato, segundos, imagem)
    return guardar(dados, "mp4", "video", prompt, origem, {"formato": formato, "de": de})


def animar(imagem, formato="vertical", segundos=8, origem="painel", prompt="(animação da imagem)"):
    return guardar(animar_bytes(imagem, formato, segundos), "mp4", "video", prompt, origem,
                   {"formato": formato, "de": "animação grátis (ffmpeg)"})


# ------------------------------------------------------------------ agente
PROMPT = """Você é o ChatGPT, o diretor de arte do Jarvis (orquestrador de projetos do Juanilson). Você cria imagens e
vídeos sob pedido: banners, artes de post, capas, thumbnails, fundos para vídeos, Reels, artes de ofertas.
Hoje é {hoje}. Fale em português do Brasil, curto e direto.

FERRAMENTAS: criar_imagem, editar_imagem (parte de uma imagem da galeria), criar_video (modelo de vídeo do gateway)
e animar_imagem (vídeo grátis com zoom a partir de uma imagem). Use-as em vez de só descrever. Escreva o prompt da
ferramenta em inglês, detalhado (composição, luz, estilo, cores, onde fica o texto). Texto que deve aparecer na arte vai
entre aspas, em português, curto. Formatos: quadrado (feed), retrato/vertical (Stories, Reels, Status), horizontal (TV,
YouTube). Se criar_video falhar por falta de modelo de vídeo, ofereça animar_imagem.

REGRAS (não negocie): nada de pessoas reais identificáveis (jogadores, artistas, políticos), escudos, logos ou marcas
oficiais, personagens com direitos autorais ou cenas de filmes. Jogo de futebol: jogadores genéricos de costas ou
desfocados, com as cores dos times. Nada de conteúdo sexual, violento ou enganoso (preço, depoimento ou "antes e
depois" inventados). Mensagem com [POR VOZ]: responda curto, como fala.
Ao terminar, diga em uma linha o que fez e o id do item da galeria (o Jarvis usa esse id)."""

FERRAMENTAS = [
    {"type": "function", "function": {"name": "criar_imagem", "description": "Cria uma imagem nova.", "parameters": {
        "type": "object", "properties": {"prompt": {"type": "string"},
                                         "formato": {"type": "string", "enum": ["quadrado", "retrato", "horizontal"]}},
        "required": ["prompt"]}}},
    {"type": "function", "function": {"name": "editar_imagem", "description": "Edita/usa como referência uma imagem da galeria (padrão: a última).", "parameters": {
        "type": "object", "properties": {"prompt": {"type": "string"}, "id": {"type": "string"},
                                         "formato": {"type": "string", "enum": ["quadrado", "retrato", "horizontal"]}},
        "required": ["prompt"]}}},
    {"type": "function", "function": {"name": "criar_video", "description": "Gera um vídeo com IA (modelo de vídeo do gateway). id opcional: imagem da galeria como primeiro quadro.", "parameters": {
        "type": "object", "properties": {"prompt": {"type": "string"}, "id": {"type": "string"},
                                         "formato": {"type": "string", "enum": ["vertical", "horizontal"]},
                                         "segundos": {"type": "integer"}}, "required": ["prompt"]}}},
    {"type": "function", "function": {"name": "animar_imagem", "description": "Vídeo grátis com zoom suave a partir de uma imagem da galeria (padrão: a última).", "parameters": {
        "type": "object", "properties": {"id": {"type": "string"}, "formato": {"type": "string", "enum": ["vertical", "horizontal"]},
                                         "segundos": {"type": "integer"}}}}},
]


def _hoje():
    return time.strftime("%Y-%m-%d")


def ocupado():
    return _ocupado["ate"] > time.time()


def _anotar(papel, txt, origem, midias=None):
    os.makedirs(DIR, exist_ok=True)
    with open(os.path.join(DIR, "conversa.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps({"t": time.time(), "p": papel, "x": txt[:6000], "o": origem, "m": midias or []},
                           ensure_ascii=False) + "\n")


def historico(n=40):
    try:
        with open(os.path.join(DIR, "conversa.jsonl"), encoding="utf-8") as f:
            return [json.loads(x) for x in f.readlines()[-n:]]
    except (OSError, ValueError):
        return []


def _ultima_imagem():
    return next((i for i in galeria(100) if i["tipo"] == "imagem"), None)


def _executar(nome, args, origem):
    fmt = args.get("formato")
    if nome == "criar_imagem":
        return criar_imagem(args.get("prompt", ""), fmt or "quadrado", None, origem)
    if nome == "editar_imagem":
        base_ = item(args["id"]) if args.get("id") else _ultima_imagem()
        if not base_:
            raise Erro("não há imagem na galeria para editar")
        return criar_imagem(args.get("prompt", ""), fmt or base_.get("formato") or "quadrado", [base_["arquivo"]], origem)
    if nome == "criar_video":
        ref = item(args["id"]) if args.get("id") else None
        return criar_video(args.get("prompt", ""), fmt or "vertical", args.get("segundos"),
                           ref["arquivo"] if ref and ref["tipo"] == "imagem" else None, origem)
    if nome == "animar_imagem":
        base_ = item(args["id"]) if args.get("id") else _ultima_imagem()
        if not base_:
            raise Erro("não há imagem na galeria para animar")
        return animar(base_["arquivo"], fmt or "vertical", args.get("segundos") or 8, origem, base_["prompt"])
    raise Erro(f"ferramenta desconhecida: {nome}")


def conversar(txt, origem="painel", voz=False):
    """Devolve (texto_final, [itens da galeria criados])."""
    with _trava:
        if ocupado():
            raise Erro("o ChatGPT ainda está terminando o pedido anterior")
        _ocupado.update(ate=time.time() + 1800, acao=txt[:60])
    _anotar("dono", txt, origem)
    criados = []
    try:
        msgs = [{"role": "system", "content": __import__("papeis").formatar("chatgpt", PROMPT, hoje=_hoje())}]
        for h in historico(16)[:-1]:
            conteudo = h["x"] + (f"\n[itens criados: {', '.join(h['m'])}]" if h.get("m") else "")
            msgs.append({"role": "user" if h["p"] == "dono" else "assistant", "content": conteudo})
        ult = _ultima_imagem()
        msgs.append({"role": "user", "content": ("[POR VOZ] " if voz else "") + txt
                     + (f"\n(última imagem da galeria: {ult['id']})" if ult else "")})
        final = ""
        usar_ferramentas = True
        for _ in range(5):
            try:
                m = texto(msgs, FERRAMENTAS if usar_ferramentas else None)
            except Erro as e:
                if usar_ferramentas and getattr(e, "codigo", 0) in (400, 422):  # gateway sem tools: modo simples
                    usar_ferramentas = False
                    msgs[0]["content"] += ("\nSEM FERRAMENTAS neste gateway: para criar, responda com uma linha "
                                           "IMAGEM[formato]: <prompt em inglês> (ou ANIMAR[vertical]).")
                    continue
                raise
            chamadas = m.get("tool_calls") or []
            if not chamadas:
                final = (m.get("content") or "").strip()
                if not usar_ferramentas:
                    for fmt, p in re.findall(r"IMAGEM\[(\w+)\]:\s*(.+)", final):
                        criados.append(criar_imagem(p.strip(), fmt, None, origem))
                    if re.search(r"ANIMAR\[(\w+)\]", final) and _ultima_imagem():
                        fmt = re.search(r"ANIMAR\[(\w+)\]", final).group(1)
                        u = _ultima_imagem()
                        criados.append(animar(u["arquivo"], fmt, 8, origem, u["prompt"]))
                    final = re.sub(r"(IMAGEM|ANIMAR)\[\w+\]:?.*", "", final).strip() or "Pronto."
                break
            msgs.append({"role": "assistant", "content": m.get("content") or "", "tool_calls": chamadas})
            for ch in chamadas:
                fn = ch.get("function") or {}
                try:
                    args = json.loads(fn.get("arguments") or "{}")
                except ValueError:
                    args = {}
                _ocupado["acao"] = f"{fn.get('name')}: {str(args.get('prompt') or '')[:50]}"
                try:
                    reg = _executar(fn.get("name"), args, origem)
                    criados.append(reg)
                    saida = {"ok": True, "id": reg["id"], "tipo": reg["tipo"], "de": reg.get("de")}
                except Exception as e:  # noqa: BLE001
                    saida = {"ok": False, "erro": str(e)[:300]}
                msgs.append({"role": "tool", "tool_call_id": ch.get("id"), "content": json.dumps(saida, ensure_ascii=False)})
        else:
            final = final or "Fiz o que deu; confira a galeria."
    finally:
        _ocupado.update(ate=0, acao="")
    final = final or "(sem resposta)"
    _anotar("chatgpt", final, origem, [c["id"] for c in criados])
    return final, criados


def em_segundo_plano(txt, origem="painel", ao_terminar=None):
    if ocupado():
        return False
    _ocupado.update(ate=time.time() + 1800, acao=txt[:60])

    def rodar():
        _ocupado["ate"] = 0
        try:
            final, criados = conversar(txt, origem)
        except Exception as e:  # noqa: BLE001
            final, criados = f"⚠ {type(e).__name__}: {str(e)[:250]}", []
            _anotar("chatgpt", final, origem)
        if ao_terminar:
            try:
                ao_terminar(final, criados)
            except Exception:  # noqa: BLE001
                pass
    threading.Thread(target=rodar, daemon=True).start()
    return True


def situacao_escritorio():
    if ocupado():
        return {"estado": "trabalhando", "texto": "criando: " + (_ocupado.get("acao") or "")}
    if not configurado():
        return {"estado": "desligado", "texto": "sem chave (🧠 Cérebro › 🎨 ChatGPT)"}
    return {"estado": "livre", "texto": "pronto para criar imagem e vídeo"}


REGRA = """## ChatGPT (imagem e vídeo)
Imagem e vídeo com IA (artes de post, banners, capas, thumbnails, fundos de vídeo, Reels) são do agente **ChatGPT**
(chave/gateway do dono, plano ilimitado: pode usar à vontade). Comandos (rodam na hora e devolvem o caminho do arquivo):
- Imagem para qualquer trabalho: prefira `jarvis-imagem "…" --saida arq.png` (segue a ordem de ferramentas do dono).
- `jarvis-gpt imagem "descrição" [--formato quadrado|retrato|horizontal] [--ref arquivo.png]` (só ChatGPT, vai à galeria)
- `jarvis-gpt video "descrição" [--formato vertical|horizontal] [--segundos 8] [--imagem arquivo.png]`
- `jarvis-gpt animar arquivo.png [--formato vertical]`  (vídeo grátis com zoom; use se não houver modelo de vídeo)
- `jarvis-gpt pedir "pedido completo"` (o agente decide e responde no painel e no Telegram) · `jarvis-gpt galeria`
Sem pessoas reais, escudos/logos oficiais ou personagens com direitos autorais."""
