"""Lê o aviso de pagamento que chega no Telegram (sem depender de mais nada: o leitor, o bot e o painel usam este arquivo).

Dois formatos:
1) o do bot novo do dono, que reúne todos os gateways e já diz se o sistema renovou:
       Pagamento recebido
       172685 Mercado Pago          (id e nome do gateway, em qualquer ordem)
       Pagador: Ana Souza
       Nome informado: ana123       (normalmente o login)
       Telefone: 5511999990000
       Valor: R$ 30,00
       Data: 22/12/2026 02:13
       Status: Renovado             (ou “Não renovado”)
2) o antigo: “PAGAMENTO FASTFLOW RECEBIDO” (sem Status).

O Status decide quem renova: “renovado” → o Jarvis NÃO renova de novo; “não renovado” → ele resolve.
"""
import hashlib
import re
import time
import unicodedata

_ROT = re.compile(r"^(id|gateway|pagador|nome informado|login|usuario|telefone|celular|whatsapp|valor|data|status|situacao)\b"
                  r"[^:]{0,18}:\s*(.*)$", re.I)
_TITULO = re.compile(r"\bpagamento\b.{0,30}\b(recebid|aprovad|confirmad)|\b(recebid|aprovad|confirmad)\w*\b.{0,12}\bpagamento\b", re.I)


def _sa(t):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKD", str(t or "")).encode("ascii", "ignore").decode()).strip().lower()


def _limpa(t):
    """Tira *negrito*, `código` e o _itálico_ das pontas (o “_” do meio pode ser do login)."""
    return re.sub(r"[*`]", "", str(t or "")).strip().strip("_ ").strip()


def _linhas(texto):
    out = []
    for ln in str(texto or "").splitlines():
        ln = _limpa(ln)
        ln = re.sub(r"^[^\w#]+", "", ln).strip()  # emoji/marcador no começo da linha
        if ln:
            out.append(ln)
    return out


def _campos(linhas):
    c = {}
    for ln in linhas:
        # o rótulo é procurado sem acento, mas o valor fica exatamente como veio
        rot, sep, val = ln.partition(":")
        m = _ROT.match(_sa(rot) + ":") if sep else None
        if m:
            k = {"usuario": "login", "celular": "telefone", "whatsapp": "telefone", "situacao": "status"}.get(m.group(1).lower(),
                                                                                                          m.group(1).lower())
            c.setdefault(k, _limpa(val))
    return c


def eh_med(texto):
    t = (texto or "").upper()
    return "FASTFLOW" in t and ("MED" in t.split() or "MED:" in t or "MED FASTFLOW" in t)


def eh_pagamento(texto):
    """É um aviso de pagamento recebido (formato novo ou antigo)? Conversa comum sobre pagamento não é."""
    t = str(texto or "")
    if "FASTFLOW" in t.upper() and "RECEBIDO" in t.upper():
        return True
    ls = _linhas(t)
    if not any(_TITULO.search(_sa(x)) for x in ls[:3]):
        return False
    c = _campos(ls)
    return "valor" in c and "pagador" in c and ("telefone" in c or "nome informado" in c or "login" in c)


def valor(txt):
    m = re.search(r"(\d{1,3}(?:\.\d{3})+,\d{2}|\d+(?:[.,]\d{1,2})?)", str(txt or ""))
    if not m:
        return None
    v = m.group(1)
    v = v.replace(".", "").replace(",", ".") if "," in v else v
    try:
        return round(float(v), 2)
    except ValueError:
        return None


def data_br(txt):
    """“2026-12-22 02:13:05” ou “22/12/2026 às 02:13” → como o resto do sistema espera (dd/mm/aaaa hh:mm)."""
    s = str(txt or "").strip()
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})(?:[T\s]+(\d{2}:\d{2}))?", s)
    return f"{m.group(3)}/{m.group(2)}/{m.group(1)}" + (f" {m.group(4)}" if m.group(4) else "") if m else s


def quando(txt):
    """Hora do pagamento em segundos, ou None quando a data não tem hora ou não dá para ler."""
    m = re.search(r"(\d{1,2})/(\d{1,2})/(\d{2,4})\D{1,6}(\d{1,2}):(\d{2})", data_br(txt))
    if not m:
        return None
    d, mes, a, h, mi = (int(x) for x in m.groups())
    try:
        return time.mktime((a + 2000 if a < 100 else a, mes, d, h, mi, 0, 0, 0, -1))
    except (ValueError, OverflowError):
        return None


