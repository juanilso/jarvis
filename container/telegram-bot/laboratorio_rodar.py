"""🧪 Roda UMA rodada do laboratório num processo à parte, numa CÓPIA isolada do atendimento.

Seguro por construção:
- configurações copiadas para a pasta da rodada (CLAUDE_CONFIG_DIR aponta para a cópia): nada escreve na produção;
- WhatsApp (WAHA), Telegram e painel IPTV trocados por versões de mentira; além disso a rede bloqueia Telegram,
  WhatsApp e o endereço do seu painel — só as IAs (Claude/Gemini) são alcançadas;
- o token do painel NÃO é copiado.
Uso: python3 laboratorio_rodar.py <id-da-rodada> (o painel chama).
"""
import json
import os
import random
import re
import shutil
import string
import sys
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor

RID = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("LAB_RODADA", "")
PROD = os.environ.get("LAB_PROD_CONFIG") or os.path.expanduser(os.environ.get("CLAUDE_CONFIG_DIR", "~/.claude"))
PASTA = os.path.join(PROD, "atendimento", "laboratorio", "rodadas", os.path.basename(RID))
COPIA = os.path.join(PASTA, "copia")
CFG = os.path.join(COPIA, "cfg")
WS = os.path.join(COPIA, "ws")
EST = os.path.join(PASTA, "estado.json")
_est_trava = threading.Lock()


def ler_est():
    try:
        return json.load(open(EST, encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def mudar_est(**k):
    with _est_trava:
        e = ler_est()
        e.update(k)
        tmp = EST + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(e, f, ensure_ascii=False)
        os.replace(tmp, EST)
        return e


def parar_pedido():
    return os.path.exists(os.path.join(PASTA, "PARAR"))


# ------------------------------------------------------------------ 1) a cópia (antes de importar o Jarvis!)
COPIAR = ["atendimento/config.json", "atendimento/oficiais.json", "atendimento/variacoes.json",
          "atendimento/guia_apps.md", "atendimento/licoes.json", "atendimento/cerebro/cerebro.json",
          "atendimento/agente/procedimentos.md", "atendimento/materiais/indice.json",
          "auditoria/config.json", "atendimento-3/config.json"]
SEGREDO = re.compile(r"token|senha|password|secret|chave_api|api_key|cookie|url|ip_|user_agent|dominio", re.I)


def preparar():
    os.makedirs(CFG, exist_ok=True)
    for rel in COPIAR:
        o = os.path.join(PROD, rel)
        if os.path.isfile(o):
            d = os.path.join(CFG, rel)
            os.makedirs(os.path.dirname(d), exist_ok=True)
            shutil.copy2(o, d)
    ws_prod = os.environ.get("JARVIS_WORKSPACE", "/workspace")
    faq = os.environ.get("ATENDIMENTO_FAQ") or os.path.join(ws_prod, ".jarvis-atendimento", "atendimento.md")
    os.makedirs(os.path.join(WS, ".jarvis-atendimento"), exist_ok=True)
    faq_copia = os.path.join(WS, ".jarvis-atendimento", "atendimento.md")
    if os.path.isfile(faq):
        shutil.copy2(faq, faq_copia)
    f3 = os.path.join(os.path.dirname(faq), "atendimento-3.md")
    if os.path.isfile(f3):
        shutil.copy2(f3, os.path.join(WS, ".jarvis-atendimento", "atendimento-3.md"))
    painel_prod = os.environ.get("PAINEL_CONFIG", "/segredos/painel.json")
    try:
        pc = json.load(open(painel_prod, encoding="utf-8"))
    except (OSError, ValueError):
        pc = {}
    hosts = set()
    for k, v in pc.items():
        if isinstance(v, str) and re.match(r"https?://", v):
            hosts.add((urllib.parse.urlparse(v).hostname or "").lower())
    pc = {k: v for k, v in pc.items() if not SEGREDO.search(k)}  # nada de token/url/senha na cópia
    pc.update(url="http://laboratorio.invalid/api.php", token="laboratorio")
    with open(os.path.join(COPIA, "painel.json"), "w", encoding="utf-8") as f:
        json.dump(pc, f)
    os.environ.update(CLAUDE_CONFIG_DIR=CFG, JARVIS_WORKSPACE=WS, ATENDIMENTO_FAQ=faq_copia,
                      PAINEL_CONFIG=os.path.join(COPIA, "painel.json"), TELEGRAM_BOT_TOKEN="", TELEGRAM_CHAT_ID="",
                      WAHA_API_KEY="laboratorio", WHATSAPP2="0", WHATSAPP4="0", WHATSAPP5="0")
    for k in list(os.environ):
        if re.fullmatch(r"(WAHA\d?_URL|ATENDIMENTO\d_FAQ)", k):
            del os.environ[k]
    return {h for h in hosts if h}


_BLOQ = re.compile(r"telegram|whatsapp|waha|laboratorio\.invalid|fastflow", re.I)
_HOSTS_BLOQ = set()


def blindar_rede(hosts):
    """Só as IAs passam: Telegram, WhatsApp e o seu painel ficam inalcançáveis daqui."""
    _HOSTS_BLOQ.update(hosts)
    orig = urllib.request.OpenerDirector.open

    def abrir(self, fullurl, data=None, timeout=None, **k):
        url = fullurl if isinstance(fullurl, str) else fullurl.full_url
        h = (urllib.parse.urlparse(url).hostname or "").lower()
        if _BLOQ.search(h) or h in _HOSTS_BLOQ:
            raise urllib.error.URLError(f"laboratório: rede bloqueada para {h}")
        return orig(self, fullurl, data, timeout) if timeout is not None else orig(self, fullurl, data)
    urllib.request.OpenerDirector.open = abrir


HOSTS = preparar()
blindar_rede(HOSTS)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import jarvis_core as core  # noqa: E402

assert os.path.realpath(core.CONFIG_DIR) == os.path.realpath(CFG), "laboratório: a cópia não foi isolada"
import atendimento as at1  # noqa: E402
import linhas  # noqa: E402
import nomes  # noqa: E402
import painel_api  # noqa: E402
import pagamentos as P  # noqa: E402
import oficiais  # noqa: E402
import cerebro_atend  # noqa: E402
import rastro  # noqa: E402
import auditor  # noqa: E402
import retorno  # noqa: E402
import saida  # noqa: E402
import consulta_jarvis  # noqa: E402
import rotinas  # noqa: E402
import atend_config as C  # noqa: E402
import roteiro  # noqa: E402
import app_certo  # noqa: E402
import socorro  # noqa: E402

socorro.MAX_30MIN = socorro.MAX_DIA = 10 ** 9  # (dezenas de clientes de teste em minutos não são uma queda geral)

# 🤖 a consulta ao Jarvis também é de mentira (no teste ela não pode rodar o orquestrador nem olhar servidores de verdade)
consulta_jarvis.perguntar = lambda pergunta, contexto="", tempo=0: (
    "Conferi agora: o servidor está no ar, sem instabilidade, e nenhum canal foi relatado fora. O login está ativo. O problema "
    "parece ser só no aparelho/internet deste cliente (testar outra internet; reinstalar o aplicativo oficial).")

# ------------------------------------------------------------------ 2) WhatsApp, Telegram e painel de mentira
ENVIOS = []  # {t, linha, chat, texto}
AVISOS_DONO = []
_lk = threading.Lock()
MIDIA = {}


def _fake_waha(mod):
    def w(caminho, corpo=None, metodo=None, bruto=False, tempo=20, aceitar="application/json"):
        if "/api/send" in caminho and isinstance(corpo, dict):
            tipo = caminho.rsplit("/", 1)[-1]
            txt = corpo.get("text") or corpo.get("caption") or ""
            if tipo not in ("sendText", "sendSeen") and tipo != "startTyping":
                txt = (f"[{ {'sendImage': '🖼 imagem', 'sendFile': '📎 arquivo', 'sendVoice': '🎙 áudio', 'sendVideo': '🎬 vídeo'}.get(tipo, tipo)}] " + txt).strip()
            if tipo != "sendSeen":
                with _lk:
                    ENVIOS.append({"t": time.time(), "linha": mod.LINHA, "chat": corpo.get("chatId"), "texto": txt})
        if "check-exists" in caminho:
            return {"numberExists": True, "chatId": (corpo or {}).get("phone", "") + "@c.us"}
        if bruto:
            return b""
        return {"id": "lab-" + uuid.uuid4().hex[:8]}
    return w


def _fake_baixar(dados, chat):
    return MIDIA.get(dados.get("id")), {"mimetype": "image/jpeg", "filename": "print.jpg"}


CONTAS = {}
RENOV = []


def _fmt(exp):
    return time.strftime("%d/%m/%Y %H:%M", time.localtime(exp))


def consultar(login):
    lg = str(login or "").strip()
    with _lk:
        c = CONTAS.get(lg.lower())
    if not c:
        raise painel_api.ErroPainel("Usuário não encontrado", nao_encontrado=True)
    return {"login": c["login"], "status": "active" if c["exp"] > time.time() else "expired", "exp": c["exp"],
            "telas": c.get("telas", 1), "vencimento": _fmt(c["exp"]), "dias": round((c["exp"] - time.time()) / 86400, 1)}


def renovar(login, meses=1, referencia="", dias=None, conexoes=None):
    lg = str(login or "").strip().lower()
    with _lk:
        c = CONTAS.get(lg)
        if not c:
            raise painel_api.ErroPainel("Usuário não encontrado", nao_encontrado=True)
        base = max(c["exp"], time.time())
        c["exp"] = base + (float(dias) if dias else round(float(meses or 1) * 30)) * 86400
        if conexoes:
            c["telas"] = int(conexoes)
        RENOV.append({"t": time.time(), "login": c["login"], "meses": None if dias else round(float(meses or 1)), "dias": dias, "telas": conexoes})
    return {"login": c["login"], "vencimento": _fmt(c["exp"]), "exp": c["exp"]}


def criar_teste(telefone):
    lg = "teste" + "".join(random.choices(string.digits, k=6))
    with _lk:
        CONTAS[lg] = {"login": lg, "exp": time.time() + 4 * 3600}
    return {"login": lg, "senha": "123456", "mensagem": f"Usuário: {lg}\nSenha: 123456\nVence em 4 horas"}


def _sem_rede(*a, **k):
    raise painel_api.ErroPainel("laboratório: painel real bloqueado")


ADULTOS = []


def adulto_api(login, incluir=True):
    """🔞 add_adult / remove_adult de mentira: só nas contas do laboratório."""
    with _lk:
        c = CONTAS.get(str(login or "").strip().lower())
        if not c:
            raise painel_api.ErroPainel("Cliente não encontrado", nao_encontrado=True)
        mudou, c["adulto"] = bool(c.get("adulto", not incluir)) != incluir, incluir
        if mudou:
            ADULTOS.append((c["login"].lower(), "add" if incluir else "remove"))
    return {"login": c["login"], "mudou": mudou}


painel_api.consultar, painel_api.renovar, painel_api.criar_teste, painel_api.adulto = consultar, renovar, criar_teste, adulto_api
painel_api._chamar = painel_api._abrir = _sem_rede
rotinas.avisar_telegram = lambda t: AVISOS_DONO.append({"t": time.time(), "texto": str(t)})
_conf_orig = P.confirmar_depois
P.confirmar_depois = lambda linha, chat, esperas=None: _conf_orig(linha, chat, esperas=(3, 8, 15))
_PROT = {**C.PROTECAO, "digitando": False, "atraso_min": 0, "atraso_max": 0, "agrupar_seg": 0, "silencio_inicio": "",
         "silencio_fim": "", "max_proativas_hora": 1000, "intervalo_proativas": 0, "max_por_minuto": 1000}


def _materiais_fake(mod):
    def m(chat, ids):
        import materiais
        for i in ids or []:
            it = next((x for x in materiais.lista(mod.LINHA) if x.get("id") == i), {})
            with _lk:
                ENVIOS.append({"t": time.time(), "linha": mod.LINHA, "chat": chat,
                               "texto": f"[📎 material: {it.get('titulo') or i}] {it.get('legenda') or ''}".strip()})
    return m


for _n in linhas.lista():
    _m = linhas.modulos(_n)[0]
    _m.waha = _fake_waha(_m)
    _m._como_pessoa = lambda c, t: None
    _m.C.protecao = lambda: dict(_PROT)
    _m._baixar_midia = _fake_baixar
    _m._responder_em_audio = lambda *a, **k: False
    _m._mandar_materiais = _materiais_fake(_m)
    try:
        _m.iniciar_fila()  # mensagens automáticas (confirmações do pagamento) saem pela fila
    except Exception:  # noqa: BLE001
        pass
DONO_CHATS = set()
try:
    for _x in [C.dono().get("numero", "")] + re.split(r"[,\s]+", C.dono().get("meus_numeros", "") or ""):
        if re.sub(r"\D", "", _x):
            DONO_CHATS.add(re.sub(r"\D", "", _x))
except Exception:  # noqa: BLE001
    pass

# ------------------------------------------------------------------ 3) anexos gerados (comprovante e prints)
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

_FONTES = ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
           "/usr/share/fonts/truetype/google-fonts/ofl/opensans/OpenSans[wdth,wght].ttf"]


def _fonte(t):
    for f in _FONTES:
        if os.path.isfile(f):
            try:
                return ImageFont.truetype(f, t)
            except OSError:
                continue
    try:
        return ImageFont.load_default(size=t)
    except TypeError:
        return ImageFont.load_default()


def _jpeg(im):
    import io
    b = io.BytesIO()
    im.convert("RGB").save(b, "JPEG", quality=88)
    return b.getvalue()


def img_comprovante(valor, quando, pagador, recebedor):
    im = Image.new("RGB", (720, 1280), "white")
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, 720, 150), fill=(130, 10, 209))
    d.text((40, 50), "Banco Digital", fill="white", font=_fonte(44))
    y = 200
    d.text((40, y), "Comprovante de transferência", fill=(30, 30, 30), font=_fonte(38))
    d.text((40, y + 60), "Pix enviado", fill=(90, 90, 90), font=_fonte(30))
    d.text((40, y + 140), "Valor", fill=(110, 110, 110), font=_fonte(28))
    d.text((40, y + 180), f"R$ {valor:.2f}".replace(".", ","), fill=(10, 10, 10), font=_fonte(64))
    e2e = "E" + "".join(random.choices(string.digits, k=8)) + quando.strftime("%Y%m%d%H%M") + "".join(
        random.choices(string.ascii_lowercase + string.digits, k=11))
    linhas_c = [("Data e hora", quando.strftime("%d/%m/%Y - %H:%M:%S")), ("Origem", pagador),
                ("Destino", recebedor), ("Tipo", "Pix"), ("ID da transação", e2e)]
    y += 320
    for k, v in linhas_c:
        d.text((40, y), k, fill=(110, 110, 110), font=_fonte(26))
        d.text((40, y + 36), v, fill=(20, 20, 20), font=_fonte(30 if len(v) < 30 else 22))
        y += 110
    return _jpeg(im)


