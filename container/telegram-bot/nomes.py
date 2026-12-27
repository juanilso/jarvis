"""🚫 Nomes que não são mais citados ao cliente (27/12/2026: o dono tirou o próprio nome do atendimento).

Três camadas, porque o nome pode vir de qualquer lugar (base de respostas, procedimento antigo, memória do cliente, conversa velha):
  1) `limpar_prompt()` — o nome sai do que a IA lê (as falas do CLIENTE ficam como ele escreveu);
  2) `regra()`         — a IA sabe o que responder se o cliente perguntar por essa pessoa;
  3) `limpar()`        — nada sai para o cliente com o nome: texto, legenda ou voz (última barreira, sem IA).
A lista fica em 📱 WhatsApp → Configurar atendimento → “Nomes que a equipe não cita mais”. Vazia = desligado.
"""
import re
import time
import unicodedata

_CLASSES = {"a": "[aàáâã]", "e": "[eéê]", "i": "[iíîy]", "o": "[oóôõ]", "u": "[uúü]", "c": "[cç]", "n": "[nñ]", "s": "[sçz]"}
_cache = {"t": 0.0, "bruto": None, "rx": None}
_PESSOA = r"respons[aá]vel|dono|administrador|gerente|atendente|propriet[aá]rio"
_GRUPO = {"equipe": "nossa", "empresa": "nossa", "loja": "nossa", "turma": "nossa", "central": "nossa",
          "time": "nosso", "pessoal": "nosso", "suporte": "nosso", "atendimento": "nosso", "serviço": "nosso", "servico": "nosso", "grupo": "nosso", "projeto": "nosso"}


def lista():
    try:
        import painel_api
        bruto = str(painel_api.config().get("nomes_fora") or "")
    except Exception:  # noqa: BLE001
        bruto = ""
    return [n for n in (re.sub(r"\s+", " ", x).strip() for x in re.split(r"[,;\n]", bruto)) if len(n) >= 3]


def _rx():
    """O nome inteiro (com ou sem acento, “seu …”, sobrenome). Dentro de link, e-mail, login ou chave PIX não conta: trocar ali estragaria o dado."""
    nomes = lista()
    if nomes != _cache["bruto"] or time.time() - _cache["t"] > 60:
        partes = []
        for n in nomes:
            base = unicodedata.normalize("NFKD", n).encode("ascii", "ignore").decode().lower()
            partes.append("".join(_CLASSES.get(ch, r"\s+" if ch == " " else re.escape(ch)) for ch in base))
        _cache.update(t=time.time(), bruto=nomes, rx=(
            r"(?<![\w@/#-])(?<!\w[.:])(?:(?i:seu|sr\.?|senhor)\s+)?(?i:" + "|".join(sorted(partes, key=len, reverse=True)) + r")"
            r"(?:\s+(?:d[aeo]s?\s+)?[A-ZÀ-Ý][a-zà-ÿ]{2,}){0,3}(?![\w@/-]|[.:]\w)") if partes else None)
    return _cache["rx"]


def cita(texto):
    n = _rx()
    return bool(n and texto and re.search(n, str(texto)))


def _maiuscula(original, novo):
    return novo[:1].upper() + novo[1:] if original[:1].isupper() else novo


def limpar(texto):
    """O mesmo texto, sem o nome: “da equipe do Fulano” → “da nossa equipe”; “o Fulano já ativa” → “o responsável já ativa”."""
    n = _rx()
    t = texto
    if not n or not isinstance(t, str) or not re.search(n, t):
        return texto
    # assinatura: uma linha só com o nome (“Att, Fulano”)
    t = re.sub(rf"(?m)^[ \t]*[-–—~*_ ]*(?:(?i:att\.?|atenciosamente|abra[cç]os?)[,.]?[ \t]*)?[*_]*{n}[ \t]*[*_.!]*[ \t]*$", "", t)
    # “oi, Fulano!” → “oi!”
    t = re.sub(rf"(?i:\b(oi+|ol[aá]|opa|e a[ií]|bom dia|boa tarde|boa noite|obrigad[oa]|valeu|certo|entendi|perfeito|combinado|tranquilo|beleza)),?[ \t]+{n}(?=\s*(?:[!,.?:]|$|\n))", r"\1", t)
    # “aqui é o Fulano”, “me chamo Fulano”
    t = re.sub(rf"(?i:\b(meu nome [eé]|me chamo|eu me chamo))\s+(?i:o\s+)?{n}", lambda m: _maiuscula(m.group(1), "sou da nossa equipe de atendimento"), t)
    t = re.sub(rf"(?i:\b((?:aqui|quem|aqui quem) (?:fala |fala, )?[eé]|eu sou|sou))\s+(?i:o\s+)?{n}", r"\1 da nossa equipe de atendimento", t)
    # “equipe do Fulano”
    t = re.sub(rf"(?i:\b({'|'.join(_GRUPO)}))\s+(?i:de atendimento\s+)?(?i:d[oe]\s+){n}", lambda m: _maiuscula(m.group(1), _GRUPO[m.group(1).lower()] + " " + m.group(1).lower()), t)
    # “o responsável, Fulano,” / “Fulano, o responsável”
    t = re.sub(rf"(?i:\b({_PESSOA}))\s*[,(–-]?\s*(?i:o\s+)?{n}\s*[,)]?", r"\1", t)
    t = re.sub(rf"(?i:\bo\s+)?{n}\s*[,(–-]\s*(?i:o\s+({_PESSOA}))\)?,?", lambda m: _maiuscula(m.group(0), "o " + m.group(1)) if re.match(r"[Oo]\s", m.group(0)) else "o " + m.group(1), t)
    # “o/do/ao/pelo/nosso Fulano” → “… responsável”
    t = re.sub(rf"(?i:\b(o|do|no|ao|pelo|pro|co|nosso|meu|pr[oó]prio|mesmo|tal))\s+([*_]?){n}", r"\1 \2responsável", t)
    t = re.sub(rf"(?i:\b(d)e)\s+([*_]?){n}", r"\1o \2responsável", t)
    t = re.sub(rf"(?i:\b(p)or)\s+([*_]?){n}", r"\1elo \2responsável", t)
    t = re.sub(rf"(?i:\b(com|para|pra|e|que|sem|se|quando|enquanto|mas))\s+([*_]?){n}", r"\1 o \2responsável", t)
    # o que sobrou: começo de frase ou meio
    t = re.sub(rf"(^|[.!?\n]\s*)([*_]?){n}", r"\1\2O responsável", t)
    t = re.sub(n, "o responsável", t)
    t = re.sub(r"[ \t]{2,}", " ", t)
    t = re.sub(r"[ \t]+([,.!?])", r"\1", t)
    t = re.sub(r"\n{3,}", "\n\n", t).strip()
    return t or "Aqui é o atendimento 😊 Como posso te ajudar?"


