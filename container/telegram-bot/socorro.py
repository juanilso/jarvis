"""🛟 O app está ativado e o cliente não consegue usar.

HOJE (o dono, 29/12/2026: “a IA ainda tenta ajudar, quando na verdade deve solicitar que baixe o Xcloud”; “tem cliente que insiste com um app que para ele não está
funcionando”): qualquer app que não abre → baixar o oficial, e os dias passam para lá (_direto). Insistiu no antigo → explica com gentileza, até 2 vezes (_insistiu).
Quem já está no oficial, ou com o recurso 🛟 “login novo” ligado no painel, segue o caminho de antes (28/12/2026):

  1) “não abre” → login NOVO, já ativado com os mesmos dias e as mesmas telas; usuário e senha vão uma vez, para o próprio cliente
  2) continuou sem abrir, ou o app dele não tem onde digitar → baixar o oficial (Xcloud); os dias passam para o login de lá (pagamentos.py)
  3) já está no oficial e continua → a IA orienta e o Paulo é avisado
Quem decide é o programa; a IA só aciona com [[LOGIN_NOVO]] quando percebe uma dificuldade que as palavras daqui não pegaram.

Travas: só com o acesso ATIVO (vencido não é defeito: é renovar); um login novo por cliente a cada 30 dias; travando/lento ou um canal só passa
antes pelo básico; com aviso de instabilidade ligado, ou muita gente reclamando ao mesmo tempo, não cria nada (é o servidor) e avisa o dono.
"""
import re
import time

VALE = 30 * 86400
MAX_30MIN, MAX_DIA = 15, 100  # mais que isso é queda geral: criar login para todo mundo não resolve e enche o painel

_NAO = r"(?:n[aã]o|nao|nem|nunca|num|ñ|n)"
FORTE = re.compile(
    r"\b" + _NAO + r"\b (?:\w+ ){0,3}?(?:abr\w+|funcion\w+|entr(?:a|o|ou|ei|ar)\b|carreg\w+|conect\w+|loga\w*|rod(?:a|ou|ando)\b|peg(?:a|ou|ando)\b|inici\w+|consigo (?:usar|assistir|ver|acessar|entrar|abrir))|"
    r"\b" + _NAO + r" (?:aparec\w+|mostra|tem) (?:nada|nenhum|os canais|a lista|canal)|nada aparece|(?:canais|lista) (?:sumi\w+|desaparec\w+)|sumi\w+ (?:os canais|a lista|tudo)|"
    r"\bsem (?:abrir|funcionar|entrar|carregar|conectar|acesso)\b|tela (?:preta|branca|azul)|parou\b|fecha(?:ndo)? sozinh|(?:fica|s[oó]|t[aá]|est[aá]|ficando) (?:s[oó] )?(?:carregando|rodando|autenticando|girando)|"
    r"(?:login|usu[aá]rio|senha|conta|acesso) (?:\w+ ){0,2}(?:inv[aá]lid|incorret|bloquead|n[aã]o encontrad|expirad|desativad)|d[aá](?:ndo)? erro|deu erro|(?:aparece|mostra|apareceu) (?:um )?erro|"
    r"\binv[aá]lid[oa]s?\b|diz que[^.!?\n]{0,25}(?:incorret|n[aã]o existe|n[aã]o autoriz)|"
    r"diz que (?:t[aá]|est[aá]) (?:vencid|expirad|bloquead)|caiu (?:o |meu )?(?:app|aplicativo|acesso)|continua (?:\w+ ){0,2}(?:igual|mesma|parad|sem|fora|n[aã]o)", re.I)
