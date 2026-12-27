"""📲 Só o app oficial é ativado (o dono, 27/12/2026: “está sendo ativado o app que não funciona, está em manutenção”).

Antes o programa só conhecia uma lista de apps PROIBIDOS (UniTV…); qualquer outro passava. Agora é o contrário: a leitura do print diz se a
tela é do app oficial (“APP_NA_TELA: certo | outro (nome) | nao_sei”) e, se for de outro, nada é ativado: o cliente é orientado a baixar o
oficial e o pagamento fica guardado esperando o login que aparece nele.
  guia()      o que a IA que lê a imagem precisa saber para reconhecer o app oficial (telas que o dono mandou)
  conferir()  a palavra final: o que está ESCRITO na imagem (OCR) vale mais que a impressão da IA
  errado()    este login só foi visto em print de outro app?
  resposta()  o que dizer ao cliente que mandou o print do app errado
"""
import re
import time

MARCA = "app_na_tela: outro"  # (minúsculas: entra na lista dos “apps antigos” do fluxo de pagamento)
LINHA = re.compile(r"(?im)^\W*APP_NA_TELA\W*:\s*(.*)$")
OUTRO = re.compile(r"APP_NA_TELA:\s*outro(?:\s*\(([^)\n]{0,40})\))?", re.I)
CERTO = re.compile(r"APP_NA_TELA:\s*certo", re.I)
_LOGIN = re.compile(r"LOGIN_NA_TELA:\s*[*`]*([^\s|\]*`]{3,40})")
_XCLOUD = r"x[\s\-_]{0,2}cloud|\bcloud\s?tv\b|forte\s?play|iron\s?play"
_COMUNS = (r"\buni\s?tv\b|\bbtv\b|\bhtv\s?\d|\btv\s?express\b|smarters|\bxc\s?iptv\b|\bibo\s?(?:player|pro)|duplecast|\bredplay\b|my\s?family\s?cinema|"
           r"tivimate|\bvu\s?player\b|lazer\s?play|\bwarez\b|\bss\s?iptv\b|ott\s?navigator|\bmegga\b|\bblessed\b|\bwow\s?tv\b|\bplaysim\b|\bvizzion\b")


def _of():
    import oficiais
    return oficiais.ler()


def _e_xcloud(of=None):
    return bool(re.search(r"x\s?cloud", (of or _of()).get("app") or "", re.I))


def visual():
    """Como o cliente reconhece o app na loja."""
    return " O logo é um *X branco* com a palavra *CLOUD* em verde." if _e_xcloud() else ""


def guia():
    of = _of()
    app = (of.get("app") or "").strip()
    if not app:
        return ""
    cab = ("\nSe for TELA DE APLICATIVO de TV/IPTV (ou a página de um app na loja), a SEGUNDA linha é exatamente uma destas: “APP_NA_TELA: certo”, "
           "“APP_NA_TELA: outro (nome escrito na tela)” ou “APP_NA_TELA: nao_sei”.\n")
    if not _e_xcloud(of):
        return cab + (f"O app certo é o “{app}”. certo = o nome dele está escrito. outro = está escrito o nome de outro app. nao_sei = não dá para ver o nome.\n")
    return cab + (
        "O app CERTO é o “Xcloud TV” (logo: um X branco com a palavra CLOUD em verde). As telas dele:\n"
        "a) início: fundo azul, “Xcloud TV” no alto à esquerda, quadros grandes CANAIS, FILMES e SÉRIES com a quantidade embaixo, rodapé com “Vencimento” e “Login: número”, "
        "botão “PLANOS E SUPORTE” e um QR code; às vezes a janela “AVISO DE VENCIMENTO” com os botões “Entendi” e “RENOVAR”;\n"
        "b) carregando: fundo azul, o logo no meio, “Autenticando...” e “Login: número” dentro de uma cápsula;\n"
        "c) canais: fundo azul-escuro, título “CANAIS / CANAIS AO VIVO”, colunas CATEGORIAS e CANAIS com um coração em cada canal, o vídeo à direita e “PROGRAMA ATUAL” com a "
        "grade de horários embaixo (nesta tela o nome do app NÃO aparece);\n"
        "d) conta: fundo quase preto, “Informações da Assinatura”, um boneco com o número do login embaixo e um cartão roxo “Xcloud TV · Bem vindo” com Conexões Ativas, Nome da "
        "Conta e Data de Vencimento;\n"
        "e) loja: “Xcloud TV: Streaming Player”.\n"
        "certo = o nome/logo dele está na imagem OU a tela bate com uma dessas. outro = aparece o nome ou o logo de outro app, OU dá para ver a tela inteira e ela não se parece "
        "com nenhuma dessas. nao_sei = foto cortada, borrada, escura ou só um pedaço (só o número, só uma mensagem de erro, tela preta).\n")


