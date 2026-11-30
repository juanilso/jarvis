"""Instagram: o Jarvis publica no seu perfil profissional (feed, carrossel e Reels) pela API oficial da Meta.

- API com login do Instagram (graph.instagram.com): não precisa de Página do Facebook. A conta tem que ser
  profissional (Comercial ou Criador). Limite da Meta: 100 publicações por 24 h (carrossel conta como uma).
- Token: você gera no painel de desenvolvedores da Meta (Instagram › Configuração da API com login do Instagram ›
  Gerar token) e cola no painel do Jarvis (🧠 Cérebro › 📸 Instagram). Ele vale 60 dias; o Jarvis renova sozinho a
  cada 20 dias e te avisa no Telegram se não conseguir. Fica em <config do Claude>/jarvis-instagram.json (600) e
  nunca volta para o navegador.
- A Meta baixa a imagem/vídeo de um endereço PÚBLICO. Por isso há um servidor mínimo na porta 8092 que só entrega
  arquivos com um link aleatório que vence em 3 horas (nada do painel fica exposto). Na VPS ele sai na internet pelo
  Tailscale Funnel: ./instagram-configurar.sh (porta 10000).
- Imagem: a Meta só aceita JPEG; proporção do feed de 4:5 a 1,91:1 (o banner vertical vira 4:5 com fundo desfocado).
- Tudo que o Jarvis gera com IA sai com o selo "Informações de IA" (is_ai_generated), como pede a Meta.
- Link na legenda não é clicável no Instagram: para ofertas, use "link na bio".
"""
import io
import json
import os
import re
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

CONFIG_DIR = os.path.expanduser(os.environ.get("CLAUDE_CONFIG_DIR", "~/.claude"))
ARQ = os.path.join(CONFIG_DIR, "jarvis-instagram.json")
ARQ_MIDIA = os.path.join(CONFIG_DIR, "jarvis-instagram-midia.json")
PASTA_TMP = os.path.join(CONFIG_DIR, "instagram-tmp")
VERSAO = os.environ.get("JARVIS_IG_VERSAO", "v27.0")
GRAPH = os.environ.get("JARVIS_IG_GRAPH", "https://graph.instagram.com")
PORTA_PUBLICA = int(os.environ.get("JARVIS_PUBLICO_PORT", "8092"))
VALIDADE_LINK = 3 * 3600
UA = "jarvis-instagram/1.0"
PADRAO = {"token": "", "token_quando": 0, "expira": 0, "ig_id": "", "usuario": "", "tipo_conta": "",
          "publico_url": "", "auto_jogos": False, "jogos_feed": True, "jogos_reels": True,
          "legenda_jogos": "⚽ Jogos de hoje, {dia}\n\n{lista}\n\nOnde assistir e horários: salve este post e "
                           "acompanhe todo dia. 🔔\n\n#futebol #jogosdehoje #futebolbrasileiro #ondeassistir",
          "ia": True, "postados": {}, "historico": []}
_trava = threading.Lock()
_ocupado = {"ate": 0, "acao": ""}


class Erro(RuntimeError):
    pass


# ------------------------------------------------------------------ configuração
def _ler():
    try:
        with open(ARQ, encoding="utf-8") as f:
            c = json.load(f)
    except (OSError, ValueError):
        c = {}
    return {**PADRAO, **{k: v for k, v in c.items() if k in PADRAO}}


def _gravar(c):
    os.makedirs(CONFIG_DIR, exist_ok=True)
    tmp = ARQ + ".tmp"
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
        json.dump(c, f, ensure_ascii=False)
    os.replace(tmp, ARQ)


def _url_publica(c=None):
    return ((c or _ler()).get("publico_url") or os.environ.get("JARVIS_PUBLICO_URL", "")).rstrip("/")


