"""Cliente da API do painel de revenda (XUI) usado pelo atendimento e pelos pagamentos.

Configuração (arquivo .env.atendimento, só no serviço do painel; criado pelo ./painel-configurar.sh):
  PAINEL_API_URL=https://pg.tvdc.site/api.php
  PAINEL_API_TOKEN=...                 (nunca vai para o GitHub, logs ou Telegram)
  PAINEL_ACAO_RENOVAR=                 nome da action de renovação, quando existir no api.php (ex.: renew_client)
  PAINEL_TESTE_HORAS=4                 duração do teste grátis
Ações conhecidas: check_validity (username) e create_test (phone, duration…).
"""
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

# Configuração: valores do .env.atendimento, sobrepostos pelo que você salvar no painel (📱 → Painel / API).
# O arquivo fica num volume montado SÓ no serviço do painel (os agentes não enxergam o token).
CONFIG = os.environ.get("PAINEL_CONFIG", "/segredos/painel.json")
UA = os.environ.get("JARVIS_USER_AGENT", "Jarvis-Atendimento/1.14 (+https://github.com/juanilso/jarvis)")
# R$ 25 = 30 dias · 45 = 60 · 60 = 90 · 100 = 120 · 105 = 180 · 180 = 365 (o dono, em 27/12/2026)
TABELA_PLANOS = "25=30d,45=60d,60=90d,100=120d,105=180d,180=365d"
PADRAO = {"url": os.environ.get("PAINEL_API_URL", "https://pg.tvdc.site/api.php"),
          "token": os.environ.get("PAINEL_API_TOKEN", ""),
          "acao_renovar": os.environ.get("PAINEL_ACAO_RENOVAR", "").strip(),
          "url_renovar": os.environ.get("PAINEL_URL_RENOVAR", "").strip(),
          "ipv4": os.environ.get("PAINEL_IPV4", "auto"),  # auto | sim | nao
          "user_agent": os.environ.get("PAINEL_USER_AGENT", ""),  # vazio = a identificação do Jarvis
          "ip_servidor": os.environ.get("PAINEL_IP_SERVIDOR", ""),  # vazio = pelo DNS (Cloudflare); IP = direto no servidor
          "metodo_renovar": os.environ.get("PAINEL_METODO_RENOVAR", "auto"),  # auto (POST; se recusar, GET) | get | post
          "nao_achado_404": False,  # a API responde 404 (página do nginx) quando o login não existe: descoberto no teste  # vazio = mesmo domínio + /api_renew.php
          "teste_horas": os.environ.get("PAINEL_TESTE_HORAS", "4"),
          "testes_dia": os.environ.get("PAINEL_TESTES_DIA", "20"),
          "planos": TABELA_PLANOS,  # valor=dias[:telas] (ex.: 70=90d:2); sem o “d” são meses (70=3)
          "planos_v": "",  # "2" = tabela salva no painel depois de 27/12/2026 (antes disso vale a que o dono mandou nesse dia)
          "nomes_fora": "Juanilson, Janilson",  # 🚫 nomes que a equipe não cita mais ao cliente (vazio = desligado)
          "avisar_cliente": os.environ.get("PAINEL_AVISAR_CLIENTE", "sim"),  # sim = manda mensagem ao receber o pagamento
          "avisar_v": "",  # "2" = escolha feita depois de o dono pedir “todo pagamento avisa o cliente” (22/12/2026)
          "linha_aviso": os.environ.get("PAINEL_LINHA_AVISO", "auto"),  # auto (o menos carregado) | 1 | 2 | 4 | 5 | alternar
          "linha_v": "",  # "2" = escolha feita depois de existir o equilíbrio entre os números
          "minutos_humano": os.environ.get("ATENDIMENTO_MINUTOS_HUMANO", "30"),
          "comprovante_renovar": os.environ.get("PAINEL_COMPROVANTE_RENOVAR", "sim"),  # sim = renova pelo comprovante válido
          "recebedor_pix": os.environ.get("PAINEL_RECEBEDOR_PIX", ""),  # nomes/chaves PIX seus, separados por vírgula
          "so_meu_pix": "nao",  # "sim" = recusa comprovante pago a outro recebedor; "nao" = aceita qualquer recebedor
          "avisos_juliana": os.environ.get("ATENDIMENTO_AVISOS", "painel"),  # painel = só quando você pede; N min; 0 = na hora
          "urgente_min": os.environ.get("ATENDIMENTO_URGENTE_MIN", "15"),
          "revisar_auto": os.environ.get("ATENDIMENTO_REVISAR_AUTO", "sim"),  # 🔁 volta nos pagamentos em aberto (30 min)
          "organizar_whatsapp": os.environ.get("ATENDIMENTO_ORGANIZAR", "arquivar"),  # arquivar | apagar | nao
          "organizar_min": os.environ.get("ATENDIMENTO_ORGANIZAR_MIN", "60"),  # minutos sem conversa nova
          "tabelas_editaveis": os.environ.get("BANCO_TABELAS_EDITAVEIS", "users")}  # 🗄 produção: só com aprovação  # “precisa de você”: resumo sai em até N min


