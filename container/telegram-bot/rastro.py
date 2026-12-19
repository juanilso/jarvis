"""🩺 Rastro de cada resposta do atendimento: para saber ONDE o erro nasce.

Para cada resposta guarda: o que o cliente mandou (com o que a leitura de imagem/vídeo/áudio entendeu e por qual IA),
qual modelo respondeu, o que a IA QUIS dizer (bruto), o que FOI enviado, e cada coisa do sistema que mudou a resposta
no caminho (mensagem pronta do pagamento, trava da verdade, correção de app/link, pausa, Paulo, LIBERAR…).

Guarda 7 dias, até 80 respostas por conversa. Não guarda senha nem token (as respostas já passam pela proteção).
"""
import hashlib
import json
import os
import re
import threading
import time

import jarvis_core as core

DIR = os.path.join(core.CONFIG_DIR, "atendimento", "rastro")
_trava = threading.Lock()


def _arq(linha, chat):
    return os.path.join(DIR, hashlib.sha256(f"{int(linha)}|{chat}".encode()).hexdigest()[:24] + ".jsonl")


def registrar(linha, chat, cliente, bruto, final, mudancas=(), modelo="", leitura="", origem="ia"):
    try:
        item = {"t": time.time(), "cliente": str(cliente or "")[:2500], "bruto": str(bruto or "")[:2500],
                "final": str(final or "")[:2500], "mudancas": [str(m)[:300] for m in (mudancas or [])][:12],
                "modelo": str(modelo or "")[:60], "leitura": str(leitura or "")[:200], "origem": origem}
        os.makedirs(DIR, exist_ok=True)
        arq = _arq(linha, chat)
        with _trava:
            try:
                ls = open(arq, encoding="utf-8").readlines()[-79:]
            except OSError:
                ls = []
            corte = time.time() - 7 * 86400
            ls = [x for x in ls if x.strip() and json.loads(x).get("t", 0) > corte]
            ls.append(json.dumps(item, ensure_ascii=False) + "\n")
            tmp = arq + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                f.writelines(ls)
            os.replace(tmp, arq)
    except Exception as x:  # noqa: BLE001
        print("rastro:", type(x).__name__, x, flush=True)


def ler(linha, chat, n=30):
    try:
        ls = open(_arq(linha, chat), encoding="utf-8").readlines()[-n:]
    except OSError:
        return []
    out = []
    for x in ls:
        try:
            out.append(json.loads(x))
        except ValueError:
            pass
    return out


def resumo(linha, chat, n=8):
    """Linhas curtas para a revisão do cérebro: o que o sistema mudou em cada resposta."""
    out = []
    for r in ler(linha, chat, n):
        hm = time.strftime("%d/%m %H:%M", time.localtime(r["t"]))
        partes = [f"[{hm}] modelo: {r.get('modelo') or '?'}"]
        if r.get("leitura"):
            partes.append(f"leitura de mídia por: {r['leitura']}")
        if r.get("origem") != "ia":
            partes.append(f"resposta NÃO escrita pela IA ({r.get('origem')})")
        if r.get("mudancas"):
            partes.append("o sistema mudou: " + "; ".join(r["mudancas"]))
        elif r.get("bruto") and r.get("final") and _norm(r["bruto"]) != _norm(r["final"]):
            partes.append("a resposta enviada é diferente da que a IA escreveu")
        out.append(" · ".join(partes))
    return "\n".join(out)


def _norm(t):
    return re.sub(r"\W+", " ", str(t or "").lower()).strip()


def texto(linha, chat, n=30, nome=""):
    """Diagnóstico em texto (para baixar e mandar para análise)."""
    rs = ler(linha, chat, n)
    cab = f"🩺 DIAGNÓSTICO · conversa {nome or ''} {chat.split('@')[0][-4:].rjust(4, '*')} · número {linha}\n"
    if not rs:
        return cab + "(sem rastro: as respostas começam a ser registradas a partir da versão 2.34)"
    out = [cab]
    for r in rs:
        out.append("─" * 40)
        out.append(time.strftime("%d/%m %H:%M:%S", time.localtime(r["t"])) + f" · modelo: {r.get('modelo') or '?'}"
                   + (f" · leitura de mídia: {r['leitura']}" if r.get("leitura") else "")
                   + (f" · origem: {r['origem']}" if r.get("origem") != "ia" else ""))
        out.append("CLIENTE: " + _mascarar(r.get("cliente")))
        if r.get("bruto") and _norm(r["bruto"]) != _norm(r.get("final")):
            out.append("IA QUIS DIZER: " + _mascarar(r["bruto"]))
        out.append("ENVIADO: " + _mascarar(r.get("final")))
        for m in r.get("mudancas") or []:
            out.append("  ↳ " + m)
    return "\n".join(out)


def _mascarar(t):
    """Para o arquivo que você vai compartilhar: esconde telefones e chaves PIX longas."""
    t = str(t or "")
    t = re.sub(r"\b(\d{2})\d{5,9}(\d{2})\b", r"\1•••••\2", t)
    t = re.sub(r"[\w.+-]+@[\w-]+\.[\w.]+", "•••@•••", t)
    return t
