#!/usr/bin/env python3
"""Leitor de pagamentos: lê, na SUA conta do Telegram, só a conversa com o bot de pagamentos e repassa cada aviso
“Pagamento recebido” (de qualquer gateway; formatos em aviso_pagamento.py) ao Jarvis.

Por que uma conta e não o bot do Jarvis? O Telegram não deixa um bot ler a conversa privada entre você e
outro bot, nem mensagens de outros bots em grupos. Este leitor:
  - só ESCUTA a conversa com PAGAMENTOS_BOT: o @usuário ou o nome do bot, ou de um grupo/canal SEU onde ele escreve
    (não lê outras conversas, não envia nada, não marca como lido);
  - do bot antigo (PAGAMENTOS_BOT_MED, padrão @DastDePixPartnerBot) lê só as contestações (MED), nunca os pagamentos:
    o mesmo pagamento chegando pelos dois seria renovado duas vezes;
  - ao ligar, recupera os pagamentos das últimas 24 h (o Jarvis ignora os já processados);
  - roda num contêiner separado; a sessão fica no volume "pagamentos-sessao".
Para desconectar a qualquer momento: Telegram → Configurações → Dispositivos → encerrar "Jarvis leitor".

Uso:
  primeira vez (login com código):  python3 leitor_pagamentos.py --login
  serviço:                          python3 leitor_pagamentos.py
"""
import asyncio
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.request

from telethon import TelegramClient, events

from aviso_pagamento import eh_med, eh_pagamento

API_ID = int(os.environ.get("TG_API_ID") or 0)
API_HASH = os.environ.get("TG_API_HASH", "")
BOT = os.environ.get("PAGAMENTOS_BOT", "").strip().lstrip("@")  # vazio = acha sozinho pela conversa com os pagamentos
BOT_MED = os.environ.get("PAGAMENTOS_BOT_MED", "DastDePixPartnerBot").strip().lstrip("@")
SESSAO = os.environ.get("TG_SESSAO", "/sessao/leitor")
GATILHO = os.environ.get("JARVIS_GATILHO_URL", "http://jarvisweb:8090/api/gatilho")
TOKEN = os.environ.get("JARVIS_GATILHO_TOKEN", "")


def _norm(t):
    """“painel-novo_bot”, “@PainelNovo_bot” e “Painel Novo Bot” são o mesmo nome."""
    n = re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKD", str(t or "")).encode("ascii", "ignore").decode().lower())
    return n[:-3] if n.endswith("bot") and len(n) > 6 else n


def enviar_ao_jarvis(texto, origem="nova"):
    req = urllib.request.Request(GATILHO, data=json.dumps({"acao": "pagamento", "texto": texto,
                                                           "fonte": "leitor-telegram " + origem}).encode(),
                                 headers={"Authorization": "Bearer " + TOKEN, "Content-Type": "application/json"})
    for tentativa in range(5):  # o painel pode estar reiniciando
        try:
            with urllib.request.urlopen(req, timeout=90) as r:
                return json.loads(r.read().decode() or "{}")
        except urllib.error.HTTPError as e:
            return {"ok": False, "erro": f"HTTP {e.code}: {e.read().decode('utf-8', 'replace')[:200]}"}
        except Exception as e:  # noqa: BLE001
            print(f"jarvis indisponível ({type(e).__name__}); nova tentativa em {10 * (tentativa + 1)} s", flush=True)
            time.sleep(10 * (tentativa + 1))
    return {"ok": False, "erro": "Jarvis não respondeu"}


async def repassar(texto, origem, so_med=False):
    if not eh_med(texto) and (so_med or not eh_pagamento(texto)):
        return
    r = await asyncio.to_thread(enviar_ao_jarvis, texto, origem)
    estado = "já processado" if r.get("repetido") else (r.get("resumo") or r.get("erro") or "?")
    print(f"[{origem}] pagamento #{r.get('id', '?')}: {estado}", flush=True)


def _confiavel(ent):
    """Só um bot, ou um grupo/canal criado ou administrado por você. Uma pessoa com o nome igual ao do bot não vale: ela
    poderia mandar um “Pagamento recebido” falso."""
    return bool(getattr(ent, "bot", False) or getattr(ent, "creator", False) or getattr(ent, "admin_rights", None))


def _do_bot(m, ent):
    """A mensagem é do bot (ou do canal)? Num grupo, texto escrito por uma pessoa não vale como aviso."""
    if getattr(ent, "bot", False):
        return not getattr(m, "out", False)
    if getattr(m, "post", False):
        return True
    return bool(getattr(getattr(m, "sender", None), "bot", False))


async def _pelo_usuario(cli, nome):
    if re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{3,31}", nome or ""):  # @usuário do Telegram só tem letras, números e _
        try:
            ent = await cli.get_entity(nome)
            return ent if _confiavel(ent) else None
        except (ValueError, TypeError):
            pass
    return None


