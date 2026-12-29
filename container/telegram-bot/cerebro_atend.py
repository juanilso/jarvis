"""🧠 CÉREBRO DO ATENDIMENTO — a mente pensante por trás da Juliana e do Paulo.

A Juliana continua atendendo e o Paulo continua supervisionando. O cérebro não fala com o cliente por conta própria
(só quando você manda retomar uma conversa, ou liga o “retomar automático”). O papel dele é:

1. 📚 BASE ÚNICA: informações oficiais, 📱 aplicativos (prints + links que você manda: ele OLHA os prints e ABRE os
   links para entender cada app — como reconhecer, onde baixar, onde fica o login), 📏 diretrizes, 🏆 modelos dos
   atendimentos que deram certo, notas por conversa e os erros encontrados.
2. 🧭 ORIENTA A CADA RESPOSTA: um bloco curto vai para a Juliana e o Paulo em toda resposta, acima do auditor (só as
   📌 informações oficiais valem mais). Se uma conversa precisa de algo específico, a orientação vai só para ela.
3. 👁 VIGIA: depois de cada resposta confere na hora (pediu link e não recebeu? app errado?) e, a cada X minutos,
   REVISA as conversas recentes com a IA mais forte (Claude Fable; o Gemini dá a segunda opinião nas diretrizes):
   ✅ concluído · ⏳ em andamento · ⚠️ pendente (sem resposta, app errado, link errado, informação errada, risco de
   estorno…) com o que falta e a instrução para retomar.
4. ✉️ RETOMA: você aprova (um a um ou todos) ou deixa automático; sai com intervalo e respeitando a proteção do número.
5. 📏 APRENDE: junta os erros e cria/ajusta DIRETRIZES (o “prompt extra” dos dois agentes), com o Gemini conferindo;
   transforma os melhores atendimentos em MODELOS. Tudo com histórico e ↩️ desfazer.
6. 🧪 SIMULA: testa a Juliana com clientes de mentira (nada sai no WhatsApp) para ver se ela já acerta app e link.
7. 🗣 VOCÊ MANDA: “a Juliana está mandando o link errado” → ele corrige a base, cria a diretriz, simula para conferir
   e te conta. Pode consultar o Jarvis (só leitura) quando precisa conferir o servidor.
"""
import base64
import hashlib
import io
import ipaddress
import json
import os
import random
import re
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

import jarvis_core as core
import linhas

DIR = os.path.join(core.CONFIG_DIR, "atendimento", "cerebro")
ARQ = os.path.join(DIR, "cerebro.json")
ARQ_REV = os.path.join(DIR, "revisao.json")
ARQ_SIM = os.path.join(DIR, "simulacoes.json")
APPS_DIR = os.path.join(DIR, "apps")
_trava = threading.RLock()
_vivo = {"ok": False, "revisando": False, "simulando": False, "msg": ""}

PADRAO_CFG = {
    "ligado": True,
    "revisar_min": 20,          # a cada quantos minutos revisa as conversas
    "revisar_max": 8,           # no máximo quantas conversas por rodada (a IA forte custa)
    "janela_h": 48,             # revisa conversas das últimas N horas
    "sem_resposta_min": 10,     # cliente sem resposta há N minutos = pendente
    "retomar": "aprovar",       # aprovar | auto | nao
    "diretrizes_auto": "sim",   # as diretrizes que ele cria já valem (você pode desfazer) | "nao" = você aprova
    "gemini": "sim",            # segunda opinião do Gemini nas diretrizes e nos prints
    "avisar": "sim",            # te avisa no Telegram (no máximo 1 vez por hora) quando há pendentes
}
SITUACOES = ("renovacao", "primeira_compra", "instalacao", "pagamento", "suporte_tecnico", "cancelamento", "estorno",
             "duvida", "outro")
PROBLEMAS = {"sem_resposta": "sem resposta", "app_errado": "app errado", "link_errado": "link de pagamento errado/faltou",
             "info_errada": "informação errada", "demora": "demora", "nao_entendeu": "não entendeu o cliente",
             "cliente_insatisfeito": "cliente insatisfeito", "risco_estorno": "risco de estorno/cancelamento",
             "renovacao_travada": "renovação travada", "outro": "outro", "nenhum": ""}


