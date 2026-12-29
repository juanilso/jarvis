"""🔎 Revisor: toda resposta escrita pela IA é conferida com os FATOS antes de ir para o cliente.

Antes, cada erro da IA ganhava a sua trava (renovou sem renovar, comprovante de novo…) e o próximo erro, diferente, passava. Aqui a
resposta inteira é conferida de uma vez, em três degraus:
  1) `problemas()` — regras exatas, com o que o painel e a conversa mostram (data que não existe, “venceu” com o acesso em dia, pedir
     o login que ele já mandou, texto interno, pedir CPF ou senha, conversa fiada com o cliente esperando…);
  2) `opiniao()`   — uma IA rápida relê a resposta com os fatos e só APONTA o erro (nunca escreve para o cliente);
  achou erro → a IA escreve de novo, sabendo o que errou;
  3) errou outra vez, ou ficou fora do ar → `proximo_passo()`: o próximo passo certo, que o sistema sabe sem IA nenhuma.
Marcas do sistema ([[LIBERAR]]…) não são conferidas aqui: quem confere é quem executa.
"""
import json
import re
import time

_MARCAS = re.compile(r"\s*\[\[[^\]]*\]\]\s*")
_LG = r"(?:login|usu[aá]rio)"
INTERNO = re.compile(
    r"</?(?:pensar|ficha|resposta)>|\blinha sozinha\b|sa[ií] do contexto|perdi o contexto|(?:tarefa|conversa|mensagem) anterior que est|modelo de linguagem|"
    r"\[sistema\b|\(nota interna|resposta para (?:enviar ao|o) cliente|aqui est[aá] a (?:resposta|mensagem)|\bo cliente (?:pediu|disse|mandou|quer|est[aá])\b|"
    r"\bpreciso responder\b|\bDOSSI[EÊ]\b|FATO DO SISTEMA|intelig[eê]ncia artificial|\bprompt\b", re.I)
DADO_INDEVIDO = re.compile(
    r"\b(?:cpf|rg|c[oó]digo de seguran[cç]a|n[uú]mero do cart[aã]o|dados banc[aá]rios)\b[^.!\n]{0,60}(?:\?|por favor|me (?:passa|manda|informa))|"
    r"(?:me (?:passa|manda|informa|diz)|qual|confirma)[^.!\n]{0,40}\b(?:cpf|rg|senha|cart[aã]o|conta banc[aá]ria)\b|titular da conta|mais de 18|maior de idade|sua idade", re.I)
INVERTIDO = re.compile(r"(?:no|ao|em)? ?aguardo d[oe] (?:seu|sua) (?:retorno|resposta|confirma\w+)|aguardo (?:o seu retorno|a sua (?:confirma\w+|resposta)|sua (?:confirma\w+|resposta))", re.I)
ESPERANDO = re.compile(r"\baguard|\besper(?:o|ando|ar|arei)\b|fico no aguardo", re.I)
PEDE_LOGIN = re.compile(
    rf"\b(?:me (?:manda|passa|envia|informa|diz|fala|mande|passe|envie|diga|confirma)|mande|envie|passe|informe|qual (?:[eé] )?(?:o )?(?:seu )?|preciso (?:d[oe] )?|falta (?:s[oó] )?(?:o )?|"
    rf"consegue[^.?!\n]{{0,25}}(?:mandar|passar|olhar))[^.?!\n]{{0,60}}\b{_LG}\b|n[uú]meros? (?:que|do)[^.?!\n]{{0,25}}(?:aparece|tela)[^.?!\n]{{0,30}}(?:ativ|liber|mand)", re.I)
LOGIN_OUTRO = re.compile(r"\b(?:antig|velh|nov[oa]|outro|cert[oa]|corret|se o seu aplicativo n[aã]o|ap[oó]s instalar|depois de instalar|quando (?:instalar|abrir)|instal|baix)", re.I)
VENCEU = re.compile(rf"\b(?:acesso|{_LG}|assinatura|plano|conta|ele)\b[^.!?\n]{{0,45}}\b(?:venceu|vencid[oa]|expirou|expirad[oa])", re.I)
ATE_DATA = re.compile(r"(?:at[eé]|vence(?:u)?(?: em)?|vencimento(?: em)?|validade(?: at[eé])?)\D{0,8}(\d{1,2}/\d{1,2}/\d{4})", re.I)
VAZIA = re.compile(
    r"(?:como|em que) (?:eu )?posso (?:te |lhe )?ajudar|me (?:conta|explica|fala) (?:um pouco )?(?:mais|melhor)|pode me explicar melhor|estou (?:por aqui|[aà] disposi[cç][aã]o)|qualquer (?:coisa|d[uú]vida)|"
    r"o que (?:voc[eê] )?precis(?:a|ar)|o que aconteceu\?|tudo certo com o seu acesso\?", re.I)
CONCRETO = re.compile(
    rf"https?://|\b(?:baix|instal|fech|abr[ae]|reinici|atualiz|recarreg|tomada|roteador|print|comprovante|{_LG}|estorno|cancel|respons[aá]vel|Paulo|\d{{2}}/\d{{2}}|ativ|renov|liber|dias?|pag(?:ar|ue|amento)|"
    r"R\$|play store|test[ae]|nome completo)", re.I)
RECLAMA = re.compile(r"n[aã]o (?:\w+ ){0,2}?(?:carreg|abr[ei]|funcion|entr[ao]|conect|aparec|pass[ao]|rod[ao]|peg[ao]|foi|mudou)|tela preta|trav[ao]|congel|parou|\berro\b|sem (?:sinal|imagem|abrir|funcionar)|continua|fora do ar", re.I)
RESOLVEU = re.compile(r"(?<!n[aã]o )\b(?:voltou|funcionou|agora foi|deu certo|resolveu|resolvido|t[aá] funcionando|est[aá] funcionando)\b|n[aã]o precisa mais|deixa o estorno|deixa pra l[aá]", re.I)
QUER_APP = re.compile(r"\bassin\w+|\btest\w+|\bapp\b|aplicativo|\bbaix\w+|\binstal\w+|\bindic\w+|primeira vez|contrat\w+|quero (?:ter|come[cç]ar|ser cliente)|funciona n[ao]|\btroc\w+|sou novo", re.I)
JA_CLIENTE = re.compile(r"\brenov\w+|\bvenc\w+|\bmeu (?:acesso|login|app|aplicativo|plano)\b|mensalidade|(?:mais|outro) (?:um )?m[eê]s|j[aá] sou cliente", re.I)
PEDE_GENTE = re.compile(r"\b(?:atendente|humano|pessoa de verdade|gente de verdade|falar com (?:algu[eé]m|uma pessoa|o dono|o respons[aá]vel))\b", re.I)
NAO_TEM_COMP = re.compile(r"n[aã]o (?:consigo|tenho|achei|acho|tem como|sei (?:mandar|pegar))[^.!?\n]{0,40}(?:comprovante|mandar|enviar|recibo)|apaguei|sem (?:o )?comprovante", re.I)
PROMETE = re.compile(r"\b(?:vou|deixa eu|irei) (?:\w+ )?(?:verificar|conferir|checar|chamar|ver no sistema|consultar)|j[aá] (?:te )?(?:retorno|falo|confirmo)|um (?:momento|instante) que", re.I)
QUAL_APP = re.compile(r"\b(?:qual|que)\b[^.?!\n]{0,12}\b(?:app|aplicativo)\b|\b(?:app|aplicativo)\b[^.?!\n]{0,12}\b(?:baixo|instalo|uso)\b", re.I)
VALIDADE = re.compile(r"quando (?:\w+ ){0,3}?venc|vence quando|(?:qual|data)[^.?!\n]{0,20}vencimento|(?:t[oôáa]|est(?:ou|[aá])) em dia\s*\?|at[eé] quando|quantos dias", re.I)
COBRANDO = re.compile(r"^\W*(?:e a[ií]|\?+|alguma novidade|conseguiu|j[aá] (?:liberou|viu|foi)|cad[eê]|al[oô]|oi\?)", re.I)
_OBRIGADO = re.compile(r"\b(?:obrigad\w*|obg|brigad\w*|valeu|vlw|agrade[cç]o|show|perfeito|top)\b", re.I)