LEVE = re.compile(r"\btrav\w+|congel\w+|\blent[oa]\b|lentid|buffer|picotando|fica parando|para toda hora|cai toda hora|sem (?:som|imagem|sinal)", re.I)
# o problema é UM canal/jogo, ou outra coisa (link, PIX, foto): login novo não resolve
UM_SO = re.compile(r"\b(?:um|esse|este|esses|alguns?|v[aá]rios|n[oa]s?|uns) canai?s?\b|\bo canal\b|\b(?:o|um|esse|este|esses|alguns?|v[aá]rios|os|nos?) (?:jogos?|filmes?|s[eé]ries?|novela|epis[oó]dio)\b|\b(?:globo|sbt|record|sportv|espn|premiere|telecine|hbo|band)\b", re.I)
OUTRA_COISA = re.compile(r"\b(?:link|pix|qr ?code|copia e cola|boleto|comprovante|cart[aã]o|site|p[aá]gina|foto|imagem que|[aá]udio|telefone|whats\w*)\b", re.I)
_NAO_E_APP = re.compile(r"abrir (?:uma? )?(?:reclama|chamado|disputa|conta)|\b(?:entr|ca[ií])\w* (?:o |meu |esse )?(?:pagamento|dinheiro|valor)|(?:pagamento|dinheiro|valor) (?:ainda )?n[aã]o (?:entr|ca[ií])", re.I)
JA_TENTEI = re.compile(r"\bj[aá] (?:\w+ ){0,2}(?:fiz|fechei|abri|reinicie[iu]|tentei|desligue[iu]|desinstalei|reinstalei|atualizei|limpei|tirei)|fiz (?:isso|tudo)|\bcontinua|n[aã]o (?:adiantou|resolveu|mudou)|"
                       r"mesma coisa|de novo|ainda (?:n[aã]o|est[aá]|t[aá])|nada (?:mudou|ainda)|toda hora", re.I)
_QUEIXA = re.compile(r"\b(?:app|aplicativo|tela|canais|lista)\b[^.?!\n]{0,40}\b(?:n[aã]o|ruim|problema|estranh\w+|fecha\w*|cai|caindo|erro|sumi\w+)\b|\b(?:diz|fala|aparece|mostra) que\b|n[aã]o (?:t[aá]|est[aá]) (?:dando|indo|rolando|certo)|\bproblema\b", re.I)
SEM_ONDE = re.compile(r"n[aã]o (?:tem|tenho|acho|achei|encontr\w+|aparece|mostra|vi)\b[^.!?\n]{0,30}(?:onde|lugar|op[cç][aã]o|campo|sair|trocar|digitar|colocar|usu[aá]rio|senha|login)|n[aã]o pede|n[aã]o d[aá] (?:para|pra) (?:colocar|digitar|sair|trocar|mudar)|"
                      r"entra (?:direto|sozinho|autom)|s[oó] (?:aparece|mostra) (?:o )?(?:n[uú]mero|login|c[oó]digo)|n[aã]o sei (?:onde|como)|\bonde\b|como (?:eu )?(?:coloco|troco|fa[cç]o)", re.I)
NAO_DEU = re.compile(r"n[aã]o (?:deu|foi|vai|consegui|consigo|rolou|serviu|adiantou|resolveu|mudou|aceit\w+|quer)|nada (?:ainda|feito)|mesma coisa|continua|ainda n[aã]o|\binv[aá]lid|incorret", re.I)
FUNCIONOU = re.compile(r"(?<!n[aã]o )(?<!nao )\b(?:abriu|funcionou|funcionando|deu certo|voltou|entrou|entrei|pegou|agora (?:foi|sim)|consegui|resolveu|resolvido|t[aá] (?:ok|pegando|rodando))\b", re.I)
DE_NOVO_OS_DADOS = re.compile(r"(?:manda|envia|passa|qual|quais|repete|perdi|apaguei)\b[^.!?\n]{0,30}\b(?:login|usu[aá]rio|senha|dados|acesso)\b", re.I)
BASICO = re.compile(r"fech[ae]\w* (?:o |e |,)|abra de novo|reinici|desligu?e|atualiz[ae] a lista", re.I)
_ERRO_NA_TELA = re.compile(r"tela preta|\berro\b|n[aã]o foi poss[ií]vel|falha|sem conex[aã]o|inv[aá]lid|incorret|expirad|n[aã]o autoriz|bloquead", re.I)


# ------------------------------------------------------------------ em que passo está cada cliente
def _reg(chat):
    import pagamentos as P
    with P._lock:
        r = dict((P._ler().get("socorro") or {}).get(chat) or {})
    return r if r and time.time() - r.get("t0", 0) < VALE else {}


def fase(chat):
    """"" · "reabrir" · "novo" (login novo entregue) · "ok" (funcionou) · "oficial" (mandado para o app oficial)"""
    return _reg(chat).get("fase", "")


def e_o_velho(chat, login):
    """Este login é o do app que não abre (o que ele tinha antes de eu mandar trocar)?"""
    return bool(login) and str(_reg(chat).get("velho") or "").lower() == str(login).lower()