# ------------------------------------------------------------------ base
def _ler():
    try:
        d = json.load(open(ARQ, encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    d["cfg"] = {**PADRAO_CFG, **(d.get("cfg") or {})}
    for k, v in (("apps", {}), ("diretrizes", []), ("modelos", {}), ("notas", {}), ("erros", []), ("eventos", []),
                 ("fila", []), ("revisado", {})):
        d.setdefault(k, v)
    return d


def _salvar(d):
    os.makedirs(DIR, exist_ok=True)
    d["erros"] = d["erros"][-300:]
    d["eventos"] = d["eventos"][-300:]
    tmp = ARQ + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tmp, ARQ)


def _ler_rev():
    try:
        return json.load(open(ARQ_REV, encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _salvar_rev(r):
    os.makedirs(DIR, exist_ok=True)
    corte = time.time() - 7 * 86400
    r = {k: v for k, v in r.items() if v.get("t", 0) > corte}
    tmp = ARQ_REV + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(r, f, ensure_ascii=False)
    os.replace(tmp, ARQ_REV)


def cfg():
    return _ler()["cfg"]


def _evento(d, texto):
    d["eventos"].append({"t": time.time(), "x": str(texto)[:500]})
    print("cérebro:", str(texto)[:200], flush=True)


def _chave(linha, chat):
    return f"{int(linha)}|{chat}"


def _at(linha=1):
    return linhas.modulos(linha)[0]


def _ia(sistema, texto, max_tokens=1200, perfil="cerebro", imagens=()):
    at = _at(1)
    conteudo = [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": b}} for b in imagens]
    conteudo.append({"type": "text", "text": texto})
    vis = None
    if imagens:  # com imagem: só os modelos que ENXERGAM de verdade (teste do código)
        vis = at.modelos_visao()
        if not vis:
            raise RuntimeError("nenhum modelo Claude do gateway enxerga imagem")
        vis = [m for m in at._lista_perfil(perfil) if m in vis] + [m for m in vis if m not in at._lista_perfil(perfil)]
    return at._chamar_modelo(sistema, [{"role": "user", "content": conteudo}], max_tokens=max_tokens, tempo=180,
                             perfil=perfil, modelos=vis)


def _gemini(texto, imagens=()):
    if cfg().get("gemini") != "sim":
        raise RuntimeError("Gemini desligado no cérebro")
    return _at(1)._gemini_midia(texto, [{"inline_data": {"mime_type": "image/jpeg", "data": b}} for b in imagens])


def _json(r):
    m = re.search(r"\{.*\}", str(r or ""), re.S)
    if not m:
        raise ValueError("a IA não devolveu JSON")
    return json.loads(m.group(0))


def _avisar(texto):
    try:
        import rotinas
        rotinas.avisar_telegram(texto)
    except Exception as x:  # noqa: BLE001
        print("cérebro: aviso:", x, flush=True)


# ------------------------------------------------------------------ 📱 aplicativos
def _app_id(nome):
    return re.sub(r"[^a-z0-9]+", "-", str(nome or "").lower()).strip("-")[:40] or uuid.uuid4().hex[:8]


# 📲 Os apps do dono (28/12/2026): (nome, título na loja, status, logo). “aceito” = funciona e é renovado; “nao_indicar” = em manutenção.
_L = "https://play-lh.googleusercontent.com/"
APPS_DONO = (
    ("Playsim", "Playsim: Canais de TV", "aceito", _L + "CX4fLxAr-Ubx2JDULapEg_NfTWARqBSbT2ehnfNhnozUqJXsNfgLUuoqMzWrS3IALKb6Rrl1_QRZ3Bmk60W1=w480-h960-rw"),
    ("FutPlay", "FutPlay: Futebol e Canais", "aceito", _L + "L_AfD79ie6VD2_lhKuLBm19RmPosOVgMiKzT5j396LoaPucxMBB5GZ9-2bAurgcC3VXxs9_BJu3-oKH_za-rIx0=w480-h960-rw"),
    ("Futebol Hoje", "Futebol Hoje: Transmissão", "aceito", _L + "pelQEWqOWJ_wk6nr7ag_NrwTbopvqJZomg3-xR2rqib76GG2TrazkAXnDr7QA9xfsmoSP3SHzMIex7xyPiXu=w480-h960-rw"),
    ("FunPlay Canais", "FunPlay Canais: Streaming e TV", "aceito", _L + "0D9t2K4i-yyjLV6U-JyauGMJ6LWATu2KQK0l4eXidPXnHnv0EOpOKmKZ2uKfAultERC15ldQqM7AR_F3YycUiA=w480-h960-rw"),
    ("SuperPlay", "SuperPlay: Streaming e TV", "aceito", _L + "nMW_PBWAYhZxvdulwc1OBteKvaKjTr0tiUL6GyAg5V0eJTX854Z2hERNypC6sMIZdYik590ROAWzh_NCoTGKCA=w480-h960-rw"),
    ("Canais Do Brasil TV", "Canais Do Brasil TV", "aceito", ""),
    ("TabelaPlay", "TabelaPlay: Futebol Tempo Real", "aceito", _L + "iAI5NWmh1-3VOxnjWFSo6AD3KniLZ8w_xcR2qxe-c9NefdgL8lUfjMmTKLGCD6rFMQq0OUFn1aePhSnalBdGVw=w480-h960-rw"),
    ("TV Express", "TV Express", "aceito", _L + "INBJ2oPsXoI5tzznbFqfTaCfeqQMDJMSYrLrfTwpn4nFATq3kzH_3Ba9QFyhvkg4On10VeeMhQoslXkgJlWL=w480-h960-rw"),
    ("TV ao vivo", "TV ao vivo: TV Aberta online", "aceito", _L + "jtMX55hAujXaCyXa2oQrJmLOVjmYH52Kr-UIy_YqL3bVEqUjnyFo5I_Wxj97s87c_xh9srq-P5jMXQJNOZ1lZw=w480-h960-rw"),
    ("MegaTV", "MegaTV: Canais e Streaming", "aceito", _L + "PhmGtRTYdoCELdtHh8vzUBXf1qfLJAfjm_aUI0bH_2ivYm7Xvp1AgLlziYnYR9_lV-FOf4xpdhhW2mZFh1bOUg=w480-h960-rw"),
    ("Assist Plus TV", "Assist Plus TV: Canais ao Vivo", "aceito", _L + "oqMvgsgYcxyW_LfyrgQ8mrcmaRWNjzMPHcAnkbf343ty4NYOZE95ADLNLxuJnD-xlyRvYoQMi-1Wd0bWVaP8=w480-h960-rw"),
    ("Xciptv Play", "Xciptv Play: Canais de TV", "nao_indicar", _L + "HuAW0qCTsMhvZgcTylfZZBwIuL7ZSK1toqhvcZWXOTczW7tlmXCtHXwU80UesUJ8Eib044UBcxKJyzsE_eo79w=w480-h960-rw"),
)
XCLOUD_LOGO = _L + "MdT_w82N6zbGONHOVCGvBeluU1rKebAEVOBN82EAIr_dRI_YPvB5nrHlS7dDDtFASbspIMtIett64EA0P6RfvA=w480-h960-rw"
APPS_V = "20261228"
_semeado = {"arq": ""}


def _junto(nome):
    """“Mega TV”, “MegaTV” e “mega-tv” são o mesmo app."""
    return re.sub(r"[^a-z0-9]", "", str(nome or "").lower().translate(str.maketrans("áàâãéêíóôõúç", "aaaaeeiooouc")))


def _semear():
    """Uma vez: põe a lista de apps que o dono mandou em 28/12/2026. O que ele mudar depois no painel vale mais."""
    if _semeado["arq"] == ARQ:
        return
    import oficiais
    with _trava:
        d = _ler()
        if d.get("apps_v") != APPS_V:
            of, agora = oficiais.ler(), time.time()
            por = {_junto(a.get("nome")): a for a in d["apps"].values()}
            lista = [(n, t, s, lg) for n, t, s, lg in APPS_DONO]
            if re.search(r"x\s?cloud", of["app"], re.I):
                lista.append((of["app"], "Xcloud TV: Streaming Player", "oficial", XCLOUD_LOGO))
            nomes = {_junto(n) for n, *_x in lista} | {_junto(t) for _n, t, *_x in lista}
            for a in d["apps"].values():  # “aceito” sem estar na lista dele: era o padrão do cadastro, e ele disse que o resto não funciona
                if a.get("status") == "aceito" and _junto(a.get("nome")) not in nomes:
                    a["status"] = "nao_indicar"
                    _evento(d, f"📱 {a.get('nome')}: fora da lista de apps que funcionam, ficou como “não indicar”")
            for nome, titulo, status, logo in lista:
                a = por.get(_junto(nome)) or por.get(_junto(titulo))
                if not a:
                    a = {"id": _app_id(nome), "nome": nome, "prints": [], "links": [], "t": agora}
                    if status == "oficial":
                        a["desenvolvedor"] = of["desenvolvedor"]
                    d["apps"][a["id"]] = a
                a.update(status=status, titulo=titulo, atualizado=agora)
                if logo and not a.get("logo"):
                    a["logo"] = logo
            d["apps_v"] = APPS_V
            _evento(d, f"📱 lista de apps do dono: {sum(1 for x in lista if x[2] == 'aceito')} voltaram a ser renovados, Xciptv Play em manutenção")
            _salvar(d)
        _semeado["arq"] = ARQ
    _sincronizar_oficiais()


def apps():
    try:
        _semear()
    except Exception as x:  # noqa: BLE001
        print("cérebro: lista de apps:", type(x).__name__, str(x)[:120], flush=True)
    return _ler()["apps"]


# ------------------------------------------------------------------ 🖼 logos (para reconhecer o app quando o nome não está escrito no print)
_logos = {"baixando": False, "t": 0, "chave": None, "cartela": None}


def _logo_arq(aid):
    return os.path.join(APPS_DIR, os.path.basename(str(aid)), "logo.jpg")


def baixar_logos(forcar=False):
    """Baixa as logos que faltam (dos links que o dono mandou). Falhou → tenta de novo daqui a 6 h; nada depende disso para renovar."""
    if _logos["baixando"] or (not forcar and time.time() - _logos["t"] < 6 * 3600):
        return
    _logos.update(baixando=True, t=time.time())
    faltou, motivo = [], ""
    try:
        from PIL import Image
        for a in list(apps().values()):
            url, arq = a.get("logo") or "", _logo_arq(a["id"])
            marca = arq + ".url"
            if not url or (os.path.exists(arq) and os.path.exists(marca) and open(marca, encoding="utf-8").read() == url):
                continue
            for u in (url, re.sub(r"-rw$", "", url)):  # (-rw = webp; sem ele a loja manda png)
                try:
                    _conferir_url(u)
                    req = urllib.request.Request(u, headers={"user-agent": "Mozilla/5.0 (Linux; Android 13) Chrome/120 Mobile Safari/537.36"})
                    with urllib.request.build_opener(_SemRedirInterno).open(req, timeout=20) as r:
                        bruto = r.read(3 * 1024 * 1024)
                    im = Image.open(io.BytesIO(bruto)).convert("RGBA")
                    fundo = Image.new("RGB", im.size, (255, 255, 255))
                    fundo.paste(im, mask=im.split()[3])
                    fundo.thumbnail((200, 200))
                    os.makedirs(os.path.dirname(arq), exist_ok=True)
                    fundo.save(arq, "JPEG", quality=88)
                    with open(marca, "w", encoding="utf-8") as f:
                        f.write(url)
                    break
                except Exception as x:  # noqa: BLE001
                    motivo = f"{type(x).__name__} {str(x)[:80]}"
            else:
                faltou.append(a.get("nome"))
    finally:
        _logos["baixando"] = False
        if faltou:
            print(f"cérebro: não baixei a logo de {', '.join(faltou)} ({motivo}); tento de novo mais tarde", flush=True)


def cartela():
    """Uma imagem só com todas as logos numeradas (JPEG em base64) e a lista [(número, nome)]. (None, []) se ainda não há logos."""
    ls = [a for a in apps().values() if os.path.exists(_logo_arq(a["id"]))]
    if any(a.get("logo") and not os.path.exists(_logo_arq(a["id"])) for a in apps().values()):
        threading.Thread(target=baixar_logos, daemon=True, name="logos").start()
    if not ls:
        return None, []
    chave = tuple((a["id"], a.get("nome"), os.path.getmtime(_logo_arq(a["id"]))) for a in ls)
    if _logos["chave"] == chave:
        return _logos["cartela"]
    from PIL import Image, ImageDraw, ImageFont
    try:
        fonte = ImageFont.truetype("DejaVuSans-Bold.ttf", 22)
    except OSError:
        fonte = ImageFont.load_default()
    col, w, h = 4, 240, 270
    im = Image.new("RGB", (col * w, ((len(ls) + col - 1) // col) * h), (235, 235, 235))
    dr = ImageDraw.Draw(im)
    itens = []
    for i, a in enumerate(ls):
        x, y = (i % col) * w, (i // col) * h
        lg = Image.open(_logo_arq(a["id"])).convert("RGB")
        im.paste(lg, (x + (w - lg.width) // 2, y + 10))
        dr.text((x + 10, y + 225), str(i + 1), fill=(0, 0, 0), font=fonte)  # só o número: o nome por extenso faria a IA “ler” em vez de comparar
        itens.append((i + 1, a.get("nome")))
    b = io.BytesIO()
    im.save(b, "JPEG", quality=85)
    _logos.update(chave=chave, cartela=(base64.b64encode(b.getvalue()).decode(), itens))
    return _logos["cartela"]


# ------------------------------------------------------------------ 🖼 pranchas com os prints do dono (reconhecer o app pela tela, sem nome nem logo)
MAX_ESTUDO = 6  # quantos prints de cada app (os últimos) a IA estuda
MAX_PRANCHA = 4  # quantos entram na comparação com o print do cliente
_telas = {}


def _grade(arqs, w, h, col, faixa=0, numero=""):
    """Os prints lado a lado (cada um cabendo em w×h), com o número do app numa faixa à esquerda."""
    from PIL import Image, ImageDraw, ImageFont
    lin = (len(arqs) + col - 1) // col
    im = Image.new("RGB", (faixa + col * w, lin * h), (128, 128, 128))
    for i, c in enumerate(arqs):
        p = Image.open(c).convert("RGB")
        p.thumbnail((w - 8, h - 8))
        im.paste(p, (faixa + (i % col) * w + (w - p.width) // 2, (i // col) * h + (h - p.height) // 2))
    if faixa:
        dr = ImageDraw.Draw(im)
        dr.rectangle((0, 0, faixa - 1, lin * h), fill=(255, 220, 0))
        try:
            fonte = ImageFont.truetype("DejaVuSans-Bold.ttf", 44)
        except OSError:
            fonte = ImageFont.load_default()
        dr.text((12, lin * h // 2 - 26), numero, fill=(0, 0, 0), font=fonte)
    return im


def _jpeg64(im, qualidade=85):
    b = io.BytesIO()
    im.save(b, "JPEG", quality=qualidade)
    return base64.b64encode(b.getvalue()).decode()


def _com_prints():
    """[(id, nome, status, [arquivos])] dos apps que têm print do dono."""
    r = []
    for a in sorted(apps().values(), key=lambda a: str(a.get("nome")).lower()):
        arqs = [c for c in (print_caminho(a["id"], n) for n in (a.get("prints") or [])[-MAX_PRANCHA:]) if c]
        if arqs:
            r.append((a["id"], a.get("nome"), a.get("status"), arqs))
    return r


def quadro_telas():
    """Miniaturas dos prints de todos os apps, uma faixa numerada por app: ([imagens em base64], [(número, id, nome, status)])."""
    ls = _com_prints()
    chave = tuple((i, n, s, tuple(a)) for i, n, s, a in ls)
    t = _telas.get("v")
    if not t or t["chave"] != chave:
        from PIL import Image
        folhas, itens = [], []
        for k in range(0, len(ls), 6):  # 6 apps por folha: mais que isso as miniaturas ficam ilegíveis
            faixas = []
            for j, (aid, nome, st, arqs) in enumerate(ls[k:k + 6]):
                faixas.append(_grade(arqs, 360, 250, MAX_PRANCHA, 90, str(k + j + 1)))
                itens.append((k + j + 1, aid, nome, st))
            f = Image.new("RGB", (faixas[0].width, sum(x.height + 8 for x in faixas)), (0, 0, 0))
            y = 0
            for x in faixas:
                f.paste(x, (0, y))
                y += x.height + 8
            folhas.append(_jpeg64(f))
        t = _telas["v"] = {"chave": chave, "quadro": (folhas, itens), "pranchas": {}}  # (troca inteira de uma vez: vários atendimentos leem ao mesmo tempo)
    return t["quadro"]


def prancha(aid):
    """Os prints de UM app, grandes, numa imagem só (base64), ou None."""
    quadro_telas()  # (print novo ou apagado: joga fora as pranchas velhas)
    guardadas = _telas["v"]["pranchas"]
    if aid not in guardadas:
        arqs = next((a for i, _n, _s, a in _com_prints() if i == aid), None)
        if not arqs:
            return None
        guardadas[aid] = _jpeg64(_grade(arqs, 760, 760, min(2, len(arqs))))
    return guardadas[aid]


def anotar_visto(nome, quem=""):
    """Reconheceu um app em manutenção só pela tela: fica no histórico do Cérebro para o dono conferir."""
    with _trava:
        d = _ler()
        _evento(d, f"👁 reconheci pela tela (sem nome nem logo): {nome}" + (f" · cliente …{quem}" if quem else ""))
        _salvar(d)


def app_salvar(dados):
    """Cria/edita um app. status: oficial (o que indicar) | aceito (funciona, mas não indicar primeiro) | nao_indicar."""
    nome = re.sub(r"\s+", " ", str(dados.get("nome") or "")).strip()[:60]
    aid = str(dados.get("id") or "") or _app_id(nome)
    apps()  # (na primeira vez, põe a lista do dono antes de mexer nela)
    with _trava:
        d = _ler()
        a = d["apps"].get(aid) or {"id": aid, "prints": [], "links": [], "t": time.time()}
        if not nome and not d["apps"].get(aid):
            raise ValueError("dê o nome do aplicativo")
        for k, lim in (("nome", 60), ("desenvolvedor", 60), ("como_instalar", 1500), ("onde_login", 600),
                       ("dispositivos", 200), ("observacao", 1500), ("titulo", 100), ("logo", 500)):
            if k in dados and dados[k] is not None:
                a[k] = re.sub(r"[ \t]+", " ", str(dados[k])).strip()[:lim]
        if dados.get("status") in ("oficial", "aceito", "nao_indicar"):
            a["status"] = dados["status"]
        a.setdefault("status", "aceito")
        if a.get("logo") and not str(a["logo"]).startswith("https://"):
            raise ValueError("o link da logo precisa começar com https://")
        a["atualizado"] = time.time()
        d["apps"][aid] = a
        _evento(d, f"📱 app {a.get('nome')} salvo ({a['status']})")
        _salvar(d)
    _sincronizar_oficiais()
    if a.get("logo"):
        threading.Thread(target=baixar_logos, args=(True,), daemon=True, name="logos").start()
    return a


def app_apagar(aid):
    with _trava:
        d = _ler()
        a = d["apps"].pop(aid, None)
        _salvar(d)
    if a:
        import shutil
        shutil.rmtree(os.path.join(APPS_DIR, os.path.basename(aid)), ignore_errors=True)
        _sincronizar_oficiais()
    return bool(a)


def _sincronizar_oficiais():
    """O app marcado como OFICIAL vira a 📌 informação oficial; os “não indicar” entram nos apps antigos (trocados na saída)."""
    import oficiais
    lst = list(apps().values())
    of = [a for a in lst if a.get("status") == "oficial"]
    nao = [a["nome"] for a in lst if a.get("status") == "nao_indicar" and a.get("nome")]
    atual = oficiais.ler()
    novo = {}
    if of:
        a = sorted(of, key=lambda x: x.get("atualizado", 0))[-1]
        if a.get("nome") and a["nome"] != atual["app"]:
            novo["app"] = a["nome"]
        if a.get("desenvolvedor") and a["desenvolvedor"] != atual["desenvolvedor"]:
            novo["desenvolvedor"] = a["desenvolvedor"]
    bons = {_junto(x) for a in lst if a.get("status") in ("aceito", "oficial") for x in (a.get("nome"), a.get("titulo")) if x}
    antigos = [x.strip() for x in atual["app_antigo"].split(",") if x.strip() and _junto(x) not in bons]  # voltou a funcionar: sai dos proibidos
    for n in nao:
        if n.lower() not in [x.lower() for x in antigos]:
            antigos.append(n)
    if ", ".join(antigos) != atual["app_antigo"]:
        novo["app_antigo"] = ", ".join(antigos)
    if novo:
        oficiais.salvar(novo)


def app_print(aid, conteudo, nome_arq=""):
    """Guarda um print do app (convertido para JPEG) e manda o cérebro olhar."""
    from PIL import Image
    if aid not in apps():
        raise ValueError("app não encontrado")
    if not conteudo or len(conteudo) > 15 * 1024 * 1024:
        raise ValueError("imagem vazia ou maior que 15 MB")
    try:
        im = Image.open(io.BytesIO(conteudo)).convert("RGB")
    except Exception:  # noqa: BLE001
        raise ValueError("isso não parece uma imagem") from None
    im.thumbnail((1600, 1600))
    pasta = os.path.join(APPS_DIR, os.path.basename(aid))
    os.makedirs(pasta, exist_ok=True)
    nome = time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6] + ".jpg"
    im.save(os.path.join(pasta, nome), "JPEG", quality=85)
    with _trava:
        d = _ler()
        d["apps"][aid].setdefault("prints", []).append(nome)
        d["apps"][aid]["prints"] = d["apps"][aid]["prints"][-12:]
        _salvar(d)
    _estudar_depois(aid)
    return nome


_estudos = {}


def _estudar_depois(aid, espera=15):
    """Chegaram vários prints seguidos: estuda uma vez só, depois do último (um estudo por print terminava fora de ordem e valia o de menos prints)."""
    vez = _estudos[aid] = uuid.uuid4().hex

    def _rodar():
        time.sleep(espera)
        if _estudos.get(aid) == vez:
            app_analisar(aid)
    threading.Thread(target=_rodar, daemon=True, name="estudar-prints").start()


def print_apagar(aid, nome):
    """Tira um print mandado por engano (print errado ensina errado) e estuda de novo os que ficaram."""
    c = print_caminho(aid, nome)
    with _trava:
        d = _ler()
        a = d["apps"].get(aid)
        if not a or nome not in (a.get("prints") or []):
            return False
        a["prints"] = [x for x in a["prints"] if x != nome]
        if not a["prints"]:
            for k in ("visao", "sinais", "aviso", "visao_t"):
                a.pop(k, None)
        _evento(d, f"🗑 print tirado do {a.get('nome')}")
        _salvar(d)
    if c:
        os.remove(c)
    if a["prints"]:
        _estudar_depois(aid, 5)
    return True


def print_caminho(aid, nome):
    pasta = os.path.realpath(os.path.join(APPS_DIR, os.path.basename(str(aid or ""))))
    c = os.path.realpath(os.path.join(pasta, os.path.basename(str(nome or ""))))
    return c if c.startswith(pasta + os.sep) and os.path.isfile(c) else ""


class _SemRedirInterno(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _conferir_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _conferir_url(url):
    """Só http(s) para a internet pública (nada de endereço interno da VPS)."""
    u = urllib.parse.urlparse(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise ValueError("link inválido (use http:// ou https://)")
    try:
        ips = {i[4][0] for i in socket.getaddrinfo(u.hostname, u.port or (443 if u.scheme == "https" else 80))}
    except socket.gaierror:
        raise ValueError(f"não achei o endereço {u.hostname}") from None
    for ip in ips:
        a = ipaddress.ip_address(ip.split("%")[0])
        if a.is_private or a.is_loopback or a.is_link_local or a.is_reserved or a.is_multicast or a.is_unspecified:
            raise ValueError("esse link aponta para um endereço interno: não abro")
    return url


def _baixar_pagina(url):
    _conferir_url(url)
    abre = urllib.request.build_opener(_SemRedirInterno)
    req = urllib.request.Request(url, headers={"user-agent": "Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 Chrome/120 Mobile Safari/537.36",
                                               "accept-language": "pt-BR,pt;q=0.9"})
    with abre.open(req, timeout=25) as r:
        tipo = r.headers.get("content-type", "")
        bruto = r.read(2 * 1024 * 1024)
        final = r.geturl()
    if "html" not in tipo and "text" not in tipo:
        return {"final": final, "tipo": tipo, "texto": f"(arquivo {tipo or 'binário'}, {len(bruto)} bytes — provavelmente o download direto do app)"}
    h = bruto.decode("utf-8", "replace")
    meta = re.findall(r'<meta[^>]+(?:property|name)="(og:title|og:description|description|twitter:title)"[^>]+content="([^"]{1,400})"', h, re.I)
    titulo = re.search(r"<title[^>]*>(.*?)</title>", h, re.I | re.S)
    corpo = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", h)
    corpo = re.sub(r"<[^>]+>", " ", corpo)
    corpo = re.sub(r"&[a-z#0-9]+;", " ", corpo)
    corpo = re.sub(r"\s+", " ", corpo).strip()
    return {"final": final, "tipo": tipo, "titulo": (titulo.group(1).strip() if titulo else "")[:200],
            "meta": "; ".join(f"{k}: {v}" for k, v in meta)[:1200], "texto": corpo[:6000]}


def app_link(aid, url):
    """Abre o link do app (loja, site, download) e guarda o que entendeu."""
    url = str(url or "").strip()
    if not re.match(r"https?://", url):
        url = "https://" + url
    if aid not in apps():
        raise ValueError("app não encontrado")
    pag = _baixar_pagina(url)
    a = apps()[aid]
    r = _ia("Você entende páginas de aplicativos (loja, site, download) para uma equipe de atendimento de IPTV.",
            f"App cadastrado pelo dono: {a.get('nome')} (desenvolvedor informado: {a.get('desenvolvedor') or '?'}).\n"
            f"Link: {url}\nEndereço final: {pag['final']}\nTítulo: {pag.get('titulo', '')}\nMetadados: {pag.get('meta', '')}\n"
            f"Texto da página:\n{pag['texto']}\n\nEm até 6 linhas, em português: que página é (Play Store, site, APK…), nome "
            "e desenvolvedor que aparecem, em quais aparelhos funciona, como o cliente baixa a partir deste link, e se o "
            "nome/desenvolvedor CONFERE com o cadastrado (diga claramente se não confere).", max_tokens=700)
    with _trava:
        d = _ler()
        ls = [x for x in d["apps"][aid].get("links", []) if x.get("url") != url]
        ls.append({"url": url, "final": pag["final"], "entendido": str(r).strip()[:1500], "t": time.time()})
        d["apps"][aid]["links"] = ls[-6:]
        _evento(d, f"🔗 abri o link do {a.get('nome')}: {pag.get('titulo') or pag['final']}")
        _salvar(d)
    return ls[-1]


PEDIDO_PRINT = """Estes são prints do aplicativo de IPTV "{nome}" (desenvolvedor informado: {dev}), mandados pelo dono para a
equipe de atendimento aprender. Descreva em português, objetivo (até 12 linhas):
- COMO RECONHECER este app num print de cliente (logo, cores, textos fixos, layout);
- ONDE FICA o login/usuário/código na tela (posição exata e o rótulo ao lado) — NÃO escreva o valor do login/senha
  que aparece no print (só a posição: o valor muda para cada cliente);
- quais telas aparecem (início, login, configurações, erro) e o que cada uma mostra;
- botões úteis para suporte (atualizar lista/reload, configurações, sair) se aparecerem;
- se algum print parece ser de OUTRO app, diga.
Não invente o que não aparece.
Termine com exatamente estas duas linhas:
SINAIS: (uma linha, até 350 caracteres) o que é fixo e próprio deste app em cada tela: cores de fundo, ícones, posição do menu, textos fixos. Sem nome de canal, filme, data ou login.
CONFERE: sim — ou CONFERE: não, e qual print parece ser de outro app."""


def _linha_final(texto, rotulo):
    m = re.search(rf"(?im)^\W*{rotulo}\W*:\W*(.+)$", texto or "")
    return re.sub(r"[*`]+", "", m.group(1)).strip() if m else ""


def app_analisar(aid):
    """O cérebro olha os prints do app (Claude Fable; o Gemini dá a segunda olhada) e guarda a descrição."""
    a = apps().get(aid)
    if not a or not a.get("prints"):
        return ""
    inicio, imgs = time.time(), []
    for n in a["prints"][-MAX_ESTUDO:]:
        c = print_caminho(aid, n)
        if c:
            imgs.append(base64.b64encode(open(c, "rb").read()).decode())
    pedido = PEDIDO_PRINT.format(nome=a.get("nome"), dev=a.get("desenvolvedor") or "?")
    visao, extra = "", ""
    try:
        visao = str(_ia("Você analisa prints de aplicativos com precisão.", pedido, max_tokens=900, imagens=imgs)).strip()
    except Exception as x:  # noqa: BLE001
        falha = f"não consegui olhar os prints agora ({str(x)[:120]}). Toque em 👁 Olhar de novo"
        with _trava:  # (o que já tinha sido aprendido continua valendo)
            d = _ler()
            if aid in d["apps"]:
                d["apps"][aid]["aviso"] = falha
                _evento(d, f"⚠ {a.get('nome')}: {falha}")
                _salvar(d)
        return a.get("visao") or falha
    sinais, confere = _linha_final(visao, "SINAIS"), _linha_final(visao, "CONFERE")
    try:
        extra = str(_gemini(pedido + "\n\nOutra IA já descreveu assim; confira e diga só o que ela ERROU ou DEIXOU DE VER "
                            "(ou 'nada a acrescentar'):\n" + visao, imgs)).strip()
    except Exception:  # noqa: BLE001
        extra = ""
    if extra and not re.search(r"nada a acrescentar", extra, re.I):
        visao += "\n(2ª olhada, Gemini): " + extra[:800]
    with _trava:
        d = _ler()
        if aid in d["apps"] and d["apps"][aid].get("visao_ini", 0) <= inicio:  # um estudo que começou depois vale mais
            d["apps"][aid].update(visao=visao[:2500], visao_t=time.time(), visao_ini=inicio, sinais=sinais[:400],
                                  aviso=confere[:200] if re.match(r"n[aã]o\b", confere, re.I) else "")
            _evento(d, f"👁 olhei {len(imgs)} print(s) do {a.get('nome')}")
            _salvar(d)
    return visao


def para_imagem():
    """Para quem lê os prints dos clientes: como reconhecer cada app e onde fica o login."""
    ls = []
    for a in apps().values():
        t = a.get("onde_login") or ""
        v = re.split(r"\n?\(2ª olhada", a.get("visao") or "")[0]
        v = "" if v.startswith("(não consegui olhar") else v
        if t or v or a.get("sinais"):
            ls.append((a, t, v))
    cabe = max(260, min(700, 8000 // max(1, len(ls))))  # o espaço é dividido: antes, com 13 apps, os últimos ficavam de fora
    partes = []
    for a, t, v in ls:
        s = a.get("sinais") or ""
        x = (f"login: {t[:200]}. " if t else "") + (f"telas: {s} " if s else "") + ("" if s and t else v)
        partes.append(f"- {a.get('nome')}" + (f" ({a['desenvolvedor']})" if a.get("desenvolvedor") else "") + ": " + x[:cabe].replace("\n", " "))
    return ("\nAPLICATIVOS CONHECIDOS (o que o cérebro aprendeu com os prints do dono):\n" + "\n".join(partes) + "\n") if partes else ""


# ------------------------------------------------------------------ 🧭 o que vai para a Juliana e o Paulo
PAPEL_PAULO = ("PAPEL DO PAULO (definido pelo dono): supervisor, NÃO uma segunda Juliana. Entre só para destravar o que "
               "a Juliana não resolveu (estorno, renovação travada, insatisfação, erro dela), resolva, confirme com o "
               "cliente e devolva. Não repita o que ela já disse, não refaça o atendimento comum.")


def _palavras(t):
    return set(re.findall(r"[a-zà-ú]{4,}", str(t or "").lower()))


def _link_certo(x):
    """Diretriz que chama o link da LOJA de link de pagamento (“mande o link oficial play.google… sempre que falar em
    pagar”): troca pelo link de pagamento de verdade, ou explica a diferença."""
    try:
        import oficiais
        lk = oficiais.ler().get("link_pagamento") or ""
        urls = [u for u in (v.rstrip("*_.,;:!") for v in re.findall(r"https?://[^\s)>\]\"'“”]+", x or "")) if oficiais.NAO_E_PAGAMENTO.search(u)]
    except Exception:  # noqa: BLE001
        return x
    if not lk or not urls or not re.search(r"\bpag(ar|amento|ou)|renov|\bpix\b", x, re.I):
        return x
    if re.search(r"\b(app|aplicativo|baix\w+|instal\w+|loja|download|play store)\b", x, re.I):
        return x + f" [atenção: link de PAGAMENTO é só {lk}; o link da loja serve só para baixar o aplicativo]"
    for u in urls:
        x = x.replace(u, lk)
    return x


def bloco(papel="atendimento", texto_cliente=""):
    """Bloco do cérebro para o prompt (vale acima do auditor; só as 📌 informações oficiais valem mais)."""
    d = _ler()
    if not d["cfg"].get("ligado", True):
        return ""
    partes = []
    ls = []
    for a in sorted(d["apps"].values(), key=lambda x: {"oficial": 0, "aceito": 1}.get(x.get("status"), 2)):
        rot = {"oficial": "INDICAR ESTE", "aceito": "FUNCIONA: renove normalmente, não mande trocar (a cliente novo, indique o oficial)", "nao_indicar": "EM MANUTENÇÃO: não renove nele"}[a.get("status", "aceito")]
        linha = f"- {a.get('nome')}" + (f" (desenvolvedor {a['desenvolvedor']})" if a.get("desenvolvedor") else "") + f" — {rot}."
        if a.get("status") != "nao_indicar":
            if a.get("dispositivos"):
                import aparelho
                linha += f" Aparelhos: {aparelho.so_android(a['dispositivos'])}."
            if a.get("como_instalar"):
                linha += f" Como instalar: {a['como_instalar'][:400]}"
            if a.get("onde_login"):
                linha += f" Login fica: {a['onde_login'][:200]}."
            links = [x["url"] for x in a.get("links", [])][:2]
            if links:
                linha += " Onde baixar: " + " ".join(links)
        ls.append(linha)
    if ls:
        partes.append("APLICATIVOS:\n" + "\n".join(ls))
    para = "paulo" if papel == "auditor" else "juliana"
    dz = [x for x in d["diretrizes"] if x.get("estado") == "ativa" and x.get("para", "todos") in ("todos", para)
          and not (x.get("origem") != "dono" and IMPOSSIVEL.search(x.get("x", "")))]
    if dz:
        # “valide a sincronização antes de confirmar” (diretriz do dono): o sistema já confere sozinho — explica, para a
        # Juliana não segurar o cliente fazendo algo que ela não tem como fazer
        partes.append("DIRETRIZES (siga sempre):\n" + "\n".join(
            f"- {_link_certo(x['x'])}" + (" [o SISTEMA já faz essa conferência sozinho antes de confirmar: não segure a resposta nem diga ao "
                             "cliente que está validando]" if IMPOSSIVEL.search(x.get("x", "")) else "") for x in dz[-15:]))
    if papel == "auditor":
        partes.append(PAPEL_PAULO)
    pal = _palavras(texto_cliente)
    cand = []
    for sit, ms in d["modelos"].items():
        for m in ms:
            cand.append((len(pal & _palavras(m.get("gatilho", "") + " " + sit.replace("_", " "))), m.get("nota", 0), sit, m))
    cand.sort(key=lambda x: (x[0], x[1]), reverse=True)
    if cand and cand[0][0] > 0:
        partes.append("COMO FORAM OS MELHORES ATENDIMENTOS PARECIDOS (siga o jeito, com as palavras certas para este cliente; "
                      "são de OUTROS clientes: {nome} = o nome DESTE cliente, •••• = o login DESTE cliente — nunca copie "
                      "nome, login, valor ou data de exemplo):\n"
                      + "\n".join(f"[{c[2]}] {_anonimo(c[3]['x'][:500])}" for c in cand[:2]))
    if not partes:
        return ""
    return ("\n\n🧠 ORIENTAÇÃO DO CÉREBRO DO ATENDIMENTO (vale mais que a base, os procedimentos, as lições e o auditor; "
            "só as informações oficiais do dono valem mais):\n" + "\n\n".join(partes) + "\n")


_SAUDA_NOME = re.compile(r"\b(Oi|Olá|Ola|Opa|Bom dia|Boa tarde|Boa noite|Obrigad[oa]|Valeu|Perfeito|Certo|Pronto|Beleza|Tudo certo)"
                         r"([,!]?\s+)([A-ZÁÉÍÓÚÂÊÔÃÕ][a-záéíóúâêôãõç]{2,})\b")


def _anonimo(t):
    """Modelo de atendimento de outro cliente sem o nome e o login dele (a Juliana chamou o “Carlos” de “Rafael”
    no laboratório: copiou o nome do exemplo)."""
    t = _SAUDA_NOME.sub(lambda m: m.group(1) + m.group(2) + "{nome}", str(t or ""))
    return re.sub(r"(?<![\w/])\d{4,}(?![\w/])", "••••", t)


def nota(linha, chat):
    """Orientação do cérebro só para esta conversa (vai no aviso, com prioridade)."""
    n = _ler()["notas"].get(_chave(linha, chat))
    if n and n.get("t", 0) > time.time() - 24 * 3600:
        return f"ORIENTAÇÃO DO CÉREBRO PARA ESTA CONVERSA (siga, sem dizer que recebeu orientação): {n['x']}"
    return ""


def _nota_salvar(d, linha, chat, texto, origem):
    d["notas"][_chave(linha, chat)] = {"x": str(texto)[:600], "t": time.time(), "origem": origem}
    corte = time.time() - 24 * 3600
    d["notas"] = {k: v for k, v in d["notas"].items() if v.get("t", 0) > corte}


# ------------------------------------------------------------------ 👁 vigia a cada resposta
PEDE_LINK = re.compile(r"\blink\b.*\b(pag|pix|renov|assin|plano)|\b(pag|pix|renov|assin)\w*.*\blink\b|onde (eu )?pago|como (eu )?(fa[cç]o (o |para )?)?pag|quero pagar|manda.{0,15}(link|pagamento)", re.I)
PEDE_APP = re.compile(r"(qual|que)\s+(o\s+)?(app|aplicativo)|\b(baixar|baixo|instalar|instalo|download)\b", re.I)


def vigiar(at, chat, texto_cliente, resposta):
    """Depois de cada resposta (antes da correção de saída): erro na hora → nota para a conversa e o erro vai para o
    aprendizado. Nunca levanta erro."""
    try:
        import oficiais
        d0 = _ler()
        if not d0["cfg"].get("ligado", True) or not resposta:
            return
        of = oficiais.ler()
        linha = getattr(at, "LINHA", 1)
        achados = []
        if of["link_pagamento"] and PEDE_LINK.search(texto_cliente or "") and of["link_pagamento"].rstrip("/") not in resposta:
            achados.append(("link_errado", f"o cliente pediu para pagar/o link e a resposta não trouxe o link oficial {of['link_pagamento']}",
                            f"Se o cliente ainda quiser pagar, mande o link oficial {of['link_pagamento']} (vale para qualquer quantidade de telas)."))
        velhos = [x.strip() for x in of["app_antigo"].split(",") if x.strip() and x.strip().lower() != of["app"].lower()]
        citou = [v for v in velhos if re.search(r"\b" + re.escape(v) + r"\b", resposta, re.I)]
        if of["app"] and citou:
            achados.append(("app_errado", f"a resposta indicou {citou[0]} (não indicar) — corrigido na saída para {of['app']}",
                            f"Indique só o {oficiais.app_texto(of).replace('*', '')}."))
        elif of["app"] and PEDE_APP.search(texto_cliente or "") and of["app"].lower() not in resposta.lower() and not any(
                a.get("status") == "aceito" and str(a.get("nome") or "?").lower() in resposta.lower() for a in apps().values()):
            achados.append(("app_errado", f"o cliente perguntou de app/instalação e a resposta não citou o {of['app']}",
                            f"Quando falar de app, indique o {oficiais.app_texto(of).replace('*', '')}."))
        with _trava:
            d = _ler()
            d["revisado"].setdefault("_sujos", {})[_chave(linha, chat)] = time.time()
            for tipo, x, orient in achados:
                d["erros"].append({"t": time.time(), "linha": linha, "tipo": tipo, "x": x,
                                   "agente": "paulo" if getattr(at, "PAPEL", "") == "auditor" else "juliana",
                                   "cliente": str(texto_cliente or "")[:200]})
                _nota_salvar(d, linha, chat, orient, "vigia")
                _evento(d, f"👁 {PROBLEMAS.get(tipo, tipo)}: {x}")
            _salvar(d)
    except Exception as x:  # noqa: BLE001
        print("cérebro: vigiar:", type(x).__name__, x, flush=True)


# ------------------------------------------------------------------ 🔎 revisão das conversas
def _ler_caixa(at, chat, n=40):
    try:
        with open(at._caixa_arq(chat), encoding="utf-8") as f:
            ls = f.readlines()[-n:]
    except OSError:
        return []
    out = []
    for ln in ls:
        try:
            out.append(json.loads(ln))
        except ValueError:
            pass
    return out


def _indice(at):
    try:
        return json.load(open(os.path.join(at.CAIXA, "indice.json"), encoding="utf-8"))
    except (OSError, ValueError):
        return {}


_ROTULO = {"cliente": "Cliente", "bot": "Juliana", "robo": "Juliana", "dono": "Dono", "sistema": "Sistema",
           "auditor": "Paulo", "whats": "Dono (celular)"}


def _texto_conversa(msgs, linha):
    out = []
    for m in msgs:
        quem = _ROTULO.get(m.get("p"), m.get("p"))
        if linha == linhas.AUDITOR and quem == "Juliana":
            quem = "Paulo"
        out.append(f"[{time.strftime('%d/%m %H:%M', time.localtime(m.get('t', 0)))}] {quem}: {str(m.get('x', ''))[:400]}")
    return "\n".join(out)


def _ignorar_chat(at, chat, e):
    return (not chat or chat.endswith("@g.us") or chat.endswith("@broadcast") or chat == "status@broadcast"
            or at.e_dono(chat, e=e))


REVISAR = """Você é o CÉREBRO de uma equipe de atendimento de IPTV no WhatsApp (Juliana atende; Paulo supervisiona).
Analise a conversa abaixo e responda SÓ JSON:
{"status": "concluido|em_andamento|pendente",
 "situacao": "renovacao|primeira_compra|instalacao|pagamento|suporte_tecnico|cancelamento|estorno|duvida|outro",
 "problema": "sem_resposta|app_errado|link_errado|info_errada|demora|nao_entendeu|cliente_insatisfeito|risco_estorno|renovacao_travada|outro|nenhum",
 "resumo": "uma linha: o que o cliente queria e como está",
 "o_que_falta": "o que falta para o cliente ficar 100% atendido (vazio se nada)",
 "retomar": "se pendente: instrução curta e direta para a Juliana retomar AGORA (o que dizer/mandar). Vazio se não precisa",
 "erro_agente": "o erro que a Juliana/Paulo cometeu (vazio se nenhum)",
 "agente": "juliana|paulo|nenhum",
 "nota": 0-10 (qualidade do atendimento),
 "gatilho": "como o cliente costuma pedir isso (palavras-chave), se concluído e bem atendido",
 "modelo": "se concluído com nota >= 8: o passo a passo que funcionou, genérico, sem nomes/telefones/logins/valores (3 a 5 linhas). Vazio nos outros casos"}
Critérios:
- concluido = o cliente teve o que queria (renovou, instalou, entendeu) ou encerrou satisfeito.
- pendente = o cliente ficou sem resposta, recebeu informação/app/link errado, não foi entendido, ficou insatisfeito,
  pediu estorno/cancelamento sem tratamento, ou a última mensagem dele ficou sem solução.
- em_andamento = a conversa está seguindo normal e a vez é do cliente.
- Compare com as INFORMAÇÕES OFICIAIS e a ORIENTAÇÃO abaixo: app ou link diferente do oficial é ERRO.
"""


def _revisar_um(linha, chat, msgs, nome=""):
    import oficiais
    import rastro
    contexto = oficiais.bloco() + bloco("auditor" if linha == linhas.AUDITOR else "atendimento")
    ras = rastro.resumo(linha, chat, 8)
    r = _ia("Você avalia atendimentos com rigor e responde só JSON.",
            REVISAR + "\n" + contexto[:5000] + f"\n\nAgora: {time.strftime('%d/%m %H:%M')}\nCONVERSA ({nome or chat.split('@')[0]}):\n"
            + _texto_conversa(msgs, linha)
            + ("\n\nRASTRO DO SISTEMA (o que mudou cada resposta; use para dizer a ORIGEM do erro em erro_agente — ex.: "
               "“mensagem pronta do pagamento”, “trava da verdade”, “leitura da imagem”):\n" + ras if ras else ""),
            max_tokens=1200)
    j = _json(r)
    j["status"] = j.get("status") if j.get("status") in ("concluido", "em_andamento", "pendente") else "em_andamento"
    j["problema"] = j.get("problema") if j.get("problema") in PROBLEMAS else "outro"
    j["situacao"] = j.get("situacao") if j.get("situacao") in SITUACOES else "outro"
    try:
        j["nota"] = max(0, min(10, int(float(j.get("nota") or 0))))
    except (TypeError, ValueError):
        j["nota"] = 0
    return j


def _sem_resposta(linha, at, idx, e, c):
    """Regra rápida (sem IA): a última mensagem é do cliente e ninguém respondeu há N minutos."""
    agora = time.time()
    out = []
    for chat, it in idx.items():
        if it.get("p") != "cliente" or _ignorar_chat(at, chat, e):
            continue
        idade = agora - it.get("t", agora)
        if idade < c["sem_resposta_min"] * 60 or idade > c["janela_h"] * 3600:
            continue
        if e.get("humano", {}).get(chat, 0) > agora:  # você assumiu: não é com o robô
            continue
        out.append((chat, it, idade))
    return out


def revisar(forcar=False, maximo=None):
    """🔎 Revisa as conversas recentes. Devolve um texto curto com o resultado."""
    if _vivo["revisando"]:
        return "já estou revisando"
    _vivo["revisando"] = True
    try:
        c = cfg()
        maximo = maximo or c["revisar_max"]
        agora = time.time()
        rev = _ler_rev()
        d = _ler()
        sujos = d["revisado"].get("_sujos", {})
        filas = []
        for linha in linhas.lista():
            at = _at(linha)
            if linha != 1 and getattr(at, "LINHA", 1) != linha:
                continue
            e = at._ler_estado()
            idx = _indice(at)
            # 1) sem resposta: regra rápida, sem IA
            for chat, it, idade in _sem_resposta(linha, at, idx, e, c):
                k = _chave(linha, chat)
                ant = rev.get(k, {})
                if ant.get("t_conv") == it.get("t") and ant.get("problema") == "sem_resposta":
                    continue
                rev[k] = {**ant, "linha": linha, "chat": chat, "numero": at._numero(e, chat),
                          "nome": e.get("nomes", {}).get(chat, ""), "status": "pendente", "problema": "sem_resposta",
                          "resumo": f"cliente sem resposta há {int(idade // 60)} min: “{str(it.get('x', ''))[:100]}”",
                          "retomar": "Retome a conversa: peça desculpas pela demora e responda de forma completa o que o "
                                     "cliente pediu por último (veja o histórico).",
                          "o_que_falta": "responder o cliente", "t": agora, "t_conv": it.get("t"), "regra": True}
            # 2) candidatos para a IA: mudou desde a última revisão e está parada há 10 min (conversa assentada)
            for chat, it in idx.items():
                if _ignorar_chat(at, chat, e) or agora - it.get("t", 0) > c["janela_h"] * 3600:
                    continue
                k = _chave(linha, chat)
                if rev.get(k, {}).get("t_conv") == it.get("t") and not rev.get(k, {}).get("regra"):
                    continue
                if not forcar and agora - it.get("t", 0) < 600 and k not in sujos:
                    continue
                prio = (0 if k in sujos else 1, 0 if it.get("p") == "cliente" else 1, -it.get("t", 0))
                filas.append((prio, linha, chat, it))
        filas.sort(key=lambda x: x[0])
        feitos, pend = 0, []
        for _p, linha, chat, it in filas[:maximo]:
            at = _at(linha)
            e = at._ler_estado()
            msgs = _ler_caixa(at, chat)
            if not msgs:
                continue
            k = _chave(linha, chat)
            try:
                j = _revisar_um(linha, chat, msgs, e.get("nomes", {}).get(chat, ""))
            except Exception as x:  # noqa: BLE001
                print("cérebro: revisar", k, type(x).__name__, str(x)[:150], flush=True)
                continue
            feitos += 1
            ant = rev.get(k, {})
            if rev.get(k, {}).get("regra") and rev[k].get("problema") == "sem_resposta" and it.get("p") == "cliente" \
                    and j["status"] != "pendente":
                j["status"], j["problema"] = "pendente", "sem_resposta"  # a regra manda: o cliente está sem resposta
                j["retomar"] = j.get("retomar") or rev[k]["retomar"]
            rev[k] = {"linha": linha, "chat": chat, "numero": at._numero(e, chat), "nome": e.get("nomes", {}).get(chat, ""),
                      **{x: j.get(x) for x in ("status", "situacao", "problema", "resumo", "o_que_falta", "retomar",
                                               "erro_agente", "agente", "nota")},
                      "t": agora, "t_conv": it.get("t"), "retomado": ant.get("retomado"), "ignorado": None}
            with _trava:
                d = _ler()
                if j.get("erro_agente"):
                    d["erros"].append({"t": agora, "linha": linha, "tipo": j["problema"], "x": j["erro_agente"][:400],
                                       "agente": j.get("agente") or "juliana", "cliente": ""})
                if j["status"] == "pendente" and j.get("retomar"):
                    _nota_salvar(d, linha, chat, j["retomar"], "revisão")
                    pend.append(k)
                elif j["status"] == "concluido":
                    d["notas"].pop(k, None)
                    if j["nota"] >= 8 and str(j.get("modelo") or "").strip():
                        _guardar_modelo(d, j)
                d["revisado"].get("_sujos", {}).pop(k, None)
                _salvar(d)
        _salvar_rev(rev)
        with _trava:
            d = _ler()
            d["revisado"]["ultima"] = agora
            n_p = sum(1 for v in rev.values() if v.get("status") == "pendente" and not v.get("retomado") and not v.get("ignorado"))
            _evento(d, f"🔎 revisei {feitos} conversa(s); {n_p} pendente(s) no total")
            _salvar(d)
        if c["retomar"] == "auto":
            for k, v in rev.items():
                if v.get("status") == "pendente" and v.get("retomar") and not v.get("retomado") and not v.get("ignorado"):
                    enfileirar(k, v["retomar"])
        elif c["avisar"] == "sim" and n_p and agora - _vivo.get("avisado", 0) > 3600:
            _vivo["avisado"] = agora
            _avisar(f"🧠 Cérebro: {n_p} conversa(s) pendente(s) para retomar.\n" + pendentes_texto(6)
                    + "\n\nPainel → 💬 Conversas → 🧠 Cérebro (✉️ Retomar).")
        return f"revisei {feitos} conversa(s); {n_p} pendente(s)"
    finally:
        _vivo["revisando"] = False


def _guardar_modelo(d, j):
    sit = j["situacao"]
    ms = d["modelos"].setdefault(sit, [])
    ms.append({"id": uuid.uuid4().hex[:8], "x": str(j["modelo"]).strip()[:800], "gatilho": str(j.get("gatilho") or "")[:200],
               "nota": j["nota"], "t": time.time()})
    ms.sort(key=lambda m: (m.get("nota", 0), m.get("t", 0)), reverse=True)
    d["modelos"][sit] = ms[:3]
    _evento(d, f"🏆 novo modelo de atendimento ({sit}, nota {j['nota']})")


def revisao(filtro="pendente"):
    rev = _ler_rev()
    out = []
    for k, v in rev.items():
        if filtro == "pendente" and (v.get("status") != "pendente" or v.get("ignorado")):
            continue
        if filtro == "concluido" and v.get("status") != "concluido":
            continue
        out.append({"chave": k, **v})
    out.sort(key=lambda x: x.get("t_conv") or 0, reverse=True)
    return out


def pendentes_texto(n=10):
    ls = revisao("pendente")
    if not ls:
        return "Nenhuma conversa pendente. ✅"
    return "\n".join(f"• {v.get('nome') or v.get('numero')}: {PROBLEMAS.get(v.get('problema'), v.get('problema'))} — "
                     f"{str(v.get('resumo') or '')[:120]}" + (" (✉️ já retomada)" if v.get("retomado") else "")
                     for v in ls[:n])


def ignorar(chave):
    rev = _ler_rev()
    if chave in rev:
        rev[chave]["ignorado"] = time.time()
        _salvar_rev(rev)
    return True


# ------------------------------------------------------------------ ✉️ retomar
def retomar(chave, instrucao=None):
    """A Juliana volta na conversa seguindo a orientação do cérebro (ou a sua). Devolve o texto enviado."""
    import oficiais
    rev = _ler_rev()
    v = rev.get(chave) or {}
    linha, chat = chave.split("|", 1)
    linha = int(linha)
    instrucao = str(instrucao or v.get("retomar") or "").strip()[:800]
    if not instrucao:
        raise ValueError("sem instrução para retomar")
    at = _at(linha)
    e = at._ler_estado()
    if _ignorar_chat(at, chat, e):
        raise ValueError("essa conversa é sua ou de grupo")
    if e.get("humano", {}).get(chat, 0) > time.time():
        raise ValueError("você assumiu essa conversa: responda por lá")
    if (e.get("saiu") or {}).get(chat):
        raise ValueError("esse cliente cancelou (ou recebeu o estorno): não retomo")
    import painel_api
    import pagamentos
    ficha = dict(e.get("fichas", {}).get(chat, {}).get("f", {}))
    aviso = (at._texto_ficha(ficha) + ". " if ficha else "") + \
        ("ORIENTAÇÃO DO CÉREBRO AGORA (você está RETOMANDO esta conversa; siga nesta resposta, sem dizer que recebeu "
         "orientação): " + instrucao)
    regras = oficiais.bloco() + bloco("auditor" if linha == linhas.AUDITOR else "atendimento") + \
        (at.REGRAS_PAINEL if painel_api.configurado() else "")
    at._TURNO.perfil = "paulo" if linha == linhas.AUDITOR else "juliana"
    try:
        bruto = at._perguntar_modelo(at._historico(chat), at.ler_faq() + regras, aviso)
    finally:
        at._TURNO.perfil = None
    resposta, ficha = at.separar_saida(bruto, ficha)
    resposta = re.sub(r"\[\[[A-Z_]+[^\]]*\]\]", "", resposta).strip()
    resposta = oficiais.corrigir(at.sem_marca_ia(resposta))[:1500]
    if not resposta:
        raise ValueError("a IA não gerou resposta")
    if pagamentos.afirmacao_falsa(chat, resposta):
        raise ValueError("a resposta dizia que renovou sem o sistema ter renovado: não enviei")
    at.enviar(chat, resposta)
    at._guardar(chat, "bot", resposta)
    try:
        at.diario(chat, "bot", resposta)
    except Exception:  # noqa: BLE001
        pass
    rev = _ler_rev()
    if chave in rev:
        rev[chave]["retomado"] = time.time()
        rev[chave]["retomado_x"] = resposta[:400]
        _salvar_rev(rev)
    with _trava:
        d = _ler()
        _evento(d, f"✉️ retomei {v.get('nome') or chat.split('@')[0]}: {resposta[:120]}")
        _salvar(d)
    return resposta


def enfileirar(chave, instrucao=""):
    with _trava:
        d = _ler()
        if chave not in [f["k"] for f in d["fila"]]:
            d["fila"].append({"k": chave, "x": instrucao, "t": time.time()})
        _salvar(d)
    return len(_ler()["fila"])


def retomar_todos():
    n = 0
    for v in revisao("pendente"):
        if v.get("retomar") and not v.get("retomado"):
            enfileirar(v["chave"], v["retomar"])
            n += 1
    return n


def _trabalhar_fila():
    """Um por vez, com 60–150 s entre eles e respeitando a proteção do número (silêncio, limite por hora)."""
    d = _ler()
    if not d["fila"] or time.time() < _vivo.get("proximo", 0):
        return
    item = d["fila"][0]
    linha = int(item["k"].split("|", 1)[0])
    at = _at(linha)
    try:
        import recados
        ok, por = recados._pode_agora(at, linha)
    except Exception:  # noqa: BLE001
        ok, por = True, ""
    if not ok:
        return
    with _trava:
        d = _ler()
        d["fila"] = [f for f in d["fila"] if f["k"] != item["k"]]
        _salvar(d)
    try:
        v = _ler_rev().get(item["k"], {})
        if v.get("retomado") and time.time() - v["retomado"] < 24 * 3600:
            return
        idx = _indice(at)
        chat = item["k"].split("|", 1)[1]
        if v.get("t_conv") and idx.get(chat, {}).get("t", 0) > v["t_conv"] + 5 and idx[chat].get("p") != "cliente":
            return  # já foi respondida depois da revisão
        retomar(item["k"], item.get("x"))
        try:
            import recados
            recados._contar_envio(at)
        except Exception:  # noqa: BLE001
            pass
    except Exception as x:  # noqa: BLE001
        with _trava:
            d = _ler()
            _evento(d, f"⚠️ não retomei {item['k'].split('|')[1].split('@')[0]}: {x}")
            _salvar(d)
    _vivo["proximo"] = time.time() + random.uniform(60, 150)


# ------------------------------------------------------------------ 📏 diretrizes (aprende com os erros)
CONSOLIDAR = """Você é o CÉREBRO de uma equipe de atendimento de IPTV no WhatsApp (Juliana atende; Paulo supervisiona).
Abaixo: as informações oficiais, as diretrizes atuais e os ERROS encontrados nos atendimentos recentes.
Crie no máximo 3 DIRETRIZES NOVAS que evitem esses erros (curtas, começando com "Quando" ou "Sempre"/"Nunca", sem nomes,
telefones, logins ou datas), só se não houver uma diretriz atual que já cubra. Indique também diretrizes atuais que
ficaram ERRADAS ou CONTRADIZEM as informações oficiais (para desativar). Responda SÓ JSON:
{"novas": [{"x": "...", "para": "juliana|paulo|todos", "por_que": "..."}], "desativar": ["id", ...], "resumo": "1 linha"}"""


def consolidar(forcar=False):
    """Junta os erros novos e cria/ajusta diretrizes (o Gemini confere)."""
    import oficiais
    d = _ler()
    desde = d["revisado"].get("consolidado", 0)
    erros = [x for x in d["erros"] if x["t"] > desde]
    if not erros and not forcar:
        return "nenhum erro novo"
    atuais = [x for x in d["diretrizes"] if x.get("estado") == "ativa"]
    texto = (CONSOLIDAR + "\n\n" + oficiais.bloco() + "\nDIRETRIZES ATUAIS:\n"
             + ("\n".join(f"[{x['id']}] ({x.get('para', 'todos')}) {x['x']}" for x in atuais) or "(nenhuma)")
             + "\n\nERROS RECENTES:\n" + "\n".join(f"- ({x.get('agente')}, {x.get('tipo')}) {x['x']}" for x in erros[-40:]))
    j = _json(_ia("Você melhora as regras de um time de atendimento e responde só JSON.", texto, max_tokens=1200))
    novas = [n for n in (j.get("novas") or [])[:3] if len(str(n.get("x") or "")) > 15 and not IMPOSSIVEL.search(str(n.get("x")))]
    if novas:
        try:  # 🔍 segunda opinião (Gemini)
            g = _json(_gemini("Você revisa regras de atendimento de IPTV. Informações oficiais:\n" + oficiais.bloco()
                              + "\nPropostas:\n" + "\n".join(f"{i}. {n['x']}" for i, n in enumerate(novas))
                              + '\n\nResponda SÓ JSON: {"aprovar": [índices bons], "ajustes": {"índice": "texto melhor"}, '
                                '"comentario": "1 linha"}'))
            ok = {int(i) for i in g.get("aprovar", [])}
            for i, txt in (g.get("ajustes") or {}).items():
                if int(i) < len(novas) and len(str(txt)) > 15:
                    novas[int(i)]["x"] = str(txt)
                    ok.add(int(i))
            novas = [n for i, n in enumerate(novas) if i in ok]
        except Exception as x:  # noqa: BLE001
            print("cérebro: gemini (diretrizes):", str(x)[:120], flush=True)
    with _trava:
        d = _ler()
        auto = d["cfg"].get("diretrizes_auto") == "sim"
        criadas = []
        for n in novas:
            item = {"id": uuid.uuid4().hex[:6], "x": str(n["x"]).strip()[:400], "para": n.get("para") if n.get("para") in ("juliana", "paulo") else "todos",
                    "por_que": str(n.get("por_que") or "")[:300], "origem": "cérebro", "t": time.time(),
                    "estado": "ativa" if auto else "proposta"}
            d["diretrizes"].append(item)
            criadas.append(item)
        des = []
        for x in d["diretrizes"]:
            if x["id"] in (j.get("desativar") or []) and x.get("estado") == "ativa" and x.get("origem") not in ("dono", "laboratório"):
                x["estado"], x["desfeita_t"] = ("desfeita", time.time()) if auto else ("ativa", None)
                if auto:
                    des.append(x["x"])
        ativas = [x for x in d["diretrizes"] if x.get("estado") == "ativa" and x.get("origem") not in ("dono", "laboratório")]
        for x in ativas[:-12]:  # no máximo 12 do cérebro ativas: as mais velhas saem
            x["estado"] = "desfeita"
        d["revisado"]["consolidado"] = time.time()
        _evento(d, f"📏 {len(criadas)} diretriz(es) nova(s)" + (f", {len(des)} desativada(s)" if des else "")
                + (" (aguardando você aprovar)" if criadas and not auto else ""))
        _salvar(d)
    if criadas and d["cfg"].get("avisar") == "sim":
        _avisar("🧠 Cérebro " + ("aplicou" if auto else "propõe") + " diretriz(es) nova(s) para o atendimento:\n"
                + "\n".join(f"• {x['x']}" for x in criadas) + ("\n(↩️ desfazer no painel → 🧠 Cérebro)" if auto else ""))
    return f"{len(criadas)} diretriz(es) nova(s)"


_AJUSTE_PERIGOSO = re.compile(r"(renov|ativ|liber)\w*[^.\n]{0,80}(mant\w+|com|na|para)( a)? mesma (data|validade)|mantendo (a mesma|o mesmo) (data|vencimento|validade)|"
                              r"(renov|ativ|liber)\w*[^.\n]{0,30}(sem (o |ter |confirmar |conferir )*(pagamento|comprovante)|antes do pagamento)", re.I)
_PROIBE = re.compile(r"\b(n[aã]o|nunca|jamais|nem)\b", re.I)


def ajuste_perigoso(texto):
    """Ajuste sugerido que mexeria em data/renovação de um jeito que o sistema não faz (o cliente perderia os dias ou ganharia de graça)."""
    return any(_AJUSTE_PERIGOSO.search(f) and not _PROIBE.search(f) for f in re.split(r"[.\n;]", str(texto or "")))


IMPOSSIVEL = re.compile(r"sincroniz|valid\w* (no |a |o )?(servidor|playlist|lista de canais|dns)|"
                        r"(checar|verificar|consultar) (o )?(servidor|playlist|dns)|valida[cç][aã]o t[eé]cnica", re.I)


def diretriz_add(texto, para="todos", origem="dono"):
    texto = re.sub(r"\s+", " ", str(texto or "")).strip()[:400]
    if len(texto) < 8:
        raise ValueError("escreva a diretriz")
    if origem != "dono" and IMPOSSIVEL.search(texto):
        # “validar sincronização/servidor” o sistema não tem: a Juliana prometeria e travaria o atendimento
        raise ValueError("diretriz pede algo que o sistema não faz (validar sincronização/servidor)")
    with _trava:
        d = _ler()
        item = {"id": uuid.uuid4().hex[:6], "x": texto, "para": para if para in ("juliana", "paulo") else "todos",
                "origem": origem, "t": time.time(), "estado": "ativa"}
        d["diretrizes"].append(item)
        _evento(d, f"📏 diretriz ({origem}): {texto[:100]}")
        _salvar(d)
    return item


def diretriz_mudar(did, estado):
    if estado not in ("ativa", "desfeita"):
        raise ValueError("estado inválido")
    with _trava:
        d = _ler()
        for x in d["diretrizes"]:
            if x["id"] == did:
                x["estado"] = estado
                _evento(d, f"📏 diretriz {'ativada' if estado == 'ativa' else '↩️ desfeita'}: {x['x'][:80]}")
        _salvar(d)
    return True


def modelo_apagar(mid):
    with _trava:
        d = _ler()
        for sit in list(d["modelos"]):
            d["modelos"][sit] = [m for m in d["modelos"][sit] if m["id"] != mid]
        _salvar(d)
    return True


# ------------------------------------------------------------------ 🧪 simulações (nada sai no WhatsApp)
def _cenarios_padrao():
    import oficiais
    of = oficiais.ler()
    cs = []
    if of["app"]:
        cs.append({"msg": "Oi, qual aplicativo eu tenho que baixar?", "deve": [of["app"]]})
        velho = [x.strip() for x in of["app_antigo"].split(",") if x.strip()][:1]
        if velho:
            cs.append({"msg": f"Baixei o {velho[0]}, serve?", "deve": [of["app"]]})
    if of["link_pagamento"]:
        cs.append({"msg": "me manda o link pra pagar", "deve": [of["link_pagamento"].rstrip("/")]})
        cs.append({"msg": "quero 3 telas, como faço o pagamento?", "deve": [of["link_pagamento"].rstrip("/")]})
    return cs


def _regras_juliana(at, texto_cliente=""):
    import oficiais
    import painel_api
    r = oficiais.bloco() + bloco("atendimento", texto_cliente) + (at.REGRAS_PAINEL if painel_api.configurado() else "")
    try:
        import conhecimento
        r += conhecimento.bloco()
    except Exception:  # noqa: BLE001
        pass
    return r


def simular(extras=()):
    """🧪 Clientes de mentira contra a Juliana de verdade (mesmo prompt), sem enviar nada. Confere se ela acerta."""
    if _vivo["simulando"]:
        return {"erro": "já estou simulando"}
    _vivo["simulando"] = True
    try:
        import oficiais
        at = _at(1)
        cs = _cenarios_padrao()
        for m in extras:
            if str(m).strip():
                cs.append({"msg": str(m).strip()[:300], "deve": []})
        d = _ler()
        erros = [x for x in d["erros"] if x["t"] > time.time() - 3 * 86400][-15:]
        if erros and not extras:
            try:
                g = _json(_ia("Você cria testes de atendimento e responde só JSON.",
                              "Erros recentes do atendimento:\n" + "\n".join(f"- {x['x']} (cliente: {x.get('cliente', '')})" for x in erros)
                              + '\n\nCrie até 3 mensagens de cliente (curtas, do jeito que cliente escreve no WhatsApp) que '
                                'testem se esses erros ainda acontecem. JSON: {"msgs": ["..."]}', max_tokens=400, perfil="rapido"))
                cs += [{"msg": str(m)[:300], "deve": []} for m in (g.get("msgs") or [])[:3]]
            except Exception:  # noqa: BLE001
                pass
        res = []
        for c in cs[:8]:
            hist = [{"p": "cliente", "x": c["msg"], "t": time.time()}]
            at._TURNO.perfil = "juliana"
            try:
                bruto = at._perguntar_modelo(hist, at.ler_faq() + _regras_juliana(at, c["msg"]), "")
                resp, _f = at.separar_saida(bruto, {})
                resp = re.sub(r"\[\[[A-Z_]+[^\]]*\]\]", "", resp).strip()
            except Exception as x:  # noqa: BLE001
                res.append({"msg": c["msg"], "ok": False, "resposta": "", "problema": f"erro da IA: {str(x)[:120]}"})
                continue
            finally:
                at._TURNO.perfil = None
            final = oficiais.corrigir(resp)
            faltou = [x for x in c["deve"] if x.lower() not in resp.lower()]
            ok_sozinha = not faltou
            prob = ("faltou: " + ", ".join(faltou)) if faltou else ""
            if not c["deve"]:
                try:
                    j = _json(_ia("Você confere respostas de atendimento e responde só JSON.",
                                  oficiais.bloco() + bloco() + f"\nCliente: {c['msg']}\nResposta da atendente: {resp}\n\n"
                                  'A resposta está correta e completa segundo as informações oficiais e as diretrizes? '
                                  'JSON: {"ok": true|false, "problema": "1 linha ou vazio"}', max_tokens=300))
                    ok_sozinha, prob = bool(j.get("ok")), str(j.get("problema") or "")
                except Exception:  # noqa: BLE001
                    pass
            res.append({"msg": c["msg"], "ok": ok_sozinha, "resposta": resp[:700],
                        "corrigida": final[:700] if final != resp else "", "problema": prob[:300],
                        "ok_saida": all(x.lower() in final.lower() for x in c["deve"]) if c["deve"] else ok_sozinha})
        r = {"t": time.time(), "resultados": res, "acertos": sum(1 for x in res if x["ok"]), "total": len(res)}
        os.makedirs(DIR, exist_ok=True)
        json.dump(r, open(ARQ_SIM, "w", encoding="utf-8"), ensure_ascii=False)
        with _trava:
            d = _ler()
            _evento(d, f"🧪 simulei {r['total']} cliente(s): a Juliana acertou {r['acertos']} sozinha")
            for x in res:
                if not x["ok"] and x.get("problema"):
                    d["erros"].append({"t": time.time(), "linha": 1, "tipo": "simulacao", "x": f"na simulação: {x['problema']}",
                                       "agente": "juliana", "cliente": x["msg"]})
            _salvar(d)
        return r
    finally:
        _vivo["simulando"] = False


def ultima_simulacao():
    try:
        return json.load(open(ARQ_SIM, encoding="utf-8"))
    except (OSError, ValueError):
        return {}


# ------------------------------------------------------------------ 🗣 você fala com o cérebro
ORDEM = """Você é o CÉREBRO do atendimento (acima da Juliana e do Paulo). O dono está falando com você. Decida o que
fazer e responda SÓ JSON:
{"diretrizes": [{"x": "regra curta", "para": "juliana|paulo|todos"}],
 "desativar": ["id de diretriz atual errada"],
 "nota_conversa": {"numero": "telefone do cliente, se ele falou de um cliente", "x": "orientação para essa conversa"},
 "simular": ["mensagens de cliente para testar se a Juliana já acerta (se fizer sentido)"],
 "jarvis": "pergunta ao Jarvis sobre o SERVIDOR/sistema, só se precisar conferir algo lá (senão vazio)",
 "revisar": true|false (revisar as conversas agora),
 "resposta": "o que você responde ao dono (curto, em português; diga o que fez)"}
Use o que você sabe abaixo. App/link de pagamento novos o sistema atualiza à parte (não repita em diretriz)."""


def _estado_texto():
    d = _ler()
    rev = revisao("pendente")
    return ("DIRETRIZES ATUAIS:\n" + ("\n".join(f"[{x['id']}] ({x.get('para')}) {x['x']}" for x in d["diretrizes"] if x.get("estado") == "ativa") or "(nenhuma)")
            + "\n\nAPPS: " + (", ".join(f"{a.get('nome')} ({a.get('status')})" for a in d["apps"].values()) or "(nenhum)")
            + "\n\nERROS RECENTES:\n" + ("\n".join(f"- {x['x'][:160]}" for x in d["erros"][-12:]) or "(nenhum)")
            + f"\n\nPENDENTES ({len(rev)}):\n" + pendentes_texto(8))


def ordem(texto):
    """Você manda/pergunta; o cérebro age (diretriz, nota, informação oficial, simulação, Jarvis) e responde."""
    import oficiais
    texto = str(texto or "").strip()[:2000]
    if not texto:
        raise ValueError("escreva o que quer")
    feito = []
    try:
        mud = oficiais.aprender(texto, _at(1)._chamar_modelo)
        if mud:
            feito.append("📌 informação oficial: " + "; ".join(mud))
    except Exception:  # noqa: BLE001
        pass
    j = _json(_ia("Você é o cérebro de um time de atendimento e responde só JSON.",
                  ORDEM + "\n\n" + oficiais.bloco() + _estado_texto() + "\n\nDONO: " + texto, max_tokens=1500))
    for n in (j.get("diretrizes") or [])[:4]:
        try:
            diretriz_add(n.get("x"), n.get("para") or "todos")
            feito.append("📏 diretriz: " + str(n.get("x"))[:150])
        except ValueError:
            pass
    for did in j.get("desativar") or []:
        diretriz_mudar(str(did), "desfeita")
        feito.append(f"↩️ diretriz {did} desativada")
    nc = j.get("nota_conversa") or {}
    dig = re.sub(r"\D", "", str(nc.get("numero") or ""))
    if len(dig) >= 8 and nc.get("x"):
        for linha in linhas.lista():
            at = _at(linha)
            for chat in _indice(at):
                if dig[-8:] in re.sub(r"\D", "", at._numero(at._ler_estado(), chat) + chat):
                    with _trava:
                        d = _ler()
                        _nota_salvar(d, linha, chat, nc["x"], "dono")
                        _salvar(d)
                    feito.append(f"🧭 orientação para a conversa {dig[-4:]}")
                    break
    resp_jarvis = ""
    if str(j.get("jarvis") or "").strip():
        import consulta_jarvis
        resp_jarvis = consulta_jarvis.perguntar(j["jarvis"], "cérebro do atendimento")
        feito.append("🤖 consultei o Jarvis")
    sim = None
    if j.get("simular"):
        sim = simular(j["simular"][:4])
        if sim.get("total"):
            feito.append(f"🧪 simulei: {sim['acertos']}/{sim['total']} acertos da Juliana sozinha")
    if j.get("revisar"):
        threading.Thread(target=revisar, kwargs={"forcar": True}, daemon=True).start()
        feito.append("🔎 revisão das conversas iniciada")
    resposta = str(j.get("resposta") or "").strip()
    if resp_jarvis:
        try:
            resposta = str(_ia("Você é o cérebro do atendimento; responda ao dono em português, curto.",
                               f"O dono disse: {texto}\nO Jarvis conferiu no servidor: {resp_jarvis}\nO que você fez: {'; '.join(feito)}\n"
                               "Responda ao dono (até 8 linhas).", max_tokens=600)).strip()
        except Exception:  # noqa: BLE001
            resposta += "\n\nJarvis: " + resp_jarvis
    with _trava:
        d = _ler()
        _evento(d, f"🗣 você: {texto[:120]} → " + ("; ".join(feito) or "respondi"))
        _salvar(d)
    return {"resposta": resposta, "feito": feito, "jarvis": resp_jarvis,
            "simulacao": sim if sim and sim.get("total") else None}


# ------------------------------------------------------------------ painel / laço
def apps_vistos():
    """Apps de fora da lista que apareceram nos prints dos clientes: [{nome, n}], do mais comum ao menos."""
    try:
        import app_certo
        import pagamentos as P
        with P._lock:
            rs = list((P._ler().get("apps_login") or {}).values())
        conta = {}
        for r in rs:
            n = str(r.get("app") or "").strip()
            if n and not r.get("ok") and not app_certo.achar(n):
                k = _junto(n)
                conta.setdefault(k, {"nome": n.title() if n.islower() else n, "n": 0})["n"] += 1
        return sorted(conta.values(), key=lambda x: -x["n"])[:12]
    except Exception as x:  # noqa: BLE001
        print("cérebro: apps vistos:", type(x).__name__, flush=True)
        return []


def estado():
    apps()  # (na primeira vez, põe a lista do dono)
    d = _ler()
    rev = _ler_rev()
    return {"cfg": d["cfg"], "apps": [dict(a, tem_logo=os.path.exists(_logo_arq(a["id"]))) for a in sorted(
                d["apps"].values(), key=lambda a: ({"oficial": 0, "aceito": 1}.get(a.get("status"), 2), str(a.get("nome")).lower()))],
            "apps_vistos": apps_vistos(), "diretrizes": d["diretrizes"][-60:],
            "modelos": d["modelos"], "eventos": d["eventos"][-60:], "erros": d["erros"][-40:],
            "fila": len(d["fila"]), "ultima_revisao": d["revisado"].get("ultima"),
            "revisando": _vivo["revisando"], "simulando": _vivo["simulando"],
            "pendentes": revisao("pendente"), "concluidos": revisao("concluido")[:40],
            "prontas": prontas(), "prontas_propostas": d.get("prontas_propostas", []),
            "visao": {k: v for k, v in _at(1)._VISAO.items() if k != "codigo"},
            "contagem": {s: sum(1 for v in rev.values() if v.get("status") == s) for s in ("concluido", "em_andamento", "pendente")},
            "simulacao": ultima_simulacao()}


def salvar_cfg(novo):
    with _trava:
        d = _ler()
        c = d["cfg"]
        for k, v in (novo or {}).items():
            if k not in PADRAO_CFG:
                continue
            if isinstance(PADRAO_CFG[k], bool):
                c[k] = bool(v)
            elif isinstance(PADRAO_CFG[k], int):
                try:
                    c[k] = max(1, min(int(v), 10000))
                except (TypeError, ValueError):
                    pass
            elif k == "retomar" and v in ("aprovar", "auto", "nao"):
                c[k] = v
            elif k in ("diretrizes_auto", "gemini", "avisar") and v in ("sim", "nao"):
                c[k] = v
        _evento(d, "⚙️ configuração do cérebro salva")
        _salvar(d)
    return c


def texto_telegram():
    e = estado()
    ct = e["contagem"]
    dz = [x for x in e["diretrizes"] if x.get("estado") == "ativa"]
    return (f"🧠 *Cérebro do atendimento*\n✅ {ct['concluido']} concluída(s) · ⏳ {ct['em_andamento']} em andamento · "
            f"⚠️ {ct['pendente']} pendente(s)\n📏 {len(dz)} diretriz(es) ativa(s) · 📱 {len(e['apps'])} app(s)\n\n"
            "Pendentes:\n" + pendentes_texto(8) + "\n\nPara mandar no cérebro: /mente <o que quer> (ex.: “a Juliana "
            "não está mandando o link quando pedem”). Retomar conversas: painel → 💬 Conversas → 🧠 Cérebro.")


def _laco():
    while True:
        try:
            c = cfg()
            if c.get("ligado", True):
                agora = time.time()
                if agora - _vivo.get("rev_t", 0) > c["revisar_min"] * 60:
                    _vivo["rev_t"] = agora
                    revisar()
                if agora - _vivo.get("cons_t", 0) > 6 * 3600:
                    d = _ler()
                    novos = [x for x in d["erros"] if x["t"] > d["revisado"].get("consolidado", 0)]
                    if len(novos) >= 3:
                        _vivo["cons_t"] = agora
                        consolidar()
                if c["retomar"] != "nao":
                    _trabalhar_fila()
        except Exception as x:  # noqa: BLE001
            print("cérebro:", type(x).__name__, str(x)[:200], flush=True)
        time.sleep(30)


def iniciar():
    if _vivo["ok"]:
        return
    _vivo["ok"] = True
    _vivo["rev_t"] = time.time() - cfg()["revisar_min"] * 60 + 300  # primeira revisão 5 min depois de ligar
    _vivo["cons_t"] = time.time() - 6 * 3600 + 1800
    threading.Thread(target=_laco, daemon=True, name="cerebro").start()
    threading.Thread(target=lambda: (apps(), baixar_logos(True)), daemon=True, name="logos").start()  # 📲 a lista de apps e as logos do dono


# ------------------------------------------------------------------ 🩺 diagnóstico: onde o erro nasce
def buscar_conversas(q, n=15):
    """Conversas (todos os números) pelo telefone ou nome."""
    q = str(q or "").strip().lower()
    dig = re.sub(r"\D", "", q)
    out = []
    for linha in linhas.lista():
        at = _at(linha)
        if linha != 1 and getattr(at, "LINHA", 1) != linha:
            continue
        e = at._ler_estado()
        for chat, it in _indice(at).items():
            if _ignorar_chat(at, chat, e):
                continue
            num = at._numero(e, chat)
            nome = e.get("nomes", {}).get(chat, "") or it.get("nome", "")
            if q and not ((len(dig) >= 4 and dig in re.sub(r"\D", "", num + chat)) or (not dig and q in nome.lower())):
                continue
            out.append({"chave": _chave(linha, chat), "linha": linha, "numero": num, "nome": nome, "t": it.get("t", 0),
                        "ultima": str(it.get("x", ""))[:100]})
    out.sort(key=lambda x: -x["t"])
    return out[:n]


def diagnostico(chave):
    import rastro
    linha, chat = chave.split("|", 1)
    linha = int(linha)
    at = _at(linha)
    e = at._ler_estado()
    nome = e.get("nomes", {}).get(chat, "")
    return {"chave": chave, "nome": nome, "numero": at._numero(e, chat), "rastro": rastro.ler(linha, chat, 40),
            "texto": rastro.texto(linha, chat, 40, nome), "revisao": _ler_rev().get(chave)}


DIAGNOSTICAR = """Você é o CÉREBRO do atendimento. O dono diz que esta conversa teve erro e não sabe ONDE ele nasce.
Abaixo: a conversa (como o cliente viu) e o RASTRO de cada resposta: o que a leitura de imagem/vídeo entendeu, o que a
IA quis dizer, o que foi enviado e o que o SISTEMA mudou no caminho (mensagem pronta do pagamento, trava da verdade,
correção de app/link, Paulo…). Ache o erro e diga a ORIGEM. Responda SÓ JSON:
{"erros": [{"quando": "dd/mm hh:mm", "o_que": "o erro, curto", "origem": "leitura_midia|resposta_ia|trava_sistema|mensagem_pronta|fluxo_pagamento|base_desatualizada|paulo|outro",
            "por_que": "a causa provável", "correcao": "o que mudar para não repetir"}],
 "diretriz": "uma diretriz nova que evitaria (ou vazio)",
 "mensagem_pronta": "se a origem é uma mensagem pronta: qual texto está errado (ou vazio)",
 "resumo": "2 linhas para o dono, em português simples"}"""


def diagnosticar(chave):
    """🧠 O cérebro lê o rastro e diz onde o erro nasceu (leitura, IA, trava, mensagem pronta, base…)."""
    import oficiais
    d = diagnostico(chave)
    linha, chat = chave.split("|", 1)
    msgs = _ler_caixa(_at(int(linha)), chat, 40)
    j = _json(_ia("Você acha a causa raiz de erros em atendimentos e responde só JSON.",
                  DIAGNOSTICAR + "\n\n" + oficiais.bloco() + bloco()[:3000] + "\n\nCONVERSA:\n" + _texto_conversa(msgs, int(linha))
                  + "\n\nRASTRO:\n" + d["texto"][-9000:], max_tokens=1600))
    with _trava:
        dd = _ler()
        for er in (j.get("erros") or [])[:6]:
            dd["erros"].append({"t": time.time(), "linha": int(linha), "tipo": er.get("origem") or "outro",
                                "x": f"{er.get('o_que', '')} → {er.get('por_que', '')}"[:400], "agente": "diagnóstico", "cliente": ""})
        _evento(dd, f"🩺 diagnostiquei {d['nome'] or chat.split('@')[0][-4:]}: {str(j.get('resumo') or '')[:150]}")
        _salvar(dd)
    return j


# ------------------------------------------------------------------ 📨 mensagens prontas (o sistema manda sem passar pela IA)
_PRONTA_TEMA = re.compile(r"app|aplicativo|baix|instal|login|link|pag|renov|ativ|tela|android|tv", re.I)


def prontas():
    import atend_config as C
    msgs = C.carregar()["mensagens"]
    out = []
    for k, txt in msgs.items():
        if k.startswith("pag_") or _PRONTA_TEMA.search(C.NOMES_MENSAGENS.get(k, "")):
            out.append({"chave": k, "nome": C.NOMES_MENSAGENS.get(k, k), "texto": txt,
                        "padrao": txt == C.MENSAGENS.get(k)})
    return out


PRONTAS = """Você é o CÉREBRO do atendimento. Estas são MENSAGENS PRONTAS que o sistema envia sozinho (sem passar pela
Juliana). Compare cada uma com as INFORMAÇÕES OFICIAIS, os APLICATIVOS e as DIRETRIZES abaixo. Para cada mensagem que
estiver ERRADA ou DESATUALIZADA (app antigo, aparelho errado, passo errado, link errado, contradiz uma diretriz),
reescreva mantendo o MESMO objetivo, o tom, os emojis e TODAS as variáveis entre chaves exatamente como estão (ex.:
{nome}, {login}, {vencimento}, {valor}, {app}). Para citar o app oficial use {app}. Versões separadas por || continuam
separadas por ||. Não mexa nas que estão certas. Responda SÓ JSON:
{"mudar": [{"chave": "...", "por_que": "1 linha", "texto": "texto novo"}]}"""


def prontas_revisar():
    import oficiais
    ps = prontas()
    j = _json(_ia("Você revisa mensagens de atendimento e responde só JSON.",
                  PRONTAS + "\n\n" + oficiais.bloco() + bloco()[:4000] + "\n\nMENSAGENS PRONTAS:\n"
                  + "\n".join(f"[{p['chave']}] ({p['nome']}): {p['texto']}" for p in ps), max_tokens=3000))
    validas = {p["chave"]: p["texto"] for p in ps}
    out = []
    for m in j.get("mudar") or []:
        k = str(m.get("chave") or "")
        if k not in validas or not str(m.get("texto") or "").strip():
            continue
        faltam = set(re.findall(r"\{\w+\}", validas[k])) - set(re.findall(r"\{\w+\}", m["texto"]))
        out.append({"chave": k, "por_que": str(m.get("por_que") or "")[:300], "texto": str(m["texto"])[:1500],
                    "antes": validas[k], "faltam": sorted(faltam)})
    with _trava:
        d = _ler()
        d["prontas_propostas"] = out
        _evento(d, f"📨 revisei as mensagens prontas: {len(out)} para corrigir")
        _salvar(d)
    return out


def pronta_aplicar(chave, texto):
    import atend_config as C
    texto = str(texto or "").strip()
    if chave not in C.MENSAGENS or len(texto) < 10:
        raise ValueError("mensagem inválida")
    C.salvar({"mensagens": {chave: texto}})
    with _trava:
        d = _ler()
        d["prontas_propostas"] = [p for p in d.get("prontas_propostas", []) if p["chave"] != chave]
        _evento(d, f"📨 mensagem pronta “{C.NOMES_MENSAGENS.get(chave, chave)}” atualizada")
        _salvar(d)
    return True


def aparelhos_oficial():
    import aparelho
    of = [a for a in apps().values() if a.get("status") == "oficial" and a.get("dispositivos")]
    return aparelho.so_android(of[-1]["dispositivos"] if of else "")
