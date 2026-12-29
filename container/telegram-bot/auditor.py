"""🕵️ Auditor do atendimento (padrão: “Paulo, da auditoria de atendimento”; voz masculina).

O que ele faz:
- VIGIA as conversas da Juliana (números 1 e 2). Sinais: pedido de ESTORNO/reembolso/cancelamento, “golpe”, Procon,
  reclamação, possível CORTE ANTES DO TEMPO (comprovante x vencimento), e o que ela não conseguiu resolver
  (dificuldade, cliente pediu atendente). Cada cliente vira um CASO (A1, A2…).
- AVISA VOCÊ pelo número da auditoria (linha 3): estorno/golpe na hora; o resto junto, a cada poucos minutos.
  Resumo das pendências nos horários escolhidos.
- ENTRA NA CONVERSA da Juliana quando você manda (ou sozinho, nos tipos marcados): “Oi, aqui é o Paulo, da
  auditoria de atendimento…”, resolve o problema real (app que não instala no aparelho, comprou um app achando que era
  outro, instabilidade…), pede o OK do cliente e devolve a conversa para a Juliana ([[ENCERRAR]]).
- ATENDE quem chamar direto no número da auditoria, com o histórico do cliente com a Juliana.
- RECEBE SUAS ORDENS no número da auditoria: “A3: diga que…”, “A3 assume”, “A3 devolve”, “A3 resolvido”,
  “A3 material m2”, uma foto/PDF com a legenda “A3” (ele repassa ao cliente) ou respondendo (arrastando) o aviso do caso.
  “pendências” / “casos” / “aviso: …”.

Regra de conduta fixa: ele tenta RESOLVER para o cliente não precisar de estorno, mas nunca nega, nunca promete e
nunca dificulta um estorno, não pressiona, não chama o cliente de golpista e não inventa. Se o cliente insistir no
estorno depois de tentar a solução (ou falar em Procon/justiça), ele passa para você decidir ([[DONO: …]]).
"""
import json
import os
import re
import threading
import time

import jarvis_core as core
import linhas

DIR = os.path.join(core.CONFIG_DIR, "auditoria")
ARQ_CFG = os.path.join(DIR, "config.json")
ARQ = os.path.join(DIR, "estado.json")
_trava = threading.RLock()
_vivo = {"ok": False}

PADRAO = {"nome": "Paulo", "voz_eleven": "", "numero_publico": "", "passar_numero": True, "avisar": True,
          "entrar": {"med": True, "estorno": True, "golpe": True, "corte_cedo": True, "nao_resolvido": True, "humano": True},
          "med_bonus_dias": 7, "bonus_auto": True, "bonus_max": 7, "versao": 4,
          "avisos": "resumo", "resumo_min": 30,
          "resumo_horas": "12:00,19:00", "devolver_h": 24, "lote_min": 10,
          "retorno": True, "retorno_paulo_min": 4, "retorno_dono_min": 15, "retorno_cliente_min": 60, "retorno_noite": True,  # ⏳ retorno.py
          "cabecalho": False}  # “🕵️ Paulo · Auditoria” no topo das mensagens ao cliente (o dono pediu para tirar)

TIPOS = {"travou_renovacao": "🛑 Renovação não concluída", "conferir_plano": "💰 Pagou valor fora da tabela", "med": "🧾 MED: contestação do PIX no banco", "estorno": "💸 Pediu estorno/cancelamento", "golpe": "🚨 Falou em golpe/reclamação",
         "corte_cedo": "⏱️ Possível corte antes do tempo", "nao_resolvido": "🧩 Juliana não resolveu",
         "humano": "📞 Pediu atendente", "contato_direto": "📲 Chamou no número da auditoria", "dono": "🙋 Aberto por você"}
GRAVIDADE = {"travou_renovacao": 5, "conferir_plano": 5, "med": 6, "estorno": 5, "golpe": 5, "corte_cedo": 4, "contato_direto": 3, "nao_resolvido": 2, "humano": 1, "dono": 3}
URGENTES = ("travou_renovacao", "conferir_plano", "med", "estorno", "golpe", "corte_cedo", "contato_direto")

ESTORNO = re.compile(r"estorn|reembols|chargeback|\bdevolu[cç][aã]o\b|devolv\w*[^.?!\n]{0,20}(dinheiro|valor|pagamento|grana)|"
                     r"(meu|o) dinheiro de volta|quero (o |meu )?dinheiro|\bquero cancelar\b|cancelamento|cancelar tudo|cancel\w*[^.?!\n]{0,15}(compra|pagamento|assinatura|pix)|"
                     r"contest\w*[^.?!\n]{0,15}(compra|pagamento|cobran|pix)|\bmed\b.{0,20}pix", re.I)
GOLPE = re.compile(r"golpe|golpista|fraude|engan(ad|ou|aram|ando)|roub(o|ad|aram)|procon|reclame\s?aqui|consumidor\.gov|"
                   r"pol[ií]cia|boletim de ocorr|processar|advogad|den[uú]nci|justi[cç]a", re.I)


# ------------------------------------------------------------------ configuração e estado
def cfg():
    try:
        salvo = json.load(open(ARQ_CFG, encoding="utf-8"))
    except (OSError, ValueError):
        salvo = {}
    c = json.loads(json.dumps(PADRAO))
    if int(salvo.get("versao") or 1) < 3 and str(salvo.get("nome") or "").strip().lower() in ("", "reginaldo"):
        salvo["nome"] = "Paulo"  # 2.28: o auditor passou a se chamar Paulo (o Reginaldo segue como assistente pessoal)
    if int(salvo.get("versao") or 1) < 2:  # 2.26: o auditor entra também no que a Juliana não resolveu e dá o bônus sozinho
        salvo.pop("bonus_auto", None)
        if isinstance(salvo.get("entrar"), dict):
            for t in ("nao_resolvido", "humano", "corte_cedo"):
                salvo["entrar"].pop(t, None)
    if int(salvo.get("versao") or 1) < 4:  # 2.30: avisos viram resumo agrupado
        salvo.pop("avisos", None)
    salvo["versao"] = max(4, int(salvo.get("versao") or 1))
    for k, v in salvo.items():
        if k == "entrar" and isinstance(v, dict):
            c["entrar"].update({t: bool(x) for t, x in v.items() if t in c["entrar"]})
        elif k in c:
            c[k] = v
    c["nome"] = re.sub(r"[^\wÀ-ÿ ]", "", str(c.get("nome") or "Paulo")).strip()[:30] or "Paulo"
    return c


def salvar_cfg(novo):
    c = cfg()
    for k in ("nome", "numero_publico", "passar_numero", "avisar", "resumo_horas", "devolver_h", "lote_min",
              "med_bonus_dias", "bonus_auto", "bonus_max", "voz_eleven", "avisos", "resumo_min",
              "retorno", "retorno_noite", "retorno_paulo_min", "retorno_dono_min", "retorno_cliente_min"):
        if k in novo:
            c[k] = novo[k]
    if isinstance(novo.get("entrar"), dict):
        c["entrar"].update({t: bool(x) for t, x in novo["entrar"].items() if t in c["entrar"]})
    c["numero_publico"] = re.sub(r"\D", "", str(c.get("numero_publico") or ""))[:15]
    c["resumo_horas"] = ",".join(f"{int(a):02d}:{b}" for a, b in re.findall(r"\b([01]?\d|2[0-3]):([0-5]\d)\b",
                                                                              str(c.get("resumo_horas") or "")))
    c["devolver_h"] = max(1, min(int(float(c.get("devolver_h") or 24)), 168))
    c["lote_min"] = max(2, min(int(float(c.get("lote_min") or 10)), 240))
    c["retorno"] = bool(c.get("retorno"))
    c["retorno_noite"] = bool(c.get("retorno_noite"))
    c["retorno_paulo_min"] = max(2, min(int(float(c.get("retorno_paulo_min") or 4)), 120))
    c["retorno_dono_min"] = max(5, min(int(float(c.get("retorno_dono_min") or 15)), 720))
    c["retorno_cliente_min"] = max(20, min(int(float(c.get("retorno_cliente_min") or 60)), 720))
    c["med_bonus_dias"] = max(0, min(int(float(c.get("med_bonus_dias") or 0)), 90))
    c["bonus_auto"] = bool(c.get("bonus_auto"))
    c["bonus_max"] = max(0, min(int(float(c.get("bonus_max") or 0)), 30))
    c["versao"] = 4
    c["avisos"] = c.get("avisos") if c.get("avisos") in ("resumo", "na_hora") else "resumo"
    c["resumo_min"] = max(5, min(int(float(c.get("resumo_min") or 30)), 720))
    c["voz_eleven"] = re.sub(r"[^\w-]", "", str(c.get("voz_eleven") or ""))[:40]
    os.makedirs(DIR, exist_ok=True)
    _gravar(ARQ_CFG, c)
    return cfg()


def _gravar(arq, d):
    os.makedirs(os.path.dirname(arq), exist_ok=True)
    tmp = arq + ".tmp"
    json.dump(d, open(tmp, "w", encoding="utf-8"), ensure_ascii=False)
    os.replace(tmp, arq)


def _ler():
    try:
        return json.load(open(ARQ, encoding="utf-8"))
    except (OSError, ValueError):
        return {"seq": 0, "casos": {}}


def _salvar(d):
    corte = time.time() - 30 * 86400
    d["casos"] = {k: v for k, v in d.get("casos", {}).items()
                  if v.get("status") not in ("resolvido", "devolvido") or v.get("atualizado", 0) > corte}
    _gravar(ARQ, d)


def ligado():
    """O número da auditoria (linha 3) está ligado?"""
    return linhas.ativa(linhas.AUDITOR)


VOZ_GRATUITA = os.environ.get("PAULO_VOZ_GRATUITA", "pt-BR-AntonioNeural")  # masculina


def gerador_voz():
    """Voz MASCULINA do auditor: a voz da ElevenLabs escolhida para ele ou, sem ela, a gratuita masculina."""
    import elevenlabs
    v = cfg().get("voz_eleven") or elevenlabs.config().get("voz_reginaldo") or "-"  # sem voz própria: a masculina do Reginaldo
    return lambda texto: elevenlabs.gerar_ogg(texto, voz=v, gratuita=VOZ_GRATUITA)


def assinatura():
    return f"🕵️ *{cfg()['nome']} · Auditoria*" if cfg().get("cabecalho") else ""


def _com_assinatura(t):
    a = assinatura()
    t = _sem_assinatura(t)
    return f"{a}\n{t}" if a and t else t


_CAB = re.compile(r"^\s*🕵️?\s*\*?[^\n*]{0,40}·\s*Auditoria\*?\s*\n?", re.M)


def _sem_assinatura(t):
    """Tira cabeçalhos “🕵️ Paulo · Auditoria” que a IA copiou do histórico (senão sai duplicado)."""
    return _CAB.sub("", str(t or "")).strip()


def numero_publico():
    """O número da auditoria que a Juliana passa ao cliente (o configurado ou o do próprio WhatsApp 3)."""
    n = cfg().get("numero_publico")
    if n:
        return n
    if not ligado():
        return ""
    try:
        return re.sub(r"\D", "", linhas.modulos(linhas.AUDITOR)[0]._meu_numero() or "")
    except Exception:  # noqa: BLE001
        return ""


def _fmt_num(n):
    n = re.sub(r"\D", "", n or "")
    if n.startswith("55") and len(n) in (12, 13):
        return f"({n[2:4]}) {n[4:-4]}-{n[-4:]}"
    return "+" + n if n else ""


def _rs(v):
    try:
        return f"R$ {float(v):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    except (TypeError, ValueError):
        return "R$ ?"


def detectar(texto):
    t = str(texto or "")
    try:  # “não quero mais o estorno, resolveu” não é um pedido novo
        import saida
        if saida.DESISTIU.search(t) and not saida._classificar(saida.DESISTIU.sub(" ", t)):
            return None
        t = saida.SEM_DINHEIRO.sub(" ", t)
        if saida.CANCELA.search(t):
            return "estorno"
    except Exception:  # noqa: BLE001
        pass
    if ESTORNO.search(t):
        return "estorno"
    if GOLPE.search(t):
        return "golpe"
    return None


# ------------------------------------------------------------------ casos
def _caso_do_chat(d, linha, chat):
    for c in d["casos"].values():
        if c["chat"] == chat and int(c["linha"]) == int(linha) and c["status"] in ("aberto", "com_auditor", "aguardando_dono"):
            return c
    return None


def casos(abertos=True):
    d = _ler()
    ls = sorted(d["casos"].values(), key=lambda c: -c.get("atualizado", 0))
    return [c for c in ls if not abertos or c["status"] in ("aberto", "com_auditor", "aguardando_dono")]


def caso(cid):
    return _ler()["casos"].get(str(cid or "").upper())


def _ev(c, x):
    c.setdefault("eventos", []).append({"t": time.time(), "x": str(x)[:600]})
    c["eventos"] = c["eventos"][-80:]
    c["atualizado"] = time.time()