def config():
    c = dict(PADRAO)
    try:
        salvo = json.load(open(CONFIG, encoding="utf-8"))
        c.update({k: v for k, v in salvo.items() if k in PADRAO and v not in (None,)})
    except (OSError, json.JSONDecodeError):
        pass
    if not c.get("avisar_v"):  # o “só esperar o cliente chamar” guardado de antes não vale mais: ele pediu para avisar todos
        c["avisar_cliente"] = PADRAO["avisar_cliente"]
    if c.get("planos_v") != "2":  # tabela nova do dono (27/12/2026) no lugar da que estava guardada
        c["planos"] = TABELA_PLANOS
    if not c.get("linha_v") and str(c.get("linha_aviso")) == "1":  # o “Número 1” era só o padrão: tudo caía num número só
        c["linha_aviso"] = "auto"
    sob = _SOBREPOR.get("c")  # 🔀 teste do domínio novo: config só nesta chamada (nada é salvo)
    if sob:
        c.update(sob)
    return c


def salvar_config(novos):
    """Salva só os campos conhecidos. Token vazio = mantém o atual."""
    c = config()
    for k in PADRAO:
        if k in novos and novos[k] is not None:
            v = str(novos[k]).strip()
            if k == "token" and not v:
                continue
            c[k] = v
    if novos.get("avisar_cliente") is not None:
        c["avisar_v"] = "2"  # escolheu agora no painel: passa a valer a escolha
    if novos.get("linha_aviso") is not None:
        c["linha_v"] = "2"
    if novos.get("planos") is not None:
        c["planos_v"] = "2"
    if not re.match(r"^https?://", c["url"]):
        raise ValueError("o endereço da API precisa começar com https://")
    c["url"] = url_api(c["url"])
    if c.get("url_renovar"):
        if not re.match(r"^https?://", c["url_renovar"]):
            raise ValueError("o endereço da renovação precisa começar com https://")
        c["url_renovar"] = url_renovar_normal(c["url_renovar"])
    if c.get("metodo_renovar") not in ("auto", "get", "post"):
        c["metodo_renovar"] = "auto"
    os.makedirs(os.path.dirname(CONFIG), exist_ok=True)
    tmp = CONFIG + ".tmp"
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
        json.dump(c, f, ensure_ascii=False)
    os.replace(tmp, CONFIG)
    return publico()


def publico():
    """Configuração para mostrar no painel (sem o token)."""
    c = config()
    t = c.pop("token", "")
    c["token_definido"] = bool(t)
    c["token_final"] = t[-4:] if len(t) >= 8 else ""
    return c


class ErroPainel(Exception):
    """nao_encontrado=True só quando o PAINEL respondeu que o login não existe (o resto é falha técnica)."""
    def __init__(self, msg, nao_encontrado=False):
        super().__init__(msg)
        self.nao_encontrado = nao_encontrado


NAO_EXISTE = re.compile(r"not\s*found|n[aã]o\s*(foi\s*)?encontrad|inexist|does\s*not\s*exist|no\s*(such\s*)?(user|client|line)|"
                        r"invalid\s*(user|username|login)|usu[aá]rio\s*inv[aá]lido|login\s*inv[aá]lido|unknown\s*user", re.I)


def configurado():
    c = config()
    return bool(c["token"] and c["url"])


def _limpar(texto):
    """Nunca deixa o token aparecer em mensagens de erro."""
    t = config()["token"]
    return str(texto).replace(t, "XXXX") if t else str(texto)


def url_renovar_normal(url):
    """Endereço da renovação: só o domínio (com ou sem /) ou o api.php viram …/api_renew.php; tira ?action=…&token=…"""
    import urllib.parse as up
    p = up.urlparse(str(url or "").strip())
    caminho = p.path or "/"
    if caminho.endswith("/"):
        caminho += "api_renew.php"
    elif caminho.endswith("/api.php"):
        caminho = caminho[:-len("api.php")] + "api_renew.php"
    return up.urlunparse((p.scheme, p.netloc, caminho, "", "", ""))


def url_api(url):
    """Aceita o domínio (https://dominio/) ou o endereço completo; a API fica em /api.php. Tira ?action=… colado junto."""
    import urllib.parse as up
    u = str(url or "").strip()
    p = up.urlparse(u)
    caminho = p.path or "/"
    if caminho.endswith("/"):
        caminho += "api.php"
    q = "&".join(x for x in (p.query or "").split("&") if x and not re.match(r"(action|username|token)=", x))
    return up.urlunparse((p.scheme, p.netloc, caminho, "", q, ""))


# ------------------------------------------------------------------ conexão: IPv4 quando o IPv6 cai em outro servidor
# Caso comum: o navegador entra pelo IPv4, mas a VPS prefere IPv6; o domínio tem um AAAA apontando para outro
# servidor (ou um nginx padrão) que responde 404. Em "auto", se a chamada normal der 404/erro de conexão e pelo IPv4
# funcionar, o Jarvis passa a usar só IPv4 para o painel (e lembra).
import http.client  # noqa: E402
import socket  # noqa: E402
import ssl  # noqa: E402