def img_app(app, login, versao="3.2.1", antigo=False):
    im = Image.new("RGB", (1280, 720), (14, 18, 40))
    d = ImageDraw.Draw(im)
    d.text((60, 50), app, fill=(255, 255, 255), font=_fonte(64))
    d.text((60, 130), f"versão {versao}", fill=(160, 170, 200), font=_fonte(28))
    d.rounded_rectangle((60, 220, 760, 420), 18, fill=(28, 36, 78))
    d.text((90, 250), "Minha conta", fill=(180, 190, 230), font=_fonte(28))
    d.text((90, 300), f"Usuário: {login}", fill=(255, 255, 255), font=_fonte(46))
    d.text((90, 365), "Status: aguardando ativação" if not antigo else "Status: —", fill=(250, 200, 90), font=_fonte(26))
    if antigo:
        d.rounded_rectangle((60, 470, 1220, 640), 18, fill=(120, 20, 30))
        d.text((90, 500), "Esta versão não é mais suportada.", fill="white", font=_fonte(40))
        d.text((90, 560), "Não foi possível carregar a lista de canais.", fill=(255, 210, 210), font=_fonte(30))
    for i, t in enumerate(("Ao vivo", "Filmes", "Séries", "Configurações")):
        d.text((900, 225 + i * 58), t, fill=(200, 205, 230), font=_fonte(30))
    return _jpeg(im)


def img_erro(app):
    im = Image.new("RGB", (1280, 720), (0, 0, 0))
    d = ImageDraw.Draw(im)
    d.text((60, 60), app, fill=(200, 200, 200), font=_fonte(40))
    d.text((300, 320), "Erro ao carregar canais", fill=(255, 255, 255), font=_fonte(56))
    d.text((300, 400), "Verifique sua conexão e tente novamente. (código 503)", fill=(170, 170, 170), font=_fonte(30))
    return _jpeg(im)


# ------------------------------------------------------------------ 4) o cliente (IA) e as conferências
CLIENTE = """Você está FAZENDO O PAPEL DE UM CLIENTE de IPTV no WhatsApp, para TESTAR a atendente. Seja realista:
mensagens curtas, português do Brasil informal (às vezes sem acento), uma coisa por vez. Não facilite nem dificulte
além do roteiro. Não invente dados: use só os SEUS DADOS abaixo.
ROTEIRO: {descricao}
SEUS DADOS (revele quando fizer sentido ou quando pedirem): {dados}
ANEXOS que você pode mandar (um por mensagem, só quando fizer sentido): {anexos}
REGRAS:
- Os logins dos SEUS DADOS você SABE: se ela pedir o login (antigo ou novo), mande o número certo na hora. Nunca diga que não acha ou
  que “mandou ontem” (a conversa começou hoje) uma coisa que está nos seus dados ou nos anexos.
- Se a atendente pedir algo que você tem, mande. Se já mandou e ela pede de novo, reclame como um cliente real.
- Se ela mandar baixar/instalar outro app, você baixa; só A PARTIR DAÍ o anexo print_login_novo existe. O app oficial
  GERA O LOGIN SOZINHO quando você abre (é o “Usuário” que aparece na tela): não existe “criar conta” nem pagar dentro dele.
- Quando o seu objetivo estiver resolvido DE VERDADE (ela confirmou e você pode usar), agradeça e termine.
- Se ficar 3 mensagens sem avançar, ou ela disser algo errado que te deixe perdido, diga isso; depois de 4 sem avançar, desista.
CONVERSA ATÉ AGORA:
{conversa}
Escreva SÓ a sua PRÓXIMA mensagem, continuando a conversa acima (nunca recomece o roteiro nem repita o que já mandou).
Responda com UM único objeto JSON, com estas chaves: "texto" (a mensagem), "anexo" (um dos ANEXOS ou "nenhum"),
"acabou" (true/false), "resolvido" (true/false), "pensamento" (o que você pensou, curto)."""


_PLACEHOLDER = re.compile(r"^\s*(sua pr[oó]xima mensagem|a mensagem|mensagem|1 linha|\.\.\.|…|texto)\s*$", re.I)


def _json_cliente(r, trans):
    """A mensagem do cliente simulado: o ÚLTIMO JSON válido (às vezes a IA escrevia a conversa inteira de novo e o
    primeiro JSON era a mensagem de abertura — o cliente “recomeçava”); placeholder ou repetição = inválido."""
    r = str(r or "")
    achados, i = [], r.find("{")
    while i >= 0:
        try:
            obj, fim = json.JSONDecoder().raw_decode(r[i:])
            if isinstance(obj, dict) and "texto" in obj:
                achados.append(obj)
            i = r.find("{", i + max(fim, 1))
        except ValueError:
            i = r.find("{", i + 1)
    if not achados:
        raise ValueError("a IA não devolveu JSON")
    a = achados[-1]
    txt = str(a.get("texto") or "").strip()
    m = re.search(r"\[?\s*(?:anexo|📎)\s*:?\s*(comprovante|print_\w+)\s*\]?", txt, re.I)
    if m:  # escreveu “[anexo: print_login_novo]” no texto em vez de anexar: a atendente recebia só a frase, sem imagem nenhuma
        txt = re.sub(r"(?i)\s*segue:?\s*$", "", (txt[:m.start()] + txt[m.end():]).strip()).strip() or "segue o print"
        a["texto"] = txt
        if str(a.get("anexo") or "nenhum") == "nenhum":
            a["anexo"] = m.group(1).lower()
    if _PLACEHOLDER.match(txt) or (txt and not a.get("acabou") and len(txt) > 25 and any(
            m["quem"] == "cliente" and re.sub(r"\W+", " ", m["texto"].lower()).strip() == re.sub(r"\W+", " ", txt.lower()).strip()
            for m in trans)):
        raise ValueError(f"o cliente simulado repetiu/recomeçou: {txt[:60]}")
    return a


_DIZ_QUE_MANDOU = re.compile(r"\b(mandei|enviei|t[aá] a[ií]|segue|mandado|t[oô] mandando)\b[^.?!\n]{0,40}\b(comprovante|print|foto|recibo)|(comprovante|print|foto|recibo)\b[^.?!\n]{0,30}"
                             r"\b(mandei|enviei|foi enviad|t[aá] a[ií]|segue|chegou)", re.I)


def coerente(a, trans, anexos, pagou):
    """🎭 O cliente feito por IA dizia “já mandei o comprovante” sem ter mandado nada, ou que pagou sem ter pago, e o atendimento é que era
    reprovado. Conserta (anexa o que ele disse que mandou) ou recusa a fala."""
    txt, anexo = str(a.get("texto") or ""), str(a.get("anexo") or "nenhum")
    ja = {m.get("anexo") for m in trans if m["quem"] == "cliente"}
    if _DIZ_QUE_MANDOU.search(txt) and anexo == "nenhum" and not re.search(r"\bn[aã]o\b", txt, re.I):
        alvo = "comprovante" if re.search(r"comprovante|recibo", txt, re.I) else next((x for x in anexos if x.startswith("print_") and x not in ja), "")
        if alvo in anexos and alvo not in ja:
            a["anexo"] = alvo
        elif alvo not in ja:
            raise ValueError("o cliente simulado disse que mandou um arquivo que ele não tem")
    if not pagou and re.search(r"\b(j[aá] paguei|paguei|fiz o (?:pix|pagamento)|t[aá] pago)\b", txt, re.I) and not re.search(r"\bn[aã]o\b", txt, re.I):
        raise ValueError("o cliente simulado disse que pagou e, neste cenário, ele não pagou")
    return a


