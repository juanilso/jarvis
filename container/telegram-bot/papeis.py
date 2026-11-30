"""Papéis (prompts) dos agentes do Jarvis fora do Estúdio YouTube, editáveis pelo painel (🧠 Cérebro › 🧩 Agentes).

Para cada agente: o papel completo (substitui o padrão do código; vazio = padrão), instruções suas (somadas ao papel)
e "✨ o Jarvis escreve": ele propõe um papel melhor e você revisa e aplica. As 10 versões anteriores ficam guardadas.
O Jarvis (orquestrador) só aceita instruções suas: o núcleo dele (regras de segurança, skill orquestrador) não é
substituível pelo painel. Os agentes do YouTube são configurados no próprio Estúdio (⚙️ de cada um).
Guardado em <config do Claude>/jarvis-papeis.json.
"""
import json
import os
import re
import threading
import time

CONFIG_DIR = os.path.expanduser(os.environ.get("CLAUDE_CONFIG_DIR", "~/.claude"))
ARQ = os.path.join(CONFIG_DIR, "jarvis-papeis.json")
_trava = threading.Lock()


def _padrao_juliana():
    import atendente
    return atendente.AGENTE


def _padrao_reginaldo():
    import reginaldo
    return reginaldo.PROMPT


def _padrao_chatgpt():
    import chatgpt
    return chatgpt.PROMPT


# id: (nome, descrição, função que devolve o papel padrão ou None = só instruções extras)
AGENTES = {
    "jarvis": ("🤖 Jarvis", "Orquestrador: recebe seus pedidos e toca os projetos. Aqui só entram instruções suas "
                           "(o núcleo e as regras de segurança dele não mudam pelo painel).", None),
    "juliana": ("💬 Juliana", "Supervisora do atendimento do WhatsApp (treina o robô com você)", _padrao_juliana),
    "reginaldo": ("🧑‍💼 Reginaldo", "Seu assistente pessoal e ponte com o resto do Jarvis", _padrao_reginaldo),
    "chatgpt": ("🎨 ChatGPT", "Cria imagens e vídeos com a sua chave/gateway", _padrao_chatgpt),
}


def _ler():
    try:
        with open(ARQ, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _gravar(d):
    os.makedirs(CONFIG_DIR, exist_ok=True)
    tmp = ARQ + ".tmp"
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tmp, ARQ)


def padrao(aid):
    f = AGENTES.get(aid, (None, None, None))[2]
    try:
        return f() if f else ""
    except Exception:  # noqa: BLE001
        return ""


def info(aid):
    d = _ler().get(aid, {})
    return {"id": aid, "nome": AGENTES[aid][0], "descricao": AGENTES[aid][1], "editavel": AGENTES[aid][2] is not None,
            "padrao": padrao(aid), "prompt": d.get("prompt", ""), "extra": d.get("extra", ""),
            "versoes": d.get("versoes", [])[-10:], "proposta": d.get("proposta")}


def todos():
    return [info(a) for a in AGENTES]


def salvar(aid, dados):
    if aid not in AGENTES:
        raise ValueError("agente desconhecido")
    with _trava:
        d = _ler()
        a = d.setdefault(aid, {})
        if "extra" in dados:
            a["extra"] = str(dados["extra"] or "").strip()[:6000]
        if "prompt" in dados and AGENTES[aid][2] is not None:
            novo = str(dados["prompt"] or "").strip()[:16000]
            if novo == padrao(aid).strip():
                novo = ""
            if novo != a.get("prompt", ""):
                if a.get("prompt"):
                    a["versoes"] = (a.get("versoes", []) + [{"quando": time.strftime("%Y-%m-%d %H:%M"),
                                                             "texto": a["prompt"]}])[-10:]
                a["prompt"] = novo
        if dados.get("descartar_proposta"):
            a.pop("proposta", None)
        _gravar(d)
    return info(aid)


