"""🚪 Estorno e cancelamento, em etapas (o dono: “quero que seja resolvido da melhor forma”).

ESTORNO
  1º pedido  → RESOLVER a causa (quase sempre: pagou e não liberaram, app parado, tela preta) e compensar com dias.
  insistiu   → respeitar: o sistema registra o pedido com você, com tudo pronto para decidir (valor, data, quem pagou, PIX,
               login, o que foi tentado), e diz isso ao cliente — sem segurar, sem pedir nada, sem prometer prazo.
               Procon/justiça/“só quero meu dinheiro” vai direto para cá.
  desistiu   → agradece e segue o atendimento.
CANCELAMENTO (sem pedir dinheiro)
  1º pedido  → pode cancelar; pergunta o motivo e oferece resolver, UMA vez.
  confirmou  → cancelado: nada é cobrado, o acesso vai até o vencimento, e ele não recebe mais recado nem retomada.
Garantias do sistema (não dependem da IA): depois que o cliente insiste no estorno, NADA renova sozinho com o pagamento
dele; quem devolve o dinheiro é você; pagamento estornado nunca mais vale para renovar.
"""
import re
import time

import auditor

DINHEIRO = re.compile(
    r"estorn|reembols|chargeback|\bdevolu[cç][aã]o\b|devolv\w*[^.?!\n]{0,20}(dinheiro|valor|pagamento|grana|pix)|"
    r"(meu|o) dinheiro de volta|quero (s[oó] )?(o )?(meu )?dinheiro\b|contest\w*[^.?!\n]{0,15}(compra|pagamento|cobran|pix)", re.I)
CANCELA = re.compile(
    r"\b(quero|queria|vou|pode|podem|gostaria de|preciso|como( eu)?( fa[cç]o)?( para| pra)?)\b[^.!?\n]{0,18}\bcancel\w*|"
    r"\bcancel(a|ar|e|em|amento)\b[^.!?\n]{0,20}\b(assinatura|plano|acesso|conta|tudo|servi[cç]o|meu|minha)|"
    r"n[aã]o (quero|vou) mais (renovar|continuar|usar|assinar|o servi[cç]o|a assinatura|o plano)|quero (sair|encerrar)\b", re.I)
# “não preciso de reembolso, só cancelar”: fala de dinheiro para dizer que NÃO quer (virava pedido de estorno, com link e tudo)
SEM_DINHEIRO = re.compile(
    r"\b(?:n[aã]o|nem)\s+(?:quero|queria|preciso|precisa|fa[cç]o quest[aã]o|pe[cç]o|pedi|estou pedindo|t[oô] pedindo|[eé])\s+(?:mais\s+)?"
    r"(?:(?:de|do|da|o|a|os|um|uma|nenhum|nenhuma|receber|pedir|meu|que|devolva\w*|me|devolver)\s+)*(?:estorn\w*|reembols\w*|devolu\w+|dinheiro)"
    r"(?:\s+de volta)?|\b(?:sem|nem)\s+(?:o\s+|de\s+|direito a\s+)?(?:estorno|reembolso|devolu\w+)|"
    r"\bn[aã]o\s+(?:tem|existe|h[aá]|rola)\s+(?:nem\s+|mais\s+)?(?:\w+\s+){0,3}?(?:estorno|reembolso|devolu\w+)|(?:estorno|reembolso|devolu\w+)\s+n[aã]o\s+precisa", re.I)