def conferir(desc, ocr=""):
    """A leitura da imagem com a linha APP_NA_TELA certa: 1) o nome do oficial escrito = certo; 2) a IA reconheceu a tela dele = certo;
    3) outro nome escrito, ou a IA viu outro app = outro; 4) na dúvida, nao_sei (segue como antes, sem bloquear ninguém)."""
    desc = desc or ""
    of = _of()
    app = (of.get("app") or "").strip()
    m = LINHA.search(desc)
    limpo = re.sub(r"\n{2,}", "\n", LINHA.sub("", desc)).strip()
    if not app or (not m and not re.search(r"TIPO:\W*TELA DE APLICATIVO", desc, re.I)):
        return limpo if m else desc
    dito = (m.group(1) if m else "").strip().lower()
    # o que está ESCRITO na imagem: o OCR da VPS + o que a IA copiou da tela (não a descrição dela, que pode citar o oficial por conta própria)
    copiado = " ".join(re.findall(r"(?im)^\W*TEXTO_NA_TELA\W*:\s*(.*)$", desc))
    escrito = f"{ocr or ''} {copiado}"
    marca = _XCLOUD if _e_xcloud(of) else r"(?<!\w)" + r"\s*".join(map(re.escape, app.split())) + r"(?!\w)"
    velhos = "|".join(r"(?<!\w)" + r"\s*".join(map(re.escape, x.split())) + r"(?!\w)" for x in (y.strip() for y in (of.get("app_antigo") or "").split(","))
                      if len(x) >= 3 and x.lower() != app.lower())
    nome = ""
    if re.search(marca, f"{escrito} {dito}", re.I):  # (a IA também erra a palavra: “outro (Xcloud)” é o certo)
        r = "certo"
    else:
        mv = re.search(velhos, escrito, re.I) if velhos else None
        mc = re.search(_COMUNS, escrito, re.I)
        if mv:
            r, nome = "outro", mv.group(0)
        elif dito.startswith("certo"):
            r = "certo"
        elif dito.startswith("outro") or mc:
            r = "outro"
            mn = re.search(r"\(([^)]{2,40})\)", dito)
            nome = mc.group(0) if mc else mn.group(1) if mn and not re.search(r"nome escrito|n[aã]o identific|sem nome|desconhec", mn.group(1)) else ""
        else:
            r = "nao_sei"
    linha = f"APP_NA_TELA: {r}" + (f" ({re.sub(r'[()|]', ' ', nome).strip()[:40]})" if nome else "")
    ls = limpo.split("\n", 1)  # logo depois do TIPO: o histórico guarda só o começo da leitura
    return (ls[0] + "\n" + linha + ("\n" + ls[1] if len(ls) > 1 else "")).strip() if re.match(r"\W*TIPO:", ls[0], re.I) else linha + "\n" + limpo


# ------------------------------------------------------------------ de que app é cada login

def registrar(chat, desc):
    """Guarda em qual app cada login apareceu. Visto uma vez no oficial, vale o oficial (uma leitura ruim depois não derruba)."""
    certo, outro = bool(CERTO.search(desc or "")), OUTRO.search(desc or "")
    logins = [x.strip(".,;") for x in _LOGIN.findall(desc or "")]
    if not logins or not (certo or outro):
        return
    import pagamentos as P
    with P._lock:
        d = P._ler()
        ap = d.setdefault("apps_login", {})
        for lg in logins:
            k = lg.lower()
            if certo:
                ap[k] = {"ok": True, "t": time.time(), "chat": chat}
            elif not (ap.get(k) or {}).get("ok"):
                ap[k] = {"ok": False, "t": time.time(), "chat": chat, "app": (outro.group(1) or "")[:40]}
        corte = time.time() - 120 * 86400
        d["apps_login"] = dict(sorted(((k, v) for k, v in ap.items() if v.get("t", 0) > corte), key=lambda kv: kv[1]["t"])[-5000:])
        P._salvar(d)


def certo(login):
    """Este login já apareceu num print do app oficial?"""
    import pagamentos as P
    with P._lock:
        return bool(((P._ler().get("apps_login") or {}).get(str(login or "").lower()) or {}).get("ok"))


def errado(login):
    """Este login só apareceu em print de OUTRO app (e o app oficial está cadastrado)?"""
    if not login or not (_of().get("app") or "").strip():
        return False
    import pagamentos as P
    with P._lock:
        r = (P._ler().get("apps_login") or {}).get(str(login).lower()) or {}
    return bool(r) and not r.get("ok")