def _guardar(chat, **v):
    import pagamentos as P
    with P._lock:
        d = P._ler()
        s = d.setdefault("socorro", {})
        r = s.get(chat) or {}
        if not r or time.time() - r.get("t0", 0) >= VALE:
            r = {"t0": time.time()}
        t_ = v.pop("t_", None)
        r.update(v, t=t_ or time.time())
        s[chat] = r
        d["socorro"] = {k: x for k, x in s.items() if time.time() - x.get("t0", 0) < VALE}
        P._salvar(d)


def _entregar(chat, msg, prova):
    """Guarda o que tem de chegar ao cliente. Se ele escreveu enquanto o login era criado, a resposta é descartada (“respondo tudo junto”): sem
    isto o login novo existia e ele nunca recebia usuário e senha. prova: trecho que mostra, na conversa, que chegou."""
    _guardar(chat, entrega=msg, prova=prova)
    return msg


def _falta_entregar(at, chat):
    r = _reg(chat)
    if not r.get("entrega"):
        return ""
    if any(m.get("p") == "bot" and r.get("prova", "") in str(m.get("x", "")) and m.get("t", 0) >= r.get("t0", 0) - 5 for m in at._historico(chat)[-30:]):
        _guardar(chat, entrega="", prova="", t_=r.get("t"))
        return ""
    return r["entrega"]


def reclama(texto):
    """"forte" (não abre, não entra, erro…), "leve" (travando, lento, um canal só) ou "" (não é reclamação do app)."""
    import pagamentos as P
    t = P._sem_midia(texto or "")
    achou = ""
    for frase in re.split(r"[.!?\n]+", t):
        if (OUTRA_COISA.search(frase) or _NAO_E_APP.search(frase)) and not re.search(r"\b(?:app|aplicativo)\b", frase, re.I):
            continue
        if FORTE.search(frase) and not UM_SO.search(frase):
            return "forte"
        if FORTE.search(frase) or LEVE.search(frase):
            achou = "leve"
    if not achou:  # só o print/vídeo do erro, sem escrever nada
        for bloco in re.findall(r"\[(?:IMAGEM|V[IÍ]DEO)[^\]]*\]", texto or "", re.I):
            if re.search(r"TIPO:\W*TELA DE APLICATIVO|V[IÍ]DEO", bloco, re.I) and _ERRO_NA_TELA.search(bloco) and len(re.sub(r"\W", "", t)) < 60:
                return "forte"
    return achou


def _queda_geral():
    """Muitos logins novos em pouco tempo, ou aviso de instabilidade ligado: o problema é o servidor, não o login."""
    try:
        import aviso_momento
        if aviso_momento.bloco():
            return "aviso"
    except Exception:  # noqa: BLE001
        pass
    import pagamentos as P
    with P._lock:
        ts = [x.get("criado", 0) for x in (P._ler().get("socorro") or {}).values()]
    agora = time.time()
    return "muitos" if sum(t > agora - 1800 for t in ts) >= MAX_30MIN or sum(t > agora - 86400 for t in ts) >= MAX_DIA else ""


def _acesso(e, chat, texto):
    """(login ativo deste cliente, dados do painel); (None, None) = vencido ou painel fora do ar; ("", None) = não sabemos o login dele."""
    import painel_api
    import pagamentos as P
    rec = P._renovacao_recente(chat, 30 * 24) or {}
    ordem = P._candidatos_login(P._sem_midia(texto or "")) + [rec.get("login"), (e.get("logins") or {}).get(chat)] + P._logins_da_conversa(chat)
    vistos = set()
    for lg in ordem[:8]:
        lg = P._login_final(lg) if lg else ""
        if not lg or lg.lower() in vistos:
            continue
        vistos.add(lg.lower())
        try:
            info = painel_api.consultar(lg)
        except painel_api.ErroPainel as x:
            if x.nao_encontrado:
                continue
            return None, None  # painel fora do ar: não dá para saber
        if float(info.get("exp") or 0) > time.time() + 43200:
            return info.get("login") or lg, info
        return None, None  # o login dele venceu: é renovação
    return "", None


def _ocupado(chat, texto):
    """O cliente está no meio de outra coisa (pagamento, estorno, troca de app): este fluxo não entra."""
    import pagamentos as P
    if P._ler_comprovante(texto) or P.pendente(chat) or P._pedi_antigo(chat) or P.fala_de_estorno(texto) or P._fase_estorno(chat):
        return True
    with P._lock:
        ag = P._ler().get("aguardando", {}).get(chat) or {}
    return bool(ag.get("comprovante")) and not P._renovacao_recente(chat, 48)  # (o aviso do banco renovou antes: o comprovante guardado já foi usado)


