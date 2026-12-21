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


def _local(texto, nome=""):
    """Variação sem IA: troca saudação, emoji e fecho; às vezes quebra linha."""
    n = f" {nome}" if nome else ""
    corpo = re.sub(r"^(oi|ol[aá]|opa)\b[^!?.\n]*[!?.]?\s*", "", texto.strip(), flags=re.I)
    corpo = re.sub(r"\s*(obrigad[oa]!?|valeu!?)\s*[🙌🙏👍😉]*\s*$", "", corpo, flags=re.I)
    sau = random.choice(SAUDACOES).format(n=n)
    fim = random.choice(FECHOS)
    emo = random.choice(EMOJIS)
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


def personalizar(texto, fatos=(), nome="", usar_ia=True):
    """Devolve uma versão nova do texto com os mesmos fatos. Nunca falha (no pior caso, a variação local)."""
    fatos = [str(f) for f in fatos if f]
    if usar_ia:
        try:
            import ajudantes
            pedido = ("Reescreva esta mensagem de atendimento por WhatsApp de um jeito NOVO e natural, em português do "
                      "Brasil, como uma pessoa escreveria (pode mudar a ordem, as palavras, a saudação e o emoji; 1 a 3 "
                      "frases curtas). Mantenha EXATAMENTE, sem mudar nenhum caractere, estes dados: "
                      + "; ".join(fatos) + (f". Pode chamar o cliente de {nome}." if nome else ".")
                      + " Não invente informação nova, promessa, link ou preço. NÃO se apresente nem diga quem está "
                        "escrevendo (nada de “aqui é o…”, nome de atendente, robô ou IA) e não use outro nome de cliente. "
                        "Responda SÓ com a mensagem.\n\nMensagem: "
                      + texto)
            r = ajudantes.perguntar(pedido, ia="auto", maximo=500)
            novo = (r.get("texto") or "").strip().strip('"').strip()
            if r.get("ok") and novo and len(novo) < 700 and _fatos_ok(novo, fatos) and _norm(novo) != _norm(texto) \
                    and not _inventou(texto, novo):
                return novo
        except Exception as x:  # noqa: BLE001
            print("variar: IA indisponível:", str(x)[:120], flush=True)
    return _local(texto, nome)
