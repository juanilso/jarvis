"""Pagamentos FastFlow (mensagem do Telegram) -> confere o login no painel -> confirma ou pede o login no WhatsApp.

Regras fixas (nada aqui é decidido pelo modelo de IA):
- cada pagamento (#id) é processado UMA vez;
- "Nome informado" só é tratado como login se o painel confirmar que o login existe;
- cada pagamento novo renova pela API (mesmo se o cliente ainda tem dias: quem paga adiantado ganha os dias a mais);
  se a API falhar, tenta de novo sozinho e avisa você;
- sem login, pergunta no WhatsApp e espera a resposta (o atendimento confere e conclui).
- 📴 MODO PASSIVO (padrão; painel: “avisar o cliente ao receber o pagamento” = não): renova do mesmo jeito, mas NÃO
  manda mensagem; quando o cliente chamar (“paguei”, comprovante…), o atendimento confere o pagamento pelo telefone ou
  pelo login e responde (já renovado → login e validade; sem login → pede o login e renova).
- toda mensagem ao cliente é personalizada (variar.py): o WhatsApp suspende número que repete o mesmo texto.
"""
import json
import os
import re
import threading
import time
import unicodedata

import atend_config as C
import jarvis_core as core

ARQ = os.path.join(core.CONFIG_DIR, "atendimento", "pagamentos.json")
_lock = threading.Lock()
LOGIN_RE = re.compile(r"^[A-Za-z0-9._@-]{3,40}$")


def planos_detalhe():
    """Valor pago -> (meses, telas). Ex.: 25=1,30=1,70=3:2,130=6:3 (ou em dias: 70=90d:2). Sem :telas = as telas
    que o login já tem."""
    t = {}
    import painel_api
    for par in str(painel_api.config()["planos"]).split(","):
        if "=" in par:
            v, m = par.split("=", 1)
            m, _, telas = m.strip().lower().partition(":")
            try:  # "70=3" = 3 meses; "70=90d" = 90 dias; ":2" = 2 telas
                meses = round(int(m[:-1]) / 30, 4) if m.endswith("d") else int(m)
                t[round(float(v.replace(",", ".")), 2)] = (meses, int(telas) if telas.strip().isdigit() else None)
            except ValueError:
                pass
    return t


def planos():
    """Valor pago -> meses (compatível)."""
    return {v: m for v, (m, _t) in planos_detalhe().items()}


def avisar_ativo():
    import painel_api
    return str(painel_api.config().get("avisar_cliente", "nao")).lower() in ("sim", "1", "true", "on")


_alterna = {"n": 0}


def _modulo_aviso():
    """De qual número sai o aviso ao cliente: 1, 2 ou alternando (configurado no painel)."""
    import linhas
    import painel_api
    escolha = str(painel_api.config().get("linha_aviso", "1"))
    n = 1
    if escolha == "2" and linhas.ativa(2):
        n = 2
    elif escolha == "alternar" and linhas.ativa(2):
        _alterna["n"] += 1
        n = 1 + _alterna["n"] % 2
    return linhas.modulos(n)[0], n


def _texto(chave, pag=None, nome="", **v):
    """Mensagem ao cliente, sempre personalizada (fatos exatos preservados)."""
    base = C.msg(chave, nome=nome, **v)
    if pag is not None and not avisar_ativo():
        return base  # modo passivo: este texto não vai para o cliente (não gasta IA à toa)
    import variar
    fatos = [v.get("login"), v.get("vencimento"), v.get("valor") if v.get("valor") and "R$" in str(v.get("valor")) else None]
    return variar.personalizar(base, fatos, nome)


def _valor(txt):
    m = re.search(r"R\$\s*([\d.]+,\d{2}|\d+(?:[.,]\d{2})?)", txt or "")
    if not m:
        return None
    v = m.group(1)
    v = v.replace(".", "").replace(",", ".") if "," in v else v
    try:
        return round(float(v), 2)
    except ValueError:
        return None


def ler_mensagem(texto):
    """Extrai os dados de uma mensagem 'PAGAMENTO FASTFLOW RECEBIDO'. Devolve None se não for uma."""
    if not texto or "FASTFLOW" not in texto.upper() or "RECEBIDO" not in texto.upper():
        return None
    linha = lambda rotulo: (re.search(rf"{rotulo}\s*:?\s*(.+)", texto, re.I) or [None, None])[1]  # noqa: E731
    pid = re.search(r"FastFlow\s*#\s*(\d+)", texto, re.I)
    tel = re.sub(r"\D", "", linha(r"Telefone") or "")
    if not pid or len(tel) < 10:
        return None
    nome_inf = (linha(r"Nome informado") or "").strip().strip("*_ ")
    login_l = re.sub(r"[*_`]", "", (linha(r"(?<![A-Za-zÀ-ú])Login") or "")).strip().split(" ")[0] if linha(r"(?<![A-Za-zÀ-ú])Login") else ""
    pagador = re.sub(r"\s*\(an[oô]nimo\)\s*$", "", (linha(r"Pagador") or "").strip().strip("*_ "), flags=re.I)
    return {"id": pid.group(1), "telefone": tel, "pagador": pagador, "nome_informado": nome_inf, "login": login_l,
            "valor": _valor(linha(r"Valor") or ""), "data": (linha(r"Data") or "").strip()}