def papel(aid, texto_padrao):
    """O papel que o agente usa: o seu (se houver) ou o padrão; mais as suas instruções."""
    d = _ler().get(aid, {})
    base = d.get("prompt") or texto_padrao
    if d.get("extra"):
        base += "\n\nINSTRUÇÕES DO DONO (valem acima do resto deste papel, exceto regras de segurança):\n" + d["extra"]
    return base


def formatar(aid, texto_padrao, **campos):
    """Como papel(), preenchendo {campos} do modelo (ex.: {linha}, {hoje}). Papel escrito sem os campos
    também funciona: o que faltar vai no fim."""
    t = papel(aid, texto_padrao)
    faltando = []
    for k, v in campos.items():
        if "{" + k + "}" in t:
            t = t.replace("{" + k + "}", str(v))
        elif k in ("regra", "panorama"):
            faltando.append(str(v))
    t = t.replace("{{", "{").replace("}}", "}")  # os modelos do código usavam .format()
    return t + ("\n\n" + "\n\n".join(faltando) if faltando else "")


def extra(aid):
    return _ler().get(aid, {}).get("extra", "")


def gerar(aid, objetivo="", ao_terminar=None):
    """O Jarvis escreve um papel melhor; fica como proposta para você aplicar."""
    import jarvis_core as core
    if aid not in AGENTES or AGENTES[aid][2] is None:
        raise ValueError("esse agente só aceita instruções (não um papel completo)")
    atual = papel(aid, padrao(aid))
    pedido = (f"Reescreva o PAPEL (prompt de sistema) do agente {AGENTES[aid][0]} ({AGENTES[aid][1]}). Objetivo do dono: "
              f"{objetivo or 'que ele entenda melhor o papel dele, não se perca e responda com mais qualidade'}.\n\n"
              f"PAPEL ATUAL:\n{atual}\n\nRegras: português do Brasil; mantenha TODAS as regras de segurança e de "
              "privacidade, as ferramentas e os campos entre chaves (ex.: {linha}, {hoje}, {regra}, {panorama}) "
              "exatamente como estão; organize em seções curtas (quem é, o que faz, processo, o que nunca faz, como "
              "responde); acrescente critérios concretos. Devolva SÓ o papel entre <<<PAPEL e PAPEL>>>.")

    def rodar():
        resp, erros = [], []

        def ev(e):
            if e.get("tipo") == "resposta" and e.get("texto"):
                resp.append(e["texto"])
            elif e.get("tipo") == "erro":
                erros.append(e.get("texto", ""))
        try:
            pasta = os.path.join(os.path.expanduser(os.environ.get("KB_DIR", "/workspace/.jarvis-kb")), "papeis")
            os.makedirs(pasta, exist_ok=True)
            core.Execucao().rodar(core.Estado(f"papel-{aid}"), pedido, False, ev, cwd=pasta, projeto="papeis",
                                  sistema="Você escreve prompts de sistema excelentes, práticos e seguros.",
                                  orquestrador=False)
        except Exception as e:  # noqa: BLE001
            erros.append(str(e))
        txt = "\n".join(resp)
        mt = re.search(r"<<<PAPEL\s*(.+?)\s*PAPEL>>>", txt, re.S)
        texto = (mt.group(1) if mt else txt).strip()
        with _trava:
            d = _ler()
            d.setdefault(aid, {})["proposta"] = {"quando": time.strftime("%Y-%m-%d %H:%M"), "objetivo": objetivo,
                                                 "texto": texto[:16000], "erro": "; ".join(erros)[:300] if not texto else ""}
            _gravar(d)
        if ao_terminar:
            ao_terminar(aid, texto)
    threading.Thread(target=rodar, daemon=True).start()


def aplicar(aid):
    p = (_ler().get(aid, {}).get("proposta") or {}).get("texto")
    if not p:
        raise ValueError("não há proposta para aplicar")
    return salvar(aid, {"prompt": p, "descartar_proposta": True})