_CANCELAR = re.compile(r"\bcancel\w*", re.I)
SO_CANCELAR = re.compile(r"\bs[oó]\s+(?:quero\s+|queria\s+)?(?:o\s+)?cancel\w+|cancel\w+\s+mesmo\b|pode (?:j[aá] )?cancelar\b|j[aá] decidi", re.I)
_NAO = r"(?<!n[aã]o )(?<!nem )"
DESISTIU = re.compile(
    r"n[aã]o (quero|preciso|precisa|vou querer|vai precisar) mais (d[eo] |o |a )?(estorno|reembolso|devolu\w+|cancel\w+|dinheiro)|"
    r"(desisto|desisti) d[oe] (estorno|reembolso|cancel\w+)|deixa (o estorno|o cancelamento|pra l[aá]|quieto)|"
    r"(pode )?esquece\w* o (estorno|cancelamento)|(n[aã]o precisa|nem precisa) (mais )?(estornar|cancelar|devolver)|"
    r"vou (continuar|ficar) com|" + _NAO + r"\b(resolveu|funcionou|deu certo|voltou a funcionar)\b|"
    r"(agora|j[aá]) (t[aá]|est[aá]|ficou) (tudo )?(certo|funcionando|ok|bom|normal|resolvido)|tudo certo (agora|aqui)", re.I)
INSISTE = re.compile(
    r"procon|reclame ?aqui|consumidor\.gov|justi[cç]a|advogad|processar|pol[ií]cia|boletim de ocorr|"
    r"s[oó] quero (o |meu )?(estorno|dinheiro|reembolso)|quero (s[oó] )?(o )?meu dinheiro|j[aá] (disse|falei|pedi)[^.!?\n]{0,30}(estorn|dinheiro|cancel|reembols)|"
    r"n[aã]o quero (mais nada|b[oô]nus|dias|resolver|saber|desconto|explica)|(quero|exijo) (o )?(estorno|reembolso|dinheiro) (j[aá]|agora|hoje|mesmo|logo)[^.!?\n]*(!|$)", re.I)
CONFIRMA = re.compile(r"^\W*(sim|isso|confirmo|confirmado|pode( sim| cancelar)?|quero( sim| mesmo| cancelar)?|cancela(r)?|ok|certeza|tenho certeza|"
                      r"pode ser|quero cancelar mesmo)\b", re.I)
NEGOU = re.compile(r"n[aã]o (fazemos|fa[cç]o|trabalhamos com|temos|tem|h[aá]|existe|[eé] poss[ií]vel|d[aá] (para|pra))[^.!?\n]{0,30}(estorn|reembols|devolu|devolver|cancelar)", re.I)


def _classificar(texto):
    texto = SEM_DINHEIRO.sub(" ", texto or "")
    if DINHEIRO.search(texto):
        return "estorno"
    return "cancelamento" if CANCELA.search(texto) or re.search(r"\bs[oó] (quero )?cancel", texto, re.I) else ""


def pediu(texto):
    """“estorno”, “cancelamento” ou "" — só o que o cliente ESCREVEU (não o que aparece numa imagem)."""
    import pagamentos
    t = pagamentos._sem_midia(texto or "")
    return "" if DESISTIU.search(t) else _classificar(t)


def _mudar(cid, **k):
    with auditor._trava:
        d = auditor._ler()
        c = d["casos"].get(cid)
        if not c:
            return {}
        s = c.setdefault("saida", {})
        s.update(k)
        auditor._salvar(d)
        return dict(c)