_IPV4 = {"usar": None}


def _ip_fixo():
    ip = str(config().get("ip_servidor") or "").strip()
    return ip if re.fullmatch(r"\d{1,3}(\.\d{1,3}){3}", ip) else ""


class _HTTPS4(http.client.HTTPSConnection):
    def connect(self):
        ip = _IP_AGORA.get("ip") or socket.getaddrinfo(self.host, self.port, socket.AF_INET, socket.SOCK_STREAM)[0][4][0]
        sock = socket.create_connection((ip, self.port), self.timeout)
        self.sock = self._context.wrap_socket(sock, server_hostname=self.host)


class _HTTP4(http.client.HTTPConnection):
    def connect(self):
        ip = _IP_AGORA.get("ip") or socket.getaddrinfo(self.host, self.port, socket.AF_INET, socket.SOCK_STREAM)[0][4][0]
        self.sock = socket.create_connection((ip, self.port), self.timeout)


class _H4s(urllib.request.HTTPSHandler):
    def https_open(self, req):
        return self.do_open(_HTTPS4, req, context=ssl.create_default_context())


class _H4(urllib.request.HTTPHandler):
    def http_open(self, req):
        return self.do_open(_HTTP4, req)


import threading  # noqa: E402


class _PorThread(threading.local):
    def get(self, k, padrao=None):
        return getattr(self, k, padrao)

    def __setitem__(self, k, v):
        setattr(self, k, v)


_IP_AGORA = _PorThread()
_SOBREPOR = _PorThread()  # IP fixo do servidor do painel (direto, sem passar pela Cloudflare); o nome continua no TLS e no Host


def _abrir_modo(req, ipv4, ip=""):
    _IP_AGORA["ip"] = ip
    try:
        abrir = urllib.request.build_opener(_H4s, _H4).open if (ipv4 or ip) else urllib.request.urlopen
        with abrir(req, timeout=30) as r:
            return r.read().decode("utf-8", "replace")
    finally:
        _IP_AGORA["ip"] = ""


def _abrir(req):
    if _ip_fixo():
        return _abrir_modo(req, True, _ip_fixo())
    modo = str(config().get("ipv4") or "auto")
    if modo == "sim" or _IPV4["usar"]:
        return _abrir_modo(req, True)
    try:
        return _abrir_modo(req, False)
    except (urllib.error.HTTPError, urllib.error.URLError, OSError) as e:
        if modo == "nao" or (isinstance(e, urllib.error.HTTPError) and e.code not in (403, 404, 421, 502, 503)):
            raise
        try:
            r = _abrir_modo(urllib.request.Request(req.full_url, data=req.data, headers=dict(req.header_items()),
                                                   method=req.get_method()), True)
        except Exception:  # noqa: BLE001
            raise e from None
        _IPV4["usar"] = True
        print("painel_api: o IPv6 falhou e o IPv4 funcionou: usando só IPv4 para o painel", flush=True)
        return r


def _ua():
    return (config().get("user_agent") or "").strip()[:200] or UA


def diagnostico_conexao():
    """Para o 🔌 Testar: como a VPS enxerga o painel (DNS IPv4/IPv6) e o que cada caminho responde."""
    import urllib.parse as up
    c = config()
    base = url_api(c["url"])
    host = up.urlparse(base).hostname or ""
    linhas = []
    try:
        v4 = sorted({x[4][0] for x in socket.getaddrinfo(host, 443, socket.AF_INET)})
    except OSError:
        v4 = []
    try:
        v6 = sorted({x[4][0] for x in socket.getaddrinfo(host, 443, socket.AF_INET6)})
    except OSError:
        v6 = []
    linhas.append(f"DNS de {host}: IPv4 {', '.join(v4) or '—'} · IPv6 {', '.join(v6) or '—'}")
    linhas.append(f"Endereço usado: {base}" + (f" · direto no IP {_ip_fixo()}" if _ip_fixo() else ""))
    try:  # quem atende a VPS: a Cloudflare (e em qual cidade) ou o servidor direto
        tr = _abrir_modo(urllib.request.Request(up.urlunparse((up.urlparse(base).scheme, up.urlparse(base).netloc,
                                                               "/cdn-cgi/trace", "", "", "")),
                                                headers={"User-Agent": _ua()}), False, _ip_fixo())
        cf = dict(x.split("=", 1) for x in tr.splitlines() if "=" in x)
        linhas.append(f"Cloudflare: sim (cidade {cf.get('colo', '?')}, saída da VPS {cf.get('ip', '?')})" if cf.get("colo")
                      else "Cloudflare: não (o servidor atende direto)")
    except Exception as e:  # noqa: BLE001
        linhas.append(f"Cloudflare: não respondeu ao /cdn-cgi/trace ({type(e).__name__})")
    q = up.urlencode({"action": "check_validity", "username": "jarvis-teste-conexao-0000", "token": c["token"]})
    # mesma chamada com identificações diferentes: se só uma passar, o servidor do painel filtra por User-Agent
    for rot, ipv4, ua, accept in (("caminho normal", False, _ua(), "application/json"),
                                  ("só IPv4", True, _ua(), "application/json"),
                                  ("identificação simples (curl)", False, "curl/8.5.0", "*/*"),
                                  ("sem cabeçalho Accept", False, _ua(), None)):
        cab = {"User-Agent": ua}
        if accept:
            cab["Accept"] = accept
        req = urllib.request.Request(base + ("&" if "?" in base else "?") + q, headers=cab)
        try:
            t = _abrir_modo(req, ipv4, _ip_fixo())
            linhas.append(f"{rot}: HTTP 200 · {_limpar(' '.join(t.split()))[:120]}")
        except urllib.error.HTTPError as e:
            linhas.append(f"{rot}: HTTP {e.code} · {_limpar(' '.join(e.read().decode('utf-8', 'replace').split()))[:120]}")
        except Exception as e:  # noqa: BLE001
            linhas.append(f"{rot}: {type(e).__name__}: {_limpar(str(e))[:120]}")
    return linhas