def _info_cliente(linha, chat):
    at = linhas.modulos(linha)[0]
    e = at._ler_estado()
    return {"numero": at._numero(e, chat), "nome": e.get("nomes", {}).get(chat, ""),
            "login": e.get("logins", {}).get(chat, "") or (e.get("fichas", {}).get(chat, {}).get("f", {}).get("login") or "")}


def sinal(linha, chat, texto, tipo, login="", nome="", e=None, apresentar=True):
    """Algo que o auditor precisa olhar. Abre (ou atualiza) o caso do cliente, avisa você e, se marcado, entra.
    Devolve o caso. `e` = estado da linha já aberto (quando chamado de dentro da trava do atendimento)."""
    if not chat or tipo not in TIPOS:
        return None
    linha = int(linha)
    c_cfg = cfg()
    try:
        if e is not None:
            at = linhas.modulos(linha)[0]
            info = {"numero": at._numero(e, chat), "nome": e.get("nomes", {}).get(chat, ""),
                    "login": e.get("logins", {}).get(chat, "")}
        else:
            info = _info_cliente(linha, chat)
    except Exception:  # noqa: BLE001
        info = {"numero": chat.split("@")[0], "nome": "", "login": ""}
    novo = subiu = False
    with _trava:
        d = _ler()
        c = _caso_do_chat(d, linha, chat)
        if not c:
            d["seq"] = d.get("seq", 0) + 1
            cid = f"A{d['seq']}"
            c = {"id": cid, "linha": linha, "chat": chat, "numero": info["numero"], "nome": nome or info["nome"],
                 "login": login or info["login"], "tipo": tipo, "motivo": str(texto or "")[:400], "status": "aberto",
                 "criado": time.time(), "atualizado": time.time(), "eventos": [], "instrucoes": []}
            d["casos"][cid] = c
            _ev(c, f"{TIPOS[tipo]}: {str(texto or '')[:300]}")
            novo = True
        else:
            if GRAVIDADE.get(tipo, 0) > GRAVIDADE.get(c["tipo"], 0):
                c["tipo"], c["motivo"] = tipo, str(texto or "")[:400]
                subiu = True
            if login and not c.get("login"):
                c["login"] = login
            _ev(c, f"{TIPOS[tipo]}: {str(texto or '')[:300]}")
        entrar = c_cfg["entrar"].get(tipo) and c["status"] == "aberto" and linha != linhas.AUDITOR
        if novo or subiu:
            c["novidade"] = time.time()
        _salvar(d)
        caso_ = dict(c)
    if entrar:
        assumir(caso_["id"], por="auto", e=e)
        caso_ = caso(caso_["id"]) or caso_
        if apresentar and tipo in ("nao_resolvido", "humano", "corte_cedo"):  # o sinal veio depois da resposta: ele se apresenta já
            threading.Timer(12, _apresentar, args=(caso_["id"],)).start()
    if (novo or subiu) and c_cfg["avisar"] and tipo in URGENTES:
        threading.Thread(target=_avisar_caso, args=(caso_["id"], entrar), daemon=True).start()
    return caso_


# ------------------------------------------------------------------ falar com você (pelo número da auditoria)
def _ao_dono(texto, caso=None):
    """Manda para você pelo número da auditoria; sem ele ligado, vai para o 🗒 Resumo e o Telegram.
    caso=ID com os avisos em “resumo”: não manda agora; entra no próximo resumo agrupado."""
    if caso and cfg().get("avisos") == "resumo":
        with _trava:
            d = _ler()
            if caso in d["casos"]:
                d["casos"][caso].setdefault("notas", []).append({"t": time.time(), "x": re.sub(r"\*", "", texto)[:400]})
                d["casos"][caso]["notas"] = d["casos"][caso]["notas"][-6:]
                d["casos"][caso]["novidade"] = time.time()
                _salvar(d)
        return True
    if ligado():
        try:
            at3 = linhas.modulos(linhas.AUDITOR)[0]
            dono = at3._chat_dono()
            if dono:
                at3.enviar(dono, texto, proteger=False)
                return True
        except Exception as x:  # noqa: BLE001
            print("auditor: não mandei ao dono:", x, flush=True)
    try:
        import rotinas
        rotinas.avisar_telegram(texto)
    except Exception:  # noqa: BLE001
        pass
    return False


def _ultimas(c, n=6):
    try:
        at = linhas.modulos(c["linha"])[0]
        hist = at._historico(c["chat"])[-n:]
    except Exception:  # noqa: BLE001
        return ""
    ic = {"cliente": "👤", "bot": "🤖", "dono": "🙋"}
    return "\n".join(f"{ic.get(m['p'], '•')} {m['x'][:220]}" for m in hist)


def _cartao(c, curto=False):
    quem = c.get("nome") or "cliente"
    linha_t = f"{TIPOS.get(c['tipo'], c['tipo'])} · *{c['id']}*\n👤 {quem} ({_fmt_num(c['numero'])})"
    if c.get("login"):
        linha_t += f" · login {c['login']}"
    if c["linha"] != linhas.AUDITOR and len([n for n in linhas.lista() if n != linhas.AUDITOR]) > 1:
        linha_t += f" · {linhas.nome(c['linha'])}"
    st = {"aberto": "aguardando", "com_auditor": f"com o {cfg()['nome']}", "aguardando_dono": "esperando VOCÊ decidir",
          "resolvido": "resolvido ✅", "devolvido": "devolvido à Juliana"}.get(c["status"], c["status"])
    linha_t += f"\nSituação: {st}"
    if curto:
        return linha_t
    if c.get("motivo"):
        linha_t += f"\nO que houve: {c['motivo'][:300]}"
    ult = _ultimas(c)
    if ult:
        linha_t += f"\n\nÚltimas mensagens:\n{ult}"
    n_m = _n_midias(c)
    if n_m:
        linha_t += f"\n📎 {n_m} imagem(ns)/PDF do cliente: veja no painel (💬 Conversas)"
    return linha_t


def _n_midias(c):
    try:
        return sum(len(m.get("m") or []) for m in linhas.modulos(c["linha"])[0].caixa_conversa(c["chat"], 80).get("mensagens", []))
    except Exception:  # noqa: BLE001
        return 0


RODAPE = "↩️ Para orientar: *{id}: o que fazer* (ou arraste esta mensagem) · renovar: *{id} renova 3 2*"
AJUDA = ("Responda com o número do caso:\n• *{id}: o que dizer ao cliente* (eu escrevo e mando)\n• *{id} assume* · "
         "*{id} devolve* · *{id} resolvido* · *{id} bonus 7* (dias a mais) · *{id} renova 3 2* (3 meses, 2 telas)\n• *{id} material m2* · foto/PDF com a legenda *{id}* (eu repasso)\n"
         "Ou arraste esta mensagem para responder.")


def _panorama(c, foco=""):
    """O aviso para você: a IA lê a conversa e escreve um panorama curto (quem, problema, o que já foi feito,
    sugestão e o que precisa de você). Sem copiar mensagens do cliente."""
    nome = cfg()["nome"]
    cab = f"👤 {c.get('nome') or 'cliente'} ({_fmt_num(c['numero'])})" + (f" · login {c['login']}" if c.get("login") else "")
    try:
        at = linhas.modulos(c["linha"])[0]
        hist = at._historico(c["chat"])[-16:]
        conversa = "\n".join(f"{ {'cliente': 'Cliente', 'bot': 'Atendimento', 'dono': 'Dono'}.get(m['p'], m['p']) }: {m['x'][:300]}"
                             for m in hist)
        evs = "\n".join(e["x"][:200] for e in c.get("eventos", [])[-8:])
        pedido = (f"Você é o {nome}, auditor de atendimento de uma empresa de assinatura de TV (IPTV). Escreva para o DONO um "
                  "panorama do caso abaixo, em português, em NO MÁXIMO 4 linhas curtas, neste formato exato:\n"
                  "Problema: <o que está acontecendo de verdade, em uma frase>\n"
                  "Já feito: <o que já foi tentado/feito, em uma frase>\n"
                  "Sugestão: <o que você propõe para resolver e manter o cliente>\n"
                  "Preciso de você: <a pergunta objetiva ao dono> — ou: Nada, estou cuidando.\n"
                  "Não copie as mensagens do cliente, não liste opções de comando, não cumprimente."
                  + (f"\nMotivo do aviso agora: {foco}" if foco else "")
                  + f"\n\nCASO {c['id']} · {TIPOS.get(c['tipo'], c['tipo'])} · {c.get('motivo', '')[:300]}"
                  + (f"\nLogin: {c['login']}" if c.get("login") else "")
                  + f"\n\nLINHA DO TEMPO:\n{evs}\n\nCONVERSA (mais recente por último):\n{conversa}")
        r = at._chamar_modelo("Você resume casos de atendimento para o dono, de forma objetiva.",
                              [{"role": "user", "content": pedido}], max_tokens=300, tempo=90, perfil="paulo")
        r = "\n".join(ln.strip() for ln in r.strip().splitlines() if ln.strip())[:700]
        if r:
            return f"{cab}\n{r}"
    except Exception as x:  # noqa: BLE001
        print("auditor: panorama:", type(x).__name__, str(x)[:120], flush=True)
    return f"{cab}\nProblema: {c.get('motivo', '')[:200]}" + (f"\nPreciso de você: {foco}" if foco else "")


def _avisar_caso(cid, entrou):
    c = caso(cid)
    if not c:
        return
    nome = cfg()["nome"]
    cab = f"🕵️ *{c['id']} · {TIPOS.get(c['tipo'], c['tipo'])}*" + (f" — já entrei na conversa ({nome})" if entrou else "")
    pan = _panorama(c)
    _ao_dono(f"{cab}\n{pan}\n{RODAPE.format(id=c['id'])}", caso=c["id"])
    _anotar_dono("auditor", f"[{c['id']}] {pan}")
    m_p = re.search(r"Preciso de você:\s*(.+)", pan)
    if m_p and not re.match(r"\W*nada", m_p.group(1), re.I):
        with _trava:
            d = _ler()
            if cid in d["casos"]:
                d["casos"][cid]["pergunta_dono"] = m_p.group(1).strip()[:300]
                _salvar(d)
    with _trava:
        d = _ler()
        if cid in d["casos"]:
            d["casos"][cid]["avisado"] = time.time()
            _salvar(d)


# ------------------------------------------------------------------ entrar e sair da conversa da Juliana
def assumir(cid, por="dono", e=None, mensagem=True):
    """O auditor entra na conversa do cliente (a Juliana para de responder nela até ele devolver)."""
    with _trava:
        d = _ler()
        c = d["casos"].get(cid)
        if not c:
            raise ValueError("caso não encontrado")
        if c["status"] == "com_auditor":
            return c
        c["status"] = "com_auditor"
        c["assumiu_em"] = time.time()
        _ev(c, f"🕵️ {cfg()['nome']} entrou na conversa ({'sozinho' if por == 'auto' else 'por ordem sua' if por == 'dono' else por})")
        _salvar(d)
        c = dict(c)
    if c["linha"] != linhas.AUDITOR:
        at = linhas.modulos(c["linha"])[0]
        _marcar_na_linha(at, c["chat"], cid, e)
        at.caixa_registrar(c["chat"], "sistema", f"🕵️ {cfg()['nome']} (auditoria) entrou na conversa · caso {cid}: "
                                                 f"{TIPOS.get(c['tipo'], '')}")
    if mensagem and por != "auto":  # por ordem sua: ele se apresenta já (no automático, quem fala é a próxima resposta)
        threading.Thread(target=_apresentar, args=(cid,), daemon=True).start()
    return c


def _marcar_na_linha(at, chat, cid, e=None):
    if e is not None:  # já dentro da trava do atendimento
        e.setdefault("auditor", {})[chat] = {"caso": cid, "desde": time.time()}
        e.get("humano", {}).pop(chat, None)
        return
    with at._lock:
        e2 = at._ler_estado()
        e2.setdefault("auditor", {})[chat] = {"caso": cid, "desde": time.time()}
        e2.get("humano", {}).pop(chat, None)
        at._salvar_estado(e2)


def devolver(cid, status="devolvido", motivo=""):
    """Sai da conversa: a Juliana volta a atender."""
    with _trava:
        d = _ler()
        c = d["casos"].get(cid)
        if not c:
            raise ValueError("caso não encontrado")
        c["status"] = status
        c["fim"] = time.time()
        _ev(c, ("✅ resolvido" if status == "resolvido" else "↩️ devolvido à Juliana") + (f": {motivo}" if motivo else ""))
        _salvar(d)
        c = dict(c)
    if c["linha"] != linhas.AUDITOR:
        at = linhas.modulos(c["linha"])[0]
        with at._lock:
            e = at._ler_estado()
            if (e.get("auditor") or {}).get(c["chat"], {}).get("caso") == cid:
                e["auditor"].pop(c["chat"], None)
            if status == "resolvido":  # ninguém mais está esperando atendente nesta conversa
                (e.get("esperando") or {}).pop(c["chat"], None)
            at._salvar_estado(e)
        at.caixa_registrar(c["chat"], "sistema", f"🕵️ {cfg()['nome']} saiu da conversa ({'resolvido' if status == 'resolvido' else 'devolvido'})"
                                                 " · a Juliana volta a atender")
    if status == "resolvido" and "confirmou" in (motivo or ""):  # 🧠 o que funcionou vira lição para os próximos
        try:
            import conhecimento
            at_l = linhas.modulos(c["linha"])[0]
            conhecimento.aprender_do_caso(c, at_l._historico(c["chat"]), at_l._chamar_modelo)
        except Exception as x:  # noqa: BLE001
            print("auditor: lição:", x, flush=True)
    return c