def observar(at, e, chat, nome, texto):
    """Antes do fluxo de pagamento e da IA: em que etapa este cliente está? Devolve o caso (com `saida`) ou None."""
    import pagamentos
    t = pagamentos._sem_midia(texto or "")
    linha = int(getattr(at, "LINHA", 1))
    with auditor._trava:
        c = auditor._caso_do_chat(auditor._ler(), linha, chat)
    s = dict((c or {}).get("saida") or {})
    if s.get("etapa") and DESISTIU.search(t) and not _classificar(DESISTIU.sub(" ", t)):
        with auditor._trava:
            d = auditor._ler()
            cc = d["casos"][c["id"]]
            auditor._ev(cc, f"🙂 desistiu do {s.get('tipo')}")
            if cc["status"] == "aguardando_dono" and "ESTORNO" in str(cc.get("pergunta_dono") or ""):
                cc["status"] = "com_auditor"  # você não precisa mais decidir: para a cobrança
                cc.pop("pergunta_dono", None)
            auditor._salvar(d)
        if s.get("registrado"):
            import threading
            threading.Thread(target=auditor._ao_dono, args=(f"🙂 *{c['id']}*: o cliente DESISTIU do {s.get('tipo')}. Não devolva o pagamento; o "
                             "atendimento voltou ao normal.",), daemon=True).start()
        return _mudar(c["id"], etapa=0, desistiu=time.time(), registrado=None)
    if s.get("tipo") == "estorno" and s.get("etapa") and SEM_DINHEIRO.search(t) and _CANCELAR.search(t) and not DINHEIRO.search(SEM_DINHEIRO.sub(" ", t)):
        # perguntou da devolução, mas quer SÓ cancelar (“cancelar mesmo, sem devolução”): ficava preso no estorno, esperando você
        with auditor._trava:
            d = auditor._ler()
            cc = d["casos"][c["id"]]
            auditor._ev(cc, "🚪 não quer dinheiro de volta: só cancelar")
            if cc["status"] == "aguardando_dono":
                cc["status"] = "com_auditor" if cc.get("falou_em") else "aberto"
                cc.pop("pergunta_dono", None)
            auditor._salvar(d)
        return _mudar(c["id"], tipo="cancelamento", etapa=2, t2=time.time(), registrado=None)
    tipo = _classificar(t) if not DESISTIU.search(t) else ""
    ja = (e.get("saiu") or {}).get(chat) or {}
    if tipo == "cancelamento" and not s.get("etapa") and time.time() - float(ja.get("t") or 0) < 3 * 86400:
        ja["vezes"] = int(ja.get("vezes") or 0) + 1  # já está cancelado e ele fala de novo: confirma, sem abrir outro caso
        return {"id": ja.get("caso") or "", "chat": chat, "nome": nome, "motivo": "", "saida": {"tipo": "cancelamento", "etapa": 2, "ja_cancelado": ja["vezes"], "t": ja["t"]}}
    if tipo and s.get("etapa") == 1 and not INSISTE.search(t) and (
            "COMPROVANTE_LIDO" in (texto or "") or "LOGIN_NA_TELA" in (texto or "") or pagamentos._candidatos_login(t)):
        return c  # mandou o login/comprovante que pedimos (mesmo citando o estorno): está deixando resolver
    if not tipo:
        if s.get("etapa") == 1 and s.get("tipo") == "cancelamento" and s.get("falamos") and CONFIRMA.search(t) and _perguntamos(at, chat):
            return _mudar(c["id"], etapa=2, t2=time.time())
        return c if s.get("etapa") else None
    if not c:
        c = auditor.sinal(linha, chat, t[:300], "estorno", nome=nome, e=e)
        if not c:
            return None
        s = {}
    if s.get("tipo") == "estorno":
        tipo = "estorno"  # quem já pediu o dinheiro continua no estorno, mesmo dizendo “cancela”
    if not s.get("etapa"):
        etapa = 2 if INSISTE.search(t) and (tipo == "estorno" or s.get("desistiu")) and re.search(
            r"procon|justi|advog|process|pol[ií]c|boletim|reclame|consumidor|s[oó] quero|j[aá] (disse|falei|pedi)", t, re.I) else 1
        if tipo == "cancelamento" and SO_CANCELAR.search(t):
            etapa = 2  # “só cancelar mesmo”: já decidiu e já disse por quê; confirma na hora, sem interrogatório
        s = {"tipo": tipo, "etapa": etapa, "t1": time.time(), "vezes": 1, "falamos": None, "registrado": None}
    else:
        s["vezes"] = int(s.get("vezes") or 1) + 1
        if s["etapa"] == 1 and (s.get("falamos") or INSISTE.search(t)):
            s["etapa"] = 2
            s["t2"] = time.time()
        if tipo == "estorno" and s.get("tipo") == "cancelamento":
            s.update(tipo="estorno", etapa=1 if not INSISTE.search(t) else 2)
    return _mudar(c["id"], **s)


