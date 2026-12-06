"""📨 Telegram no painel: guarda o TEXTO de tudo que passa pelo bot do Jarvis (o que você manda, o que o Jarvis
responde, os avisos e o canal de pagamentos), para ler pelo painel sem o app. Foto, áudio e vídeo aparecem só como
“[foto] legenda”. Os dois processos (web e Telegram) escrevem no mesmo arquivo (volume claude-config).

Segurança: códigos de confirmação (🔐, 6 dígitos) e qualquer coisa com cara de chave/token NUNCA são guardados —
o código continua sendo um segundo fator que só o app do Telegram mostra.
"""
import fcntl
import json
import os
import re
import time

import jarvis_core as core

DIR = os.path.join(core.CONFIG_DIR, "telegram")
ARQ = os.path.join(DIR, "espelho.jsonl")
FILA = os.path.join(DIR, "do-painel.jsonl")  # mensagens que você escreveu no painel, para o bot tratar
MAX_LINHAS = 6000

SEGREDO = re.compile(r"(🔐|c[oó]digo (de|para) confirma|\bok\s+\d{6}\b|confirmar.{0,40}\b\d{6}\b|senha\s*[:=]|"
                     r"\b(sk|pk|rk|xox[abp])-[A-Za-z0-9_-]{12,}|\b\d{8,10}:[A-Za-z0-9_-]{30,}|\bAIza[0-9A-Za-z_-]{30,}|"
                     r"\b(ghp|gho|github_pat)_[A-Za-z0-9_]{20,}|\beyJ[A-Za-z0-9_-]{20,}\.)", re.I)


def _limpar(texto):
    texto = str(texto or "")
    if SEGREDO.search(texto):
        return "🔒 (mensagem com código de confirmação ou chave — por segurança, só no app do Telegram)"
    return texto[:6000]


def _trava(arq):
    os.makedirs(DIR, exist_ok=True)
    f = open(arq + ".lock", "a")
    fcntl.flock(f, fcntl.LOCK_EX)
    return f


def registrar(direcao, texto, chat="", origem=""):
    """direcao: "voce" (você mandou), "jarvis" (o bot mandou) ou "canal" (canal/grupo de pagamentos)."""
    try:
        f = _trava(ARQ)
        try:
            with open(ARQ, "a", encoding="utf-8") as a:
                a.write(json.dumps({"t": time.time(), "d": direcao, "x": _limpar(texto), "c": str(chat), "o": origem},
                                   ensure_ascii=False) + "\n")
            if os.path.getsize(ARQ) > 4 * 1024 * 1024:  # corta o antigo
                linhas = open(ARQ, encoding="utf-8").readlines()[-MAX_LINHAS:]
                with open(ARQ + ".tmp", "w", encoding="utf-8") as a:
                    a.writelines(linhas)
                os.replace(ARQ + ".tmp", ARQ)
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)
            f.close()
    except Exception as e:  # noqa: BLE001
        print("espelho do Telegram:", e, flush=True)


def mensagem_recebida(msg, canal=False):
    """Uma mensagem que chegou ao bot (só texto; mídia vira um rótulo)."""
    rot = ""
    for k, r in (("photo", "[foto]"), ("voice", "[áudio]"), ("audio", "[áudio]"), ("video", "[vídeo]"),
                 ("video_note", "[vídeo]"), ("document", "[arquivo]"), ("animation", "[gif]"), ("sticker", "[figurinha]")):
        if msg.get(k):
            rot = r
            break
    texto = " ".join(x for x in (rot, msg.get("text") or msg.get("caption") or "") if x)
    chat = msg.get("chat") or {}
    registrar("canal" if canal else "voce", texto or "(sem texto)", chat.get("id", ""),
              chat.get("title") or chat.get("username") or "")


def listar(desde=0, limite=400, busca=""):
    try:
        with open(ARQ, encoding="utf-8") as a:
            linhas = a.readlines()[-4000:]
    except OSError:
        return []
    out = []
    b = busca.strip().lower()
    for ln in linhas:
        try:
            m = json.loads(ln)
        except ValueError:
            continue
        if m["t"] > desde and (not b or b in m["x"].lower()):
            out.append(m)
    return out[-limite:]


def do_painel(texto):
    """Você escreveu no painel “como se fosse no Telegram”: entra na fila que o bot trata (como uma mensagem sua)."""
    texto = str(texto or "").strip()[:4000]
    if not texto:
        raise ValueError("mensagem vazia")
    f = _trava(FILA)
    try:
        with open(FILA, "a", encoding="utf-8") as a:
            a.write(json.dumps({"t": time.time(), "x": texto}, ensure_ascii=False) + "\n")
    finally:
        fcntl.flock(f, fcntl.LOCK_UN)
        f.close()


def pegar_fila():
    """Para o bot: tira as mensagens escritas no painel (mais antigas que 10 min são descartadas)."""
    if not os.path.exists(FILA):
        return []
    f = _trava(FILA)
    try:
        try:
            linhas = open(FILA, encoding="utf-8").readlines()
        except OSError:
            linhas = []
        open(FILA, "w").close()
    finally:
        fcntl.flock(f, fcntl.LOCK_UN)
        f.close()
    out = []
    for ln in linhas:
        try:
            m = json.loads(ln)
        except ValueError:
            continue
        if time.time() - m["t"] < 600:
            out.append(m["x"])
    return out