def ativo_no_chat(e, chat, linha=None):
    """Caso do auditor nesta conversa, ou None. Confere também os casos (a marca no estado da linha pode ter sido
    sobrescrita por quem estava com o estado aberto) e conserta a marca."""
    a = (e.get("auditor") or {}).get(chat)
    c = caso(a.get("caso")) if a else None
    if (not c or c["status"] not in ("com_auditor", "aguardando_dono")) and linha is not None:
        with _trava:
            c = next((x for x in _ler()["casos"].values() if x["chat"] == chat and int(x["linha"]) == int(linha)
                      and x["status"] in ("com_auditor", "aguardando_dono")), None)
    if not c or c["status"] not in ("com_auditor", "aguardando_dono"):
        (e.get("auditor") or {}).pop(chat, None)
        return None
    e.setdefault("auditor", {})[chat] = {"caso": c["id"], "desde": c.get("assumiu_em") or time.time()}
    return c


# ------------------------------------------------------------------ o que o auditor sabe quando responde
CONDUTA = """
NESTA CONVERSA QUEM ATENDE É VOCÊ, {nome}, DA AUDITORIA DE ATENDIMENTO (homem: fale no masculino). Ignore o nome de
qualquer outra atendente que apareça na BASE; o cliente já falou com a Juliana antes de você.
{abertura}
SEU OBJETIVO: resolver o problema REAL do cliente para ele continuar satisfeito. Quase sempre o pedido de estorno vem
de um problema que não foi resolvido: o aparelho não instala o aplicativo sugerido (só funciona em Android; TV
Samsung/LG/Roku estão em manutenção sem previsão: sugira TV Box, celular ou Fire Stick com Android), ele achou que
comprou outro aplicativo, o acesso parou por instabilidade (fechar e abrir o app, atualizar/recarregar a lista,
reiniciar roteador e aparelho) ou não sabe o login. Entenda o que aconteceu, explique com calma, resolva passo a passo
e mande o material certo quando ajudar ([[MATERIAL:id]]).
COMO VOCÊ ATENDE (o dono pediu): seja o MAIS CORDIAL possível. Chame o cliente pelo nome, reconheça o transtorno
(“entendo, imagino a chateação, me desculpe por isso”), mostre que está do lado dele e que vai resolver AGORA, explique
em uma frase o que vai fazer e FAÇA. Acalme os ânimos sem discutir; traga o cliente de volta com atenção e solução.
Você tem autonomia: quando o cliente já mandou pagamento e login, escreva [[LIBERAR: login]] (o sistema confere e
renova na hora); para saber de canal fora do ar, servidor ou painel, escreva [[JARVIS: pergunta]]; para manter o
cliente, ofereça a cortesia permitida. Só chame o dono ([[DONO: …]]) quando realmente só ele puder decidir.
O APP DELE NÃO ABRE OU NÃO FUNCIONA, e não é o aplicativo oficial: não tente consertar nem insista nele, mesmo que ele peça.
Explique com gentileza que o que está funcionando é o oficial (só Android), ajude a instalar e peça o login que aparece: os
dias passam para lá, sem cobrar.
JÁ ESTÁ NO APLICATIVO OFICIAL e tem PROBLEMA TÉCNICO (acesso ATIVO, mas tela preta, erro, lista não carrega, trava): vá um passo
por vez, na ordem, PULANDO o que o cliente já fez, e pergunte o resultado de cada um: (1) fechar o app de verdade, abrir e atualizar/recarregar a
lista; (2) reiniciar o aparelho e o roteador; (3) testar em OUTRA internet (os dados móveis do celular): se funcionar, o
problema é na internet da casa; (4) desinstalar e instalar de novo o aplicativo oficial: vai aparecer um LOGIN NOVO na
tela, ele manda para você e o sistema passa os dias para esse login, sem cobrar. Se é em TODOS os canais ou a tela mostra
um código de erro, consulte também [[JARVIS: o login X está ativo e dá tela preta/erro Y em todos os canais; há
instabilidade no servidor?]]. Fez tudo e continua: [[DONO: …]] com o que já foi tentado.
CONDUTA (fixa):
- Nunca negue, nunca prometa e nunca dificulte um estorno; não diga “não fazemos estorno”. Não pressione, não ameace,
  não chame o cliente de golpista e não invente informação, prazo ou política.
- Se o cliente falar em golpe, acolha (“entendo a sua preocupação”) e mostre que é sério resolvendo o problema dele.
- Se, depois de tentar a solução, ele INSISTIR no estorno, ou falar em Procon/justiça, ou pedir algo que só o dono
  decide: diga que vai levar o pedido ao responsável agora e escreva numa linha sozinha [[DONO: o que ele pede e por quê]].
- Quando o problema estiver resolvido, pergunte se ficou tudo certo. Quando ele CONFIRMAR (ok, funcionou, deu certo,
  pode encerrar), agradeça em uma frase e escreva numa linha sozinha [[ENCERRAR]] (a Juliana volta a atender).
- Mensagens curtas, humanas, sem listas longas. Não use a marca [[HUMANO]]: você é a pessoa da equipe.
"""


def identidade():
    """Vai no FIM das instruções (o que vale mais): sem isto, lendo “vou passar pro Paulo” no histórico, ele respondia
    “fico no aguardo do Paulo” — esperando por ele mesmo — e o cliente ficava sem ninguém."""
    n = cfg()["nome"]
    return (f"QUEM VOCÊ É AGORA: você É o {n} e JÁ está nesta conversa. Não existe outro {n} nem outro atendente vindo: NUNCA "
            f"escreva “aguardo o {n}”, “quando o {n} confirmar”, “vou passar pro {n}” ou “vou falar com o {n}”. Quem resolve é "
            "VOCÊ, nesta mensagem: dê o próximo passo que ainda não foi feito. Se acabou o que dava para tentar, escreva numa "
            "linha sozinha [[DONO: pergunta objetiva]] e diga ao cliente o que está pendente.")


def madrugada():
    """Das 22h às 8h: o que é do sistema segue normal; só o que depende de você espera a manhã (e o cliente fica sabendo)."""
    h = time.localtime()
    if 8 <= h.tm_hour < 22:
        return ""
    return (f"AGORA SÃO {time.strftime('%H:%M', h)} (fora do horário do responsável). Renovar com pagamento conferido, passar os dias, mandar o "
            "link, orientar o app: tudo isso funciona AGORA, resolva normalmente. SÓ o que depende do responsável fica para depois "
            "das 8h: se for o caso, diga isso com clareza (“o responsável confere a partir das 8h”), sem prometer antes. ")


def fala_de_si(texto):
    """O auditor está falando dele mesmo como se fosse outra pessoa (“aguardo o Paulo confirmar”)?"""
    n = re.escape(cfg()["nome"])
    t = re.sub(r"[*_~]", "", str(texto or ""))
    return bool(re.search(
        rf"\b(aguard\w*|esper\w*|retorno|novidades?|libera[cç][aã]o|resposta|confirma[cç][aã]o|autoriza[cç][aã]o)\b[^.!?\n]{{0,25}}\b(d?o|pelo) {n}\b|"
        rf"\b(quando|assim que|at[eé] que?|depois que) o {n}\b|"
        rf"\b(pass\w+|cham\w+|avis\w+|encaminh\w+|verific\w+|fal\w+|confer\w+|ver)\b[^.!?\n]{{0,40}}\b(pro|para o|ao|com o) {n}\b|"
        rf"(?<!aqui é )(?<!aqui e )(?<!sou )(?<!é )\bo {n}\b(?!\s+aqui)[^.!?\n]{{0,25}}\b(vai|est[aá]|deve|j[aá]|confirm\w+|liber\w+|retorn\w+|respond\w+|volt\w+|verific\w+|confer\w+|analis\w+|olh\w+|resolv\w+|cuid\w+|tiver|te \w+)\b", t, re.I))


def sem_falar_de_si(texto, c=None):
    """Última defesa: tira as frases em que ele espera por ele mesmo; se não sobra nada útil, leva ao dono."""
    frases = [f for f in re.split(r"(?<=[.!?\n])\s+", str(texto or "")) if f.strip() and not fala_de_si(f)
              and not re.match(r"\W*(abra[cç]o|fico no aguardo|beleza|perfeito|boa|tranquilo)\W*$", f.strip(), re.I)]
    resto = " ".join(frases).strip()
    if len(re.sub(r"\W", "", re.sub(r"\[\[[^\]]*\]\]", "", resto))) >= 40:
        return resto
    try:
        at = linhas.modulos(c["linha"])[0]
        ja = any("cuidando do seu caso" in str(m.get("x", "")) for m in at._historico(c["chat"])[-8:] if m.get("p") == "bot")
    except Exception:  # noqa: BLE001
        ja = False
    if ja:
        return ("Continuo com o seu caso por aqui. Ainda estou esperando a resposta do responsável, e volto a falar com você assim "
                "que ela chegar. Não precisa mandar nada de novo.")
    motivo = re.sub(r"[\[\]]", "", str((c or {}).get("motivo") or "o problema continua"))[:160]
    return ("Sou eu quem está cuidando do seu caso 🙏 Levei agora ao responsável o que falta resolver, e volto a falar com você nesta "
            f"conversa com a resposta.\n[[DONO: não consegui resolver sozinho: {motivo}]]")


def _abertura(c, primeira):
    if not primeira:
        return "Você já se apresentou: NÃO se apresente de novo."
    return (f"É a sua PRIMEIRA mensagem: comece se apresentando (ex.: “Oi{', ' + c['nome'].split()[0] if c.get('nome') else ''}! "
            f"Aqui é o {cfg()['nome']}, da auditoria de atendimento. Vi o seu caso e já estou cuidando dele pessoalmente.”) "
            "e diga, sem culpar ninguém, o que você entendeu do problema; depois, o primeiro passo para resolver.")


def contexto(c, linha_atual):
    """Instruções do dono, situação do login e (no número da auditoria) a conversa com a Juliana."""
    partes = []
    ins = [i for i in c.get("instrucoes", []) if i.get("t", 0) > time.time() - 7 * 86400]
    if ins:
        partes.append("INSTRUÇÕES DO DONO PARA ESTE CASO (siga, a mais nova vale mais): " +
                      " | ".join(f"[{time.strftime('%d/%m %H:%M', time.localtime(i['t']))}] {i['x']}" for i in ins[-6:]))
    try:  # 🧠 memória do cliente (de todos os atendimentos)
        import memoria_cliente
        mc = memoria_cliente.texto(c.get("numero"), c["chat"])
        if mc:
            partes.append(mc)
    except Exception:  # noqa: BLE001
        pass
    try:  # 📂 o que o sistema sabe de verdade: pagamentos, comprovantes e logins conferidos no painel
        import pagamentos
        dos = pagamentos.dossie(c["chat"])
        if dos:
            partes.append(dos)
    except Exception as x:  # noqa: BLE001
        print("auditor: dossiê:", x, flush=True)
    if c.get("status") == "aguardando_dono" and c.get("pergunta_dono"):
        partes.append(f"VOCÊ JÁ PERGUNTOU AO DONO (ainda sem resposta): “{c['pergunta_dono']}”. Não pergunte de novo a mesma "
                      "coisa. Diga ao cliente, com clareza, o que está pendente e que você volta a falar por aqui; siga "
                      "ajudando no que não depende disso.")
    try:  # 🚪 estorno/cancelamento: a etapa manda
        import saida
        sx = saida.instrucoes(c)
        if sx:
            partes.append(sx)
    except Exception as x:  # noqa: BLE001
        print("auditor: saída:", x, flush=True)
    partes.append(f"CASO {c['id']}: {TIPOS.get(c['tipo'], c['tipo'])} — {c.get('motivo', '')[:300]}")
    bmax = int(cfg().get("bonus_max") or 0)
    if bmax and not c.get("med") and not c.get("bonus"):
        partes.append(f"BÔNUS QUE VOCÊ PODE DAR: até {bmax} dias de cortesia, uma vez, quando isso ajudar a manter o cliente "
                      "(pediu estorno/cancelamento, falou em golpe, ficou sem acesso por falha nossa, corte antes do tempo, "
                      "instabilidade, demora no atendimento). Ofereça como gesto de cuidado, sem barganhar. Quando ele "
                      f"ACEITAR, escreva numa linha sozinha [[BONUS:N]] (N = dias, no máximo {bmax}); o sistema aplica e você "
                      "confirma o novo vencimento.")
    elif c.get("bonus"):
        partes.append(f"(Este cliente já ganhou {c['bonus']['dias']} dias de cortesia: vence {c['bonus'].get('vencimento')}.)")
    if c.get("med"):
        m = c["med"]
        bonus = int(cfg().get("med_bonus_dias") or 0)
        partes.append(
            f"MED (CONTESTAÇÃO NO BANCO): o cliente abriu no banco dele uma contestação do PIX de {_rs(m.get('valor'))} "
            f"(motivo informado ao banco: {m.get('motivo') or '?'}; prazo do banco: {m.get('prazo') or '?'}). Situação: {m.get('situacao')}. "
            "Quase sempre é porque algo não funcionou: descubra o que foi e resolva. NÃO acuse, NÃO fale em golpe, NÃO "
            "ameace, NÃO exija que ele cancele a contestação. "
            + (f"Como cortesia, ofereça {bonus} dias a mais de assinatura depois que o problema estiver resolvido. Quando "
               "ele ACEITAR, escreva numa linha sozinha [[BONUS]]. " if bonus and not c.get("bonus") else
               f"(Ele já ganhou {c['bonus']['dias']} dias de cortesia.) " if c.get("bonus") else "")
            + "Se ele ficar satisfeito, pode dizer com naturalidade que, se quiser, ele consegue cancelar a contestação "
            "no app do banco dele (sem pressionar). Se ele quiser mesmo o dinheiro de volta, não discuta: diga que "
            "respeita e que quem decide é o banco, e escreva [[DONO: …]].")
    return " ".join(partes)