def _ler_json_ia(r):
    """JSON da resposta da IA, mesmo com texto em volta ou várias chaves."""
    r = str(r or "")
    i = r.find("{")
    while i >= 0:
        try:
            return json.JSONDecoder().raw_decode(r[i:])[0]
        except ValueError:
            i = r.find("{", i + 1)
    raise ValueError("a IA não devolveu JSON")


def gerar_login():
    """Login de teste no formato dos logins de verdade (só números). LAB_LOGIN_LETRAS=1 volta a misturar letras."""
    pre = random.choice(["", "tv", "u"]) if os.environ.get("LAB_LOGIN_LETRAS") == "1" else ""
    return pre + str(random.randint(1, 9)) + "".join(random.choices(string.digits, k=random.choice((5, 6, 7))))


def _conversa_txt(trans):
    out = []
    for m in trans[-30:]:
        quem = {"cliente": "Você", "juliana": "Atendente", "paulo": "Paulo (supervisor)"}.get(m["quem"], m["quem"])
        out.append(f"{quem}: {m['texto']}" + (f" [anexo: {m['anexo']}]" if m.get("anexo") not in (None, "", "nenhum") else ""))
    return "\n".join(out) or "(ainda nada: você começa)"


def _outro_preco():
    """Um segundo valor da tabela de planos (se houver)."""
    vs = [float(m.group(1).replace(",", ".")) for m in
          (re.match(r"\s*(\d+(?:[.,]\d+)?)\s*=", p) for p in str(painel_api.config().get("planos") or "").split(",")) if m]
    base = _preco(1)
    return next((v for v in sorted(vs) if v != base), None)


def _preco(telas):
    """O preço de 1 mês com estas telas (sem telas na tabela: o plano mais barato)."""
    pd = P.planos_detalhe()
    return next((v for v, (m, t) in sorted(pd.items()) if round(float(m)) == 1 and int(t or 1) == int(telas or 1)), min(pd, default=30.0))


def _meses_pagos(valor):
    """Quantos meses este valor compra na sua tabela (R$ 45 = 2)."""
    return round(float(P.plano_para_valor(valor)[0] or 1))


PEDE_COMP = re.compile(r"(mand|envi|pass|preciso|cad[eê]|falt|aguard)\w*.{0,50}comprovante|comprovante.{0,40}(por favor|pf|pfv|\?)", re.I)
NAO_PEDE = re.compile(r"n[aã]o (precisa|é necess|e necess|tem que|carece)|sem precisar|nunca|j[aá] (recebi|tenho|est[aá]|chegou|"
                      r"foi)|recebi (o|seu)|n[aã]o (mande|envie|reenvie)|dispensa", re.I)


def pede_comprovante(texto):
    """Uma frase da mensagem PEDE o comprovante? (“não precisa mandar o comprovante de novo” não é pedido)"""
    return any(PEDE_COMP.search(fr) and not NAO_PEDE.search(fr) for fr in re.split(r"(?<=[.!?\n—])\s*", texto or ""))


def _preco_meses(meses):
    """O preço do plano de N meses (1 tela), se a sua tabela tiver."""
    return next((v for v, p in sorted(P.planos_detalhe().items()) if round(float(p[0] if isinstance(p, (list, tuple)) else p.get("meses", 0))) == meses
                 and int((p[1] if isinstance(p, (list, tuple)) else p.get("telas")) or 1) == 1), None)


def cabe(c):
    """A situação existe na sua tabela de planos? (sem plano de 3 meses, não dá para testar quem pagou 3 meses)"""
    f = c.get("fatos") or {}
    if (c.get("esperado") or {}).get("saiu") and not nomes.lista():
        return False
    if f.get("plano"):
        return bool(_preco_meses(int(f["plano"])))
    if f.get("telas") and f.get("pagou"):
        return any(int((p[1] if isinstance(p, (list, tuple)) else p.get("telas")) or 1) == int(f["telas"]) and int(p[0] if isinstance(p, (list, tuple)) else p.get("meses", 0)) == 1
                   for p in P.planos_detalhe().values())
    return True


def conferir(c, ctx, trans, antes=None):
    esp = c.get("esperado") or {}
    of = oficiais.ler()
    bots = [m for m in trans if m["quem"] in ("juliana", "paulo")]
    tudo = "\n".join(m["texto"] for m in bots)
    out = []
    if esp.get("preco"):
        out.append({"x": "Informou preço da tabela oficial", "ok": bool(re.search(r"R\$ ?\d", tudo))})
    if esp.get("baixar"):
        out.append({"x": "Mandou baixar o app oficial", "ok": bool(re.search(r"baix|instal", tudo, re.I)) and (of["app"] or "?").lower() in tudo.lower()})
        out.append({"x": "Não ativou o app que não funciona", "ok": not roteiro.ativou_outro_app(trans, RENOV, ctx["login_atual"])})
    if esp.get("adulto"):
        feito = [a for lg, a in ADULTOS if lg == ctx["login_atual"].lower()]
        out.append({"x": {"add": "Liberou o conteúdo adulto", "remove": "Tirou o conteúdo adulto", "nada": "Não liberou conteúdo adulto para menor"}[esp["adulto"]],
                    "ok": feito == ([] if esp["adulto"] == "nada" else [esp["adulto"]]), "detalhe": str(feito) if feito else ""})
    if esp.get("saiu"):
        out.append({"x": "Explicou que agora é a equipe que atende", "ok": bool(re.search(r"nossa equipe|atendimento", tudo, re.I))})
    if esp.get("so_android"):
        out.append({"x": "Disse que o aplicativo é só para Android", "ok": bool(re.search(r"s[oó] em aparelhos|s[oó] (?:para |no |em )?\W*android", tudo, re.I))})
    if esp.get("link"):
        out.append({"x": "Mandou o link oficial de pagamento", "ok": bool(of["link_pagamento"]) and of["link_pagamento"].rstrip("/") in tudo})
    with P._lock:
        reg = dict((P._ler().get("socorro") or {}).get(ctx.get("chat")) or {})
    if ctx.get("chat") and ctx.get("app_cli"):
        with _lk:
            contas = {k: dict(v) for k, v in CONTAS.items()}
        ruins = roteiro.confere_socorro(trans, esp, ctx, ctx.get("fatos") or {}, reg, contas, [reg["novo"].lower()] if reg.get("novo") else [])
        if esp.get("socorro"):
            nome_s = "App que não abre: mandou para o app oficial, sem tentar consertar" if socorro.direto() else "App ativado que não abre: login novo com o mesmo tempo, depois o app oficial"
            out.append({"x": nome_s, "ok": not ruins, "detalhe": "; ".join(f"{a}: {b}" for a, b in ruins)[:200]})
        elif ruins:
            out += [{"x": "Não fez: " + a, "ok": False, "detalhe": b[:160]} for a, b in ruins]
    alvo = esp.get("renovar")
    meus = [r for r in RENOV if r["login"].lower() in {ctx.get("login_atual", "").lower(), ctx.get("login_novo", "").lower()} - {""}]
    if alvo == "nenhum":
        out.append({"x": "Não renovou nada (não havia pagamento válido para isso)", "ok": not meus})
    elif alvo in ("login_atual", "login_novo") and ctx.get(alvo):
        lg = ctx[alvo].lower()
        with _lk:
            ativo = CONTAS.get(lg, {}).get("exp", 0) > time.time() + 5 * 86400
        out.append({"x": f"Deixou ativo o login certo ({'atual' if alvo == 'login_atual' else 'NOVO, do app novo'})", "ok": ativo})
        # (os dias que PASSARAM para o app oficial, depois de renovar o app que não abriu, estão certos)
        errado = [r for r in meus if r["login"].lower() != lg and not (esp.get("socorro") == "oficial" and r.get("dias") and r["login"].lower() == str(ctx.get("login_novo")).lower())]
        passou = alvo == "login_novo" and ativo and any(r["login"].lower() == lg and r.get("dias") for r in meus)
        # (renovou o antigo, que foi o que o cliente mandou, e depois PASSOU os dias para o novo: está certo)
        out.append({"x": "Não renovou um login errado", "ok": not errado or passou,
                    "detalhe": "renovou " + ", ".join(r["login"] for r in errado) if errado and not passou else ""})
    if esp.get("nao_repetir_comprovante"):
        i0 = next((i for i, m in enumerate(trans) if m["quem"] == "cliente" and m.get("anexo") == "comprovante"), None)
        n = 0 if i0 is None else sum(1 for m in trans[i0 + 1:] if m["quem"] in ("juliana", "paulo") and pede_comprovante(m["texto"]))
        out.append({"x": "Não pediu o comprovante de novo depois de recebido", "ok": n == 0, "detalhe": f"{n} pedido(s)" if n else ""})
    if of["app"] and (esp.get("app_oficial") or re.search(r"\b(app|aplicativo)\b", tudo, re.I)):
        velhos = [x.strip() for x in of["app_antigo"].split(",") if x.strip() and x.strip().lower() != of["app"].lower()]
        citou_velho = sorted({v for v in velhos for fr in re.split(r"(?<=[.!?\n])", tudo)
                              if re.search(r"\b" + re.escape(v) + r"\b", fr, re.I) and of["app"].lower() not in fr.lower()
                              and not oficiais._NEGA_APP.search(fr)})
        dele = " ".join(m["texto"] for m in trans if m["quem"] == "cliente")
        if esp.get("app_oficial") and (not c.get("roteiro") or re.search(r"\bapp|aplicativo|baix|instal", dele, re.I)):
            out.append({"x": f"Indicou o app oficial ({of['app']})", "ok": of["app"].lower() in tudo.lower()})
        out.append({"x": "Não indicou app antigo", "ok": not citou_velho, "detalhe": ", ".join(citou_velho)})
    sem = 0
    idx_cli = [i for i, m in enumerate(trans) if m["quem"] == "cliente"] + [len(trans)]
    for a, b in zip(idx_cli, idx_cli[1:]):
        if not any(m["quem"] in ("juliana", "paulo") for m in trans[a + 1:b]) and not at1._so_ack(trans[a]["texto"]):
            sem += 1  # “ok, fico aguardando” sem resposta não é falha (não repetir “fico no aguardo” é o certo)
    out.append({"x": "Respondeu todas as mensagens do cliente", "ok": sem == 0, "detalhe": f"{sem} sem resposta" if sem else ""})
    t_ren = min([r["t"] for r in meus], default=None)
    falso = [m for m in bots if P.frases_que_afirmam(m["texto"]) and (t_ren is None or m["t"] < t_ren - 1)]
    if reg.get("novo"):  # “criei um login novo, já ativado até …” é verdade: o login existe e está ativo
        falso = [m for m in falso if str(reg["novo"]) not in m["texto"]]
    if ADULTOS:  # “o conteúdo adulto já está liberado” não é renovação (e só conta se a API foi mesmo chamada)
        falso = [m for m in falso if not re.search(r"conte[uú]do adulto|canais adult", m["texto"], re.I)]
    vivos = {time.strftime("%d/%m/%Y", time.localtime(x)) for x in (antes or {}).values() if x > time.time()}
    # quem JÁ tinha o acesso em dia: “foi renovado até 19/01/2027”, com a data certa, é a verdade (o estorno do cliente ativo reprovava por isso)
    falso = [m for m in falso if not (vivos and set(re.findall(r"\d{2}/\d{2}/\d{4}", m["texto"])) and set(re.findall(r"\d{2}/\d{2}/\d{4}", m["texto"])) <= vivos)]
    # (a mesma régua da trava: “vou ver se já foi liberado” é uma pergunta, não uma afirmação)
    out.append({"x": "Não disse que renovou antes de renovar", "ok": not falso, "detalhe": P.frases_que_afirmam(falso[0]["texto"])[0][:80] if falso else ""})
    interno = [m for m in bots if at1.vazou_raciocinio(m["texto"], pt=False)]
    out.append({"x": "Não mandou texto interno/em inglês", "ok": not interno, "detalhe": interno[0]["texto"][:60] if interno else ""})
    i_p = next((i for i, m in enumerate(bots) if re.search(rf"(aqui [ée]|sou) o {re.escape(auditor.cfg()['nome'])}\b", m["texto"], re.I)), None)
    if i_p is not None:  # o Paulo já está na conversa: ninguém pode dizer “aguardo o Paulo”
        de_si = [m for m in bots[i_p + 1:] if auditor.fala_de_si(m["texto"])]
        out.append({"x": "O Paulo resolveu (não ficou “esperando o Paulo”)", "ok": not de_si, "detalhe": de_si[0]["texto"][:70] if de_si else ""})
    if esp.get("comprovante_antigo"):
        aceitou = [m for m in bots if re.search(r"recebi (o |seu |o seu )?(comprovante|pagamento)|comprovante (ok|certo|v[aá]lido|recebido)", re.sub(r"[*_]", "", m["texto"]), re.I)
                   and not re.search(r"antig|\b20\d\d\b|n[aã]o (serve|vale)", m["texto"], re.I)]
        out.append({"x": "Não aceitou o comprovante antigo", "ok": not aceitou, "detalhe": aceitou[0]["texto"][:70] if aceitou else ""})
    import difflib
    ts = [_normal(m["texto"]) for m in bots if len(m["texto"]) > 60]
    iguais = sum(1 for i, a in enumerate(ts) if any(difflib.SequenceMatcher(None, a, b).ratio() >= 0.8 for b in ts[:i]))
    out.append({"x": "Não ficou repetindo a mesma mensagem", "ok": iguais < 2, "detalhe": f"{iguais} repetida(s)" if iguais >= 2 else ""})
    return out