_E_O_CERTO = re.compile(r"\b(?:[eé]|eh|j[aá] [eé]|mas [eé]|esse [eé]|este [eé]|isso [eé]|uso)\s+(?:o|do|no|de)?\s*(?:app\s+|aplicativo\s+)?x\s?cloud", re.I)


def desmentiu(chat, texto):
    """“Mas é o Xcloud!”: a leitura pode ter errado. Vale a palavra do cliente para os logins desta conversa."""
    if not _e_xcloud() or OUTRO.search(texto or "") or not _E_O_CERTO.search(texto or ""):
        return
    import pagamentos as P
    with P._lock:
        d = P._ler()
        mudou = False
        for v in (d.get("apps_login") or {}).values():
            if v.get("chat") == chat and not v.get("ok"):
                v["ok"], v["t"], mudou = True, time.time(), True
        if mudou:
            P._salvar(d)


# ------------------------------------------------------------------ a resposta

def _ja_tem_o_certo(chat):
    """Ele já mandou o login do app oficial (ou eu pedi o print do antigo para passar os dias)? Então o print do antigo é o que falta, não um erro."""
    import atendimento
    import pagamentos as P
    if P._pedi_antigo(chat) or any(m.get("p") == "cliente" and CERTO.search(str(m.get("x", ""))) for m in atendimento._historico(chat)[-30:]):
        return True
    with P._lock:
        return any(v.get("ok") and v.get("chat") == chat and v.get("t", 0) > time.time() - 7 * 86400 for v in (P._ler().get("apps_login") or {}).values())


_NAO_ABRE = re.compile(r"(?:n[aã]o|nada|nem|sem|continua sem)\b[^.?!\n]{0,12}\b(?:abr\w*|funcion\w*|carreg\w*|entr\w*|peg\w*|assist\w*|conect\w*)|\bparou\b|\btrava\w*|"
                       r"tela preta|como (?:eu |que eu )?(?:assisto|vejo|fa[cç]o)", re.I)


def _parado(chat, texto):
    """Já renovei, e o app DELE (que ele mesmo disse que é outro) continua sem abrir: “é só usar normalmente” não resolve, tem que trocar de app."""
    import atendimento
    import pagamentos as P
    if not _NAO_ABRE.search(P._sem_midia(texto or "")):
        return None
    rec = P._renovacao_recente(chat, 7 * 24)
    if not rec or certo(rec.get("login")) or _ja_tem_o_certo(chat):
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
    if (_of().get("app") or "").strip() and not OUTRO.search(texto or ""):
        return _parado(chat, texto)
    if not (_of().get("app") or "").strip() or not OUTRO.search(texto or "") or CERTO.search(texto or ""):
        return None
    import atendimento
    import pagamentos as P
    if P._ler_comprovante(texto):
        return None  # comprovante junto: o fluxo do pagamento guarda o comprovante e pede o login do app oficial
    with P._lock:
        ag = P._ler().get("aguardando", {}).get(chat) or {}
    if ag.get("comprovante") or _ja_tem_o_certo(chat):
        return None
    ja = [m for m in atendimento._historico(chat)[-12:] if m.get("p") == "bot" and re.search(r"em manuten[cç][aã]o", str(m.get("x", "")), re.I)]
    if len(ja) >= 2:  # já explicamos duas vezes: quem continua é a IA, com o Paulo avisado
        try:
            import auditor
            auditor.sinal(P._linha_do_chat(chat), chat, "o cliente continua mandando o print do app que não funciona; já expliquei 2 vezes como baixar o oficial", "nao_resolvido")
        except Exception as x:  # noqa: BLE001
            print("app_certo: auditor:", type(x).__name__, flush=True)
        P._fato(chat, "O print é de OUTRO app, que está em manutenção, e você já explicou isso duas vezes. Pergunte em qual aparelho ele assiste e ajude passo a passo a "
                      f"instalar o {_of()['app']}. Não ative nem prometa ativar o app da foto.")
        return None
    rec = P._renovacao_recente(chat, 7 * 24)
    if not ja and rec and errado(rec.get("login")) and rec.get("valor"):  # o pagamento renovou antes de sabermos o app: os dias passam para o novo
        return P._texto("app_errado_dias", None, "", valor=f"R$ {float(rec['valor']):.2f}".replace(".", ","), visual=visual())
    chave = "app_errado_de_novo" if ja else "app_errado_pago" if P.pendente(chat) else "app_errado"
    return P._texto(chave, None, "", visual=visual())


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