_PERGUNTA = re.compile(r"\?|cad[eê]|\bonde\b|\bquem\b|falar com|chama\b|passa (?:pr|ao)|quero (?:o|falar)|preciso d[oe]|\bainda\b|trabalha|saiu|sumiu|continua|\bt[aá] a[ií]|\best[aá] a[ií]|n[aã]o responde", re.I)


def _corrigir(texto):
    """O cliente digita o nome errado (“Junailson”): vale como o nome. Só para ENTENDER o que ele perguntou."""
    import difflib
    ns = [n for n in lista() if len(n) >= 6 and " " not in n]
    return re.sub(r"[A-Za-zÀ-ÿ]{6,}", lambda m: next((n for n in ns if m.group(0).lower() != n.lower() and difflib.SequenceMatcher(None, m.group(0).lower(), n.lower()).ratio() >= .85),
                                                     m.group(0)), texto) if ns else texto


def pergunta(texto):
    """O cliente está PERGUNTANDO por essa pessoa (e não só chamando a gente pelo nome antigo: “Oi Fulano, tudo bem?”)?"""
    n = _rx()
    t = _corrigir(str(texto or "")) if n else ""
    if not n or not re.search(n, t):
        return False
    resto = re.sub(rf"(?i:\b(?:oi+|ol[aá]|opa|e a[ií]|bom dia|boa tarde|boa noite)),?[ \t]+{n}[ \t]*[,!.]*(?:\s*(?i:tudo (?:bem|bom|certo|joia)|como vai|blz|beleza)\s*\??)?", " ", t)
    if not re.search(n, resto):
        return False
    return any(re.search(n, f) and (_PERGUNTA.search(f) or len(re.sub(r"\W", "", re.sub(n, "", f))) < 3) for f in re.split(r"(?<=[.!?\n])\s*", resto))


def fala():
    """O que responder a quem pergunta por essa pessoa (editável nas mensagens prontas)."""
    import atend_config
    return limpar(atend_config.msg("nome_saiu"))


def regra():
    """A regra fixa para a IA que escreve ao cliente."""
    ns = lista()
    if not ns:
        return ""
    import atend_config
    txt = limpar(str(atend_config.carregar()["mensagens"].get("nome_saiu") or "").split("||")[0].strip())
    return ("\n\nQUEM ATENDE (regra fixa, vale acima da BASE, dos procedimentos e da conversa antiga): somos “a nossa equipe”. Esta pessoa não faz mais o atendimento: "
            + ", ".join(ns) + ". NUNCA escreva esse nome, não diga que você é da equipe dele e não conte nada sobre ele. Se o cliente só te chamar por esse nome, "
            f"responda ao assunto normalmente, sem corrigir. Se ele PERGUNTAR por essa pessoa, diga uma vez, com as suas palavras: “{txt}” e siga com o que ele precisa; "
            "não invente motivo nem detalhe. Se ele fizer questão de falar com quem responde pela empresa, chame uma pessoa ([[HUMANO]]).")


def limpar_prompt(sistema, msgs):
    """O nome sai das instruções e das NOSSAS falas antigas; o que o cliente escreveu fica igual."""
    if not _rx():
        return sistema, msgs
    novas = [dict(m, content=limpar(m["content"])) if m.get("role") == "assistant" and isinstance(m.get("content"), str) and cita(m["content"]) else m for m in msgs or []]
    return (limpar(sistema) if isinstance(sistema, str) else sistema), novas