class _Agradece:
    """Só agradeceu, confirmou ou cumprimentou (sem pergunta e sem assunto)?"""

    @staticmethod
    def match(t):
        import atendimento
        t = str(t or "").strip()
        if not t or "?" in t or re.search(r"\d{3,}", t):
            return False
        return atendimento._so_ack(t) or bool(re.match(r"^\W*(?:oi+|ol[aá]|bom dia|boa (?:tarde|noite))\W*$", t, re.I)) or bool(
            _OBRIGADO.search(t) and len(t.split()) <= 7 and not RECLAMA.search(t) and not re.search(r"\b(?:mas|quero|como|qual|quando|link|cancel|estorn)\w*", t, re.I))


AGRADECE = _Agradece

CONSERTA = re.compile(r"\b(?:reinici\w+|reinstal\w+|desinstal\w+|limp\w+ (?:o )?(?:cache|dados)|tir\w+ da tomada|roteador|atualiz\w+ (?:a |o )?(?:lista|app|aplicativo)|recarreg\w+|dados m[oó]veis|"
                      r"fech\w+[^.!?\n]{0,40}\babr\w+|(?:confir|confer|verifi)\w+ (?:a |o |se (?:a |o )?)?(?:senha|usu[aá]rio|internet|conex[aã]o))", re.I)
PASSOS = [  # problema técnico com o acesso em dia: um por vez, na ordem, pulando o que já foi dito
    (r"fech\w*[^.\n]{0,40}(?:app|aplicativo)|(?:app|aplicativo)[^.\n]{0,30}fech", "Vamos resolver isso agora 👍 Feche o aplicativo por completo, espere 1 minuto e abra de novo. Me conta se a lista carregou?"),
    (r"tomada|roteador|reinici", "Agora tire da tomada o aparelho (ou desligue o celular) e o roteador por 1 minuto e ligue de novo. Depois abra o aplicativo e me diz se mudou alguma coisa?"),
    (r"atualiz\w+ (?:a )?lista|recarreg", "No aplicativo, abra as *Configurações* e toque em *Atualizar/Recarregar lista*. Quando terminar, veja se os canais aparecem e me avisa."),
    (r"dados m[oó]veis|outra (?:internet|rede)|4g|5g", "Vamos ver se é a internet: abra o aplicativo usando os *dados móveis* do celular, sem o Wi-Fi. Se funcionar, o problema está na internet da casa. O que apareceu?"),
]


def _sem(t):
    return re.sub(r"[*_~]", "", _MARCAS.sub(" ", str(t or ""))).strip()


def _frases(t):
    return [f for f in re.split(r"(?<=[.!?\n])\s+", str(t or "")) if f.strip()]


def contexto(chat, texto=""):
    """O que o sistema sabe desta conversa, para conferir a resposta (nada aqui vem da IA)."""
    import app_certo
    import atendimento
    import oficiais
    import pagamentos as P
    import socorro
    agora = time.time()
    hist = P_hist(chat)
    cli = [m for m in hist if m.get("p") == "cliente"]
    bots = [m for m in hist if m.get("p") == "bot"]
    falas = [P._sem_midia(str(m.get("x", ""))) for m in cli[-10:]]
    if texto and (not falas or falas[-1][:60] != P._sem_midia(texto)[:60]):
        falas.append(P._sem_midia(texto))
    logins = {}
    sabido = (atendimento._ler_estado().get("logins") or {}).get(chat) or ""
    for lg in P._candidatos_login(P._sem_midia(texto)) + P._logins_da_conversa(chat) + ([sabido] if sabido else []):
        if lg.lower() in logins or len(logins) >= 5:
            continue
        try:
            inf = P._consultar_cache(lg)
            logins[lg.lower()] = {"login": lg, "exp": float(inf.get("exp") or 0), "venc": str(inf.get("vencimento") or "")[:10]}
        except Exception:  # noqa: BLE001 — não existe, ou o painel não respondeu
            continue
    with P._lock:
        d = P._ler()
    ag = dict(d.get("aguardando", {}).get(chat) or {})
    tudo = " \n ".join(str(m.get("x", "")) for m in hist[-40:]) + "\n" + (texto or "")
    # onde as renovações mudaram algo agora há pouco, o cache de 90 s do painel ainda mostra a data velha: vale a do registro
    datas = {str(r.get("vencimento") or "")[:10] for r in list(d.get("recebidos", {}).values()) if r.get("chat") == chat or str(r.get("login") or "").lower() in logins}
    datas |= {x["venc"] for x in logins.values()} | set(re.findall(r"\d{2}/\d{2}/\d{4}", tudo))
    renovados = {str(lg).lower() for lg, _t, _v in P.renovacoes_reais(chat, 48)}
    do_novo = [k for k, x in logins.items() if P._veio_do_app_novo(chat, x["login"], texto)]
    # o login que vale: o que foi renovado (ou recebeu os dias) agora, depois o do app novo, depois o mais recente da conversa
    logins = dict(sorted(logins.items(), key=lambda kv: (kv[0] not in do_novo or kv[0] not in renovados, kv[0] not in renovados, kv[0] not in do_novo)))
    return {"chat": chat, "texto": P._sem_midia(texto or ""), "falas": falas, "logins": logins, "ag": ag, "datas": {x for x in datas if x}, "of": oficiais.ler(),
            "bots": [str(m.get("x", "")) for m in bots[-14:]], "renovados": renovados,
            "em_dia": [x for k, x in logins.items() if x["exp"] > agora + 86400 or k in renovados],
            "comprovante": bool(ag.get("comprovante")) or "COMPROVANTE_LIDO" in tudo, "midia": bool(re.search(r"\[(?:IMAGEM|PDF|ARQUIVO|V[IÍ]DEO|M[IÍ]DIA)", tudo, re.I)),
            "migrando": P._migrando_app(chat, texto=texto), "app_velho": P._no_app_antigo(chat, texto) and not do_novo, "pedi_antigo": P._pedi_antigo(chat),
            "fase_estorno": P._fase_estorno(chat), "disse_pagou": P._disse_que_pagou(chat, texto), "pendente": bool(d.get("pendentes", {}).get(chat)),
            "login_do_novo": bool(do_novo), "esperando_nos": _esperando_nos(chat), "app_bom": app_certo.usa_aceito(chat, texto) if app_certo.tem_lista() else "",
            "socorro": socorro.fase(chat), "tem_lista": app_certo.tem_lista(),
            "usa_oficial": bool(logins) and bool(re.search(r"\b" + re.escape((oficiais.ler().get("app") or "?").lower()) + r"\b", " ".join(str(m.get("x", "")) for m in cli[-14:]).lower() + " " + (texto or "").lower())),
            "nome": P._primeiro_nome((atendimento._ler_estado().get("nomes") or {}).get(chat, ""))}