def direto():
    """App que não abre vai direto para o oficial (padrão), sem tentar outro login no mesmo app."""
    import atend_config as C
    return not C.recurso("login_novo")


INSISTE = re.compile(r"\b(?:n[aã]o quero|nao vou|n[aã]o vou|n[aã]o precisa|n[aã]o gosto de)\b[^.!?\n]{0,25}\b(?:outro|troc\w+|baix\w+|mud\w+|instal\w+|xcloud)|\b(?:quero|prefiro|gosto|continuar|ficar|deixa|renova\w*|"
                     r"ativa\w*|libera\w*|tem que ser|s[oó] uso|sempre usei|resolve\w*|arruma\w*|conserta\w*)\b[^.!?\n]{0,30}\b(?:n?esse|n?este|meu|mesmo|o antigo|no antigo|o que eu (?:uso|tenho))\b", re.I)
_CHEGOU = re.compile(r"\b(?:baixei|instalei|apareceu)\b", re.I)
_JA_E_ELE = re.compile(r"\bj[aá] (?:[eé]|eh|uso|tenho|estou|t[oôá]|baixei|instalei)\b[^.!?\n]{0,15}\b(?:n?esse|n?ele|n?isso|x ?cloud)|\b(?:[eé]|eh) (?:ele|esse|isso|o x ?cloud)(?: a[ií])? (?:mesmo|que)|"
                       r"^\W*(?:mas )?(?:[eé]|eh|uso) (?:o |esse )?x ?cloud", re.I)
_INSTALANDO = re.compile(r"play ?store|\bloja\b|\bbaix(?:ei|ando|o|ar)\b|\binstal(?:ei|ando|o|ar)\b|\btv\b|samsung|\blg\b|roku|iphone|android|tv ?box|celular|n[aã]o (?:acho|achei|encontr\w+|aparece)|qual (?:o )?nome|x ?cloud", re.I)


def situacao(chat, texto=""):
    """O que a IA precisa saber de quem já foi mandado para o app oficial (e ainda não chegou lá)."""
    import app_certo
    import oficiais
    app = oficiais.ler().get("app") or ""
    if not app or fase(chat) != "oficial" or _reg(chat).get("no_oficial") or app_certo.ja_no_oficial(chat):
        return ""
    return (f"ESTE CLIENTE JÁ FOI ORIENTADO A TROCAR PARA O {app}: o app antigo não funciona para ele. NÃO dê nenhum passo para consertar o antigo (fechar, reiniciar, limpar, "
            f"reinstalar, atualizar a lista) e não ofereça renovar nele, mesmo que ele insista: ajude a instalar o {app} no aparelho dele (só Android) e peça o login que aparece. "
            "Os dias passam para lá sem cobrar.")