def _historico_juliana(numero):
    """No número da auditoria: o que o cliente conversou com a Juliana (pelo telefone)."""
    alvo = re.sub(r"\D", "", numero or "")[-8:]
    if not alvo:
        return "", ""
    for n in linhas.lista():
        if n == linhas.AUDITOR:
            continue
        at = linhas.modulos(n)[0]
        e = at._ler_estado()
        for ch in set(list(e.get("telefones", {})) + list(e.get("nomes", {})) + list(e.get("logins", {}))):
            if at._numero(e, ch).endswith(alvo) or ch.split("@")[0].endswith(alvo):
                h = at._historico(ch)[-12:]
                if not h:
                    continue
                login = e.get("logins", {}).get(ch, "")
                cab = f"CONVERSA DESTE CLIENTE COM A JULIANA ({linhas.nome(n)})" + (f" · login {login}" if login else "")
                corpo = "\n".join(f"{'Cliente' if m['p'] == 'cliente' else 'Juliana'}: {m['x'][:250]}" for m in h)
                return cab + ":\n" + corpo, login
    return "", ""


def regras_assumido(linha, chat, c, primeira):
    nome = cfg()["nome"]
    return CONDUTA.format(nome=nome, abertura=_abertura(c, primeira))


def primeira_vez(at, chat, c):
    """O auditor já falou nesta conversa desde que entrou?"""
    c = caso(c.get("id")) or c
    desde = c.get("assumiu_em") or c.get("criado") or 0
    if (c.get("falou_em") or 0) >= desde and c.get("falou_em"):
        return False
    # (sem o cabeçalho “🕵️ Paulo · Auditoria”, só procurar o 🕵️ fazia ele se apresentar em TODA mensagem)
    eu = re.compile(rf"^\s*🕵️|\b(aqui [ée]|sou) o {re.escape(cfg()['nome'])}\b", re.I)
    return not any(m["p"] == "bot" and m["t"] >= desde and eu.search(m["x"]) for m in at._historico(chat))


# ------------------------------------------------------------------ ganchos do atendimento
def antes_de_responder(at, e, chat, nome, texto):
    """Chamado pela Juliana (dentro da trava, antes da IA). Detecta sinais e diz se quem responde é o auditor.
    Devolve (caso_ativo_ou_None, regras_extra, aviso_extra)."""
    linha = int(getattr(at, "LINHA", 1))
    papel = getattr(at, "PAPEL", "atendimento")
    if papel == "auditor":  # cliente chamou direto no número da auditoria
        c = None
        with _trava:
            c = _caso_do_chat(_ler(), linha, chat)
        if not c:
            hist_j, login_j = _historico_juliana(at._numero(e, chat))
            c = sinal(linha, chat, texto, detectar(texto) or "contato_direto", login=login_j, e=e)
            if hist_j:
                with _trava:
                    d = _ler()
                    d["casos"][c["id"]]["historico_juliana"] = hist_j[:4000]
                    _salvar(d)
                c = caso(c["id"])
        else:
            t = detectar(texto)
            if t:
                c = sinal(linha, chat, texto, t, e=e)
        primeira = not any(m["p"] == "bot" for m in at._historico(chat))
        extra = contexto(c, linha) + ("\n" + c["historico_juliana"] if c.get("historico_juliana") else "")
        return c, regras_assumido(linha, chat, c, primeira), extra
    c = ativo_no_chat(e, chat, linha)
    if not c:
        t = detectar(texto)
        if t:
            c2 = sinal(linha, chat, texto, t, e=e)
            c = ativo_no_chat(e, chat, linha) if c2 else None
    if not c:
        return None, _regra_numero(), ""
    t = detectar(texto)
    if t and GRAVIDADE.get(t, 0) > GRAVIDADE.get(c["tipo"], 0):  # piorou (ex.: agora pediu estorno): sobe e te avisa
        sinal(linha, chat, texto, t, e=e)
    login_e = e.get("logins", {}).get(chat) or (e.get("fichas", {}).get(chat, {}).get("f", {}).get("login") or "")
    with _trava:
        d = _ler()
        if c["id"] in d["casos"]:
            if login_e and d["casos"][c["id"]].get("login") != login_e:
                d["casos"][c["id"]]["login"] = login_e
            _ev(d["casos"][c["id"]], f"👤 {texto[:300]}")
            _salvar(d)
        c = d["casos"].get(c["id"], c)
    return c, regras_assumido(linha, chat, c, primeira_vez(at, chat, c)), contexto(c, linha)


def _regra_numero():
    """Para a Juliana: quando passar o número da auditoria ao cliente."""
    c = cfg()
    num = numero_publico() if c.get("passar_numero") else ""
    if not num:
        return ""
    return (f"\n- AUDITORIA: se o cliente pedir estorno/reembolso/cancelamento, falar em golpe ou reclamação, ou se você "
            f"não conseguir resolver o problema dele, diga com naturalidade que o {c['nome']}, da auditoria de "
            f"atendimento, vai cuidar pessoalmente do caso e passe o número {_fmt_num(num)} (WhatsApp). Nunca negue nem "
            "prometa estorno.\n")


def _pedir_ao_dono(cid, foco):
    """O Paulo precisa de você neste caso. (Se você não responder no prazo, o ⏳ retorno.py cobra de novo.)"""
    cc = caso(cid)
    if not cc:
        return
    if cfg().get("avisos") == "resumo":
        _ao_dono(f"precisa de você: {foco}", caso=cid)
        return
    _ao_dono(f"🙋 *{cid} precisa de você*\n{_panorama(cc, foco)}\n{RODAPE.format(id=cid)}")


def perguntar_ao_dono(cid, foco):
    """Marca o caso como “depende de você” e te avisa."""
    with _trava:
        d = _ler()
        cc = d["casos"].get(cid)
        if not cc:
            return
        cc["status"], cc["pergunta_dono"] = "aguardando_dono", foco[:300]
        _ev(cc, f"🙋 precisa de você: {foco}")
        _salvar(d)
    threading.Thread(target=_pedir_ao_dono, args=(cid, foco), daemon=True).start()


def _falou(cid):
    """Marca que o auditor já falou com o cliente neste caso (para não se apresentar de novo a cada mensagem)."""
    with _trava:
        d = _ler()
        if cid in d["casos"]:
            d["casos"][cid]["falou_em"] = time.time()
            _salvar(d)


def depois_de_responder(at, e, chat, c, resposta):
    """Trata [[ENCERRAR]] e [[DONO: …]] e põe a assinatura. Devolve o texto para o cliente."""
    linha = int(getattr(at, "LINHA", 1))
    dono_m = re.search(r"\[\[DONO:?\s*([^\]]*)\]\]", resposta)
    encerrar = "[[ENCERRAR" in resposta
    mb = re.search(r"\[\[BONUS:?\s*(\d{0,2})\s*\]\]", resposta)
    bonus = bool(mb)
    dias_pedidos = int(mb.group(1)) if mb and mb.group(1) else None
    resposta = re.sub(r"\[\[(DONO|ENCERRAR|BONUS)[^\]]*\]\]", "", resposta).replace("[[HUMANO]]", "").strip()
    if bonus:
        threading.Thread(target=_bonus_aceito, args=(c["id"], dias_pedidos), daemon=True).start()
    with _trava:
        d = _ler()
        cc = d["casos"].get(c["id"])
        if cc:
            if resposta:
                _ev(cc, f"🕵️ {resposta[:300]}")
                cc["falou_em"] = time.time()
            if dono_m:
                cc["status"] = "aguardando_dono"
                cc["pergunta_dono"] = dono_m.group(1).strip()[:300]
                _ev(cc, f"🙋 precisa de você: {dono_m.group(1).strip()}")
            _salvar(d)
    if dono_m:
        threading.Thread(target=_pedir_ao_dono, args=(c["id"], dono_m.group(1).strip()), daemon=True).start()
    if encerrar:
        def _fim():
            time.sleep(2)
            try:
                cf = devolver(c["id"], "resolvido", "o cliente confirmou")
                _ao_dono(f"✅ *Auditoria · {c['id']} resolvido* — {cf.get('nome') or _fmt_num(cf['numero'])} confirmou. "
                         + ("A Juliana voltou a atender." if linha != linhas.AUDITOR else ""), caso=c["id"])
            except Exception as x:  # noqa: BLE001
                print("auditor: encerrar:", x, flush=True)
        threading.Thread(target=_fim, daemon=True).start()
    if not resposta and (encerrar or bonus or dono_m):  # só a marca, sem texto: o cliente que disse “funcionou, obrigado” ficava no vácuo
        resposta = ("Já levei isso ao responsável e te aviso por aqui assim que ele responder 🙏" if dono_m else
                    "Combinado! Já estou lançando os seus dias e te confirmo por aqui 🙏" if bonus else "Que bom que deu certo! 🙌 Qualquer coisa, é só chamar por aqui.")
    if linha != linhas.AUDITOR and resposta:
        resposta = _com_assinatura(resposta)
    return resposta


# ------------------------------------------------------------------ falar com o cliente (ordem sua)
def _escrever(c, instrucao, interno=False):
    """O auditor escreve ao cliente seguindo a sua instrução. Confere o que saiu: raciocínio interno ou “aguardo o Paulo”
    (ele mesmo) → escreve de novo uma vez."""
    at = linhas.modulos(c["linha"])[0]
    t = _escrever_uma(c, instrucao, interno)
    ruim = "vazou" if at.vazou_raciocinio(t) else "de_si" if fala_de_si(t) else ""
    if not ruim:
        return _revisada(at, c, instrucao, interno, t)
    print(f"auditor: ♻️ refaço a mensagem ({ruim}): {t[:120]!r}", flush=True)
    if ruim == "vazou":
        at._TURNO.pular = {str(getattr(at._TURNO, "modelo_usado", "") or "").split(" ")[0]} - {""}
    try:
        t2 = _escrever_uma(c, instrucao + (" ATENÇÃO: escreva SÓ no formato pedido (<ficha> e <resposta>), em português."
                                           if ruim == "vazou" else " ATENÇÃO: " + identidade()), interno)
    finally:
        at._TURNO.pular = set()
    if at.vazou_raciocinio(t2):
        raise at.ErroModelo("o modelo mandou o raciocínio no lugar da mensagem, 2 vezes")
    return _revisada(at, c, instrucao, interno, sem_falar_de_si(t2, c) if fala_de_si(t2) else t2)


def _revisada(at, c, instrucao, interno, t):
    """🔎 A mensagem que o Paulo manda por conta própria também passa pelo revisor (“já recebi o comprovante!” sem comprovante nenhum)."""
    try:
        import revisor
        ctx = at._contexto_revisor(c["chat"], "")
        probs = revisor.problemas(ctx, t, True) if ctx else []
        if not probs:
            return t
        print(f"auditor: 🔎 revisor ({probs[0][0]}): {t[:120]!r}", flush=True)
        try:
            t2 = _escrever_uma(c, instrucao + f" ATENÇÃO: você ia dizer “{t[:220]}”, e isso tem ERRO: {'; '.join(p[1] for p in probs)[:500]}. Escreva certo.", interno)
        except at.ErroModelo:  # a 2ª tentativa não veio: nunca volta a mandar a que tinha erro
            t2 = ""
        if t2.strip() and not at.vazou_raciocinio(t2) and not fala_de_si(t2) and not revisor.problemas(ctx, t2, True):
            return t2
        return at._passo_do_sistema(c["chat"], ctx, True) or revisor.podar(ctx, t) or revisor.neutro(ctx)
    except Exception as x:  # noqa: BLE001
        print("auditor: revisor:", type(x).__name__, str(x)[:100], flush=True)
        return t