def _esperando_nos(chat):
    """Alguém da equipe (Paulo, responsável) ficou de dar retorno a este cliente?"""
    try:
        import atendimento
        import auditor
        if chat in (atendimento._ler_estado().get("esperando") or {}):
            return True
        return any(x.get("chat") == chat and x.get("status") in ("com_auditor", "aguardando_dono") for x in auditor.casos())
    except Exception:  # noqa: BLE001
        return False


def P_hist(chat):
    """As mensagens desta conversa em todos os números (Juliana, 2º número e Paulo), em ordem."""
    import linhas
    h = []
    for n in linhas.lista():
        try:
            h += linhas.modulos(n)[0]._historico(chat)[-40:]
        except Exception:  # noqa: BLE001
            continue
    return sorted(h, key=lambda m: m.get("t", 0))


def _assunto_aberto(c):
    """O cliente está esperando uma solução (e não só agradecendo ou dando bom dia)?"""
    if c["fase_estorno"] or c["pendente"] or c["ag"].get("comprovante") or c["pedi_antigo"]:
        return True
    if c["disse_pagou"] and not c["renovados"]:
        return True
    rec = " ".join(c["falas"][-4:])
    return bool(RECLAMA.search(rec) or re.search(r"\blink\b|quero (?:pagar|renovar|assinar|cancelar)|quando vence", rec, re.I))


def quer_pagar_txt(c):
    """O que ele disse AGORA é sobre pagar de novo (outro mês, outro acesso)?"""
    return bool(re.search(r"\blink\b|quero (?:pagar|renovar)|vou pagar|outro (?:m[eê]s|acesso|login)|mais (?:um|uma) (?:m[eê]s|tela)", c["texto"], re.I))


_PRECO = re.compile(r"R\$\s*(\d{1,4}(?:[.,]\d{1,2})?)(?!\d)", re.I)
_PRAZO = re.compile(r"\b(\d{1,3})\s*(dias?|m[eê]s(?:es)?|anos?)\b|\b(um)\s+(m[eê]s|ano)\b|\b(mensal|bimestral|trimestral|semestral|anual)\b", re.I)
_PRAZO_NOME = {"mensal": 30, "bimestral": 60, "trimestral": 90, "semestral": 180, "anual": 365}
_OFERTA = re.compile(r"\b(?:plano|mensalidade|custa|sai por|fica (?:em|por)|valor (?:[eé]|d[ao])|pre[cç]o|por apenas|tabela)\b", re.I)
_NAO_OFERTA = re.compile(r"receb|seu pagamento|voc[eê] pagou|comprovante de|\bpix de\b|caiu|faltam?\b|vence|[uú]ltimos", re.I)


PERGUNTA_PRECO = re.compile(r"\b(?:q[uanto]{3,6}|qto|qnto|qt|qnt)s? (?:custa|[eé]|eh|fica|sai|t[aá]|est[aá]|cobra)\b|pre[cç]os?\b|\bvalores\b|qual (?:[eé] )?o valor|valor (?:do|dos|da|para|pra)\b|quais (?:s[aã]o )?(?:os )?planos|tabela de", re.I)
_FALA_EQUIPE = re.compile(r"nossa equipe|n[aã]o (?:faz|est[aá]|trabalha|atende) mais", re.I)


def preco_errado(t):
    """O preço ou o prazo que não está na tabela oficial (“R$ 45 por 3 meses”), ou "" (tudo certo)."""
    import pagamentos as P
    tab = {v: round(float(m) * 30) for v, (m, _t) in P.planos_detalhe().items()}
    if not tab:
        return ""
    for f in _frases(t):
        if _NAO_OFERTA.search(f):
            continue
        itens = [(m.start(), "v", round(float(m.group(1).replace(",", ".")), 2), m.group(0)) for m in _PRECO.finditer(f)]
        for m in _PRAZO.finditer(f):
            n, un = (int(m.group(1)), m.group(2)) if m.group(1) else (1, m.group(4)) if m.group(3) else (_PRAZO_NOME[m.group(5).lower()], "dias")
            itens.append((m.start(), "d", n * (365 if un[:3].lower() == "ano" else 30 if un[:1].lower() == "m" else 1), m.group(0)))
        itens.sort()
        tipos = "".join(x[1] for x in itens)
        if re.fullmatch(r"(?:vd)+|(?:dv)+", tipos):  # “R$ 25,00 = 30 dias · R$ 45,00 = 60 dias”
            for a, b in zip(itens[::2], itens[1::2]):
                v, d = (a, b) if a[1] == "v" else (b, a)
                if v[2] not in tab or abs(tab[v[2]] - d[2]) > 6:
                    return f"{v[3]} por {d[3]}"
        elif _OFERTA.search(f):
            fora = next((x for x in itens if x[1] == "v" and x[2] not in tab), None)
            if fora:
                return fora[3]
    return ""


def problemas(c, resposta, sou_paulo=False):
    """[(código, o que dizer à IA para ela corrigir)] — só o que dá para provar com os fatos. Um erro aqui dentro nunca derruba a resposta."""
    try:
        return _problemas(c, resposta, sou_paulo)
    except Exception as x:  # noqa: BLE001
        print("revisor: ERRO INTERNO:", type(x).__name__, str(x)[:160], flush=True)
        return []


