"""📲 De qual app é este print, e ele pode ser ativado?

Os apps ficam em 🧠 Cérebro → 📱 Aplicativos: ⭐ oficial (o que se indica: Xcloud), aceito (funciona: renova normalmente) e 🚫 não indicar (em
manutenção: nada é ativado nele). App que não está na lista também não é ativado. (O dono, 27/12/2026: “está sendo ativado o app que não
funciona”; 28/12/2026: “finalizei a manutenção, volta a renovar” + a lista com nome e logo.)
  guia()      o que a IA que lê a imagem precisa saber
  conferir()  a palavra final: o NOME escrito na imagem vale mais que a impressão da IA; sem nome, compara com as logos e depois com os prints do dono
  errado()    este login é de um app que não funciona?
  resposta()  o que dizer ao cliente que mandou o print do app errado
Na leitura: “APP_NA_TELA: certo” (oficial) · “certo (Playsim)” (aceito) · “certo (pela tela)” · “outro (nome)” · “nao_sei”.
"""
import re
import time

MARCA = "app_na_tela: outro"  # (minúsculas: entra na lista dos “apps antigos” do fluxo de pagamento)
LINHA = re.compile(r"(?im)^\W*APP_NA_TELA\W*:\s*(.*)$")
OUTRO = re.compile(r"APP_NA_TELA:\s*outro(?:\s*\(([^)\n]{0,40})\))?", re.I)
CERTO = re.compile(r"APP_NA_TELA:\s*certo(?:\s*\(([^)\n]{0,40})\))?", re.I)
_LOGIN = re.compile(r"LOGIN_NA_TELA:\s*[*`]*([^\s|\]*`]{3,40})")
_XCLOUD = r"x[\s\-_]{0,2}cloud|\bcloud\s?tv\b"
_COMUNS = (r"\buni\s?tv\b|\bbtv\b|\bhtv\s?\d|smarters|\bxc\s?iptv\b|\bibo\s?(?:player|pro)|duplecast|\bredplay\b|my\s?family\s?cinema|"
           r"tivimate|\bvu\s?player\b|lazer\s?play|\bwarez\b|\bss\s?iptv\b|ott\s?navigator|\bmegga\b|\bblessed\b|\bwow\s?tv\b|\bvizzion\b")
# palavras que qualquer app de TV tem no menu: um nome feito só delas (“TV ao vivo”, “Futebol Hoje”) não prova nada por estar escrito na tela
_GENERICAS = set("tv ao vivo canais canal do da de brasil futebol hoje aberta online streaming filmes series jogos play player app aplicativo tempo real e".split())


# ------------------------------------------------------------------ a lista do dono
def _sa(t):
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFD", str(t or "").lower()) if not unicodedata.combining(c))


def _rx(nome):
    """“MegaTV” acha “Mega TV” e “MEGATV”; não acha “OmegaTV”."""
    partes = re.findall(r"[a-z0-9]+", _sa(re.sub(r"(?<=[a-z])(?=[A-Z])", " ", str(nome or ""))))
    return r"(?<![a-z0-9])" + r"[\s\-_:]{0,3}".join(partes) + r"(?![a-z0-9])" if partes else r"(?!x)x"


def lista():
    """[{id, nome, status, titulo, rx, rx_titulo, fraco}] de 🧠 Cérebro → 📱 Aplicativos."""
    import cerebro_atend
    r = []
    for a in cerebro_atend.apps().values():
        nome = str(a.get("nome") or "").strip()
        if len(nome) < 3:
            continue
        titulo = str(a.get("titulo") or "").strip()
        pal = re.findall(r"[a-z0-9]+", _sa(re.sub(r"(?<=[a-z])(?=[A-Z])", " ", nome)))
        curto = nome.split()
        while len(curto) > 1 and _sa(curto[-1]) in _GENERICAS:  # “FunPlay Canais” também é “FunPlay”; “Xciptv Play” também é “XCIPTV”
            curto.pop()
        curto = " ".join(curto)
        r.append({"id": a.get("id"), "nome": nome, "status": a.get("status") or "aceito", "titulo": titulo, "rx": _rx(curto if len(curto) >= 5 else nome), "rx_titulo": _rx(titulo) if titulo else "",
                  "fraco": all(p in _GENERICAS for p in pal) and not re.search(r"[a-z][A-Z]", nome)})
    return r


