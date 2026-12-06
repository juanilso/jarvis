"""🔒 Telegram pessoal no painel: a SUA conta do Telegram (como um aparelho a mais, igual ao Telegram Desktop),
para ler e responder as suas conversas pelo painel, sem o celular.

Sigilo (regras fixas):
- A conexão (sessão + api_id/api_hash) fica CIFRADA no disco com uma senha só sua (scrypt + Fernet). Sem a senha,
  o arquivo não serve para nada — nem para os agentes, que rodam na mesma máquina.
- Aberta, fica só na memória e FECHA sozinha após 20 min sem uso (ou no botão 🔒 Fechar / reinício do painel).
- Mensagens NUNCA são gravadas: são buscadas no Telegram na hora. Nada vai para o 📨 Telegram do Jarvis, para o
  resumo, para logs, para a base de conhecimento, nem para nenhuma IA (este módulo não é chamado por agente nenhum).
- A senha de verificação em duas etapas do Telegram é digitada por você e usada uma vez; não é guardada.
- Desconectar encerra a sessão no Telegram (some de Configurações → Dispositivos) e apaga o arquivo.
- Chat secreto (🔒 cadeado) não aparece: o Telegram só o abre no aparelho em que foi criado.
"""
import asyncio
import base64
import hashlib
import json
import os
import threading
import time

import jarvis_core as core

DIR = os.path.join(core.CONFIG_DIR, "tgpessoal")
ARQ = os.path.join(DIR, "conta.json")
ABERTO_MIN = 20
MAX_FALHAS = 5

_loop = None
_lock = threading.Lock()
_st = {"cliente": None, "ate": 0, "nome": "", "login": None, "falhas": 0, "bloqueado_ate": 0}


class Erro(Exception):
    pass


# ------------------------------------------------------------------ infraestrutura
def _rodar(coro, timeout=45):
    global _loop
    with _lock:
        if _loop is None:
            _loop = asyncio.new_event_loop()
            threading.Thread(target=_loop.run_forever, daemon=True, name="tg-pessoal").start()
            threading.Thread(target=_vigia, daemon=True, name="tg-pessoal-vigia").start()
    return asyncio.run_coroutine_threadsafe(coro, _loop).result(timeout)


def _vigia():
    while True:
        time.sleep(20)
        if _st["cliente"] and time.time() > _st["ate"]:
            try:
                fechar()
            except Exception:  # noqa: BLE001
                pass


def _chave(senha, sal):
    k = hashlib.scrypt(senha.encode(), salt=sal, n=2 ** 15, r=8, p=1, dklen=32, maxmem=128 * 1024 * 1024)
    return base64.urlsafe_b64encode(k)


def _cifrar(senha, dados):
    from cryptography.fernet import Fernet
    sal = os.urandom(16)
    return {"sal": base64.b64encode(sal).decode(), "blob": Fernet(_chave(senha, sal)).encrypt(json.dumps(dados).encode()).decode()}


def _decifrar(senha, reg):
    from cryptography.fernet import Fernet, InvalidToken
    try:
        return json.loads(Fernet(_chave(senha, base64.b64decode(reg["sal"]))).decrypt(reg["blob"].encode()))
    except InvalidToken:
        raise Erro("senha incorreta")


