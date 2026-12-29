"""📱 O aplicativo é SÓ para Android (o dono, 29/12/2026: “o agente respondeu que existe opção para iPhone, o app é só para Android”).

A regra já estava nas instruções e mesmo assim a IA inventou. Agora quem garante é o programa:
  resposta()  o cliente pergunta do iPhone (ou diz que é o que ele tem): resposta certa, pronta
  promete()   a mensagem diz que funciona, ou manda baixar, em aparelho que não é Android?
  conserta()  última porta antes de sair: tira a promessa e diz a verdade
"""
import re

APPLE = r"(?:i-?phones?|\bios\b|i-?pads?\b|i-?pod|apple\s?(?:tv|store)|app\s?store|\bapple\b|testflight)"
OUTRAS = r"(?:\bsamsung\b|\blg\b|\broku\b|\btizen\b|web\s?os\b|\bphilco\b)"
_CLIENTE = re.compile(r"\b(?:i-?phones?|i ?fones?|ai ?fones?|ip[hr]one|iphoni|ios|i-?pads?|app ?store|apple)\b", re.I)
_USO = re.compile(r"\b(?:tem|teria|t[eê]m|funciona\w*|serve|roda|baix\w+|instal\w+|pega|assist\w*|uso|usar|app|aplicativo|vers[aã]o|compat\w+|dispon\w+|d[aá]|consigo|celular|aparelho|telefone|"
                  r"tenho|meu|minha|loja|acho|achei|encontr\w+)\b", re.I)
_OFERTA = re.compile(r"\b(?:funciona\w*|dispon[ií]\w+|compat[ií]\w+|tem(?:os)?|existe|baix\w+|instal\w+|procur\w+|busq\w+|busc\w+|serve|roda|pega|vers[aã]o|op[cç][aã]o|sim|loja|encontr\w+|acess\w+|"
                     r"d[aá] para|pode|consegue|atende\w*|suport\w+|us(?:ar|e)|est[aá] n[ao]s?)\b", re.I)
_SO_ANDROID = re.compile(r"\b(?:s[oó]|somente|apenas|exclusiv\w+|unicamente)\b[^.!?\n]{0,60}\bandroid|\bandroid\W{1,3}(?:apenas|somente|s[oó])\b(?!\s+\w+[aei]r\b)", re.I)
_NAO = r"\b(?:n[aã]o|nenhum\w*|sem|ainda n[aã]o|nunca|infelizmente|indispon\w+|manuten\w+|sem previs[aã]o)\b"
VERDADE = "O aplicativo funciona só em aparelhos *Android*: celular ou tablet Android, TV com Android (Google TV) ou TV Box."


def _frases(t):
    """[(frase, separador)] sem perder quebras de linha nem pontuação."""
    p = re.split(r"((?<=[.!?…])\s+|\n+)", t)
    return [(p[i], p[i + 1] if i + 1 < len(p) else "") for i in range(0, len(p), 2)]


def _promete(frase, nome):
    """Esta frase oferece o app neste sistema?"""
    f = re.sub(r"[*_~]", "", frase)
    if not re.search(nome, f, re.I):
        return False
    if re.search(rf"\b(?:tanto|tamb[eé]m)\b[^.!?\n]{{0,40}}{nome}|{nome}[^.!?\n]{{0,25}}\btamb[eé]m\b", f, re.I) and not re.search(rf"n[aã]o[^.!?\n]{{0,50}}{nome}", f, re.I):
        return True
    if _SO_ANDROID.search(f):
        return False
    # a negação tem de estar no mesmo pedaço da frase (“não precisa de Android, funciona no iPhone” é promessa)
    for pedaco in re.split(r"[,;:]| mas | por[eé]m | e sim ", f):
        if not re.search(nome, pedaco, re.I) or re.search(_NAO, pedaco, re.I):
            continue
        if "?" in f and re.search(rf"\b(?:[eé]|usa|qual|seu|sua|celular|aparelho|tv)\b[^?]*{nome}", f, re.I) and not re.search(r"\b(?:baix|instal|quer|funciona)\w*", f, re.I):
            continue  # “o seu celular é Android ou iPhone?”
        if _OFERTA.search(f) or re.search(r"\bandroid\b|play store", f, re.I):
            return True
    return False


def promete(texto):
    """O trecho que oferece o app fora do Android, ou ""."""
    for f, _s in _frases(str(texto or "")):
        if _promete(f, APPLE):
            return f.strip()
        if _promete(f, OUTRAS) and not re.search(r"android|google tv|tv ?box|fire|chromecast|celular", f, re.I) and re.search(r"\b(?:funciona|dispon|compat|baix|instal|loja|tem (?:para|vers))\w*", f, re.I):
            return f.strip()
    return ""