def renovou(status):
    """O que o Status diz: "renovado", "nao", "pendente", "?" (não deu para entender) ou "" (sem Status)."""
    bruto = str(status or "")
    s = _sa(bruto)
    if not s and not re.search("[✅❌⚠⏳✔]", bruto):
        return ""
    if re.search(r"\bnao\b[^.;,]{0,25}renov|renov\w*\s*[:=\-]?\s*(nao|falh|erro)|(falh|erro)\w*[^.;]{0,20}renov", s) or (
            "❌" in bruto and "✅" not in bruto):
        return "nao"
    if re.search(r"\b(sera|ser|vai|precisa|falta)\b[^.;]{0,12}renov", s):
        return "pendente"
    if re.search(r"renovad|renovou|renovacao\s*(automatica)?\s*:?\s*(ok|sim|feita|conclu|realiz|efetu)|sucesso", s):
        return "renovado"
    if re.search(r"pendent|aguard|process|na fila|em analise", s) or "⏳" in bruto:
        return "pendente"
    if re.search(r"\bnao\b|falh|erro|sem login|invalid|manual", s):
        return "nao"
    if re.search(r"^(sim|ok)\b|ativad|liberad", s) or re.fullmatch(r"\W*[✅✔]\W*", bruto):
        return "renovado"
    return "?"


def _id_gateway(ls, c):
    """(id, gateway) da linha de baixo do título (“172685 Mercado Pago”, “FastFlow #123”, “ID: 9 · Asaas”)."""
    i = next((n for n, x in enumerate(ls[:3]) if _TITULO.search(_sa(x))), 0)
    cand = []
    if "id" in c:
        cand.append(c["id"])
    elif i + 1 < len(ls) and not re.match(r"^(pagador|nome informado|login|telefone|valor|data|status)\b", _sa(ls[i + 1])):
        cand.append(re.sub(r"^id\b\s*[:#-]?\s*", "", ls[i + 1], flags=re.I))
    cand.append(re.sub(r"(?i)\b(pagamento|recebido|aprovado|confirmado)\b", " ", ls[i]) if ls else "")
    pid = gw = ""
    for ln in cand:
        if not pid:
            m = re.search(r"#\s*([A-Za-z0-9][\w.-]*)", ln)
            toks = [t.strip(".-") for t in re.findall(r"[A-Za-z0-9][\w.-]*", ln) if re.search(r"\d", t)]
            pid = m.group(1).strip(".-") if m else (max(toks, key=lambda t: (sum(ch.isdigit() for ch in t), len(t))) if toks else "")
        resto = re.sub(r"(?i)\b(id|gateway|nome do)\b", " ", ln.replace(pid, " ", 1) if pid else ln)
        resto = re.sub(r"\s+", " ", re.sub(r"[^\w\s.&+-]", " ", resto)).strip(" .-_")
        gw = gw or resto
    return pid, _limpa(c.get("gateway") or gw)[:40]


def ler(texto):
    """Os dados do aviso, ou None. `id` é a chave única (o mesmo número em dois gateways não se confunde)."""
    if not eh_pagamento(texto):
        return None
    ls = _linhas(texto)
    c = _campos(ls)
    m = re.search(r"FastFlow\s*#\s*(\d+)", texto, re.I)
    pid, gw = (m.group(1), "FastFlow") if m else _id_gateway(ls, c)
    if not c.get("valor") or not (c.get("pagador") or c.get("nome informado") or c.get("telefone")):
        return None
    antigo = any("fastflow" in _sa(x) and "recebido" in _sa(x) for x in ls[:2])
    tel = re.sub(r"\D", "", c.get("telefone", ""))
    tel = "" if len(tel) < 10 else ("55" + tel if len(tel) in (10, 11) else tel)
    pagador = re.sub(r"\s*\(an[oô]nimo\)\s*$", "", c.get("pagador", ""), flags=re.I)
    dt = data_br(c.get("data", ""))
    v = valor(c.get("valor", ""))
    slug = re.sub(r"[^a-z0-9]", "", _sa(gw))
    if not pid:  # sem número: a própria mensagem identifica o pagamento (a data tem a hora)
        pid = "h" + hashlib.sha1(f"{_sa(pagador)}|{tel}|{v}|{dt}|{_sa(c.get('nome informado'))}".encode()).hexdigest()[:10]
    chave = pid if (pid.isdigit() and (not slug or "fastflow" in slug)) else f"{slug or 'pix'}-{pid}"
    return {"id": chave, "telefone": tel, "pagador": pagador, "nome_informado": c.get("nome informado", ""),
            "login": (c.get("login") or "").split(" ")[0], "valor": v, "data": dt, "gateway": gw or "FastFlow",
            "status": c.get("status", ""),
            # no formato novo sem Status dá na mesma que Status ilegível: não dá para saber se o sistema já renovou
            "renovou": renovou(c.get("status", "")) or ("" if antigo else "?")}