def publico():
    c = _ler()
    t = c["token"]
    dias = int((c["expira"] - time.time()) / 86400) if c["expira"] else None
    return {"conectado": bool(t and c["ig_id"]), "usuario": c["usuario"], "tipo_conta": c["tipo_conta"],
            "token": ("···" + t[-4:]) if len(t) > 8 else "", "expira_dias": dias, "publico_url": _url_publica(c),
            "auto_jogos": c["auto_jogos"], "jogos_feed": c["jogos_feed"], "jogos_reels": c["jogos_reels"],
            "legenda_jogos": c["legenda_jogos"], "ia": c["ia"], "historico": c["historico"][-15:][::-1],
            "ocupado": ocupado(), "acao": _ocupado.get("acao", "")}


def salvar_config(novo):
    with _trava:
        c = _ler()
        for k in ("auto_jogos", "jogos_feed", "jogos_reels", "ia"):
            if k in novo:
                c[k] = bool(novo[k])
        if "legenda_jogos" in novo:
            c["legenda_jogos"] = str(novo["legenda_jogos"] or "")[:2000] or PADRAO["legenda_jogos"]
        if "publico_url" in novo:
            u = str(novo["publico_url"] or "").strip().rstrip("/")
            if u:
                p = urllib.parse.urlparse(u)
                if p.scheme != "https" or not p.hostname or p.path not in ("", "/") or p.query:
                    raise ValueError("endereço público inválido (ex.: https://sua-vps.ts.net:10000)")
            c["publico_url"] = u
        _gravar(c)
    return publico()