def conserta(texto):
    """A mensagem que vai para o cliente, sem a promessa. “Android e iPhone” → “Android”; “baixe na App Store” → a verdade, uma vez."""
    t = str(texto or "")
    if not promete(t):
        return t
    ap = rf"(?:celular(?:es)?\s+|aparelhos?\s+|sistemas?\s+)?\*?{APPLE}\*?(?:\s*\(\*?{APPLE}\*?\)|\s*/\s*\*?{APPLE}\*?)*"
    lig = r"(?:n[oa]s?\s+|para\s+(?:[oa]s?\s+)?|pra\s+(?:[oa]s?\s+)?|em\s+|d[oa]s?\s+|pel[oa]\s+|[oa]s?\s+)?"
    saida, disse = [], bool(_SO_ANDROID.search(re.sub(r"[*_~]", "", t)))
    for f, sep in _frases(t):
        if not promete(f):
            saida.append(f + sep)
            continue
        n = re.sub(rf"\s*(?:,|/|\be tamb[eé]m\b|\bou\b|\be\b|\bcomo\b|\bquanto\b)\s*{lig}{ap}", "", f, flags=re.I)  # “Android e iPhone”, “Play Store ou App Store”
        n = re.sub(rf"{ap}\s*(?:,|/|\be\b|\bou\b)\s*(?={lig}\*?(?:android|play store|google))", "", n, flags=re.I)
        n = re.sub(r"\btanto (?=(?:n[oa]|para|pra|em)\b)", "", n, flags=re.I)
        if n != f and not re.search(APPLE + "|" + OUTRAS, n, re.I) and re.search(r"android|play store|google", n, re.I):
            saida.append((n[:1].upper() + n[1:] if f[:1].isupper() else n) + sep)
            continue
        while saida and re.fullmatch(r"\W*(?:oi\W+)?(?:sim|claro|com certeza|tem(?:os)?(?: sim)?|funciona(?: sim)?|pode sim|isso)\W*", saida[-1], re.I):
            saida.pop()  # “Sim! O aplicativo funciona só em Android”
        if not disse:
            saida.append(VERDADE + (sep or ""))
            disse = True
        elif sep.startswith("\n"):
            saida.append(sep)
    return re.sub(r"[ \t]{2,}", " ", "".join(saida)).strip()


def so_android(dispositivos):
    """O campo “Aparelhos” do app, sem o que não é Android (vai nas mensagens prontas e no que a IA lê)."""
    itens = [x.strip() for x in re.split(r"[,;/]| e ", str(dispositivos or "")) if x.strip() and not re.search(APPLE + "|" + OUTRAS, x, re.I)]
    t = ", ".join(itens)
    return t if re.search(r"android", t, re.I) else ("só Android" + (f": {t}" if t else ": celular, TV com Android ou TV Box"))


def e_apple(texto):
    return bool(_CLIENTE.search(str(texto or "")))


def situacao(chat, texto=""):
    """O que a IA precisa saber quando o cliente já falou de iPhone nesta conversa."""
    import atendimento
    import pagamentos as P
    falas = [P._sem_midia(str(m.get("x", ""))) for m in atendimento._historico(chat)[-20:] if m.get("p") == "cliente"] + [P._sem_midia(texto or "")]
    if not any(_CLIENTE.search(f) for f in falas):
        return ""
    return ("O CLIENTE FALOU DE iPHONE/iPAD: o aplicativo é SÓ para Android (celular ou tablet Android, TV com Android/Google TV, TV Box). Não existe versão para iPhone, iPad, iOS nem App "
            "Store, e não há previsão. Nunca diga que existe; ajude a usar em um aparelho Android.")


def resposta(chat, texto):
    """O cliente quer o app no iPhone/iPad (ou é o que ele tem): diz que é só Android e o que ele pode usar. None = outro assunto, ou já foi dito."""
    import atendimento
    import pagamentos as P
    import revisor
    t = P._sem_midia(texto or "")
    if not _CLIENTE.search(t) or P._ler_comprovante(texto) or P.fala_de_estorno(texto):
        return None
    if not (_USO.search(_CLIENTE.sub(" ", t)) or len(t.split()) <= 4) or re.search(r"\b(?:paguei|comprovante|\bpix\b)", t, re.I):
        return None
    ditos = sum(1 for m in atendimento._historico(chat)[-14:] if m.get("p") == "bot" and re.search(r"iphone", str(m.get("x", "")), re.I) and re.search(r"android", str(m.get("x", "")), re.I))
    if ditos >= 2:
        return None  # já foi explicado duas vezes: a IA continua, sabendo disso (situacao)
    return P._texto("so_android_de_novo" if ditos else "so_android", None, "") + ("\n\n" + P.tabela_lista() if revisor.PERGUNTA_PRECO.search(t) and P.planos_detalhe() else "")
