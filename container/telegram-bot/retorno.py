"""⏳ Ninguém fica esperando: todo “já avisei o atendente / vou conferir e te aviso” tem dono e prazo.

O buraco (laboratório e clientes de verdade): a Juliana dizia “já avisei o atendente”, o Paulo assumia EM SILÊNCIO (para
não falar em cima dela) e só voltava a falar se o cliente escrevesse. O cliente respondia “ok, aguardo”, ninguém
respondia a um “ok” — e a conversa morria. Se o Paulo dependia do dono, o pedido ia para o resumo e ninguém cobrava.

Quem responde, e quando (minutos contados da nossa última promessa):
  1. 🕵️ Paulo    — `paulo_min` (4): entra na mesma conversa e RESOLVE com o que o sistema tem.
  2. 🙋 Dono     — `dono_min` (15): se depende de você, UMA mensagem juntando todos os que esperam; repete em 1 h e 3 h.
  3. 👤 Cliente  — `cliente_min` (60): uma atualização honesta (“seu caso continua comigo”), no máximo 2 por espera.
Regras: só promessas feitas depois que isto foi ligado (conversa antiga não recebe nada); nada depois de 24 h; você na
conversa, robô desligado ou número bloqueado = não mexe; o cliente acabou de escrever = a vez é da Juliana.
"""
import json
import os
import random
import re
import threading
import time

import auditor
import linhas

ARQ = os.path.join(auditor.DIR, "retorno.json")
_trava = threading.Lock()
_rodando = threading.Lock()
JANELA = 24 * 3600
COBRAR_DONO = (0, 45 * 60, 165 * 60)  # depois do dono_min: na hora, +45 min, +2h45

# “já chamei fulano”: passamos a bola para alguém da equipe
ENCAMINHOU = re.compile(
    r"\b(j[aá] )?(avisei|registrei|chamei|passei|encaminhei|repassei|acionei|levei|vou (levar|passar|encaminhar|chamar|avisar|acionar))\b"
    r"[^.!?\n]{0,70}\b(atendente|respons[aá]ve(l|is)|paulo|equipe|auditoria|setor|supervis|colega)|"
    r"\b(atendente|respons[aá]vel|paulo|equipe|algu[eé]m)\b[^.!?\n]{0,50}\b(j[aá] foi (avisad|chamad|acionad)|j[aá] vai|"
    r"vai (te )?(responder|retornar|ver|conferir|verificar|continuar|cuidar|falar|resolver)|te (responde|retorna|chama|atende|ajuda)|"
    r"continua com voc[eê])|\b(esperando|aguard\w+) a resposta\b|\bvolto (a falar|por aqui|com)\b", re.I)
# “vou conferir e te aviso”: prometemos voltar
PROMETEU = re.compile(
    r"\bte (aviso|retorno|confirmo|falo|respondo|chamo|digo|dou (um |o )?retorno)\b|\bj[aá] te (aviso|falo|confirmo|retorno|respondo|digo)|"
    r"\b(vou|deixa eu|deixe-me|estou|t[oô]|irei|preciso) (aqui )?(verific|confer|checa|checando|consult|analis|ver (aqui|isso|com))\w*|"
    r"\b(um|s[oó] um) (instante|momento|minutinho|minuto)\b|me aguard|aguarde? (um|s[oó]|uns)\b|\bem breve\b", re.I)
# a vez é do cliente: “quando você pagar…”, “me manda o login”, uma pergunta
VEZ_DO_CLIENTE = re.compile(
    r"\?|\b(me )?(manda|mande|envia|envie|passa|passe|diz|diga|fala|fale|conta|conte|avisa|avise|informa|informe|mostra|mostre|"
    r"confirma|confirme) (pra mim|aqui|o|a|os|as|um|uma|se|seu|sua|quando|qual|como)\b|\bme (manda|mande|envia|envie|passa|passe|"
    r"diz|diga|avisa|avise|conta|fala|chama|chame)\b|fic\w+ (aqui )?no aguardo|"
    r"\b(assim que|quando|depois que|logo que|ap[oó]s|se) (voc[eê]|vc|tu|pagar|enviar|mandar|instalar|terminar|fizer|testar|abrir)\b",
    re.I)

ATUALIZAR = [
    "Oi{nome}! Passando para dizer que não esqueci de você: seu caso continua aberto comigo e ainda estou esperando a resposta do responsável. Assim que ele responder, eu falo com você por aqui. Não precisa mandar nada de novo.",
    "Oi{nome}, seu caso segue em andamento. O responsável ainda está vendo o seu pedido, e eu volto a falar com você por aqui assim que tiver a resposta. Já está tudo anotado, não precisa repetir nada.",
    "{Nome}seu atendimento continua comigo. Ainda aguardo a resposta do responsável, e volto por aqui assim que ele me responder.",
]