def _problemas(c, resposta, sou_paulo=False):
    import pagamentos as P
    import saida
    t = _sem(resposta)
    if not t:
        return []
    out = []
    uso = c["texto"]
    lk = (c["of"].get("link_pagamento") or "").split("//")[-1].rstrip("/")
    import atendimento
    if INTERNO.search(t) or atendimento.vazou_raciocinio(t, pt=False):
        out.append(("interno", "saiu texto INTERNO (instrução, raciocínio ou “saí do contexto”). Escreva só a mensagem para o cliente"))
    if DADO_INDEVIDO.search(t):
        out.append(("dado", "NUNCA peça CPF, senha, idade, titularidade nem dado de banco: o atendimento só precisa do login (número) e do comprovante"))
    if (ESPERANDO.search(uso) or COBRANDO.search(uso) or RESOLVEU.search(uso) or c["fase_estorno"] >= 2 or c["ag"].get("conferindo")) and INVERTIDO.search(t):
        out.append(("invertido", "quem está esperando é o CLIENTE; não diga que você aguarda o retorno dele. Diga o que falta da NOSSA parte e que você avisa por aqui"))
    if saida.NEGOU.search(t):
        out.append(("negou", "nunca negue estorno nem cancelamento"))
    import nomes
    if nomes.cita(resposta):
        out.append(("nome", f"não cite {' nem '.join(nomes.lista())}: diga “a nossa equipe”. Se ele perguntou por essa pessoa: “{nomes.fala()}”"))
    recentes = " ".join(c["bots"][-3:])
    if any(nomes.pergunta(x) for x in c["falas"][-2:]) and not _FALA_EQUIPE.search(t) and not _FALA_EQUIPE.search(recentes):
        out.append(("quem_atende", f"ele perguntou por quem não atende mais: diga primeiro “{nomes.fala()}”"))
    if PERGUNTA_PRECO.search(uso) and not _PRECO.search(t) and not _PRECO.search(recentes) and P.planos_detalhe():
        out.append(("sem_preco", f"ele perguntou o preço: informe os valores da tabela oficial ({P.tabela_txt()})"))
    pe = preco_errado(t)
    if pe:
        out.append(("preco", f"“{pe}” não existe. A tabela oficial é: {P.tabela_txt()}"))
    # datas de validade
    ruins = [x for x in ATE_DATA.findall(t) if "/".join(p.zfill(2) for p in x.split("/")) not in c["datas"]]
    if ruins:
        certo = "; ".join(f"{x['login']} vence {x['venc']}" for x in c["logins"].values()) or "não há validade conhecida: não cite data"
        out.append(("data", f"a data {ruins[0]} não existe no sistema. O certo: {certo}"))
    # “venceu” com o acesso em dia
    for f in _frases(t):
        if not VENCEU.search(f) or re.search(r"\b(?:se|caso|quando|antes)\b|n[aã]o (?:est[aá] |t[aá] )?(?:venc|expir)", f, re.I):
            continue
        if not c["logins"]:
            out.append(("venceu", "você ainda não sabe qual é o login dele: não diga que venceu; peça o login (número que aparece no aplicativo)"))
            break
        cit = [x for k, x in c["logins"].items() if k in f.lower()]
        if (cit and all(x in c["em_dia"] for x in cit)) or (not cit and c["em_dia"] and next(iter(c["logins"].values())) in c["em_dia"]):
            x = (cit or c["em_dia"])[0]
            out.append(("venceu", f"o login {x['login']} está EM DIA (até {x['venc'] or 'data do painel'}): não diga que venceu e não cobre"))
            break
    # “está ativo” para quem o sistema nem sabe quem é
    if not c["em_dia"] and not c["renovados"] and (P.frases_que_afirmam(t) or P.frases_que_afirmam(t, P.AFIRMA_ATIVO)):
        out.append(("ativo", "o sistema NÃO mostra nenhum acesso ativo deste cliente: não diga que está ativo/liberado; diga o que falta"))
    # comprovante que já chegou (e já foi usado)
    if (c["renovados"] or (c["comprovante"] and c["em_dia"]) or c["ag"].get("comprovante")) and not c["ag"].get("antigos") and not quer_pagar_txt(c) and P.pede_comprovante(t):
        out.append(("comprovante", "o pagamento dele JÁ foi recebido e usado: não peça comprovante. Responda ao que ele disse agora"))
    import aparelho
    ofer = aparelho.promete(t)
    if ofer:
        out.append(("aparelho", f"“{ofer[:90]}” está ERRADO: o aplicativo é só para Android (celular ou tablet Android, TV com Android, TV Box). Não existe para iPhone, iPad, iOS, App Store, nem "
                                "loja da Samsung/LG/Roku. Diga isso com gentileza e pergunte se ele tem um aparelho Android"))
    # mandar baixar o app que ele já usa
    apps = "|".join(re.escape(x.strip()) for x in [c["of"].get("app") or "?"] + str(c["of"].get("app_antigo") or "").split(",") if x.strip())
    if (c["usa_oficial"] or c["login_do_novo"]) and not c["pedi_antigo"] and re.search(r"\b(?:baix\w+|instal\w+)\b[^.!?\n]{0,40}(?:" + apps + ")", t, re.I) and not re.search(r"reinstal|desinstal|de novo|novamente", t, re.I):
        out.append(("ja_usa", f"ele JÁ usa o {c['of']['app']}: não mande baixar nem peça o login do aplicativo novo; resolva o que ele disse"))
    import socorro
    no_oficial = c["usa_oficial"] or c["login_do_novo"]
    # o app dele não funciona para ele: é trocar, não consertar (nem insistir)
    quebrou = socorro.direto() and bool(c["of"].get("app")) and not no_oficial and (c.get("socorro") == "oficial" or any(socorro.reclama(f) == "forte" for f in c["falas"][-3:]))
    if quebrou and not RESOLVEU.search(uso) and CONSERTA.search(t) and c["of"]["app"].lower() not in t.lower() and not re.search(r"TROCAR_APP|LOGIN_NOVO", str(resposta)):
        out.append(("conserta", f"o app dele não funciona para ele: não tente consertar (fechar, reiniciar, limpar, reinstalar, atualizar lista). Mande baixar o {c['of']['app']} e mandar o login que "
                                "aparece nele, ou escreva só [[TROCAR_APP]] numa linha sozinha"))
    # login e senha só saem do sistema (repetir os que ele já entregou nesta conversa, pode)
    m_s = re.search(r"\bsenha\b\W{0,4}(?:(?:é|eh|e|nova|provis[oó]ria)\W{0,3})?(?=[\w@#$!-]*\d)([\w@#$!-]{3,})|\b(?:criei|gerei|fiz) (?:um |outro |seu )?(?:novo )?(?:login|acesso|usu[aá]rio)", t, re.I)
    if m_s and not (m_s.group(1) and any(m_s.group(1) in b for b in c["bots"])):
        out.append(("login_inventado", "login e senha só quem cria é o SISTEMA: não invente. Se o app dele não abre, escreva só [[TROCAR_APP]] numa linha sozinha"))
    # vários apps funcionam: quem já tem login e não está trocando de app não é mandado baixar o oficial (o socorro.py é que decide a troca)
    condicional = bool(re.search(r"\bse\b[^.!?\n]{0,60}n[aã]o (?:abrir|funcionar|carregar|entrar)", t, re.I))  # “se não abrir, baixe o Xcloud”: é o que a gente quer que ela diga
    if c.get("tem_lista") and not c.get("app_bom") and not quebrou and not condicional and (
            c["logins"] or any(socorro.reclama(f) or JA_CLIENTE.search(f) for f in c["falas"][-4:]) or not any(QUER_APP.search(f) for f in c["falas"][-6:])) and not c["app_velho"] and not c["migrando"] and c.get("socorro") != "oficial" and not c["usa_oficial"] \
            and re.search(r"\b(?:baix[ae]\w*|instal[ae]\w*)\b[^.!?\n]{0,40}(?:" + apps + ")", t, re.I) and not re.search(r"\b(?:trocar|mudar|outro|baix\w+|instal\w+|qual)\b", uso, re.I):
        out.append(("app_bom", "ele não pediu aplicativo, ou já é cliente e o app dele pode ser um dos que funcionam: não mande baixar outro. Responda o que ele disse; se for problema, peça o login (se ainda não veio); o app não abre, escreva [[TROCAR_APP]]"))
    if c.get("app_bom") and c.get("socorro") != "oficial" and (re.search(r"em manuten[cç][aã]o|n[aã]o (?:funciona|d[aá] para (?:renovar|ativar)) mais|aplicativo (?:antigo|velho)", t, re.I)
                                 or (not quebrou and not condicional and re.search(r"\b(?:baix[ae]\w*|instal[ae]\w*)\b[^.!?\n]{0,40}(?:" + apps + ")", t, re.I))) \
            and not re.search(r"\b(?:trocar|mudar|outro|baixo|baixar|qual)\b", uso, re.I):
        out.append(("app_bom", f"o app dele, {c['app_bom']}, FUNCIONA: não diga que está em manutenção nem mande baixar outro. Renove nele; se não abre para ele, escreva [[TROCAR_APP]]"))
    if c["renovados"] and lk and lk in t and not quer_pagar_txt(c):
        out.append(("cobrou", "o pagamento dele já foi usado e o acesso está ativo: não mande link de pagamento"))
    if NAO_TEM_COMP.search(" ".join(c["falas"][-4:])) and not c["comprovante"] and P.pede_comprovante(t):
        out.append(("sem_comprovante", "ele disse que NÃO consegue mandar o comprovante: não peça de novo; peça o nome completo de quem fez o PIX, o valor e a hora"))
    if c["disse_pagou"] and not c["renovados"] and not c["ag"].get("antigos") and re.search(r"precisa (?:renovar|pagar)|(?:é|e) s[oó] pagar|para voltar,? .{0,12}pagar", t, re.I) and not quer_pagar_txt(c):
        out.append(("disse_que_pagou", "ele disse que JÁ pagou: não mande pagar de novo; ajude a localizar o pagamento (comprovante, ou nome completo de quem pagou, valor e hora)"))
    if P.pagamento_inventado(c["chat"], t):
        out.append(("recebi", "não chegou pagamento nem comprovante deste cliente: não diga que recebeu" + ("" if c["disse_pagou"] else ", e ele nem falou em pagamento: responda ao que ele disse")))
    if c["ag"].get("conferindo") and re.search(r"\b(?:baix[ae]|instal[ae])\b", t, re.I):
        out.append(("conferindo", "o pagamento dele está em conferência com o responsável: não mande instalar nada agora; diga que você avisa por aqui assim que confirmar"))
    # agradeceu e está tudo certo: não se pede mais nada
    if re.match(r"^\W*(?:muito )?(?:obrigad\w*|obg|valeu|vlw|show|top|perfeito)\b", uso, re.I) and "?" not in uso and c["em_dia"] and not c["pendente"] and not c["app_velho"] and (
            P.pede_comprovante(t) or any(PEDE_LOGIN.search(f) for f in _frases(t)) or re.search(r"\b(?:baix[ae]|instal[ae])\b", t, re.I)):
        out.append(("fora_de_hora", "ele só agradeceu e está tudo certo: responda em uma frase curta, sem pedir login, comprovante nem mandar baixar nada"))
    if (RESOLVEU.search(uso) or re.match(r"^\W*(?:muito )?(?:obrigad\w*|obg|valeu|vlw|show|top|perfeito)\b", uso, re.I)) and "?" not in uso and not RECLAMA.search(RESOLVEU.sub(" ", uso)) \
            and not c["esperando_nos"] and not c["pendente"] and not c["ag"].get("comprovante") and PROMETE.search(t):
        out.append(("promessa_a_toa", "ele só agradeceu (ou disse que funcionou) e não há nada pendente: não prometa verificar nada; responda em uma frase curta"))
    # perguntou qual app e a resposta não diz
    if QUAL_APP.search(" ".join(c["falas"][-2:])) and c["of"].get("app") and c["of"]["app"].lower() not in t.lower() and not any(c["of"]["app"].lower() in b.lower() for b in c["bots"][-4:]):
        out.append(("qual_app", f"ele perguntou qual aplicativo baixar: diga {c['of']['app']}" + (f" (desenvolvedor {c['of']['desenvolvedor']})" if c["of"].get("desenvolvedor") else "")))
    # quem já pagou não é cobrado
    if (c["pendente"] or c["ag"].get("comprovante")) and not c["ag"].get("antigos") and (VENCEU.search(t) or re.search(r"(?:é|e) s[oó] pagar|precisa (?:pagar|renovar)|link (?:para|de) paga", t, re.I)):
        out.append(("ja_pagou", "ele JÁ pagou (o pagamento está com a gente" + (", em conferência com o responsável" if c["ag"].get("conferindo") else "") + "): não cobre nem diga que venceu"))
    # o mesmo passo técnico de novo
    if re.search(r"j[aá] fiz|fiz isso|tentei|continua|n[aã]o mudou|n[aã]o adiantou|mesma coisa", uso, re.I) and any(re.search(rx, t, re.I) and _ja_dito(c, rx) for rx, _f in PASSOS):
        out.append(("passo_repetido", "ele já fez esse passo e não resolveu: vá para o PRÓXIMO que ainda não foi feito (ou chame o Paulo)"))
    # perguntou a validade e a resposta não diz
    if VALIDADE.search(" ".join(c["falas"][-2:])) and c["logins"] and not re.search(r"\d{1,2}/\d{1,2}|\[\[CONSULTAR", str(resposta)):
        x = next(iter(c["em_dia"] or c["logins"].values()))
        out.append(("validade", f"ele perguntou até quando vale: responda com a data ({x['login']}: {x['venc']})"))
    # login que ele já mandou
    if c["logins"] and not c["pedi_antigo"] and not c["app_velho"] and not (c["migrando"] and not c["login_do_novo"] and not c["renovados"]) and not re.search(r"n[aã]o (?:[eé]|eh) (?:o |esse |este )?(?:meu|login)|errad|outro login", uso, re.I):
        if any(PEDE_LOGIN.search(f) and not LOGIN_OUTRO.search(f) for f in _frases(t)):
            lg = next(iter(c["logins"].values()))
            out.append(("login", f"ele JÁ mandou o login ({lg['login']}, conferido no painel, vence {lg['venc']}): não peça de novo; use este e dê o próximo passo"))
    # cobrar quem está em dia e não falou em pagar
    quer_pagar = re.search(r"\blink\b|pag(?:ar|o\b|uei|amento)|renov|assin|mensalidade|\bpix\b|quanto|valor|pre[cç]o|plano|tela", " ".join(c["falas"][-5:]), re.I)
    if ((lk and lk in t) or P.pede_comprovante(t)) and c["em_dia"] and not quer_pagar and not c["disse_pagou"]:
        out.append(("cobrou", f"o acesso dele está em dia (até {c['em_dia'][0]['venc']}) e ele não falou em pagar: não mande link de pagamento; resolva o que ele pediu"))
    # app antigo parado: só o app oficial resolve
    if c["app_velho"] and c["of"].get("app") and not c["renovados"] and not re.search(re.escape(c["of"]["app"]) + r"|\bLIBERAR|estorn|cancel", t, re.I) and (
            RECLAMA.search(" ".join(c["falas"][-3:])) or VAZIA.search(t)) and not any(re.search(rf"baix[^.\n]{{0,60}}{re.escape(c['of']['app'])}", b, re.I) for b in c["bots"][-4:]):
        out.append(("app", f"o app antigo dele NÃO funciona mais: mande baixar o {c['of']['app']} e mandar o login que aparece nele. Não adianta reiniciar nem verificar servidor"))
    # conversa fiada com o cliente esperando
    if VAZIA.search(t) and not CONCRETO.search(VAZIA.sub(" ", t)) and _assunto_aberto(c) and not AGRADECE.match(uso):
        out.append(("vazia", "a resposta não resolve nada e ele está esperando. Leia a conversa: diga o PRÓXIMO PASSO concreto (o que falta, o que fazer, o que vai acontecer)"))
    return out