# ------------------------------------------------------------------ o fluxo
def atender(at, e, chat, nome, texto):
    """A resposta pronta, ou None (segue o atendimento normal)."""
    import app_certo
    import atend_config as C
    import painel_api
    import pagamentos as P
    import aparelho
    if not texto or not painel_api.configurado() or not app_certo.tem_lista() or _ocupado(chat, texto):
        return None
    if aparelho.e_apple(P._sem_midia(texto)):
        return None  # “não tem nenhum jeito no iPhone?” não é app quebrado
    if _CHEGOU.search(P._sem_midia(texto)) and (P._candidatos_login(P._sem_midia(texto)) or "LOGIN_NA_TELA" in texto):
        return None  # “não abriu, baixei o outro, apareceu 123”: já é o login do app novo, a troca segue no fluxo do pagamento
    falta = _falta_entregar(at, chat)
    if falta:
        return falta
    r = _reg(chat)
    f = r.get("fase", "")
    t = P._sem_midia(texto).strip()
    ruim = reclama(texto)
    if f == "novo":
        if FUNCIONOU.search(t) and not ruim and not NAO_DEU.search(t):
            _guardar(chat, fase="ok")
            return C.msg("socorro_ok", login=r.get("novo", ""))
        if DE_NOVO_OS_DADOS.search(t) and not ruim:
            dados = next((m["x"] for m in reversed(at._historico(chat)) if m.get("p") == "bot" and re.search(r"(?im)^\W*senha\b", str(m.get("x", "")))), "")
            if dados:
                return "Claro! Aqui estão de novo 👇\n\n" + "\n".join(x for x in dados.splitlines() if re.match(r"\W*(?:usu[aá]rio|senha|login|user\w*|pass\w*|v[aá]lido)\b", x, re.I) and len(x) < 90)
        if ruim or SEM_ONDE.search(t) or NAO_DEU.search(t):
            return _para_oficial(at, e, chat, nome, texto)
        return None
    if f == "ok" and ruim == "forte":
        return _para_oficial(at, e, chat, nome, texto)
    if f == "oficial" and direto():
        return _insistiu(at, e, chat, nome, texto, ruim)
    if f in ("oficial", "ok"):
        return None  # daqui para a frente é o padrão que já existe (baixar o oficial, passar os dias, IA e Paulo)
    falas = [str(m.get("x", "")) for m in at._historico(chat)[-12:] if m.get("p") == "cliente" and m.get("t", 0) > time.time() - 6 * 3600]
    if ruim != "forte" and not FUNCIONOU.search(t) and (JA_TENTEI.search(t) or NAO_DEU.search(t) or re.fullmatch(r"\W*(?:e )?nada\W*", t, re.I)) and (
            f == "reabrir" or any(reclama(x) == "forte" for x in falas[-5:])):
        ruim = "forte"  # “já reiniciei tudo e nada”, depois de ter dito que não abre
    if not ruim:
        # ele reclamou agora há pouco, a gente pediu o login e ele mandou só o login
        if not (re.search(r"\d{4,}", t) and P._candidatos_login(t) or "LOGIN_NA_TELA" in texto) or len(re.sub(r"\W", "", t)) > 45 or not any(reclama(x) == "forte" for x in falas[-4:]):
            return None
        ruim = "forte"
    bots = " ".join(str(m.get("x", "")) for m in at._historico(chat)[-10:] if m.get("p") == "bot" and m.get("t", 0) > time.time() - 86400)
    if ruim == "leve" and not (JA_TENTEI.search(t) and BASICO.search(bots)):
        return None  # travando/lento/um canal: primeiro o básico (a IA orienta); continuou, aí sim
    return _resolver(at, e, chat, nome, texto)


def acionar(at, e, chat, nome, texto):
    """[[LOGIN_NOVO]] escrito pela IA: o próximo passo deste cliente (com as mesmas travas), ou None."""
    import painel_api
    import pagamentos as P
    if not painel_api.configurado() or _ocupado(chat, texto):
        return None
    # só a queixa que veio DEPOIS da última renovação (ou do último passo daqui): “meu app parou”, dito antes de resolver, não conta de novo
    falta = _falta_entregar(at, chat)
    if falta:
        return falta
    with P._lock:
        passou = max([x.get("ts", 0) for x in (P._ler().get("transferidos") or {}).values() if x.get("chat") == chat] or [0])  # os dias foram para o app novo
    desde = max(time.time() - 86400, _reg(chat).get("t", 0), (P._renovacao_recente(chat, 24) or {}).get("ts", 0) or 0, passou)
    falas = [str(m.get("x", "")) for m in at._historico(chat)[-14:] if m.get("p") == "cliente" and m.get("t", 0) > desde] + [texto or ""]
    if FUNCIONOU.search(P._sem_midia(texto or "")) and not reclama(texto):
        return None
    if not any(reclama(x) or _QUEIXA.search(P._sem_midia(x)) for x in falas[-7:]):
        return None  # a IA escreveu o comando sem o cliente ter reclamado de nada (perguntou o preço, disse “obrigado”…)
    f = fase(chat)
    if f in ("novo", "ok"):
        return _para_oficial(at, e, chat, nome, texto)
    return None if f == "oficial" else _resolver(at, e, chat, nome, texto)


def _resolver(at, e, chat, nome, texto):
    import app_certo
    import oficiais
    # quem já está no oficial não tem para onde trocar: segue o caminho do login novo
    if direto() and oficiais.ler().get("app") and not _reg(chat).get("no_oficial") and not app_certo.ja_no_oficial(chat) and not app_certo.e_oficial(app_certo.app_do_cliente(chat, "", texto)):
        return _direto(at, e, chat, nome, texto)
    return _novo_login(at, e, chat, nome, texto)


