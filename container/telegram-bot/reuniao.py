"""📞 Linha direta e 🤝 reuniões pelo WhatsApp (texto ou áudio), cada um com a sua voz.

No WhatsApp do dono (o número do Reginaldo), comece a mensagem chamando alguém pelo nome:
- "Beatriz, veja essa demanda…"            → vai direto para a Beatriz (Estúdio); a resposta volta assinada por ela
                                             (e com a voz dela, se você mandou áudio).
- "Equipe do YouTube, como está o projeto?" → panorama na hora: produções, etapa, quem está com a demanda, o que
                                             espera a sua aprovação (lido pelo Marcos). Outro pedido à equipe vai ao Marcos.
- "Gemini, …" / "DeepSeek, …" / "Hermes, …" / "Lama, …" → resposta daquela IA (consultor).
- "Reunião com Beatriz, Rafael, Jarvis e Gemini: <pauta>" (ou "reunião sobre <pauta>") → cada um dá a sua ideia,
  depois um critica o outro (riscos, o que melhorar) e o Reginaldo fecha um norte: decisão, por quê, riscos e
  próximos passos. Cada fala chega assinada e, se você mandou áudio (ou ligou "sempre em áudio"), com a voz de cada um.
  A ata fica no painel (🧠 Cérebro → 🤝 Reuniões).
Só o dono usa (família não chama a equipe nem reunião). Sem nome no começo, tudo segue com o Reginaldo, como antes.
"""
import concurrent.futures as cf
import json
import os
import re
import threading
import time
import unicodedata

import pessoal

DIR = os.path.join(pessoal.DIR, "reunioes")
ARQ_CFG = os.path.join(DIR, "config.json")
PADRAO = {"ativo": True, "sempre_voz": False, "vozes": {}}

# vozes gratuitas (edge-tts), TODAS em português do Brasil. As vozes “Multilingual” de outros países detectam o
# idioma sozinhas e às vezes falavam em inglês/francês/alemão — por isso cada pessoa agora é uma voz pt-BR com tom e
# velocidade próprios (formato "voz|tom|velocidade"). Dá para trocar no painel.
A, F = "pt-BR-AntonioNeural", "pt-BR-FranciscaNeural"
VOZES = {
    "jarvis": A, "reginaldo": A + "|-4Hz|+0%",
    "estrategista": A + "|+0Hz|-4%", "producao": A + "|-10Hz|+0%", "arte": A + "|+8Hz|+6%",
    "editor": A + "|-16Hz|-6%", "publicacao": A + "|+14Hz|+4%", "coach": A + "|+4Hz|+10%",
    "comportamento": F + "|-4Hz|-4%", "roteirista": F, "designer": F + "|+10Hz|+6%", "locucao": F + "|-8Hz|-6%",
    "revisora": F + "|+6Hz|-2%",
    "hermes": F + "|-10Hz|+2%", "gemini": F + "|+16Hz|+4%", "chatgpt": F + "|+22Hz|+8%",
    "openrouter": F + "|-14Hz|+0%", "deepseek": A + "|-20Hz|-4%", "ollama": A + "|+20Hz|+0%",
    "grok": A + "|-6Hz|+12%", "mistral": A + "|+10Hz|-8%", "groq": A + "|-12Hz|+8%", "nvidia": A + "|+2Hz|-10%",
}
RESERVA_M, RESERVA_F = "pt-BR-AntonioNeural", "pt-BR-FranciscaNeural"
FEMININAS = ("comportamento", "roteirista", "designer", "locucao", "revisora", "hermes", "gemini", "chatgpt",
             "openrouter")

