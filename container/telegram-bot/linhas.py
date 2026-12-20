"""Números de WhatsApp do atendimento ("linhas").

Linha 1: o WhatsApp de sempre (serviço whatsapp, n8n → Jarvis), módulos atendimento / vigia_whatsapp / atend_config.
Linha 2: um segundo WAHA (serviço whatsapp2), ligado com ./whatsapp2-configurar.sh (WHATSAPP2=1 no .env.atendimento).
  Usa CÓPIAS dos mesmos módulos, com pasta, base de respostas, configurações, vigia e estado próprios.
  As mensagens chegam direto do WAHA2 ao painel (/api/waha/2?k=…), sem passar pelo n8n.
Linha 3: o número da 🕵️ AUDITORIA (serviço whatsapp3, ./auditor-configurar.sh, WHATSAPP3=1). Mesmo esquema da linha 2,
  mas quem atende é o auditor (auditor.py): fala com você (avisos, ordens) e com os clientes que chamarem nele.
Linhas 4 e 5: mais números de ATENDIMENTO (Juliana), iguais ao 2 (serviços whatsapp4/whatsapp5,
  ./whatsapp-numero-configurar.sh 4 "Nome", WHATSAPP4=1 / WHATSAPP5=1).
"""
import importlib.util
import json
import os
import re
import secrets
import sys
import threading

import jarvis_core as core

PASTA = os.path.dirname(os.path.abspath(__file__))
_cache = {}
_trava = threading.Lock()


NUMEROS = (1, 2, 3, 4, 5)
EXTRAS = (2, 3, 4, 5)  # cada um é um WAHA próprio (serviço whatsappN), ligado por WHATSAPPN=1
HERDAM = (4, 5)  # números novos: começam com a configuração, a base, os procedimentos e os materiais do número 1
AUDITOR = 3  # a linha 3 é sempre a da auditoria


def script(n):
    """Comando na VPS que liga o número n."""
    return "./auditor-configurar.sh" if int(n) == AUDITOR else f"./whatsapp-numero-configurar.sh {int(n)}"


def atendimento_lista():
    """Números ligados que atendem clientes (todos menos a auditoria)."""
    return [n for n in lista() if n != AUDITOR]


def ativa(n):
    try:
        n = int(n)
    except (TypeError, ValueError):
        return False
    if n == 1:
        return True
    return n in EXTRAS and os.environ.get(f"WHATSAPP{n}", "").strip().lower() in ("1", "sim", "true", "on")


def lista():
    return [n for n in NUMEROS if ativa(n)]


def nome(n):
    n = int(n)
    if n == 1:
        return os.environ.get("WHATSAPP1_NOME", "Número 1")
    if n == AUDITOR:
        return os.environ.get("WHATSAPP3_NOME", "🕵️ Auditoria")
    return os.environ.get(f"WHATSAPP{n}_NOME", f"Número {n}")


def _copia(nome_mod, arquivo, trocar):
    """Carrega uma cópia independente de um módulo, trocando temporariamente módulos que ele importa."""
    spec = importlib.util.spec_from_file_location(nome_mod, os.path.join(PASTA, arquivo))
    mod = importlib.util.module_from_spec(spec)
    antes = {k: sys.modules.get(k) for k in trocar}
    sys.modules.update(trocar)
    try:
        spec.loader.exec_module(mod)
    finally:
        for k, v in antes.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v
    sys.modules[nome_mod] = mod
    return mod


def chave_webhook(pasta):
    """Senha do endereço que o WAHA2 chama (fica só no servidor)."""
    arq = os.path.join(pasta, "webhook.key")
    try:
        k = open(arq, encoding="utf-8").read().strip()
        if len(k) >= 24:
            return k
    except OSError:
        pass
    os.makedirs(pasta, exist_ok=True)
    k = secrets.token_urlsafe(32)
    with open(arq, "w", encoding="utf-8") as f:
        f.write(k)
    os.chmod(arq, 0o600)
    return k


def modulos(n=1):
    """(atendimento, vigia, atend_config) do número n. Número desconhecido/desligado → o 1."""
    try:
        n = int(n)
    except (TypeError, ValueError):
        n = 1
    if n not in EXTRAS or not ativa(n):
        import atend_config
        import atendimento
        import vigia_whatsapp
        return atendimento, vigia_whatsapp, atend_config
    with _trava:
        if n in _cache:
            return _cache[n]
        pasta = os.path.join(core.CONFIG_DIR, f"atendimento-{n}")
        os.makedirs(pasta, exist_ok=True)
        cfg = _copia(f"atend_config_{n}", "atend_config.py", {})
        cfg.ARQ = os.path.join(pasta, "config.json")
        cfg.ARQ_VAR = os.path.join(pasta, "variacoes.json")
        if n in HERDAM and not os.path.exists(cfg.ARQ):
            _herdar_config(cfg.ARQ)
        if n == AUDITOR:  # o seu número (o “Dono”): o da auditoria ou, se ficar vazio, o mesmo do número 1
            import atend_config as cfg1
            _dono_proprio = cfg.dono
            cfg.dono = lambda: (_dono_proprio() if (_dono_proprio() or {}).get("numero") else cfg1.dono())
        at = _copia(f"atendimento_{n}", "atendimento.py", {"atend_config": cfg})
        at.C = cfg
        at.LINHA = n
        at.NOME = nome(n)
        at.CMD_LINHA = f"{n} "
        at.DIR = pasta
        at.CAIXA = os.path.join(pasta, "caixa")
        at.ESTADO = os.path.join(pasta, "estado.json")
        at.FILA = os.path.join(pasta, "fila.json")
        faq_n = os.path.join(core.WORKSPACE, ".jarvis-atendimento", f"atendimento-{n}.md")
        if (n == AUDITOR or n in HERDAM) and not os.path.exists(faq_n):  # usa a base do número 1 até ganhar a sua
            import atendimento as at1
            faq_n = at1.FAQ
        at.FAQ = os.environ.get(f"ATENDIMENTO{n}_FAQ", faq_n)
        at.WAHA_URL = os.environ.get(f"WAHA{n}_URL", f"http://whatsapp{n}:3000").rstrip("/")
        at.WAHA_KEY = os.environ.get(f"WAHA{n}_API_KEY") or os.environ.get("WAHA_API_KEY", "")
        at.SESSAO = "default"
        at.PAPEL = "auditor" if n == AUDITOR else "atendimento"
        base = os.environ.get("JARVIS_GATILHO_URL", "http://jarvisweb:8090/api/gatilho").split("/api/")[0]
        at.N8N_WEBHOOK = f"{base}/api/waha/{n}?k={chave_webhook(pasta)}"
        if n in HERDAM:  # procedimentos ensinados: os do número 1 + os que você ensinar só neste número
            import atendimento as at1
            _proprios = at.ler_procedimentos
            at.ler_procedimentos = lambda: "\n\n".join(x for x in (at1.ler_procedimentos(), _proprios()) if x)
        vig = _copia(f"vigia_whatsapp_{n}", "vigia_whatsapp.py", {"atendimento": at})
        vig.at = at
        vig.ARQ = os.path.join(pasta, "vigia.json")
        vig.USA_N8N = False
        _cache[n] = (at, vig, cfg)
        return _cache[n]