# ------------------------------------------------------------------ 2) a segunda opinião
_TIPOS = {"fato_errado", "ja_respondido", "contradiz", "sem_sentido", "ignorou_pergunta", "promessa_vazia"}
_PEDIDO = """Você CONFERE uma resposta de atendimento de IPTV no WhatsApp antes de ela ir para o cliente. NÃO reescreva. Aponte só erro CLARO e GRAVE:
- fato_errado: afirma algo que os FATOS desmentem;
- ja_respondido: pede algo que o cliente já mandou ou já respondeu na conversa;
- contradiz: contradiz o que nós mesmos dissemos nas últimas mensagens;
- sem_sentido: frase que não faz sentido para o cliente nesta conversa (texto interno, papéis trocados, assunto de outra pessoa);
- ignorou_pergunta: o cliente fez uma pergunta direta e a resposta não a responde;
- promessa_vazia: só promete ver depois quando os FATOS já permitem responder agora.
Estilo, tom, tamanho, emoji e “poderia ser melhor” NÃO são erro. Na dúvida, está ok. “Eu já ativo” está certo (o sistema ativa em nome dela). Marcas [[…]] são comandos do sistema: ignore.
Responda SÓ JSON: {"ok": true} ou {"ok": false, "tipo": "...", "trecho": "copiado da RESPOSTA", "por_que": "1 linha"}"""