def url_renovacao():
    c = config()
    if c.get("url_renovar"):
        return url_renovar_normal(c["url_renovar"])
    import urllib.parse as up
    p = up.urlparse(url_api(c["url"]))
    return up.urlunparse((p.scheme, p.netloc, (p.path or "/").rsplit("/", 1)[0] + "/api_renew.php", "", "", ""))


def _chamar(acao, _url=None, _post=None, **params):
    """GET (consultas) ou POST com corpo de formulário (_post: renovação). action e token vão na URL."""
    if not configurado():
        raise ErroPainel("API do painel não configurada (./painel-configurar.sh)")
    if not acao:
        raise ErroPainel("ação vazia")  # a API cria teste quando a action falta: nunca chamar sem action
    c = config()
    q = {"action": acao}
    q.update({k: v for k, v in params.items() if v not in (None, "")})
    q["token"] = c["token"]  # mesma ordem da documentação: action, username, token
    base = _url or url_api(c["url"])
    corpo = urllib.parse.urlencode({k: v for k, v in (_post or {}).items() if v not in (None, "")}).encode() \
        if _post is not None else None
    cab = {"User-Agent": _ua(), "Accept": "application/json"}
    if corpo is not None:
        cab["Content-Type"] = "application/x-www-form-urlencoded"
    req = urllib.request.Request(base + ("&" if "?" in base else "?") + urllib.parse.urlencode(q), data=corpo,
                                 headers=cab, method="POST" if corpo is not None else "GET")
    try:
        bruto = _abrir(req)
    except urllib.error.HTTPError as e:
        corpo = e.read().decode('utf-8', 'replace')
        if e.code == 404 and "<html" in corpo.lower():
            if acao == "check_validity" and c.get("nao_achado_404"):  # este painel responde 404 para login inexistente
                raise ErroPainel("login não encontrado (o painel respondeu 404)", nao_encontrado=True) from None
            raise ErroPainel(_limpar(f"HTTP 404: o endereço da API não existe ({base}). Confira em WhatsApp → "
                                     "Configurar atendimento → Endereço da API (ex.: https://dominio/api.php)")) from None
        raise ErroPainel(_limpar(f"HTTP {e.code}: {' '.join(corpo.split())[:200]}")) from None
    except Exception as e:  # noqa: BLE001
        raise ErroPainel(_limpar(f"{type(e).__name__}: {e}")) from None
    if re.match(r"\s*(<!doctype|<html)", bruto, re.I):
        titulo = re.search(r"<title>\s*(.*?)\s*</title>", bruto, re.I | re.S)
        raise ErroPainel(_limpar(f"o painel devolveu uma PÁGINA (HTML{': “' + titulo.group(1)[:60] + '”' if titulo else ''}) "
                                 f"em vez do JSON da API — endereço chamado: {base}")) from None
    try:
        j = json.loads(bruto[bruto.find("{"):]) if "{" in bruto else {}
    except json.JSONDecodeError:
        raise ErroPainel(_limpar("resposta inválida: " + bruto[:200])) from None
    if not j.get("success", False):
        msg = str(j.get("message") or j.get("error") or "a API recusou o pedido")
        raise ErroPainel(_limpar(msg), nao_encontrado=bool(NAO_EXISTE.search(msg)))
    return j


def adulto(login, incluir=True):
    """🔞 Libera (add_adult) ou tira (remove_adult) o conteúdo adulto de UM cliente.
    POST …/api.php, token no cabeçalho (Authorization: Bearer), formulário action + username. Devolve {"login", "mudou"}.
    Só vale como feito o que a API confirma com as palavras dela (“Bouquets adicionados.” / “Nada a alterar”)."""
    if not configurado():
        raise ErroPainel("API do painel não configurada (./painel-configurar.sh)")
    vs = variantes_login(login)
    if not vs:
        raise ErroPainel("login inválido", nao_encontrado=True)
    ultimo = None
    for v in vs:
        try:
            return _adulto_um(v, incluir)
        except ErroPainel as e:
            if not e.nao_encontrado:
                raise
            ultimo = e
    raise ultimo