def _escrever_uma(c, instrucao, interno=False):
    at = linhas.modulos(c["linha"])[0]
    hist = at._historico(c["chat"])
    primeira = primeira_vez(at, c["chat"], c) if c["linha"] != linhas.AUDITOR else not any(m["p"] == "bot" for m in hist)
    regras = regras_assumido(c["linha"], c["chat"], c, primeira)
    try:
        import oficiais
        import cerebro_atend
        regras = oficiais.bloco() + cerebro_atend.bloco("auditor", " ".join(m.get("x", "") for m in hist[-3:])) + regras
        n_c = cerebro_atend.nota(c["linha"], c["chat"])
        if n_c:
            regras += "\n" + n_c + "\n"
        regras += at.REGRAS_PAINEL.split("AÇÕES AUTOMÁTICAS")[0]  # regras fixas do dono (apps, login, nunca dizer que renovou)
        import conhecimento
        regras += conhecimento.bloco()
        import materiais
        regras += materiais.bloco_prompt(c["linha"])
    except Exception:  # noqa: BLE001
        pass
    extra = contexto(c, c["linha"]) + (f" AGORA: {instrucao}" if interno else
                                       f" AGORA: o dono mandou você dizer ao cliente: “{instrucao}”. Escreva a mensagem "
                                       "ao cliente passando exatamente isso, com as suas palavras, sem acrescentar promessa.")
    extra += " " + madrugada() + identidade()
    complexo = c.get("tipo") in ("estorno", "med", "golpe", "travou_renovacao", "conferir_plano", "corte_cedo")
    at._TURNO.perfil = "paulo_forte" if complexo else "paulo"
    try:
        bruto = at._perguntar_modelo(hist or [{"p": "cliente", "x": "(sem mensagens recentes)", "t": time.time()}],
                                     at.ler_faq() + regras, extra)
    finally:
        at._TURNO.perfil = None
    texto, _ = at.separar_saida(bruto, {})
    return texto


def _acabou_de_falar(at, chat, seg=90):
    """A última mensagem da conversa é NOSSA e tem menos de `seg` segundos (o cliente ainda não respondeu)."""
    ult = (at._historico(chat)[-1:] or [{}])[0]
    return ult.get("p") in ("bot", "auditor") and time.time() - ult.get("t", 0) < seg


def _enviar_ao_cliente(c, texto, mats=(), dono_afirmou=False, proativo=False):
    at = linhas.modulos(c["linha"])[0]
    if proativo and _acabou_de_falar(at, c["chat"]):
        # duas mensagens seguidas para a mesma fala (Juliana + Paulo) confundem: o Paulo entra na próxima
        print(f"auditor: {c['chat']}: mensagem do Paulo segurada (a conversa acabou de receber resposta)", flush=True)
        return ""
    if not dono_afirmou:
        try:
            import saida
            texto = saida.depois(caso(c["id"]) or c, texto or "")
        except Exception as x:  # noqa: BLE001
            print("auditor: saída:", x, flush=True)
    try:
        import oficiais
        texto = oficiais.corrigir(texto)  # 📌 app/link oficiais
    except Exception:  # noqa: BLE001
        pass
    m_d = re.search(r"\[\[DONO:?\s*([^\]]+)\]\]", texto or "")
    if m_d and not dono_afirmou:  # ele pergunta a você (antes a pergunta era apagada aqui e você nunca ficava sabendo)
        with _trava:
            d = _ler()
            cc = d["casos"].get(c["id"])
            if cc:
                cc["status"], cc["pergunta_dono"] = "aguardando_dono", m_d.group(1).strip()[:300]
                _ev(cc, f"🙋 precisa de você: {m_d.group(1).strip()}")
                _salvar(d)
        threading.Thread(target=_pedir_ao_dono, args=(c["id"], m_d.group(1).strip()), daemon=True).start()
    texto = re.sub(r"\[\[(DONO|ENCERRAR|HUMANO|BONUS|PAULO)[^\]]*\]\]", "", texto or "").strip()
    m_l = re.search(r"\[\[LIBERAR:?\s*([^\]]*)\]\]", texto)
    if m_l:  # 🤖 o auditor pede a liberação: o sistema confere o pagamento e renova
        texto = re.sub(r"\s*\[\[LIBERAR[^\]]*\]\]\s*", " ", texto).strip()
        try:
            import pagamentos
            msg_l, motivo_l = pagamentos.liberar_pendente(c["chat"], m_l.group(1).strip("*` ") or None)
        except Exception as x:  # noqa: BLE001
            msg_l, motivo_l = None, f"{type(x).__name__}"
        with _trava:
            d = _ler()
            if c["id"] in d["casos"]:
                _ev(d["casos"][c["id"]], ("🤖 liberado: " if msg_l else "🤖 não liberou: ") + motivo_l)
                _salvar(d)
        if msg_l:
            texto, dono_afirmou = msg_l, True
    m_j = re.search(r"\[\[JARVIS:?\s*([^\]]+)\]\]", texto)
    if m_j:  # 🤖 consulta ao Jarvis: segue depois, com a resposta
        texto = re.sub(r"\s*\[\[JARVIS[^\]]*\]\]\s*", " ", texto).strip() or "Vou verificar aqui rapidinho e já te falo 🙏"
        threading.Thread(target=at._seguir_com_jarvis, args=(c["chat"], c.get("nome") or "", m_j.group(1).strip(), c["id"]),
                         daemon=True).start()
    try:
        import materiais
        texto, ids = materiais.extrair(texto)
    except Exception:  # noqa: BLE001
        ids = []
    ids = list(dict.fromkeys(list(mats) + ids))
    if texto and not dono_afirmou:  # (quando VOCÊ disse que liberou/renovou, a sua palavra vale)
        try:
            import pagamentos
            certo = pagamentos.pagamento_inventado(c["chat"], texto)
            if certo:
                print(f"auditor: 🧾 ia dizer que recebeu um pagamento que não existe: {texto[:120]!r}", flush=True)
                texto = certo
            falso = pagamentos.afirmacao_falsa(c["chat"], texto)
        except Exception:  # noqa: BLE001
            falso = ""
        if falso:
            print(f"auditor: 🛑 mensagem barrada ({falso}): {texto[:160]!r}", flush=True)
            try:  # escreve de novo, com a verdade (antes: “deixa eu conferir…”, às vezes logo depois de a Juliana dizer o mesmo)
                t2 = re.sub(r"\[\[[^\]]*\]\]", "", _revisada(at, c, "", True, _escrever_uma(c, f"a sua mensagem “{texto[:220]}” foi BARRADA: o sistema NÃO renovou "
                            "nem liberou nada para este cliente agora. Escreva de novo sem dizer nem insinuar que foi feito: "
                            "responda ao que ele pediu e diga o que falta.", interno=True))).strip()
                if t2 and not pagamentos.afirmacao_falsa(c["chat"], t2) and not fala_de_si(t2) and not at.vazou_raciocinio(t2):
                    texto, falso = t2, ""
            except Exception as x:  # noqa: BLE001
                print("auditor: reescrever:", type(x).__name__, flush=True)
        if falso:
            ult = next((m for m in reversed(at._historico(c["chat"])[-4:]) if m.get("p") == "bot"), {})
            if time.time() - ult.get("t", 0) < 600 and re.search(r"confer|verific", str(ult.get("x", "")), re.I):
                return ""  # já dissemos que estamos conferindo: não repete a mesma promessa
            texto = "Deixa eu conferir aqui no sistema se a renovação já entrou e já te confirmo 🙏"
            pagamentos.confirmar_depois(c["linha"], c["chat"])
            threading.Thread(target=_ao_dono, args=(f"🛑 barrei uma mensagem que dizia que o acesso foi renovado ({falso}).",
                                                    c["id"]), daemon=True).start()
    try:  # 🧾 nunca pedir de novo o comprovante que já chegou (nem a quem pede estorno)
        import pagamentos as pg_c
        cli = " ".join(str(m.get("x", "")) for m in at._historico(c["chat"])[-3:] if m.get("p") == "cliente")
        g_c = pg_c.guarda_comprovante(c["chat"], cli, texto)
        if g_c:
            texto = g_c
    except Exception as x:  # noqa: BLE001
        print("auditor: trava do comprovante:", x, flush=True)
    texto = _sem_assinatura(texto)
    if c["linha"] != linhas.AUDITOR and texto:
        texto = _com_assinatura(texto)
    if texto:
        at.enviar(c["chat"], texto)
        at._guardar(c["chat"], "bot", texto, caixa_papel="auditor")
        _falou(c["id"])
    if ids:
        at._mandar_materiais(c["chat"], ids)
    return texto


def instruir(cid, instrucao, arquivos=(), mats=()):
    """Sua ordem para o caso: ele entra (se ainda não entrou), escreve ao cliente e manda arquivos/materiais."""
    c = caso(cid)
    if not c:
        raise ValueError(f"não achei o caso {cid}")
    if c["status"] in ("resolvido", "devolvido"):
        with _trava:
            d = _ler()
            d["casos"][cid]["status"] = "aberto"
            _salvar(d)
    instrucao = str(instrucao or "").strip()
    with _trava:
        d = _ler()
        cc = d["casos"][cid]
        if instrucao:
            cc.setdefault("instrucoes", []).append({"t": time.time(), "x": instrucao[:800]})
        _ev(cc, "🙋 sua instrução: " + (instrucao[:300] or f"{len(arquivos)} arquivo(s)"))
        if cc["status"] == "aguardando_dono":
            cc["status"] = "com_auditor"
        _salvar(d)
    try:
        import saida
        if re.search(r"\b(estornei|devolvi)\b|(estorno|devolu[cç][aã]o|pix)\b[^.!?\n]{0,15}\b(feit|realizad|enviad|conclu|efetuad|devolvid)", instrucao, re.I):
            saida.estornado(cid)  # 💸 você devolveu: o pagamento não vale mais para renovar
        elif int(((cc.get("saida") or {}).get("etapa")) or 0) >= 2 and re.search(r"liber|renov|ofere|b[oô]nus|\bdias\b|tent[ae]|resolv", instrucao, re.I):
            saida._mudar(cid, etapa=1, registrado=None, falamos=None)  # você mandou tentar de novo: volta a poder renovar
    except Exception as x:  # noqa: BLE001
        print("auditor: saída (dono):", x, flush=True)
    c = caso(cid)
    if c["status"] == "aberto" and c["linha"] != linhas.AUDITOR:
        assumir(cid, por="dono", mensagem=False)
        c = caso(cid)
    enviado = ""
    dono_afirmou = bool(re.search(r"liberei|renovei|ativei|j[aá] (liberei|renovei|ativei|est[aá] (liberad|renovad|ativ))|"
                                  r"(foi|est[aá]) (liberad|renovad|ativad)|pode (liberar|renovar)", instrucao or "", re.I))
    if dono_afirmou:
        try:  # você disse que liberou/renovou: vira fato do sistema (a Juliana não é barrada depois)
            import pagamentos
            pagamentos.registrar_manual(c["chat"], c.get("login") or "(liberado por você)", "", f"dono-disse-{cid}-{int(time.time())}")
        except Exception as x:  # noqa: BLE001
            print("auditor: registrar o que o dono disse:", x, flush=True)
    if instrucao:
        enviado = _enviar_ao_cliente(c, _escrever(c, instrucao), mats, dono_afirmou=dono_afirmou)
    elif mats:
        _enviar_ao_cliente(c, "", mats)
    at = linhas.modulos(c["linha"])[0]
    for a in arquivos:
        try:
            if a.lower().endswith(".pdf"):
                at.enviar_pdf(c["chat"], a, "", "documento")
            else:
                at.enviar_imagem(c["chat"], a, "")
            at.caixa_registrar(c["chat"], "auditor", f"📎 {os.path.basename(a)} (enviado pelo auditor)")
        except Exception as x:  # noqa: BLE001
            raise ValueError(f"não consegui mandar o arquivo: {type(x).__name__}") from x
    with _trava:
        d = _ler()
        if enviado:
            _ev(d["casos"][cid], f"🕵️ {enviado.split(chr(10), 1)[-1] if enviado.startswith('🕵️') else enviado}"[:300])
        if arquivos or mats:
            _ev(d["casos"][cid], f"📎 enviei {len(arquivos) + len(mats)} arquivo(s)/material(is)")
        _salvar(d)
    return enviado


_apresentando = set()