def _fatos_txt(c):
    import nomes
    import pagamentos as P
    p = [f"tabela oficial de planos: {P.tabela_txt()}"]
    if nomes.lista():
        p.append(f"quem atende é “a nossa equipe”; {' / '.join(nomes.lista())} não faz mais o atendimento")
    for k, x in c["logins"].items():
        p.append(f"login {x['login']}: {'RENOVADO agora, em dia' if k in c['renovados'] else 'em dia' if x in c['em_dia'] else 'vencido'} (vence {x['venc'] or '?'})")
    p.append("comprovante: " + ("JÁ recebido" if c["comprovante"] else "nenhum recebido"))
    if c["ag"].get("conferindo"):
        p.append("o comprovante está com o responsável para conferir")
    if c["pedi_antigo"]:
        p.append("troca de app: falta o login do app ANTIGO")
    elif c["app_velho"]:
        p.append(f"usa o app antigo, que parou: precisa instalar o {c['of'].get('app')}")
    if c["fase_estorno"]:
        p.append("pediu estorno" + (" e já está registrado com o responsável" if c["fase_estorno"] >= 2 else ""))
    if c.get("app_bom"):
        p.append(f"usa o app {c['app_bom']}, que FUNCIONA (não mandar trocar)")
    import socorro
    if socorro.direto() and c.get("socorro") != "novo" and not (c["usa_oficial"] or c["login_do_novo"]) and any(socorro.reclama(f) == "forte" for f in c["falas"][-3:]):
        p.append(f"o app dele não abre: o certo é mandar baixar o {c['of'].get('app')} (não é erro mandar trocar)")
    p.append("o aplicativo só existe para Android (não tem para iPhone)")
    if c.get("socorro") == "novo":
        p.append("ganhou um login novo, no lugar do que não abria: falta ele dizer se funcionou")
    elif c.get("socorro") == "oficial":
        p.append(f"o app dele não funciona para ele: falta instalar o {c['of'].get('app')} e mandar o login de lá")
    p.append(f"app oficial: {c['of'].get('app')}; link de pagamento: {c['of'].get('link_pagamento')}")
    return "; ".join(p)


def opiniao(at, c, resposta, tempo=9):
    """Uma IA rápida relê a resposta. Devolve [(código, explicação)] ou [] (sem opinião em `tempo` segundos: segue sem ela)."""
    t = _MARCAS.sub(" ", str(resposta or "")).strip()
    if len(t) < 25 or not at.C.recurso("revisor"):
        return []
    conv = "\n".join(("CLIENTE: " if m.get("p") == "cliente" else "NÓS: ") + re.sub(r"\s+", " ", str(m.get("x", "")))[:260] for m in P_hist(c["chat"])[-9:])
    try:
        r = at._chamar_modelo(_PEDIDO, [{"role": "user", "content": f"FATOS (verdade): {_fatos_txt(c)}\n\nCONVERSA:\n{conv}\n\nRESPOSTA A CONFERIR:\n{t[:1200]}"}],
                              max_tokens=220, tempo=tempo, perfil="revisor", _volta=1)
        m = re.search(r"\{.*\}", str(r or ""), re.S)
        j = json.loads(m.group(0)) if m else {}
    except Exception as x:  # noqa: BLE001
        print("revisor: sem segunda opinião:", type(x).__name__, flush=True)
        return []
    norm = lambda s: re.sub(r"\W+", " ", str(s or "").lower()).strip()  # noqa: E731
    if j.get("ok") is not False or j.get("tipo") not in _TIPOS or len(norm(j.get("trecho"))) < 6 or norm(j["trecho"])[:60] not in norm(t):
        return []  # sem prova na própria resposta, não vale
    return [("opiniao", f"{str(j.get('por_que') or j['tipo'])[:220]} (no trecho “{str(j['trecho'])[:120]}”)")]