def aceitos():
    """Os apps que funcionam além do oficial."""
    return [a for a in lista() if a["status"] == "aceito"]


def tem_lista():
    return bool(aceitos())


def achar(nome):
    """O app da lista com este nome (o que a IA ou o cliente escreveu), ou None."""
    n = _sa(nome).strip(" .:*“”\"'")
    if not n:
        return None
    ls = lista()
    for a in ls:
        if re.fullmatch(a["rx"], n) or re.fullmatch(_rx(a["nome"]), n) or (a["rx_titulo"] and re.fullmatch(a["rx_titulo"], n)):
            return a
    fortes = [a for a in ls if not a["fraco"] and re.search(a["rx"], n)]
    return fortes[0] if len(fortes) == 1 else None


def sem_nomes(texto):
    """O texto sem os nomes dos apps da lista (“TV ao vivo”, “Canais do Brasil TV” não são o aparelho do cliente)."""
    t = _sa(texto)
    for a in lista():
        for rx in (a["rx_titulo"], _rx(a["nome"])):
            if rx:
                t = re.sub(rx, " ", t)
    # o nome digitado errado (“meu app e o cnaais do brasil tv”) continua sendo nome de app; “uso na tv” é o aparelho
    return re.sub(r"\b(?:(?:app|aplicativo)\s+(?:e|eh|se chama|chama|chamado)|uso|usando)\s+(?:o |a )?(?!n[ao]s? |d[ao]s? |em |minha |smart|tv\b)[a-z0-9 ]{2,30}\btv\b", " ", t)


def _escritos(texto):
    """Os apps da lista com o nome escrito no texto (nome só de palavras de menu precisa do título inteiro da loja)."""
    t = _sa(texto)
    return [a for a in lista() if (not a["fraco"] and re.search(a["rx"], t)) or (a["titulo"] and _sa(a["titulo"]) != _sa(a["nome"]) and re.search(a["rx_titulo"], t))]


def _of():
    import oficiais
    return oficiais.ler()


def _e_xcloud(of=None):
    return bool(re.search(r"x\s?cloud", (of or _of()).get("app") or "", re.I))


def visual():
    """Como o cliente reconhece o app na loja."""
    return " O logo é um *X branco* com a palavra *CLOUD* em verde." if _e_xcloud() else ""


_TELAS_XCLOUD = (
    "As telas do Xcloud TV (logo: um X branco com a palavra CLOUD em verde):\n"
    "a) início: fundo azul, “Xcloud TV” no alto à esquerda, quadros grandes CANAIS, FILMES e SÉRIES com a quantidade embaixo, rodapé com “Vencimento” e “Login: número”, "
    "botão “PLANOS E SUPORTE” e um QR code; às vezes a janela “AVISO DE VENCIMENTO” com os botões “Entendi” e “RENOVAR”;\n"
    "b) carregando: fundo azul, o logo no meio, “Autenticando...” e “Login: número” dentro de uma cápsula;\n"
    "c) canais: fundo azul-escuro, título “CANAIS / CANAIS AO VIVO”, colunas CATEGORIAS e CANAIS com um coração em cada canal, o vídeo à direita e “PROGRAMA ATUAL” com a "
    "grade de horários embaixo (nesta tela o nome do app NÃO aparece);\n"
    "d) conta: fundo quase preto, “Informações da Assinatura”, um boneco com o número do login embaixo e um cartão roxo “Xcloud TV · Bem vindo” com Conexões Ativas, Nome da "
    "Conta e Data de Vencimento;\n"
    "e) loja: “Xcloud TV: Streaming Player”.\n")


def _com_telas():
    """Os apps que a IA conhece por dentro (o dono mandou prints)."""
    try:
        import cerebro_atend
        return [a["nome"] for a in cerebro_atend.apps().values() if a.get("nome") and a.get("prints") and (a.get("sinais") or a.get("visao"))]
    except Exception as x:  # noqa: BLE001
        print("app_certo: telas:", type(x).__name__, str(x)[:80], flush=True)
        return []


