"""🔞 Conteúdo adulto: a Juliana libera (ou tira) direto, pela API do painel (add_adult / remove_adult).

O cliente pede → confirma UMA vez que é o titular e tem 18 anos ou mais → liberado na hora, só no login dele. Sem IA no caminho: a resposta diz
exatamente o que a API respondeu. Qualquer erro que não seja “já estava assim” ou “login não encontrado” nunca vira “liberei”.
"""
import difflib
import json
import re
import time

_AD = r"adult[oa]s?"
PEDE = re.compile(r"\b" + _AD + r"\b|\bconte[uú]do adulto|\bporn\w*|\bxxx\b|\bsexy ?hot\b|\bplayboy\b|(?<![\d/])\+ ?18\b|\b18 ?\+(?!\d)|\ber[oó]tic\w*|\bputaria\b|\bsacanagem\b|"
                  r"\b(?:canai?s?|filmes?) (?:de sexo|hot|proibid\w+)\b", re.I)
NAO_E_PEDIDO = re.compile(r"\b(?:sou|somos|eu sou|j[aá] sou) (?:um |uma )?adult|\d+ adult|senha|\bpin\b|c[oó]digo|desbloque\w* (?:a|o) (?:senha|pin)", re.I)
LIBERAR = re.compile(r"\b(?:liber\w*|desbloque\w*|ativ[ae]\w*|habilit\w*|coloc\w*|inclu\w*|adicion\w*|acrescent\w*|bot[ae]r?)\b", re.I)
TIRAR_TALVEZ = re.compile(r"\b(?:bloque(?!ad)\w*|desativ(?!ad)\w*|exclu\w*|apag\w*|escond\w*)\b", re.I)  # (“estão bloqueados, libera aí” é liberar)
TIRAR = re.compile(r"\b(?:tir[ae]\w*|remov\w*|retir\w*)\b|(?:^\W*|(?<!n[aã]o )\b(?:quero|deix\w*|prefiro|pode ser|lista|plano) )sem (?:os |o |a )?(?:canai?s? |conte[uú]do |filmes? )?" + _AD + r"\b|"
                   r"\bn[aã]o quero (?!pagar|perder)(?:mais )?(?:\w+ ){0,3}" + _AD + r"\b", re.I)
MAIOR = re.compile(r"\bmaior(?:es)? de (?:idade|18|dezoito)|\bsou maior\b|\bsou adult|\b(?:tenho|idade[: ]+)\s*(?:de\s*)?(1[89]|[2-9]\d)\s*(?:anos?)?\b", re.I)
# o PRÓPRIO cliente é menor (“meu filho é menor de idade” e “tenho 10 anos de cliente” não contam)
MENOR = re.compile(r"\b(?:eu |ainda )?sou (?:de )?menor\b|^\W*(?:(?:eu )?sou )?(?:de )?menor(?: de (?:idade|18|dezoito))?\W*$|"
                   r"\b(?:tenho|idade[: ]+)\s*(?:s[oó] |apenas )?(?:[5-9]|1[0-7])\s*anos?\b(?! (?:de|com|como|que|usando|pagando))|\bn[aã]o tenho (?:18|dezoito)\b", re.I)
_CORTESIA = re.compile(r"^\W*(?:(?:oi+|ol[aá]|opa|bom dia|boa (?:tarde|noite)|tudo (?:bem|bom)|por (?:gentileza|favor)|desculp\w*(?: incomodar| a demora)?|ent[aã]o|ah+)\b\W*)+", re.I)
_SIM = re.compile(r"^\W*(?:sim+|s|isso(?: mesmo)?|confirmo|confirmado|sou(?: sim)?|tenho(?: sim)?|claro|com certeza|positivo|correto|exato|ok|okay|uhum|aham|pode(?: sim| liberar)?|"
                  r"[eé] isso|sou eu|eu mesm[oa]|👍)\b", re.I)
_NAO = re.compile(r"^\W*(?:n[aã]o|nn|nao)\b", re.I)


def _estado(e):
    d = e.setdefault("adulto", {})
    for k in [k for k, v in d.items() if v.get("t", 0) < time.time() - 200 * 86400]:
        d.pop(k)
    return d


def _arruma(m):
    """“adulots”, “audltos”, “adltos” → “adultos” (digitado na pressa)."""
    p = m.group(0)
    return p if re.match(r"adult[oa]s?$", p, re.I) or difflib.SequenceMatcher(None, p.lower(), "adultos").ratio() < .8 else "adultos"