def _apresentar(cid):
    with _trava:
        if cid in _apresentando:
            return  # já está redigindo a apresentação deste caso
        _apresentando.add(cid)
    try:
        c = caso(cid)
        at_c = linhas.modulos(c["linha"])[0] if c else None
        ult = (at_c._historico(c["chat"])[-1:] or [{}])[0] if c else {}
        if c and ult.get("p") == "bot" and time.time() - ult.get("t", 0) < 120 and "paulo" not in str(ult.get("x", "")).lower():
            # a Juliana ACABOU de responder (e não chamou o Paulo): ele não manda outra resposta em cima — entra na próxima
            with _trava:
                d = _ler()
                _ev(d["casos"][cid], "🕵️ assumiu em silêncio (a Juliana tinha acabado de responder)")
                _salvar(d)
            return
        if c and c["status"] == "com_auditor" and (c["linha"] == linhas.AUDITOR or
                                                   primeira_vez(linhas.modulos(c["linha"])[0], c["chat"], c)):
            t_ap = _escrever(c, "apresente-se e diga que já está cuidando do caso pessoalmente; diga o "
                                               "que entendeu do problema e o primeiro passo para resolver", interno=True)
            if any(m.get("p") == "cliente" and m.get("t", 0) > ult.get("t", 0) for m in at_c._historico(c["chat"])[-4:]):
                return  # o cliente escreveu enquanto ele redigia: a resposta normal (do Paulo) já vai (saíam duas, uma contra a outra)
            fim = (at_c._historico(c["chat"])[-1:] or [{}])[0]
            # a Juliana disse “vou chamar o Paulo”: ele entra agora (a trava de 90 s contra resposta em cima o deixava mudo)
            anunciado = fim.get("p") == "bot" and cfg()["nome"].lower() in str(fim.get("x", "")).lower() and primeira_vez(at_c, c["chat"], c)
            if not anunciado and c["linha"] != linhas.AUDITOR and _acabou_de_falar(at_c, c["chat"]):
                nota = "🕵️ não se apresentou agora (a conversa acabou de receber resposta)"
            else:
                nota = "🕵️ se apresentou ao cliente" if _enviar_ao_cliente(c, proativo=not anunciado, texto=t_ap) else ""
            if nota:
                with _trava:
                    d = _ler()
                    _ev(d["casos"][cid], nota)
                    _salvar(d)
    except Exception as x:  # noqa: BLE001
        print("auditor: apresentar:", x, flush=True)
    finally:
        with _trava:
            _apresentando.discard(cid)


# ------------------------------------------------------------------ 🧾 MED (contestação do PIX no banco)
def sinal_med(linha, chat, m, login="", nome="", tel=""):
    """Alerta MED do FastFlow. Aberto: abre o caso, avisa você e (marcado) o auditor entra em contato com o cliente para
    resolver e oferecer dias a mais. Cancelado/rejeitado/aceito: registra no caso e avisa você."""
    c_cfg = cfg()
    resumo = (f"MED #{m['med']} · cobrança #{m.get('cobranca') or '?'} · {_rs(m.get('valor'))} · motivo: "
              f"{m.get('motivo') or '?'} · prazo do banco: {m.get('prazo') or '?'}")
    if not chat:
        _ao_dono(f"🧾 *{('MED aberto' if m['situacao'] == 'aberta' else 'MED ' + m['situacao'])}* — {resumo}\n⚠ Não achei o "
                 "pagamento dessa cobrança (sem telefone do cliente). Veja no painel do FastFlow.")
        return {}
    with _trava:
        d = _ler()
        existente = next((x for x in d["casos"].values() if (x.get("med") or {}).get("med") == m["med"]), None)
    if m["situacao"] != "aberta":
        txt = {"cancelada": "✅ o cliente CANCELOU a contestação", "rejeitada": "✅ o banco REJEITOU a contestação (o valor volta)",
               "aceita": "💸 o banco ACEITOU a contestação (valor devolvido ao cliente)"}.get(m["situacao"], "🧾 MED atualizado")
        if existente:
            with _trava:
                d = _ler()
                cc = d["casos"][existente["id"]]
                cc["med"] = dict(cc.get("med") or {}, situacao=m["situacao"])
                _ev(cc, txt)
                _salvar(d)
        _ao_dono(f"🧾 *Auditoria · MED #{m['med']}*" + (f" ({existente['id']})" if existente else "") + f"\n{txt}\n{resumo}",
                 caso=(existente or {}).get("id"))
        return existente or {}
    if existente and existente["status"] in ("aberto", "com_auditor", "aguardando_dono"):
        return existente
    entrar = c_cfg["entrar"].get("med")
    with _trava:  # abre o caso sem entrar ainda (para guardar o MED antes de a mensagem ser escrita)
        d = _ler()
        c = _caso_do_chat(d, linha, chat)
        if not c:
            d["seq"] = d.get("seq", 0) + 1
            c = {"id": f"A{d['seq']}", "linha": int(linha), "chat": chat, "numero": re.sub(r"\D", "", tel or chat.split("@")[0]),
                 "nome": nome, "login": login, "tipo": "med", "motivo": resumo, "status": "aberto", "criado": time.time(),
                 "atualizado": time.time(), "eventos": [], "instrucoes": []}
            d["casos"][c["id"]] = c
        c["tipo"], c["motivo"] = "med", resumo
        c["login"] = c.get("login") or login
        c["nome"] = c.get("nome") or nome
        c["med"] = {k: m.get(k) for k in ("med", "cobranca", "valor", "motivo", "prazo", "situacao")}
        _ev(c, f"🧾 MED aberto: {resumo}")
        _salvar(d)
        cid = c["id"]
    contato = ""
    if entrar:
        try:
            assumir(cid, por="MED", mensagem=False)
            enviado = _primeiro_contato_med(cid)
            contato = "o auditor já chamou o cliente"
            if enviado:
                contato += f": “{enviado.split(chr(10), 1)[-1][:300]}”"
        except Exception as x:  # noqa: BLE001
            contato = f"não consegui chamar o cliente ({type(x).__name__})"
            print("auditor: MED contato:", x, flush=True)
    cc = caso(cid)
    v_med = _rs(m.get("valor"))
    _ao_dono(f"🧾 *{cid} · MED* ({v_med}, prazo do banco {m.get('prazo') or '?'})\n"
             f"👤 {cc.get('nome') or 'cliente'} ({_fmt_num(cc['numero'])})" + (f" · login {cc['login']}" if cc.get("login") else "")
             + f"\n🕵️ {'Já chamei o cliente para resolver' if entrar and 'não consegui' not in contato else contato or 'Aguardando você'}"
             + (f" e ofereci {c_cfg['med_bonus_dias']} dias de cortesia" if entrar and c_cfg["med_bonus_dias"] else "") + "."
             + f"\n{RODAPE.format(id=cid)}", caso=cid)
    with _trava:
        d = _ler()
        if cid in d["casos"]:
            d["casos"][cid]["avisado"] = time.time()
            _salvar(d)
    return dict(cc, contato=contato)


def _primeiro_contato_med(cid):
    c = caso(cid)
    bonus = int(cfg().get("med_bonus_dias") or 0)
    pedido = ("entre em contato com o cliente pela primeira vez: apresente-se, diga com gentileza que você viu que algo "
              "não saiu como ele esperava com o serviço e que quer resolver pessoalmente; pergunte o que aconteceu (não "
              "funcionou, aparelho, aplicativo diferente do esperado…). Não fale em MED, contestação, golpe nem dinheiro "
              "nesta primeira mensagem" + (f"; diga que, resolvendo, ele ganha {bonus} dias a mais como cortesia" if bonus else "")
              + ".")
    enviado = _enviar_ao_cliente(c, _escrever(c, pedido, interno=True), proativo=True)
    with _trava:
        d = _ler()
        _ev(d["casos"][cid], f"🕵️ {enviado.split(chr(10), 1)[-1][:300]}")
        _salvar(d)
    return enviado


def aplicar_bonus(cid, dias=None, quem="dono"):
    """🎁 Dá dias a mais ao login do cliente (pela API de renovação do painel). Uma vez por caso."""
    c = caso(cid)
    if not c:
        raise ValueError("caso não encontrado")
    if c.get("bonus"):
        raise ValueError(f"{cid} já ganhou {c['bonus']['dias']} dias em {time.strftime('%d/%m %H:%M', time.localtime(c['bonus']['t']))}")
    dias = int(dias or cfg().get("med_bonus_dias") or 0)
    if not 1 <= dias <= 90:
        raise ValueError("diga quantos dias (1 a 90)")
    if not c.get("login"):
        raise ValueError(f"{cid} sem login conhecido: mande “{cid}: pergunte o login” ou renove no painel")
    import painel_api
    if not painel_api.configurado():
        raise ValueError("o painel do servidor não está configurado no Jarvis")
    try:
        novo = painel_api.renovar(c["login"], dias=dias, referencia=f"bonus-{cid}")
    except painel_api.ErroPainel as x:
        raise ValueError(f"o painel recusou: {x}") from x
    __import__("pagamentos").esquecer_validade(c["login"])
    venc = (novo or {}).get("vencimento") or "?"
    with _trava:
        d = _ler()
        cc = d["casos"][cid]
        cc["bonus"] = {"dias": dias, "t": time.time(), "quem": quem, "vencimento": venc}
        cc.setdefault("instrucoes", []).append({"t": time.time(), "x": f"Já demos {dias} dias de cortesia: o acesso agora "
                                                                        f"vence em {venc}. Confirme isso ao cliente."})
        _ev(cc, f"🎁 {dias} dias a mais no login {c['login']} ({quem}) · vence {venc}")
        _salvar(d)
    return venc


def _bonus_aceito(cid, dias_pedidos=None):
    c = caso(cid)
    if not c or c.get("bonus"):
        return
    c_cfg = cfg()
    teto = int(c_cfg.get("med_bonus_dias") or 0) if c.get("med") else int(c_cfg.get("bonus_max") or 0)
    dias = min(int(dias_pedidos or teto or 0), teto)
    if dias <= 0:
        return
    with _trava:
        d = _ler()
        _ev(d["casos"][cid], f"🎁 o cliente aceitou os {dias} dias a mais")
        _salvar(d)
    if cfg().get("bonus_auto") and dias:
        try:
            venc = aplicar_bonus(cid, dias, quem="automático")
            _enviar_ao_cliente(caso(cid), _escrever(caso(cid), f"confirme que os {dias} dias a mais já entraram: o acesso agora "
                                                               f"vence em {venc}", interno=True))
            _ao_dono(f"🎁 dei {dias} dias de cortesia (vence {venc}) para manter o cliente.", caso=cid)
            return
        except ValueError as x:
            if "sem login" in str(x):  # pede o login ao cliente e aplica quando ele mandar
                with _trava:
                    d = _ler()
                    d["casos"][cid].setdefault("instrucoes", []).append(
                        {"t": time.time(), "x": f"O cliente aceitou {dias} dias de cortesia, mas falta o login (usuário) do "
                                                "aplicativo. Peça o login; quando ele mandar, escreva [[BONUS:" f"{dias}]] de novo."})
                    _salvar(d)
                try:
                    _enviar_ao_cliente(caso(cid), _escrever(caso(cid), f"peça com gentileza o login (usuário) do aplicativo "
                                                                       f"para aplicar os {dias} dias de cortesia", interno=True))
                except Exception as y:  # noqa: BLE001
                    print("auditor: pedir login:", y, flush=True)
                return
            _ao_dono(f"⚠ o cliente aceitou {dias} dias, mas não consegui aplicar: {x}", caso=cid)
            return
    _ao_dono(f"🎁 o cliente aceitou {dias} dias a mais; para dar: {cid} bonus {dias}", caso=cid)


# ------------------------------------------------------------------ você no número da auditoria
CMD = re.compile(r"^\s*(?:caso\s*)?a\s?(\d{1,5})\b\s*[:\-–,.]?\s*(.*)$", re.I | re.S)


def _id_no_texto(t):
    m = re.search(r"\*?\bA(\d{1,5})\b\*?", t or "")
    return f"A{m.group(1)}" if m else ""