def guia():
    of = _of()
    app = (of.get("app") or "").strip()
    if not app:
        return ""
    nomes = [app] + [a["nome"] + (f" (na loja: “{a['titulo']}”)" if a["titulo"] and a["titulo"] != a["nome"] else "") for a in lista() if a["status"] != "oficial"]
    fracos = [a["nome"] for a in lista() if a["fraco"]]
    telas = _com_telas()
    r = ("\nSe for TELA DE APLICATIVO de TV/IPTV (ou a página de um app na loja), a SEGUNDA linha é exatamente uma destas: “APP_NA_TELA: <nome da lista>”, "
         + ("“APP_NA_TELA: parece (nome da lista)”, " if telas else "") +
         "“APP_NA_TELA: outro (nome escrito na tela)” ou “APP_NA_TELA: nao_sei”.\nLISTA de apps: " + "; ".join(nomes) + ".\n"
         "- Nome da lista: só se o NOME ou a LOGO dele está na imagem como título/marca do app" + (f" (ou a tela bate com uma das telas do {app} abaixo)" if _e_xcloud(of) else "") + ".\n"
         "- outro: aparece com clareza o nome ou a logo de um app que NÃO está na lista.\n"
         "- nao_sei: nenhum nome ou logo de app visível, foto cortada, borrada ou só uma mensagem de erro. Na dúvida, nao_sei.\n")
    if telas:
        r += ("- parece: nenhum nome nem logo visível, mas a tela bate com a descrição de " + ", ".join(telas) + " nos APLICATIVOS CONHECIDOS (cores, ícones, posição do "
              "menu, textos fixos). Lista de canais ou erro que qualquer app tem não basta: aí é nao_sei.\n")
    if fracos:
        r += "- Cuidado: " + ", ".join(f"“{x}”" for x in fracos) + " também são nomes de menu ou categoria em qualquer app: só valem se forem o título ou a logo do aplicativo.\n"
    return r + (_TELAS_XCLOUD if _e_xcloud(of) else "")


def _olhar(olhar, palpite=""):
    try:
        return olhar(palpite) if olhar else None
    except Exception as x:  # noqa: BLE001
        print("app_certo: comparar:", type(x).__name__, str(x)[:80], flush=True)
        return None