def _ler():
    try:
        return json.load(open(ARQ, encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _gravar(reg):
    os.makedirs(DIR, mode=0o700, exist_ok=True)
    fd = os.open(ARQ + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(reg, f)
    os.replace(ARQ + ".tmp", ARQ)


def _novo_cliente(sessao, api_id, api_hash):
    from telethon import TelegramClient
    from telethon.sessions import StringSession
    return TelegramClient(StringSession(sessao or ""), int(api_id), api_hash, device_model="Jarvis · painel",
                          system_version="Jarvis", app_version="1.0", lang_code="pt", system_lang_code="pt-BR")


def _usar():
    if not _st["cliente"]:
        raise Erro("fechado: abra com a sua senha")
    if time.time() > _st["ate"]:
        fechar()
        raise Erro("fechou por inatividade: abra de novo")
    _st["ate"] = time.time() + ABERTO_MIN * 60
    return _st["cliente"]


# ------------------------------------------------------------------ estado / login
def estado():
    reg = _ler()
    lg = _st["login"]
    return {"configurado": bool(reg), "aberto": bool(_st["cliente"]), "nome": _st["nome"] or (reg or {}).get("nome", ""),
            "fecha_em_min": max(0, round((_st["ate"] - time.time()) / 60)) if _st["cliente"] else 0,
            "login_passo": lg["passo"] if lg and time.time() - lg["t"] < 600 else None}


def iniciar_login(api_id, api_hash, telefone, senha_local):
    """1º passo: manda o código do Telegram para o seu app (ou SMS)."""
    api_id = str(api_id or "").strip()
    api_hash = str(api_hash or "").strip()
    telefone = "+" + "".join(c for c in str(telefone or "") if c.isdigit())
    if not api_id.isdigit() or len(api_hash) < 20:
        raise Erro("api_id (número) e api_hash (32 letras/números) de my.telegram.org")
    if len(telefone) < 11:
        raise Erro("telefone com DDI e DDD, ex.: +55 11 99999-8888")
    if len(senha_local or "") < 8:
        raise Erro("crie uma senha com pelo menos 8 caracteres para abrir o Telegram pessoal")
    if _ler():
        raise Erro("já existe uma conta conectada: desconecte antes de conectar outra")

    async def _c():
        cli = _novo_cliente("", api_id, api_hash)
        await cli.connect()
        enviado = await cli.send_code_request(telefone)
        return cli, enviado.phone_code_hash

    try:
        cli, hash_ = _rodar(_c())
    except Erro:
        raise
    except Exception as e:  # noqa: BLE001
        raise Erro(f"o Telegram recusou: {type(e).__name__}: {e}"[:300])
    _st["login"] = {"cli": cli, "tel": telefone, "hash": hash_, "api_id": api_id, "api_hash": api_hash,
                    "senha": senha_local, "passo": "codigo", "t": time.time()}
    return "código enviado: veja no seu app do Telegram (mensagem do “Telegram”) ou SMS"


def confirmar_codigo(codigo):
    lg = _st["login"]
    if not lg or time.time() - lg["t"] > 600:
        raise Erro("o login expirou: comece de novo")
    from telethon import errors

    async def _c():
        try:
            await lg["cli"].sign_in(phone=lg["tel"], code=str(codigo).strip().replace(" ", ""), phone_code_hash=lg["hash"])
            return "ok"
        except errors.SessionPasswordNeededError:
            return "2fa"

    try:
        r = _rodar(_c())
    except Exception as e:  # noqa: BLE001
        raise Erro(f"código não aceito: {type(e).__name__}"[:200])
    if r == "2fa":
        lg["passo"] = "2fa"
        return "a sua conta tem verificação em duas etapas: digite a senha dela"
    return _concluir()


def confirmar_2fa(senha_tg):
    lg = _st["login"]
    if not lg or lg["passo"] != "2fa" or time.time() - lg["t"] > 600:
        raise Erro("o login expirou: comece de novo")
    try:
        _rodar(lg["cli"].sign_in(password=str(senha_tg)))
    except Exception as e:  # noqa: BLE001
        raise Erro(f"senha de duas etapas não aceita: {type(e).__name__}"[:200])
    return _concluir()


def _concluir():
    lg = _st["login"]
    cli = lg["cli"]

    async def _c():
        eu = await cli.get_me()
        return cli.session.save(), " ".join(x for x in (eu.first_name, eu.last_name) if x) or (eu.username or "")

    sessao, nome = _rodar(_c())
    reg = _cifrar(lg["senha"], {"sessao": sessao, "api_id": lg["api_id"], "api_hash": lg["api_hash"]})
    reg.update({"nome": nome, "criado": time.time()})
    _gravar(reg)
    _st.update({"cliente": cli, "ate": time.time() + ABERTO_MIN * 60, "nome": nome, "login": None})
    return f"conectado como {nome}"


def cancelar_login():
    lg, _st["login"] = _st["login"], None
    if lg:
        try:
            _rodar(lg["cli"].disconnect(), 15)
        except Exception:  # noqa: BLE001
            pass


def abrir(senha_local):
    if time.time() < _st["bloqueado_ate"]:
        raise Erro(f"muitas tentativas erradas: espere {round((_st['bloqueado_ate'] - time.time()) / 60) + 1} min")
    reg = _ler()
    if not reg:
        raise Erro("nenhuma conta conectada")
    if _st["cliente"]:
        _st["ate"] = time.time() + ABERTO_MIN * 60
        return "já está aberto"
    try:
        d = _decifrar(senha_local, reg)
    except Erro:
        _st["falhas"] += 1
        if _st["falhas"] >= MAX_FALHAS:
            _st["falhas"], _st["bloqueado_ate"] = 0, time.time() + 15 * 60
        raise
    _st["falhas"] = 0

    async def _c():
        cli = _novo_cliente(d["sessao"], d["api_id"], d["api_hash"])
        await cli.connect()
        if not await cli.is_user_authorized():
            await cli.disconnect()
            return None
        await cli.get_dialogs(limit=80)  # carrega os contatos na memória (para abrir as conversas pelo id)
        return cli

    cli = _rodar(_c(), 60)
    if not cli:
        raise Erro("o Telegram encerrou esta conexão (talvez em Dispositivos): desconecte e conecte de novo")
    _st.update({"cliente": cli, "ate": time.time() + ABERTO_MIN * 60, "nome": reg.get("nome", "")})
    return "aberto"


def fechar():
    cli, _st["cliente"], _st["ate"] = _st["cliente"], None, 0
    if cli:
        try:
            _rodar(cli.disconnect(), 15)
        except Exception:  # noqa: BLE001
            pass
    return "fechado"


def desconectar(senha_local=""):
    """Encerra a sessão no Telegram (precisa estar aberto ou da senha) e apaga o arquivo daqui."""
    aviso = ""
    try:
        if not _st["cliente"] and senha_local:
            abrir(senha_local)
        if _st["cliente"]:
            _rodar(_st["cliente"].log_out(), 30)
        else:
            aviso = " (não consegui encerrar no Telegram: encerre “Jarvis · painel” em Configurações → Dispositivos)"
    except Exception as e:  # noqa: BLE001
        aviso = f" (não consegui encerrar no Telegram: {type(e).__name__}; encerre em Configurações → Dispositivos)"
    _st.update({"cliente": None, "ate": 0, "nome": ""})
    try:
        os.remove(ARQ)
    except OSError:
        pass
    return "desconectado e apagado daqui" + aviso


# ------------------------------------------------------------------ conversas (só texto, nada gravado)
def _rotulo(m):
    for attr, r in (("photo", "[foto]"), ("video", "[vídeo]"), ("voice", "[áudio]"), ("audio", "[áudio]"),
                    ("sticker", "[figurinha]"), ("gif", "[gif]"), ("document", "[arquivo]"), ("contact", "[contato]"),
                    ("geo", "[localização]"), ("poll", "[enquete]")):
        try:
            if getattr(m, attr, None):
                return r
        except Exception:  # noqa: BLE001
            continue
    return "[mídia]" if getattr(m, "media", None) else ""


def _texto_msg(m):
    return " ".join(x for x in (_rotulo(m), getattr(m, "message", "") or "") if x) or "(mensagem sem texto)"


def _nome(ent):
    if ent is None:
        return ""
    return getattr(ent, "title", None) or " ".join(x for x in (getattr(ent, "first_name", None), getattr(ent, "last_name", None))
                                                    if x) or getattr(ent, "username", None) or ""


def conversas(limite=60):
    cli = _usar()

    async def _c():
        out = []
        for d in await cli.get_dialogs(limit=min(int(limite), 150)):
            m = d.message
            out.append({"id": str(d.id), "nome": d.name or "(sem nome)", "nao_lidas": d.unread_count or 0,
                        "tipo": "grupo" if d.is_group else "canal" if d.is_channel else "pessoa",
                        "x": _texto_msg(m)[:120] if m else "", "eu": bool(m and m.out),
                        "t": m.date.timestamp() if m and m.date else 0, "fixada": bool(getattr(d, "pinned", False))})
        return out

    return _rodar(_c())


def mensagens(chat_id, limite=60, marcar_lido=True):
    cli = _usar()
    cid = int(chat_id)

    async def _c():
        ms = await cli.get_messages(cid, limit=min(int(limite), 200))
        if marcar_lido and ms:
            try:
                await cli.send_read_acknowledge(cid, ms[0])
            except Exception:  # noqa: BLE001
                pass
        out = []
        for m in reversed(list(ms)):
            if getattr(m, "action", None):  # “fulano entrou no grupo” etc.
                continue
            out.append({"id": m.id, "x": _texto_msg(m), "eu": bool(m.out), "t": m.date.timestamp() if m.date else 0,
                        "de": "" if m.out else _nome(getattr(m, "sender", None))})
        return out

    return _rodar(_c())


def enviar(chat_id, texto):
    cli = _usar()
    texto = str(texto or "").strip()
    if not texto:
        raise Erro("mensagem vazia")
    _rodar(cli.send_message(int(chat_id), texto[:4000]))
    return "enviado"
