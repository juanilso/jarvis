"""🧠 Memória de cada cliente, de todos os atendimentos (Juliana, auditor, número 1, 2 ou da auditoria).

A cada conversa, em segundo plano, a IA atualiza um resumo curto por TELEFONE: quem é, aparelho e aplicativo,
logins (o atual e os antigos), pagamentos e renovações, problemas que já teve e como foram resolvidos, como prefere
ser atendido e o que ficou pendente. A Juliana e o auditor leem esse resumo em toda resposta, então um cliente que
volta semanas depois não começa do zero. Você vê no painel (💬 Conversas, no alto da conversa).
"""
import json
import os
import re
import threading
import time

import jarvis_core as core

DIR = os.path.join(core.CONFIG_DIR, "atendimento", "memorias")
_trava = threading.Lock()
_rodando = set()
MIN_INTERVALO = 8 * 60      # no máximo uma atualização a cada 8 min por cliente…
MIN_MENSAGENS = 4           # …ou antes, se já vieram 4 mensagens novas


def _chave(numero, chat=""):
    d = re.sub(r"\D", "", str(numero or ""))
    if len(d) >= 12 and d.startswith("55"):
        d = d[2:]
    if len(d) == 11 and d[2] == "9":
        d = d[:2] + d[3:]
    return d if len(d) >= 8 else re.sub(r"[^\w]", "_", str(chat or "desconhecido"))[:60]


def _arq(chave):
    return os.path.join(DIR, f"{chave}.json")


def ler(numero, chat=""):
    try:
        return json.load(open(_arq(_chave(numero, chat)), encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def texto(numero, chat=""):
    m = ler(numero, chat)
    if not m.get("resumo"):
        return ""
    return ("🧠 MEMÓRIA DO CLIENTE (tudo o que já aconteceu com ele, de todos os atendimentos; atualizada "
            f"{time.strftime('%d/%m %H:%M', time.localtime(m.get('t', 0)))}; o DOSSIÊ vale mais se discordar): {m['resumo']}")


PEDIDO = """Você mantém a MEMÓRIA de um cliente de uma empresa de assinatura de TV (IPTV), para o atendimento não
recomeçar do zero. Atualize a memória abaixo com a conversa recente e os fatos do sistema. Escreva em português, em
tópicos curtos (no máximo 12 linhas, só o que for útil):
- Quem é (nome, como prefere ser tratado, humor/confiança).
- Aparelho(s) e aplicativo(s) que usa.
- Login atual e logins antigos (diga qual é o atual).
- Pagamentos e renovações (datas, valores, plano/telas) — só o que estiver nos fatos ou na conversa.
- Problemas que já teve e COMO foram resolvidos.
- O que ficou pendente agora (se houver).
Não invente nada; não coloque senhas. Mantenha o que continua verdade da memória antiga e corrija o que mudou.
Responda SÓ com a memória nova.

MEMÓRIA ANTIGA:
{antiga}

FATOS DO SISTEMA:
{fatos}

CONVERSA RECENTE:
{conversa}"""


def atualizar_agora(at, chat, numero, forcar=False):
    """Atualiza a memória deste cliente (bloqueante). at = o módulo do atendimento da linha."""
    chave = _chave(numero, chat)
    m = ler(numero, chat)
    hist = at._historico(chat)
    novos = [x for x in hist if x.get("t", 0) > m.get("ate", 0)]
    if not forcar and (not novos or (time.time() - m.get("t", 0) < MIN_INTERVALO and len(novos) < MIN_MENSAGENS)):
        return False
    try:
        import pagamentos
        fatos = pagamentos.dossie(chat)
    except Exception:  # noqa: BLE001
        fatos = ""
    conversa = "\n".join(f"{time.strftime('%d/%m %H:%M', time.localtime(x.get('t', 0)))} "
                         f"{'Cliente' if x['p'] == 'cliente' else 'Atendimento'}: {x['x'][:350]}" for x in hist[-30:])
    r = at._chamar_modelo("Você mantém memórias curtas e corretas de clientes.",
                          [{"role": "user", "content": PEDIDO.format(antiga=m.get("resumo") or "(nenhuma)",
                                                                     fatos=fatos or "(nada)", conversa=conversa or "(nada)")}],
                          max_tokens=600, tempo=90, perfil="rapido").strip()
    if not r:
        return False
    novo = {"resumo": r[:2500], "t": time.time(), "ate": max([x.get("t", 0) for x in hist] or [time.time()]),
            "chat": chat, "numero": re.sub(r"\D", "", str(numero or "")), "linha": getattr(at, "LINHA", 1)}
    os.makedirs(DIR, exist_ok=True)
    with _trava:
        tmp = _arq(chave) + ".tmp"
        json.dump(novo, open(tmp, "w", encoding="utf-8"), ensure_ascii=False)
        os.replace(tmp, _arq(chave))
    return True


def agendar(at, chat, numero):
    """Depois de cada resposta: atualiza em segundo plano (sem atrasar o cliente)."""
    chave = _chave(numero, chat)
    with _trava:
        if chave in _rodando:
            return
        _rodando.add(chave)

    def _rodar():
        try:
            time.sleep(20)  # deixa o cliente responder/agrupar antes
            atualizar_agora(at, chat, numero)
        except Exception as x:  # noqa: BLE001
            print("memória do cliente:", type(x).__name__, str(x)[:150], flush=True)
        finally:
            with _trava:
                _rodando.discard(chave)
    threading.Thread(target=_rodar, daemon=True, name="memoria-cliente").start()