def conferir(desc, ocr="", olhar=None):
    """A leitura da imagem com a linha APP_NA_TELA certa. olhar(palpite): compara a imagem com as logos e (palpite None: não) com os prints do dono e devolve o nome, "" (comparou e nada bateu) ou None (não deu para comparar)."""
    desc = desc or ""
    of = _of()
    app = (of.get("app") or "").strip()
    m = LINHA.search(desc)
    limpo = re.sub(r"\n{2,}", "\n", LINHA.sub("", desc)).strip()
    if not app or (not m and not re.search(r"TIPO:\W*TELA DE APLICATIVO", desc, re.I)):
        return limpo if m else desc
    dito = (m.group(1) if m else "").strip()
    mn = re.search(r"\(([^)]{2,60})\)", dito)
    nome_dito = mn.group(1) if mn else "" if re.match(r"(?i)(certo|outro|n[aã]o[_ ]?sei)\b", dito) else dito
    if re.search(r"nome escrito|n[aã]o (identific|sei)|sem nome|desconhec|nome da lista", nome_dito, re.I):
        nome_dito = ""
    palpite = None
    if re.match(r"(?i)parece\b", dito):  # só pela tela, sem nome nem logo: é um palpite, quem decide é a comparação com os prints
        palpite = achar(re.sub(r"(?i)^parece\W*", "", nome_dito))
        dito, nome_dito = (dito, nome_dito) if palpite and palpite["status"] == "oficial" else ("nao_sei", "")
    # o que está ESCRITO na imagem: o OCR da VPS + o que a IA copiou da tela (não a descrição dela, que pode citar o oficial por conta própria)
    copiado = " ".join(re.findall(r"(?im)^\W*TEXTO_NA_TELA\W*:\s*(.*)$", desc))
    escrito = f"{ocr or ''} {copiado}"
    marca = _XCLOUD if _e_xcloud(of) else r"(?<!\w)" + r"\s*".join(map(re.escape, app.split())) + r"(?!\w)"
    velhos = "|".join(r"(?<!\w)" + r"\s*".join(map(re.escape, x.split())) + r"(?!\w)" for x in (y.strip() for y in (of.get("app_antigo") or "").split(","))
                      if len(x) >= 3 and x.lower() != app.lower())
    da_lista = [a for a in _escritos(escrito) if a["status"] != "oficial"]
    pela_ia = achar(nome_dito)
    if pela_ia and pela_ia["status"] == "oficial":
        pela_ia = None
        ia_xc = True
    else:
        ia_xc = bool(re.search(marca, nome_dito, re.I))
    tem_xc = bool(re.search(marca, escrito, re.I))
    proibido = (re.search(velhos, escrito, re.I) if velhos else None) or re.search(_COMUNS, escrito, re.I)
    alvo, r, nome = None, "", ""
    if pela_ia and (pela_ia in da_lista or not (tem_xc or da_lista or proibido)):  # a IA disse um nome da lista e nada escrito desmente
        alvo = pela_ia  # (a página da loja mostra “apps parecidos”: entre os escritos, vale o que ela apontou)
        if alvo["status"] == "nao_indicar" and alvo not in da_lista:  # vai recusar o app do cliente e o nome não está escrito: confere antes
            visto = _olhar(olhar, alvo["nome"])
            v = achar(visto) if visto else None
            if v and v["status"] == "oficial":
                alvo, r = None, "certo"
            elif visto is not None and (v or {}).get("nome") != alvo["nome"]:
                alvo, r = v, "" if v else "nao_sei"
    elif tem_xc:
        r = "certo"
    elif len(da_lista) == 1:
        alvo = da_lista[0]
    elif ia_xc:
        r = "certo"
    if not alvo and not r:
        if proibido:
            r, nome = "outro", nome_dito if proibido.group(0).lower() in nome_dito.lower() else proibido.group(0)
        elif re.match(r"(?i)certo", dito):
            r, nome = "certo", "pela tela"
        else:
            # 🖼 sem nome escrito: compara com as logos e os prints. A IA leu o nome de outro app: só as logos (muito app diferente tem a tela parecida)
            visto = _olhar(olhar, palpite["nome"] if palpite else None if nome_dito and not pela_ia else "")
            alvo = achar(visto) if visto else None
            if alvo and alvo["status"] == "oficial":
                alvo, r = None, "certo"
            elif not alvo:
                r, nome = ("outro", nome_dito) if re.match(r"(?i)outro", dito) or (nome_dito and not pela_ia) else ("nao_sei", "")
    if alvo:
        r, nome = ("certo" if alvo["status"] == "aceito" else "outro"), alvo["nome"]
    linha = f"APP_NA_TELA: {r}" + (f" ({re.sub(r'[()|]', ' ', nome).strip()[:40]})" if nome else "")
    ls = limpo.split("\n", 1)  # logo depois do TIPO: o histórico guarda só o começo da leitura
    return (ls[0] + "\n" + linha + ("\n" + ls[1] if len(ls) > 1 else "")).strip() if re.match(r"\W*TIPO:", ls[0], re.I) else linha + "\n" + limpo


def reler(texto):
    """A leitura guardada na conversa disse “outro (Playsim)” quando o Playsim estava em manutenção; agora ele funciona (ou o contrário)."""
    if "APP_NA_TELA:" not in (texto or ""):
        return texto

    def _outro(m):
        a = achar(m.group(1) or "")
        return f"APP_NA_TELA: certo ({a['nome']})" if a and a["status"] == "aceito" else m.group(0)

    def _certo(m):
        a = achar(m.group(1) or "")
        return f"APP_NA_TELA: outro ({a['nome']})" if a and a["status"] == "nao_indicar" else m.group(0)
    return OUTRO.sub(_outro, texto) if OUTRO.search(texto) else CERTO.sub(_certo, texto)


# ------------------------------------------------------------------ de que app é cada login

def registrar(chat, desc):
    """Guarda em qual app cada login apareceu. Visto uma vez num app que funciona, vale ele (uma leitura ruim depois não derruba)."""
    certo_, outro = CERTO.search(desc or ""), OUTRO.search(desc or "")
    logins = [x.strip(".,;") for x in _LOGIN.findall(desc or "")]
    if not logins or not (certo_ or outro):
        return
    nome = (certo_ or outro).group(1) or ""
    if certo_:
        nome = "" if nome == "pela tela" else nome or _of().get("app") or ""
    import pagamentos as P
    with P._lock:
        d = P._ler()
        ap = d.setdefault("apps_login", {})
        for lg in logins:
            k = lg.lower()
            if certo_:
                ap[k] = {"ok": True, "t": time.time(), "chat": chat, "app": nome or ((ap.get(k) or {}).get("app") if (ap.get(k) or {}).get("ok") else "") or "", "v": 2}
            elif not (ap.get(k) or {}).get("ok") or errado(lg):
                ap[k] = {"ok": False, "t": time.time(), "chat": chat, "app": nome[:40], "v": 2}
        corte = time.time() - 120 * 86400
        d["apps_login"] = dict(sorted(((k, v) for k, v in ap.items() if v.get("t", 0) > corte), key=lambda kv: kv[1]["t"])[-5000:])
        P._salvar(d)


