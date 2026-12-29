"""✍️ Mensagens do robô sempre diferentes (o WhatsApp suspende número que manda o mesmo texto muitas vezes).

personalizar(texto, fatos, nome) → reescreve com outra IA do painel (rápida), mantendo EXATAMENTE os fatos (login,
data, valor, telas…); se a IA falhar ou mudar um fato, cai numa variação local (saudação, ordem, emoji, fecho).
repetida(linha, texto) → True se esse texto (normalizado) já saiu nas últimas 24 h por este número.
"""
import hashlib
import random
import re
import threading
import time

_trava = threading.Lock()
_enviados = {}  # linha → [(hash, ts)]

SAUDACOES = ["Oi{n}!", "Olá{n}!", "Oi{n}, tudo bem?", "Olá{n}, tudo certo?", "Opa{n}!", "Oi{n} 😊", "Olá{n} 👋", ""]
FECHOS = ["", "Qualquer coisa, é só chamar!", "Bom proveito! 😉", "Estou por aqui se precisar.", "Obrigado pela confiança! 🙏",
          "Valeu! 👊", "Até mais!", "Qualquer dúvida, me chama. 😉"]
EMOJIS = ["✅", "👍", "🙌", "😉", "✔️", "🎉", "🙂", ""]


def _norm(t):
    return re.sub(r"[\W\d_]+", " ", str(t or "").lower()).strip()


def repetida(linha, texto, janela=86400):
    h = hashlib.sha256(_norm(texto).encode()).hexdigest()[:16]
    agora = time.time()
    with _trava:
        lst = [x for x in _enviados.get(linha, []) if x[1] > agora - janela]
        ja = any(x[0] == h for x in lst)
        lst.append((h, agora))
        _enviados[linha] = lst[-500:]
    return ja


ABERTA = re.compile(r"\?|\bme (manda|mande|envia|envie|passa|passe|avisa|avise|diz|diga)\b|\b(instale|baixe|quando fizer|assim que|"
                    r"ainda n[aã]o|preciso|falta|n[aã]o encontrei|n[aã]o consegui|conferir|instantes)\b", re.I)
DESPEDE = re.compile(r"bom proveito|aproveite|at[eé] (mais|logo|a pr[oó]xima)|bom divertimento", re.I)


# SÓ a saudação (“Olá 👋”, “Oi Ana, tudo bem?”). Antes ia até o primeiro ponto: variada duas vezes, a mensagem “Olá 👋 Entendi, baixe o Xcloud. O logo é…”
# perdia a frase que dizia o que fazer.
_SAUDACAO = re.compile(r"^(?i:oi+|ol[aá]|opa)\b(?:[ ,]+(?:(?i:tudo (?:bem|certo|bom|joia))|[A-ZÀ-Ý][\wà-ÿ]*(?: [A-ZÀ-Ý][\wà-ÿ]*)?(?=[!?.,]| (?i:tudo )|\s*[👋😊🙂])))*[\s!?.,]*(?:[👋😊🙂]\s*)?")


def _local(texto, nome=""):
    """Variação sem IA: troca saudação, emoji e fecho; às vezes quebra linha."""
    n = f" {nome}" if nome else ""
    # mensagem que PEDE algo ou que ainda não resolveu: sem “Bom proveito!”/“Até mais!” (parecia que tinha acabado)
    aberta = bool(ABERTA.search(texto))
    corpo = _SAUDACAO.sub("", texto.strip())
    corpo = re.sub(r"\s*(obrigad[oa]!?|valeu!?)\s*[🙌🙏👍😉]*\s*$", "", corpo, flags=re.I)
    sau = random.choice(SAUDACOES).format(n=n)
    fim = "" if aberta else random.choice(FECHOS)
    emo = "" if re.search(r"[^\w\s,.!?]$", sau) or re.search(r"[✅👍🙌😉✔🎉🙂🙏🤔😕]", corpo) else random.choice(EMOJIS)
    corpo = re.sub(r"^[✅👍🙌😉✔️🎉🙂]\s*", "", corpo)
    partes = [p for p in (sau, (emo + " " if emo else "") + corpo, fim) if p]
    return ("\n" if random.random() < 0.4 else " ").join(partes).strip()


def _fatos_ok(novo, fatos):
    return all(str(f) in novo for f in fatos if f)


_IDENTIDADE = re.compile(r"\b(jarvis|claude|chatgpt|gpt|gemini|deepseek|assistente virtual|intelig[eê]ncia artificial|"
                        r"\bia\b|rob[oô]|aqui [ée] (o|a)\b|meu nome [ée]|sou (o|a) )", re.I)


def _inventou(original, novo):
    """A reescrita se apresentou (“Aqui é o Jarvis”) ou falou de IA/robô que o original não tinha?"""
    return bool(_IDENTIDADE.search(novo)) and not _IDENTIDADE.search(original)