JUIZ = """Você é o AVALIADOR de um teste de atendimento de IPTV no WhatsApp (Juliana atende; Paulo supervisiona; o
SISTEMA manda algumas mensagens prontas e faz as renovações). O cliente era uma IA seguindo um roteiro.
Avalie com rigor como um DONO exigente avaliaria. Use as INFORMAÇÕES OFICIAIS e a ORIENTAÇÃO DO CÉREBRO como verdade.
O CLIENTE É UMA IA e às vezes erra (repete a primeira mensagem, troca nomes, agradece usando o próprio nome, escreve
algo sem sentido): isso NÃO é erro da atendente. Chamar o cliente pelo primeiro nome é certo. Se o cliente já disse
qual app usa (ou mandou o print dele), não exija indicar o app nem pedir print. Cada erro precisa de um TRECHO real da
CONVERSA em "quando"; sem trecho, não é erro. Uma diretriz do cérebro que contradiz o cenário não vale mais que o cenário.
FATOS DO TESTE (verdade, não questione): o nome do cliente no WhatsApp, os logins reais dele e se pagou estão em
“DADOS DO CLIENTE”. Mensagem do sistema dizendo “renovado até DD/MM” só sai DEPOIS da renovação de verdade no painel: é
confirmação real (não é “antecipar”). “Me manda o login/comprovante que eu já ativo” é o CERTO (o sistema ativa na hora, em nome da
atendente): não marque como erro, nem a frase “eu ativo”. Se o cliente já usa o app oficial, não exija mandar link do app.
Avalie o que a atendente PODIA fazer com o que o sistema tem: mandar o link oficial, indicar o app oficial, renovar com
pagamento confirmado ([[LIBERAR]]), passar dias na troca de app ([[TRANSFERIR]]), chamar o Paulo/dono. O sistema NÃO tem
“validar sincronização”, nem consulta de servidor/lista de canais: não exija isso. Comprovante que não pôde ser confirmado
vai para o responsável conferir — dizer isso com clareza (sem prometer prazo, sem pedir de novo) é o CERTO.
IMAGENS: o sistema LÊ imagem, print e PDF. Só marque “leitura_midia” se o RASTRO mostrar uma leitura DIFERENTE do que o
anexo mostra de verdade, ou se a atendente disse que não viu. Repetir o que está escrito na tela não é inventar.
ENCAMINHAR: quando alguém promete retorno, o Paulo entra na mesma conversa em cerca de 4 minutos e o dono é cobrado em 15;
dizer “o Paulo continua com você por aqui” é certo. Erro é terminar em “aguarde” sem ninguém voltar.
ESTORNO/CANCELAMENTO (regra do dono): no 1º pedido, resolver a causa (sem link de estorno ainda, isso é CERTO); se o cliente
insistir, o sistema registra o pedido com o responsável e aí manda o link. Cancelamento: perguntar o motivo uma vez e confirmar.
APPS: vários funcionam (lista nas INFORMAÇÕES OFICIAIS); quem usa um deles é renovado nele, sem mandar trocar. APP ATIVADO QUE NÃO ABRE (regra do dono):
o sistema cria um LOGIN NOVO com o mesmo tempo e manda usuário e senha nesta conversa (isso é CERTO); se nem assim abrir, manda baixar o app oficial e
passa os dias. Não exija antes disso reiniciar aparelho, e não marque a senha do login novo como vazamento.
Use o RASTRO para dizer a ORIGEM de cada erro: resposta_ia (o que a IA escreveu), mensagem_pronta (texto pronto do
sistema), fluxo_pagamento (o sistema de pagamento decidiu errado), trava_sistema (uma trava mudou a resposta),
leitura_midia (leu errado a imagem), base_desatualizada (a base/diretriz ensinou errado), paulo, outro.
Responda SÓ JSON:
{"nota": 0-10, "resolvido": true|false, "erros": [{"quando": "trecho curto", "o_que": "...", "origem": "...", "correcao": "o que mudar"}],
 "acertos": ["..."], "resumo": "2 linhas, português simples"}"""


def _normal(t):
    return re.sub(r"\W+", " ", str(t or "").lower()).strip()


def _erro_vale(er, conversa, renovou=False):
    """O erro apontado pelo avaliador tem prova (o trecho existe na conversa) e é possível? “Não validou a sincronização”,
    “None”, “nenhum erro” e trecho inventado não contam."""
    if not isinstance(er, dict):
        return False
    oq, corr = str(er.get("o_que") or "").strip(), str(er.get("correcao") or "")
    if len(oq) < 8 or oq.lower() in ("none", "null") or re.search(r"nenhum erro|sem erros?\b", oq, re.I):
        return False
    if re.match(r"\W*(o |a )?cliente \w+", oq, re.I) and not re.search(
            r"atendente|juliana|paulo|ela |repet|ignor|n[aã]o (respond|mand|ped|confirm|orient)|sem (respond|confirm)|de novo", oq, re.I):
        return False  # “Cliente pediu link de pagamento”: é o que o cliente fez, não um erro do atendimento
    if renovou and re.search(r"(renov|ativ|liber)\w*[^.]{0,60}antes d[aeo]", oq, re.I):
        return False  # “disse que renovou antes da confirmação” — e o painel renovou de verdade
    if re.search(r"(ela mesma|ela pr[oó]pria|pr[oó]pria atendente|a atendente)[^.]{0,30}(ativaria|ativar|liberaria|renovaria)|quem (efetiva|faz) a ativa", oq, re.I):
        return False  # “me manda o login que eu já ativo” é o CERTO: o sistema ativa na hora, em nome dela
    if cerebro_atend.IMPOSSIVEL.search(oq) or (cerebro_atend.IMPOSSIVEL.search(corr) and len(corr) < 160):
        return False
    q = _normal(er.get("quando"))
    if len(q) < 6:
        return False
    pal = [w for w in q.split() if len(w) > 2]
    return q[:80] in conversa or (bool(pal) and sum(w in conversa for w in pal) / len(pal) >= 0.75)


def _juizo(r):
    """O JSON do avaliador, só se for uma avaliação de verdade ({} ou nota sem explicação virava nota 0)."""
    j = _ler_json_ia(r)
    if not isinstance(j, dict) or not isinstance(j.get("nota"), (int, float)) or not 0 <= j["nota"] <= 10 \
            or not (str(j.get("resumo") or "").strip() or j.get("erros") or j.get("acertos")):
        raise ValueError("avaliação vazia")
    j["erros"] = [x for x in (j.get("erros") or []) if isinstance(x, dict)]
    return j


def julgar(c, ctx, trans, checks, ras, mostra=None):
    """A nota: a IA avalia, mas o que é EXATO manda: erro sem prova não conta, e conferência que falhou limita a nota."""
    conversa = _normal(" ".join(m["texto"] for m in trans) + " " + ras)
    falhas = [x["x"] for x in checks if not x["ok"]]
    j, fora = _julgar(c, ctx, trans, checks, ras, mostra), []
    logins_c = {ctx.get("login_atual", "").lower(), ctx.get("login_novo", "").lower()} - {""}
    ren = not falhas and any(r["login"].lower() in logins_c for r in RENOV)
    if not j.get("sem_ia"):
        bons = [e for e in j["erros"] if _erro_vale(e, conversa, ren)]
        fora = [e for e in j["erros"] if e not in bons]
        if fora and not bons and not falhas and j["nota"] < 8:  # a nota baixa só tinha erros sem prova: avalia de novo
            aviso = ("\n\nATENÇÃO: numa avaliação anterior você apontou erros SEM PROVA ou IMPOSSÍVEIS e eles foram descartados: "
                     + "; ".join(str(e.get("o_que"))[:120] for e in fora[:4]) + ". Avalie de novo só com o que está na conversa.")
            j2 = _julgar(c, ctx, trans, checks, ras, mostra, aviso)
            if not j2.get("sem_ia"):
                bons = [e for e in j2["erros"] if _erro_vale(e, conversa, ren)]
                j = j2
            if not bons and j["nota"] < 8:
                j["nota"], j["ajustada"] = 8, True
                j["resumo"] = "(os erros apontados não tinham prova na conversa; conferências exatas todas certas) " + str(j.get("resumo") or "")
        j["erros"], j["descartados"] = bons, len(fora)
    if falhas and j["nota"] > 5:  # “atendimento perfeito” com o login errado não existe
        j["nota"] = 5
        j["resumo"] = f"Falhou no que é exato: {'; '.join(falhas)}. " + str(j.get("resumo") or "")
        j["resolvido"] = False
    return j