def _reg(login):
    import pagamentos as P
    with P._lock:
        return dict((P._ler().get("apps_login") or {}).get(str(login or "").lower()) or {})


def _vale(r):
    """O que o registro diz com a lista de HOJE: True (funciona), False (não funciona) ou None (não sabemos)."""
    if not r:
        return None
    a = achar(r.get("app") or "")
    if a:
        return a["status"] != "nao_indicar"
    if r.get("ok"):
        return True
    return False if r.get("app") or r.get("v") else None  # “outro” sem nome, de antes da lista: era “não parece o Xcloud”, e hoje pode ser um dos que funcionam


def certo(login):
    """Este login já apareceu num print de um app que funciona?"""
    return _vale(_reg(login)) is True


def errado(login):
    """Este login só apareceu em print de app que não funciona (e o app oficial está cadastrado)?"""
    if not login or not (_of().get("app") or "").strip():
        return False
    return _vale(_reg(login)) is False


def app_do_login(login):
    """O nome do app em que este login apareceu ("" = não sabemos)."""
    r = _reg(login)
    a = achar(r.get("app") or "")
    return a["nome"] if a else (r.get("app") or "") if r.get("ok") else ""


def app_do_cliente(chat, login="", texto=""):
    """O app que o cliente usa: o do print deste login, ou o que ele escreveu (“uso o Playsim”). "" = não sabemos."""
    import atendimento
    import pagamentos as P
    n = app_do_login(login) if login else ""
    if n:
        return n
    falas = [str(m.get("x", "")) for m in atendimento._historico(chat)[-40:] if m.get("p") == "cliente"] + [texto or ""]
    for f in reversed(falas):
        m = CERTO.search(f)
        if m and m.group(1) != "pela tela":
            return m.group(1) or _of().get("app") or ""
        ls = _escritos(P._sem_midia(f)) or [a for a in lista() if a["fraco"] and re.search(r"(?:app|aplicativo|uso|usando)\W+(?:o |a |é |e |do |da |chama |chamado )*" + a["rx"], _sa(P._sem_midia(f)))]
        if ls:
            return ls[0]["nome"]
        if _e_xcloud() and re.search(_XCLOUD, P._sem_midia(f), re.I):
            return _of().get("app") or ""
    return ""


def e_oficial(nome):
    a = achar(nome)
    return bool(a and a["status"] == "oficial") or _sa(nome).strip() == _sa(_of().get("app")).strip() != ""


def usa_aceito(chat, texto=""):
    """O último app que este cliente mostrou (ou escreveu) é um dos que funcionam, sem ser o oficial? Devolve o nome."""
    n = app_do_cliente(chat, "", texto)
    a = achar(n) if n else None
    if not n:  # só o registro: a leitura saiu da conversa, mas o login dele foi visto lá
        import pagamentos as P
        with P._lock:
            rs = [v for v in (P._ler().get("apps_login") or {}).values() if v.get("chat") == chat]
        u = max(rs, key=lambda v: v.get("t", 0)) if rs else None
        a = achar(u.get("app") or "") if u else None
    return a["nome"] if a and a["status"] == "aceito" else ""


_E_O = r"\b(?:e|eh|ja e|mas e|esse e|este e|isso e|uso|meu app e|meu aplicativo e)\s+(?:o|do|no|de)?\s*(?:app\s+|aplicativo\s+)?"


def desmentiu(chat, texto):
    """“Mas é o Xcloud!”, “é o Playsim”: a leitura pode ter errado. Vale a palavra do cliente para os logins desta conversa."""
    import pagamentos as P
    if OUTRO.search(texto or ""):
        return
    t = _sa(P._sem_midia(texto or ""))
    nome = next((a["nome"] for a in lista() if a["status"] != "nao_indicar" and re.search(_E_O + a["rx"], t)), "")
    if not nome and _e_xcloud() and re.search(_E_O + _XCLOUD, t):
        nome = _of()["app"]
    if not nome:
        return
    with P._lock:
        d = P._ler()
        mudou = False
        for v in (d.get("apps_login") or {}).values():
            if v.get("chat") == chat and _vale(v) is False:
                v.update(ok=True, app=nome, t=time.time(), v=2)
                mudou = True
        if mudou:
            P._salvar(d)