CONSULTORES = {  # id: (nome, emoji, apelidos)
    "hermes": ("Hermes", "🪽", ("hermes",)),
    "gemini": ("Gemini", "✨", ("gemini", "gemine", "jemini")),
    "deepseek": ("DeepSeek", "🐋", ("deepseek", "deep seek", "dipsik", "dip seek")),
    "ollama": ("Ollama", "🦙", ("ollama", "lama", "llama", "olama")),
    "grok": ("Grok", "𝕏", ("grok", "groque")),
    "chatgpt": ("ChatGPT", "🎨", ("chatgpt", "chat gpt", "gpt")),
    "mistral": ("Mistral", "🌬️", ("mistral",)),
    "groq": ("Groq", "⚡", ("groq cloud",)),
    "openrouter": ("OpenRouter", "🔀", ("openrouter", "open router")),
    "nvidia": ("NVIDIA", "🟩", ("nvidia",)),
}
EQUIPE_YT = re.compile(r"^(equipe|time|pessoal)( d[oae])?( (estudio|youtube|video|videos|canal|canais))+$|^estudio$")
JARVIS = re.compile(r"^(jarvis|equipe de (desenvolvimento|dev)|desenvolvimento|time de dev)$")
SAUDACAO = r"(?:(?:oi|ola|ei|e ai|bom dia|boa tarde|boa noite|fala)[,!\s]+)?"
PANORAMA = re.compile(r"panorama|como (esta|anda|vai|ta)|status|andamento|quem (esta|ta)|em que etapa|resumo|situacao", re.I)
_reuniao = threading.Lock()


def _n(t):
    t = unicodedata.normalize("NFKD", str(t or "")).encode("ascii", "ignore").decode().lower()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", t).split())


def config():
    try:
        with open(ARQ_CFG, encoding="utf-8") as f:
            c = json.load(f)
    except (OSError, ValueError):
        c = {}
    return {**PADRAO, **{k: v for k, v in c.items() if k in PADRAO}}


def salvar_config(novo):
    c = config()
    for k in ("ativo", "sempre_voz"):
        if k in novo:
            c[k] = bool(novo[k])
    if isinstance(novo.get("vozes"), dict):
        c["vozes"] = {str(k)[:40]: str(v)[:60] for k, v in novo["vozes"].items() if re.fullmatch(r"[A-Za-z]{2}-[A-Za-z]{2}-\w+", str(v))}
    os.makedirs(DIR, exist_ok=True)
    with open(ARQ_CFG, "w", encoding="utf-8") as f:
        json.dump(c, f, ensure_ascii=False, indent=1)
    return c


def voz_de(pid):
    escolhida = config()["vozes"].get(pid) or ""
    if escolhida and not escolhida.startswith("pt-BR-"):  # voz de outro país (escolhida antes): pode trocar de idioma
        escolhida = ""
    return escolhida or VOZES.get(pid) or (RESERVA_F if pid in FEMININAS else RESERVA_M)


def gerador_voz(pid):
    """Gera OGG com a voz desta pessoa; se a voz falhar, uma reserva do mesmo gênero."""
    import elevenlabs

    def g(texto):
        try:
            return elevenlabs.gerar_ogg(texto, voz="-", gratuita=voz_de(pid))
        except Exception:  # noqa: BLE001
            return elevenlabs.gerar_ogg(texto, voz="-", gratuita=RESERVA_F if pid in FEMININAS else RESERVA_M)
    return g


# ------------------------------------------------------------------ quem é quem
def _estudio():
    try:
        import youtube as yt
        return yt
    except Exception:  # noqa: BLE001
        return None


def participantes_conhecidos():
    """[(id, nome, emoji, tipo, apelidos normalizados)] — Estúdio, Jarvis, consultores."""
    out = []
    yt = _estudio()
    if yt:
        for m in yt.equipe():
            if m.get("ativo", True):
                out.append((m["id"], m["nome"], m.get("emoji", "🙂"), "estudio", (_n(m["nome"]), _n(m["nome"]).split()[0])))
    out.append(("jarvis", "Jarvis", "🤖", "jarvis", ("jarvis", "equipe de desenvolvimento", "desenvolvimento")))
    out.append(("coach", "Coach", "🏋️", "coach", ("coach", "personal", "treinador", "treinadora", "nutri", "nutricionista")))
    for cid, (nome, emo, apel) in CONSULTORES.items():
        out.append((cid, nome, emo, "consultor", tuple(_n(a) for a in apel)))
    return out