# ------------------------------------------------------------------ 3) o próximo passo, sem IA
def _ja_dito(c, rx):
    return any(re.search(rx, b, re.I) for b in c["bots"])


def proximo_passo(c, sou_paulo=False):
    """O próximo passo certo pelo que o sistema sabe, ou "" (não sabe: quem chamou decide). Devolve (texto, chamar o Paulo?)."""
    import pagamentos as P
    of, ag, uso = c["of"], c["ag"], c["texto"]
    app = (f"*{of['app']}*" + (f" (do desenvolvedor *{of['desenvolvedor']}*)" if of.get("desenvolvedor") else "")) if of.get("app") else ""
    lk = of.get("link_pagamento") or ""
    principal = next(iter(c["em_dia"]), None) or next(iter(c["logins"].values()), None)
    oi = f"{c['nome']}, " if c["nome"] else ""
    cap = lambda s: s[:1].upper() + s[1:]  # noqa: E731
    if RESOLVEU.search(uso) and not RECLAMA.search(RESOLVEU.sub(" ", uso)):
        return "Que bom que deu certo! 🙌 Qualquer coisa, é só me chamar por aqui.", False
    if AGRADECE.match(uso) and not c["pendente"] and not (c["ag"].get("comprovante") and not c["logins"]):
        if c["esperando_nos"]:  # “ok, fico no aguardo”: a promessa continua valendo (e quem cobra o retorno continua contando o tempo)
            return cap(("por nada! 😊 " if _OBRIGADO.search(uso) else "combinado 👍 ") + "Assim que eu tiver a resposta, te aviso por aqui."), False
        if _OBRIGADO.search(uso):
            return "Por nada! 😊 Qualquer coisa, é só me chamar por aqui.", False
        if not re.match(r"^\W*(?:oi|ol[aá]|bom dia|boa )", uso, re.I):
            return "Combinado 👍 Qualquer coisa, é só me chamar por aqui.", False
    if c["fase_estorno"] >= 2:
        return _outra(c, cap(f"{oi}o seu pedido de estorno já está registrado com o responsável, que é quem faz a devolução. Assim que ele responder, eu te aviso por aqui. Você não precisa mandar mais nada."),
                      "Está anotado e com prioridade: quem devolve é o responsável, e eu te aviso por aqui no momento em que ele me responder 🙏"), False
    if ag.get("conferindo"):
        return _outra(c, cap(f"{oi}o seu comprovante já está comigo e com o responsável para a conferência final. Não precisa mandar de novo: assim que ele confirmar, eu te aviso por aqui."),
                      "Ainda está em conferência com o responsável 🙏 Já pedi prioridade; assim que ele liberar, o seu acesso é ativado e eu te aviso na hora.",
                      "Sem resposta dele ainda, mas o seu caso está na frente. Você não precisa fazer nada: eu volto aqui com a confirmação."), False
    if c["pedi_antigo"]:
        return P.fala_da_trava(c["chat"], sou_paulo), False
    if ag.get("antigos") and not c["renovados"]:
        return _outra(c, f"O comprovante que eu tenho aqui é de *{ag.get('antigo_data') or 'outra data'}*, então ele não vale para renovar agora. Para ativar, é só pagar pelo link {lk} e me "
                      "mandar o comprovante novo, que eu renovo na hora.",
                      f"Para o seu acesso voltar, falta um pagamento novo: {lk} 👍 Assim que pagar, me manda o comprovante que sai na hora. Se já pagou agora há pouco, no app do banco: "
                      "Extrato → o PIX de hoje → Compartilhar comprovante."), False
    if c["fase_estorno"] == 1 and not principal:
        return "Entendo, e sinto muito por isso 🙏 Quero resolver agora: me passa só o *login* que aparece no aplicativo (pode ser um print da tela).", False
    if (c["pendente"] or ag.get("comprovante")) and not (principal and not c["app_velho"]):
        return ((f"Seu pagamento já está aqui comigo ✅ Agora baixe o {app}, abra e me manda o *login* que aparece nele, que eu ativo na hora." if c["app_velho"] and app else
                 "Seu pagamento já está aqui comigo ✅ Falta só o *login* que aparece no aplicativo (pode ser um print da tela), que eu ativo na hora.")), False
    if not c["app_velho"] and (VALIDADE.search(" ".join(c["falas"][-2:])) or re.search(r"j[aá] (?:foi|posso|liber|est[aá])", uso, re.I)) and principal:
        if principal in c["em_dia"] and (principal["venc"]):
            venc = principal["venc"]
            try:  # a data de agora no painel (o cache de 90 s pode ser de antes da renovação)
                import painel_api
                venc = str(painel_api.consultar(principal["login"]).get("vencimento") or venc)[:10]
            except Exception:  # noqa: BLE001
                pass
            return f"O seu acesso *{principal['login']}* está ativo até *{venc}* ✅ Pode usar normalmente.", False
        if not c["disse_pagou"]:
            return f"O seu acesso *{principal['login']}* venceu em *{principal['venc']}*. Para renovar, é só pagar pelo link {lk} e me mandar o comprovante, que eu ativo na hora.", False
    if c["app_velho"] and app and not c["renovados"]:
        if _ja_dito(c, rf"baix[^.\n]{{0,60}}{re.escape(of['app'])}") and len([b for b in c["bots"][-4:] if re.search(rf"baix[^.\n]{{0,60}}{re.escape(of['app'])}", b, re.I)]) >= 2:
            return cap(f"{oi}vou chamar o Paulo, da nossa equipe, para te ajudar a instalar passo a passo, por aqui mesmo 🙏"), True
        return (f"O aplicativo que você usa não funciona mais, por isso não abre. Baixe o {app} na Play Store, abra e me manda o *login* (número) que aparece nele: "
                "eu passo os dias que você ainda tem, sem cobrar nada."), False
    if c["disse_pagou"] and not c["renovados"] and not c["comprovante"] and not (principal and principal in c["em_dia"]):
        if not principal:
            return "Me manda o *comprovante* do PIX (print ou PDF) e o *login* que aparece no aplicativo, que eu ativo na hora 👍", False
        vezes = sum(1 for b in c["bots"] if re.search(r"nome completo", b, re.I))
        deu_nome = any(re.search(r"(?:[A-ZÀ-Ý][a-zà-ÿ]{2,}\s+){1,}[A-ZÀ-Ý][a-zà-ÿ]{2,}|nome d[eao]|quem pagou foi", f) for f in c["falas"][-6:])
        if vezes == 1 and not deu_nome:
            return "Para eu achar o pagamento falta só isto: o *nome completo* de quem fez o PIX (do jeito que aparece no banco) e a *hora*. Com isso eu ativo na hora 👍", False
        if vezes:
            t_p = cap(f"{oi}ainda não localizei esse pagamento. Vou chamar o Paulo, da nossa equipe, para verificar com você por aqui mesmo 🙏")
            if not c["esperando_nos"]:
                return t_p, True
            return _outra(c, t_p, "O pagamento ainda não apareceu para mim. O responsável já está procurando no banco e eu te aviso por aqui assim que ele achar 🙏",
                          "Seguimos procurando o seu pagamento. Se conseguir o comprovante no app do banco (Extrato → o PIX → Compartilhar), me manda que eu ativo na hora."), False
        return P._texto("pag_pedir_dados_pix", None, "", login=principal["login"]), False
    if (re.search(r"o que (?:eu )?(?:fa[cç]o|devo fazer)|e agora|como (?:eu )?(?:fa[cç]o|uso|assisto)|n[aã]o entendi|me explica", uso, re.I) or (c["renovados"] and COBRANDO.search(uso))) and principal and principal in c["em_dia"] and (
            c["renovados"] or not RECLAMA.search(" ".join(c["falas"][-4:]))):
        return (f"Está tudo pronto do nosso lado ✅ O acesso *{principal['login']}* está ativo até *{principal['venc']}*. É só fechar o aplicativo, abrir de novo e assistir. "
                + ("Se não abrir, me diz o que aparece na tela." if c["usa_oficial"] or c["login_do_novo"] or not app else
                   f"Se não abrir, não precisa insistir nele: baixe o {app} na Play Store (só Android) e me manda o *login* que aparece, que eu passo os seus dias para lá.")), False
    import nomes
    if nomes.pergunta(uso):
        fala_n = nomes.fala()
        if not any(re.search(r"n[aã]o (?:faz mais o|est[aá] mais no) atendimento", b, re.I) for b in c["bots"][-6:]):
            return cap(fala_n), False
        return cap(f"{oi}claro! Vou chamar o Paulo, da nossa equipe, para falar com você por aqui mesmo 🙏"), True
    if PEDE_GENTE.search(uso):
        return cap(f"{oi}claro! Vou chamar o Paulo, da nossa equipe, para falar com você por aqui mesmo 🙏"), True
    if PERGUNTA_PRECO.search(uso) and P.planos_detalhe():
        return (P.tabela_lista() + (f"\nPara pagar, é por este link: {lk} . Depois me manda o *comprovante*" +
                ("" if c["logins"] else " e o *login*") + ", que eu ativo na hora 👍" if lk else "")), False
    if re.search(r"\blink\b|pagar|renovar|mensalidade|chave pix|quanto (?:custa|[eé])|pre[cç]o|valor", uso, re.I) and lk:
        novo = not c["logins"] and re.search(r"assin|baix|\bapp|aplicativo", " ".join(c["falas"]), re.I)
        return ((f"Para começar: baixe o {app} na Play Store e abra. Ele mostra um *login* sozinho. " if novo and app else "") +
                f"O link para pagar é {lk} 👍 Depois me manda o *comprovante*" + ("" if c["logins"] else " e o *login*") + ", que eu ativo na hora."), False
    if re.search(r"assin|qual (?:app|aplicativo)|que (?:app|aplicativo)", uso, re.I) and app:
        return f"O aplicativo é o {app}: baixe na Play Store e abra, ele mostra um *login* sozinho. Para pagar: {lk} . Depois me manda o comprovante e o login, que eu ativo na hora.", False
    if RECLAMA.search(" ".join(c["falas"][-4:])):
        import socorro
        if app and socorro.direto() and not (c["usa_oficial"] or c["login_do_novo"]) and any(socorro.reclama(f) == "forte" for f in c["falas"][-4:]):
            if len([b for b in c["bots"][-6:] if re.search(rf"baix[^.\n]{{0,60}}{re.escape(of['app'])}", b, re.I)]) >= 2:
                return cap(f"{oi}vou chamar o Paulo, da nossa equipe, para te ajudar a instalar passo a passo, por aqui mesmo 🙏"), True
            return (f"Esse aplicativo não está funcionando para você, então não vamos insistir nele 👍 Baixe o {app} na Play Store (só Android), abra e me manda o *login* que aparece nele: "
                    "eu passo os dias que você ainda tem, sem cobrar nada."), False
        for rx, fala in PASSOS:
            if not _ja_dito(c, rx) and not any(re.search(rx, f, re.I) for f in c["falas"]):
                return fala, False
        return cap(f"{oi}já tentamos o principal. Vou chamar o Paulo, da nossa equipe, para ver o seu acesso com você por aqui mesmo 🙏"), True
    return "", False