def do_dono(at3, chat, texto, dados):
    """Você escreveu no número da auditoria. Ordens por caso ou perguntas gerais."""
    texto = str(texto or "").strip()
    if dados.get("_silencioso"):
        _SILENCIO.sim = True
        try:
            return do_dono(at3, chat, texto, {"_interno": 1})
        finally:
            _SILENCIO.sim = False
    if not dados.get("_interno"):
        _anotar_dono("dono", texto)
        try:  # 📌 você disse um app/link/fato novo? vira informação oficial
            import oficiais
            mud = oficiais.aprender(texto, at3._chamar_modelo)
            if mud:
                _dizer(at3, chat, "📌 Anotado como informação oficial (a Juliana e eu passamos a usar já):\n• " + "\n• ".join(mud))
        except Exception as x:  # noqa: BLE001
            print("auditor: oficiais:", x, flush=True)
    sem_audio = re.sub(r"^\[ÁUDIO[^:]*:\s*(.*)\]\s*$", r"\1", texto, flags=re.S).strip()
    legenda = re.search(r"\nLegenda:\s*(.*)$", sem_audio, re.S)
    corpo = legenda.group(1).strip() if legenda else re.sub(r"^\[(IMAGEM|PDF|VÍDEO|ARQUIVO)[^\]]*\]\s*", "", sem_audio).strip()
    arquivos = []
    if at3._MIDIA_PEND.get(chat):
        nomes, _ = at3._MIDIA_PEND.pop(chat)
        arquivos = [p for p in (at3.caixa_midia(n) for n in nomes) if p]
    m = CMD.match(corpo)
    cid = f"A{m.group(1)}" if m else _id_no_texto(dados.get("citado") or "")
    resto = (m.group(2) if m else corpo).strip()
    if not cid:
        return _responder_dono(at3, chat, corpo, arquivos)
    c = caso(cid)
    if not c:
        return _dizer(at3, chat, f"Não achei o caso {cid}. Mande *casos* para ver os abertos.")
    low = resto.lower()
    try:
        if re.fullmatch(r"(assum\w*|entr[ae]\w*|peg[ae]\w*|cuid[ae]\w*)( (o|do|esse|deste|este) caso)?[.!]*", low):
            assumir(cid, por="dono")
            return _dizer(at3, chat, f"🕵️ Entrei na conversa do {cid} ({c.get('nome') or _fmt_num(c['numero'])}). "
                                     "Já me apresento a ele.")
        if re.fullmatch(r"(devolv\w*|libera\w*|sai\w*|volta (pra|para) (a )?juliana)( .{0,30})?[.!]*", low):
            devolver(cid)
            return _dizer(at3, chat, f"↩️ {cid} devolvido: a Juliana volta a atender.")
        if re.fullmatch(r"(resolvid\w*|encerr\w*|finaliz\w*|fech\w*|ok resolvido)( .{0,30})?[.!]*", low):
            devolver(cid, "resolvido", "você marcou")
            return _dizer(at3, chat, f"✅ {cid} marcado como resolvido. A Juliana volta a atender.")
        mr = re.fullmatch(r"renov\w*\s+(?:o\s+)?(?:login\s+)?([\w.@-]{3,40}\s+)?(\d{1,2})\s*(?:m|mes|meses|mês)?"
                          r"(?:\s+(\d{1,2})\s*(?:t|tela|telas)?)?[.!]*", low)
        if mr:  # “A9 renova 3 2” / “A9 renova login123 3 2”: 3 meses, 2 telas
            login_r = (mr.group(1) or "").strip() or c.get("login")
            if not login_r:
                return _dizer(at3, chat, f"⚠ {cid} sem login. Mande: *{cid} renova LOGIN 3 2* (3 meses, 2 telas)")
            import painel_api
            novo = painel_api.renovar(login_r, int(mr.group(2)), referencia=f"dono-{cid}-{int(time.time())}",
                                      conexoes=int(mr.group(3)) if mr.group(3) else None)
            __import__("pagamentos").esquecer_validade(login_r)
            venc = (novo or {}).get("vencimento") or "?"
            txt_c = f"✅ Prontinho! Seu acesso *{login_r}* foi renovado até *{venc}*. É só fechar e abrir o aplicativo. 🙌"
            cc = caso(cid)
            linha_c = linhas.modulos(cc["linha"])[0]
            txt_c += __import__("pagamentos")._dica_app(cc["chat"], login_r)  # “se não abrir, baixe o Xcloud”
            linha_c.enviar(cc["chat"], txt_c)
            linha_c._guardar(cc["chat"], "bot", txt_c, caixa_papel="sistema")
            with _trava:
                d = _ler()
                _ev(d["casos"][cid], f"✅ você renovou {login_r}: {mr.group(2)} mês(es)" + (f", {mr.group(3)} tela(s)" if mr.group(3) else "")
                    + f" · vence {venc}")
                d["casos"][cid]["renovado"] = {"login": login_r, "t": time.time(), "vencimento": venc}
                _salvar(d)
            try:
                import pagamentos
                pagamentos.registrar_manual(cc["chat"], login_r, venc, f"dono-{cid}")
            except Exception as x:  # noqa: BLE001
                print("auditor: registrar renovação:", x, flush=True)
            devolver(cid, "resolvido", f"renovado por você até {venc}")
            return _dizer(at3, chat, f"✅ {cid}: {login_r} renovado até {venc}. Avisei o cliente e devolvi à Juliana.")
        mb = re.fullmatch(r"(?:d[aê]r?\s+)?b[oô]nus(?:\s+(?:de\s+)?(\d{1,2}))?(?:\s*dias?)?[.!]*", low)
        if mb:
            venc = aplicar_bonus(cid, mb.group(1), quem="você (WhatsApp)")
            dias_b = caso(cid)["bonus"]["dias"]
            env = _enviar_ao_cliente(caso(cid), _escrever(caso(cid), f"avise que, como cortesia, ele ganhou {dias_b} dias a mais: o "
                                                                     f"acesso agora vence em {venc}", interno=True))
            return _dizer(at3, chat, f"🎁 {cid}: {dias_b} dias a mais no login {c['login']} · vence {venc}.\nAvisei o cliente: "
                                     f"“{env.split(chr(10), 1)[-1][:300]}”")
        mats = re.findall(r"\bm(\d{1,4})\b", low) if re.match(r"(manda|envia|mande|envie)?\s*(o )?materia", low) else []
        instr = "" if mats and len(low) < 40 else resto
        if not instr and not arquivos and not mats:
            return _dizer(at3, chat, f"🕵️ *{cid}*\n{_panorama(c)}\n{RODAPE.format(id=cid)}")
        enviado = instruir(cid, instr, arquivos, [f"m{x}" for x in mats])
        msg = f"📨 Mandei para {c.get('nome') or _fmt_num(c['numero'])} ({cid}):"
        if enviado:
            msg += f"\n“{enviado.split(chr(10), 1)[-1][:600]}”"
        if arquivos or mats:
            msg += f"\n📎 {len(arquivos) + len(mats)} arquivo(s)"
        return _dizer(at3, chat, msg)
    except ValueError as x:
        return _dizer(at3, chat, f"⚠ {x}")


_SILENCIO = threading.local()


def _dizer(at3, chat, texto):
    if getattr(_SILENCIO, "sim", False):  # ordens aplicadas em lote: um relatório só no fim
        return {"responder": False, "motivo": "lote", "texto": texto}
    _anotar_dono("auditor", texto)
    try:
        at3.enviar(chat, texto, proteger=False)
    except Exception as x:  # noqa: BLE001
        print("auditor: resposta ao dono:", x, flush=True)
    return {"responder": False, "motivo": "auditor respondeu ao dono", "texto": texto}


def lista_texto(todos=False):
    ls = casos(abertos=not todos)
    if not ls:
        return "🕵️ Nenhum caso aberto na auditoria. ✅"
    return "🕵️ *Casos da auditoria*\n\n" + "\n\n".join(_cartao(c, curto=True) for c in ls[:25])


def _anotar_dono(quem, texto):
    """A conversa entre você e o auditor (para ele entender a sua próxima resposta)."""
    with _trava:
        d = _ler()
        d.setdefault("conversa_dono", []).append({"t": time.time(), "p": quem, "x": str(texto)[:700]})
        d["conversa_dono"] = d["conversa_dono"][-16:]
        _salvar(d)


ENTENDER = """Você é o {nome}, auditor do atendimento (IPTV) do DONO. O dono acabou de te escrever pelo WhatsApp. Entenda
de qual CASO ele está falando (pelo nome, login, assunto ou pela última pergunta que você fez a ele) e o que ele quer.
Responda SÓ com um JSON, sem nada antes ou depois:
{{"caso": "A7" ou "", "acao": "instruir" | "responder" | "jarvis" | "assumir" | "devolver" | "resolver" | "bonus" | "renovar" | "lote",
 "lote": [{{"grupo": "estornos|med|golpe|acessos|corte|outros|todos", "acao": "instruir|bonus|liberar|resolver", "texto": "…", "dias": 0, "meses": 0, "telas": 0}}],
 "texto": "para instruir: o que dizer/fazer com o cliente, nas palavras do dono",
 "resposta": "para responder: a sua resposta ao dono (curta, objetiva, em português)",
 "pergunta_jarvis": "para jarvis: a pergunta sobre o sistema (servidor, painel, canais, apps)",
 "dias": 0, "meses": 0, "telas": 0, "login": ""}}
- “instruir”: o dono está dizendo o que fazer/dizer a um cliente (ex.: “fala pra ela que…”, “pode liberar”, “manda o vídeo”).
- “responder”: ele perguntou algo que você sabe pelos casos (ex.: “qual o login dela?”, “o que aconteceu com o João?”).
- “jarvis”: pergunta sobre o SISTEMA que só o Jarvis sabe (servidor, canais caídos, painel, banco).
- “bonus” (dias de cortesia), “renovar” (meses/telas), “assumir”, “devolver”, “resolver”: ações num caso.
- “lote”: o dono respondeu ao RESUMO por grupo (ex.: “estornos: ofereça 5 dias”, “acessos: libere”, “outros: resolve
  como achar melhor”); uma ordem por grupo em "lote". “libere/ativa/renova” num grupo = acao "liberar" (o sistema usa o
  pagamento do cliente; com “1 mês”, ponha meses).
- Se for sobre um cliente mas não der para saber qual, use acao "responder" e pergunte qual (citando os candidatos).
- Ele é o DONO, nunca um cliente.

CASOS ABERTOS (o primeiro é o mais recente):
{casos}

CONVERSA RECENTE ENTRE VOCÊ E O DONO:
{conversa}

MENSAGEM DO DONO AGORA: {texto}"""


def _entender_dono(at3, chat, texto, arquivos=()):
    """Você respondeu sem o número do caso: a IA descobre de qual caso é e o que você quer, e o auditor age."""
    abertos = casos()[:15]
    d = _ler()
    lst = "\n".join(
        f"{c['id']} · {TIPOS.get(c['tipo'], c['tipo'])} · {c.get('nome') or 'sem nome'} ({_fmt_num(c['numero'])})"
        + (f" · login {c['login']}" if c.get("login") else "") + f" · {c['status']}"
        + (f" · você perguntou ao dono: {c['pergunta_dono'][:200]}" if c.get("pergunta_dono") else "")
        + f" · {str(c.get('motivo', ''))[:160]}" for c in abertos) or "(nenhum)"
    conv = "\n".join(f"{'Dono' if m['p'] == 'dono' else 'Você'}: {m['x'][:300]}" for m in d.get("conversa_dono", [])[-10:])
    try:
        bruto = at3._chamar_modelo("Você entende mensagens do dono e responde só JSON.",
                                   [{"role": "user", "content": ENTENDER.format(nome=cfg()["nome"], casos=lst, conversa=conv or "(nada)",
                                                                                texto=texto)}],
                                   max_tokens=500, tempo=90, perfil="paulo")
        j = json.loads(re.search(r"\{.*\}", bruto, re.S).group(0))
    except Exception as x:  # noqa: BLE001
        print("auditor: entender o dono:", type(x).__name__, str(x)[:120], flush=True)
        return _dizer(at3, chat, "🕵️ Não entendi de qual caso é. Comece com o número (ex.: *A3: …*).\n\n" + lista_texto())
    cid = str(j.get("caso") or "").upper().strip()
    acao = j.get("acao") or "responder"
    if acao == "lote" and j.get("lote"):
        _dizer(at3, chat, "👍 Entendido, aplicando a cada caso…")
        def _lt(ordens=j["lote"]):
            feitos = aplicar_lote(at3, chat, ordens)
            _dizer(at3, chat, "✅ Feito:\n" + "\n".join(f"• {f}" for f in feitos) if feitos else "⚠ Não achei casos nesses grupos.")
        threading.Thread(target=_lt, daemon=True).start()
        return {"responder": False, "motivo": "auditor aplicou o lote"}
    c = caso(cid) if cid else None
    if acao == "jarvis" and j.get("pergunta_jarvis"):
        def _jv(pergunta=j["pergunta_jarvis"]):
            import consulta_jarvis
            resp = consulta_jarvis.perguntar(pergunta, "o dono perguntou ao auditor")
            _dizer(at3, chat, f"🤖 *Jarvis*: {resp}")
        _dizer(at3, chat, "🔎 Vou ver isso com o Jarvis e já te digo.")
        threading.Thread(target=_jv, daemon=True).start()
        return {"responder": False, "motivo": "auditor consultou o Jarvis"}
    if not c or acao == "responder":
        return _dizer(at3, chat, (j.get("resposta") or "Sobre qual cliente? " + ", ".join(
            f"{x['id']} ({x.get('nome') or x.get('login') or _fmt_num(x['numero'])})" for x in abertos[:5])).strip())
    quem = f"{cid} ({c.get('nome') or c.get('login') or _fmt_num(c['numero'])})"
    if acao in ("assumir", "devolver", "resolver"):
        r = do_dono(at3, chat, f"{cid} {'assume' if acao == 'assumir' else 'devolve' if acao == 'devolver' else 'resolvido'}", {"_interno": 1})
        return r
    if acao == "bonus":
        return do_dono(at3, chat, f"{cid} bonus {int(j.get('dias') or 0) or ''}".strip(), {"_interno": 1})
    if acao == "renovar":
        return do_dono(at3, chat, f"{cid} renova {j.get('login') or ''} {int(j.get('meses') or 1)} {int(j.get('telas') or 0) or ''}"
                       .replace("  ", " ").strip(), {"_interno": 1})
    instr = (j.get("texto") or texto).strip()
    try:
        enviado = instruir(cid, instr, arquivos)
    except ValueError as x:
        return _dizer(at3, chat, f"⚠ {quem}: {x}")
    return _dizer(at3, chat, f"✅ Entendi: é sobre {quem}." + (f"\nMandei: “{enviado.split(chr(10), 1)[-1][:500]}”" if enviado else "")
                  + (f"\n📎 {len(arquivos)} arquivo(s) repassado(s)" if arquivos else ""))