def _achar(nome_n):
    for p in participantes_conhecidos():
        if nome_n in p[4]:
            return p
    return None


def _participantes_no_texto(t_n):
    achados, vistos = [], set()
    for p in participantes_conhecidos():
        for a in p[4]:
            if a and re.search(rf"\b{re.escape(a)}\b", t_n) and p[0] not in vistos:
                vistos.add(p[0])
                achados.append(p)
                break
    if re.search(r"\b(equipe|time) d[oae]s? (youtube|estudio|video)", t_n):
        yt = _estudio()
        if yt:
            for mid in ("producao", "estrategista", "comportamento"):
                p = next((x for x in participantes_conhecidos() if x[0] == mid), None)
                if p and p[0] not in vistos:
                    vistos.add(p[0])
                    achados.append(p)
    return achados


# ------------------------------------------------------------------ roteador
def rotear(texto, entregar):
    """Mensagem do dono: se começa chamando alguém, cuida dela e devolve True. entregar(falas) recebe uma lista de
    {"quem": id, "rotulo": "🧠 Beatriz", "texto": "…"}; quem manda (texto ou voz) é o atendimento."""
    if not config()["ativo"]:
        return False
    bruto = str(texto or "").strip()
    t_n = _n(bruto)
    if re.match(rf"^{SAUDACAO}(vamos (fazer|ter) |quero |marca[r]? |abr[ae]r? |fazer )?(uma )?(reuniao|conselho|mesa redonda)\b", t_n):
        threading.Thread(target=_reuniao_whatsapp, args=(bruto, entregar), daemon=True).start()
        return True
    m = re.match(rf"^\s*{SAUDACAO}([^,:!?.\n]{{2,40}}?)\s*[,:!]\s*(.+)$", bruto, re.S | re.I)
    if not m:
        return False
    chamado, pedido = _n(m.group(1)), m.group(2).strip()
    chamado = re.sub(r"^(oi|ola|ei|e ai|bom dia|boa tarde|boa noite|fala) ", "", chamado)
    if EQUIPE_YT.match(chamado):
        if PANORAMA.search(_n(pedido)):
            entregar([{"quem": "producao", "rotulo": "🧭 Marcos · panorama do Estúdio", "texto": panorama_estudio()}])
        else:
            _para_estudio("producao", pedido, entregar)
        return True
    if JARVIS.match(chamado):
        return False  # o Reginaldo já passa pedidos ao Jarvis (projetos)
    p = _achar(chamado)
    if not p:
        return False
    if p[3] == "estudio":
        _para_estudio(p[0], pedido, entregar)
        return True
    if p[3] == "consultor":
        threading.Thread(target=_consultor_whatsapp, args=(p, pedido, entregar), daemon=True).start()
        return True
    if p[3] == "coach":  # normalmente o atendimento já mandou antes; aqui é a reserva
        import coach
        coach.em_segundo_plano("dono", pedido, False, entregar, "o dono")
        return True
    return False