async def achar_bot(cli):
    """A conversa dos pagamentos: pelo @usuário ou nome configurado; sem nada configurado, a conversa com bot que tem o aviso
    “Pagamento recebido” mais novo."""
    if BOT:
        alvo, iguais = _norm(BOT), []
        async for d in cli.iter_dialogs(limit=500):  # primeiro nas SUAS conversas: um @ parecido pode ser o bot de outra pessoa
            ent = d.entity
            if not _confiavel(ent):
                continue
            if (getattr(ent, "username", None) or "").lower() == BOT.lower():
                return ent
            if alvo in (_norm(getattr(ent, "username", "")), _norm(d.name)):
                iguais.append(ent)
        if len(iguais) == 1:
            return iguais[0]
        ent = None if iguais else await _pelo_usuario(cli, BOT)
        if ent:
            async for _m in cli.iter_messages(ent, limit=1):
                return ent
        sys.exit((f"Achei {len(iguais)} conversas com o nome “{BOT}”. " if iguais else f"Não achei o bot nem grupo/canal seu chamado “{BOT}”. ")
                 + "Abra a conversa no Telegram, toque no nome no topo e copie o @usuário. Depois rode: "
                   "./pagamentos-configurar.sh bot @usuario")
    candidatos = []
    async for d in cli.iter_dialogs(limit=300):
        ent = d.entity
        if not getattr(ent, "bot", False):
            continue
        async for m in cli.iter_messages(ent, limit=30):
            if eh_pagamento(m.raw_text) and _do_bot(m, ent):
                candidatos.append((m.date, ent))
                break
    if not candidatos:
        sys.exit("Não achei nenhuma conversa com bot que tenha o aviso “Pagamento recebido”. "
                 "Abra a conversa no Telegram, toque no nome no topo e copie o @usuário. Depois rode: "
                 "./pagamentos-configurar.sh bot @usuario")
    candidatos.sort(key=lambda x: x[0], reverse=True)
    if len(candidatos) > 1:
        nomes = ", ".join("@" + (c.username or str(c.id)) for _t, c in candidatos)
        print(f"⚠️ Mais de um bot com pagamentos ({nomes}); usando o que avisou por último. "
              "Para fixar: ./pagamentos-configurar.sh bot @usuario", flush=True)
    return candidatos[0][1]


def _primeira_vez(ent):
    """Nunca li esta conversa antes? Os avisos das últimas 24 h são só anotados (sem mensagem atrasada a cada cliente)."""
    arq = SESSAO + ".lidos.json"
    try:
        lidos = json.load(open(arq, encoding="utf-8"))
    except (OSError, ValueError):
        lidos = []
    if ent.id in lidos:
        return False
    try:
        json.dump(lidos + [ent.id], open(arq, "w", encoding="utf-8"))
    except OSError as e:
        print("não consegui guardar a marca de leitura:", e, flush=True)
    return True


def _nome(ent):
    u = getattr(ent, "username", None)
    return "@" + u if u else f"“{getattr(ent, 'title', None) or getattr(ent, 'first_name', None) or ent.id}”"


async def achar_med(cli, bot):
    """O bot antigo, só para as contestações (MED). None se não houver ou se for o mesmo."""
    if not BOT_MED or BOT_MED.lower() in ("nao", "não", "-"):
        return None
    ent = await _pelo_usuario(cli, BOT_MED)
    return ent if ent is not None and ent.id != bot.id and getattr(ent, "bot", False) else None


async def principal(login):
    if not API_ID or not API_HASH:
        sys.exit("Falta TG_API_ID e TG_API_HASH (veja ./pagamentos-configurar.sh)")
    if not TOKEN and not login:
        sys.exit("Falta JARVIS_GATILHO_TOKEN (rode ./automacoes-configurar.sh e depois ./pagamentos-configurar.sh)")
    cli = TelegramClient(SESSAO, API_ID, API_HASH, device_model="Jarvis leitor", app_version="1.14",
                         system_version="pagamentos")
    if login:
        await cli.start()  # pede telefone, código e senha de 2 etapas (se tiver)
        eu = await cli.get_me()
        bot = await achar_bot(cli)
        print(f"✅ Conectado como {eu.first_name} · vou ler só a conversa com {_nome(bot)}")
        await cli.disconnect()
        return
    await cli.connect()
    if not await cli.is_user_authorized():
        sys.exit("Sessão não autorizada. Rode: ./pagamentos-configurar.sh")
    bot = await achar_bot(cli)

    med = await achar_med(cli, bot)

    async def tratar(m, origem, ent):
        try:
            if not getattr(ent, "bot", False) and not getattr(m, "post", False):
                await m.get_sender()  # grupo: precisa saber se quem escreveu foi o bot
        except Exception as e:  # noqa: BLE001
            print("remetente:", type(e).__name__, flush=True)
        if _do_bot(m, ent):
            await repassar(m.raw_text, origem, so_med=ent is med)

    for ent in [bot] + ([med] if med else []):
        @cli.on(events.NewMessage(chats=ent))
        async def nova(ev, ent=ent):
            await tratar(ev.message, "nova", ent)

        @cli.on(events.MessageEdited(chats=ent))
        async def editada(ev, ent=ent):
            await tratar(ev.message, "editada", ent)

    limite = time.time() - 24 * 3600  # recupera o que chegou enquanto estava desligado
    achei = estranhas = 0
    for ent in [bot] + ([med] if med else []):
        origem = "recuperada" + (" primeira" if _primeira_vez(ent) else "")
        antigas = [m async for m in cli.iter_messages(ent, limit=150) if m.date.timestamp() > limite]
        for m in reversed(antigas):
            if ent is bot:
                achei += eh_pagamento(m.raw_text)
                estranhas += bool(not eh_pagamento(m.raw_text) and re.search(r"pagador|pagamento.{0,12}recebid", m.raw_text or "", re.I))
            await tratar(m, origem, ent)
    print(f"📥 Últimas 24 h: {achei} aviso(s) de pagamento reconhecido(s)"
          + (f" · ⚠️ {estranhas} parecem pagamento, mas não reconheci o formato (cole um no 🧪 Testar um pagamento do painel)"
             if estranhas else ""), flush=True)
    print(f"👂 Lendo pagamentos de {_nome(bot)} (só leitura)" + (f" · contestações (MED) de {_nome(med)}" if med else ""), flush=True)
    await cli.run_until_disconnected()


if __name__ == "__main__":
    asyncio.run(principal("--login" in sys.argv))