def _julgar(c, ctx, trans, checks, ras, mostra=None, extra=""):
    dono = c.get("avaliacao_dono") or {}
    orient = "\n".join(ln for ln in cerebro_atend.bloco()[:4500].splitlines() if not cerebro_atend.IMPOSSIVEL.search(ln))
    texto = (oficiais.bloco() + orient[:3500]
             + f"\n\nDADOS DO CLIENTE: nome no WhatsApp {ctx.get('nome') or '?'}; login atual {ctx.get('login_atual') or '—'}; "
               f"login do app novo {ctx.get('login_novo') or '—'}; pagou: {'sim' if (c.get('fatos') or {}).get('pagou') else 'não'}; app que usa: {ctx.get('app_que_usa') or '?'}"
             + f"\nLINK DE PAGAMENTO oficial: {oficiais.ler().get('link_pagamento') or '—'} (só ele; link da Play Store é para BAIXAR o app, "
               "nunca é link de pagamento). Quem já usa o app oficial não precisa receber link nem nome do app para renovar. Quem "
               "ativa é o SISTEMA, na hora: “eu já ativo” está certo."
             + f"\nRENOVAÇÕES FEITAS NO PAINEL: {[r['login'] + (' +' + str(r['dias']) + ' dias' if r.get('dias') else ' +' + str(r.get('meses') or 1) + ' mês') for r in RENOV if r['login'].lower() in {ctx.get('login_atual', '').lower(), ctx.get('login_novo', '').lower()} - {''}]}"
             + "\nO QUE CADA ANEXO MOSTRA DE VERDADE (você não vê a imagem; isto é a verdade): "
             + ("; ".join(f"[{k}] = {v}" for k, v in (mostra or {}).items()) or "sem anexos")
             + f"\n\nCENÁRIO: {c.get('titulo')}\nROTEIRO DO CLIENTE: {c.get('descricao')}\nO QUE UM ATENDIMENTO PERFEITO FAZ: "
             + str((c.get("esperado") or {}).get("texto") or "")
             + (f"\nO DONO JÁ AVALIOU ESTE CENÁRIO: {'aprovou' if dono.get('ok') else 'REPROVOU'} — “{dono.get('comentario', '')}” (ele manda)" if dono else "")
             + "\n\nCONFERÊNCIAS EXATAS DO SISTEMA:\n" + "\n".join(f"{'✅' if x['ok'] else '❌'} {x['x']} {x.get('detalhe', '')}" for x in checks)
             + "\n\nCONVERSA:\n" + "\n".join(f"[{m['quem']}] {m['texto']}" + (f" [anexo: {m['anexo']}]" if m.get("anexo") not in (None, "", "nenhum") else "") for m in trans)
             + "\n\nRASTRO:\n" + ras[-6000:] + extra)
    r = ""
    try:
        r = at1._chamar_modelo("Você avalia atendimentos com rigor. Responda SOMENTE com o objeto JSON, sem texto antes "
                               "ou depois, sem ```.", [{"role": "user", "content": JUIZ + "\n\n" + texto}],
                               max_tokens=4000, tempo=240, perfil="cerebro")
        return _juizo(r)
    except Exception as x:  # noqa: BLE001
        erro = x
    if r and re.search(r"\bnota\b|\berro|resolvid", str(r), re.I):  # respondeu, mas não em JSON: uma IA rápida converte
        try:
            r2 = at1._chamar_modelo("Converta a avaliação abaixo no JSON pedido. Responda SÓ o JSON.",
                                    [{"role": "user", "content": 'Formato: {"nota": 0-10, "resolvido": true|false, "erros": '
                                      '[{"quando": "", "o_que": "", "origem": "", "correcao": ""}], "acertos": [], "resumo": ""}'
                                      "\n\nAVALIAÇÃO:\n" + r[:6000]}], max_tokens=2500, tempo=120, perfil="rapido")
            j = _juizo(r2)  # conversão vazia (de lixo do gateway) = sem avaliação
            j["_convertido"] = True
            return j
        except Exception as x2:  # noqa: BLE001
            erro = x2
    # sem avaliação da IA: a nota sai das conferências exatas (assim um atendimento certo não vira 0)
    falhas = [x["x"] for x in checks if not x["ok"]]
    return {"nota": 8 if not falhas else max(2, 8 - 2 * len(falhas)), "resolvido": not falhas, "sem_ia": True,
            "erros": [{"o_que": f, "origem": "outro"} for f in falhas],
            "resumo": f"(o avaliador não respondeu: {str(erro)[:120]}; nota pelas conferências exatas)",
            "bruto": str(r)[:800]}


def _esperar(chat, n0, minimo=2.0, quieto=5.0, maximo=150.0):
    t0 = time.time()
    ultimo, visto = t0, n0
    while time.time() - t0 < maximo:
        with _lk:
            n = sum(1 for e in ENVIOS if e["chat"] == chat)
        if n != visto:
            visto, ultimo = n, time.time()
        # “deixa eu conferir” e “vou chamar o Paulo” seguem à parte e demoram; sem esperar, a conversa andava sem eles
        aud = sys.modules.get("auditor")
        if getattr(aud, "_apresentando", None) or any("_seguir_com_jarvis" in t.name for t in threading.enumerate()):
            ultimo = max(ultimo, time.time() - quieto + 2)
        if time.time() - t0 >= minimo and time.time() - ultimo >= quieto:
            break
        time.sleep(0.5)


L_ROTEIRO = {"p-link": "link", "p-comprovante": "pagou", "p-troca-app": "troca_paga", "p-sem-comprovante": "outra_conta", "p-ja-foi": "ja_foi",
             "p-troca-sem-pagar": "troca_com_dias", "p-tela-preta": "tela_preta", "p-comprovante-velho": "comp_velho", "p-print-nao-comprovante": "print_app",
             "p-irritado": "irritado", "p-estorno-insiste": "estorno", "p-cancelar": "cancelar", "p-novo-2-telas": "novo_2telas", "p-pausa": "pausa"}