def _herdar_config(destino):
    """1ª vez do número 4/5: copia as configurações do número 1 (dono, mensagens, modo…) com a proteção de número
    NOVO: menos mensagens iniciadas pelo robô por hora (número novo que dispara muito é bloqueado rápido)."""
    import atend_config as cfg1
    try:
        base = json.load(open(cfg1.ARQ, encoding="utf-8"))
    except (OSError, ValueError):
        base = {}
    p = dict(base.get("protecao") or {})
    p["max_proativas_hora"] = min(int(p.get("max_proativas_hora") or 30), 10)
    p["intervalo_proativas"] = max(int(p.get("intervalo_proativas") or 45), 120)
    p["max_por_minuto"] = min(int(p.get("max_por_minuto") or 12), 8)
    base["protecao"] = p
    tmp = destino + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(base, f, ensure_ascii=False, indent=1)
    os.chmod(tmp, 0o600)
    os.replace(tmp, destino)


def linha_do_webhook(n, k):
    """Confere a senha do endereço do WAHA2. Devolve o módulo de atendimento ou None."""
    if int(n) not in EXTRAS or not ativa(n):
        return None
    at = modulos(n)[0]
    esperado = chave_webhook(at.DIR)
    return at if k and secrets.compare_digest(str(k), esperado) else None


def dados_do_waha(corpo):
    """Converte o evento do WAHA no formato que atender() espera (o mesmo que o fluxo do n8n monta)."""
    p = corpo.get("payload") or {}
    d = p.get("_data") or {}
    chave = d.get("key") or {}
    return {"acao": "atender", "evento": corpo.get("event"), "chat": p.get("from"),
            "nome": d.get("notifyName") or "", "texto": p.get("body") or "", "de_mim": bool(p.get("fromMe")),
            "tem_midia": bool(p.get("hasMedia")), "midia": p.get("media") or {}, "timestamp": p.get("timestamp"), "id": p.get("id"),
            "origem": p.get("source") or "", "telefone": chave.get("senderPn") or chave.get("remoteJidAlt") or "",
            "autor": p.get("participant") or chave.get("participant") or "",
            "autor_tel": chave.get("participantPn") or chave.get("participantAlt") or "",
            "citado": str((p.get("replyTo") or {}).get("body") or "")[:1500]}


def _separar(cmd, arg):
    """'/assumir 2 5521…' → (2, '5521…'). Sem número de linha: procura em qual linha a conversa está."""
    partes = (arg or "").split(maxsplit=1)
    if partes and partes[0] in [str(x) for x in NUMEROS] and (cmd != "/assumir" and cmd != "/devolver" or len(partes) > 1):
        return int(partes[0]), (partes[1] if len(partes) > 1 else "")
    if cmd in ("/assumir", "/devolver"):
        num = re.sub(r"\D", "", arg or "")
        for n_l in [x for x in lista() if x != 1]:
            if not num:
                break
            e = modulos(n_l)[0]._ler_estado()
            for c in list(e.get("humano", {})) + list(e.get("esperando", {})) + list(e.get("nomes", {})):
                if c.split("@")[0].endswith(num) or e.get("telefones", {}).get(c, "").endswith(num):
                    return n_l, arg
    return 1, arg


def comando(cmd, arg, local=False):
    """Comandos do Telegram com número opcional: /atendimento 2 off · /whatsapp 2 testar · /assumir 2 5521…"""
    import atendimento
    if not atendimento.WAHA_KEY and not local:  # serviço do Telegram: quem executa é o painel
        r = atendimento._pelo_painel(cmd, arg)
        if r:
            return r
    n, resto = _separar(cmd, arg)
    if n in EXTRAS and not ativa(n):
        return f"O número {n} não está ligado. Na VPS: {script(n)}"
    texto = modulos(n)[0].comando(cmd, resto, local=True)
    if len(lista()) > 1 and cmd in ("/atendimento", "/whatsapp") and not resto.strip():
        outros = " · ".join(f"/{cmd.strip('/')} {x}" for x in lista() if x != 1)
        return f"【{nome(n)}】\n{texto}\n\n(outros números: {outros})" if n == 1 else f"【{nome(n)}】\n{texto}"
    return texto