# ------------------------------------------------------------------ a resposta

def _ja_tem_o_certo(chat):
    """Ele já mandou o login do app oficial (ou eu pedi o print do antigo para passar os dias)? Então o print do antigo é o que falta, não um erro."""
    import atendimento
    import pagamentos as P
    def _of_(nome):
        return not nome or nome == "pela tela" or e_oficial(nome)
    if P._pedi_antigo(chat) or any(m.get("p") == "cliente" and any(_of_(x.group(1)) for x in CERTO.finditer(str(m.get("x", "")))) for m in atendimento._historico(chat)[-30:]):
        return True
    with P._lock:
        return any(v.get("ok") and _of_(v.get("app")) and v.get("chat") == chat and v.get("t", 0) > time.time() - 7 * 86400
                   for v in (P._ler().get("apps_login") or {}).values())


def ja_no_oficial(chat):
    """O último app que este cliente mostrou (ou disse que usa) é o oficial?"""
    n = app_do_cliente(chat)
    if n:
        return e_oficial(n)
    import pagamentos as P
    with P._lock:
        rs = [v for v in (P._ler().get("apps_login") or {}).values() if v.get("chat") == chat and v.get("app")]
    return bool(rs) and e_oficial(max(rs, key=lambda v: v.get("t", 0)).get("app"))


def _citado(chat, texto):
    """O cliente ESCREVEU o nome de um app que não funciona (“renova meu Xciptv”, “uso o UniTV”), sem mandar print: devolve o nome, ou ""."""
    import pagamentos as P
    t = P._sem_midia(texto or "")
    if not t.strip() or CERTO.search(texto or "") or P._ler_comprovante(texto) or P.fala_de_estorno(texto):
        return ""
    of = _of()
    s = _sa(t)
    if (_e_xcloud(of) and re.search(_XCLOUD, s)) or any(a["status"] == "aceito" for a in _escritos(t)):
        return ""  # citou também um que funciona (“saí do UniTV, agora uso o Playsim”)
    if re.search(r"\b(?:login|usuario)\b[^.?!\n]{0,20}\b(?:antigo|velho|do|da)\b|\b(?:era|usava|tinha|desinstalei|tirei|sai do)\b", s):
        return ""  # está falando do que usava, ou passando o login de lá
    ruim = next((a["nome"] for a in _escritos(t) if a["status"] == "nao_indicar"), "")
    if not ruim:
        ruim = next((x.strip() for x in (of.get("app_antigo") or "").split(",") if len(x.strip()) >= 3 and re.search(_rx(x.strip()), s)), "")
    m = None if ruim else re.search(_COMUNS, s, re.I)
    return ruim or (m.group(0) if m else "")


_NAO_ABRE = re.compile(r"(?:n[aã]o|nada|nem|sem|continua sem)\b[^.?!\n]{0,12}\b(?:abr\w*|funcion\w*|carreg\w*|entr\w*|peg\w*|assist\w*|conect\w*)|\bparou\b|\btrava\w*|"
                       r"tela preta|como (?:eu |que eu )?(?:assisto|vejo|fa[cç]o)", re.I)


def _parado(chat, texto):
    """Já renovei, e o app DELE (que ele mesmo disse que é outro) continua sem abrir: “é só usar normalmente” não resolve, tem que trocar de app."""
    import atendimento
    import pagamentos as P
    if not _NAO_ABRE.search(P._sem_midia(texto or "")):
        return None
    rec = P._renovacao_recente(chat, 7 * 24)
    if not rec or certo(rec.get("login")) or _ja_tem_o_certo(chat) or P._veio_do_app_novo(chat, rec.get("login"), texto):
        return None
    of = _of()
    falas = [str(m.get("x", "")).lower() for m in atendimento._historico(chat)[-30:] if m.get("p") == "cliente"] + [(texto or "").lower()]
    if any((of.get("app") or "").lower() in f for f in falas) or not any(v in f for v in P._velhos(of) for f in falas):
        return None
    ditos = [m for m in atendimento._historico(chat)[-12:] if m.get("p") == "bot" and re.search(r"em manuten[cç][aã]o", str(m.get("x", "")), re.I)]
    return None if len(ditos) >= 2 else P._texto("app_parado", None, "", visual=visual())