# ------------------------------------------------------------------ Graph API
def _graph(caminho, params=None, metodo="GET", token=None, tempo=120):
    c = _ler()
    token = token or c["token"]
    if not token:
        raise Erro("Instagram não conectado: cole o token no painel (🧠 Cérebro › 📸 Instagram)")
    url = caminho if caminho.startswith("http") else f"{GRAPH}/{VERSAO}/{caminho.lstrip('/')}"
    params = {k: v for k, v in (params or {}).items() if v is not None}
    cab = {"Authorization": "Bearer " + token, "User-Agent": UA}
    if metodo == "GET":
        if params:
            url += ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
        req = urllib.request.Request(url, headers=cab)
    else:
        req = urllib.request.Request(url, data=urllib.parse.urlencode(params).encode(), method=metodo,
                                     headers={**cab, "Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urllib.request.urlopen(req, timeout=tempo) as r:
            return json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        corpo = e.read().decode(errors="replace")
        try:
            err = json.loads(corpo).get("error") or {}
            msg = err.get("error_user_msg") or err.get("message") or corpo
            cod = f" (código {err.get('code')}{'/' + str(err['error_subcode']) if err.get('error_subcode') else ''})"
        except (ValueError, AttributeError):
            msg, cod = corpo, ""
        raise Erro(f"Instagram recusou (HTTP {e.code}){cod}: {str(msg)[:300]}") from None
    except urllib.error.URLError as e:
        raise Erro(f"sem conexão com o Instagram ({e.reason})") from None


def conectar(token):
    """Confere o token colado, descobre a conta e guarda. Devolve publico()."""
    token = (token or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_\-.|]{40,600}", token):
        raise ValueError("token com formato inesperado (copie o token inteiro, sem espaços)")
    eu = _graph("me", {"fields": "user_id,username,account_type"}, token=token)
    ig = str(eu.get("user_id") or eu.get("id") or "")
    if not ig:
        raise Erro("o Instagram não devolveu a conta deste token")
    tipo = str(eu.get("account_type") or "")
    with _trava:
        c = _ler()
        c.update(token=token, token_quando=time.time(), expira=time.time() + 60 * 86400, ig_id=ig,
                 usuario=str(eu.get("username") or ""), tipo_conta=tipo)
        _gravar(c)
    return publico()


def desconectar():
    with _trava:
        c = _ler()
        c.update(token="", token_quando=0, expira=0, ig_id="", usuario="", tipo_conta="")
        _gravar(c)


def renovar(forcar=False):
    """Renova o token (60 dias de novo). A Meta só renova token com mais de 24 h."""
    c = _ler()
    if not c["token"]:
        return False
    idade = time.time() - (c["token_quando"] or 0)
    if not forcar and idade < 20 * 86400:
        return False
    r = _graph(f"{GRAPH}/refresh_access_token", {"grant_type": "ig_refresh_token", "access_token": c["token"]})
    novo = r.get("access_token")
    if not novo:
        raise Erro("a Meta não devolveu o token renovado")
    with _trava:
        c = _ler()
        c.update(token=novo, token_quando=time.time(),
                 expira=time.time() + int(r.get("expires_in") or 60 * 86400))
        _gravar(c)
    return True


def limite():
    c = _ler()
    r = _graph(f"{c['ig_id']}/content_publishing_limit", {"fields": "quota_usage,config"})
    d = (r.get("data") or [{}])[0]
    return {"usados": d.get("quota_usage"), "total": (d.get("config") or {}).get("quota_total")}


# ------------------------------------------------------------------ mídia pública (links que vencem)
def _midias():
    try:
        with open(ARQ_MIDIA, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _salvar_midias(m):
    os.makedirs(CONFIG_DIR, exist_ok=True)
    agora = time.time()
    m = {k: v for k, v in m.items() if v.get("ate", 0) > agora}
    tmp = ARQ_MIDIA + ".tmp"
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
        json.dump(m, f)
    os.replace(tmp, ARQ_MIDIA)


def link_publico(caminho):
    base = _url_publica()
    if not base:
        raise Erro("falta o endereço público (a Meta baixa a mídia dele). Na VPS: ./instagram-configurar.sh e "
                   "cole o endereço no painel (📸 Instagram)")
    ext = os.path.splitext(caminho)[1].lower()
    tok = secrets.token_hex(24)
    with _trava:
        m = _midias()
        m[tok] = {"arq": os.path.realpath(caminho), "ate": time.time() + VALIDADE_LINK}
        _salvar_midias(m)
    return f"{base}/m/{tok}{ext}", tok


def revogar(tokens):
    with _trava:
        m = _midias()
        for t in tokens:
            m.pop(t, None)
        _salvar_midias(m)


class _Publico(BaseHTTPRequestHandler):
    server_version = "jarvis-midia"
    sys_version = ""

    def log_message(self, *a):
        pass

    def _entregar(self, corpo):
        mt = re.fullmatch(r"/m/([0-9a-f]{48})\.(jpg|jpeg|mp4)", self.path.split("?", 1)[0])
        info = _midias().get(mt.group(1)) if mt else None
        if not info or info.get("ate", 0) < time.time() or not os.path.isfile(info.get("arq", "")) \
                or not os.path.realpath(info["arq"]).startswith(os.path.realpath(PASTA_TMP) + os.sep):
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        tam = os.path.getsize(info["arq"])
        self.send_response(200)
        self.send_header("Content-Type", "video/mp4" if mt.group(2) == "mp4" else "image/jpeg")
        self.send_header("Content-Length", str(tam))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Robots-Tag", "noindex")
        self.end_headers()
        if corpo:
            with open(info["arq"], "rb") as f:
                while True:
                    b = f.read(1 << 16)
                    if not b:
                        break
                    self.wfile.write(b)

    def do_GET(self):  # noqa: N802
        self._entregar(True)

    def do_HEAD(self):  # noqa: N802
        self._entregar(False)


_servidor = {"ok": False}


def iniciar():
    """Servidor público de mídia + renovação do token (chamado pelo painel ao iniciar)."""
    if _servidor["ok"]:
        return
    _servidor["ok"] = True
    try:
        srv = ThreadingHTTPServer(("0.0.0.0", PORTA_PUBLICA), _Publico)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
    except OSError as e:
        print("instagram: servidor de mídia não subiu:", e, flush=True)

    def vigiar():
        while True:
            time.sleep(3600)
            try:
                renovar()
            except Exception as e:  # noqa: BLE001
                c = _ler()
                if c["expira"] and c["expira"] - time.time() < 7 * 86400:
                    try:
                        import rotinas
                        rotinas.avisar_telegram(f"📸 Não consegui renovar o token do Instagram ({str(e)[:150]}). "
                                                "Gere outro no painel da Meta e cole no painel do Jarvis.")
                    except Exception:  # noqa: BLE001
                        pass
            try:  # limpa arquivos temporários velhos
                for n in os.listdir(PASTA_TMP):
                    p = os.path.join(PASTA_TMP, n)
                    if time.time() - os.path.getmtime(p) > VALIDADE_LINK + 3600:
                        os.remove(p)
            except OSError:
                pass
    threading.Thread(target=vigiar, daemon=True).start()


def testar_publico():
    """Cria um JPEG de teste, pega pelo endereço público (o mesmo caminho que a Meta usa) e confere."""
    from PIL import Image
    os.makedirs(PASTA_TMP, exist_ok=True)
    p = os.path.join(PASTA_TMP, f"teste-{secrets.token_hex(4)}.jpg")
    Image.new("RGB", (64, 64), (225, 48, 108)).save(p, "JPEG")
    url, tok = link_publico(p)
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=25) as r:
            ok = r.status == 200 and r.read()[:2] == b"\xff\xd8"
        return {"ok": ok, "texto": "✅ a Meta consegue baixar daqui" if ok else "respondeu, mas não veio a imagem"}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "texto": f"não abriu de fora ({type(e).__name__}: {str(e)[:150]}). Rode "
                                      "./instagram-configurar.sh na VPS e confira o endereço"}
    finally:
        revogar([tok])
        try:
            os.remove(p)
        except OSError:
            pass


# ------------------------------------------------------------------ preparar arquivos
def preparar_imagem(caminho):
    """JPEG 1080 de largura, proporção aceita no feed (4:5 a 1,91:1); fora disso, encaixa em 4:5 com fundo desfocado."""
    from PIL import Image, ImageFilter
    im = Image.open(caminho).convert("RGB")
    r = im.width / im.height
    if r < 0.8 or r > 1.91:
        W, H = 1080, 1350
        esc = max(W / im.width, H / im.height)
        fundo = im.resize((int(im.width * esc) + 1, int(im.height * esc) + 1))
        x, y = (fundo.width - W) // 2, (fundo.height - H) // 2
        fundo = fundo.crop((x, y, x + W, y + H)).filter(ImageFilter.GaussianBlur(30))
        frente = im.copy()
        frente.thumbnail((W, H), Image.LANCZOS)
        fundo.paste(frente, ((W - frente.width) // 2, (H - frente.height) // 2))
        im = fundo
    elif im.width != 1080:
        im = im.resize((1080, int(1080 / r)), Image.LANCZOS)
    os.makedirs(PASTA_TMP, exist_ok=True)
    saida = os.path.join(PASTA_TMP, f"{secrets.token_hex(8)}.jpg")
    im.save(saida, "JPEG", quality=90, optimize=True)
    return saida


def preparar_video(caminho):
    os.makedirs(PASTA_TMP, exist_ok=True)
    saida = os.path.join(PASTA_TMP, f"{secrets.token_hex(8)}.mp4")
    try:
        os.link(caminho, saida)
    except OSError:
        import shutil
        shutil.copyfile(caminho, saida)
    return saida


def _e_video(caminho):
    return os.path.splitext(caminho)[1].lower() in (".mp4", ".mov", ".m4v")


# ------------------------------------------------------------------ publicar
def ocupado():
    return _ocupado["ate"] > time.time()


def _esperar(cid, tempo):
    fim = time.time() + tempo
    st = {}
    while time.time() < fim:
        st = _graph(cid, {"fields": "status_code,status"})
        if st.get("status_code") == "FINISHED":
            return
        if st.get("status_code") in ("ERROR", "EXPIRED"):
            raise Erro(f"a Meta não processou a mídia: {st.get('status') or st.get('status_code')}")
        time.sleep(10)
    raise Erro("a Meta demorou demais para processar a mídia (tente de novo mais tarde)")


def publicar(arquivos, legenda="", reels=True, ia=None, origem="painel"):  # noqa: ARG001 (reels: compatibilidade)
    """arquivos: 1 imagem (feed), 1 vídeo (Reels) ou 2 a 10 itens (carrossel). Devolve {id, link}."""
    c = _ler()
    if not (c["token"] and c["ig_id"]):
        raise Erro("Instagram não conectado: cole o token no painel (🧠 Cérebro › 📸 Instagram)")
    arquivos = [a for a in arquivos if a and os.path.isfile(a)]
    if not arquivos:
        raise Erro("nenhum arquivo para publicar")
    if len(arquivos) > 10:
        raise Erro("carrossel aceita até 10 itens")
    ia = c["ia"] if ia is None else bool(ia)
    legenda = (legenda or "")[:2200]
    if len(re.findall(r"#\w+", legenda)) > 30:
        raise Erro("a legenda passa de 30 hashtags (limite do Instagram)")
    ig = c["ig_id"]
    tokens, temporarios = [], []
    _ocupado.update(ate=time.time() + 1200, acao=f"publicando {len(arquivos)} item(ns)")
    try:
        def link(a):
            p = preparar_video(a) if _e_video(a) else preparar_imagem(a)
            temporarios.append(p)
            u, t = link_publico(p)
            tokens.append(t)
            return u
        selo = "true" if ia else None
        if len(arquivos) == 1:
            a = arquivos[0]
            if _e_video(a):
                # vídeo único sempre sai como Reels (a Meta não publica mais "vídeo de feed")
                params = {"media_type": "REELS", "video_url": link(a), "caption": legenda, "is_ai_generated": selo}
            else:
                params = {"image_url": link(a), "caption": legenda, "is_ai_generated": selo}
            cid = _graph(f"{ig}/media", params, "POST")["id"]
            _esperar(cid, 600 if _e_video(a) else 120)
        else:
            filhos = []
            for a in arquivos:
                p = ({"media_type": "VIDEO", "video_url": link(a)} if _e_video(a) else {"image_url": link(a)})
                p["is_carousel_item"] = "true"
                fid = _graph(f"{ig}/media", p, "POST")["id"]
                _esperar(fid, 600 if _e_video(a) else 120)
                filhos.append(fid)
            cid = _graph(f"{ig}/media", {"media_type": "CAROUSEL", "children": ",".join(filhos), "caption": legenda,
                                         "is_ai_generated": selo}, "POST")["id"]
            _esperar(cid, 120)
        mid = _graph(f"{ig}/media_publish", {"creation_id": cid}, "POST").get("id")
        if not mid:
            raise Erro("a Meta não confirmou a publicação")
        try:
            permalink = _graph(mid, {"fields": "permalink"}).get("permalink", "")
        except Erro:
            permalink = ""
        reg = {"quando": time.strftime("%Y-%m-%d %H:%M"), "id": mid, "link": permalink, "itens": len(arquivos),
               "tipo": "carrossel" if len(arquivos) > 1 else ("reels" if _e_video(arquivos[0]) else "imagem"),
               "legenda": legenda[:120], "origem": origem}
        with _trava:
            c = _ler()
            c["historico"] = (c["historico"] + [reg])[-100:]
            _gravar(c)
        return reg
    finally:
        _ocupado.update(ate=0, acao="")
        revogar(tokens)
        # os temporários ficam até a limpeza (a Meta pode reler o vídeo logo depois de publicar)


# ------------------------------------------------------------------ jogos do dia (automático)
def _lista_jogos(d):
    linhas = []
    for j in (d.get("jogos") or [])[:25]:
        casa, fora = j.get("casa") or j.get("mandante") or "", j.get("fora") or j.get("visitante") or ""
        hora = j.get("hora") or j.get("horario") or ""
        canal = ", ".join(j.get("canais") or []) if isinstance(j.get("canais"), list) else str(j.get("canais") or "")
        if casa and fora:
            linhas.append(f"🕐 {hora} {casa} x {fora}" + (f" · 📺 {canal}" if canal else ""))
    if not linhas:  # formato desconhecido: usa o texto dos grupos sem a formatação do WhatsApp
        return re.sub(r"[*_~]", "", d.get("texto") or "")[:1700]
    return "\n".join(linhas)


def legenda_jogos(d):
    c = _ler()
    dia = d.get("dia", "")
    try:
        import datetime as dt
        x = dt.date.fromisoformat(dia)
        dia = x.strftime("%d/%m")
    except ValueError:
        pass
    return c["legenda_jogos"].replace("{dia}", dia).replace("{lista}", _lista_jogos(d))[:2200]


def publicar_jogos(d=None, forcar=False):
    """Banner (feed/carrossel) e vídeo vertical (Reels) dos jogos de hoje. Não repete no mesmo dia (salvo forcar)."""
    import jogos
    d = d or jogos.do_dia()
    if not d or not d.get("jogos"):
        return "sem jogos gerados hoje"
    c = _ler()
    dia = d.get("dia", "")
    feito = set(c["postados"].get(dia) or [])
    legenda = legenda_jogos(d)
    res = []
    if c["jogos_feed"] and (forcar or "feed" not in feito) and d.get("imagens"):
        try:
            # a capa com fotos reais dos destaques não vai para o Instagram (combinado com o dono)
            r = publicar([i for i in d["imagens"] if not str(i).endswith("-jogos-capa.png")][:10], legenda, origem="jogos")
            feito.add("feed")
            res.append(f"banner ✅ {r.get('link') or r['id']}")
        except Exception as e:  # noqa: BLE001
            res.append(f"banner ❌ {str(e)[:200]}")
    if c["jogos_reels"] and (forcar or "reels" not in feito) and d.get("video") and os.path.exists(d["video"]):
        try:
            r = publicar([d["video"]], legenda, origem="jogos")
            feito.add("reels")
            res.append(f"Reels ✅ {r.get('link') or r['id']}")
        except Exception as e:  # noqa: BLE001
            res.append(f"Reels ❌ {str(e)[:200]}")
    with _trava:
        c = _ler()
        c["postados"] = {k: v for k, v in c["postados"].items() if k >= dia[:8]}  # guarda só o mês atual
        c["postados"][dia] = sorted(feito)
        _gravar(c)
    return " · ".join(res) or "nada a publicar (já publicado hoje ou desligado)"


def apos_jogos(d):
    """Chamado quando os jogos do dia ficam prontos: publica sozinho se estiver ligado."""
    c = _ler()
    if not (c["auto_jogos"] and c["token"] and c["ig_id"]):
        return

    def rodar():
        r = publicar_jogos(d)
        try:
            import rotinas
            rotinas.avisar_telegram(f"📸 Instagram (jogos de hoje): {r}")
        except Exception:  # noqa: BLE001
            pass
    threading.Thread(target=rodar, daemon=True).start()


def situacao_escritorio():
    c = _ler()
    if ocupado():
        return {"estado": "trabalhando", "texto": _ocupado.get("acao") or "publicando"}
    if not (c["token"] and c["ig_id"]):
        return {"estado": "desligado", "texto": "não conectado (🧠 Cérebro › 📸 Instagram)"}
    ult = c["historico"][-1] if c["historico"] else None
    return {"estado": "livre", "texto": f"@{c['usuario']}" + (f" · último post {ult['quando']}" if ult else " · pronto")}


REGRA = """## Instagram
Publicar no Instagram do dono: `jarvis-instagram publicar arquivo1 [arquivo2…] --legenda "texto"` (1 imagem = feed,
1 vídeo = Reels, 2 a 10 = carrossel; arquivos em /workspace, como os da galeria do ChatGPT). `jarvis-instagram jogos`
publica o banner e o Reels dos jogos de hoje. Publicar é ação pública: só quando o dono pedir ou estiver em rotina que
ele ligou; mostre a legenda antes se ele não a escreveu. Link na legenda não é clicável (use "link na bio")."""