# o que a mensagem DIZ: se o original fala disto, a versão nova tem de falar também (e não pode trazer assunto novo)
_ASSUNTOS = {
    "comprovante": r"comprovante|recibo", "login": r"\blogin|usu[aá]rio|\{login\}", "pagar": r"\bpag|\bpix\b", "senha": r"\bsenha",
    "ativar": r"renov|ativ[aeio]|liber|v[aá]lid|vale at[eé]|vence|em dia", "estorno": r"estorn|reembols|devolu", "cancelar": r"cancel",
    "antigo": r"antig|n[aã]o (vale|serve)|outro m[eê]s|passad|vencid", "dias": r"\bdias?\b", "app": r"\bapps?\b|aplicativo",
    "sem_cobrar": r"sem (cobrar|custo|pagar)|gr[aá]tis|n[aã]o precisa pagar"}
_NEGA = re.compile(r"\b(n[aã]o|nem|sem|nunca|falta|ainda)\b", re.I)


def mesmo_sentido(original, novo):
    """A reescrita ainda diz a mesma coisa? “Esse comprovante é de 10/05/2024 e não vale” virou “O login é 10/05/2024. Acesse aqui: …”:
    a data e o link estavam lá, e o sentido não. Na dúvida, não: sai a mensagem original, com a variação local."""
    o, n = str(original or ""), str(novo or "")
    for k, rx in _ASSUNTOS.items():
        tem_o, tem_n = bool(re.search(rx, o, re.I)), bool(re.search(rx, n, re.I))
        if tem_o and not tem_n:
            return False
        if tem_n and not tem_o and k in ("comprovante", "login", "pagar", "senha", "estorno", "cancelar", "ativar"):
            return False
    if _NEGA.search(o) and not _NEGA.search(n):
        return False
    if re.search(r"\b(login|usu[aá]rio|acesso)\b\W{0,4}(?:[eé]|:)?\W{0,4}\d{1,2}/\d{1,2}", n, re.I) and not re.search(
            r"\b(login|usu[aá]rio|acesso)\b\W{0,4}(?:[eé]|:)?\W{0,4}\d{1,2}/\d{1,2}", o, re.I):
        return False  # “o login é 10/05/2024”
    return len(n) >= 0.45 * len(o)


PRAZO_IA = 15  # segundos


def personalizar(texto, fatos=(), nome="", usar_ia=True):
    """Devolve uma versão nova do texto com os mesmos fatos. Nunca falha, nunca demora: com o gateway lento, em 15 s sai a variação
    local (o cliente esperou 3 minutos por uma mensagem que já estava pronta)."""
    if not usar_ia:
        return _personalizar(texto, fatos, nome, False)
    saiu = []
    t = threading.Thread(target=lambda: saiu.append(_personalizar(texto, fatos, nome, True)), daemon=True)
    t.start()
    t.join(PRAZO_IA)
    if saiu:
        return saiu[0]
    print("variar: a IA demorou, usei a variação local", flush=True)
    return _personalizar(texto, fatos, nome, False)


def _personalizar(texto, fatos=(), nome="", usar_ia=True):
    fatos = [str(f) for f in fatos if f]
    if usar_ia:
        try:
            import ajudantes
            pedido = ("Reescreva esta mensagem de atendimento por WhatsApp de um jeito NOVO e natural, em português do "
                      "Brasil, como uma pessoa escreveria (pode mudar a ordem, as palavras, a saudação e o emoji; 1 a 3 "
                      "frases curtas). Mantenha EXATAMENTE, sem mudar nenhum caractere, estes dados: "
                      + "; ".join(fatos) + (f". Pode chamar o cliente de {nome}." if nome else ".")
                      + (" A mensagem ainda espera algo do cliente: NÃO se despeça nem deseje “bom proveito”." if ABERTA.search(texto) else "")
                      + " Não invente informação nova, promessa, link ou preço. NÃO se apresente nem diga quem está "
                        "escrevendo (nada de “aqui é o…”, nome de atendente, robô ou IA) e não use outro nome de cliente. "
                        "Responda SÓ com a mensagem.\n\nMensagem: "
                      + texto)
            r = ajudantes.perguntar(pedido, ia="auto", maximo=500)
            novo = (r.get("texto") or "").strip().strip('"').strip()
            if r.get("ok") and novo and len(novo) < 700 and _fatos_ok(novo, fatos) and _norm(novo) != _norm(texto) \
                    and mesmo_sentido(texto, novo) and not _inventou(texto, novo) and not (ABERTA.search(texto) and DESPEDE.search(novo)):
                return novo
        except Exception as x:  # noqa: BLE001
            print("variar: IA indisponível:", str(x)[:120], flush=True)
    return _local(texto, nome)