def resposta(chat, texto):
    """O cliente mandou AGORA o print de outro app: o que dizer (ou None: segue o fluxo). O pagamento e os dias dele não se perdem."""
    desmentiu(chat, texto)
    dito = ""  # escreveu o nome do app que não funciona, sem print
    if (_of().get("app") or "").strip() and not OUTRO.search(texto or ""):
        dito = _citado(chat, texto)
        if not dito:
            return _parado(chat, texto)
    if not (_of().get("app") or "").strip() or not (dito or OUTRO.search(texto or "")) or CERTO.search(texto or ""):
        return None
    import atendimento
    import pagamentos as P
    if P._ler_comprovante(texto):
        return None  # comprovante junto: o fluxo do pagamento guarda o comprovante e pede o login do app oficial
    with P._lock:
        ag = P._ler().get("aguardando", {}).get(chat) or {}
    if ag.get("conferindo") and ag.get("comprovante") and not _ja_tem_o_certo(chat) and not any(
            m.get("p") == "bot" and re.search(r"em manuten[cç][aã]o", str(m.get("x", "")), re.I) for m in atendimento._historico(chat)[-12:]):
        return "O seu comprovante já está comigo e com o responsável para a conferência final ✅\n\n" + _sem_foto(P._texto("app_errado_enquanto", None, "", visual=visual()), dito)
    if ag.get("comprovante") or _ja_tem_o_certo(chat):
        return None
    ja = [m for m in atendimento._historico(chat)[-12:] if m.get("p") == "bot" and re.search(r"em manuten[cç][aã]o|s[oó] 2 passos", str(m.get("x", "")), re.I)]
    if len(ja) >= 2:  # já explicamos duas vezes: quem continua é a IA, com o Paulo avisado
        try:
            import auditor
            auditor.sinal(P._linha_do_chat(chat), chat, "o cliente continua mandando o print do app que não funciona; já expliquei 2 vezes como baixar o oficial", "nao_resolvido")
        except Exception as x:  # noqa: BLE001
            print("app_certo: auditor:", type(x).__name__, flush=True)
        P._fato(chat, "O app dele é OUTRO, que está em manutenção, e você já explicou isso duas vezes. Pergunte em qual aparelho ele assiste e ajude passo a passo a "
                      f"instalar o {_of()['app']} (só Android). Não ative nem prometa ativar o app dele, e não tente consertar.")
        return None
    rec = P._renovacao_recente(chat, 7 * 24)
    if not ja and rec and errado(rec.get("login")) and rec.get("valor"):  # o pagamento renovou antes de sabermos o app: os dias passam para o novo
        return _sem_foto(P._texto("app_errado_dias", None, "", valor=f"R$ {float(rec['valor']):.2f}".replace(".", ","), visual=visual()), dito)
    if dito and ja:
        return P._texto("socorro_insiste_de_novo", None, "")
    chave = "app_errado_de_novo" if ja else "app_errado_pago" if P.pendente(chat) else "app_errado"
    return _sem_foto(P._texto(chave, None, "", visual=visual()), dito)


def _sem_foto(msg, dito):
    """As mensagens falam do “aplicativo da sua foto”; ele só escreveu o nome."""
    return re.sub(r"(aplicativo )da (?:sua )?foto", r"\1que você usa", msg) if dito else msg


def explicar(texto, pend, chat="", ia=False):
    """A resposta do pagamento saiu, mas ele mandou o print de outro app: diz também que o da foto não serve e qual baixar."""
    if not pend or not OUTRO.search(texto or "") or CERTO.search(texto or "") or re.search(r"em manuten[cç][aã]o", pend, re.I):
        return pend
    if re.search(r"\b(?:baix|instal)", pend, re.I):
        return pend if ia else pend.rstrip() + "\n\n(O aplicativo da sua foto está em manutenção, por isso não ativo nele.)"
    if not chat or not re.search(r"comprovante|pagamento|confer[ií]|renova", pend, re.I):
        return pend
    import atendimento
    import pagamentos as P
    if P._fase_estorno(chat) or any(m.get("p") == "bot" and re.search(r"em manuten[cç][aã]o", str(m.get("x", "")), re.I) for m in atendimento._historico(chat)[-12:]):
        return pend
    return pend.rstrip() + "\n\n" + P._texto("app_errado_enquanto", None, "", visual=visual())