def _direto(at, e, chat, nome, texto):
    """O app dele não abre: baixar o oficial. Não tenta consertar nem cria outro login."""
    import app_certo
    import oficiais
    import pagamentos as P
    velho, info = _acesso(e, chat, texto)
    t = P._sem_midia(texto)
    geral = _queda_geral()
    if geral == "aviso":
        return None  # 🚨 instabilidade avisada pelo dono: trocar de app não resolve, a IA explica o aviso
    if velho is None:  # venceu (ou o painel não respondeu)
        lg, venc = _vencido(e, chat, texto)
        if not lg or P.PAGOU.search(t) or reclama(texto) != "forte":
            return None
        lk = oficiais.ler().get("link_pagamento") or ""
        _guardar(chat, fase="oficial", velho=lg)
        return _entregar(chat, P._texto("socorro_vencido", None, "", login=lg, vencimento=venc[:10], link=f" pelo link {lk}" if lk else ""), "eu ativo direto nele")
    if not velho and P.PAGOU.search(t):
        return None  # “paguei e não abre”, sem login: o fluxo do pagamento pede o que falta
    if velho and (app_certo.errado(velho) or (P._no_app_antigo(chat, texto) and not P._veio_do_app_novo(chat, velho, texto))):
        _guardar(chat, fase="oficial", velho=velho)
        return P._texto("app_parado", None, "", visual=app_certo.visual())
    app = app_certo.app_do_cliente(chat, velho, texto)
    if app_certo.e_oficial(app):
        return _novo_login(at, e, chat, nome, texto)
    dias = int(max(0, (float((info or {}).get("exp") or 0) - time.time()) / 86400 + 0.5))
    quanto = f"os seus {dias} dias" if dias > 1 else "os dias que você ainda tem"
    rec = P._renovacao_recente(chat, 1)
    agora = bool(velho and rec and time.time() - rec.get("ts", 0) < 900 and not BASICO.search(t) and not JA_TENTEI.search(t))  # acabou de ativar: o app aberto ainda não sabe
    if geral == "muitos":
        P._relatar("🛟 Muitos clientes dizendo que o app não abre ao mesmo tempo. Estou mandando baixar o app oficial, mas parece queda do servidor: se for, ligue o "
                   "🚨 Aviso do momento, que eu paro de mandar trocar.", "precisa", "socorro-geral")
    _guardar(chat, fase="oficial", app=app, velho=velho, mandado=time.time())
    P._relatar(f"🛟 {velho or 'cliente sem login informado'}: o app{' ' + app if app else ''} não funciona para ele. Mandei baixar o app oficial; quando mandar o login de lá, eu passo os dias.",
               "info", f"socorro-{chat}")
    return _entregar(chat, P._texto("socorro_oficial_agora" if agora else "socorro_oficial", None, "", login=velho, quanto=quanto, visual=app_certo.visual(),
                                      ja_usa="" if app else f" Se já é o {oficiais.ler()['app']} que você usa, me avisa que o caminho é outro."), "para lá, sem cobrar nada")


def _vencido(e, chat, texto):
    """(login, vencimento) do acesso vencido deste cliente, ou ("", "")."""
    import painel_api
    import pagamentos as P
    for lg in (P._candidatos_login(P._sem_midia(texto or "")) + [(e.get("logins") or {}).get(chat)] + P._logins_da_conversa(chat))[:6]:
        if not lg:
            continue
        try:
            info = painel_api.consultar(P._login_final(lg))
        except painel_api.ErroPainel as x:
            if x.nao_encontrado:
                continue
            return "", ""
        if 0 < float(info.get("exp") or 0) <= time.time():
            return info.get("login") or lg, str(info.get("vencimento") or "")
        return "", ""
    return "", ""