# ------------------------------------------------------------------ Estúdio
def _producao_citada(texto):
    yt = _estudio()
    ativas = [p for p in yt.producoes()[:15] if yt.etapa_atual(p)]
    t_n = _n(texto)
    for p in ativas:
        palavras = [w for w in _n(p["titulo"]).split() if len(w) > 3]
        if palavras and sum(w in t_n for w in palavras) >= max(1, len(palavras) // 2):
            return p["id"]
    return ativas[0]["id"] if len(ativas) == 1 else ""


def _para_estudio(mid, pedido, entregar):
    yt = _estudio()
    m = yt.membro(mid)
    prod = _producao_citada(pedido)

    def pronto(final):
        entregar([{"quem": m["id"], "rotulo": f"{m.get('emoji', '')} {m['nome']}", "texto": final}])
    try:
        yt.enfileirar(m["id"], f"[pelo WhatsApp do dono] {pedido}", prod, "", "linha_direta", ao_terminar=pronto)
        entregar([{"quem": m["id"], "rotulo": f"{m.get('emoji', '')} {m['nome']}", "aviso": True,
                   "texto": "Recebi" + (f" (sobre “{yt.producao(prod)['titulo']}”)" if prod else "")
                   + ". Já te respondo por aqui."}])
    except Exception as e:  # noqa: BLE001
        entregar([{"quem": "reginaldo", "rotulo": "🤵 Reginaldo", "texto": f"Não consegui passar a {m['nome']}: {e}"}])


def panorama_estudio():
    """Resumo na hora, sem IA: produções ativas, etapa, quem está com a demanda, o que espera você."""
    yt = _estudio()
    if not yt:
        return "O Estúdio não está disponível agora."
    sit = yt.situacao()
    nomes = {m["id"]: m["nome"] for m in yt.equipe()}
    est = {"pendente": "a começar", "trabalhando": "trabalhando", "aguardando": "esperando a sua aprovação",
           "conversando": "esperando a sua resposta", "ajustando": "ajustando", "aprovado": "aprovada",
           "desatualizada": "precisa readequar"}
    ativas = [p for p in yt.producoes()[:20] if yt.etapa_atual(p)]
    if not ativas:
        return "Nenhuma produção em andamento no momento."
    linhas = []
    esperando = []
    for p in ativas[:6]:
        e = yt.etapa_atual(p)
        canal = ""
        try:
            if len(yt.canais()) > 1:
                canal = f" ({yt.canal(p.get('canal'))['nome']})"
        except Exception:  # noqa: BLE001
            pass
        feitas = sum(1 for x in p["etapas"] if x["estado"] == "aprovado")
        linhas.append(f"• {p['titulo']}{canal}: etapa {e['nome']}, com {nomes.get(e['dono'], e['dono'])}, "
                      f"{est.get(e['estado'], e['estado'])} ({feitas} de {len(p['etapas'])} etapas prontas).")
        esperando += [f"{x['nome']} de “{p['titulo']}”" for x in p["etapas"] if x["estado"] == "aguardando"]
    trabalhando = sorted({nomes.get(r["agente"], r["agente"]) for r in sit.get("rodando", [])})
    txt = "\n".join(linhas)
    txt += ("\nTrabalhando agora: " + ", ".join(trabalhando) + "." if trabalhando else "\nNinguém trabalhando neste minuto.")
    if sit.get("fila"):
        txt += f" Na fila: {len(sit['fila'])} pedido(s)."
    if esperando:
        txt += "\nEsperando a sua aprovação: " + "; ".join(esperando[:6]) + "."
    return txt


# ------------------------------------------------------------------ consultores
def _consultar(pid, pedido, contexto=""):
    if pid == "hermes":
        import hermes_cliente
        return hermes_cliente.perguntar(pedido + ("\n\n" + contexto if contexto else ""))
    import ajudantes
    r = ajudantes.perguntar(pedido, contexto, ia=pid, maximo=1800)
    if not r.get("ok"):
        raise RuntimeError(r.get("texto") or "sem resposta")
    return r["texto"]


def _consultor_whatsapp(p, pedido, entregar):
    try:
        txt = _consultar(p[0], "Responda em português do Brasil, direto, em até 180 palavras, sem markdown pesado:\n" + pedido)
    except Exception as e:  # noqa: BLE001
        txt = f"⚠ não consegui falar com o {p[1]} agora: {str(e)[:200]}"
    entregar([{"quem": p[0], "rotulo": f"{p[2]} {p[1]}", "texto": txt}])


# ------------------------------------------------------------------ reunião
def _claude(sistema, texto, max_tokens=500):
    import atendimento
    return atendimento._chamar_modelo(sistema, [{"role": "user", "content": texto}], max_tokens=max_tokens, forte=True, tempo=120)


def _contexto():
    try:
        import panorama
        return panorama.texto()[:6000]
    except Exception:  # noqa: BLE001
        return ""


FALA = ("É uma reunião com o dono (Juanilson) e outros participantes. Fale como numa reunião: primeira pessoa, "
        "português do Brasil, frases curtas, sem markdown nem listas longas (será lida em voz). Seja concreto e honesto; "
        "se não souber, diga. {limite}")


def _falar(p, pauta, rodada, anteriores, ctx):
    pid, nome, _emo, tipo, _a = p
    if rodada == 1:
        pedido = (f"PAUTA: {pauta}\n\nDê a SUA proposta para a pauta, do ponto de vista da sua especialidade: a ideia, "
                  "por que funciona e o primeiro passo.")
        limite = "No máximo 110 palavras."
    else:
        outras = "\n\n".join(f"{n}: {t}" for n, t in anteriores if n != nome)
        pedido = (f"PAUTA: {pauta}\n\nO que os outros propuseram:\n{outras}\n\nAgora DEBATA: com quem você concorda e por "
                  "quê, o que pode dar errado nas outras ideias (riscos concretos), e como você juntaria o melhor de cada "
                  "uma. Pode mudar de opinião.")
        limite = "No máximo 90 palavras."
    if tipo == "estudio":
        yt = _estudio()
        m = yt.membro(pid)
        papel = (m.get("prompt") or yt.papel_padrao(pid))[:1800]
        sistema = (f"Você é {m['nome']}, {m['cargo']} da equipe de YouTube do dono. Seu papel:\n{papel}\n\n"
                   + FALA.format(limite=limite) + "\n\n" + ctx)
        return _claude(sistema, pedido)
    if tipo == "coach":
        perfil = ""
        try:
            import coach
            d = coach.dados("dono")["arquivos"]
            perfil = (d.get("perfil.md", "")[:1500] + "\n" + d.get("programa.md", "")[:800] + "\n"
                      + d.get("nutricao.md", "")[:800]).strip()
        except Exception:  # noqa: BLE001
            pass
        sistema = ("Você é o Coach: personal trainer e nutricionista baseado em evidências da família do dono (treino por "
                   "RPE, sobrecarga progressiva, metas de proteína/calorias, comida brasileira; não é médico). "
                   + FALA.format(limite=limite) + ("\n\nPerfil do dono:\n" + perfil if perfil else ""))
        return _claude(sistema, pedido)
    if tipo == "jarvis":
        sistema = ("Você é o Jarvis, líder da equipe de desenvolvimento do dono: código, sites, sistemas, automações, "
                   "integrações, servidores e o próprio painel. Pense em viabilidade técnica, custo, prazo, segurança e "
                   "manutenção. " + FALA.format(limite=limite) + "\n\n" + ctx)
        return _claude(sistema, pedido)
    return _consultar(pid, FALA.format(limite=limite) + "\nVocê é " + nome + ".\n\n" + pedido,
                      ctx[:2500] if pid != "ollama" else ctx[:4000])


def reuniao(pauta, quem, ao_falar=None):
    """Roda a reunião: rodada de ideias, rodada de debate e a síntese. Devolve a ata (dict) e grava em DIR."""
    if not _reuniao.acquire(blocking=False):
        raise RuntimeError("já tem uma reunião acontecendo; espere ela terminar")
    try:
        inicio = time.strftime("%Y-%m-%d %H:%M")
        ctx = _contexto()
        ata = {"pauta": pauta, "quando": inicio, "participantes": [p[1] for p in quem], "falas": [], "sintese": ""}
        anteriores = []
        for rodada in (1, 2):
            with cf.ThreadPoolExecutor(max_workers=min(6, len(quem))) as ex:
                futs = {ex.submit(_falar, p, pauta, rodada, anteriores, ctx): p for p in quem}
                res = {}
                for f in cf.as_completed(futs):
                    p = futs[f]
                    try:
                        res[p[0]] = f.result().strip()
                    except Exception as e:  # noqa: BLE001
                        res[p[0]] = f"(não consegui participar agora: {str(e)[:120]})"
            atuais = []
            for p in quem:  # na ordem do convite
                fala = {"rodada": rodada, "quem": p[0], "nome": p[1], "emoji": p[2], "texto": res[p[0]]}
                ata["falas"].append(fala)
                atuais.append((p[1], res[p[0]]))
                if ao_falar:
                    ao_falar(fala)
            anteriores = atuais if rodada == 1 else anteriores + atuais
        transcricao = "\n\n".join(f"[{'ideia' if f['rodada'] == 1 else 'debate'}] {f['nome']}: {f['texto']}" for f in ata["falas"])
        sintese = _claude(
            "Você é o Reginaldo, assistente pessoal do dono, moderando a reunião. Pese as ideias com honestidade (não "
            "faça média de tudo; escolha o que é melhor e diga por quê). Português do Brasil.",
            f"PAUTA: {pauta}\n\nREUNIÃO:\n{transcricao}\n\nFeche a reunião em DUAS partes separadas por uma linha só com "
            "---\nParte 1 (vai em áudio, até 120 palavras, sem markdown): o norte decidido, por quê, o maior risco e o "
            "primeiro passo.\nParte 2 (texto): DECISÃO; POR QUE ESTA E NÃO AS OUTRAS; RISCOS E COMO EVITAR; PRÓXIMOS "
            "PASSOS (quem faz o quê); PONTOS EM ABERTO para o dono decidir.", max_tokens=1100)
        ata["sintese"] = sintese.strip()
        if ao_falar:
            ao_falar({"rodada": 3, "quem": "reginaldo", "nome": "Reginaldo", "emoji": "🤵", "texto": ata["sintese"]})
        _gravar_ata(ata)
        return ata
    finally:
        _reuniao.release()


def _gravar_ata(ata):
    os.makedirs(DIR, exist_ok=True)
    base = time.strftime("%Y%m%d-%H%M") + "-" + (re.sub(r"[^a-z0-9]+", "-", _n(ata["pauta"]))[:40].strip("-") or "reuniao")
    ata["id"] = base
    with open(os.path.join(DIR, base + ".json"), "w", encoding="utf-8") as f:
        json.dump(ata, f, ensure_ascii=False, indent=1)
    linhas = [f"# 🤝 Reunião — {ata['pauta']}", f"{ata['quando']} · {', '.join(ata['participantes'])}", ""]
    for r, tit in ((1, "## Ideias"), (2, "## Debate")):
        linhas.append(tit)
        linhas += [f"**{f['emoji']} {f['nome']}:** {f['texto']}\n" for f in ata["falas"] if f["rodada"] == r]
    linhas += ["## Norte (Reginaldo)", ata["sintese"]]
    with open(os.path.join(DIR, base + ".md"), "w", encoding="utf-8") as f:
        f.write("\n".join(linhas) + "\n")


def atas(n=30):
    try:
        nomes = sorted((x for x in os.listdir(DIR) if x.endswith(".json") and x != "config.json"), reverse=True)[:n]
    except OSError:
        return []
    out = []
    for x in nomes:
        try:
            with open(os.path.join(DIR, x), encoding="utf-8") as f:
                out.append(json.load(f))
        except (OSError, ValueError):
            pass
    return out


PADRAO_REUNIAO = ("producao", "estrategista", "comportamento", "jarvis", "gemini")


def _escolher(t_n):
    quem = _participantes_no_texto(t_n)
    if not quem:
        conhecidos = {p[0]: p for p in participantes_conhecidos()}
        quem = [conhecidos[i] for i in PADRAO_REUNIAO if i in conhecidos]
    return quem[:8]


def _pauta(texto):
    t = str(texto).strip()
    m = re.search(r"[:\n]\s*(.+)$", t, re.S)
    if m and len(m.group(1)) > 10:
        return m.group(1).strip()[:2000]
    m = re.search(r"\b(sobre|para (definir|decidir|discutir|falar))\b\s*(.+)$", t, re.S | re.I)
    return (m.group(3) if m else t).strip()[:2000]


def _reuniao_whatsapp(texto, entregar):
    quem = _escolher(_n(texto))
    pauta = _pauta(texto)
    entregar([{"quem": "reginaldo", "rotulo": "🤵 Reginaldo", "aviso": True,
               "texto": f"🤝 Reunião aberta: “{pauta[:160]}”.\nParticipantes: {', '.join(p[1] for p in quem)}.\n"
                        "Primeiro cada um dá a ideia, depois debatem, e eu fecho um norte."}])

    def ao_falar(f):
        rot = {1: "💡", 2: "⚖️", 3: "🧭"}[f["rodada"]]
        entregar([{"quem": f["quem"], "rotulo": f"{rot} {f['emoji']} {f['nome']}", "texto": f["texto"]}])
    try:
        reuniao(pauta, quem, ao_falar)
    except Exception as e:  # noqa: BLE001
        entregar([{"quem": "reginaldo", "rotulo": "🤵 Reginaldo", "texto": f"⚠ A reunião não aconteceu: {str(e)[:200]}"}])


# ------------------------------------------------------------------ painel
ESTADO = {"rodando": False, "pauta": "", "falas": 0, "erro": ""}


def iniciar_do_painel(pauta, ids, mandar_whatsapp=True):
    pauta = str(pauta or "").strip()[:2000]
    if len(pauta) < 5:
        raise ValueError("escreva a pauta")
    conhecidos = {p[0]: p for p in participantes_conhecidos()}
    quem = [conhecidos[i] for i in ids if i in conhecidos][:8]
    if len(quem) < 2:
        raise ValueError("escolha pelo menos 2 participantes")
    if ESTADO["rodando"]:
        raise ValueError("já tem uma reunião acontecendo")
    ESTADO.update(rodando=True, pauta=pauta, falas=0, erro="")

    def rodar():
        try:
            def ao_falar(f):
                ESTADO["falas"] += 1
            ata = reuniao(pauta, quem, ao_falar)
            if mandar_whatsapp:
                try:
                    import reginaldo
                    norte = ata["sintese"].partition("\n---")
                    reginaldo.ao_dono(f"🤝 Reunião “{pauta[:80]}” terminou ({', '.join(ata['participantes'])}).\n\n"
                                      f"{norte[0].strip()}\n\n📋{norte[2].strip()}"[:3500], origem="reunião")
                except Exception as e:  # noqa: BLE001
                    print("reunião → dono:", e, flush=True)
        except Exception as e:  # noqa: BLE001
            ESTADO["erro"] = str(e)[:300]
        finally:
            ESTADO["rodando"] = False
    threading.Thread(target=rodar, daemon=True).start()
    return True


def para_painel():
    return {"config": config(), "estado": dict(ESTADO), "atas": atas(20),
            "participantes": [{"id": p[0], "nome": p[1], "emoji": p[2], "tipo": p[3], "voz": voz_de(p[0])}
                              for p in participantes_conhecidos()] + [{"id": "reginaldo", "nome": "Reginaldo (moderador)",
                                                                      "emoji": "🤵", "tipo": "moderador", "voz": voz_de("reginaldo")}],
            "vozes": sorted(set(VOZES.values()) | {RESERVA_F, RESERVA_M})}
