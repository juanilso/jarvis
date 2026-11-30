"""Panorama: o que está acontecendo AGORA em todo o Jarvis, em texto curto, para o Reginaldo (e quem mais precisar).

O Reginaldo se perdia porque só via a conversa dele. Agora cada mensagem para ele leva este panorama, montado na
hora: equipe do YouTube (quem trabalha, o que espera você), projetos do Jarvis rodando, missões dele, ChatGPT,
Instagram, servidores e os últimos avisos que o sistema mandou. Tudo por leitura (nada aqui muda nada).
"""
import json
import os
import sys
import threading
import time

KB = os.path.expanduser(os.environ.get("KB_DIR", "/workspace/.jarvis-kb"))
ARQ_AVISOS = os.path.join(KB, "pessoal", "reginaldo", "avisos.jsonl")
_trava = threading.Lock()


def registrar_aviso(origem, texto):
    """Guarda um aviso que o sistema mandou ao dono (Estúdio, projetos, servidores), para o Reginaldo saber."""
    os.makedirs(os.path.dirname(ARQ_AVISOS), exist_ok=True)
    with _trava, open(ARQ_AVISOS, "a", encoding="utf-8") as f:
        f.write(json.dumps({"t": time.time(), "o": origem, "x": texto[:1200]}, ensure_ascii=False) + "\n")


def avisos(n=12):
    try:
        with open(ARQ_AVISOS, encoding="utf-8") as f:
            linhas = f.readlines()[-n:]
        return [json.loads(x) for x in linhas]
    except (OSError, ValueError):
        return []


def _pool():
    for nome in ("__main__", "web"):
        p = getattr(sys.modules.get(nome), "pool", None)
        if p is not None and hasattr(p, "resumo"):
            return p
    return None


def _hora(t):
    return time.strftime("%d/%m %H:%M", time.localtime(t)) if t else "?"


def _estudio():
    import youtube as yt
    s = yt.situacao()
    marca = {"aprovado": "✅", "aguardando": "⏳ESPERA VOCÊ", "trabalhando": "🔧", "conversando": "💬pergunta",
             "pendente": "·"}
    linhas = []
    rod = ", ".join(f"{(yt.membro(r['agente']) or {}).get('nome', r['agente'])} ({r['prod'] or 'conversa geral'})"
                    for r in s["rodando"])
    linhas.append(f"Trabalhando agora: {rod or 'ninguém'}" + (f" · {len(s['fila'])} na fila" if s["fila"] else "")
                  + (" · ⚠ gateway instável" if s.get("gateway_pausa") or s.get("um_por_vez") else ""))
    ps = yt.producoes()
    ativas = [p for p in ps if yt.etapa_atual(p)][:6]
    for p in ativas:
        etapas = []
        for e in p["etapas"]:
            dono = (yt.membro(e["dono"]) or {}).get("nome", e["dono"])
            etapas.append(f"{e['id']}({dono}) {marca.get(e['estado'], e['estado'])}")
        linhas.append(f"- Produção {p['id']} “{p['titulo']}” (atualizada {p.get('atualizado', '?')}): " + " · ".join(etapas))
        for e in p["etapas"]:
            if e["estado"] in ("aguardando", "conversando") and (e.get("nota") or e.get("historico")):
                ult = e.get("nota") or e["historico"][-1]["texto"]
                linhas.append(f"    {e['nome']}: {ult[:220]}")
    feitas = [p for p in ps if not yt.etapa_atual(p)][:2]
    if feitas:
        linhas.append("Concluídas recentes: " + "; ".join(f"“{p['titulo']}”" for p in feitas))
    if not ps:
        linhas.append("Nenhuma produção ainda.")
    return "\n".join(linhas)


def _projetos():
    import jarvis_core as core
    pool = _pool()
    ativos = pool.resumo() if pool else []
    linhas = []
    if ativos:
        for a in ativos:
            linhas.append(f"- {a['projeto']}: trabalhando há {a['segundos'] // 60} min em “{str(a['pedido'] or '')[:120]}”")
    else:
        linhas.append("Nenhum projeto do Jarvis trabalhando agora.")
    try:
        nomes = core.listar_projetos()
        linhas.append("Projetos existentes: " + ", ".join(nomes[:40]))
    except Exception:  # noqa: BLE001
        pass
    return "\n".join(linhas)


def _missoes():
    import reginaldo
    ms = [m for m in reginaldo.missoes() if m.get("estado") == "ativa"]
    if not ms:
        return "Nenhuma missão ativa."
    return "\n".join(f"- {m['id']} “{m['titulo']}” → {m.get('alvo') or 'sem alvo'} · última nota: "
                     f"{(m.get('notas') or [{}])[-1].get('x', '—')[:160]}" for m in ms)


def _outros():
    linhas = []
    try:
        import chatgpt
        c = chatgpt.publico()
        linhas.append("ChatGPT: " + ("criando agora: " + c.get("acao", "") if c.get("ocupado") else
                                     "pronto" if c.get("configurado") else "sem chave"))
    except Exception:  # noqa: BLE001
        pass
    try:
        import instagram
        i = instagram.publico()
        ult = (i.get("historico") or [{}])[0]
        linhas.append("Instagram: " + (f"@{i['usuario']}" + (f", último post {ult.get('quando')}" if ult else "")
                                       if i.get("conectado") else "não conectado"))
    except Exception:  # noqa: BLE001
        pass
    try:
        import vigia_servidores
        r = vigia_servidores.resumo_texto()
        if r:
            linhas.append("Servidores: " + r.replace("\n", " · ")[:400])
    except Exception:  # noqa: BLE001
        pass
    return "\n".join(linhas)


def texto():
    partes = [f"PANORAMA (montado agora, {time.strftime('%d/%m %H:%M')}; confie nele mais do que na sua memória):"]
    for titulo, f in (("🎬 ESTÚDIO YOUTUBE", _estudio), ("💻 PROJETOS DO JARVIS", _projetos),
                      ("🧭 SUAS MISSÕES", _missoes), ("🧩 OUTROS", _outros)):
        try:
            conteudo = f()
        except Exception as e:  # noqa: BLE001
            conteudo = f"(não consegui ler agora: {type(e).__name__})"
        if conteudo:
            partes.append(f"{titulo}\n{conteudo}")
    av = avisos(10)
    if av:
        partes.append("🔔 ÚLTIMOS AVISOS MANDADOS AO DONO\n" + "\n".join(
            f"- {_hora(a['t'])} [{a['o']}] {a['x'][:220]}" for a in av))
    return "\n\n".join(partes)[:9000]