def auditor_ev(cid, x):
    with auditor._trava:
        d = auditor._ler()
        if cid in d["casos"]:
            auditor._ev(d["casos"][cid], x)
            auditor._salvar(d)


def _perguntamos(at, chat):
    """A nossa última mensagem falava de cancelar (o “sim” do cliente é para isso)?"""
    ult = next((m for m in reversed(at._historico(chat)[-6:]) if m.get("p") == "bot"), None)
    return bool(ult and re.search(r"cancel", str(ult.get("x", "")), re.I) and "?" in str(ult.get("x", "")))


def quer_dinheiro(chat):
    """O cliente INSISTIU no estorno (e não desistiu)? Então nada renova sozinho com o pagamento dele."""
    with auditor._trava:
        cs = [c for c in auditor._ler()["casos"].values() if c.get("chat") == chat and c.get("saida")]
    return any(c["saida"].get("tipo") == "estorno" and int(c["saida"].get("etapa") or 0) >= 2 for c in cs
               if c.get("status") in ("aberto", "com_auditor", "aguardando_dono"))


def saiu(at, chat, e=None):
    """Cancelou: não recebe recado em massa nem retomada (até voltar a falar em assinar/renovar)."""
    e = e if e is not None else at._ler_estado()
    return bool((e.get("saiu") or {}).get(chat))


def voltou(e, chat, texto):
    import pagamentos
    if (e.get("saiu") or {}).get(chat) and re.search(r"renov|assin|voltar|pagar|paguei|link|quero de novo", pagamentos._sem_midia(texto or ""), re.I) \
            and not pediu(texto):
        e["saiu"].pop(chat, None)


def _dados(c):
    """O que você precisa para decidir: pagamento(s), acesso e o que foi tentado."""
    import painel_api
    import pagamentos
    chat, tel = c["chat"], pagamentos._tel_do_chat(c["chat"])
    with pagamentos._lock:
        d = pagamentos._ler()
    pg = []
    for r in list(d.get("recebidos", {}).values()) + list(d.get("comprovantes", {}).values()):
        if r.get("chat") == chat or (tel and r.get("tel") == tel):
            pg.append((r.get("ts", 0), r.get("valor"), r.get("data") or time.strftime("%d/%m/%Y %H:%M", time.localtime(r.get("ts", 0))),
                       r.get("pagador") or "?", str(r.get("id") or "")))
    if not pg:
        cp = (d.get("aguardando", {}).get(chat) or {}).get("comprovante") or pagamentos._comprovante_da_conversa(chat, 24 * 10)
        if cp:
            pg.append((cp.get("ts") or 0, cp.get("valor"), cp.get("data"), cp.get("pagador") or "?", str(cp.get("id") or "")))
    pg = sorted(pg, key=lambda x: -x[0])[:2]
    login, venc = c.get("login") or next(iter(pagamentos._logins_da_conversa(chat)), ""), ""
    if login:
        try:
            venc = painel_api.consultar(login).get("vencimento") or ""
        except Exception:  # noqa: BLE001
            pass
    return {"pagamentos": pg, "login": login, "vencimento": venc}


def _rs(v):
    try:
        return f"R$ {float(v):.2f}".replace(".", ",")
    except (TypeError, ValueError):
        return ""


def para_o_dono(c):
    """O resumo pronto para decidir o estorno."""
    x = _dados(c)
    p = "; ".join(f"{_rs(v) or 'valor ?'} em {quando} · pagou: {quem}" + (f" · PIX {pid}" if pid else "") for _t, v, quando, quem, pid in x["pagamentos"]) \
        or "não achei o pagamento (peça ao cliente ou veja no FastFlow)"
    motivo = re.sub(r"\s+", " ", str(c.get("motivo") or ""))[:140]
    return (f"INSISTIU NO ESTORNO. Pagamento: {p}. Acesso: {x['login'] or 'sem login'}" + (f", vence {x['vencimento']}" if x["vencimento"] else "")
            + (f". 🎁 já ganhou {c['bonus']['dias']} dias" if c.get("bonus") else "") + f". Motivo: “{motivo}”. "
            f"Depois de devolver: {c['id']}: estorno feito (eu aviso o cliente)")