def _disse_sim(t):
    """“sim”, “sou sim”, “por gentileza, sim”…"""
    t = _CORTESIA.sub("", t)
    return bool(_SIM.match(t)) and not _NAO.match(t)


def _limpo(texto):
    import pagamentos
    t = _limpo_midia(texto, pagamentos)
    t = re.sub(r"\b(?:ad|aud|aul)[a-z]{3,6}\b", _arruma, t, flags=re.I)
    # “conteúdo aulto”: depois de canais/filmes/conteúdo, a palavra pode vir ainda mais torta
    return re.sub(r"\b(canai?s?|filmes?|conte[uú]dos?)( +)([a-z]{4,8})\b", lambda m: m.group(1) + m.group(2) + _arruma(re.match(r".+", m.group(3))), t, flags=re.I)


def _limpo_midia(texto, pagamentos):
    return re.sub(r"\[ÁUDIO DO CLIENTE:\s*([^\]]*)\]", r" \1 ", re.sub(pagamentos._MIDIA, " ", texto or "")).strip()


def confirmado(at, e, chat):
    """O cliente já confirmou ter 18 anos ou mais nesta conversa? (nunca vale a palavra da IA)"""
    if _estado(e).get(chat, {}).get("maior"):
        return True
    perguntei = False
    for m in at._historico(chat)[-16:]:
        x = str(m.get("x", ""))
        if m.get("p") == "bot":
            perguntei = bool(re.search(r"18 anos|maior de (?:idade|18)", x, re.I))
        elif m.get("p") == "cliente":
            if MENOR.search(x):
                return False
            if MAIOR.search(x) or (perguntei and _disse_sim(x)):
                return True
    return False


def _disse_que_e_menor(at, chat):
    return any(m.get("p") == "cliente" and MENOR.search(_limpo(str(m.get("x", "")))) for m in at._historico(chat)[-60:])


def _citado(texto):
    """O login escrito nesta mensagem (ou lido no print), sem confundir com a idade."""
    import pagamentos as P
    return next((x for x in P._candidatos_login(P._sem_midia(texto)) if re.search(r"\d", x) and not re.fullmatch(r"\+?18\+?|1[89]|[2-9]\d", x)), "")


def _login(at, e, chat, novo, texto=""):
    """O login desta conversa. Outro login só vale se for do próprio cliente (apareceu num print dele ou foi renovado para ele)."""
    import pagamentos as P
    sabido = P._login_final((e.get("logins") or {}).get(chat) or "") if (e.get("logins") or {}).get(chat) else ""
    if not novo or (sabido and novo.lower() == sabido.lower()):
        return sabido, ""
    if not sabido:
        return novo, ""
    meus = {str(x).lower() for m in at._historico(chat) if m.get("p") == "cliente" for x in P.LOGIN_TELA.findall(str(m.get("x", "")))}
    meus |= {str(x).lower() for x in P.LOGIN_TELA.findall(texto or "")}
    rec = P._renovacao_recente(chat, 60 * 24) or {}
    if novo.lower() in meus or novo.lower() == str(rec.get("login") or "").lower() or P._login_final(novo).lower() == sabido.lower():
        return P._login_final(novo), ""
    return "", sabido


def _para_menor(e, chat, novo):
    """Não libera. Se insistir, a resposta muda (mandar a mesma frase de novo parece robô), mas continua não."""
    import atend_config as C
    novo["nao"] = novo.get("nao", 0) + 1
    _estado(e)[chat] = novo
    return C.msg("adulto_menor" if novo["nao"] % 2 else "adulto_menor_de_novo")


def aplicar(login, incluir=True, chat="", quem="Juliana"):
    """Chama a API e registra (💬 painel → banco → alterações automáticas, com ⟲ desfazer). Sobe ErroPainel se não deu."""
    import painel_api
    r = painel_api.adulto(login, incluir)
    if r["mudou"]:
        try:
            import xtream
            reg = {"t": time.time(), "id": xtream.secrets_token(), "login": r["login"], "via": "api", "acao": "incluir" if incluir else "remover",
                   "antes": "", "depois": "", "chat": chat, "quem": quem}
            with open(xtream.ALTERACOES, "a", encoding="utf-8") as f:
                f.write(json.dumps(reg, ensure_ascii=False) + "\n")
        except Exception as x:  # noqa: BLE001
            print("adulto: registro:", type(x).__name__, flush=True)
        try:
            import resumo_atend
            resumo_atend.registrar(f"🔞 conteúdo adulto {'liberado no' if incluir else 'retirado do'} login {r['login']} ({quem})", "ok")
        except Exception:  # noqa: BLE001
            pass
    return r