def _responder_dono(at3, chat, texto, arquivos):
    low = texto.lower().strip()
    if arquivos and not low:
        return _dizer(at3, chat, "📎 Recebi o arquivo. Para qual cliente? Responda com o nome, o login ou o caso (ex.: *A3*).")
    if re.match(r"^(aviso|instabilidade)\s*[:\-]", low):
        import aviso_momento
        return _dizer(at3, chat, aviso_momento.comando(texto.split(":", 1)[1] if ":" in texto else texto.split("-", 1)[1]))
    if re.search(r"renova[cç][oõ]es por comprovante|\bcomprovantes\b|confer(ir|ência) (as )?renova", low):
        import pagamentos
        return _dizer(at3, chat, pagamentos.relatorio_comprovantes_texto(10))
    if re.fullmatch(r"\W*(resumo|pend[eê]ncias?|panorama|status|como est[aá]( o atendimento)?)\W*", low):
        return _dizer(at3, chat, resumo_lote(0) or "✅ Nenhum caso aberto agora.")
    if re.fullmatch(r"\W*(casos?|casos abertos|abertos|auditoria|lista)\W*", low) or not low:
        return _dizer(at3, chat, lista_texto())
    return _entender_dono(at3, chat, texto, arquivos)


def resumo_texto():
    partes = [lista_texto()]
    try:
        import recados
        for n in linhas.lista():
            if n != linhas.AUDITOR:
                partes.append((f"【{linhas.nome(n)}】\n" if len(linhas.lista()) > 2 else "") + recados.pendencias_texto(n))
    except Exception as x:  # noqa: BLE001
        partes.append(f"(pendências da Juliana indisponíveis: {x})")
    return "\n\n".join(partes)[:3800]


# ------------------------------------------------------------------ 📋 resumo agrupado (você responde em lote)
GRUPOS = [  # (tipos, nome do grupo no resumo, chave que você usa para responder)
    (("estorno",), "💸 Estorno / cancelamento", "estornos"),
    (("med",), "🧾 MED (contestação do PIX)", "med"),
    (("golpe",), "🚨 Falou em golpe / reclamação", "golpe"),
    (("travou_renovacao", "conferir_plano"), "🛑 Acesso ainda não liberado", "acessos"),
    (("corte_cedo",), "⏱️ Corte antes do tempo", "corte"),
    (("nao_resolvido", "humano", "contato_direto", "dono"), "🧩 Outros problemas", "outros"),
]
CHAVE_GRUPO = {chave: tipos for tipos, _n, chave in GRUPOS}


def _grupo_de(tipo):
    return next((g for g in GRUPOS if tipo in g[0]), GRUPOS[-1])


def resumo_lote(desde=0):
    """O resumo para você: quantos casos de cada tipo, o que precisa de você e o que já foi resolvido sozinho."""
    todos = casos(abertos=False)
    abertos = [c for c in todos if c["status"] in ("aberto", "com_auditor", "aguardando_dono")]
    resolvidos = [c for c in todos if c["status"] in ("resolvido", "devolvido") and c.get("fim", 0) > desde]
    if not abertos and not resolvidos:
        return ""
    partes = [f"🕵️ *Resumo do atendimento* ({time.strftime('%H:%M')})"]
    precisa = [c for c in abertos if c["status"] == "aguardando_dono" or c["tipo"] in ("conferir_plano",)]
    for tipos, nome_g, chave in GRUPOS:
        do_g = [c for c in abertos if c["tipo"] in tipos]
        if not do_g:
            continue
        partes.append(f"\n*{nome_g}: {len(do_g)}*  (responda “{chave}: …”)")
        for c in do_g[:8]:
            quem = (c.get("nome") or "").split(" ")[0] or _fmt_num(c["numero"])
            pergunta = c.get("pergunta_dono") if c["status"] == "aguardando_dono" else ""
            estado = ("🙋 precisa de você: " + pergunta[:90]) if pergunta else \
                {"com_auditor": f"{cfg()['nome']} cuidando", "aberto": "aguardando"}.get(c["status"], c["status"])
            partes.append(f"• {c['id']} {quem}" + (f" ({c['login']})" if c.get("login") else "") +
                          f" — {str(c.get('motivo', ''))[:70]} · {estado}")
        if len(do_g) > 8:
            partes.append(f"• … e mais {len(do_g) - 8}")
    if resolvidos:
        lib = sum(1 for c in resolvidos if any("liberad" in e["x"] for e in c.get("eventos", [])))
        bon = sum(1 for c in resolvidos if c.get("bonus"))
        partes.append(f"\n✅ Resolvidos desde o último resumo: {len(resolvidos)}"
                      + (f" (liberados: {lib}" if lib else " (") + (f", com cortesia: {bon}" if bon else "") + ")")
    partes.append("\n↩️ Responda tudo numa mensagem, ex.: *estornos: ofereça 5 dias* · *acessos: libere* · "
                  "*A7: diga que…*" + (f"\n🙋 {len(precisa)} caso(s) esperando a sua decisão." if precisa else ""))
    return "\n".join(partes)[:3900]


def _mandar_resumo_lote(forcar=False):
    with _trava:
        d = _ler()
        ultimo = d.get("ultimo_lote", 0)
    novidade = any(c.get("novidade", 0) > ultimo or c.get("fim", 0) > ultimo for c in casos(abertos=False))
    if not forcar and (not novidade or time.time() - ultimo < cfg()["resumo_min"] * 60 or madrugada()):
        return False  # (de madrugada o resumo espera as 8h; pagamento travado avisa pelo retorno.py)
    txt = resumo_lote(ultimo)
    with _trava:
        d = _ler()
        d["ultimo_lote"] = time.time()
        _salvar(d)
    if not txt:
        return False
    _ao_dono(txt)
    _anotar_dono("auditor", txt)
    return True


def aplicar_lote(at3, chat, ordens):
    """Você respondeu ao resumo por grupo (“estornos: ofereça 5 dias”, “acessos: libere”): aplica a cada caso aberto."""
    feitos, ver = [], []
    for o in ordens:
        g = str(o.get("grupo") or "").lower().strip()
        tipos = None if g in ("todos", "tudo") else CHAVE_GRUPO.get(g)
        if g not in ("todos", "tudo") and not tipos:
            continue
        alvo = [c for c in casos() if tipos is None or c["tipo"] in tipos]
        acao = o.get("acao") or "instruir"
        n_ok = 0
        for c in alvo:
            try:
                if acao == "liberar":
                    import pagamentos
                    msg, mot = pagamentos.liberar_pendente(c["chat"], c.get("login") or None)
                    if msg:
                        at_l = linhas.modulos(c["linha"])[0]
                        at_l.enviar(c["chat"], msg)
                        at_l._guardar(c["chat"], "bot", msg, caixa_papel="sistema")
                        devolver(c["id"], "resolvido", f"liberado por ordem sua ({mot})")
                        n_ok += 1
                    elif o.get("meses") and c.get("login"):
                        r = do_dono(at3, chat, f"{c['id']} renova {int(o['meses'])} {int(o.get('telas') or 0) or ''}".strip(),
                                    {"_interno": 1, "_silencioso": 1})
                        n_ok += 1 if "✅" in (r or {}).get("texto", "") else 0
                    elif "não confirmada" in mot or "recebedor" in mot:
                        ver.append(f"{c['id']} ({c.get('nome') or c.get('login') or ''}): {mot} — veja a imagem no painel e "
                                   f"use “{c['id']} renova 1”")
                    else:
                        instruir(c["id"], "o pagamento ainda não apareceu para liberar; peça com gentileza o comprovante "
                                          "deste pagamento (se ainda não mandou) ou o login que aparece no app agora")
                elif acao == "bonus":
                    aplicar_bonus(c["id"], o.get("dias"), quem="você (resumo)")
                    instruir(c["id"], f"avise com carinho que demos {int(o.get('dias') or cfg()['bonus_max'])} dias de cortesia "
                                      "e confirme o novo vencimento")
                    n_ok += 1
                elif acao == "resolver":
                    devolver(c["id"], "resolvido", "você marcou pelo resumo")
                    n_ok += 1
                else:
                    instruir(c["id"], str(o.get("texto") or ""))
                    n_ok += 1
            except Exception as x:  # noqa: BLE001
                print("auditor: lote:", c["id"], x, flush=True)
        feitos.append(f"{g}: {n_ok}/{len(alvo)} ({acao})")
    if ver:
        feitos.append("🔎 NÃO liberei sozinho (precisa você olhar o comprovante):\n   " + "\n   ".join(ver))
    return feitos


# ------------------------------------------------------------------ rotina (no serviço do painel)
def _laco():
    ultimo_resumo = ""
    while True:
        try:
            c_cfg = cfg()
            agora = time.time()
            # 1) não resolvidos (Juliana) que ainda não foram avisados: juntos, a cada lote_min
            novos = [c for c in casos() if not c.get("avisado") and c["tipo"] not in URGENTES
                     and agora - c.get("criado", agora) > c_cfg["lote_min"] * 60]
            if novos:  # não resolvidos: o auditor entra (se marcado); você só é chamado quando ele precisar de você
                for c in novos:
                    if cfg()["entrar"].get(c["tipo"]) and c["status"] == "aberto" and c["linha"] != linhas.AUDITOR:
                        try:
                            assumir(c["id"], por="auto")
                            threading.Thread(target=_apresentar, args=(c["id"],), daemon=True).start()
                        except Exception as x:  # noqa: BLE001
                            print("auditor: entrar:", x, flush=True)
                with _trava:
                    d = _ler()
                    for c in novos:
                        if c["id"] in d["casos"]:
                            d["casos"][c["id"]]["avisado"] = agora
                    _salvar(d)
            # 2) caso com o auditor sem resposta do cliente há devolver_h horas → devolve à Juliana
            for c in casos():
                if c["status"] == "com_auditor" and agora - c.get("atualizado", agora) > c_cfg["devolver_h"] * 3600:
                    devolver(c["id"], "devolvido", f"sem resposta do cliente há {c_cfg['devolver_h']} h")
            # 2b) 🤖 libera sozinho quem já mandou pagamento + login (a cada 3 min)
            if agora - _vivo.get("varredura", 0) > 180:
                _vivo["varredura"] = agora
                try:
                    import pagamentos
                    for ch, mot in pagamentos.varrer_pendentes():
                        print(f"auditor: 🤖 liberado sozinho {ch.split('@')[0]}: {mot}", flush=True)
                except Exception as x:  # noqa: BLE001
                    print("auditor: varredura:", x, flush=True)
                try:  # ⏰ pagou, pedimos o login e ele não respondeu em 2 h: um lembrete
                    import pagamentos
                    pagamentos.lembrar_login()
                except Exception as x:  # noqa: BLE001
                    print("auditor: lembrete do login:", type(x).__name__, str(x)[:120], flush=True)
            # 2c) 📋 resumo agrupado (no lugar dos avisos por caso)
            if c_cfg.get("avisos") == "resumo" and c_cfg["avisar"]:
                _mandar_resumo_lote()
            # 3) resumo nos horários
            hm = time.strftime("%H:%M")
            if c_cfg["avisar"] and hm in (c_cfg.get("resumo_horas") or "").split(",") and ultimo_resumo != time.strftime("%Y%m%d") + hm:
                ultimo_resumo = time.strftime("%Y%m%d") + hm
                _ao_dono("🕵️ *Resumo da auditoria*\n\n" + resumo_texto())
        except Exception as x:  # noqa: BLE001
            print("auditor:", x, flush=True)
        time.sleep(30)


def iniciar():
    if _vivo["ok"]:
        return
    _vivo["ok"] = True
    threading.Thread(target=_laco, daemon=True, name="auditor").start()
    try:
        import retorno
        retorno.iniciar()  # ⏳ ninguém fica esperando: Paulo resolve, você é cobrado, o cliente é atualizado
    except Exception as x:  # noqa: BLE001
        print("auditor: retorno:", x, flush=True)
