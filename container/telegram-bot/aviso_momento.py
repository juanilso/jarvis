"""🚨 Aviso do momento: o que está acontecendo AGORA (instabilidade no servidor, manutenção, um app fora…) e o que o
cliente deve fazer. A Juliana e o auditor seguem este aviso antes de qualquer outra coisa, até ele vencer.

Painel: 💬 Conversas → 📋 Status → 🚨 Aviso do momento · Telegram: /aviso texto [6h] · /aviso off
"""
import json
import os
import re
import time

import jarvis_core as core

ARQ = os.path.join(core.CONFIG_DIR, "atendimento", "aviso_momento.json")


def ler():
    try:
        a = json.load(open(ARQ, encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return a if a.get("texto") and a.get("ate", 0) > time.time() else None


def definir(texto, horas=6):
    texto = re.sub(r"\s+", " ", str(texto or "")).strip()[:800]
    if not texto:
        return limpar()
    horas = max(0.25, min(float(horas or 6), 72))
    os.makedirs(os.path.dirname(ARQ), exist_ok=True)
    a = {"texto": texto, "desde": time.time(), "ate": time.time() + horas * 3600}
    tmp = ARQ + ".tmp"
    json.dump(a, open(tmp, "w", encoding="utf-8"), ensure_ascii=False)
    os.replace(tmp, ARQ)
    return a


def limpar():
    try:
        os.unlink(ARQ)
    except OSError:
        pass
    return None


def bloco():
    """Texto para o prompt (vazio quando não há aviso valendo)."""
    a = ler()
    if not a:
        return ""
    return ("AVISO DO MOMENTO, dado pelo dono às " + time.strftime("%H:%M", time.localtime(a["desde"])) +
            " (vale MAIS que o resto enquanto durar): " + a["texto"] + " — Se o cliente disser que parou, não abre, "
            "travou, foi bloqueado ou expirou, explique com calma que é isso que está acontecendo e passe o que fazer "
            "conforme o aviso (e o material de passo a passo, se houver). Nunca diga que o acesso dele foi bloqueado "
            "nem peça comprovante por causa disso.")


def comando(arg):
    """/aviso texto [6h] · /aviso off · /aviso (mostra)."""
    arg = (arg or "").strip()
    if not arg:
        a = ler()
        return ("🚨 Aviso do momento (até " + time.strftime("%d/%m %H:%M", time.localtime(a["ate"])) + "):\n" + a["texto"]
                if a else "Nenhum aviso do momento. Para criar: /aviso o servidor está instável; peça para fechar e abrir o app [6h]")
    if arg.lower() in ("off", "desligar", "limpar", "tirar", "fim", "acabou"):
        limpar()
        return "✅ Aviso do momento retirado. A Juliana volta ao atendimento normal."
    horas = 6
    m = re.search(r"\s*\[?(\d+(?:[.,]\d+)?)\s*h\]?\s*$", arg)
    if m:
        horas = float(m.group(1).replace(",", "."))
        arg = arg[:m.start()].strip()
    a = definir(arg, horas)
    return (f"🚨 Aviso do momento ligado até {time.strftime('%d/%m %H:%M', time.localtime(a['ate']))}. A Juliana e o "
            f"auditor passam isto a quem reclamar:\n{a['texto']}\n(/aviso off para tirar)")