def ligado():
    try:
        import xtream
        return bool(xtream.config().get("adulto_auto", True))
    except Exception:  # noqa: BLE001
        return True


def executar(at, e, chat, nome, login, incluir):
    """Faz e devolve o que dizer ao cliente."""
    import atend_config as C
    import painel_api
    d = _estado(e).setdefault(chat, {"t": time.time()})
    try:
        if not ligado():
            raise painel_api.ErroPainel("a liberação automática está desligada no painel (📡 Xtream UI → Conteúdo adulto)")
        r = aplicar(login, incluir, chat)
    except painel_api.ErroPainel as x:
        if x.nao_encontrado:
            d.update(t=time.time(), fase="login", incluir=incluir)
            return C.msg("adulto_login_errado", login=login)
        d.update(t=time.time(), fase="")
        at._dificuldade(e, chat, nome, f"[[DIFICULDADE: {'liberar' if incluir else 'tirar'} o conteúdo adulto do login {login} falhou: {str(x)[:140]}]]")
        return C.msg("adulto_erro", login=login)
    d.update(t=time.time(), fase="")
    e.setdefault("logins", {})[chat] = r["login"]
    at._evento(e, chat, f"🔞 conteúdo adulto {'liberado' if incluir else 'retirado'}{'' if r['mudou'] else ' (já estava assim)'} ({r['login']})")
    return C.msg(("adulto_ok" if r["mudou"] else "adulto_ja") if incluir else "adulto_tirado", login=r["login"])


def atender(at, e, chat, nome, texto):
    """Responde ao pedido de conteúdo adulto (e ao “sim” / ao login que vem depois). None = não é com a gente."""
    import atend_config as C
    import pagamentos as P
    t = _limpo(texto)
    d = dict(_estado(e).get(chat) or {})
    aberto = d.get("fase") if d.get("t", 0) > time.time() - 24 * 3600 else ""
    pede = bool(PEDE.search(t)) and not NAO_E_PEDIDO.search(t)
    if (not pede and not aberto) or P._ler_comprovante(texto):  # com comprovante junto, primeiro o pagamento
        return None
    novo = {"t": time.time(), "fase": "", "maior": d.get("maior") or 0, "menor": d.get("menor") or 0, "alvo": d.get("alvo") if aberto else "", "nao": d.get("nao") or 0}
    dito = _citado(texto)
    if dito:
        novo["alvo"] = dito
    if pede:
        incluir = not (TIRAR.search(t) or (TIRAR_TALVEZ.search(t) and not LIBERAR.search(t)))
    else:
        incluir = d.get("incluir", True)
    if incluir and (MENOR.search(t) or novo["menor"] or _disse_que_e_menor(at, chat)):  # disse que é menor: um “sim” depois não libera (só você, pelo painel)
        novo.update(maior=0, menor=novo["menor"] or time.time())
        if pede or aberto:
            return _para_menor(e, chat, novo)
        _estado(e)[chat] = novo
        return None
    if aberto == "nele" and not pede and not dito and not _disse_sim(t):
        return None  # perguntei se faço no acesso dele e ele falou de outra coisa
    if MAIOR.search(t) or (aberto == "idade" and _disse_sim(t)):
        novo["maior"] = time.time()
    elif aberto == "idade" and not pede:
        if _NAO.match(_CORTESIA.sub("", t)):
            return _para_menor(e, chat, dict(novo, maior=0))
        return None  # mudou de assunto: a IA responde (a pergunta continua valendo por 24 h)
    if incluir and not novo["maior"] and not confirmado(at, e, chat):
        _estado(e)[chat] = dict(novo, fase="idade", incluir=True)
        return C.msg("adulto_idade")
    login, de_outro = _login(at, e, chat, novo["alvo"], texto)
    novo["alvo"] = ""
    if de_outro:
        _estado(e)[chat] = dict(novo, fase="nele", incluir=incluir)
        at._evento(e, chat, "🔞 pedido de conteúdo adulto em outro login recusado")
        return (f"O acesso que tenho aqui como seu é o *{de_outro}*. Quer que eu faça nele? 🙂 Se o outro também é seu, me manda um print do aplicativo com o login "
                "aparecendo que eu faço nele também.")
    if not login:
        if aberto == "login" and not pede:
            return None
        _estado(e)[chat] = dict(novo, fase="login", incluir=incluir)
        return C.msg("adulto_pedir_login")
    _estado(e)[chat] = dict(novo, incluir=incluir)
    return executar(at, e, chat, nome, login, incluir)