def _insistiu(at, e, chat, nome, texto, ruim):
    """Já foi mandado para o oficial e volta a reclamar do antigo, ou quer ficar nele: gentil e firme, duas vezes. Depois, a IA (sabendo disso) e o Paulo."""
    import app_certo
    import pagamentos as P
    r = _reg(chat)
    t = P._sem_midia(texto or "")
    with P._lock:
        passou = any(x.get("chat") == chat and x.get("ts", 0) > r.get("t0", 0) for x in (P._ler().get("transferidos") or {}).values())
    if not passou and not r.get("no_oficial") and _JA_E_ELE.search(t) and not re.search(r"\bbaixei|\binstalei", t, re.I):  # “já é o Xcloud que eu uso”: não há para onde trocar
        _guardar(chat, no_oficial=True, fase="")
        import oficiais
        _guardar(chat, app=oficiais.ler().get("app"))
        return _novo_login(at, e, chat, nome, texto) or (P._texto("socorro_pedir_login", None, "") if _acesso(e, chat, texto)[0] == "" else None)
    if passou or app_certo.ja_no_oficial(chat):  # já chegou no oficial: se for ele que não abre, é outro problema
        return _novo_login(at, e, chat, nome, texto) if ruim == "forte" and not r.get("criado") else None
    cands = P._candidatos_login(t)
    if cands and not r.get("anotei") and len(re.sub(r"\W", "", t)) < 45:  # mandou o login do antigo (o do oficial aparece sem assinatura)
        import painel_api
        try:
            info = painel_api.consultar(P._login_final(cands[0]))
            if float(info.get("exp") or 0) > time.time() + 3 * 86400:
                _guardar(chat, anotei=time.time(), velho=info.get("login") or cands[0])
                at.lembrar_login(chat, info.get("login") or cands[0])
                return P._texto("socorro_anotei", None, "", login=info.get("login") or cands[0])
        except painel_api.ErroPainel:
            pass
    if _INSTALANDO.search(INSISTE.sub(" ", t)) or P._candidatos_login(t) or "LOGIN_NA_TELA" in (texto or ""):
        return None  # está instalando (ou com dúvida de como), ou mandou um login: a conversa anda
    if ruim != "forte" and not INSISTE.search(t):
        return None
    n = int(r.get("insistiu") or 0)
    if n >= 2:
        if n == 2:
            _guardar(chat, insistiu=3)
            try:
                import auditor
                auditor.sinal(P._linha_do_chat(chat), chat, "o app dele não funciona, já expliquei como baixar o oficial e ele insiste no antigo", "nao_resolvido", e=e)
            except Exception as x:  # noqa: BLE001
                print("socorro: auditor:", type(x).__name__, flush=True)
        return None
    _guardar(chat, insistiu=n + 1)
    return P._texto("socorro_insiste_de_novo" if n else "socorro_insiste", None, "")