def _outra(c, *ops):
    """A primeira destas falas que ainda não foi dita nesta conversa (repetir a mesma mensagem parece robô travado); todas ditas → uma neutra."""
    import difflib
    n = lambda s: re.sub(r"\W+", " ", str(s).lower()).strip()  # noqa: E731
    ditas = [n(b) for b in c["bots"]]
    return next((o for o in ops if not any(n(o)[-90:] in b or difflib.SequenceMatcher(None, n(o), b).ratio() > .8 for b in ditas)), None) or neutro(c)


def neutro(c):
    """Quando nada do que a IA escreveu serve e o sistema também não sabe o próximo passo: honesto, curto e diferente do que já foi dito."""
    import difflib
    ops = ["Já estou vendo o seu caso e te respondo por aqui 🙏", "O seu caso continua comigo. Assim que eu tiver a resposta, te aviso por aqui 🙏",
           "Só mais um pouquinho: estou acompanhando e volto com a resposta por aqui 🙏"]
    return next((o for o in ops if not any(difflib.SequenceMatcher(None, o.lower(), b.lower()).ratio() > .6 for b in c["bots"][-6:])), ops[1])


def podar(c, resposta):
    """Tira da resposta só as frases com erro provado (última barreira). Devolve o texto (pode ficar vazio)."""
    marcas = re.findall(r"\[\[[A-ZÇÃ]+[^\]]*\]\]", str(resposta or ""))
    boas = [f for f in _frases(_MARCAS.sub(" ", str(resposta or ""))) if not [p for p in problemas(c, f) if p[0] not in ("vazia", "app")]]
    texto = " ".join(boas).strip()
    if len(re.sub(r"\W", "", texto)) < 14:  # sobrou só “Opa!”
        texto = ""
    return (texto + (("\n" + " ".join(marcas)) if marcas else "")).strip()