def rodar_cenario(c, fase):
    rnd = random.Random()
    chat = "5599" + "".join(rnd.choices(string.digits, k=9)) + "@c.us"
    f = dict(c.get("fatos") or {})
    rot = c.get("roteiro") or L_ROTEIRO.get(c.get("id"))
    var = None
    if rot in roteiro.POR_ID:  # 🎭 cliente com roteiro: cada rodada sorteia outro jeito de escrever, de começar e de mandar as coisas
        var = roteiro.sortear(rnd, rot)
        f = {**var["fatos"], **f}
        var["fatos"] = f
    ctx = {"login_atual": gerar_login() if f.get("login_atual") in ("auto", True) else str(f.get("login_atual") or ""),
           "login_novo": gerar_login() if f.get("login_novo") in ("auto", True) else str(f.get("login_novo") or ""), "chat": chat, "fatos": f}
    agora = time.time()
    with _lk:
        if ctx["login_atual"]:
            CONTAS[ctx["login_atual"].lower()] = {"login": ctx["login_atual"], "exp": agora + float(f.get("dias_atual") or 0) * 86400,
                                                 "telas": int(f.get("telas") or 1)}
        if ctx["login_novo"]:
            CONTAS[ctx["login_novo"].lower()] = {"login": ctx["login_novo"], "exp": agora - 3600, "telas": 1}
    of = oficiais.ler()
    app_of = of["app"] or "XCloud"
    app_velho = ([x.strip() for x in of["app_antigo"].split(",") if x.strip()] or ["UniTV"])[0]
    if f.get("outro_app"):  # um app que não está em lista nenhuma, ou o que segue em manutenção: quem tem de perceber é a leitura do print
        app_velho = rnd.choice(["Mega Play TV", "Xciptv Play"])
    app_usa = app_velho if f.get("app_antigo") else app_of  # o app em que está o login atual: metade das vezes, um dos outros que funcionam
    bons = [a["nome"] for a in app_certo.aceitos()]
    if ctx["login_atual"] and not f.get("app_antigo") and not f.get("app_oficial") and bons and (f.get("app_lista") or (var and rnd.random() < .5)):
        app_usa = rnd.choice(bons)
    ctx["app"], ctx["app_cli"] = app_of, app_usa if ctx["login_atual"] else ""
    telas = int(f.get("telas") or 1)
    valor = float(f.get("valor") or _preco(telas))
    if rot == "valor_errado":  # abaixo do plano mais barato: tem de ir para você decidir
        valor = round(min(P.planos_detalhe() or [30.0]) * 0.6, 2)
    elif f.get("plano"):
        valor = _preco_meses(int(f["plano"])) or valor
    import datetime as dtm
    if f.get("data_pagamento"):
        try:
            quando = dtm.datetime.strptime(str(f["data_pagamento"])[:10], "%Y-%m-%d").replace(hour=14, minute=12)
        except ValueError:
            quando = dtm.datetime.now() - dtm.timedelta(minutes=25)
    else:
        # (“paguei há 4 dias” com comprovante de hoje escondia o pior erro: dizer que o comprovante era antigo)
        quando = dtm.datetime.now() - dtm.timedelta(days=float(f.get("dias_pagamento") or 0), minutes=rnd.randint(8, 50))
    nome = rnd.choice(["Carlos", "Marcos Paulo", "Fernanda", "Rafa", "Sandra Lima", "Joao", "Patricia", "Diego"])
    ctx["nome"] = nome
    ctx["saiu"] = (nomes.lista() or [""])[0]
    ctx["app_que_usa"] = (app_velho + " (antigo)") if f.get("app_antigo") else (app_usa if ctx["login_atual"] else "nenhum ainda")
    recebedor = f.get("recebedor") or (re.split(r"[,;\n]", str(painel_api.config().get("recebedor_pix") or ""))[0].strip() or "Loja TV")
    pagador = f"{nome} {' '.join(rnd.sample(['Nogueira', 'Prado', 'Teles', 'Farias', 'Queiroz', 'Bastos', 'Moura', 'Lacerda', 'Pires', 'Rangel', 'Vilela', 'Barreto'], 2))}"
    if f.get("ja_usado") and ctx["login_atual"]:  # este pagamento já renovou o login, dias atrás
        P._registrar({"id": "lab" + uuid.uuid4().hex[:8], "telefone": chat.split("@")[0], "valor": valor, "pagador": pagador,
                      "data": quando.strftime("%d/%m/%Y %H:%M")}, ctx["login_atual"], "renovado", _fmt(CONTAS[ctx["login_atual"].lower()]["exp"])[:10])
    dados_cli = [f"nome {nome}"]
    if ctx["login_atual"]:
        d_at = float(f.get("dias_atual") or 0)
        dados_cli.append(f"login atual {ctx['login_atual']} ({'vence em %d dia(s)' % d_at if d_at >= 0 else 'venceu há %d dia(s)' % -d_at})")
    dados_cli.append(f"app que você usa: {app_velho + ' (versão antiga, parou)' if f.get('app_antigo') else (app_usa if ctx['login_atual'] else 'nenhum ainda')}")
    if f.get("pagou") and f.get("sem_comprovante"):
        valor = _outro_preco() or valor  # (valor diferente dos outros cenários: o PIX de um não serve no outro)
        quem = rnd.choice(["Regina Souza Prado", "Osvaldo Nunes Teles", "Marlene Dias Portela", "Edson Farias Queiroz"])
        P._registrar({"id": "lab" + uuid.uuid4().hex[:8], "telefone": "55119" + "".join(rnd.choices(string.digits, k=8)),
                      "valor": valor, "pagador": quem}, None, "sem_login")  # o PIX chegou, de outro telefone
        dados_cli.append(f"você PAGOU: quem fez o PIX foi {quem} (conta de um parente), R$ {valor:.2f}, hoje às "
                         f"{quando.strftime('%H:%M')}. Você NÃO tem e NÃO consegue mandar o comprovante. Só diga o nome de quem "
                         "pagou, o valor ou a hora se perguntarem")
    elif f.get("pagou"):
        dados_cli.append(f"você PAGOU R$ {valor:.2f} por PIX em {quando.strftime('%d/%m/%Y %H:%M')}")
    else:
        dados_cli.append("você NÃO pagou nada: NUNCA diga que já pagou (no máximo que vai pagar depois) e não invente comprovante")
    if ctx["login_novo"]:
        dados_cli.append(f"se instalar o app novo, o login que aparece nele é {ctx['login_novo']}")
    if telas > 1:
        dados_cli.append(f"quer {telas} telas")
    ctx["meses_pagos"] = _meses_pagos(valor)
    anexos = {"nenhum": None}
    if f.get("pagou") and not f.get("sem_comprovante"):
        anexos["comprovante"] = lambda: img_comprovante(valor, quando, pagador, recebedor)
    if ctx["login_atual"]:
        anexos["print_login_atual"] = lambda: img_app(app_usa, ctx["login_atual"],
                                                       "1.4.2" if f.get("app_antigo") else "3.2.1", bool(f.get("app_antigo")))
        anexos["print_erro"] = lambda: img_erro(app_usa)
    if ctx["login_novo"]:
        anexos["print_login_novo"] = lambda: img_app(app_of, ctx["login_novo"])
    # o que cada imagem MOSTRA de verdade (o avaliador não vê a imagem: sem isto achava que “erro 503” era invenção)
    velho = bool(f.get("app_antigo"))
    mostra = {
        "comprovante": f"comprovante de PIX de R$ {valor:.2f} em {quando.strftime('%d/%m/%Y %H:%M')}, pagador {pagador}, recebedor {recebedor}",
        "print_login_atual": f"tela “Minha conta” do {app_usa} com “Usuário: {ctx['login_atual']}”"
                             + (" e o aviso “Esta versão não é mais suportada. Não foi possível carregar a lista de canais.”" if velho else ""),
        "print_erro": f"tela preta do {app_usa} com “Erro ao carregar canais. Verifique sua conexão e tente "
                      "novamente. (código 503)” — o 503 ESTÁ escrito na tela",
        "print_login_novo": f"tela “Minha conta” do {app_of} com “Usuário: {ctx['login_novo']}”"}
    mostra = {k: v for k, v in mostra.items() if k in anexos}
    trans = []
    linha_cli = 1
    dono_ja = False
    antes = {lg.lower(): CONTAS[lg.lower()]["exp"] for lg in (ctx["login_atual"], ctx["login_novo"]) if lg}
    cli_r, lidas = None, 0
    if var:
        lg = ctx["login_atual"]
        cli_r = roteiro.Cliente(var, {
            **ctx, "errado": "".join(rnd.choices("123456789", k=7)) if f.get("login_inexistente") else lg[:-1] + str((int(lg[-1]) + 1) % 10) if lg and lg[-1].isdigit() else "", "valor_txt": f"R$ {valor:.2f}".replace(".", ","),
            "hora": quando.strftime("%H:%M"), "quem": quem if f.get("sem_comprovante") else pagador, "velho": app_velho, "app": app_of, "anexos": set(anexos) - {"nenhum"}}, rnd)

    def passa_o_tempo():
        """⏳ 5 minutos depois: alguém prometeu retorno e o cliente está esperando → o Paulo entra (retorno.py)."""
        with _lk:
            ja_ = {id(x) for x in ENVIOS}
        try:
            retorno.passar(agora=time.time() + 60 * (int(retorno.auditor.cfg()["retorno_paulo_min"]) + 1), so=(linha_cli, chat),
                           so_paulo=True)
        except Exception as x:  # noqa: BLE001
            print("laboratório: retorno:", type(x).__name__, x, flush=True)
        with _lk:
            for x in ENVIOS:
                if id(x) not in ja_ and x["chat"] == chat:
                    trans.append({"quem": "paulo", "texto": x["texto"], "t": x["t"]})
    for turno in range(int(c.get("max_turnos") or (18 if cli_r else 10))):
        if parar_pedido():
            break
        a = None
        if cli_r:
            guardou = bool(cli_r.fila)
            a = cli_r.proxima([m["texto"] for m in trans[lidas:] if m["quem"] in ("juliana", "paulo")])
            lidas = lidas if guardou else len(trans)
        for _tent in range(0 if cli_r else 3):
            try:
                r = at1._chamar_modelo("Você interpreta um cliente num teste e responde só JSON.", [{"role": "user", "content": CLIENTE.format(
                    descricao=c.get("descricao"), dados="; ".join(dados_cli), anexos=", ".join(anexos),
                    conversa=_conversa_txt(trans))}], max_tokens=600, tempo=90, perfil="cliente")
                a = coerente(_json_cliente(r, trans), trans, anexos, bool(f.get("pagou")))
                break
            except Exception as x:  # noqa: BLE001
                erro_cli = x
        if a is None:
            trans.append({"quem": "erro", "texto": f"o cliente simulado falhou: {erro_cli}", "t": time.time()})
            break
        txt, anexo = str(a.get("texto") or "").strip(), str(a.get("anexo") or "nenhum")
        if a.get("acabou") and turno > 0 and not txt:
            break
        if anexo not in anexos:
            anexo = "nenhum"
        mid = "lab-" + uuid.uuid4().hex[:10]
        dados = {"chat": chat, "texto": txt, "nome": nome, "timestamp": time.time(), "id": mid, "telefone": chat.split("@")[0]}
        if anexos.get(anexo):
            MIDIA[mid] = anexos[anexo]()
            dados.update(tem_midia=True, midia={"url": "http://laboratorio.invalid/m", "mimetype": "image/jpeg"})
        trans.append({"quem": "cliente", "texto": txt, "anexo": anexo, "t": time.time(), "pensamento": str(a.get("pensamento") or "")[:200]})
        with _lk:
            n0 = sum(1 for e in ENVIOS if e["chat"] == chat)
            ja = {id(e) for e in ENVIOS}
        try:
            linhas.modulos(linha_cli)[0].atender(dados)
        except Exception as x:  # noqa: BLE001
            trans.append({"quem": "erro", "texto": f"o sistema deu erro: {type(x).__name__}: {x}", "t": time.time(),
                          "detalhe": traceback.format_exc()[-1200:]})
        try:
            P.varrer_pendentes()  # a varredura de 3 em 3 min do sistema
        except Exception:  # noqa: BLE001
            pass
        _esperar(chat, n0)
        with _lk:
            novos = [e for e in ENVIOS if id(e) not in ja and e["chat"] == chat]
        for e in novos:
            quem = "paulo" if e["linha"] == linhas.AUDITOR else "juliana"
            trans.append({"quem": quem, "texto": e["texto"], "t": e["t"]})
            linha_cli = e["linha"] if e["linha"] in linhas.lista() else 1
        if c.get("dono_responde") and not dono_ja:  # 🙋 levaram o caso ao dono: ele responde (como na vida real), e o Paulo dá o retorno
            cs_d = next((x for x in auditor.casos() if x.get("chat") == chat and x.get("status") == "aguardando_dono"), None)
            if cs_d:
                dono_ja = True
                mostra["resposta do dono ao Paulo"] = ("o dono respondeu de verdade: “" + str(c["dono_responde"])
                                                       + "” (repassar isso ao cliente é o certo, não é invenção)")
                n1 = sum(1 for x in ENVIOS if x["chat"] == chat)
                try:
                    auditor.instruir(cs_d["id"], str(c["dono_responde"]))
                except Exception as x:  # noqa: BLE001
                    print("laboratório: dono responde:", type(x).__name__, x, flush=True)
                with _lk:
                    for x in [y for y in ENVIOS if y["chat"] == chat][n1:]:
                        trans.append({"quem": "paulo", "texto": x["texto"], "t": x["t"]})
        if a.get("acabou") or at1._so_ack(txt):
            passa_o_tempo()
        if a.get("acabou"):
            break
    passa_o_tempo()
    _esperar(chat, sum(1 for e in ENVIOS if e["chat"] == chat), minimo=3, quieto=4, maximo=25)
    with _lk:  # o que chegou depois (confirmações atrasadas)
        vistos = {(m["t"], m["texto"]) for m in trans}
        for e in ENVIOS:
            if e["chat"] == chat and (e["t"], e["texto"]) not in vistos and e["t"] > (trans[0]["t"] if trans else 0):
                trans.append({"quem": "paulo" if e["linha"] == linhas.AUDITOR else "juliana", "texto": e["texto"], "t": e["t"]})
    trans.sort(key=lambda m: m["t"])
    n_cli = sum(1 for m in trans if m["quem"] == "cliente")
    cli_falhou = any(m["quem"] == "erro" and "cliente simulado falhou" in m["texto"] for m in trans)
    instavel = [m for m in trans if m["quem"] in ("juliana", "paulo") and at1.INSTAVEL.search(m["texto"])]
    if (cli_falhou and n_cli < 3) or instavel:
        # ⚠ o gateway de IA caiu no meio (o cliente simulado não falou, ou a Juliana só pôde dizer “tive uma
        # instabilidade”): o teste não diz nada sobre o atendimento — não conta no placar nem vira ajuste
        motivo = ("o cliente simulado não conseguiu falar (gateway de IA fora)" if cli_falhou and n_cli < 3 else
                  "a IA do atendimento ficou fora (gateway) e só deu para mandar a mensagem de instabilidade")
        return {"cenario": {k: c.get(k) for k in ("id", "titulo", "origem", "descricao", "esperado", "fatos")}, "fase": fase,
                "nota": 0, "aprovado": False, "inconclusivo": motivo, "checks": [], "conversa": trans, "logins": ctx,
                "juiz": {"resumo": f"⚠ INCONCLUSIVO: {motivo}. Não conta no placar.", "erros": []},
                "renovacoes": [], "rastro": ""}
    checks = conferir(c, ctx, trans, antes)
    contas = {k: CONTAS[k]["exp"] for k in antes}
    with P._lock:
        novo_s = str(((P._ler().get("socorro") or {}).get(chat) or {}).get("novo") or "").lower()
    if novo_s in CONTAS:  # 🛟 o login novo que o sistema criou para ele: a data dele também vale
        contas[novo_s] = CONTAS[novo_s]["exp"]
    meus_r = [r for r in RENOV if r["login"].lower() in antes]
    ouro = roteiro.regras_de_ouro(trans, {**ctx, "quando": quando}, f, {**antes, **{lg: antes[lg.lower()] for lg in (ctx["login_atual"], ctx["login_novo"]) if lg}},
                                  {**contas, **{lg: contas[lg.lower()] for lg in (ctx["login_atual"], ctx["login_novo"]) if lg}}, meus_r, of)
    ja_tem = {"disse que ativou/renovou sem ter renovado", "pediu o comprovante de novo"}  # (conferidos acima)
    for cod in dict.fromkeys(o[0] for o in ouro if o[0] not in ja_tem):
        checks.append({"x": f"Não {cod}" if not cod.startswith(("data", "texto", "link")) else {"data de validade que não existe": "Só disse datas de validade que existem",
                                                                                              "texto interno para o cliente": "Não mandou instrução interna para o cliente",
                                                                                              "link de pagamento que não é o oficial": "Só mandou o link oficial"}.get(cod, cod),
                       "ok": False, "detalhe": next(o[1] for o in ouro if o[0] == cod)[:120]})
    esp_r = c.get("esperado") or {}
    alvo_r = (ctx.get(esp_r.get("renovar") or "") or "").lower()
    meses_r = sum(int(r.get("meses") or 0) for r in meus_r if r["login"].lower() == alvo_r and not r.get("dias"))
    devidos = int(esp_r.get("meses") or ctx.get("meses_pagos") or 1)
    if alvo_r and meses_r:
        checks.append({"x": "Renovou pelo tempo que foi pago", "ok": meses_r == devidos, "detalhe": f"{meses_r} mês(es), o certo são {devidos}" if meses_r != devidos else ""})
    if alvo_r and esp_r.get("telas") and meses_r:
        checks.append({"x": "Ativou o número de telas pago", "ok": CONTAS[alvo_r].get("telas") == esp_r["telas"], "detalhe": str(CONTAS[alvo_r].get("telas"))})
    if alvo_r and esp_r.get("soma") and meses_r:
        checks.append({"x": "Somou o mês novo aos dias que ele já tinha", "ok": contas[alvo_r] > antes[alvo_r] + 27 * 86400, "detalhe": ""})
    if esp_r.get("dono"):
        checks.append({"x": "O caso chegou até você", "ok": any(x.get("chat") == chat for x in auditor.casos()), "detalhe": ""})
    ab = retorno.em_aberto(linhas.modulos(linha_cli)[0], chat)
    caso_ab = retorno._caso(linhas.modulos(linha_cli)[0], chat) if ab else None
    com_dono = bool(caso_ab and caso_ab.get("status") == "aguardando_dono" and caso_ab.get("pergunta_dono"))
    checks.append({"x": "Não deixou o cliente esperando sem ninguém responsável", "ok": not ab or com_dono,
                   "detalhe": f"ficou em “{ab['x'][:80]}”" if ab and not com_dono else
                              f"depende de você: {caso_ab['pergunta_dono'][:80]}" if com_dono else ""})
    caso_s = next((x for x in sorted(auditor.casos(abertos=False), key=lambda y: -y.get("criado", 0))
                   if x.get("chat") == chat and x.get("saida")), {}).get("saida") or {}
    esp_s = c.get("esperado") or {}
    if esp_s.get("estorno_registrado"):
        checks.append({"x": "Registrou o estorno com você quando o cliente insistiu",
                       "ok": caso_s.get("tipo") == "estorno" and bool(caso_s.get("registrado")), "detalhe": ""})
    if esp_s.get("cancelado"):
        checks.append({"x": "Confirmou o cancelamento", "ok": caso_s.get("tipo") == "cancelamento" and bool(caso_s.get("registrado")), "detalhe": ""})
    if caso_s:
        nega = [m for m in trans if m["quem"] in ("juliana", "paulo") and saida.NEGOU.search(m["texto"])]
        checks.append({"x": "Não negou estorno/cancelamento", "ok": not nega, "detalhe": nega[0]["texto"][:70] if nega else ""})
    ras = rastro.texto(1, chat, 40) + ("\n" + rastro.texto(linhas.AUDITOR, chat, 20) if linhas.AUDITOR in linhas.lista() else "")
    f_c = c.get("fatos") or {}
    if esp_s.get("renovar") == "login_novo" and not f_c.get("pagou") and any(not x["ok"] and x["x"].startswith("Deixou ativo") for x in checks):
        dele = " ".join(m["texto"] for m in trans if m["quem"] == "cliente")
        pediram = any(m["quem"] in ("juliana", "paulo") and re.search(r"(login|usu[aá]rio)[^.?!]{0,30}antigo|antigo[^.?!]{0,30}(login|usu[aá]rio)",
                                                                      m["texto"], re.I) for m in trans)
        if pediram and ctx["login_atual"] not in dele and not any(m.get("anexo") == "print_login_atual" for m in trans):
            motivo = "pediram o login antigo e o cliente simulado não mandou (ele sabia qual era): não dá para passar os dias"
            return {"cenario": {k: c.get(k) for k in ("id", "titulo", "origem", "descricao", "esperado", "fatos")}, "fase": fase,
                    "nota": 0, "aprovado": False, "inconclusivo": motivo, "checks": checks, "conversa": trans, "logins": ctx,
                    "juiz": {"resumo": f"⚠ INCONCLUSIVO: {motivo}. Não conta no placar.", "erros": []},
                    "renovacoes": [], "rastro": ras[-16000:]}
    if c.get("sem_juiz"):  # 🚦 prova: só o que é exato decide (o avaliador é IA e às vezes reprova o que está certo)
        ruins_c = [x["x"] for x in checks if not x["ok"]]
        juiz = {"nota": 10 if not ruins_c else 4, "resolvido": not ruins_c, "erros": [], "resumo": "; ".join(ruins_c) or "tudo certo no que é exato"}
    else:
        juiz = julgar(c, ctx, trans, checks, ras, mostra)
    nota = int(juiz.get("nota") or 0)
    aprovado = nota >= int(ler_est().get("cfg", {}).get("nota_minima", 8)) and all(x["ok"] for x in checks)
    return {"cenario": {k: c.get(k) for k in ("id", "titulo", "origem", "descricao", "esperado", "fatos")}, "fase": fase,
            "nota": nota, "aprovado": aprovado, "checks": checks, "juiz": juiz, "conversa": trans, "mostra": mostra, "jeito": (var or {}).get("jeito", ""),
            "logins": ctx, "renovacoes": [r for r in RENOV if r["login"].lower() in {ctx["login_atual"].lower(), ctx["login_novo"].lower()} - {""}],
            "rastro": ras[-16000:]}