def _ler():
    try:
        return json.load(open(ARQ, encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _salvar(d):
    auditor._gravar(ARQ, d)


def promessa(texto):
    """“equipe” (passamos a bola), “nossa” (vamos conferir e voltar) ou "" (nada em aberto / a vez é do cliente)."""
    t = re.sub(r"[*_~]", "", str(texto or ""))
    frases = [f for f in re.split(r"(?<=[.!?\n])\s*", t) if f.strip()]
    for f in frases:
        if ENCAMINHOU.search(f) and not re.search(r"\b(assim que|quando|depois que|ap[oó]s|se) (voc[eê]|vc|pagar|enviar|mandar)", f, re.I):
            return "equipe"
    if any(VEZ_DO_CLIENTE.search(f) for f in frases):
        return ""
    return "nossa" if any(PROMETEU.search(f) for f in frases) else ""


def em_aberto(at, chat, e=None):
    """O cliente está esperando por NÓS nesta conversa? Devolve {"t": desde quando, "x": o que prometemos, "tipo"} ou None."""
    hist = at._historico(chat)[-14:]
    i = next((k for k in range(len(hist) - 1, -1, -1) if hist[k].get("p") != "cliente"), None)
    if i is None or hist[i].get("p") != "bot":  # sem resposta nossa ainda, ou a última é sua
        return None
    ult, depois = hist[i], hist[i + 1:]
    tipo = promessa(ult.get("x"))
    if not tipo:
        e = e if e is not None else at._ler_estado()
        chamou = (e.get("esperando") or {}).get(chat, 0)
        c = _caso(at, chat)
        # chamou alguém ([[HUMANO]]) sem dizer nada disso ao cliente, e ninguém falou desde então
        if chamou and chamou >= ult.get("t", 0) - 300 and not (c and (c.get("falou_em") or 0) > chamou) \
                and not VEZ_DO_CLIENTE.search(str(ult.get("x", ""))):
            tipo = "equipe"
    if not tipo:
        return None
    novas = [m for m in depois if m.get("p") == "cliente" and not at._so_ack(m.get("x"))]
    if novas and time.time() - novas[-1].get("t", 0) < 180:
        return None  # ele acabou de escrever: a Juliana responde
    return {"t": ult.get("t", 0), "x": str(ult.get("x", ""))[:300], "tipo": tipo, "cobrou": len(novas),
            "ultima": hist[-1].get("t", 0)}


def _caso(at, chat):
    with auditor._trava:
        return auditor._caso_do_chat(auditor._ler(), int(at.LINHA), chat)


def _nome(at, chat, e):
    n = re.sub(r"[^\wÀ-ÿ ]", "", str((e.get("nomes") or {}).get(chat) or "")).strip().split()
    return n[0] if n and len(n[0]) > 1 and not n[0].isdigit() else ""


def _dia(agora):
    return 8 <= time.localtime(agora).tm_hour < 22


def _paulo_resolve(at, chat, ab, espera_min):
    """O Paulo entra na conversa e resolve (ou diz exatamente o que falta e pergunta ao dono). Devolve o texto enviado."""
    c = _caso(at, chat)
    if not c:
        c = auditor.sinal(at.LINHA, chat, f"cliente esperando um retorno nosso: “{ab['x'][:160]}”", "nao_resolvido",
                          apresentar=False)
    if c["status"] == "aberto" and int(c["linha"]) != linhas.AUDITOR:
        if not auditor.cfg()["entrar"].get(c["tipo"], True):
            return None  # você desmarcou a entrada do Paulo neste tipo de caso: quem é cobrado é você
        auditor.assumir(c["id"], por="auto", mensagem=False)
    c = auditor.caso(c["id"])
    if c["status"] == "aguardando_dono":
        return None  # ele já fez a parte dele: falta você
    texto = auditor._escrever(c, (
        f"o cliente está ESPERANDO um retorno nosso há {espera_min} min. A nossa última mensagem foi: “{ab['x']}”. NÃO espere "
        "ele escrever: RESOLVA agora. Leia a conversa inteira e o que o sistema sabe (DOSSIÊ). Dá para resolver? Faça: "
        "renovar com o pagamento que ele já mandou ([[LIBERAR: login]]), passo a passo do problema dele, material, link "
        "oficial — e diga claramente em que pé ficou. Se falta UMA informação dele, peça só ela. Se só o dono pode "
        "decidir, diga ao cliente o que está pendente e que VOCÊ volta a falar com ele por aqui, e escreva numa linha "
        "sozinha [[DONO: pergunta objetiva, com o que você sugere]]. Proibido: dizer de novo que avisou o atendente, "
        "“aguarde” sem explicar o que falta, prometer horário, pedir o que ele já mandou, inventar causa ou solução."),
        interno=True)
    if promessa(texto) and not re.search(r"\[\[(?:DONO|LIBERAR|TRANSFERIR|JARVIS)", str(texto)):
        # veio para RESOLVER e só prometeu de novo: vale o próximo passo que o sistema sabe; se não há, o caso vai para você agora
        certo = at._passo_do_sistema(chat, at._contexto_revisor(chat, ""), True)
        texto = certo if certo and not (promessa(certo) and "[[DONO" not in certo) else (
            texto + f"\n[[DONO: cliente esperando retorno há {espera_min} min (“{ab['x'][:120]}”) e não consegui resolver sozinho]]")
    if not str(texto or "").strip():
        raise ValueError("resposta vazia")
    if at._historico(chat)[-1:] and at._historico(chat)[-1].get("t", 0) > ab["ultima"] + 1:
        return ""  # a conversa andou enquanto ele escrevia
    return auditor._enviar_ao_cliente(c, texto)


def _precisa(c, ab):
    x = (c or {}).get("pergunta_dono") or (c or {}).get("motivo") or ab["x"]
    return re.sub(r"\s+", " ", str(x))[:420 if (c or {}).get("saida") else 170]


def passar(agora=None, so=None, so_paulo=False):
    """Uma volta. so=(linha, chat) olha só essa conversa; so_paulo=True (laboratório) não cobra o dono nem atualiza.
    Devolve [(chat, o que fez)]."""
    if not _rodando.acquire(blocking=bool(so)):
        return []
    try:
        return _passar(agora or time.time(), so, so_paulo)
    finally:
        _rodando.release()


def _passar(agora, so, so_paulo):
    cfg = auditor.cfg()
    if not cfg.get("retorno", True):
        return []
    with _trava:
        d = _ler()
        if not d.get("desde"):  # primeira vez: conversas de antes não recebem nada
            d["desde"] = 0 if so else agora
        d.setdefault("abertos", {})
        _salvar(d)
    feitos, para_dono, vistos = [], [], set()
    alvos = [so] if so else []
    if not so:
        for n in linhas.lista():
            at = linhas.modulos(n)[0]
            try:
                idx = json.load(open(os.path.join(at.CAIXA, "indice.json"), encoding="utf-8"))
            except (OSError, ValueError):
                continue
            alvos += [(n, ch) for ch, it in idx.items() if agora - it.get("t", 0) < JANELA and not ch.endswith("@g.us")]
    for n, chat in alvos:
        at = linhas.modulos(n)[0]
        k = f"{n}|{chat}"
        try:
            e = at._ler_estado()
            if not e.get("ligado", True) or (e.get("humano") or {}).get(chat, 0) > agora or at.e_dono(chat, at._numero(e, chat), e) \
                    or at.bloqueado(chat, at._numero(e, chat), e):
                continue
            ab = em_aberto(at, chat, e)
            if not ab or ab["t"] < d["desde"] or agora - ab["t"] > JANELA:
                continue
            vistos.add(k)
            r = d["abertos"].get(k) or {"t0": ab["t"], "dono": [], "cliente": [], "falhas": 0}
            espera = agora - r["t0"]
            if espera > JANELA:  # um dia sem solução: fica no 🧠 Cérebro (revisão) e no resumo, sem insistir
                d["abertos"][k] = r
                continue
            c = _caso(at, chat)
            fala_agora = _dia(agora) or agora - ab["ultima"] < 3600 or bool(so)
            # 1) o Paulo resolve
            if not r.get("paulo") and espera >= cfg["retorno_paulo_min"] * 60 and fala_agora and r["falhas"] < 3 \
                    and agora - r.get("tentou", 0) >= 180:
                if not so and sum(1 for _c, q in feitos if q == "paulo") >= 3:
                    d["abertos"][k] = r
                    continue  # poucos por volta: ninguém dispara mensagens em bloco (proteção do número)
                r["tentou"] = agora
                try:
                    env = _paulo_resolve(at, chat, ab, max(1, int(espera // 60)))
                    r["tentativas"] = int(r.get("tentativas") or 0) + 1
                    if env != "" or r["tentativas"] >= 3:  # (nada enviado 3 vezes: passa a cobrar você)
                        r["paulo"] = agora
                    if env:
                        feitos.append((chat, "paulo"))
                except Exception as x:  # noqa: BLE001
                    r["falhas"] += 1
                    print(f"retorno: Paulo ({chat.split('@')[0]}): {type(x).__name__} {str(x)[:120]}", flush=True)
            elif not so_paulo:
                # 2) o dono: juntos numa mensagem só
                n_c = len(r["dono"])
                # 🌙 de madrugada, só o que não pode esperar: pagou e está sem acesso (uma vez)
                noite = cfg.get("retorno_noite", True) and n_c == 0 and (c or {}).get("tipo") in ("travou_renovacao", "conferir_plano")
                if n_c < len(COBRAR_DONO) and (_dia(agora) or noite) and cfg["avisar"] \
                        and espera >= cfg["retorno_dono_min"] * 60 + COBRAR_DONO[n_c]:
                    para_dono.append((k, at, chat, c, ab, r, e))
                # 3) o cliente: uma atualização honesta
                env_c = r["cliente"]
                if _dia(agora) and not at._no_silencio(at.C.protecao()) and len(env_c) < 2 \
                        and sum(1 for _c, q in feitos if q == "cliente") < 2 and espera >= cfg["retorno_cliente_min"] * 60 \
                        and agora - max(env_c + [ab["ultima"]]) >= (cfg["retorno_cliente_min"] * 60 if not env_c else 6 * 3600):
                    nm = _nome(at, chat, e)
                    txt = ATUALIZAR[len(env_c) % 2 if nm else random.randrange(2)]
                    if nm and random.random() < 0.34:
                        txt = ATUALIZAR[2]
                    txt = txt.replace("{nome}", f", {nm}" if nm else "").replace("{Nome}", f"{nm}, " if nm else "")
                    at.enviar(chat, txt)
                    at._guardar(chat, "bot", txt, caixa_papel="auditor")
                    r["cliente"] = env_c + [agora]
                    feitos.append((chat, "cliente"))
            d["abertos"][k] = r
        except Exception as x:  # noqa: BLE001
            print(f"retorno: {k.split('@')[0]}: {type(x).__name__} {str(x)[:120]}", flush=True)
    if para_dono:
        linhas_t = []
        for k, at, chat, c, ab, r, e in para_dono[:12]:
            nm = (e.get("nomes") or {}).get(chat) or "cliente"
            mi = int((agora - r["t0"]) // 60)
            t = f"{mi} min" if mi < 90 else f"{mi // 60} h"
            linhas_t.append(f"• *{(c or {}).get('id') or '—'}* {nm} ({auditor._fmt_num(at._numero(e, chat))}) · espera há {t}\n"
                            f"   Precisa: {_precisa(c, ab)}")
            r["dono"] = r["dono"] + [agora]
            d["abertos"][k] = r
            feitos.append((chat, "dono"))
        ex = next(((c or {}).get("id") for _k, _a, _c, c, *_ in para_dono if c), None)
        auditor._ao_dono(f"⏰ *{len(para_dono)} cliente(s) esperando você*\n" + "\n".join(linhas_t)
                         + (f"\n\n↩️ Responda *{ex}: o que fazer* (o Paulo passa ao cliente)" if ex else "")
                         + "\nPainel → 💬 Conversas")
    with _trava:
        novo = _ler()
        novo.setdefault("desde", d["desde"])
        if so:
            novo.setdefault("abertos", {}).update({k: v for k, v in d["abertos"].items() if k in vistos})
        else:
            novo["abertos"] = {k: v for k, v in d["abertos"].items() if k in vistos}
        _salvar(novo)
    return feitos


def _laco():
    while True:
        time.sleep(30)
        try:
            for chat, q in passar():
                print(f"retorno: ⏳ {chat.split('@')[0]}: {q}", flush=True)
        except Exception as x:  # noqa: BLE001
            print("retorno:", type(x).__name__, str(x)[:160], flush=True)


_vivo = {"ok": False}


def iniciar():
    if not _vivo["ok"]:
        _vivo["ok"] = True
        threading.Thread(target=_laco, daemon=True, name="retorno").start()


def esperando():
    """Para o painel: quem está esperando agora [{linha, chat, min, etapa}]."""
    agora = time.time()
    out = []
    for k, r in (_ler().get("abertos") or {}).items():
        n, chat = k.split("|", 1)
        out.append({"linha": int(n), "chat": chat, "min": int((agora - r.get("t0", agora)) // 60),
                    "etapa": "com você" if r.get("dono") else "com o Paulo" if r.get("paulo") else "na fila do Paulo"})
    return sorted(out, key=lambda x: -x["min"])
