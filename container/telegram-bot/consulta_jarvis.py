"""🤖 A Juliana e o auditor perguntam ao Jarvis sobre o SISTEMA (só leitura).

Quando precisam de algo que não está na conversa nem no dossiê — um canal está fora do ar? o servidor está instável?
como funciona tal coisa no painel? esse login existe em outro servidor? — escrevem [[JARVIS: pergunta]]. O Jarvis (o
mesmo orquestrador, com as ferramentas do Xtream e dos servidores) responde em poucas linhas, sem alterar nada, e o
agente continua a conversa com o cliente usando a resposta. Também usado quando você pergunta ao auditor sobre o sistema.
"""
import re
import threading
import time

import jarvis_core as core

_sem = threading.BoundedSemaphore(2)
_cache = {}
TEMPO = 240

REGRA = """Você é o JARVIS respondendo a uma CONSULTA da equipe de atendimento (Juliana e o auditor) sobre o sistema
do dono (servidor Xtream, canais, painel de revenda, aplicativos, logins). Regras:
- SÓ LEITURA: consulte e confira; NÃO altere nada, NÃO renove, NÃO reinicie, NÃO crie propostas.
- Responda em no máximo 6 linhas, objetivas, em português, com o que foi CONFERIDO agora (diga quando não deu para conferir).
- Nunca inclua senhas, chaves, tokens, IPs internos ou dados de outros clientes.
"""


def _regras_ferramentas():
    extra = []
    for mod in ("xtream", "servidores"):
        try:
            extra.append(__import__(mod).REGRA)
        except Exception:  # noqa: BLE001
            pass
    return "\n\n".join(extra)


def perguntar(pergunta, contexto="", tempo=TEMPO):
    """Pergunta ao Jarvis e devolve a resposta (texto curto). Nunca levanta erro: devolve um aviso."""
    pergunta = re.sub(r"\s+", " ", str(pergunta or "")).strip()[:600]
    if not pergunta:
        return "(pergunta vazia)"
    chave = pergunta.lower()
    hit = _cache.get(chave)
    if hit and time.time() - hit[0] < 600:
        return hit[1]
    if not _sem.acquire(timeout=60):
        return "o Jarvis está ocupado com outras consultas agora"
    try:
        partes, erros = [], []
        ex = core.Execucao()

        def ev(e):
            if e.get("tipo") == "resposta" and e.get("texto"):
                partes.append(e["texto"])
            elif e.get("tipo") == "erro":
                erros.append(e.get("texto", "erro"))

        prompt = f"[Consulta do atendimento{(' · ' + contexto) if contexto else ''}]\n{pergunta}"
        t = threading.Thread(target=lambda: ex.rodar(core.Estado("atendimento-consulta"), prompt, False, ev,
                                                     projeto="atendimento-consulta", usar_sessao=False,
                                                     sistema=REGRA + "\n\n" + _regras_ferramentas(), orquestrador=False),
                             daemon=True)
        t.start()
        t.join(tempo)
        if t.is_alive():
            ex.parar()
            return "o Jarvis demorou demais para conferir; tente de novo em instantes"
        resp = "\n".join(partes).strip()
        resp = resp[-1500:] if resp else ("não consegui consultar o Jarvis (" + "; ".join(erros)[:150] + ")" if erros
                                          else "o Jarvis não respondeu")
        _cache[chave] = (time.time(), resp)
        return resp
    except Exception as x:  # noqa: BLE001
        return f"não consegui consultar o Jarvis ({type(x).__name__})"
    finally:
        _sem.release()


def extrair(resposta):
    """[[JARVIS: pergunta]] → (texto sem a marca, pergunta ou "")."""
    m = re.search(r"\[\[JARVIS:?\s*([^\]]+)\]\]", resposta or "")
    if not m:
        return resposta, ""
    return re.sub(r"\s*\[\[JARVIS[^\]]*\]\]\s*", " ", resposta).strip(), m.group(1).strip()
