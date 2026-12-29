"""✍️ Erros de digitação do cliente nas palavras que decidem o atendimento (“quero o esorno”, “meu dihneiro de volta”).

As regras do programa procuram palavras (estorno, cancelar, comprovante…). Quem digita com pressa troca ou come uma letra e o
pedido não era reconhecido. Aqui a palavra quase igual vira a certa SÓ para o programa entender: o histórico guarda o que o
cliente escreveu. Números, logins e o que veio de imagem nunca mudam.
"""
import re

PALAVRAS = ("estorno", "reembolso", "devolução", "devolver", "dinheiro", "cancelar", "cancelamento", "cancela", "comprovante", "pagamento", "paguei",
            "renovar", "assinatura", "aplicativo", "funciona", "funcionou", "funcionando", "atendente", "vencimento", "procon", "liberar", "carrega", "continua", "funcionado", "inválido", "carregando", "conecta", "valores")
# parecidas que existem e querem dizer outra coisa (ou são outra forma da mesma palavra, que as regras já conhecem)
_FICAM = {"renova", "renovou", "renovei", "renovada", "renovado", "cancele", "cancelei", "cancelou", "cancelada", "cancelado", "devolve", "devolva", "devolveu", "carregar", "carregam",
          "carregou", "carrego", "funcionam", "funcione", "funcionar", "liberada", "liberado", "libera", "liberou", "liberei", "liberal", "pagamentos", "comprovantes", "aplicativos",
          "conecte", "conectar", "conectou", "conectam", "conecto", "invalida",
          "atendentes", "estornos", "estorna", "estornar", "assinaturas", "pagueis", "paguem", "cancelas", "cancelam"}
_SA = str.maketrans("áàâãéêíóôõúç", "aaaaeeiooouc")
_ALVO = {p.translate(_SA): p for p in PALAVRAS}
_MIDIA = re.compile(r"(\[(?:IMAGEM|V[IÍ]DEO|ARQUIVO|PDF|FIGURINHA|SISTEMA)[^\]]*\]|https?://\S+)", re.I)


def _perto(a, b):
    """Uma letra a mais, a menos, trocada, ou duas vizinhas invertidas."""
    if abs(len(a) - len(b)) > 1 or a == b:
        return False
    if len(a) == len(b):
        d = [i for i in range(len(a)) if a[i] != b[i]]
        return len(d) == 1 or (len(d) == 2 and d[1] == d[0] + 1 and a[d[0]] == b[d[1]] and a[d[1]] == b[d[0]])
    if len(a) > len(b):
        a, b = b, a
    i = 0
    while i < len(a) and a[i] == b[i]:
        i += 1
    return a[i:] == b[i + 1:]


def _palavra(m):
    w = m.group(0)
    s = w.lower().translate(_SA)
    if s in ("pauei", "pguei", "pagei", "pgauei", "paguie", "pagueu"):
        return "paguei"
    if len(s) < 6 or s in _ALVO or s in _FICAM:
        return w
    for alvo, certa in _ALVO.items():
        if s[0] == alvo[0] and _perto(s, alvo):
            return certa
    return w


# “n preciso de reembolso, só cancelar”: sem isto o “n” sumia e virava um PEDIDO de estorno
_CURTAS = [(re.compile(r"(?<![\w.])(?:n|ñ|nn|naum|nao)(?=\s+[A-Za-zÀ-ÿ])", re.I), "não"), (re.compile(r"(?<![\w.])vcs?(?![\w])", re.I), "você"),
           (re.compile(r"(?<![\w.])pq(?![\w])", re.I), "porque"), (re.compile(r"(?<![\w.])qnd(?![\w])", re.I), "quando"), (re.compile(r"(?<![\w.])tb(?![\w])", re.I), "também")]


def _abrev(p):
    for rx, certo in _CURTAS:
        p = rx.sub(certo, p)
    return p


def corrigir(texto):
    """O texto do cliente com essas palavras corrigidas (o resto fica igual)."""
    return "".join(p if _MIDIA.fullmatch(p) else re.sub(r"(?<![\w@.])[A-Za-zÀ-ÿ]{5,14}(?![\w@])", _palavra, _abrev(p)) for p in _MIDIA.split(str(texto or "")))