def _adulto_um(login, incluir):
    c = config()
    acao = "add_adult" if incluir else "remove_adult"
    base = url_api(c["url"])
    req = urllib.request.Request(base, method="POST", data=urllib.parse.urlencode({"action": acao, "username": login}).encode(), headers={
        "User-Agent": _ua(), "Accept": "application/json", "Content-Type": "application/x-www-form-urlencoded",
        "Authorization": f"Bearer {c['token']}"})
    try:
        bruto = _abrir(req)
    except urllib.error.HTTPError as e:
        bruto = e.read().decode("utf-8", "replace")
        if "{" not in bruto:
            raise ErroPainel(_limpar(f"HTTP {e.code} em {acao}: {' '.join(re.sub(r'<[^>]+>', ' ', bruto).split())[:140]}")) from None
    except Exception as e:  # noqa: BLE001
        raise ErroPainel(_limpar(f"{type(e).__name__}: {e}")) from None
    try:
        j = json.loads(bruto[bruto.index("{"):])
    except ValueError:
        raise ErroPainel(_limpar(f"resposta inesperada de {acao}: {' '.join(re.sub(r'<[^>]+>', ' ', bruto).split())[:140]}")) from None
    msg = str(j.get("message") or j.get("error") or j.get("msg") or "")
    if NAO_EXISTE.search(msg):
        raise ErroPainel(_limpar(msg), nao_encontrado=True)
    if j.get("success") is not True:
        raise ErroPainel(_limpar(msg or f"a API recusou {acao}"))
    if re.search(r"nada a (?:alterar|fazer|mudar)", msg, re.I):
        return {"login": login, "mudou": False}
    if re.search(r"bouquet|adicionad|removid|retirad|adult", msg, re.I):
        return {"login": login, "mudou": True}
    raise ErroPainel(_limpar(f"a API respondeu “{msg[:100] or 'sem mensagem'}” para {acao}: não dá para afirmar que mudou"))


def _achar(d, *nomes):
    """Procura um campo no JSON (no topo ou dentro de client/data/line)."""
    for bloco in (d, d.get("client") or {}, d.get("data") or {}, d.get("line") or {}):
        if isinstance(bloco, dict):
            for n in nomes:
                if bloco.get(n) not in (None, ""):
                    return bloco[n]
    return None


def variantes_login(login):
    """O que o cliente mandou pode vir com *negrito*, espaço, ponto final, “login:” na frente ou letra trocada de
    caixa. Devolve as formas a tentar, da mais fiel à mais limpa."""
    bruto = str(login or "").strip()
    bruto = re.sub(r"^(login|usu[aá]rio|user|username)\s*[:=-]\s*", "", bruto, flags=re.I)
    vs = []
    for v in (bruto, bruto.strip("*_~`'\".,;:!?()[]{} "), re.sub(r"\s+", "", bruto.strip("*_~`'\".,;:!?()[]{} "))):
        if v and v not in vs:
            vs.append(v)
    for v in list(vs):
        if v.lower() not in vs:
            vs.append(v.lower())
    return [v for v in vs if re.fullmatch(r"[A-Za-z0-9._@-]{3,40}", v)]


def consultar(login):
    """Vencimento de um login. Devolve só dados seguros para mostrar ao cliente (sem senha nem links).
    Tenta as variações do que o cliente mandou; só diz "não encontrado" quando o painel responde isso para todas.
    Falha técnica (painel fora, bloqueio, chave) sobe como ErroPainel com nao_encontrado=False."""
    vs = variantes_login(login)
    if not vs:
        raise ErroPainel("login inválido", nao_encontrado=True)
    ultimo = None
    for v in vs:
        try:
            return _consultar_um(v)
        except ErroPainel as e:
            if not e.nao_encontrado:
                raise
            ultimo = e
    raise ultimo


def _consultar_um(login):
    j = _chamar("check_validity", username=login)
    exp = _achar(j, "exp_date", "expiration", "vencimento")
    try:
        exp = int(float(exp)) if exp not in (None, "") else None
    except (TypeError, ValueError):
        exp = None
    status = str(_achar(j, "status") or "").lower()
    if not status and exp:
        status = "active" if exp > time.time() else "expired"
    dias = round((exp - time.time()) / 86400, 1) if exp else None
    login = str(_achar(j, "username") or login)
    try:
        telas = int(_achar(j, "max_connections") or 0) or None
    except (TypeError, ValueError):
        telas = None
    return {"login": login, "status": status or "?", "exp": exp, "telas": telas,
            "vencimento": _achar(j, "exp_date_formatted", "vencimento_formatado")
            or (time.strftime("%d/%m/%Y %H:%M", time.localtime(exp)) if exp else "?"),
            "dias": dias}