def _ler():
    try:
        return json.load(open(ARQ, encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"processados": {}, "pendentes": {}}


def _salvar(d):
    os.makedirs(os.path.dirname(ARQ), exist_ok=True)
    d["processados"] = dict(list(d.get("processados", {}).items())[-2000:])
    tmp = ARQ + ".tmp"
    json.dump(d, open(tmp, "w", encoding="utf-8"), ensure_ascii=False)
    os.replace(tmp, ARQ)


def _tel(t):
    """Telefone comparável: DDD + 8 últimos dígitos (ignora 55 e o 9º dígito)."""
    d = re.sub(r"\D", "", str(t or ""))
    if d.startswith("55") and len(d) >= 12:
        d = d[2:]
    return (d[:2] + d[-8:]) if len(d) >= 10 else d


def simular(texto):
    """🧪 Teste SEM renovar e SEM mandar nada: lê a mensagem do FastFlow e mostra o que o Jarvis faria."""
    import painel_api
    import atend_config as Cfg
    linhas = ["🧪 TESTE (nada foi renovado nem enviado)"]
    pag = ler_mensagem(texto)
    if not pag:
        return ("🧪 Não reconheci como mensagem de pagamento. Ela precisa ter “FASTFLOW” e “RECEBIDO”, o número "
                "(“FastFlow #123”) e uma linha “Telefone: …” com DDD.")
    linhas.append(f"• Pagamento #{pag['id']} · {pag['pagador'] or '-'} · +{pag['telefone']} · R$ {pag.get('valor') or '?'}")
    with _lock:
        ja = pag["id"] in _ler().get("processados", {})
    if ja:
        linhas.append("• ⚠️ Esse #id JÁ foi processado antes: o Jarvis ignora repetidos.")
    if not Cfg.recurso("pagamentos"):
        linhas.append("• ⚠️ A automação de pagamentos está DESLIGADA (📱 WhatsApp → recursos): ele só avisaria você.")
    det = planos_detalhe()
    meses, telas = det.get(pag.get("valor"), (None, None))
    linhas.append(f"• Plano: {meses:g} mês(es)" + (f", {telas} tela(s)" if telas else ", mantém as telas do login")
                  if meses else f"• ⚠️ R$ {pag.get('valor')} NÃO está na tabela de planos ({painel_api.config()['planos']}): "
                                "ele não renovaria (avisaria para renovar manualmente).")
    cand = pag.get("login") or pag["nome_informado"]
    if not cand:
        linhas.append("• Login: não veio na mensagem → " + ("pediria o login no WhatsApp" if avisar_ativo()
                                                              else "esperaria o cliente chamar e pediria o login"))
    elif not LOGIN_RE.match(cand):
        linhas.append(f"• “{cand}” não parece um login (só letras, números e . _ @ -, 3 a 40) → trataria como sem login")
    elif not painel_api.configurado():
        linhas.append("• ⚠️ API do painel não configurada: não dá para conferir nem renovar.")
    else:
        try:
            info = painel_api.consultar(cand)
            linhas.append(f"• Login {cand}: ✅ existe · vence {info.get('vencimento')} · {info.get('telas') or '?'} tela(s)")
            if meses:
                linhas.append(f"• Faria: renovar {cand} por {round(meses * 30)} dias"
                              + (f" com {telas} tela(s)" if telas else "") + " pela API (tudo certo para a renovação).")
            if not str(painel_api.config().get("acao_renovar") or "").strip():
                linhas.append("• ⚠️ “Ação de renovar” está vazia na configuração: a renovação falharia.")
        except painel_api.ErroPainel as e:
            linhas.append(f"• Login “{cand}”: ❌ {e}" + (" → trataria como sem login" if e.nao_encontrado else ""))
    linhas.append("• Cliente: " + ("receberia mensagem (" + str(painel_api.config().get('linha_aviso', '1')) + ")"
                                  if avisar_ativo() else "📴 não recebe nada agora; o robô responde quando ele chamar"))
    return "\n".join(linhas)


def refazer(arg):
    """“/pagamentos refazer 172685” (texto guardado) ou “/pagamentos refazer <mensagem colada>”: processa DE VERDADE."""
    arg = (arg or "").strip()
    if not ler_mensagem(arg):
        pid = re.sub(r"\D", "", arg)
        with _lock:
            arg = _ler().get("textos", {}).get(pid, "")
        if not arg:
            return ("Não tenho a mensagem desse pagamento guardada. Mande “/pagamentos refazer” e cole a mensagem "
                    "do FastFlow inteira logo abaixo.")
        with _lock:
            rec = _ler().get("recebidos", {}).get(pid, {})
        if rec.get("situacao") == "renovado":
            return f"O #{pid} já foi RENOVADO (até {rec.get('vencimento')}). Não refiz para não renovar duas vezes."
    r = processar(arg, "refazer", forcar=True)
    return "💰 Refeito: " + (r.get("resumo") or r.get("erro") or "processado") + (f" · {r['whatsapp']}" if r.get("whatsapp") else "")


def aguardando():
    with _lock:
        return {c: dict(x) for c, x in _ler().get("aguardando", {}).items() if time.time() - x["ts"] < 2 * 86400}


def recebidos(dias=7):
    with _lock:
        return [dict(x) for x in _ler().get("recebidos", {}).values() if time.time() - x["ts"] < dias * 86400]


def pendentes_texto():
    with _lock:
        rec = [x for x in _ler().get("recebidos", {}).values()
               if x["situacao"] in ("sem_login", "falhou") and time.time() - x["ts"] < 7 * 86400]
    if not rec:
        return "Nenhum pagamento sem login ou com falha nos últimos 7 dias. ✅"
    return "⏳ Pagamentos sem login / com falha (7 dias):\n" + "\n".join(
        f"• #{x['id']} · {time.strftime('%d/%m %H:%M', time.localtime(x['ts']))} · R$ {x.get('valor')} · "
        f"{x.get('pagador') or '-'} · +{x.get('telefone')} · {x['situacao']}"
        + (" · 💬 cliente já chamou" if x.get("chat") else "")
        for x in sorted(rec, key=lambda x: x["ts"], reverse=True)) + \
        "\n\nCompletar: /pagamentos login ID LOGIN · Procurar o login nas conversas: /pagamentos varrer"


def _avisar_cliente_recebido(r, msg):
    """Depois de completar um pagamento pelo Telegram: avisa o cliente na conversa em que ele chamou."""
    chat = r.get("chat")
    if not chat or not msg:
        return "cliente não avisado (ele ainda não chamou no WhatsApp)"
    try:
        import atendimento
        atendimento.caixa_registrar(chat, "sistema", msg)
        return atendimento.enviar_sistema(chat, msg)
    except Exception as e:  # noqa: BLE001
        return f"⚠️ WhatsApp não enviado ({type(e).__name__})"


def completar_login(pid, login):
    """/pagamentos login 172685 90045297 → renova esse login com aquele pagamento (sem login) e avisa o cliente."""
    import painel_api
    pid = re.sub(r"\D", "", str(pid or ""))
    with _lock:
        r = dict(_ler().get("recebidos", {}).get(pid) or {})
    if not r:
        return f"Não achei o pagamento #{pid} (veja /pagamentos pendentes)."
    if r["situacao"] == "renovado":
        return f"O #{pid} já foi RENOVADO ({r.get('login')} até {r.get('vencimento')}). Não renovei de novo."
    try:
        info = painel_api.consultar(login)
    except painel_api.ErroPainel as e:
        return f"Login “{login}”: {e}"
    pag = {"id": pid, "telefone": r.get("telefone"), "valor": r.get("valor"), "pagador": r.get("pagador")}
    msg, resumo, ok = liberar(login, pag, info, chat=r.get("chat"))
    with _lock:
        d = _ler()
        if r.get("chat"):
            d["pendentes"].pop(r["chat"], None)
            d["recebidos"][pid]["chat"] = r["chat"]
        _salvar(d)
    aviso = _avisar_cliente_recebido(r, msg) if ok else "cliente não avisado (renovação falhou)"
    return f"💰 #{pid} · {login}: {resumo} · {aviso}"


def varrer():
    """Pagamentos SEM login dos últimos 7 dias: procura nas conversas do WhatsApp (pelo telefone) um login que o
    cliente mandou; se acha UM login que existe no painel, renova e avisa o cliente."""
    import painel_api
    import atendimento
    with _lock:
        rec = [x for x in _ler().get("recebidos", {}).values() if x["situacao"] == "sem_login" and time.time() - x["ts"] < 7 * 86400]
    if not rec:
        return "Nenhum pagamento sem login para procurar. ✅"
    e = atendimento._ler_estado()
    por_tel = {}
    for c in atendimento.caixa_lista(400):
        t = _tel(atendimento._numero(e, c["chat"]))
        if t:
            por_tel.setdefault(t, c["chat"])
    linhas_r = []
    for r in sorted(rec, key=lambda x: x["ts"]):
        chat = r.get("chat") or por_tel.get(r["tel"])
        if not chat:
            linhas_r.append(f"• #{r['id']} (+{r.get('telefone')}): o cliente ainda não chamou")
            continue
        texto_cli = " \n ".join(m["x"] for m in atendimento.caixa_conversa(chat)["mensagens"]
                                if m["p"] == "cliente" and m["t"] >= r["ts"] - 3 * 86400)
        validos = []
        for cand in _candidatos_login(texto_cli)[:6]:
            try:
                validos.append((cand, painel_api.consultar(cand)))
            except painel_api.ErroPainel:
                continue
        if len(validos) != 1:
            linhas_r.append(f"• #{r['id']} (+{r.get('telefone')}): " + ("nenhum login válido nas mensagens" if not validos
                            else "mais de um login (" + ", ".join(v[0] for v in validos) + ") — use /pagamentos login"))
            continue
        with _lock:
            d = _ler()
            d["recebidos"][str(r["id"])]["chat"] = chat
            _salvar(d)
        r["chat"] = chat
        linhas_r.append("• " + completar_login(r["id"], validos[0][0]))
    return "🔎 Procurei o login nas conversas:\n" + "\n".join(linhas_r)


def status_texto(n=10):
    """Últimos pagamentos e o que o Jarvis fez (para /pagamentos no Telegram)."""
    with _lock:
        rec = sorted(_ler().get("recebidos", {}).values(), key=lambda x: x["ts"], reverse=True)[:n]
    if not rec:
        return "Nenhum pagamento processado ainda nesta versão."
    icone = {"renovado": "✅", "sem_login": "⏳", "falhou": "⚠️"}
    return "💰 Últimos pagamentos:\n" + "\n".join(
        f"{icone.get(x['situacao'], '•')} #{x['id']} · {time.strftime('%d/%m %H:%M', time.localtime(x['ts']))} · "
        f"R$ {x.get('valor') or '?'} · {x.get('login') or 'sem login'} · {x['situacao']}"
        + (f" até {x['vencimento']}" if x.get("vencimento") and x["situacao"] == "renovado" else "") for x in rec) + \
        f"\nModo: {'📤 avisa o cliente' if avisar_ativo() else '📴 passivo (espera o cliente chamar)'} · planos: " + \
        ", ".join(f"R$ {v:g}={m:g}m" + (f":{t}t" if t else "") for v, (m, t) in sorted(planos_detalhe().items()))


def _registrar(pag, login, situacao, vencimento=None, telas=None):
    """Guarda o resultado do pagamento (para responder o cliente quando ELE chamar, no modo passivo)."""
    with _lock:
        d = _ler()
        r = d.setdefault("recebidos", {})
        r[str(pag["id"])] = {"id": str(pag["id"]), "tel": _tel(pag.get("telefone")), "telefone": pag.get("telefone"),
                             "login": login, "situacao": situacao, "vencimento": vencimento, "telas": telas,
                             "valor": pag.get("valor"), "pagador": pag.get("pagador"), "ts": time.time()}
        d["recebidos"] = dict(sorted(r.items(), key=lambda kv: kv[1]["ts"])[-1500:])
        _salvar(d)


def _tel_do_chat(chat):
    """Telefone do cliente desta conversa (o WhatsApp às vezes usa um ID interno “@lid”: o robô guarda o número)."""
    try:
        import atendimento
        numero = atendimento._numero(atendimento._ler_estado(), chat)
    except Exception:  # noqa: BLE001
        numero = chat.split("@")[0]
    return _tel(numero) if re.fullmatch(r"\+?\d{10,15}", str(numero or "")) else ""


def _candidatos_login(texto):
    apos = re.findall(r"(?:login|usu[aá]rio|user|acesso)\s*(?:[eé]|:|=|-)?\s*([A-Za-z0-9._@-]{3,40})", texto or "", re.I)
    out = [t for t in apos if t.lower() not in ("meu", "minha", "o", "é", "e", "do", "de")]
    out += [t for t in re.findall(r"[A-Za-z0-9._@-]{3,40}", texto or "")
            if (any(c.isdigit() for c in t) and not re.fullmatch(r"\d{10,13}", t)) or len((texto or "").split()) == 1]
    vistos, uniq = set(), []
    for t in out:
        if t.lower() not in vistos and LOGIN_RE.match(t):
            vistos.add(t.lower())
            uniq.append(t)
    return uniq[:4]


TV = re.compile(r"\btv\b|televis|smart|fire ?stick|tv ?box|roku|n[aã]o (tem|acho|encontro|aparece|vejo)[^.]*perfil|"
                r"outro (app|aplicativo)|n[aã]o tem (essa|esta) op", re.I)


PAGOU = re.compile(r"pagu|j[aá] pag|pago\b|pagamento|comprovante|pix|transferi|renov|liber|caiu", re.I)


def _sa(t):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKD", str(t or "")).encode("ascii", "ignore").decode().lower())


def _nome_bate(pagador, texto):
    """O nome de quem pagou aparece no texto (comprovante lido pela IA, nome do contato…)? Pelo menos 2 nomes."""
    partes = [w for w in re.findall(r"[a-z]{3,}", _sa(re.sub(r"\(.*?\)", "", pagador or ""))) if w not in ("dos", "das", "de")]
    if len(partes) < 2:
        return False
    t = _sa(texto)
    return sum(1 for w in partes if re.search(rf"\b{w}\b", t)) >= 2


def _achar_pagamento(chat, texto):
    """Qual pagamento é deste cliente? 1) mesmo telefone; 2) login citado; 3) pagamento SEM login cujo pagador
    aparece no texto/comprovante ou no nome do contato; 4) único pagamento sem login das últimas 3 h com o mesmo valor
    citado. (Muita gente paga com o celular de outra pessoa ou como anônimo.)"""
    tel = _tel_do_chat(chat)
    palavras = {w.lower() for w in re.findall(r"[A-Za-z0-9._@-]{3,40}", texto)}
    with _lock:
        rec = [x for x in _ler().get("recebidos", {}).values() if time.time() - x["ts"] < 7 * 86400]
    achado = sorted([x for x in rec if (tel and x["tel"] == tel) or (x.get("login") and x["login"].lower() in palavras)],
                    key=lambda x: (x["situacao"] == "sem_login", x["ts"]), reverse=True)
    if achado:
        return achado[0]
    livres = [x for x in rec if x["situacao"] == "sem_login" and not x.get("chat") and time.time() - x["ts"] < 3 * 86400]
    try:
        import atendimento
        contato = atendimento._ler_estado().get("nomes", {}).get(chat, "")
    except Exception:  # noqa: BLE001
        contato = ""
    por_nome = [x for x in livres if _nome_bate(x.get("pagador"), texto + " " + contato)]
    if len(por_nome) == 1:
        return por_nome[0]
    valores = {round(float(v.replace(",", ".")), 2) for v in re.findall(r"(?<![\d.,])(\d{2,3}(?:[.,]\d{2})?)(?![\d.,])", texto)}
    por_valor = [x for x in livres if x.get("valor") in valores and time.time() - x["ts"] < 3 * 3600]
    return por_valor[0] if len(por_valor) == 1 and PAGOU.search(texto) else None


def _sem_pagamento(chat, texto):
    """Disse que pagou e mandou um login que existe, mas o pagamento não apareceu (ainda): guarda e renova
    sozinho quando o pagamento chegar (mesmo telefone ou nome do pagador)."""
    if not PAGOU.search(texto):
        return None
    import painel_api
    import rotinas
    for cand in _candidatos_login(texto)[:3]:
        try:
            info = painel_api.consultar(cand)
        except painel_api.ErroPainel:
            continue
        with _lock:
            d = _ler()
            d.setdefault("aguardando", {})[chat] = {"login": cand, "tel": _tel_do_chat(chat), "texto": texto[-1500:],
                                                    "ts": time.time()}
            _salvar(d)
        import atendimento
        atendimento.lembrar_login(chat, cand)
        rotinas.avisar_telegram(f"💰 Cliente diz que pagou e mandou o login {cand} (vence {info.get('vencimento')}), mas "
                                "ainda não há pagamento do telefone/nome dele. Se o pagamento chegar, renovo e aviso "
                                f"sozinho. Se já chegou com outro nome: 📋 Status → 🔑 Informar login.\n“{texto[-200:]}”")
        return _texto("pag_aguardando", None, "", login=cand)
    return None


def _casar_aguardando(pag):
    """Pagamento novo SEM login: algum cliente já mandou o login esperando este pagamento? (telefone ou nome)"""
    with _lock:
        ag = {c: x for c, x in _ler().get("aguardando", {}).items() if time.time() - x["ts"] < 2 * 86400}
    tel = _tel(pag.get("telefone"))
    cands = [(c, x) for c, x in ag.items() if tel and (x.get("tel") or _tel_do_chat(c)) == tel]
    if not cands:
        try:
            import atendimento
            nomes = atendimento._ler_estado().get("nomes", {})
        except Exception:  # noqa: BLE001
            nomes = {}
        cands = [(c, x) for c, x in ag.items() if _nome_bate(pag.get("pagador"), x.get("texto", "") + " " + nomes.get(c, ""))]
    return cands[0] if len(cands) == 1 else (None, None)


def atender_cliente(chat, texto):
    """MODO PASSIVO: o cliente chamou dizendo que pagou. Acha o pagamento pelo telefone (ou login citado) e responde.
    Devolve a resposta ao cliente, ou None (segue o atendimento normal)."""
    if not texto:
        return None
    import painel_api
    import rotinas
    p = _achar_pagamento(chat, texto)
    if not p:
        return _sem_pagamento(chat, texto)
    # sem a palavra “paguei”: só entra se há pagamento SEM LOGIN deste telefone e a mensagem traz um login (ou é TV)
    if not PAGOU.search(texto) and not (p["situacao"] == "sem_login" and (_candidatos_login(texto) or TV.search(texto))):
        return None
    with _lock:
        d = _ler()
        if str(p["id"]) in d.get("recebidos", {}):
            d["recebidos"][str(p["id"])]["chat"] = chat  # para avisar o cliente se você completar pelo Telegram
            _salvar(d)
    nome = _primeiro_nome(p.get("pagador"))
    valor = f"R$ {p['valor']:.2f}".replace(".", ",") if p.get("valor") else "seu pagamento"
    if p["situacao"] == "renovado" and p.get("login"):
        venc = p.get("vencimento")
        try:  # validade atual (o painel é a fonte da verdade)
            venc = painel_api.consultar(p["login"])["vencimento"] or venc
        except Exception:  # noqa: BLE001
            pass
        import atendimento
        atendimento.lembrar_login(chat, p["login"], p.get("telefone"))
        telas = p.get("telas")
        return _texto("pag_ja_renovado", None, nome, valor=valor, login=p["login"], vencimento=venc,
                      telas=f" ({telas} tela{'s' if str(telas) != '1' else ''})" if telas else "")
    if p["situacao"] == "sem_login":
        with _lock:
            d = _ler()
            d["pendentes"][chat] = {**{k: p.get(k) for k in ("id", "telefone", "valor", "pagador")}, "ts": time.time(),
                                    "tentativas": 0}
            _salvar(d)
        if _candidatos_login(texto) or TV.search(texto):  # o login (ou “uso na TV”) já veio junto
            return concluir_pendente(chat, texto)
        return _texto("pag_pedir_login", None, nome, valor=valor)
    rotinas.avisar_telegram(f"💰 FastFlow #{p['id']}: o cliente {p.get('login') or ''} (+{p.get('telefone')}) chamou "
                            "dizendo que pagou, e a renovação automática tinha falhado. Confira/renove manualmente.")
    return _texto("pag_liberando", None, nome, valor=valor, login=p.get("login"))


def pendente(chat):
    p = _ler().get("pendentes", {}).get(chat)
    return p if p and time.time() - p.get("ts", 0) < 3 * 86400 else None


def _primeiro_nome(nome):
    n = (nome or "").strip().split(" ")[0].capitalize()
    return n if n and not any(c.isdigit() for c in n) else ""


RETENTAR_MIN = (3, 15, 60)  # falha técnica na renovação: tenta de novo sozinho (madrugada não espera você acordar)


def _retentar(login, pag, chat, exp_antes, passo=0):
    """Nova tentativa de renovar após falha TÉCNICA. Se o vencimento já mudou (você renovou à mão), não renova de novo."""
    import painel_api
    import rotinas
    if passo >= len(RETENTAR_MIN):
        rotinas.avisar_telegram(f"💰 FastFlow #{pag['id']} · {login}: a renovação automática falhou {len(RETENTAR_MIN) + 1} "
                                "vezes. ⚠️ Renove manualmente.")
        return

    def depois():
        try:
            info = painel_api.consultar(login)
            if exp_antes and info.get("exp") and info["exp"] > exp_antes:
                rotinas.avisar_telegram(f"💰 FastFlow #{pag['id']} · {login}: o vencimento já mudou para {info['vencimento']} "
                                        "(renovado por fora). Não renovei de novo.")
                return
            msg, resumo, ok = liberar(login, pag, info, chat=chat, retentativa=True)
        except painel_api.ErroPainel as e:
            msg, resumo, ok = None, str(e), False
        if ok:
            enviado = ""
            if chat and msg and avisar_ativo():
                try:
                    import atendimento
                    enviado = " · " + str(atendimento.enviar_sistema(chat, msg))
                except Exception as x:  # noqa: BLE001
                    enviado = f" · ⚠️ WhatsApp não enviado ({type(x).__name__})"
            rotinas.avisar_telegram(f"💰 FastFlow #{pag['id']} · {login}: ✅ deu certo na nova tentativa — {resumo}{enviado}")
            return
        print(f"pagamentos: nova tentativa {passo + 1} falhou ({login}): {resumo[:160]}", flush=True)
        _retentar(login, pag, chat, exp_antes, passo + 1)
    t = threading.Timer(RETENTAR_MIN[passo] * 60, depois)
    t.daemon = True
    t.start()


def liberar(login, pag, ja_conferido=None, chat=None, retentativa=False):
    nome = _primeiro_nome(pag.get("pagador"))
    """Confere/renova um login para um pagamento. Devolve (mensagem_cliente, resumo_para_voce, ok)."""
    import painel_api
    meses, telas = planos_detalhe().get(pag.get("valor"), (None, None))
    valor = f"R$ {pag.get('valor'):.2f}".replace(".", ",") if pag.get("valor") else "o valor"
    info = ja_conferido or painel_api.consultar(login)
    if not meses:
        _registrar(pag, login, "falhou", info.get("vencimento"), None)
        return (_texto("pag_liberando", pag, nome, valor=valor, login=login),
                f"⚠️ valor {valor} não está na tabela de planos: renove manualmente", False)
    try:
        novo = painel_api.renovar(login, meses, referencia=f"fastflow-{pag['id']}", conexoes=telas)
        _registrar(pag, login, "renovado", novo["vencimento"], novo.get("telas") or telas)
        return (_texto("pag_renovado", pag, nome, valor=valor, login=login, vencimento=novo["vencimento"]),
                f"renovado pela API até {novo['vencimento']}" + (f" · {telas} tela(s)" if telas else ""), True)
    except painel_api.ErroPainel as e:
        if retentativa:
            return None, f"{e}", False
        if not e.nao_encontrado:  # falha técnica: tenta de novo sozinho em 3, 15 e 60 min
            _retentar(login, pag, chat, info.get("exp"))
            _registrar(pag, login, "falhou", info.get("vencimento"), None)
            return (_texto("pag_liberando", pag, nome, valor=valor, login=login),
                    f"⚠️ a renovação falhou: {e} (vence {info.get('vencimento')}). Vou tentar de novo sozinho em "
                    f"{', '.join(str(m) for m in RETENTAR_MIN)} min e te aviso; se preferir, renove manualmente.", False)
        _registrar(pag, login, "falhou", info.get("vencimento"), None)
        return (_texto("pag_liberando", pag, nome, valor=valor, login=login),
                f"⚠️ renove manualmente: {e} (vence {info.get('vencimento')})", False)


def processar(texto, fonte="telegram", forcar=False):
    """Processa a mensagem de pagamento. Devolve um dict com o que foi feito. forcar=True processa mesmo se o #id
    já passou (use só se ele NÃO foi renovado: “/pagamentos refazer …”)."""
    import atendimento
    import painel_api
    import rotinas
    pag = ler_mensagem(texto)
    if not pag:
        return {"ok": False, "erro": "não é uma mensagem de pagamento FastFlow reconhecida"}
    with _lock:
        d = _ler()
        if pag["id"] in d["processados"] and not forcar:
            return {"ok": True, "repetido": True, "id": pag["id"]}
        d["processados"][pag["id"]] = time.time()
        d.setdefault("textos", {})[pag["id"]] = texto[:3000]
        d["textos"] = dict(list(d["textos"].items())[-300:])
        _salvar(d)
    if not C.recurso("pagamentos"):  # automação desligada no 📱: só avisa você
        rotinas.avisar_telegram(f"💰 FastFlow #{pag['id']} · {pag['pagador']} · +{pag['telefone']} · R$ {pag.get('valor') or '?'}"
                                f"\nLogin informado: {pag['nome_informado'] or '-'}\n(automação de pagamentos DESLIGADA no 📱: nada foi enviado)")
        return {"ok": True, "id": pag["id"], "resumo": "automação desligada: só avisei você", "whatsapp": "não enviado"}
    ativo = avisar_ativo()
    mod_aviso, n_linha = _modulo_aviso() if ativo else (atendimento, 1)
    chat = mod_aviso.chat_do_telefone(pag["telefone"]) if ativo else (re.sub(r"\D", "", pag["telefone"]) + "@c.us")
    nome = _primeiro_nome(pag["pagador"])
    login, info = None, None
    for cand in [c for c in (pag.get("login"), pag["nome_informado"]) if c]:  # linha “Login:” primeiro
        if LOGIN_RE.match(cand) and painel_api.configurado():
            try:
                info = painel_api.consultar(cand)
                login = cand
                break
            except painel_api.ErroPainel:
                login = None  # "Nome informado" era um nome, não um login
    chat_ag = None
    if not login:  # alguém já mandou o login esperando este pagamento?
        chat_ag, ag = _casar_aguardando(pag)
        if chat_ag:
            try:
                info = painel_api.consultar(ag["login"])
                login = ag["login"]
                with _lock:
                    d = _ler()
                    d.get("aguardando", {}).pop(chat_ag, None)
                    _salvar(d)
            except painel_api.ErroPainel:
                chat_ag = None
    if login:
        msg, resumo, ok = liberar(login, pag, info, chat=(chat_ag or chat) if (ativo or chat_ag) else None)
        atendimento.lembrar_login(chat_ag or chat, login, pag["telefone"])
        if chat_ag:  # o cliente está esperando: avisa ele mesmo no modo passivo
            with _lock:
                d = _ler()
                if str(pag["id"]) in d.get("recebidos", {}):
                    d["recebidos"][str(pag["id"])]["chat"] = chat_ag
                    _salvar(d)
            resumo += f" · login que o cliente mandou no WhatsApp: {login}"
            try:
                atendimento.caixa_registrar(chat_ag, "sistema", msg)
                resumo += " · " + atendimento.enviar_sistema(chat_ag, msg)
            except Exception as e:  # noqa: BLE001
                resumo += f" · ⚠️ WhatsApp não enviado ({type(e).__name__})"
    else:
        _registrar(pag, None, "sem_login")
        if ativo:
            with _lock:
                d = _ler()
                d["pendentes"][chat] = dict(pag, ts=time.time(), tentativas=0)
                _salvar(d)
        valor = f"R$ {pag['valor']:.2f}".replace(".", ",") if pag.get("valor") else "seu pagamento"
        msg = _texto("pag_pedir_login", pag, nome, valor=valor) if ativo else ""
        resumo, ok = ("pedi o login no WhatsApp" if ativo else "sem login: espero o cliente chamar"), True
    if not ativo:
        enviado = "📴 cliente não avisado (modo passivo: respondo quando ele chamar)"
    else:
        try:
            enviado = mod_aviso.enviar_sistema(chat, msg) + f" (número {n_linha})"  # fila protegida
        except Exception as e:  # noqa: BLE001
            enviado, ok = f"⚠️ WhatsApp não enviado ({type(e).__name__})", False
    rotinas.avisar_telegram(f"💰 FastFlow #{pag['id']} · {pag['pagador']} · +{pag['telefone']} · "
                            f"R$ {pag.get('valor') or '?'}\nLogin: {login or '(não informado)'}\n{resumo} · {enviado}")
    rotinas.registrar({"id": f"pag-{pag['id']}", "rotina": f"Pagamento FastFlow #{pag['id']}", "acao": "pagamento",
                       "projeto": "", "ok": ok, "resultado": f"{resumo} · {enviado}"})
    return {"ok": ok, "id": pag["id"], "login": login, "resumo": resumo, "whatsapp": enviado}


def concluir_pendente(chat, texto):
    """Cliente respondeu enquanto esperamos o login. Devolve a resposta ao cliente, ou None se não havia pendência."""
    import painel_api
    import rotinas
    p = pendente(chat)
    if not p:
        return None
    if TV.search(texto or ""):  # usa o app da TV (outro aplicativo): o login não aparece lá → você atende
        with _lock:
            d = _ler()
            d["pendentes"].pop(chat, None)
            _salvar(d)
        rotinas.avisar_telegram(f"💰 FastFlow #{p['id']} (R$ {p.get('valor')}, +{p.get('telefone')}): pagamento SEM login e "
                                f"o cliente usa o app da TV. Responda ele (💬 Conversas) e depois: "
                                f"/pagamentos login {p['id']} LOGIN\nMensagem dele: {texto[:200]}")
        try:
            import atendimento
            with atendimento._lock:
                e = atendimento._ler_estado()
                e.setdefault("esperando", {})[chat] = time.time()
                atendimento._salvar_estado(e)
        except Exception:  # noqa: BLE001
            pass
        return _texto("pag_tv_aguardar", None, _primeiro_nome(p.get("pagador")))
    candidatos = _candidatos_login(texto)
    for cand in candidatos[:3]:
        try:
            info = painel_api.consultar(cand)
        except painel_api.ErroPainel:
            continue
        msg, resumo, ok = liberar(cand, p, info, chat=chat)
        with _lock:
            d = _ler()
            d["pendentes"].pop(chat, None)
            _salvar(d)
        import atendimento
        atendimento.lembrar_login(chat, cand, p.get("telefone"))  # RLock: seguro mesmo chamado de dentro do atendimento
        rotinas.avisar_telegram(f"💰 FastFlow #{p['id']} · login informado no WhatsApp: {cand}\n{resumo}")
        return msg
    with _lock:
        d = _ler()
        if chat in d["pendentes"]:
            d["pendentes"][chat]["tentativas"] = d["pendentes"][chat].get("tentativas", 0) + 1
            tent = d["pendentes"][chat]["tentativas"]
            _salvar(d)
        else:
            tent = 0
    if tent >= 3:
        with _lock:
            d = _ler()
            d["pendentes"].pop(chat, None)  # para de insistir; a conversa segue normal e você foi avisado
            _salvar(d)
        rotinas.avisar_telegram(f"💰 FastFlow #{p['id']}: o cliente (+{p.get('telefone')}) não informou um login válido "
                                f"em 3 tentativas. Última mensagem: {texto[:200]}")
        return _texto("pag_login_desisto", None, _primeiro_nome(p.get("pagador")))
    return _texto("pag_login_nao_achado", None, _primeiro_nome(p.get("pagador")))