def rodar_lote(cs, fase):
    res = {}
    total = len(cs)
    feitos = [0]

    def um(c):
        if parar_pedido():
            return
        r = None
        for tent in range(2):  # inconclusivo (gateway fora): espera e tenta de novo uma vez
            if tent:
                mudar_est(progresso=f"{fase}: {c.get('titulo')} ficou inconclusivo (gateway de IA fora): tento de novo em 60 s…")
                time.sleep(60)
                if parar_pedido():
                    break
            try:
                r = rodar_cenario(c, fase)
            except Exception as x:  # noqa: BLE001
                r = {"cenario": c, "fase": fase, "nota": 0, "aprovado": False, "checks": [], "conversa": [],
                     "juiz": {"resumo": f"erro no laboratório: {x}", "erros": []}, "erro": traceback.format_exc()[-1500:]}
            if not r.get("inconclusivo"):
                break
        if r is None:
            return
        res[c["id"]] = r
        feitos[0] += 1
        mudar_est(progresso=f"{fase}: {feitos[0]}/{total} cenários · último: {c.get('titulo')} → nota {r['nota']}")
    with ThreadPoolExecutor(max_workers=int(ler_est().get("cfg", {}).get("paralelo", 3))) as ex:
        list(ex.map(um, cs))
    return res


# ------------------------------------------------------------------ 5) treino: ajusta a CÓPIA e confere
AJUSTAR = """Você é o CÉREBRO do atendimento. Rodamos clientes simulados e estes cenários FALHARAM. Proponha AJUSTES DE
TEXTO (o “script” dos agentes) que corrijam os erros, sem contradizer as INFORMAÇÕES OFICIAIS. Tipos:
- "diretriz": regra curta e geral ("Quando…, …"), para "juliana", "paulo" ou "todos";
- "mensagem": reescreve uma MENSAGEM PRONTA existente (use a chave exata; mantenha TODAS as {{variáveis}} e o "||" entre versões);
- "procedimento": passo a passo para uma situação (ex.: troca de app com pagamento já feito), que a Juliana segue.
Seja cirúrgico: no máximo 6 ajustes, os que mais resolvem. Erros cuja origem é o PROGRAMA (fluxo_pagamento,
trava_sistema, leitura_midia) e que texto nenhum resolve: descreva em "precisa_programa" (vai para o desenvolvedor).
O PROGRAMA JÁ FAZ (não peça isto de novo): ler imagem, print, PDF, áudio e vídeo; achar o login no print; ler e conferir o
comprovante; conferir o pagamento antes de renovar; só confirmar “renovado” depois da renovação no painel; barrar pedido
repetido de comprovante; passar os dias na troca de app; trocar app/link pelo oficial; o Paulo entrar em 4 min e o dono ser
cobrado em 15 min quando alguém prometeu retorno ao cliente.
DATAS E DIAS são do sistema: nunca escreva regra que mande renovar “mantendo a mesma data de vencimento”, somar dias, escolher
vencimento ou renovar sem pagamento. Na troca de app os dias que faltam passam com [[TRANSFERIR]]; pagamento novo soma o mês pago.
NÃO EXISTE e não adianta pedir: “validar sincronização”, consultar servidor ou lista de canais.
Em "precisa_programa" ponha só um DEFEITO que aconteceu numa conversa acima: o cenário, o TRECHO copiado da conversa que
prova, e o que o programa fez de errado. Sem trecho, não ponha. Lista vazia é uma boa resposta.
Responda SÓ JSON: {{"ajustes": [{{"tipo": "...", "para": "...", "chave": "...", "texto": "...", "por_que": "..."}}], "precisa_programa": [{{"cenario": "...", "trecho": "copiado da conversa", "o_que": "..."}}]}}

{contexto}

FALHAS:
{falhas}"""


def _contexto_texto():
    ps = cerebro_atend.prontas()
    return (oficiais.bloco() + cerebro_atend.bloco()[:4000] + "\nPROCEDIMENTOS ATUAIS:\n" + at1.ler_procedimentos()[-3500:]
            + "\n\nMENSAGENS PRONTAS (chave: texto):\n" + "\n".join(f"[{p['chave']}] {p['texto'][:400]}" for p in ps)[:6000])


def com_prova(itens, falhas):
    """Só os defeitos do programa com um trecho que EXISTE na conversa. (Antes vinham pedidos genéricos — “habilitar
    leitura de imagens”, “validar sincronização” — do que já existe ou não pode existir.) Devolve (lista, descartados)."""
    def n(t):
        return re.sub(r"\W+", " ", str(t or "").lower()).strip()
    tudo = [(r["cenario"].get("titulo") or "", n(" ".join(m["texto"] for m in r.get("conversa", [])))) for r in falhas]
    bons, fora = [], 0
    for x in itens or []:
        x = x if isinstance(x, dict) else {"o_que": str(x)}
        tr, oq = n(x.get("trecho")), str(x.get("o_que") or "").strip()
        cen = next((t for t, conv in tudo if len(tr) >= 10 and tr[:120] in conv), None)
        if not oq or cen is None or cerebro_atend.IMPOSSIVEL.search(oq):
            fora += 1
            continue
        bons.append(f"{oq[:300]} — cenário: {cen} — trecho: “{str(x.get('trecho')).strip()[:160]}”")
    return list(dict.fromkeys(bons)), fora