def criar_teste(telefone):
    """Teste grátis para um telefone. Devolve a mensagem de boas-vindas do painel (com acesso) para o cliente."""
    tel = re.sub(r"\D", "", str(telefone or ""))
    if len(tel) < 10:
        raise ErroPainel("telefone inválido")
    j = _chamar("create_test", phone=tel, duration=config()["teste_horas"])
    msg = _achar(j, "message") if isinstance(j.get("client"), dict) and j["client"].get("message") else None
    if not msg:
        u, p = _achar(j, "username"), _achar(j, "password")
        venc = _achar(j, "exp_date_formatted") or ""
        msg = f"✅ Seu teste foi criado!\nUsuário: {u}\nSenha: {p}\nVálido até: {venc}"
    return {"login": _achar(j, "username"), "mensagem": str(msg)[:3000],
            "vencimento": _achar(j, "exp_date_formatted") or ""}


RECUSOU_POST = re.compile(r"PÁGINA \(HTML|resposta inválida|HTTP 40[0345]|HTTP 41[19]|HTTP 30\d", re.I)


def renovar(login, meses=1, referencia="", dias=None, conexoes=None):
    """Renova pela API de renovação do painel:
    POST {url_renovação}?action=renew&token=… com username, dias e conexoes (formulário).
    dias = meses × 30 (ou o informado); conexoes = as telas que o login já tem no painel (sem a informação: 1)."""
    acao = config()["acao_renovar"].strip()
    if not acao:
        raise ErroPainel("renovação pela API ainda não configurada (WhatsApp → Configurar atendimento → Ação de renovar)")
    antes = None
    try:
        antes = consultar(login)
        login = antes.get("login") or login
    except ErroPainel as e:
        if e.nao_encontrado:
            raise
    dias = int(dias or round(float(meses or 1) * 30))
    telas = int(conexoes or (antes or {}).get("telas") or 1)
    dados = {"username": login, "dias": str(dias), "conexoes": str(telas)}
    metodo = config().get("metodo_renovar") or "auto"
    if metodo == "get":  # igual ao navegador: tudo no endereço
        j = _chamar(acao, _url=url_renovacao(), **dados)
    else:
        try:
            j = _chamar(acao, _url=url_renovacao(), _post=dados)
        except ErroPainel as e:
            if metodo == "post" or e.nao_encontrado or not RECUSOU_POST.search(str(e)):
                raise
            # O POST não chegou na API (página de login/HTML, 403/405…). Antes de tentar de novo, confere se não
            # renovou mesmo assim — nunca renovar duas vezes.
            try:
                agora = consultar(login)
            except ErroPainel:
                agora = None
            if antes and agora and antes.get("exp") and agora.get("exp") and agora["exp"] > antes["exp"]:
                j = {"success": True}
            else:
                print("painel: renovação por POST recusada, tentando como o navegador (GET):", str(e)[:160], flush=True)
                j = _chamar(acao, _url=url_renovacao(), **dados)
                _gravar_cfg({"metodo_renovar": "get"})  # este painel aceita GET: as próximas vão direto
    try:
        novo = consultar(login)
    except ErroPainel:
        novo = {"login": login, "vencimento": _achar(j, "exp_date_formatted", "new_exp_date_formatted") or "?",
                "status": "active"}
    novo.update(dias_renovados=dias, telas=telas, referencia=referencia)
    return novo