def _novo_login(at, e, chat, nome, texto):
    import app_certo
    import painel_api
    import pagamentos as P
    if _reg(chat).get("criado"):  # um login novo por cliente: o próximo passo é o app oficial
        return _para_oficial(at, e, chat, nome, texto)
    velho, info = _acesso(e, chat, texto)
    if not velho:
        ult = " ".join(str(m.get("x", "")) for m in at._historico(chat)[-6:] if m.get("p") == "bot")
        if velho == "" and not P.PAGOU.search(P._sem_midia(texto)) and not P._no_app_antigo(chat, texto) and not P._migrando_app(chat, texto=texto) and not re.search(r"\blogin\b", ult, re.I):
            return P._texto("socorro_pedir_login", None, "")  # sem o login não dá para saber se está em dia
        return None
    if app_certo.errado(velho) or (P._no_app_antigo(chat, texto) and not P._veio_do_app_novo(chat, velho, texto)):  # o app dele está em manutenção: login novo não adianta
        ditos = [m for m in at._historico(chat)[-12:] if m.get("p") == "bot" and re.search(r"em manuten[cç][aã]o", str(m.get("x", "")), re.I)]
        return None if len(ditos) >= 2 else P._texto("app_parado", None, "", visual=app_certo.visual())
    app = app_certo.app_do_cliente(chat, velho, texto)
    rec = P._renovacao_recente(chat, 1)
    bots = " ".join(str(m.get("x", "")) for m in at._historico(chat)[-6:] if m.get("p") == "bot")
    if rec and time.time() - rec.get("ts", 0) < 900 and fase(chat) != "reabrir" and not BASICO.search(bots + " " + P._sem_midia(texto)) and not JA_TENTEI.search(P._sem_midia(texto)):
        _guardar(chat, fase="reabrir", app=app)  # acabou de ativar: o app aberto ainda não sabe
        return P._texto("socorro_reabrir", None, "", login=velho)
    geral = _queda_geral()
    if geral:
        if geral == "muitos":
            P._relatar("🛟 Muitos clientes dizendo que o app não abre ao mesmo tempo: parei de criar login novo, porque parece queda do servidor. Se for, ligue o "
                       "🚨 Aviso do momento; quando voltar ao normal, eu continuo sozinho.", "precisa", "socorro-geral")
        return None
    dias = int(max(1, (float(info["exp"]) - time.time()) / 86400 + 0.5))
    tel = P._tel_completo(chat)
    try:
        if len(tel) < 10:
            raise painel_api.ErroPainel("sem o telefone do cliente")
        teste = painel_api.criar_teste(tel)
        novo = str(teste.get("login") or "")
        if not novo or novo.lower() == velho.lower():
            raise painel_api.ErroPainel("o painel não devolveu um login novo")
        ni = painel_api.consultar(novo)
        if float(ni.get("exp") or 0) > time.time() + 3 * 86400:
            raise painel_api.ErroPainel(f"o painel devolveu o {novo}, que já tem assinatura")
        ren = painel_api.renovar(novo, dias=dias, conexoes=info.get("telas"), referencia=f"login novo no lugar de {velho}")
    except painel_api.ErroPainel as x:
        P._relatar(f"🛟 {velho}: o app não abre e não consegui criar o login novo ({str(x)[:120]}). Orientei o cliente a baixar o app oficial.", "precisa", f"socorro-{chat}")
        return _para_oficial(at, e, chat, nome, texto, velho=velho, venc=info.get("vencimento"), app=app)
    venc = ren.get("vencimento") or ""
    P.esquecer_validade(novo, velho)
    with P._lock:
        d = P._ler()
        d.setdefault("transferidos", {})[velho.lower()] = {"novo": novo, "dias": dias, "chat": chat, "ts": time.time(), "motivo": "app não abria"}
        if app:
            d.setdefault("apps_login", {})[novo.lower()] = {"ok": True, "app": app, "t": time.time(), "chat": chat, "v": 2}
        P._salvar(d)
    P.registrar_manual(chat, novo, venc, f"socorro-{velho.lower()}")
    at.lembrar_login(chat, novo)
    e.setdefault("logins", {})[chat] = novo
    _guardar(chat, fase="novo", velho=velho, novo=novo, app=app, dias=dias, criado=time.time())
    P._relatar(f"🛟 {velho}: o cliente não conseguia usar{' o ' + app if app else ' o app'}. Criei o login {novo} com os mesmos {dias} dia(s) (vence {venc}). O {velho} "
               "continua ativo no painel: desative se quiser.", "ok")
    msg = P._texto("socorro_novo", None, "", login=novo, vencimento=venc[:10], no_app=f"No *{app}*" if app else "No aplicativo",
                   depois="me avisa que a gente te ajuda passo a passo" if app_certo.e_oficial(app) else "me avisa que eu passo você para outro aplicativo, sem perder nenhum dia")
    dados = P._dados_acesso(teste, novo)
    return _entregar(chat, msg + "\n\n" + dados + (f"\n📅 Válido até: {venc[:10]}" if venc else ""), dados[:60])


def _para_oficial(at, e, chat, nome, texto, velho="", venc="", app=""):
    import app_certo
    import oficiais
    import pagamentos as P
    r = _reg(chat)
    app = app or r.get("app") or app_certo.app_do_cliente(chat, r.get("novo") or velho, texto)
    exp = 0
    try:
        import painel_api
        if velho:
            exp = float(painel_api.consultar(velho).get("exp") or 0)
        else:
            velho, info = _acesso(e, chat, texto)
            venc, exp = (info or {}).get("vencimento") or "", float((info or {}).get("exp") or 0)
    except painel_api.ErroPainel:
        pass
    dias = int(max(0, (exp - time.time()) / 86400 + 0.5))
    if not velho or not oficiais.ler().get("app"):
        return None
    _guardar(chat, fase="oficial", app=app)
    if app_certo.e_oficial(app):  # já está no oficial: não há para onde trocar
        P._fato(chat, f"O cliente já usa o {app}, o acesso {velho} está ativo até {venc[:10]} e nem o login novo resolveu. Não crie outro login nem mande baixar o app que ele já "
                      "tem: pergunte em qual aparelho ele assiste e o que aparece na tela, e ajude passo a passo. O Paulo já foi avisado.")
        try:
            import auditor
            auditor.sinal(P._linha_do_chat(chat), chat, f"app oficial ativado ({velho}) e o cliente não consegue usar; o login novo não resolveu", "nao_resolvido", e=e)
        except Exception as x:  # noqa: BLE001
            print("socorro: auditor:", type(x).__name__, flush=True)
        return None
    return _entregar(chat, P._texto("socorro_oficial", None, "", quanto=f"os seus {dias} dias" if dias > 1 else "os seus dias", visual=app_certo.visual()), "para lá, sem cobrar nada")