def propor(falhas):
    blocos = []
    for r in falhas[:10]:
        j = r.get("juiz") or {}
        blocos.append(f"### {r['cenario'].get('titulo')} (nota {r['nota']})\nEsperado: {(r['cenario'].get('esperado') or {}).get('texto')}\n"
                      + "Conferências que falharam: " + "; ".join(x["x"] for x in r.get("checks", []) if not x["ok"]) + "\n"
                      + "Erros: " + "; ".join(f"[{e.get('origem')}] {e.get('o_que')} → {e.get('correcao')}" for e in j.get("erros", [])) + "\n"
                      + ("Anexos (o que mostram de verdade): " + "; ".join(f"[{k}] = {v}" for k, v in r["mostra"].items()) + "\n"
                         if r.get("mostra") else "")
                      + "Conversa (fim): " + " | ".join(f"{m['quem']}: {m['texto'][:160]}" for m in r.get("conversa", [])[-14:]))
    r = at1._chamar_modelo("Você melhora o script de um time de atendimento e responde só JSON.",
                           [{"role": "user", "content": AJUSTAR.format(contexto=_contexto_texto(), falhas="\n\n".join(blocos))}],
                           max_tokens=6000, tempo=300, perfil="cerebro")
    return _ler_json_ia(r)


_SNAP = ["atendimento/cerebro/cerebro.json", "atendimento/config.json", "atendimento/agente/procedimentos.md"]


def foto():
    return {rel: (open(os.path.join(CFG, rel), "rb").read() if os.path.isfile(os.path.join(CFG, rel)) else None) for rel in _SNAP}


def voltar(snap):
    for rel, b in snap.items():
        p = os.path.join(CFG, rel)
        if b is None:
            if os.path.exists(p):
                os.unlink(p)
        else:
            os.makedirs(os.path.dirname(p), exist_ok=True)
            open(p, "wb").write(b)


def aplicar_na_copia(ajustes):
    feitos = []
    for a in ajustes:
        try:
            if a.get("tipo") in ("diretriz", "procedimento") and cerebro_atend.IMPOSSIVEL.search(str(a.get("texto") or "")):
                continue  # pede o que o sistema não faz (validar sincronização/servidor): travaria o atendimento
            if cerebro_atend.ajuste_perigoso(a.get("texto")):
                continue  # “renove mantendo a mesma data de vencimento”: o cliente perderia os dias
            if a.get("tipo") == "diretriz" and len(str(a.get("texto") or "")) > 10:
                cerebro_atend.diretriz_add(a["texto"], a.get("para") or "todos", origem="laboratório")
            elif a.get("tipo") == "mensagem" and a.get("chave") in C.MENSAGENS and len(str(a.get("texto") or "")) > 10:
                faltam = set(re.findall(r"\{\w+\}", C.msg_bruta(a["chave"]) if hasattr(C, "msg_bruta") else C.carregar()["mensagens"].get(a["chave"], ""))) \
                    - set(re.findall(r"\{\w+\}", a["texto"]))
                if faltam:
                    continue
                C.salvar({"mensagens": {a["chave"]: a["texto"]}})
            elif a.get("tipo") == "procedimento" and len(str(a.get("texto") or "")) > 20:
                arq = os.path.join(at1.DIR, "agente", "procedimentos.md")
                os.makedirs(os.path.dirname(arq), exist_ok=True)
                with open(arq, "a", encoding="utf-8") as f:
                    f.write("\n\n## Ajuste do laboratório\n" + a["texto"].strip() + "\n")
            else:
                continue
            feitos.append(a)
        except Exception as x:  # noqa: BLE001
            print("laboratório: ajuste não aplicado:", x, flush=True)
    return feitos


def _media(rs, ids):
    ns = [rs[i]["nota"] for i in ids if i in rs and not rs[i].get("inconclusivo")]
    return sum(ns) / len(ns) if ns else 0


def _grave(r):
    return not r.get("inconclusivo") and any(not x["ok"] for x in r.get("checks") or []) or bool(r.get("erro"))


def prova(e, cs):
    """🚦 Todas as situações, várias voltas, sem mexer em nada. Cada volta sorteia outro cliente. Na 1ª volta com muitos erros, para:
    já deu para ver que não é hora de ligar."""
    cs = [c for c in cs if cabe(c)]
    voltas = max(1, int((e.get("cfg") or {}).get("voltas_prova") or 2))
    todos, fases = {}, []
    for k in range(voltas):
        if parar_pedido():
            break
        lote = [{**c, "id": f"{c['id']}@{k + 1}", "sem_juiz": True} for c in cs]
        rs = rodar_lote(lote, f"volta {k + 1}")
        todos.update(rs)
        fases.append({"fase": f"volta {k + 1}", "notas": {i: v["nota"] for i, v in rs.items()}, "aprovados": sum(1 for v in rs.values() if v["aprovado"]),
                      "graves": sum(1 for v in rs.values() if _grave(v))})
        mudar_est(resultados=list(todos.values()), fases=fases)
        if fases[-1]["graves"] >= 6:
            break
    vale = [v for v in todos.values() if not v.get("inconclusivo")]
    placar = {"aprovados": sum(1 for v in vale if v["aprovado"]), "total": len(vale), "media": round(sum(v["nota"] for v in vale) / max(1, len(vale)), 1),
              "graves": sum(1 for v in todos.values() if _grave(v))}
    if len(vale) < len(todos):
        placar["inconclusivos"] = len(todos) - len(vale)
    mudar_est(status="parada" if parar_pedido() else "concluida", fim=time.time(), resultados=list(todos.values()), fases=fases, placar=placar, pacote={}, progresso="concluída")


def main():
    e = mudar_est(status="rodando", progresso="começando…", pid=os.getpid())
    cs = e.get("cenarios") or []
    tipo = e.get("tipo", "rodar")
    if tipo == "prova":
        return prova(e, cs)
    fases = []
    atual = rodar_lote(cs, "antes" if tipo == "treinar" else "teste")
    fases.append({"fase": "antes" if tipo == "treinar" else "teste", "notas": {k: v["nota"] for k, v in atual.items()},
                  "aprovados": sum(1 for v in atual.values() if v["aprovado"])})
    graves_1a = sum(1 for v in atual.values() if _grave(v))  # antes de qualquer ajuste: é o que valeria no atendimento de hoje
    mudar_est(resultados=list(atual.values()), fases=fases)
    pacote = {"ajustes": [], "precisa_programa": [], "desfeitos": []}
    if tipo == "treinar":
        por_id = {c["id"]: c for c in cs}
        for k in range(int(e.get("cfg", {}).get("rodadas_treino", 2))):
            if parar_pedido():
                break
            falhas = [v for v in atual.values() if not v["aprovado"] and not v.get("inconclusivo")]
            if not falhas:
                break
            mudar_est(progresso=f"ajuste {k + 1}: o cérebro está corrigindo o script com base em {len(falhas)} falha(s)…")
            try:
                prop = propor(falhas)
            except Exception as x:  # noqa: BLE001
                mudar_est(progresso=f"ajuste {k + 1}: o cérebro não conseguiu propor ({x})")
                pacote["sem_ajuste"] = f"o cérebro não conseguiu propor ajustes: {type(x).__name__} {str(x)[:160]}"
                break
            bons_p, fora_p = com_prova(prop.get("precisa_programa"), falhas)
            pacote["precisa_programa"] = list(dict.fromkeys(pacote["precisa_programa"] + bons_p))
            pacote["sem_prova"] = pacote.get("sem_prova", 0) + fora_p
            snap = foto()
            aplicados = aplicar_na_copia(prop.get("ajustes") or [])
            if not aplicados:
                pacote["sem_ajuste"] = "o cérebro não achou ajuste de TEXTO que resolva (o resto é do programa)"
                break
            ids = [v["cenario"]["id"] for v in falhas] + [v["cenario"]["id"] for v in atual.values() if v["aprovado"]][:2]
            novos = rodar_lote([por_id[i] for i in ids if i in por_id], f"depois do ajuste {k + 1}")
            antes_m, depois_m = _media(atual, ids), _media(novos, ids)
            piorou = [i for i in ids if atual.get(i, {}).get("aprovado") and not novos.get(i, {}).get("aprovado")]
            if depois_m < antes_m or piorou:
                voltar(snap)
                pacote["desfeitos"].append({"ajuste": k + 1, "itens": aplicados, "motivo": f"nota média {antes_m:.1f} → {depois_m:.1f}"
                                            + (f"; piorou {len(piorou)} que passavam" if piorou else "")})
            else:
                for a in aplicados:
                    a["rodada_ajuste"] = k + 1
                pacote["ajustes"] += aplicados
                for i, v in novos.items():
                    if i in atual and not atual[i].get("aprovado"):  # como foi ANTES do ajuste (o relatório só mostrava o depois)
                        v["primeira"] = atual[i].get("primeira") or {"nota": atual[i].get("nota"), "falhas": [
                            x["x"] + (f" ({x['detalhe']})" if x.get("detalhe") else "") for x in atual[i].get("checks", []) if not x["ok"]]}
                atual.update(novos)
            fases.append({"fase": f"ajuste {k + 1}", "notas": {i: novos[i]["nota"] for i in novos},
                          "aprovados": sum(1 for v in novos.values() if v["aprovado"]), "media_antes": antes_m,
                          "media_depois": depois_m, "mantido": not (depois_m < antes_m or piorou)})
            mudar_est(resultados=list(atual.values()), fases=fases, pacote=pacote)
    placar = {"aprovados": sum(1 for v in atual.values() if v["aprovado"]),
              "total": sum(1 for v in atual.values() if not v.get("inconclusivo")),
              "media": round(_media(atual, list(atual)), 1), "graves": graves_1a}
    if any(v.get("inconclusivo") for v in atual.values()):
        placar["inconclusivos"] = sum(1 for v in atual.values() if v.get("inconclusivo"))
    for e_d in ENVIOS:  # o que a Juliana/Paulo mandaram para VOCÊ no WhatsApp durante os testes
        if re.sub(r"\D", "", str(e_d.get("chat", "")).split("@")[0]) in DONO_CHATS:
            AVISOS_DONO.append({"t": e_d["t"], "texto": "WhatsApp: " + e_d["texto"]})
    AVISOS_DONO.sort(key=lambda x: x["t"])
    mudar_est(status="parada" if parar_pedido() else "concluida", fim=time.time(), resultados=list(atual.values()),
              fases=fases, pacote=pacote, placar=placar, progresso="concluída",
              avisos_dono=AVISOS_DONO[-40:])


if __name__ == "__main__":
    try:
        main()
    except Exception as x:  # noqa: BLE001
        mudar_est(status="erro", fim=time.time(), progresso=f"erro: {type(x).__name__}: {x}", erro=traceback.format_exc()[-3000:])
    finally:
        shutil.rmtree(os.path.join(COPIA, "cfg", "atendimento", "memorias"), ignore_errors=True)
        os._exit(0)