def _gravar_cfg(novo):
    try:
        salvo = json.load(open(CONFIG, encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        salvo = {}
    salvo.update(novo)
    os.makedirs(os.path.dirname(CONFIG), exist_ok=True)
    fd = os.open(CONFIG + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(salvo, f, ensure_ascii=False, indent=1)
    os.replace(CONFIG + ".tmp", CONFIG)


def testar(login_real=""):
    """Confere se a API responde e se o token é aceito, sem criar nada. Com um login REAL, descobre também se o
    painel responde 404 (página do nginx) para login inexistente: aí 404 passa a significar "não encontrado"."""
    if not configurado():
        return {"ok": False, "msg": "falta o endereço ou o token"}
    login_real = str(login_real or "").strip()
    if login_real:
        try:
            info = _consultar_um(login_real)
        except ErroPainel as e:
            try:
                det = "\n".join(diagnostico_conexao())
            except Exception as x:  # noqa: BLE001
                det = f"(diagnóstico falhou: {x})"
            return {"ok": False, "msg": f"❌ nem o login real {login_real} foi consultado: {e}\n\nComo a VPS enxerga o painel:\n{det}"}
        try:
            _chamar("check_validity", username="jarvis-teste-conexao-0000")
            fake = "respondeu normal"
        except ErroPainel as e:
            fake = str(e)
            if "404" in fake:
                _gravar_cfg({"nao_achado_404": True})
                fake = "404 (então, neste painel, 404 = login não existe: guardei isso)"
        return {"ok": True, "msg": f"✅ API funcionando: o login real {info['login']} vence em {info['vencimento']}"
                                   f"{' (pelo IPv4)' if _IPV4['usar'] else ''}. Para um login inexistente ela deu: {fake}"}
    try:
        _chamar("check_validity", username="jarvis-teste-conexao-0000")
        return {"ok": True, "msg": "✅ API respondeu e aceitou o token" + (" (pelo IPv4)" if _IPV4["usar"] else "")}
    except ErroPainel as e:
        m = str(e)
        rede = any(x in m for x in ("URLError", "timeout", "Timeout", "Connection", "resposta inválida")) or m.startswith("HTTP ")
        if rede:
            try:
                det = "\n".join(diagnostico_conexao())
            except Exception as x:  # noqa: BLE001
                det = f"(diagnóstico falhou: {x})"
            return {"ok": False, "msg": f"❌ não consegui falar com a API: {m}\n\nComo a VPS enxerga o painel:\n{det}"}
        if "token" in m.lower():
            return {"ok": False, "msg": f"❌ a API recusou o token: {m}"}
        return {"ok": True, "msg": f"✅ API respondeu e aceitou o token{' (pelo IPv4)' if _IPV4['usar'] else ''} "
                                   f"(para um login inexistente ela disse: {m})"}


# ------------------------------------------------------------------ 🔀 trocar o domínio da API (com teste antes)
def _host(url):
    import urllib.parse as up
    return (up.urlparse(str(url or "")).hostname or "").lower()


def _com_dominio(url, novo):
    """O mesmo endereço (caminho e parâmetros) no domínio novo."""
    import urllib.parse as up
    p, n = up.urlparse(url), up.urlparse(novo if "://" in novo else "https://" + novo)
    return up.urlunparse((n.scheme or p.scheme, n.netloc, p.path, p.params, p.query, ""))


def plano_troca(novo):
    """O que muda na configuração ao trocar para o domínio novo (sem salvar)."""
    novo = str(novo or "").strip()
    if not re.match(r"^(https?://)?([a-z0-9-]+\.)+[a-z0-9-]+(:\d+)?(/.*)?$", novo, re.I):
        raise ValueError("domínio inválido (ex.: https://123.sentinelafw.com.br/)")
    if not novo.startswith("http"):
        novo = "https://" + novo
    c = config()
    antigo = _host(c["url"])
    sob = {"url": _com_dominio(url_api(c["url"]), novo), "ip_servidor": "", "nao_achado_404": False}
    if c.get("url_renovar") and _host(c["url_renovar"]) == antigo:
        sob["url_renovar"] = _com_dominio(c["url_renovar"], novo)
    return sob, antigo, _host(novo)


def _bateria(login_real=""):
    """As funções que o Jarvis usa, sem criar nem renovar nada. [(nome, ok, detalhe)] + vencimento do login real."""
    res, venc = [], None
    try:
        _chamar("check_validity", username="jarvis-teste-conexao-0000")
        res.append(("Conexão e token", True, "respondeu e aceitou o token"))
    except ErroPainel as e:
        m = str(e)
        ruim = "token" in m.lower() or m.startswith(("HTTP", "URLError", "o painel devolveu", "resposta inválida")) or \
            any(x in m for x in ("timeout", "Timeout", "Connection", "SSL", "certificate", "Name or service"))
        res.append(("Conexão e token", not ruim, m if ruim else f"respondeu e aceitou o token (login inexistente: {m[:80]})"))
    if login_real:
        try:
            info = _consultar_um(login_real)
            venc = info.get("vencimento")
            res.append(("Consulta de login", True, f"{info['login']} vence {venc} · {info.get('telas') or '?'} tela(s)"))
        except ErroPainel as e:
            res.append(("Consulta de login", False, str(e)[:200]))
    else:
        res.append(("Consulta de login", None, "informe um login real para conferir"))
    acao = config()["acao_renovar"].strip()
    if acao:
        dados = {"username": "jarvis-teste-conexao-0000", "dias": "0", "conexoes": "1"}
        try:
            if (config().get("metodo_renovar") or "auto") == "get":
                _chamar(acao, _url=url_renovacao(), **dados)
            else:
                _chamar(acao, _url=url_renovacao(), _post=dados)
            res.append(("Renovação (endereço e token)", True, f"{url_renovacao()} respondeu"))
        except ErroPainel as e:
            m = str(e)
            ok = e.nao_encontrado or not (m.startswith(("HTTP", "URLError", "o painel devolveu", "resposta inválida"))
                                          or "token" in m.lower())
            res.append(("Renovação (endereço e token)", ok,
                        (f"{url_renovacao()} respondeu (login de teste inexistente: {m[:70]})" if ok else m[:200])))
    else:
        res.append(("Renovação", None, "ação de renovar não configurada"))
    res.append(("Teste grátis / ativação", None, "não testado aqui para não criar um teste de verdade; o mesmo endereço e "
                                                 "token da consulta"))
    return res, venc


def comparar_dominio(novo, login_real=""):
    """🔀 Roda as mesmas verificações no domínio ATUAL e no NOVO, lado a lado. Não salva nada."""
    sob, antigo, host_novo = plano_troca(novo)
    atual, v_atual = _bateria(login_real)
    _SOBREPOR["c"] = sob
    try:
        nova, v_nova = _bateria(login_real)
    finally:
        _SOBREPOR["c"] = None
    ic = lambda ok: "✅" if ok else ("➖" if ok is None else "❌")  # noqa: E731
    linhas_t = [f"🔀 Comparando {antigo} (atual) × {host_novo} (novo)", ""]
    for (n, ok_a, d_a), (_n, ok_n, d_n) in zip(atual, nova):
        linhas_t.append(f"• {n}\n   atual: {ic(ok_a)} {d_a}\n   novo:  {ic(ok_n)} {d_n}")
    if v_atual and v_nova:
        linhas_t.append("")
        linhas_t.append("✅ O vencimento do login é o mesmo nos dois (mesmo painel)." if v_atual == v_nova else
                        f"⚠️ O vencimento é DIFERENTE ({v_atual} × {v_nova}): pode não ser o mesmo painel.")
    pronto = all(ok is not False for _n, ok, _d in nova) and any(ok for _n, ok, _d in nova)
    mudancas = [f"Endereço da API: {config()['url']} → {sob['url']}"]
    if "url_renovar" in sob:
        mudancas.append(f"Endereço da renovação: {config()['url_renovar']} → {sob['url_renovar']}")
    elif config().get("url_renovar"):
        mudancas.append(f"Endereço da renovação continua {config()['url_renovar']} (é de outro domínio)")
    else:
        antes_r = url_renovacao()
        _SOBREPOR["c"] = sob
        try:
            depois_r = url_renovacao()
        finally:
            _SOBREPOR["c"] = None
        mudancas.append(f"Endereço da renovação: {antes_r} → {depois_r}")
    if config().get("ip_servidor"):
        mudancas.append("O IP fixo do servidor antigo será apagado (o novo domínio vai pelo DNS)")
    return {"ok": True, "pronto": pronto, "texto": "\n".join(linhas_t), "mudancas": mudancas,
            "atual": [list(x) for x in atual], "novo": [list(x) for x in nova]}


def trocar_dominio(novo, login_real="", forcar=False):
    """Troca para o domínio novo (o token é o mesmo). Testa antes; guarda o anterior para desfazer."""
    r = comparar_dominio(novo, login_real)
    if not r["pronto"] and not forcar:
        raise ValueError("o domínio novo não passou no teste — veja o resultado (ou troque mesmo assim)")
    sob, _a, host_novo = plano_troca(novo)
    c = config()
    _gravar_cfg({"url_anterior": {"url": c["url"], "url_renovar": c.get("url_renovar", ""), "ip_servidor": c.get("ip_servidor", ""),
                                  "nao_achado_404": c.get("nao_achado_404", False), "t": time.time()}})
    _gravar_cfg(sob)
    _IPV4["usar"] = None
    if login_real:
        try:
            testar(login_real)  # redescobre o 404 de “login não existe” neste domínio
        except Exception:  # noqa: BLE001
            pass
    return {"ok": True, "texto": f"✅ API trocada para {host_novo}.\n" + "\n".join(r["mudancas"]) + "\n\n" + r["texto"]}


def desfazer_dominio():
    try:
        ant = json.load(open(CONFIG, encoding="utf-8")).get("url_anterior")
    except (OSError, ValueError):
        ant = None
    if not ant:
        raise ValueError("não há troca de domínio para desfazer")
    _gravar_cfg({k: ant[k] for k in ("url", "url_renovar", "ip_servidor", "nao_achado_404") if k in ant})
    _gravar_cfg({"url_anterior": None})
    _IPV4["usar"] = None
    return {"ok": True, "texto": f"↩️ Voltei para {ant['url']}"}


def buscar_endereco(url):
    """🧪 Abre um endereço PELA VPS e mostra a resposta crua (status, cabeçalhos, começo do corpo), para comparar com o
    navegador. O token do painel no endereço/resposta aparece mascarado."""
    import urllib.parse as up
    url = str(url or "").strip()
    p = up.urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        raise ValueError("cole um endereço começando com https://")
    if p.hostname in ("169.254.169.254", "metadata.google.internal"):
        raise ValueError("endereço não permitido")
    tok = config().get("token") or ""
    req = urllib.request.Request(url, headers={"User-Agent": _ua(), "Accept": "*/*"})
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            st, hd, corpo = r.status, r.headers, r.read(6000)
    except urllib.error.HTTPError as e:
        st, hd, corpo = e.code, e.headers, e.read(6000)
    except Exception as e:  # noqa: BLE001
        return f"Erro ao abrir: {type(e).__name__}: {e}"
    txt = corpo.decode("utf-8", "replace")
    linhas = [f"GET {url}", f"HTTP {st} em {int((time.time() - t0) * 1000)} ms"]
    linhas += [f"{k}: {v}" for k, v in hd.items() if k.lower() in ("server", "cf-ray", "cf-cache-status", "content-type",
                                                                    "location", "x-powered-by", "date", "set-cookie")]
    linhas.append("\n" + txt[:3000])
    saida = "\n".join(linhas)
    if tok and len(tok) > 4:
        saida = saida.replace(tok, "***")
    return re.sub(r'("password"\s*:\s*")[^"]*"', r'\1***"', saida)