def _dias_parado(c):
    """Há quantos dias ele pagou e está sem usar (para a compensação)."""
    x = _dados(c)
    t = [p[0] for p in x["pagamentos"] if p[0]]
    return int(max(0, min(30, (time.time() - max(t)) // 86400))) if t else 0


def instrucoes(c):
    """Para quem responde (Paulo ou Juliana), conforme a etapa."""
    s = (c or {}).get("saida") or {}
    if not s:
        return ""
    et, tipo = int(s.get("etapa") or 0), s.get("tipo")
    if et == 0:
        return ("O CLIENTE DESISTIU do pedido de estorno/cancelamento: agradeça em uma frase, confirme que está tudo certo e siga "
                "normalmente. Não volte ao assunto. ") if s.get("desistiu") and time.time() - s["desistiu"] < 3600 else ""
    if tipo == "estorno" and et == 1:
        teto = int(auditor.cfg().get("bonus_max") or 0)
        dias = min(teto, _dias_parado(c)) if teto else 0
        return ("PEDIDO DE ESTORNO, 1ª VEZ. O melhor desfecho é resolver AGORA o que causou o pedido. Em uma mensagem curta: (1) peça "
                "desculpa com sinceridade, sem justificar; (2) RESOLVA pelo DOSSIÊ: pagou e não foi liberado → com o login, "
                "[[LIBERAR: login]]; falta o login → peça SÓ o login; acesso ativo com problema → o passo técnico certo; app parado → "
                "app oficial, passando os dias; "
                + (f"(3) ofereça {dias or 'alguns'} dia(s) de cortesia pelo transtorno (no máximo {teto}; quando aceitar, [[BONUS:N]]); " if teto and not c.get("bonus") else "")
                + "(4) pergunte se assim fica bom. NÃO diga que não faz estorno, não discuta, não peça dados bancários e não mande "
                "link de estorno ainda. Se ele repetir o pedido, o sistema registra o estorno. ")
    if tipo == "estorno":
        return (f"ESTORNO JÁ REGISTRADO com o responsável às {time.strftime('%H:%M', time.localtime(s.get('registrado') or time.time()))}. Quem "
                "devolve é ele. Respeite a decisão: não ofereça bônus, não tente segurar, não renove, não peça comprovante nem "
                "login. Se perguntar, diga que o pedido está com o responsável e que você avisa por aqui; não prometa data nem "
                "valor. Se ele DISSER que desistiu, aí sim volte ao atendimento normal. ")
    if et == 1:
        return ("PEDIU PARA CANCELAR (não pediu dinheiro). Diga que pode cancelar sem problema, pergunte em uma frase o que "
                "aconteceu e, se for algo que dá para resolver, ofereça resolver UMA vez. Termine perguntando: “quer mesmo que eu "
                "cancele?”. Não insista, não dificulte, não peça comprovante. ")
    return "CANCELAMENTO JÁ CONFIRMADO: não ofereça mais nada; se ele quiser voltar, ajude normalmente. "


def resposta_pronta(at, e, chat, c, nome=""):
    """As duas mensagens que não podem depender da IA: estorno registrado e cancelamento confirmado (uma vez cada)."""
    import oficiais
    import pagamentos
    s = (c or {}).get("saida") or {}
    if s.get("ja_cancelado"):
        return pagamentos._texto("saida_ja_cancelado", None, pagamentos._primeiro_nome(nome or ""), quando=time.strftime("%d/%m às %H:%M", time.localtime(s["t"])))
    if int(s.get("etapa") or 0) < 2 or s.get("registrado"):
        return ""
    primeiro = pagamentos._primeiro_nome(nome or c.get("nome") or "")
    if s.get("tipo") == "estorno":
        c = _mudar(c["id"], registrado=time.time())
        foco = para_o_dono(c)
        with auditor._trava:
            d = auditor._ler()
            cc = d["casos"][c["id"]]
            cc["status"], cc["pergunta_dono"] = "aguardando_dono", foco[:600]
            auditor._ev(cc, "💸 pedido de estorno registrado para você decidir")
            auditor._salvar(d)
        import threading
        threading.Thread(target=auditor._pedir_ao_dono, args=(c["id"], foco), daemon=True).start()
        lk = oficiais.ler().get("link_estorno") or ""
        return pagamentos._texto("saida_estorno_registrado", None, primeiro,
                                 link=f" Se preferir, você também pode fazer o pedido por aqui: {lk}" if lk else "")
    x = _dados(c)
    ate = ""
    try:
        import painel_api
        if x["login"] and float(painel_api.consultar(x["login"]).get("exp") or 0) > time.time():
            ate = f" O seu acesso continua funcionando até *{x['vencimento']}*."
    except Exception:  # noqa: BLE001
        pass
    _mudar(c["id"], registrado=time.time())
    e.setdefault("saiu", {})[chat] = {"t": time.time(), "motivo": str(c.get("motivo") or "")[:160], "caso": c["id"]}
    motivo = str(c.get("motivo") or "")[:120]

    def _fim(cid=c["id"]):
        time.sleep(3)
        try:
            auditor.devolver(cid, "resolvido", "cancelamento confirmado")
            auditor._ao_dono(f"🚪 cancelamento confirmado (login {x['login'] or '?'}{', ativo até ' + x['vencimento'] if ate else ''}). "
                             f"Motivo: “{motivo}”. Não pediu dinheiro de volta.", caso=cid)
        except Exception as y:  # noqa: BLE001
            print("saida:", y, flush=True)
    import threading
    threading.Thread(target=_fim, daemon=True).start()
    return pagamentos._texto("saida_cancelado", None, primeiro, ate=ate, vencimento=x["vencimento"] if ate else "")


def depois(c, resposta):
    """Na saída da IA: nunca nega estorno; na 1ª vez não manda o link; com o estorno registrado, nada de liberar/bônus."""
    import oficiais
    s = (c or {}).get("saida") or {}
    et = int(s.get("etapa") or 0)
    if not et:
        return resposta
    lk = oficiais.ler().get("link_estorno") or ""
    if s.get("tipo") == "estorno" and et == 1 and lk:
        fr = [f for f in re.split(r"(?<=[.!?\n])\s+", resposta) if lk.split("//")[-1].rstrip("/") not in f]
        if len(" ".join(fr)) > 40:
            resposta = " ".join(fr)
    if s.get("tipo") == "estorno" and et >= 2:
        resposta = re.sub(r"\s*\[\[(LIBERAR|BONUS|TRANSFERIR)[^\]]*\]\]\s*", " ", resposta).strip()
    if NEGOU.search(resposta):
        fr = [f for f in re.split(r"(?<=[.!?\n])\s+", resposta) if not NEGOU.search(f)]
        resposta = " ".join(fr).strip()
        if len(resposta) < 40:
            resposta = "Entendo, e respeito o seu pedido 🙏 Quem decide a devolução é o responsável; antes, deixa eu tentar resolver o que aconteceu. Me conta o que não funcionou?"
    if resposta:
        _mudar(c["id"], falamos=time.time())
    return resposta


def estornado(cid):
    """Você disse “estorno feito”: o pagamento nunca mais vale para renovar e o cliente sai das listas."""
    import linhas
    import pagamentos
    c = auditor.caso(cid)
    if not c:
        return
    pagamentos.marcar_estornado(c["chat"])
    _mudar(cid, etapa=2, tipo="estorno", estornado=time.time(), registrado=(c.get("saida") or {}).get("registrado") or time.time())
    at = linhas.modulos(c["linha"])[0]
    with at._lock:
        e = at._ler_estado()
        e.setdefault("saiu", {})[c["chat"]] = {"t": time.time(), "motivo": "estorno feito"}
        at._salvar_estado(e)
