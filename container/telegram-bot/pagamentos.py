"""Pagamentos (aviso no Telegram, de qualquer gateway: aviso_pagamento.py) -> confere o login no painel -> confirma ou pede o login no WhatsApp.

Regras fixas (nada aqui é decidido pelo modelo de IA):
- cada pagamento (#id) é processado UMA vez;
- o Status do aviso manda: “renovado” (o sistema do dono já renovou) → o Jarvis NÃO renova, só anota; “não renovado” →
  ele resolve; Status que não dá para entender → não renova sozinho (confere no painel e, se preciso, chama o dono);
- "Nome informado" só é tratado como login se o painel confirmar que o login existe;
- cada pagamento novo renova pela API (mesmo se o cliente ainda tem dias: quem paga adiantado ganha os dias a mais);
  se a API falhar, tenta de novo sozinho e avisa você;
- sem login, pergunta no WhatsApp e espera a resposta (o atendimento confere e conclui).
- 📴 MODO PASSIVO (padrão; painel: “avisar o cliente ao receber o pagamento” = não): renova do mesmo jeito, mas NÃO
  manda mensagem; quando o cliente chamar (“paguei”, comprovante…), o atendimento confere o pagamento pelo telefone ou
  pelo login e responde (já renovado → login e validade; sem login → pede o login e renova).
- toda mensagem ao cliente é personalizada (variar.py): o WhatsApp suspende número que repete o mesmo texto.
"""
import json
import os
import random
import re
import threading
import time
import unicodedata

import atend_config as C
import jarvis_core as core

ARQ = os.path.join(core.CONFIG_DIR, "atendimento", "pagamentos.json")
_lock = threading.Lock()
LOGIN_RE = re.compile(r"^[A-Za-z0-9._@-]{3,40}$")


def planos_detalhe():
    """Valor pago -> (meses, telas). Ex.: 25=1,30=1,70=3:2,130=6:3 (ou em dias: 70=90d:2). Sem :telas = as telas
    que o login já tem."""
    t = {}
    import painel_api
    for par in str(painel_api.config()["planos"]).split(","):
        if "=" in par:
            v, m = par.split("=", 1)
            m, _, telas = m.strip().lower().partition(":")
            try:  # "70=3" = 3 meses; "70=90d" = 90 dias; ":2" = 2 telas
                meses = round(int(m[:-1]) / 30, 4) if m.endswith("d") else int(m)
                t[round(float(v.replace(",", ".")), 2)] = (meses, int(telas) if telas.strip().isdigit() else None)
            except ValueError:
                pass
    return t


def plano_para_valor(valor):
    """(meses, telas, valor_do_plano, exato). Valor fora da tabela: o MAIOR plano que cabe no que foi pago (o cliente
    nunca leva mais do que pagou). Menor que o plano mais barato: (None, None, None, False)."""
    pd = planos_detalhe()
    try:
        v = round(float(valor), 2)
    except (TypeError, ValueError):
        return None, None, None, False
    if v in pd:
        return pd[v][0], pd[v][1], v, True
    cabem = [x for x in pd if x <= v + 0.01]
    if not cabem:
        return None, None, None, False
    melhor = max(cabem)
    return pd[melhor][0], pd[melhor][1], melhor, False


def dias_txt(meses):
    """3 → “90 dias” (a tabela pode estar em meses ou em dias; para o cliente e para você, sempre em dias)."""
    return f"{round(float(meses) * 30)} dias"


def _reais(v):
    return f"R$ {v:.2f}".replace(".", ",")


def tabela_txt():
    """“R$ 25,00 = 30 dias · R$ 45,00 = 60 dias …” — a tabela oficial (📱 → Configurar atendimento)."""
    return " · ".join(f"{_reais(v)} = {dias_txt(m)}" + (f" ({t} tela{'s' if t > 1 else ''})" if t else "") for v, (m, t) in sorted(planos_detalhe().items()))


def tabela_lista():
    """A tabela em lista, do jeito que vai para o cliente."""
    return "Os planos são:\n" + "\n".join("• " + x for x in tabela_txt().split(" · "))


def planos():
    """Valor pago -> meses (compatível)."""
    return {v: m for v, (m, _t) in planos_detalhe().items()}


def avisar_ativo():
    import painel_api
    return str(painel_api.config().get("avisar_cliente", "nao")).lower() in ("sim", "1", "true", "on")


_alterna = {"n": 0}


def _modulo_aviso():
    """O número escolhido no painel para o aviso: fixo (1, 2, 4, 5) ou alternando entre os ligados. Desligado → o 1. Em "auto" quem
    escolhe é `_linha_para` (o menos carregado)."""
    import linhas
    import painel_api
    escolha = str(painel_api.config().get("linha_aviso", "1"))
    n = 1
    if escolha.isdigit() and int(escolha) != linhas.AUDITOR and linhas.ativa(int(escolha)):
        n = int(escolha)
    elif escolha == "alternar":
        ls = linhas.atendimento_lista()
        _alterna["n"] += 1
        n = ls[_alterna["n"] % len(ls)] if ls else 1
    return linhas.modulos(n)[0], n


_ESTADO_LINHA = {}
_VEZES = {}


def _linha_caiu(n):
    """O WhatsApp do número n está desconectado (bloqueado, pedindo QR)? Guarda a resposta por 1 min."""
    import linhas
    t, caiu = _ESTADO_LINHA.get(n, (0, False))
    if time.time() - t > 60:
        try:
            caiu = linhas.modulos(n)[0].status_whatsapp().get("status") in ("SCAN_QR_CODE", "STOPPED", "FAILED", "SEM_SESSAO", "ERRO", "DESLIGADO")
        except Exception:  # noqa: BLE001
            caiu = False
        _ESTADO_LINHA[n] = (time.time(), caiu)
    return caiu


def _linha_para(tel, precisa_resposta=False):
    """De qual número sai a mensagem deste pagamento: (módulo, n, chat). Prefere o número onde o cliente JÁ conversa (menos risco
    de bloqueio, e a resposta dele cai na conversa certa); senão, ⚖️ o menos carregado (ou o escolhido no painel). Nunca um que caiu, se houver outro; e, se
    precisa da resposta dele (falta o login), um com o robô ligado."""
    import linhas
    import painel_api
    alvo = _tel(tel)
    auto = str(painel_api.config().get("linha_aviso", "auto")) == "auto"
    escolhido = 0 if auto else _modulo_aviso()[1]
    op = []
    for n in linhas.atendimento_lista() or [1]:
        mod = linhas.modulos(n)[0]
        chat, t = "", 0
        try:
            e = mod._ler_estado()
            ligado = bool(e.get("ligado", True))
            for c in mod.caixa_lista(1500):
                if alvo and _tel(mod._numero(e, c["chat"])) == alvo:
                    chat, t = c["chat"], float(c.get("t") or 0)
                    break
        except Exception as x:  # noqa: BLE001
            print("pagamentos: conversa do cliente:", type(x).__name__, flush=True)
            ligado = True
        try:
            peso = round(mod.carga() + _VEZES.get(n, 0) / 1000, 3) if auto else int(n != escolhido)  # empate: quem mandou menos
        except Exception:  # noqa: BLE001
            peso = 0
        op.append(((_linha_caiu(n), precisa_resposta and not ligado, not chat, peso, -t), n, mod, chat))
    _k, n, mod, chat = min(op, key=lambda x: x[0])
    _VEZES[n] = _VEZES.get(n, 0) + 1
    return mod, n, chat or mod.chat_do_telefone(tel)


def _numero_da_conversa(chat):
    """O número em que esta conversa acontece (a mais recente): (módulo, n)."""
    import linhas
    op = []
    for n in linhas.lista():
        mod = linhas.modulos(n)[0]
        try:
            h = mod._historico(chat)
        except Exception:  # noqa: BLE001
            h = []
        if h:
            op.append((h[-1].get("t", 0), n, mod))
    if op:
        _t, n, mod = max(op, key=lambda x: x[0])
        return mod, n
    return linhas.modulos(1)[0], 1


def _avisar_cliente(msg, tel="", chat="", agora=False, linha=None):
    """Manda ao cliente a mensagem do pagamento. Devolve (situação, chat)."""
    try:
        if linha:
            mod, n, chat = linha
        elif chat:
            mod, n = _numero_da_conversa(chat)
        elif tel:
            mod, n, chat = _linha_para(tel)
        else:
            return "⚠️ cliente não avisado: o aviso veio sem telefone", ""
        if not mod._historico(chat):  # 1ª mensagem deste número para ele: diz quem é (de um número desconhecido parecia golpe)
            msg = random.choice(APRESENTA) + "\n\n" + msg
        if time.time() - mod._ler_estado().get("sem_zap", {}).get(chat.split("@")[0], 0) < 86400:
            return f"⚠️ cliente não avisado: o número +{chat.split('@')[0]} não tem WhatsApp", ""
        return mod.enviar_sistema(chat, msg, agora=agora) + f" (número {n})", chat
    except Exception as x:  # noqa: BLE001
        return f"⚠️ WhatsApp não enviado ({type(x).__name__})", chat


def robo_pausado(chat, texto):
    """⏸ O robô está pausado e o cliente respondeu com o login que pedimos: o pagamento já está confirmado no Telegram, então ativa e
    confirma para ele (27/12/2026: renovação sem depender de ninguém). Conversa, mesmo, só com o robô ligado."""
    p = pendente(chat)
    cand = next((x for x in _candidatos_login(_sem_midia(texto or "")) if re.search(r"\d", x)), "") if p else ""
    if cand and avisar_ativo() and C.recurso("pagamentos"):
        try:
            msg = concluir_pendente(chat, texto)
            if msg:
                print("pagamentos: robô pausado, login do pagamento:", _avisar_cliente(msg, chat=chat, agora=True)[0], flush=True)
                return
        except Exception as x:  # noqa: BLE001
            print("pagamentos: robô pausado:", type(x).__name__, str(x)[:120], flush=True)
    if cand:
        _relatar(f"⏸ #{p['id']} · {p.get('pagador') or '-'} · R$ {p.get('valor')}: o cliente mandou o login {cand}, mas o robô está "
                 f"pausado. Para ativar: /pagamentos login {p['id']} {cand}", "precisa", f"ren-{p['id']}")


APRESENTA = ("Aqui é do atendimento da sua assinatura de TV 📺", "📺 Atendimento da sua assinatura de TV",
             "Aqui é do atendimento do seu aplicativo de TV 📺", "📺 Atendimento do seu app de TV")


def _calado(pag, fonte=""):
    """Primeira leitura de um bot de pagamentos: os avisos das últimas 24 h já foram resolvidos por você. Só anota, sem mandar
    mensagem atrasada a todo mundo (o de agora há pouco é avisado normalmente)."""
    return "primeira" in str(fonte) and not _pagou_agora(pag, 30)


def _texto(chave, pag=None, nome="", **v):
    """Mensagem ao cliente, sempre personalizada (fatos exatos preservados)."""
    if chave in ("pag_login_anotado", "pag_pedir_comprovante", "pag_aguardando", "pag_aviso_renovado", "pag_ja_renovado") and v.get("login"):
        import app_certo
        if app_certo.errado(v["login"]):  # 📲 “paga que eu ativo” ou “é só abrir e usar”, no app em manutenção, seria promessa que não dá para cumprir
            chave = "app_errado_dias" if chave.endswith("renovado") else "app_errado_login"
            v.setdefault("visual", app_certo.visual())
    try:  # 📌 {app} e {aparelhos} das mensagens prontas vêm das informações oficiais e do 🧠 cérebro
        import oficiais
        import cerebro_atend
        if chave == "pag_comprovante_pedir_login" and "app" not in v:
            import app_certo
            if app_certo.tem_lista():  # “o login que aparece no Xcloud” para quem usa o Playsim: vale o app dele
                v["app"] = "que você usa"
        v.setdefault("app", oficiais.app_texto() or "*UniTV Brasil*")
        if "visual" not in v:
            import app_certo
            v["visual"] = app_certo.visual()
        ap = cerebro_atend.aparelhos_oficial()
        ap = ap.replace("só Android", "").strip(": ")
        v.setdefault("aparelhos", ", só para Android" + (f" ({ap})" if ap else ""))
    except Exception:  # noqa: BLE001
        v.setdefault("app", "*UniTV Brasil*")
        v.setdefault("aparelhos", "")
        v.setdefault("visual", "")
    base = C.msg(chave, nome=nome, **v)
    if pag is not None and not avisar_ativo():
        return base  # modo passivo: este texto não vai para o cliente (não gasta IA à toa)
    import variar
    import oficiais
    base = oficiais.corrigir(base)
    fatos = [v.get("login"), v.get("data"), v.get("vencimento"), v.get("valor") if v.get("valor") and "R$" in str(v.get("valor")) else None]
    # a variação de texto (IA auxiliar) também tem que manter os LINKS e o NOME DO APP exatamente como estão
    fatos += re.findall(r"https?://[^\s)>\]*_\"']+", base)
    of = oficiais.ler()
    if of["app"] and of["app"].lower() in base.lower():
        fatos.append(of["app"])
    # 🛟 passo a passo (login novo, trocar de app): só a saudação varia; a IA resumia e perdia a instrução
    return oficiais.corrigir(variar.personalizar(base, fatos, nome, usar_ia=not chave.startswith(("socorro_", "login_nao_encontrado", "pag_login_nao_achado", "so_android"))))  # 📌 app/link oficiais


def _valor(txt):
    m = re.search(r"R\$\s*([\d.]+,\d{2}|\d+(?:[.,]\d{2})?)", txt or "")
    if not m:
        return None
    v = m.group(1)
    v = v.replace(".", "").replace(",", ".") if "," in v else v
    try:
        return round(float(v), 2)
    except ValueError:
        return None


def ler_mensagem(texto):
    """Extrai os dados do aviso de pagamento (formato novo, de qualquer gateway, ou o antigo do FastFlow). None se não for."""
    import aviso_pagamento
    novo = aviso_pagamento.ler(texto)
    velho = _ler_fastflow(texto)
    if velho:
        novo = novo or {}
        return dict(velho, gateway="FastFlow", status=novo.get("status", ""), renovou=novo.get("renovou", ""))
    return novo


def _ler_fastflow(texto):
    """O formato antigo: 'PAGAMENTO FASTFLOW RECEBIDO' + 'FastFlow #123'."""
    if not texto or "FASTFLOW" not in texto.upper() or "RECEBIDO" not in texto.upper():
        return None
    linha = lambda rotulo: (re.search(rf"{rotulo}\s*:?\s*(.+)", texto, re.I) or [None, None])[1]  # noqa: E731
    pid = re.search(r"FastFlow\s*#\s*(\d+)", texto, re.I)
    tel = re.sub(r"\D", "", linha(r"Telefone") or "")
    if not pid or len(tel) < 10:
        return None
    nome_inf = (linha(r"Nome informado") or "").strip().strip("*_ ")
    login_l = re.sub(r"[*_`]", "", (linha(r"(?<![A-Za-zÀ-ú])Login") or "")).strip().split(" ")[0] if linha(r"(?<![A-Za-zÀ-ú])Login") else ""
    pagador = re.sub(r"\s*\(an[oô]nimo\)\s*$", "", (linha(r"Pagador") or "").strip().strip("*_ "), flags=re.I)
    return {"id": pid.group(1), "telefone": tel, "pagador": pagador, "nome_informado": nome_inf, "login": login_l,
            "valor": _valor(linha(r"Valor") or ""), "data": (linha(r"Data") or "").strip()}


def _pagou_agora(pag, minutos=60):
    """O pagamento é de agora há pouco (o leitor também recupera os das últimas 24 h ao ligar)?"""
    m = re.search(r"(\d{1,2})/(\d{1,2})/(\d{2,4})\D{1,6}(\d{1,2}):(\d{2})", str((pag or {}).get("data") or ""))
    if not m:
        return False
    d, mes, a, h, mi = (int(x) for x in m.groups())
    try:
        t = time.mktime((a + 2000 if a < 100 else a, mes, d, h, mi, 0, 0, 0, -1))
    except (ValueError, OverflowError):
        return False
    return -600 < time.time() - t < minutos * 60


def ler_med(texto):
    """Alerta “MED FASTFLOW” (o banco do pagador abriu/decidiu uma contestação de um PIX). None se não for um."""
    t = str(texto or "")
    import aviso_pagamento
    novo = aviso_pagamento.ler_med(t)
    if novo and not re.search(r"\bMED\s*:?\s*#\s*\d+", t):
        return novo
    if "FASTFLOW" not in t.upper() or not re.search(r"\bMED\b", t):
        return None
    med = re.search(r"\bMED\s*:?\s*#\s*(\d+)", t, re.I)
    if not med:
        return None
    cob = re.search(r"Cobran\w*\s+FastFlow\s*:?\s*#\s*(\d+)", t, re.I) or re.search(r"FastFlow\s*:?\s*#\s*(\d+)", t, re.I)
    linha = lambda rot: ((re.search(rf"{rot}\s*:?\s*(.+)", t, re.I) or [None, ""])[1] or "").strip().strip("*_ ")  # noqa: E731
    low = t.lower()
    situacao = ("aberta" if re.search(r"abriu (uma )?contesta", low) else
                "cancelada" if re.search(r"cancel", low) else
                "rejeitada" if re.search(r"rejeit|negad|improced", low) else
                "aceita" if re.search(r"aceit|procedente|devolvid|estornad", low) else "atualizada")
    return {"med": med.group(1), "cobranca": cob.group(1) if cob else "", "valor": _valor(linha(r"Valor")),
            "motivo": linha(r"Motivo"), "prazo": linha(r"Prazo[^:\n]*"), "situacao": situacao, "texto": t[:2000]}


def processar_med(m, fonte="telegram"):
    """🧾 MED: acha o cliente pela cobrança (o mesmo # do pagamento), avisa você e chama o auditor para entrar em
    contato, resolver o problema e oferecer mais tempo de assinatura (fidelização)."""
    chave = f"{m['med']}-{m['situacao']}"
    with _lock:
        d = _ler()
        meds = d.setdefault("meds", {})
        if chave in meds:
            return {"ok": True, "repetido": True, "id": "MED" + m["med"]}
        rec = d.get("recebidos", {}).get(m["cobranca"]) or {}
        pag = ler_mensagem(d.get("textos", {}).get(m["cobranca"]) or "") or {}
        anterior = next((v for k, v in meds.items() if k.startswith(m["med"] + "-")), {})
        # a mesma contestação avisada pelos dois bots (o novo e o antigo), com números diferentes: um caso só
        if m["cobranca"] and any(v.get("cobranca") == m["cobranca"] and v.get("situacao") == m["situacao"] for v in meds.values()):
            return {"ok": True, "repetido": True, "id": "MED" + m["med"]}
    tel = rec.get("telefone") or pag.get("telefone") or anterior.get("telefone") or m.get("telefone") or ""
    login = rec.get("login") or pag.get("login") or anterior.get("login") or ""
    if not login and LOGIN_RE.match(m.get("login") or "") and re.search(r"\d", m["login"]):
        login = m["login"]
    nome = rec.get("pagador") or pag.get("pagador") or anterior.get("nome") or m.get("pagador") or ""
    linha_n, chat = 1, anterior.get("chat") or ""
    if tel and not chat:
        try:
            import atendimento
            _mod_med, linha_n, chat = _linha_para(tel, precisa_resposta=True)
        except Exception as x:  # noqa: BLE001
            print("pagamentos: MED sem chat:", x, flush=True)
            chat = re.sub(r"\D", "", tel) + "@c.us"
    with _lock:
        d = _ler()
        d.setdefault("meds", {})[chave] = dict(m, telefone=tel, login=login, nome=nome, chat=chat, linha=linha_n,
                                               ts=time.time(), fonte=fonte, texto=m["texto"][:1500])
        d["meds"] = dict(list(d["meds"].items())[-500:])
        _salvar(d)
    quem = f"{nome or 'cliente'}" + (f" (+{tel})" if tel else "") + (f" · login {login}" if login else "")
    sit = {"aberta": "🚨 MED aberto", "cancelada": "✅ MED cancelado", "rejeitada": "✅ MED rejeitado pelo banco",
           "aceita": "💸 MED aceito (valor devolvido)", "atualizada": "🧾 MED atualizado"}[m["situacao"]]
    v_txt = f"R$ {m['valor']:.2f}".replace(".", ",") if m.get("valor") else "R$ ?"
    _relatar(f"{sit} #{m['med']} · cobrança #{m['cobranca'] or '?'} · {v_txt} · {quem}"
             + (f" · motivo: {m['motivo']}" if m.get("motivo") else "") + (f" · prazo do banco: {m['prazo']}" if m.get("prazo") else "")
             + ("" if tel else " · NÃO achei o pagamento desta cobrança (sem telefone do cliente)"), "precisa", f"med-{m['med']}")
    try:
        import auditor
        r = auditor.sinal_med(linha_n, chat, m, login=login, nome=nome, tel=tel)
    except Exception as x:  # noqa: BLE001
        print("pagamentos: MED → auditor:", x, flush=True)
        r = {}
    return {"ok": True, "id": "MED" + m["med"], "resumo": f"{sit}: {quem}" + (f" · caso {r.get('id')}" if r.get("id") else ""),
            "whatsapp": r.get("contato", "")}


def _ler():
    try:
        return json.load(open(ARQ, encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"processados": {}, "pendentes": {}}


def _salvar(d):
    os.makedirs(os.path.dirname(ARQ), exist_ok=True)
    d["processados"] = dict(list(d.get("processados", {}).items())[-2000:])
    tmp = ARQ + ".tmp"
    json.dump(d, open(tmp, "w", encoding="utf-8"), ensure_ascii=False)
    os.replace(tmp, ARQ)


def _relatar(texto, tipo="ok", chave=None):
    """Vai para o 📋 resumo da Juliana (não manda uma mensagem por evento)."""
    try:
        import resumo_atend
        resumo_atend.registrar("💰 " + texto, tipo, chave)
    except Exception as e:  # noqa: BLE001
        print("pagamentos: resumo:", e, flush=True)
        import rotinas
        rotinas.avisar_telegram("💰 " + texto)


def _tel(t):
    """Telefone comparável: DDD + 8 últimos dígitos (ignora 55 e o 9º dígito)."""
    d = re.sub(r"\D", "", str(t or ""))
    if d.startswith("55") and len(d) >= 12:
        d = d[2:]
    return (d[:2] + d[-8:]) if len(d) >= 10 else d


def simular(texto):
    """🧪 Teste SEM renovar e SEM mandar nada: lê a mensagem do FastFlow e mostra o que o Jarvis faria."""
    import painel_api
    import atend_config as Cfg
    linhas = ["🧪 TESTE (nada foi renovado nem enviado)"]
    med = ler_med(texto)
    if med:
        with _lock:
            achou = med["cobranca"] in _ler().get("recebidos", {})
        return "\n".join(linhas + [
            f"🧾 É uma contestação (MED) #{med['med']} · {med.get('gateway') or 'FastFlow'} · situação: {med['situacao']}",
            f"• Pagamento contestado: #{med['cobranca'] or '(não veio)'} " + ("✅ achei este pagamento aqui" if achou else
                                                                              "(não achei este id entre os pagamentos recebidos)"),
            f"• Cliente: {med.get('pagador') or '-'} · {'+' + med['telefone'] if med.get('telefone') else 'sem telefone na mensagem'} · "
            f"login {med.get('login') or '-'} · R$ {med.get('valor') or '?'}",
            f"• Motivo: {med.get('motivo') or '-'} · prazo: {med.get('prazo') or '-'}",
            "• Faria: abrir o caso na 🕵️ auditoria, te avisar e o Paulo procurar o cliente (se marcado)" if med["situacao"] == "aberta" else
            "• Faria: registrar no caso e te avisar"])
    pag = ler_mensagem(texto)
    if not pag:
        return ("🧪 Não reconheci como aviso de pagamento. Ele precisa começar com “Pagamento recebido” e ter as linhas "
                "“Pagador: …”, “Valor: …” e “Nome informado: …” (ou “Telefone: …”).")
    linhas.append(f"• Pagamento #{pag['id']} · {pag.get('gateway')} · {pag['pagador'] or '-'} · "
                  f"{'+' + pag['telefone'] if pag['telefone'] else 'sem telefone'} · R$ {pag.get('valor') or '?'}")
    if pag.get("renovou"):
        linhas.append(f"• Status: “{pag['status'] or '(não veio)'}” → " + {
            "renovado": "✅ o SEU sistema já renovou: o Jarvis NÃO renova de novo, só anota para responder o cliente",
            "nao": "o seu sistema NÃO renovou: o Jarvis resolve (abaixo)",
            "pendente": "ainda pendente: o Jarvis não renova; confere no painel em 10 min",
            "?": "⚠️ não entendi se renovou: o Jarvis não renova sozinho; confere no painel em 10 min e te chama"}[pag["renovou"]])
    with _lock:
        ja = pag["id"] in _ler().get("processados", {})
    if ja:
        linhas.append("• ⚠️ Esse #id JÁ foi processado antes: o Jarvis ignora repetidos.")
    if not Cfg.recurso("pagamentos"):
        linhas.append("• ⚠️ A automação de pagamentos está DESLIGADA (📱 WhatsApp → recursos): ele só avisaria você.")
    det = planos_detalhe()
    meses, telas = det.get(pag.get("valor"), (None, None))
    m_cabe, _t_cabe, v_cabe, _ex = plano_para_valor(pag.get("valor"))
    linhas.append(f"• Plano: {dias_txt(meses)}" + (f", {telas} tela(s)" if telas else ", mantém as telas do login") if meses else
                  f"• Plano: {pag.get('valor')} não está na tabela; aplicaria o de {_reais(v_cabe)} ({dias_txt(m_cabe)}) e te contaria" if m_cabe else
                  f"• ⚠️ R$ {pag.get('valor')} é menor que o plano mais barato ({tabela_txt()}): ele não renovaria (te avisaria).")
    if not meses and m_cabe:
        meses = m_cabe
    cand = pag.get("login") or pag["nome_informado"]
    login_ok = None
    if not cand:
        linhas.append("• Login: não veio na mensagem → " + ("pediria o login no WhatsApp" if avisar_ativo()
                                                              else "esperaria o cliente chamar e pediria o login"))
    elif not LOGIN_RE.match(cand):
        linhas.append(f"• “{cand}” não parece um login (só letras, números e . _ @ -, 3 a 40) → trataria como sem login")
    elif not painel_api.configurado():
        linhas.append("• ⚠️ API do painel não configurada: não dá para conferir nem renovar.")
    else:
        try:
            info = login_ok = painel_api.consultar(cand)
            linhas.append(f"• Login {cand}: ✅ existe · vence {info.get('vencimento')} · {info.get('telas') or '?'} tela(s)")
            if meses and pag.get("renovou") in ("", None, "nao"):
                linhas.append(f"• Faria: renovar {cand} por {round(meses * 30)} dias"
                              + (f" com {telas} tela(s)" if telas else "") + " pela API (tudo certo para a renovação).")
            if not str(painel_api.config().get("acao_renovar") or "").strip():
                linhas.append("• ⚠️ “Ação de renovar” está vazia na configuração: a renovação falharia.")
        except painel_api.ErroPainel as e:
            linhas.append(f"• Login “{cand}”: ❌ {e}" + (" → trataria como sem login" if e.nao_encontrado else ""))
    if pag.get("renovou") in ("pendente", "?"):
        return "\n".join(linhas)
    if not avisar_ativo():
        linhas.append("• Cliente: 📴 não recebe nada agora; o robô responde quando ele chamar")
    elif not pag["telefone"]:
        linhas.append("• Cliente: ⚠️ o aviso veio sem telefone: não dá para mandar mensagem")
    else:
        v_t = f"R$ {pag['valor']:.2f}".replace(".", ",") if pag.get("valor") else "seu pagamento"
        existe = login_ok is not None
        k = ("pag_aviso_renovado" if existe else "pag_app_renovado") if pag.get("renovou") == "renovado" else "pag_aviso_renovado" if existe else (
            ("pag_nao_ativou_errado" if cand and LOGIN_RE.match(cand) and re.search(r"\d", cand) else "pag_nao_ativou")
            if pag.get("renovou") == "nao" else "pag_pedir_login")
        venc = (login_ok or {}).get("vencimento") if pag.get("renovou") == "renovado" else "(novo vencimento)"
        import oficiais
        linhas.append("• Cliente receberia: “" + Cfg.msg(k, nome=_primeiro_nome(pag["pagador"]), valor=v_t, login=cand, vencimento=venc, app=oficiais.app_texto(), aparelhos="",
                                                         visual="") + "”")
    return "\n".join(linhas)


def _achar_pid(arg):
    """O que você digitou (“881”, “#881”, “mercadopago-881”) → a chave do pagamento guardado."""
    a = str(arg or "").strip().lstrip("#").strip().lower()
    with _lock:
        d = _ler()
    chaves = list(d.get("recebidos", {})) + [k for k in d.get("textos", {}) if k not in d.get("recebidos", {})]
    if a in {k.lower() for k in chaves}:
        return next(k for k in chaves if k.lower() == a)
    fim = [k for k in chaves if k.lower().endswith("-" + a)] if a else []
    return fim[0] if len(fim) == 1 else a


def refazer(arg):
    """“/pagamentos refazer 172685” (texto guardado) ou “/pagamentos refazer <mensagem colada>”: processa DE VERDADE."""
    arg = (arg or "").strip()
    if not ler_mensagem(arg):
        pid = _achar_pid(arg)
        with _lock:
            arg = _ler().get("textos", {}).get(pid, "")
        if not arg:
            return ("Não tenho a mensagem desse pagamento guardada. Mande “/pagamentos refazer” e cole a mensagem "
                    "de pagamento inteira logo abaixo.")
        with _lock:
            rec = _ler().get("recebidos", {}).get(pid, {})
        if rec.get("situacao") == "renovado":
            return f"O #{pid} já foi RENOVADO (até {rec.get('vencimento')}). Não refiz para não renovar duas vezes."
    r = processar(arg, "refazer", forcar=True)
    return "💰 Refeito: " + (r.get("resumo") or r.get("erro") or "processado") + (f" · {r['whatsapp']}" if r.get("whatsapp") else "")


def aguardando():
    with _lock:
        return {c: dict(x) for c, x in _ler().get("aguardando", {}).items() if time.time() - x["ts"] < 2 * 86400}


def recebidos(dias=7):
    with _lock:
        return [dict(x) for x in _ler().get("recebidos", {}).values() if time.time() - x["ts"] < dias * 86400]


def pendentes_texto():
    with _lock:
        rec = [x for x in _ler().get("recebidos", {}).values()
               if x["situacao"] in ("sem_login", "falhou", "conferir") and time.time() - x["ts"] < 7 * 86400]
    if not rec:
        return "Nenhum pagamento sem login ou com falha nos últimos 7 dias. ✅"
    return "⏳ Pagamentos sem login / com falha (7 dias):\n" + "\n".join(
        f"• #{x['id']} · {time.strftime('%d/%m %H:%M', time.localtime(x['ts']))} · R$ {x.get('valor')} · "
        f"{x.get('pagador') or '-'} · +{x.get('telefone')} · {x['situacao']}"
        + (" · 💬 cliente já chamou" if x.get("chat") else "")
        for x in sorted(rec, key=lambda x: x["ts"], reverse=True)) + \
        "\n\nCompletar: /pagamentos login ID LOGIN · Procurar o login nas conversas: /pagamentos varrer"


def _avisar_cliente_recebido(r, msg):
    """Depois de completar um pagamento pelo Telegram: avisa o cliente na conversa em que ele chamou."""
    chat = r.get("chat")
    tel = (r.get("telefone") or "") if avisar_ativo() else ""
    if not msg or not (chat or tel):
        return "cliente não avisado (ele ainda não chamou no WhatsApp)"
    return _avisar_cliente(msg, tel=tel, chat=chat or "")[0]


def completar_login(pid, login):
    """/pagamentos login 172685 90045297 → renova esse login com aquele pagamento (sem login) e avisa o cliente."""
    import painel_api
    pid = _achar_pid(pid)
    with _lock:
        r = dict(_ler().get("recebidos", {}).get(pid) or {})
    if not r:
        return f"Não achei o pagamento #{pid} (veja /pagamentos pendentes)."
    if r["situacao"] == "renovado":
        return f"O #{pid} já foi RENOVADO ({r.get('login')} até {r.get('vencimento')}). Não renovei de novo."
    try:
        info = painel_api.consultar(login)
    except painel_api.ErroPainel as e:
        return f"Login “{login}”: {e}"
    pag = {"id": pid, "telefone": r.get("telefone"), "valor": r.get("valor"), "pagador": r.get("pagador")}
    msg, resumo, ok = liberar(login, pag, info, chat=r.get("chat"), dono=True)
    with _lock:
        d = _ler()
        if r.get("chat"):
            d["pendentes"].pop(r["chat"], None)
            d["recebidos"][pid]["chat"] = r["chat"]
        _salvar(d)
    aviso = _avisar_cliente_recebido(r, msg) if ok else "cliente não avisado (renovação falhou)"
    return f"💰 #{pid} · {login}: {resumo} · {aviso}"


def varrer():
    """Pagamentos SEM login dos últimos 7 dias: procura nas conversas do WhatsApp (pelo telefone) um login que o
    cliente mandou; se acha UM login que existe no painel, renova e avisa o cliente."""
    import painel_api
    import atendimento
    with _lock:
        rec = [x for x in _ler().get("recebidos", {}).values() if x["situacao"] == "sem_login" and time.time() - x["ts"] < 7 * 86400]
    if not rec:
        return "Nenhum pagamento sem login para procurar. ✅"
    e = atendimento._ler_estado()
    por_tel = {}
    for c in atendimento.caixa_lista(400):
        t = _tel(atendimento._numero(e, c["chat"]))
        if t:
            por_tel.setdefault(t, c["chat"])
    linhas_r = []
    for r in sorted(rec, key=lambda x: x["ts"]):
        chat = r.get("chat") or por_tel.get(r["tel"])
        if not chat:
            linhas_r.append(f"• #{r['id']} (+{r.get('telefone')}): o cliente ainda não chamou")
            continue
        texto_cli = " \n ".join(m["x"] for m in atendimento.caixa_conversa(chat)["mensagens"]
                                if m["p"] == "cliente" and m["t"] >= r["ts"] - 3 * 86400)
        validos = []
        for cand in _candidatos_login(texto_cli)[:6]:
            try:
                validos.append((cand, painel_api.consultar(cand)))
            except painel_api.ErroPainel:
                continue
        if len(validos) != 1:
            linhas_r.append(f"• #{r['id']} (+{r.get('telefone')}): " + ("nenhum login válido nas mensagens" if not validos
                            else "mais de um login (" + ", ".join(v[0] for v in validos) + ") — use /pagamentos login"))
            continue
        with _lock:
            d = _ler()
            d["recebidos"][str(r["id"])]["chat"] = chat
            _salvar(d)
        r["chat"] = chat
        linhas_r.append("• " + completar_login(r["id"], validos[0][0]))
    return "🔎 Procurei o login nas conversas:\n" + "\n".join(linhas_r)


def revisar(dias=7, auto=False):
    """🔁 A Juliana volta nos pagamentos que ficaram em aberto (sem login ou com renovação que falhou) e resolve:
    acha o login (do pagamento, o que o cliente mandou na conversa ou o que o robô já sabe), confere no painel e
    - vencimento bem à frente (≥ plano + 10 dias depois do pagamento) → já foi renovado (por você): marca resolvido;
    - vencimento ainda perto → renova com aquele pagamento e avisa o cliente;
    - no meio do caminho → não mexe e põe no resumo para você conferir.
    Devolve o texto do que fez (e registra no resumo)."""
    import painel_api
    import atendimento
    with _lock:
        rec = [dict(x) for x in _ler().get("recebidos", {}).values()
               if x["situacao"] in ("sem_login", "falhou") and time.time() - x["ts"] < dias * 86400]
    if not rec:
        return "🔁 Nada em aberto nos pagamentos dos últimos dias. ✅"
    e = atendimento._ler_estado()
    por_tel = {}
    for c in atendimento.caixa_lista(600):
        tl = _tel(atendimento._numero(e, c["chat"]))
        if tl:
            por_tel.setdefault(tl, c["chat"])
    feitos, conferir, faltam = [], [], []
    for r in sorted(rec, key=lambda x: x["ts"]):
        chat = r.get("chat") or por_tel.get(r["tel"])
        cands = [r.get("login")] if r.get("login") else []
        if chat:
            cands += [e.get("logins", {}).get(chat), (e.get("fichas", {}).get(chat, {}).get("f", {}) or {}).get("login")]
            texto_cli = " \n ".join(m["x"] for m in atendimento.caixa_conversa(chat)["mensagens"]
                                    if m["p"] == "cliente" and m["t"] >= r["ts"] - 3 * 86400)
            cands += _candidatos_login(_sem_midia(texto_cli))[:6]
        validos, vistos = [], set()
        for cand in [c for c in cands if c]:
            if cand.lower() in vistos:
                continue
            vistos.add(cand.lower())
            try:
                validos.append((cand, painel_api.consultar(cand)))
            except painel_api.ErroPainel:
                continue
        rotulo = f"#{r['id']} (+{r.get('telefone') or '?'}, R$ {r.get('valor')})"
        if len(validos) != 1:
            faltam.append(f"{rotulo}: " + ("nenhum login válido (cliente ainda não mandou)" if not validos else
                                            "mais de um login: " + ", ".join(v[0] for v in validos)))
            continue
        login, info = validos[0]
        meses = plano_para_valor(r.get("valor"))[0] or 1
        exp = float(info.get("exp") or 0)
        ja = r["ts"] + (meses * 30 + 10) * 86400
        perto = r["ts"] + (meses * 30 - 5) * 86400
        if exp and exp >= ja:  # bem à frente: já foi renovado (por você ou antes)
            with _lock:
                d = _ler()
                x = d["recebidos"].get(str(r["id"]))
                if x:
                    x.update({"situacao": "renovado", "login": login, "vencimento": info.get("vencimento"),
                              "origem": "já estava renovado (revisão)", "avisado": True, "chat": chat or x.get("chat")})
                d.get("pendentes", {}).pop(chat or "", None)
                _salvar(d)
            if chat:
                atendimento.caso_marcar(chat, "resolvido")
            feitos.append(f"{rotulo} · {login}: já estava renovado até {info.get('vencimento')} → resolvido")
            continue
        if exp and exp >= perto:  # nem claramente renovado, nem claramente vencendo: você confere
            conferir.append(f"{rotulo} · {login} vence {info.get('vencimento')}: pode já ter sido renovado — confira")
            continue
        pag = {"id": r["id"], "telefone": r.get("telefone"), "valor": r.get("valor"), "pagador": r.get("pagador")}
        msg, resumo, ok = liberar(login, pag, info, chat=chat)
        with _lock:
            d = _ler()
            if chat:
                d.get("pendentes", {}).pop(chat, None)
                if str(r["id"]) in d["recebidos"]:
                    d["recebidos"][str(r["id"])]["chat"] = chat
            _salvar(d)
        aviso = _avisar_cliente_recebido(dict(r, chat=chat), msg) if ok else "cliente não avisado"
        if ok and chat:
            atendimento.lembrar_login(chat, login, r.get("telefone"))
            atendimento.caso_marcar(chat, "resolvido")
        (feitos if ok else conferir).append(f"{rotulo} · {login}: {resumo} · {aviso}")
    for x in feitos:
        _relatar("🔁 revisão: " + x, "ok")
    for x in conferir:
        _relatar("🔁 revisão: " + x, "precisa", "rev-" + x.split(" ")[0])
    if not auto:
        for x in faltam:
            _relatar("🔁 revisão: " + x, "info", "rev-" + x.split(" ")[0])
    partes = ["🔁 Revisão dos pagamentos em aberto (últimos %d dias):" % dias]
    if feitos:
        partes.append("✅ Resolvidos agora:\n" + "\n".join("• " + x for x in feitos))
    if conferir:
        partes.append("⚠️ Para você conferir:\n" + "\n".join("• " + x for x in conferir))
    if faltam:
        partes.append("⏳ Ainda sem login:\n" + "\n".join("• " + x for x in faltam))
    return "\n\n".join(partes)


def status_texto(n=10):
    """Últimos pagamentos e o que o Jarvis fez (para /pagamentos no Telegram)."""
    with _lock:
        rec = sorted(_ler().get("recebidos", {}).values(), key=lambda x: x["ts"], reverse=True)[:n]
    if not rec:
        return "Nenhum pagamento processado ainda nesta versão."
    icone = {"renovado": "✅", "sem_login": "⏳", "falhou": "⚠️", "conferir": "❓"}
    return "💰 Últimos pagamentos:\n" + "\n".join(
        f"{icone.get(x['situacao'], '•')} #{x['id']} · {time.strftime('%d/%m %H:%M', time.localtime(x['ts']))} · "
        f"R$ {x.get('valor') or '?'} · {x.get('login') or 'sem login'} · {x['situacao']}"
        + (" (pelo seu sistema)" if x.get("origem") == "sistema" and x["situacao"] == "renovado" else "")
        + (f" até {x['vencimento']}" if x.get("vencimento") and x["situacao"] == "renovado" else "") for x in rec) + \
        f"\nModo: {'📤 avisa o cliente' if avisar_ativo() else '📴 passivo (espera o cliente chamar)'} · planos: " + \
        tabela_txt()


def _registrar(pag, login, situacao, vencimento=None, telas=None):
    """Guarda o resultado do pagamento (para responder o cliente quando ELE chamar, no modo passivo)."""
    with _lock:
        d = _ler()
        r = d.setdefault("recebidos", {})
        antes = r.get(str(pag["id"])) or {}  # não perde de quem é: sem o chat, “já foi feito?” não achava o pagamento da Regina
        r[str(pag["id"])] = {**{k: antes[k] for k in ("chat", "gateway", "data", "status", "lembrete", "fonte") if antes.get(k)},
                             "id": str(pag["id"]), "tel": _tel(pag.get("telefone")), "telefone": pag.get("telefone"),
                             "login": login, "situacao": situacao, "vencimento": vencimento, "telas": telas,
                             "valor": pag.get("valor"), "pagador": pag.get("pagador"), "ts": time.time(),
                             **{k: pag[k] for k in ("gateway", "data", "status") if pag.get(k)}}
        d["recebidos"] = dict(sorted(r.items(), key=lambda kv: kv[1]["ts"])[-1500:])
        _salvar(d)


def _tel_do_chat(chat):
    """Telefone do cliente desta conversa (o WhatsApp às vezes usa um ID interno “@lid”: o robô guarda o número)."""
    try:
        import atendimento
        numero = atendimento._numero(atendimento._ler_estado(), chat)
        if str(chat).endswith("@lid") and numero == chat.split("@")[0]:  # conversa de outro número seu (2, 4, 5)
            import linhas
            for n in linhas.lista():
                numero = linhas.modulos(n)[0]._ler_estado().get("telefones", {}).get(chat) or numero
    except Exception:  # noqa: BLE001
        numero = chat.split("@")[0]
    return _tel(numero) if re.fullmatch(r"\+?\d{10,15}", str(numero or "")) else ""


LOGIN_TELA = re.compile(r"LOGIN_NA_TELA:\s*([^\s|\]]{3,60})", re.I)
ATIVAR = re.compile(r"\b(ativ\w*|renov\w*|liber\w*|desbloque\w*|habilit\w*|reativ\w*)\b", re.I)
_MIDIA = re.compile(r"\[(?:IMAGEM|V[IÍ]DEO|ARQUIVO|PDF)[^\]]*\]", re.I)


def _sem_midia(texto):
    """Tira o que veio de foto/PDF (números de comprovante confundem com login), MAS mantém o login que a leitura
    da imagem achou na tela do aplicativo (LOGIN_NA_TELA) — print da tela do app com o usuário vale como login."""
    texto = texto or ""
    logins = LOGIN_TELA.findall(texto)
    import escrita
    return escrita.corrigir(_MIDIA.sub(" ", texto)) + "".join(f" login {x}" for x in logins)  # (com a digitação corrigida: “já pgauei”)


def _tel_completo(chat):
    """Número completo (com DDI) desta conversa, para o painel (teste)."""
    try:
        import atendimento
        numero = atendimento._numero(atendimento._ler_estado(), chat)
    except Exception:  # noqa: BLE001
        numero = chat.split("@")[0]
    n = re.sub(r"\D", "", str(numero or ""))
    return n if 10 <= len(n) <= 15 else ""


def _candidatos_login(texto):
    # as marcas do sistema (COMPROVANTE_LIDO #id, valores, datas) não são login do cliente
    texto = re.sub(r"COMPROVANTE_LIDO #\w+\s*\([^)]*\)", " ", texto or "")
    # (“30 reais às 15h49”, a resposta certa para “me diz o valor e a hora”, virava o login “15h49” e o cliente ouvia “não encontrei esse login”)
    texto = re.sub(r"\b\d{1,2}/\d{1,2}(?:/\d{2,4})?\b|\d{1,2}:\d{2}(:\d{2})?|R\$\s*[\d.,]+|\b\d{1,2}\s?h(?:s|rs|oras?|\s?\d{2}(?:min)?)?\b|"
                   r"\b\d{1,4}(?:[.,]\d{2})?\s*(?:reais|real|conto|pila)\b|\b\d{1,4},\d{2}\b", " ", texto, flags=re.I)
    apos = re.findall(r"(?:login|usu[aá]rio|user|acesso)\s*(?:[eé]|:|=|-)?\s*([A-Za-z0-9._@-]{3,40})", texto or "", re.I)
    # “o print do login antigo”, “login que você pediu”: “antigo” e “que” não são logins
    out = [t for t in apos if t.lower() not in ("meu", "minha", "o", "é", "e", "do", "de", "da", "no", "na", "antigo", "antiga", "novo",
                                                "nova", "velho", "velha", "certo", "errado", "atual", "que", "esse", "este", "dele", "dela",
                                                "aqui", "ontem", "hoje", "para", "pra", "com", "sem", "por", "não", "nao", "mas", "ainda")]
    out += [t for t in re.findall(r"[A-Za-z0-9._@-]{3,40}", texto or "")
            if (any(c.isdigit() for c in t) and not re.fullmatch(r"\d{10,13}", t)) or len((texto or "").split()) == 1]
    # “o login: 8108473.” — o ponto final NÃO faz parte do login (antes procurava “8108473.” e não achava)
    out = [t.strip(".-_@") for t in out]
    vistos, uniq = set(), []
    for t in out:
        if len(t) >= 3 and t.lower() not in vistos and LOGIN_RE.match(t):
            vistos.add(t.lower())
            uniq.append(t)
    return uniq[:4]


_SIM = re.compile(r"^\W*(sim|isso|issp|isso mesmo|é|eh|é esse|e esse|é isso|esse mesmo|esse msm|é ele|correto|certo|exato|confirmo|confirmado|"
                  r"ok|s|uhum|aham|positivo|pode ser|pode passar)\b[^?]{0,40}$", re.I)
_NAO = re.compile(r"^\W*(n[aã]o|nn|nao e|negativo|errado|esse n[aã]o)\b", re.I)


def _antigo_guardado(chat, novo):
    """📲 O login ANTIGO que já temos deste cliente, com dias: (os que ELE mandou nesta conversa nos últimos 60 dias, os que só
    aparecem nos pagamentos dele). “Já mandei ontem!” quase sempre é verdade: antes só olhávamos as últimas mensagens."""
    import linhas
    tel, citados, registros = _tel_do_chat(chat), [], []
    for n in linhas.lista():
        mod = linhas.modulos(n)[0]
        try:
            for x in reversed(mod.caixa_falas(chat)):
                citados += _candidatos_login(_sem_midia(x))
            registros.append((mod._ler_estado().get("logins") or {}).get(chat) or "")
        except Exception as x:  # noqa: BLE001
            print("pagamentos: login antigo guardado:", type(x).__name__, flush=True)
    with _lock:
        d = _ler()
    for r in sorted(d.get("recebidos", {}).values(), key=lambda r: -r.get("ts", 0)):
        if r.get("situacao") == "renovado" and ((tel and r.get("tel") == tel) or r.get("chat") == chat):
            registros.append(r.get("login") or "")
    for c in d.get("comprovantes", {}).values():
        if (tel and c.get("tel") == tel) or c.get("chat") == chat:
            registros.append(c.get("login") or "")
    usados = {x.lower() for x in (d.get("transferidos") or {})} | {str(novo).lower()}

    def com_dias(ls):
        ok, vistos = [], set()
        for lg in ls:
            if not lg or lg.lower() in vistos | usados or len(vistos) > 14:
                continue
            vistos.add(lg.lower())
            try:
                if float(_consultar_cache(lg).get("exp") or 0) > time.time() + 86400:
                    ok.append(lg)
            except Exception:  # noqa: BLE001 — não existe no painel
                pass
        return ok
    cit = com_dias(citados)
    return cit, [x for x in com_dias(registros) if x.lower() not in {c.lower() for c in cit}]


def _conduzir_troca(chat, texto, ag):
    """📲 Pedi o login antigo e a mensagem de agora não trouxe login nem fala de pagar: a IA conduz sabendo o que falta (nunca cobra,
    nunca diz que já está ativo). Na 2ª vez que ele diz que não tem/já mandou, o Paulo entra."""
    novo = ag.get("login") or "novo"
    if NAO_SEI.search(texto) or JA_MANDEI.search(texto) or re.search(
            r"n[aã]o (tenho|achei|acho|encontr|lembr|consig)|perdi|apaguei|desinstalei|exclu[ií]|j[aá] (tinha )?mand", texto, re.I):
        vezes = int(ag.get("sem_antigo") or 0) + 1
        with _lock:
            d = _ler()
            if chat in d.get("aguardando", {}):
                d["aguardando"][chat]["sem_antigo"] = vezes
                _salvar(d)
        if vezes == 2:
            try:
                import auditor
                auditor.sinal(_linha_do_chat(chat), chat, f"📲 troca de app: o login novo é {novo}; o cliente não acha o login antigo (ou diz "
                              "que já mandou). Precisa achar o cadastro dele e passar os dias que faltam", "nao_resolvido", login=str(novo))
            except Exception as x:  # noqa: BLE001
                print("pagamentos: troca sem login antigo:", type(x).__name__, flush=True)
        if vezes >= 2:
            _fato(chat, f"TROCA DE APP: o login novo {novo} já está anotado. O cliente não acha o login antigo: NÃO peça de novo. Peça "
                        "desculpa pela repetição e diga que o Paulo, da equipe, vai localizar o cadastro dele e passar os dias que "
                        "faltam (se VOCÊ é o Paulo: diga que você vai localizar e escreva numa linha sozinha [[DONO: qual era o login "
                        f"antigo deste cliente? O novo é {novo}]]). Não cobre, não peça comprovante e não diga que já está ativo.")
            return
    _fato(chat, f"TROCA DE APP em andamento: o login novo {novo} está certo e anotado, mas ainda SEM os dias (não diga que está ativo). "
                "Falta SÓ o login do app ANTIGO, para passar os dias que ele ainda tem. O cliente NÃO precisa pagar: não fale de "
                "pagamento, link nem comprovante. Se ele está procurando, espere com paciência; se tem dificuldade, explique onde "
                "ver (tela de conta/perfil do app antigo, um print, ou uma conversa antiga).")


def fala_da_trava(chat, sou_paulo=False):
    """🛑 A IA ia dizer que está ativo no meio de uma troca de app: o que dizer no lugar (e não “vou conferir a renovação”)."""
    if not _pedi_antigo(chat):
        return ""
    with _lock:
        ag = _ler().get("aguardando", {}).get(chat) or {}
    if int(ag.get("sem_antigo") or 0) >= 2:
        return (f"Desculpa a repetição 🙏 O seu login novo *{ag.get('login')}* já está anotado. "
                + ("Vou localizar" if sou_paulo else "O Paulo, da nossa equipe, vai localizar")
                + " o seu cadastro antigo e passar os dias que faltam. Você não precisa pagar nada.")
    return (f"Desculpa a confusão 🙏 O seu login novo *{ag.get('login')}* já está anotado aqui. Para eu passar os dias que você ainda tem, "
            "sem cobrar nada, falta só o *login do aplicativo antigo* (ou um print da tela dele). Se não achar, me avisa que eu resolvo "
            "de outro jeito.")


class _NaTv:
    """O cliente fala do APARELHO (TV, Fire Stick…). “Uso o Canais do Brasil TV” é nome de app: sem esta conta, quem pagou ouvia “baixe outro”."""
    rx = re.compile(r"\btv\b|televis|smart|fire ?stick|tv ?box|roku|n[aã]o (tem|acho|encontro|aparece|vejo)[^.]*perfil|"
                    r"outro (app|aplicativo)|n[aã]o tem (essa|esta) op", re.I)

    def search(self, texto):
        import app_certo
        return self.rx.search(app_certo.sem_nomes(texto or ""))


TV = _NaTv()


NAO_SEI = re.compile(r"n[aã]o (sei|lembro|me lembro|acho|encontr\w*|consigo (achar|encontrar|ver|lembrar)|tenho|sei qual)[^.?!]{0,40}"
                     r"(login|usu[aá]rio|senha|acesso|dados)|esqueci[^.?!]{0,30}(login|usu[aá]rio|senha)|"
                     r"qual (é |e )?(o )?(meu|o meu) (login|usu[aá]rio)|perdi[^.?!]{0,25}(login|senha|usu[aá]rio)|"
                     r"(login|usu[aá]rio)[^.?!]{0,25}n[aã]o (sei|lembro|acho|encontro|aparece)", re.I)
UNITV = re.compile(r"\buni ?tv\b", re.I)


PAGOU = re.compile(r"pagu|j[aá] pag|pago\b|pagamento|comprovante|pix|transferi|renov|liber|caiu", re.I)


def _sa(t):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKD", str(t or "")).encode("ascii", "ignore").decode().lower())


def _nome_bate(pagador, texto):
    """O nome de quem pagou aparece no texto (comprovante lido pela IA, nome do contato…)? Pelo menos 2 nomes."""
    partes = [w for w in re.findall(r"[a-z]{3,}", _sa(re.sub(r"\(.*?\)", "", pagador or ""))) if w not in ("dos", "das", "de")]
    if len(partes) < 2:
        return False
    t = _sa(texto)
    return sum(1 for w in partes if re.search(rf"\b{w}\b", t)) >= 2


def _nomes(n):
    return [w for w in re.findall(r"[a-z]{3,}", _sa(re.sub(r"\(.*?\)", "", n or ""))) if w not in ("dos", "das", "de")]


def _mesmo_pix(a, b, minutos=25):
    """O comprovante de um e o aviso do outro são o MESMO PIX, quando só o NOME de quem pagou liga os dois? Primeiro nome igual, um nome
    dentro do outro e a mesma hora. (Dois clientes “Maria … Silva” que pagaram R$ 25 no mesmo dia viravam um só: o segundo ouvia que o
    login do PRIMEIRO estava renovado e ficava sem acesso.)"""
    import aviso_pagamento
    na, nb = sorted((_nomes(a.get("pagador")), _nomes(b.get("pagador"))), key=len)
    if len(na) < 2 or na[0] != nb[0] or not set(na) <= set(nb):
        return False
    ha, hb = aviso_pagamento.quando(a.get("data")), aviso_pagamento.quando(b.get("data"))
    if ha and hb:
        return abs(ha - hb) <= minutos * 60
    return len(na) >= 3 or na == nb


def _tel_de_outra_conversa(tel, chat):
    """Este telefone é de OUTRO cliente que também conversa com a gente? (o pagamento dele não é deste aqui)"""
    if not tel or tel == _tel_do_chat(chat):
        return False
    try:
        import linhas
        for n in linhas.lista():
            e = linhas.modulos(n)[0]._ler_estado()
            for c in set(e.get("nomes", {})) | set(e.get("telefones", {})):
                if c != chat and _tel(e.get("telefones", {}).get(c) or c.split("@")[0]) == tel:
                    return True
    except Exception as x:  # noqa: BLE001
        print("pagamentos: de quem é o telefone:", type(x).__name__, flush=True)
    return False


def _existe(login):
    """Este login existe no painel? (na dúvida, com o painel fora do ar, sim)"""
    import painel_api
    try:
        return bool(_consultar_cache(login))
    except painel_api.ErroPainel as e:
        return not e.nao_encontrado
    except Exception:  # noqa: BLE001
        return True


def _achar_pagamento(chat, texto):
    """Qual pagamento é deste cliente? 1) mesmo telefone; 2) login citado; 3) pagamento SEM login cujo pagador
    aparece no texto/comprovante ou no nome do contato; 4) único pagamento sem login das últimas 3 h com o mesmo valor
    citado. (Muita gente paga com o celular de outra pessoa ou como anônimo.)"""
    tel = _tel_do_chat(chat)
    palavras = {w.lower() for w in re.findall(r"[A-Za-z0-9._@-]{3,40}", texto)}
    with _lock:
        rec = [x for x in _ler().get("recebidos", {}).values() if time.time() - x["ts"] < 7 * 86400]
    achado = sorted([x for x in rec if (tel and x["tel"] == tel) or (x.get("login") and x["login"].lower() in palavras)],
                    key=lambda x: (x["situacao"] == "sem_login", x["ts"]), reverse=True)
    if achado:
        return achado[0]
    livres = [x for x in rec if x["situacao"] == "sem_login" and not x.get("chat") and time.time() - x["ts"] < 3 * 86400]
    try:
        import atendimento
        contato = atendimento._ler_estado().get("nomes", {}).get(chat, "")
    except Exception:  # noqa: BLE001
        contato = ""
    livres = [x for x in livres if not _tel_de_outra_conversa(x.get("tel"), chat)]
    c = _ler_comprovante(texto)
    if c:  # o comprovante DIZ de quem é e a que horas foi: só serve o aviso do mesmo PIX. (Todo mundo paga R$ 25: pelo valor sozinho, quem mandou
        # um comprovante de 2024 ficava com o pagamento de OUTRO cliente que ainda não tinha chamado.)
        mesmos = [x for x in livres if x.get("valor") == c.get("valor") and _mesmo_pix(c, x)]
        return mesmos[0] if len(mesmos) == 1 else None
    dito = _sem_midia(texto)
    nc = _nomes(contato)
    por_nome = [x for x in livres if _nome_bate(x.get("pagador"), dito) or (len(nc) >= 2 and _nomes(x.get("pagador"))[:1] == nc[:1] and set(nc) <= set(_nomes(x.get("pagador"))))]
    if len(por_nome) == 1:
        return por_nome[0]
    texto = dito
    valores = {round(float(v.replace(",", ".")), 2) for v in re.findall(r"(?<![\d.,])(\d{2,3}(?:[.,]\d{2})?)(?![\d.,])", texto)}
    por_valor = [x for x in livres if x.get("valor") in valores and time.time() - x["ts"] < 3 * 3600]
    horas = [int(h) * 60 + int(m or 0) for h, m in re.findall(r"\b([01]?\d|2[0-3])\s*(?:h|:|horas?)\s*([0-5]\d)?\b", texto)]

    def na_hora(x):  # valor igual não basta (é o mesmo plano de quase todos): a hora que ele disse tem de bater com a do pagamento
        import aviso_pagamento
        lt = time.localtime(aviso_pagamento.quando(x.get("data")) or x["ts"])
        return any(abs(lt.tm_hour * 60 + lt.tm_min - h) <= 30 for h in horas)
    por_valor = [x for x in por_valor if na_hora(x)]
    return por_valor[0] if len(por_valor) == 1 and PAGOU.search(texto) else None


COMP_RE = re.compile(r"COMPROVANTE\s*\|(.+)", re.I)


def _ler_comprovante(texto):
    """O comprovante que o SISTEMA leu da imagem/PDF (marca “COMPROVANTE_LIDO #código”, guardada pelo
    comprovante_leitor). Uma linha digitada pelo cliente nunca vale. Devolve dict ou None."""
    import comprovante_leitor
    ms = comprovante_leitor.MARCA.findall(texto or "")
    lido = None
    for lid in reversed(ms):
        lido = comprovante_leitor.obter(lid)
        if lido and lido.get("tipo") == "comprovante_bancario":
            break
        lido = None
    if not lido:
        return None
    c = {"valor": lido.get("valor"), "data": lido.get("data") or "", "pagador": lido.get("pagador") or "",
         "recebedor": lido.get("recebedor") or "", "chave": lido.get("chave") or "", "id": lido.get("id") or "",
         "conferido": bool(lido.get("conferido")), "motivo_conf": lido.get("motivo_conf") or "", "leitura": ms[-1],
         "lido_t": lido.get("t")}
    md = re.search(r"(\d{1,2})/(\d{1,2})/(\d{2,4})", c.get("data", ""))
    c["ts"] = None
    if md:
        d_, m_, a_ = int(md.group(1)), int(md.group(2)), int(md.group(3))
        a_ = a_ + 2000 if a_ < 100 else a_
        try:
            c["ts"] = time.mktime((a_, m_, d_, 12, 0, 0, 0, 0, -1))
        except (OverflowError, ValueError):
            c["ts"] = None
    return c


def _recebedor_ok(c):
    """O comprovante foi pago para você? (painel: “Recebedor do PIX” = nomes/chaves separados por vírgula).
    Sem nada configurado: aceita, mas o resumo avisa."""
    import painel_api
    lista = [x.strip() for x in str(painel_api.config().get("recebedor_pix", "")).split(",") if x.strip()]
    if not lista:
        return None
    alvo = _sa(f"{c.get('recebedor', '')} {c.get('chave', '')}")
    alvo_d = re.sub(r"\D", "", alvo)
    for item in lista:
        it = _sa(item)
        dig = re.sub(r"\D", "", it)
        if (len(dig) >= 8 and dig in alvo_d) or (it and re.search(rf"\b{re.escape(it)}\b", alvo)):
            return True
        if not dig and _nome_bate(item, alvo):
            return True
    return False


def _impressao(c):
    import hashlib
    base = c.get("id") or f"{c.get('valor')}|{c.get('data')}|{_sa(c.get('pagador'))}"
    return hashlib.sha1(_sa(base).replace(" ", "").encode()).hexdigest()[:16]


def _ainda_cobre(c):
    """O pagamento deste comprovante ainda está dentro do prazo que ele comprou (ex.: pagou há 4 dias um plano de 30)?
    Então NÃO é “comprovante antigo”: é um pagamento que talvez ninguém atendeu."""
    if not c or not c.get("ts"):
        return False
    dias = _dias_plano(c.get("valor")) or 0
    return c["ts"] + dias * 86400 > time.time()


ATRASO_MAX = 10  # dias: até aqui, pagamento conferido que o PAINEL prova que não foi aplicado é renovado sozinho


def _nao_atendido(chat, login, info, c):
    """Pagou há mais de 3 dias (até 10) e ninguém liberou? Prova: comprovante conferido e nunca usado; o vencimento do login
    no painel é de antes (ou de logo depois) do pagamento, ou seja, ele não foi aplicado; e o sistema não renovou nada
    para este cliente desde então. (Quem esperava há 4 dias ouvia “esse comprovante é antigo, pague de novo”.)"""
    if not (c and c.get("conferido") is True and c.get("ts") and login and info):
        return False
    idade = time.time() - c["ts"]
    if not 3 * 86400 <= idade <= ATRASO_MAX * 86400 or not _ainda_cobre(c):
        return False
    if float(info.get("exp") or 0) > c["ts"] + 3 * 86400:
        return False
    tel = _tel_do_chat(chat)
    with _lock:
        d = _ler()
    if _impressao(c) in d.get("comprovantes", {}):
        return False
    for r in list(d.get("recebidos", {}).values()) + list(d.get("comprovantes", {}).values()):
        if r.get("ts", 0) >= c["ts"] - 3600 and r.get("situacao") not in ("sem_login", "falhou") and (
                str(r.get("login") or "").lower() == login.lower() or r.get("chat") == chat or (tel and r.get("tel") == tel)):
            return False
    try:  # renovação feita por você, transferência de dias, correção…
        return not any(t >= c["ts"] - 3600 for _lg, t, _v in renovacoes_reais(chat, idade / 3600 + 2))
    except Exception:  # noqa: BLE001 — sem certeza, quem decide é você
        return False


def _validar_comprovante(c, max_dias=3):
    """Devolve (ok, motivo). Regras fixas: valor de um plano, data de até 3 dias (10 quando o painel prova que o pagamento
    não foi atendido: _nao_atendido), recebedor certo e nunca usado."""
    import painel_api
    if str(painel_api.config().get("comprovante_renovar", "sim")).lower() not in ("sim", "1", "true", "on"):
        return False, "renovar por comprovante está desligado no painel"
    if c.get("conferido") is not True:  # 🧾 leitura não confirmada (duas leituras / ID PIX): nunca renova sozinho
        return False, f"leitura do comprovante não confirmada ({c.get('motivo_conf') or 'leitura antiga'})"
    if not c.get("valor") or not plano_para_valor(c["valor"])[0]:
        return False, f"valor {c.get('valor') or 'ilegível'} é menor que o plano mais barato"
    if not c.get("ts"):
        return False, "data ilegível no comprovante"
    if c["ts"] < time.time() - max_dias * 86400 or c["ts"] > time.time() + 86400:
        return False, f"comprovante de {c.get('data')} (só aceito dos últimos 3 dias)"
    rec = _recebedor_ok(c)
    so_meu = str(painel_api.config().get("so_meu_pix") or "nao").lower() in ("sim", "1", "true", "on")
    if rec is False and so_meu:
        return False, f"o recebedor ({c.get('recebedor') or c.get('chave') or '?'}) não é você"
    with _lock:
        usados = _ler().get("comprovantes", {})
    if _impressao(c) in usados:
        return False, "este comprovante já foi usado em outra renovação"
    return True, ("" if rec else "pago a outro recebedor (outro revendedor)" if rec is False else "")


def _renovar_por_comprovante(chat, login, info, c, texto):
    """Renova com base no comprovante. Fica marcado “a conciliar”: quando o FastFlow avisar o pagamento, não renova
    de novo; se ele não aparecer em 24 h, o resumo pede para você conferir."""
    ja = _pago_e_ja_renovado(chat, login, info, c, texto)
    if ja is not None:
        return ja
    import app_certo
    if app_certo.errado(login):  # 📲 login do app que não funciona: o comprovante fica guardado, esperando o login do oficial
        _guardar_aguardando(chat, None, texto, c)
        return _texto("app_errado_pago", None, "", visual=app_certo.visual())
    _anotar_exp(login, info)  # vencimento de ANTES da renovação (a trava da verdade confere a subida depois)
    imp = _impressao(c)
    pag = {"id": "comp-" + imp[:8], "telefone": re.sub(r"\D", "", _tel_do_chat(chat)) or "", "valor": c["valor"],
           "pagador": c.get("pagador") or ""}
    msg, resumo, ok = liberar(login, pag, info, chat=chat)
    with _lock:
        d = _ler()
        if ok:
            d.setdefault("comprovantes", {})[imp] = {"login": login, "chat": chat, "valor": c["valor"], "tel": _tel_do_chat(chat),
                                                     "pagador": c.get("pagador"), "data": c.get("data"), "id": c.get("id"),
                                                     "ts": time.time(), "conciliado": None,
                                                     "conferido": c.get("conferido"), "motivo_conf": c.get("motivo_conf"),
                                                     "leitura": c.get("leitura"), "recebedor": c.get("recebedor"),
                                                     "meu_pix": _recebedor_ok(c),
                                                     "meses": (plano_para_valor(c["valor"])[0])}
            r = d.get("recebidos", {}).get(pag["id"])
            if r:
                r.update({"chat": chat, "origem": "comprovante", "avisado": True})
        d.get("aguardando", {}).pop(chat, None)
        _salvar(d)
    import atendimento
    atendimento.lembrar_login(chat, login)
    _relatar(f"🧾 renovei {login} pelo COMPROVANTE (R$ {c['valor']:g}, {c.get('data')}, pagador {c.get('pagador') or '?'}"
             f", id {c.get('id') or '?'}) · {resumo}. Aguardando o aviso desse pagamento no Telegram para conciliar.",
             "ok" if ok else "precisa")
    return msg + _dica_app(chat, login) if ok and msg and "passo os seus dias" not in msg else msg


ONDE_LOGIN = re.compile(r"\bonde (?:eu |que )?(?:vejo|acho|fica|encontro|est[aá]|t[aá]|aparece)\b|n[aã]o (?:acho|achei|aparece|tem|estou achando|t[oô] achando)\b[^.?!\n]{0,25}(?:login|usu[aá]rio|n[uú]mero|isso)?\W*$", re.I)


def _login_inexistente(chat, texto):
    """O login que ele ESCREVEU agora (como login) e que o painel diz que não existe, ou "" (existe, painel fora do ar, ou o número é outra coisa)."""
    import painel_api
    t = _sem_midia(texto or "")
    cands = [x for x in _candidatos_login(t) if re.search(r"\d{3}", x) and len(x) >= 5]
    if not cands or not painel_api.configurado():
        return ""
    if len(re.sub(r"\bLOGIN_NA_TELA\b", "", t).split()) > 5 and not re.search(r"\b(?:login|usu[aá]rio|user|acesso|renov\w*|ativ\w*|liber\w*)\b", t, re.I):
        return ""
    ruim = ""
    for x in cands:
        try:
            _consultar_cache(x)
            return ""
        except painel_api.ErroPainel as e:
            if not e.nao_encontrado:
                return ""
            ruim = ruim or x
        except Exception:  # noqa: BLE001
            return ""
    return ruim


def _nao_achei(chat, chave, nome=""):
    """O login não existe: confere o número ou, melhor, baixa o app oficial e manda o login de lá (o dono, 29/12/2026). Quem já usa o oficial manda uma foto da tela.
    "" = já foi dito duas vezes (quem continua é a IA, sabendo disso)."""
    import app_certo
    import atendimento
    ditos = [str(m.get("x", "")) for m in atendimento._historico(chat)[-14:] if m.get("p") == "bot" and m.get("t", 0) > time.time() - 86400
             and re.search(r"n[aã]o encontrei (?:o|esse|este) login|tamb[eé]m n[aã]o apareceu aqui", str(m.get("x", "")), re.I)]
    if len(ditos) >= 2:
        return ""
    if app_certo.ja_no_oficial(chat):
        return "" if ditos else _texto("login_nao_encontrado_oficial", None, nome)
    msg = _texto("login_nao_encontrado_de_novo" if ditos else chave, None, nome)
    import oficiais
    app = oficiais.ler().get("app") or ""
    if app and app.lower() not in msg.lower():  # (o texto foi mudado no painel e não fala do app oficial)
        msg += f"\n\nSe o número estiver certo, baixe o {oficiais.app_texto()} na Play Store (só Android), abra e me manda o *login* que aparece nele, que eu ativo por lá."
    return msg


def _login_conhecido(chat, texto, evitar=None):
    """Login válido: o que veio nesta mensagem, o que o cliente mandou antes (aguardando) ou o que o robô já sabe.
    `evitar`: o login que o cliente diz que NÃO é o dele (fica por último)."""
    import painel_api
    cands = _candidatos_login(_sem_midia(texto))[:4]
    if evitar:
        cands = [x for x in cands if x.lower() != evitar.lower()] + [x for x in cands if x.lower() == evitar.lower()]
    with _lock:
        ag = _ler().get("aguardando", {}).get(chat) or {}
    try:
        import atendimento
        sabido = atendimento._ler_estado().get("logins", {}).get(chat)
    except Exception:  # noqa: BLE001
        sabido = None
    for cand in cands + [x for x in (ag.get("login"), sabido) if x]:
        try:
            return cand, painel_api.consultar(cand)
        except painel_api.ErroPainel:
            continue
    return None, None


def _login_novo_explicito(chat, texto):
    """O cliente mandou, nesta mensagem, um login DIFERENTE do que foi renovado para ele nas últimas 48 h?"""
    cands = _candidatos_login(_sem_midia(texto))
    if not cands:
        return False
    rec = _renovacao_recente(chat)
    return bool(rec) and any(x.lower() != rec["login"].lower() for x in cands)


def _sem_pagamento(chat, texto):
    """Cliente diz que pagou (ou mandou comprovante/login) e o pagamento não está no Telegram:
    - comprovante válido + login → renova na hora (e concilia quando o FastFlow avisar);
    - só o login → pede o comprovante (e renova sozinho se o pagamento chegar antes);
    - só o comprovante → pede o login;
    - comprovante que não passa nas regras → avisa que vai conferir e entra no resumo como “precisa de você”."""
    c = _ler_comprovante(texto)
    with _lock:
        ag = dict(_ler().get("aguardando", {}).get(chat) or {})
    if not c and not ag.get("comprovante") and _pedi_antigo(chat) and not _candidatos_login(_sem_midia(texto)) and not re.search(
            r"pag(o|ar|uei|amento|a)\b|\bpix\b|comprovante|renov|\blink\b", _sem_midia(texto), re.I):
        _conduzir_troca(chat, _sem_midia(texto), ag)
        return None
    if not c and NAO_PAGOU.search(_sem_midia(texto)) and not JA_PAGOU.search(_sem_midia(texto)):
        return None  # ainda não pagou / quer o link: é com a Juliana (link oficial), nunca “mande o comprovante”
    sm_l = _sem_midia(texto)
    if not c and ag.get("comprovante") and not ag.get("conferindo") and not ag.get("unitv") and (NAO_SEI.search(sm_l) or ONDE_LOGIN.search(sm_l)) and not _candidatos_login(sm_l):
        import app_certo
        if not _login_conhecido(chat, texto)[0] and not app_certo.ja_no_oficial(chat):  # pagou e não acha o login no app dele: o oficial mostra na tela
            with _lock:
                d = _ler()
                d["aguardando"][chat]["unitv"] = time.time()
                _salvar(d)
            return _texto("pag_unitv", None, "")
    sinal_novo = bool(PAGOU.search(_sem_midia(texto)) or ATIVAR.search(_sem_midia(texto)) or c or _candidatos_login(_sem_midia(texto))
                      or (TROCA.search(_sem_midia(texto)) and _renovacao_recente(chat)) or _login_novo_explicito(chat, texto))
    if not sinal_novo:
        # só “ok / tô aguardando / e aí?”: nada de pagamento NESTA mensagem → a Juliana responde (com o dossiê), sem
        # mensagem pronta (era isso que mandava “me manda o comprovante” para quem já tinha mandado 3 vezes)
        return None
    if not c and not ag.get("comprovante"):
        c = _comprovante_da_conversa(chat)  # mandou o comprovante antes (em outra mensagem): vale, não pede de novo
    rec_t = _renovacao_recente(chat) if TROCA.search(_sem_midia(texto)) else None
    login, info = _login_conhecido(chat, texto, evitar=(rec_t or {}).get("login"))
    if not c and not login and ag.get("comprovante") and ag.get("conferindo"):
        import app_certo
        import atendimento
        ruim_l = _login_inexistente(chat, texto)
        if ruim_l and not app_certo.ja_no_oficial(chat) and not any(re.search(r"n[aã]o encontrei o login", str(m.get("x", "")), re.I) for m in atendimento._historico(chat)[-12:] if m.get("p") == "bot"):
            return "O seu comprovante já está comigo e com o responsável para a conferência final ✅\n\n" + _texto("login_nao_encontrado_enquanto", None, "", login=ruim_l)
    if not c and ag.get("comprovante") and ag.get("conferindo"):  # 🧾 já está com o responsável: NUNCA pedir de novo
        return _comprovante_em_conferencia(chat, login, ag)
    if not c and ag.get("comprovante") and login:  # o comprovante veio antes, agora o login
        c = ag["comprovante"]
    if login:  # 🔁 “o login renovado não é o meu, o certo é este” (com ou sem o mesmo comprovante de novo)
        corr = _corrigir_login(chat, login, info, texto, c)
        if corr:
            return corr
    sm = _sem_midia(texto)
    if not c and login and _ativo(info) and _fase_estorno(chat):
        # quer o dinheiro de volta e o acesso FUNCIONA: não é pagamento que faltou liberar (ouvia “me manda o comprovante”)
        _fato(chat, f"O login {login} está ATIVO até {info.get('vencimento')}: não falta liberar nada. O cliente quer o dinheiro de volta "
                    "por outro motivo: não peça comprovante, não mande link e não fale em renovação; trate do pedido dele.")
        import atendimento
        atendimento.lembrar_login(chat, login)
        return None
    migrando = bool(login) and _migrando_app(chat, texto=texto)
    com_dias = bool(info) and float(info.get("exp") or 0) > time.time() + 86400
    if not c and login and migrando and not ag.get("comprovante") and not JA_PAGOU.search(sm):
        msg_t, motivo_t = transferir_se_der(chat, texto)
        if msg_t:
            return msg_t
        print(f"pagamentos: troca de app ({login}): {motivo_t}", flush=True)
    if not c and login and (_ativo(info) or (migrando and com_dias and not _veio_do_app_novo(chat, login, texto))) \
            and not ag.get("comprovante") and (
            not PAGOU_FORTE.search(sm) or ((EM_DIA.search(sm) or TECNICO.search(sm)) and not PEDE_RENOVAR.search(sm))):
        # acesso ATIVO de verdade (5+ dias) e o cliente não falou em pagamento — ou falou “meu pagamento tá em dia, mas a
        # lista não carrega”: é técnico (instabilidade, app, aparelho). No laboratório, “pagamento” nessa frase fazia
        # a mensagem pronta dizer “o pagamento não caiu, me manda o comprovante” para quem tinha 20 dias de acesso.
        with _lock:
            d = _ler()
            d.get("aguardando", {}).pop(chat, None)
            _salvar(d)
        if _migrando_app(chat, texto=texto):
            import oficiais
            of = oficiais.ler()
            _fato(chat, f"ACESSO ATIVO: o login {login} está ativo até {info.get('vencimento')}, mas o app ANTIGO parou. "
                        f"NÃO é pagamento (não cobre nem peça comprovante): oriente instalar o {of['app'] or 'app oficial'}"
                        + (f" (desenvolvedor {of['desenvolvedor']})" if of.get("desenvolvedor") else "")
                        + " e pedir o print (ou o número) do login que aparece no app NOVO. Quando ele mandar, o sistema "
                          "passa os dias que faltam para o login novo, sem cobrar. Não pergunte o que ele já respondeu.")
        else:
            _fato(chat, f"ACESSO ATIVO: o login {login} está ativo até {info.get('vencimento')}. NÃO é problema de "
                        "pagamento: não peça comprovante nem mande link de pagamento. É técnico: oriente fechar e abrir o "
                        "app, atualizar/recarregar a lista, reiniciar roteador e aparelho (siga o AVISO DO MOMENTO e os "
                        "materiais, se houver). O app dele não abre ou não funciona para ele? Não tente consertar: escreva [[TROCAR_APP]] numa linha sozinha (o sistema "
                        "manda baixar o app oficial e passa os dias).")
        import atendimento
        atendimento.lembrar_login(chat, login)
        return None
    if c and c.get("ts") and c["ts"] < time.time() - 3 * 86400 and (c.get("conferido") or ag.get("antigos")):  # 🧾 comprovante antigo
        # (leitura incerta só conta se ele JÁ tinha mandado um antigo confirmado: é o mesmo, de novo)
        # (só com a data CONFIRMADA: leitura incerta inventava “15/10/2024” e o cliente ouvia que o PIX de hoje era velho)
        if _ainda_cobre(c) and c["ts"] > time.time() - ATRASO_MAX * 86400:
            if not login:  # pagou há alguns dias e ninguém atendeu: falta só o login (nunca “pague de novo”)
                _guardar_aguardando(chat, None, texto, c)
                return "Desculpa pela demora 🙏 " + _texto("pag_comprovante_app_novo" if _migrando_app(chat) else
                                                          "pag_comprovante_pedir_login", None, "")
            if _nao_atendido(chat, login, info, c):
                ok_n, motivo_n = _validar_comprovante(c, ATRASO_MAX)
                if ok_n:
                    msg = _renovar_por_comprovante(chat, login, info, c, texto)
                    if msg:
                        _relatar(f"⏱️ {login}: o cliente pagou em {c.get('data')} e ninguém tinha liberado (o painel mostra que venceu "
                                 f"em {info.get('vencimento')}). Renovei agora, com o comprovante conferido.", "info", f"atraso-{chat}")
                        return "Desculpa pela demora 🙏 " + msg
                print(f"pagamentos: pagamento atrasado de {login} não renovado sozinho: {motivo_n}", flush=True)
        antigo = _comprovante_antigo(chat, login, info, c, texto)
        if antigo is not None:
            return antigo or None
    if c:
        ok, motivo = _validar_comprovante(c)
        if not ok and "já foi usado" in motivo:  # o mesmo comprovante de novo: diz o que já foi feito com ele
            with _lock:
                usado = _ler().get("comprovantes", {}).get(_impressao(c)) or {}
            if usado.get("estornado"):
                _fato(chat, f"O PAGAMENTO deste comprovante ({c.get('data')}) JÁ FOI DEVOLVIDO ao cliente (estorno feito): não vale para "
                            "renovar. Para voltar, é preciso um pagamento novo." + _link_pagamento_txt())
                return ""
            if usado.get("chat") == chat or (usado.get("tel") and usado.get("tel") == _tel_do_chat(chat)):
                feito = (usado.get("corrigido") or {}).get("para") or usado.get("login")
                v_atual = ""
                try:
                    import painel_api
                    if feito and feito != "(acesso novo)":
                        v_atual = painel_api.consultar(feito).get("vencimento") or ""
                except Exception:  # noqa: BLE001
                    pass
                _fato(chat, f"ESTE COMPROVANTE JÁ FOI USADO nesta conversa: renovou o login {feito}"
                            + (f" (vence {v_atual})" if v_atual else "") + ". Diga isso ao cliente com clareza. Se ele disser "
                            "que esse login não é o dele, peça SÓ o login certo (não peça comprovante).")
                return ""
        if not ok and ag.get("conferindo") and _impressao(c) == _impressao(ag.get("comprovante") or {}):
            return _comprovante_em_conferencia(chat, login, ag)  # o mesmo comprovante já está em conferência
        if not ok:
            _relatar(f"🧾 comprovante NÃO aceito automaticamente ({motivo}) · login {login or '?'} · R$ {c.get('valor')} · "
                     f"{c.get('data')} · pagador {c.get('pagador') or '?'} · cliente +{_tel_do_chat(chat) or chat}. "
                     "Confira e renove pelo 📋 Status.", "precisa", f"comp-{chat}")
            _guardar_aguardando(chat, login, texto, c)  # o comprovante FICA guardado (nunca pedir de novo)
            with _lock:
                d = _ler()
                if chat in d.get("aguardando", {}):
                    d["aguardando"][chat]["conferindo"] = {"motivo": motivo, "ts": time.time()}
                    d["aguardando"][chat]["conferir_avisado"] = time.time()
                    if login:
                        d["aguardando"][chat]["login_avisado"] = time.time()
                    _salvar(d)
            try:  # vai para você AGORA (WhatsApp da auditoria), com o comando para renovar — não só para o painel
                import auditor
                tabela = ", ".join(f"R$ {v:.2f}".replace(".", ",") for v in sorted(planos_detalhe()))
                auditor.sinal(1, chat, f"comprovante não aceito sozinho: {motivo} · R$ {c.get('valor')} · {c.get('data')} · "
                                       f"login {login or '(ainda não mandou)'}" + (f" · tabela: {tabela}" if "plano" in motivo else ""),
                              "conferir_plano" if "plano" in motivo else "travou_renovacao", login=login or "",
                              nome=c.get("pagador") or "")
            except Exception as x:  # noqa: BLE001
                print("pagamentos: auditor (comprovante):", x, flush=True)
            ruim_l = "" if login else _login_inexistente(chat, texto)
            return _texto("pag_comprovante_conferir", None, "", login=login or "") + ("\n\n" + _texto("login_nao_encontrado_enquanto", None, "", login=ruim_l) if ruim_l else "")
        if not login:
            sem_img = _sem_midia(texto)
            if NAO_SEI.search(sem_img) or TV.search(sem_img):  # pagou (comprovante ok) e não sabe/não tem login
                if not ag.get("unitv"):
                    _guardar_aguardando(chat, None, texto, c)
                    with _lock:
                        d = _ler()
                        d["aguardando"][chat]["unitv"] = time.time()
                        _salvar(d)
                    return _texto("pag_unitv", None, "")
                imp = _impressao(c)
                pag = {"id": "comp-" + imp[:8], "telefone": re.sub(r"\D", "", _tel_do_chat(chat)) or "", "valor": c["valor"],
                       "pagador": c.get("pagador") or ""}
                with _lock:
                    d = _ler()
                    d.setdefault("comprovantes", {})[imp] = {"login": "(acesso novo)", "chat": chat, "valor": c["valor"],
                                                             "tel": _tel_do_chat(chat), "pagador": c.get("pagador"),
                                                             "data": c.get("data"), "id": c.get("id"), "ts": time.time(),
                                                             "conciliado": None}
                    d.get("aguardando", {}).pop(chat, None)
                    _salvar(d)
                return _teste_e_ativar(chat, pag, "comprovante válido e o cliente não sabe o login")
            _guardar_aguardando(chat, None, texto, c)
            if _login_inexistente(chat, texto):  # mandou um login, e ele não existe: “agora me manda o login” parecia que ninguém leu
                msg_n = _nao_achei(chat, "pag_login_nao_achado")
                if msg_n:
                    return msg_n
            if _migrando_app(chat):
                return _texto("pag_comprovante_app_novo", None, "")
            return _texto("pag_comprovante_pedir_login", None, "")
        import app_certo
        if app_certo.errado(login) or (_migrando_app(chat, texto=texto) and not _login_explicito(texto, login) and not _e_do_oficial(chat, login)):
            # 📲 o cliente está TROCANDO para o app oficial: o pagamento é para o login NOVO, não o antigo da memória
            _guardar_aguardando(chat, None, texto, c)
            with _lock:
                d = _ler()
                if chat in d.get("aguardando", {}):
                    d["aguardando"][chat]["migracao"] = time.time()
                    _salvar(d)
            _fato(chat, "PAGAMENTO RECEBIDO E VÁLIDO (guardado). O cliente está trocando para o app oficial: falta SÓ o "
                        "login que aparece no app NOVO. Não peça comprovante. Assim que ele mandar o login novo (ou print), "
                        "o sistema ativa.")
            return _texto("pag_comprovante_app_novo", None, "")
        msg = _renovar_por_comprovante(chat, login, info, c, texto)
        if motivo:
            _relatar(f"🧾 {login}: {motivo}", "info", "recebedor-pix")
        return msg
    if not login:
        return (_nao_achei(chat, "login_nao_encontrado") or None) if _login_inexistente(chat, texto) else None
    if not c and not JA_PAGOU.search(sm) and migrando:
        # 📲 troca de app SEM pagamento: o login ANTIGO desta conversa ainda tem dias → passa para o login novo
        msg_t, motivo_t = transferir_se_der(chat, texto, novo=login)
        if msg_t:
            return msg_t
        if "dois logins com dias" in motivo_t:
            _fato(chat, f"TROCA DE APP para o login novo {login}: {motivo_t}. Pergunte ao cliente qual deles é o do app que parou "
                        "e, quando ele disser, escreva numa linha sozinha [[TRANSFERIR: login_antigo > " + login + "]]. Não cobre.")
            return ""
        if not _disse_que_pagou(chat, texto) and _veio_do_app_novo(chat, login, texto) and _ja_era_cliente(chat, texto) and not _antigo_sem_dias(chat):
            _guardar_aguardando(chat, login, texto, None)
            certos, talvez = _antigo_guardado(chat, login)
            if len(certos) == 1:  # ele já tinha mandado (ontem, em outro número…): não pede de novo
                msg_t, motivo_t = transferir_dias(chat, certos[0], login, confirmado=True)
                if msg_t:
                    return msg_t
                print(f"pagamentos: troca de app ({login}): {motivo_t}", flush=True)
            elif not certos and len(talvez) == 1 and not ag.get("antigo_sugerido"):
                with _lock:
                    d = _ler()
                    d["aguardando"][chat].update(pedi_antigo=time.time(), antigo_sugerido=talvez[0])
                    _salvar(d)
                return _texto("pag_troca_confirmar_antigo", None, "", login=login, antigo=talvez[0])
            if ag.get("pedi_antigo"):  # já pediu o login antigo e ele não veio: a Juliana conduz (ou o Paulo entra)
                _fato(chat, f"TROCA DE APP: o login novo {login} está certo. Falta SÓ o login do app ANTIGO, para passar os dias. "
                            "Você já pediu: ajude o cliente a achar (tela de conta/perfil do app antigo, ou um print antigo). "
                            "Não cobre e não peça comprovante. Se ele não tiver como achar, escreva "
                            "[[PAULO: troca de app, cliente não acha o login antigo]].")
                return ""
            with _lock:
                d = _ler()
                d["aguardando"][chat]["pedi_antigo"] = time.time()
                _salvar(d)
            return _texto("pag_troca_pedir_antigo", None, "", login=login)
    if not _disse_que_pagou(chat, texto) and login.lower() not in [x.lower() for x in _candidatos_login(sm)]:
        # o login é o que já sabíamos; NESTA mensagem ele não mandou login nem falou que pagou: a mensagem pronta (“anotei o login,
        # quando pagar…”) caía do céu no meio de outro assunto. A IA responde o que ele disse.
        _fato(chat, f"O login {login} deste cliente já está anotado (vence {info.get('vencimento')}). Ele não disse que pagou: responda o "
                    "que ele falou agora; não peça comprovante nem cobre sem ele perguntar.")
        return None
    if not _disse_que_pagou(chat, texto):
        # só mandou o login (vai pagar depois, ou você pediu para conferir): “o pagamento não apareceu” não faz sentido
        _guardar_aguardando(chat, login, texto, None)  # se o pagamento chegar, renova sozinho
        if ag.get("anotado") == login:
            _fato(chat, f"O login {login} já está anotado (vence {info.get('vencimento')}). O cliente ainda NÃO disse que pagou: não "
                        "diga que o pagamento não caiu nem peça comprovante como se ele tivesse pago." + _link_pagamento_txt())
            return ""
        with _lock:
            d = _ler()
            d["aguardando"][chat]["anotado"] = login
            _salvar(d)
        import atendimento
        import oficiais
        lk = oficiais.ler().get("link_pagamento") or ""
        ja_foi = lk and any(m.get("p") == "bot" and lk in str(m.get("x", "")) for m in atendimento._historico(chat)[-16:])
        import revisor
        tab = tabela_lista() + "\n\n" if revisor.PERGUNTA_PRECO.search(_sem_midia(texto)) else ""  # “qual o valor pra renovar? login 123”
        return tab + _texto("pag_login_anotado", None, "", login=login,
                            link=" pelo link que te mandei" if ja_foi else f" pelo link {lk}" if lk else "")
    if _ja_pediu_comprovante(chat):  # já pediu: não repete a mesma mensagem (a Juliana conduz)
        voltas = int(ag.get("voltas") or 0) + 1
        _guardar_aguardando(chat, login, texto, None)
        with _lock:
            d = _ler()
            d["aguardando"][chat]["voltas"] = voltas
            _salvar(d)
        if voltas == 3:  # três mensagens sem avançar: o Paulo entra e você fica sabendo (não fica dando voltas)
            try:
                import auditor
                cs = auditor.sinal(_linha_do_chat(chat), chat, f"cliente diz que pagou, não consegue mandar o comprovante e o "
                                   f"PIX não foi localizado · login {login}", "travou_renovacao", login=login)
                if cs and cs.get("status") == "aberto":
                    auditor.assumir(cs["id"], por="auto")
            except Exception as x:  # noqa: BLE001
                print("pagamentos: auditor (voltas):", x, flush=True)
        _fato(chat, f"PAGAMENTO NÃO LOCALIZADO para o login {login}, e você JÁ pediu o comprovante: não peça do mesmo jeito. Faça "
                    "nesta ordem, só o que ainda não foi feito: (1) ensine em uma frase a pegar o comprovante: no app do banco, "
                    "Extrato → toque no PIX → Compartilhar comprovante; (2) se ele não conseguir, peça o NOME COMPLETO de quem "
                    "fez o PIX, o valor e o horário — com isso o sistema acha o pagamento e libera sozinho; (3) se já mandou "
                    "esses dados e nada foi achado, escreva numa linha sozinha [[PAULO: pagou e o PIX não foi localizado]]. "
                    "NÃO mande fechar/reabrir o app nem reiniciar o aparelho: “aguardando ativação” só muda quando o pagamento "
                    "é localizado. NÃO diga que alguém está conferindo se você não escreveu a marca.")
        if voltas == 1 and not ag.get("antigos") and not re.search(r"[eé] esse|onde|como|qual", sm, re.I):
            return _texto("pag_pedir_dados_pix", None, "", login=login)  # não depende da IA lembrar de perguntar
        return ""
    _guardar_aguardando(chat, login, texto, None)
    _relatar(f"cliente +{_tel_do_chat(chat) or chat} diz que pagou (login {login}, vence {info.get('vencimento')}); o pagamento "
             "não está no Telegram: pedi o comprovante (renovo sozinho quando ele mandar ou quando o pagamento chegar).",
             "info", f"ag-{chat}")
    return _texto("pag_pedir_comprovante", None, "", login=login)


NAO_PAGOU = re.compile(r"n[aã]o (paguei|fiz o pag|fiz pag|transferi)|ainda n[aã]o pag|vou pagar|quero pagar|"
                       r"(quero|vou) renovar|como (eu )?(fa[cç]o (para |pra )?)?pag|(me )?(manda|passa|envia)\w* (o |a )?(link|chave|pix)|"
                       r"\blink\b.{0,20}\b(pag|pix|renov)|qual (o |a )?(link|chave)|quanto (custa|é|e|fica)", re.I)


JA_PAGOU = re.compile(r"(?<!n[aã]o )\b(j[aá] pag\w*|paguei|transferi|depositei|fiz o pix|segue o comprovante|mandei o comprovante)", re.I)


def _comprovante_util(c):
    """Comprovante que ainda pode virar renovação: data dos últimos 3 dias e nunca usado. Leitura INCERTA (não
    conferida): a data lida pode ser inventada — vale a hora em que o cliente mandou (últimos 3 dias)."""
    if not c:
        return False
    quando = c.get("ts") if c.get("conferido") else (c.get("lido_t") or c.get("ts"))
    if not quando or (quando < time.time() - 3 * 86400 and not (
            c.get("conferido") and _ainda_cobre(c) and quando > time.time() - ATRASO_MAX * 86400)):
        return False
    with _lock:
        usados = _ler().get("comprovantes", {})
    return _impressao(c) not in usados


def _comprovante_da_conversa(chat, horas=24):
    """O último comprovante que o SISTEMA leu nesta conversa (qualquer número), nas últimas horas."""
    import comprovante_leitor
    corte = time.time() - horas * 3600
    msgs = []
    try:
        import linhas
        for n_l in linhas.lista():
            msgs += [m for m in linhas.modulos(n_l)[0]._historico(chat)[-40:] if m.get("t", 0) > corte]
    except Exception:  # noqa: BLE001
        return None
    msgs.sort(key=lambda m: m.get("t", 0))
    with _lock:
        antigos = int((_ler().get("aguardando", {}).get(chat) or {}).get("antigos") or 0)
    for m in reversed(msgs):
        if m.get("p") == "cliente" and comprovante_leitor.MARCA.search(str(m.get("x", ""))):
            c = _ler_comprovante(str(m.get("x", "")))
            if antigos and c and not c.get("conferido") and c.get("ts") and c["ts"] < time.time() - 3 * 86400:
                continue  # o mesmo comprovante antigo, mandado de novo e lido com dúvida: não volta a valer
            if _comprovante_util(c):
                return c
    return None


def _comprovante_em_conferencia(chat, login, ag):
    """O comprovante deste cliente já está com o responsável: confirma que recebeu, anota o login, NUNCA pede de novo."""
    motivo = (ag.get("conferindo") or {}).get("motivo") or "conferência"
    with _lock:
        d = _ler()
        a = d.get("aguardando", {}).get(chat)
        avisado = (a or {}).get("conferir_avisado", 0)
        if a is not None:
            if login and login != a.get("login"):
                a["login"] = login
                a["login_avisado"] = None
            a["conferir_avisado"] = time.time()
            _salvar(d)
        novo_login = bool(a) and login and not a.get("login_avisado")
        if novo_login:
            a["login_avisado"] = time.time()
            _salvar(d)
    if login:
        import atendimento
        atendimento.lembrar_login(chat, login)
    if novo_login:  # o Paulo/você recebem o login que faltava
        try:
            import auditor
            auditor.sinal(1, chat, f"comprovante em conferência ({motivo}): o cliente mandou o login {login}", "travou_renovacao",
                          login=login)
        except Exception as x:  # noqa: BLE001
            print("pagamentos: auditor (login do comprovante em conferência):", x, flush=True)
    _fato(chat, f"O COMPROVANTE DESTE CLIENTE JÁ FOI RECEBIDO e está em conferência com o responsável ({motivo})."
                + (f" O login {login} já está anotado." if login else "")
                + " NUNCA peça o comprovante de novo. Diga que já está com o responsável, que é questão de minutos, e "
                  "pergunte só o que faltar (o login, se ainda não mandou).")
    if time.time() - avisado < 6 * 3600:
        return ""  # já avisou há pouco: a Juliana responde com o fato acima
    return _texto("pag_comprovante_conferir", None, "", login=login or "")


def _ja_pediu_comprovante(chat, n=24):
    """Já pediu o comprovante nesta conversa (ou o cliente já disse que mandou)?"""
    try:
        import atendimento
        hist = atendimento._historico(chat)[-n:]
    except Exception:  # noqa: BLE001
        return False
    for m in hist:
        # sem os asteriscos do negrito: “me manda o *comprovante*” (o texto da mensagem pronta) não era reconhecido como
        # pedido, e o cliente recebia o MESMO pedido a cada mensagem
        x = str(m.get("x", ""))
        if m.get("p") == "bot" and pede_comprovante(x):
            return True
        if m.get("p") == "cliente" and JA_MANDEI.search(x):
            return True
    return False


def _pedi_antigo(chat):
    """📲 Estou no meio de uma troca de app com esta pessoa (já pedi o login antigo, nas últimas 48 h)?"""
    with _lock:
        ag = _ler().get("aguardando", {}).get(chat) or {}
    return bool(ag.get("pedi_antigo") and time.time() - float(ag["pedi_antigo"]) < 48 * 3600)


def _velhos(of):
    """O que denuncia o app que não vale mais: os nomes cadastrados e a marca “APP_NA_TELA: outro” da leitura do print."""
    import app_certo
    app = (of.get("app") or "").lower()
    return [x.strip().lower() for x in (of.get("app_antigo") or "").split(",") if x.strip() and x.strip().lower() != app] + ([app_certo.MARCA] if app else [])


def _migrando_app(chat, n=16, texto=""):
    """A conversa é de TROCA para o app oficial (mandaram instalar o app novo, ou o cliente está no app antigo)?"""
    try:
        import oficiais
        of = oficiais.ler()
        import atendimento
        hist = atendimento._historico(chat)
        # as últimas 16, ou tudo das últimas 24 h: numa conversa comprida, o começo (“o app parou”) saía da conta e o cliente com dias
        # sobrando ouvia “quando pagar, me manda o comprovante”
        hist = [m for i, m in enumerate(hist) if i >= len(hist) - n or m.get("t", 0) > time.time() - 86400]
        hist = hist + ([{"p": "cliente", "x": texto}] if texto else [])
    except Exception:  # noqa: BLE001
        return False
    if not of["app"]:
        return False
    if _pedi_antigo(chat):
        return True
    import app_certo
    import socorro
    tem_lista = app_certo.tem_lista()
    if tem_lista and socorro.fase(chat) != "oficial" and app_certo.usa_aceito(chat, texto):
        return False  # o app dele é um dos que funcionam (Playsim…): não é troca, mesmo que antes tenham mandado baixar o oficial
    velhos = _velhos(of)
    # com vários apps funcionando, “não abre mais” não quer dizer app antigo (o socorro.py cuida); “versão não é mais suportada”, sim
    sinal = r"vers[aã]o (antiga|velha)|desatualiz|n[aã]o (é|e) mais suportad" + ("" if tem_lista else r"|n[aã]o (funciona|abre|carrega) mais|parou de funcionar")
    if _depois_da_dica(hist):
        return True
    for m in hist:
        x = str(m.get("x", "")).lower()
        if m.get("p") == "bot" and of["app"].lower() in x and re.search(r"baix|instal|download|troc", x) and not DICA.search(x):
            return True
        if m.get("p") == "cliente" and (any(v in x for v in velhos) or re.search(sinal, x)):
            return True
    return False


def _login_explicito(texto, login):
    """O login veio NESTA mensagem (digitado, ou no print de um app que não é o antigo)?"""
    import oficiais
    if not login:
        return False
    of = oficiais.ler()
    velhos = _velhos(of)
    for bloco in _MIDIA.findall(texto or ""):
        if login.lower() in bloco.lower() and any(v in bloco.lower() for v in velhos):
            return False  # o login está no print do app ANTIGO
    limpo = _sem_midia(texto).lower()
    if login.lower() in limpo and (any(v in limpo for v in velhos) or re.search(r"\b(velho|antigo|antiga)\b", limpo)):
        return False  # “u3159…, esse do UniTV velho”: é o login do app ANTIGO
    return login.lower() in [x.lower() for x in _candidatos_login(_sem_midia(texto))]


PEDE_COMP_SAIDA = re.compile(  # só PEDIDO (“me manda o comprovante”), nunca “o comprovante que você mandou”
    r"\b(mand[ae]|envi[ae]|encaminh[ae]|reenvi[ae]|pass[ae]|anex[ae])\b(?:\s+(?:aqui|pra mim|para mim|novamente|de novo|"
    r"por favor|o|a|um|uma|me|só|apenas|seu|sua))*\s+(?:o\s+|um\s+|seu\s+)?(?:print\s+do\s+)?comprovante|"
    r"preciso\s+(?:d[oa]|que\s+(?:voc[eê]\s+)?(?:me\s+)?mande\s+o)\s+comprovante|cad[eê]\s+o\s+comprovante|"
    r"(?:aguardo|fico no aguardo d)o\s+(?:seu\s+)?comprovante|(?:pode|poderia|consegue)\s+(?:me\s+)?"
    r"(?:mandar|enviar|reenviar|passar)\s+(?:o\s+|um\s+)?(?:print\s+do\s+)?comprovante", re.I)
JA_MANDEI = re.compile(r"j[aá] (te )?(mandei|enviei|passei|mandou|enviou|mandamos)|(mandei|enviei) (o comprovante|ele|j[aá])|"
                       r"de novo\?|outra vez|quantas vezes", re.I)
ESTORNO_RE = re.compile(r"estorn|devolu[cç]|reembols|cancel|dinheiro de volta|procon|golpe|n[aã]o quero mais", re.I)


def fala_de_estorno(texto):
    """O cliente está pedindo estorno/cancelamento agora? (“não quero mais o estorno” não é pedido)"""
    t = _sem_midia(texto or "")
    if not ESTORNO_RE.search(t):
        return False
    try:
        import saida
        return not saida.DESISTIU.search(t) or bool(saida._classificar(saida.DESISTIU.sub(" ", t)))
    except Exception:  # noqa: BLE001
        return True


def pede_comprovante(t):
    """A mensagem PEDE o comprovante? (sem os * _ ~ do WhatsApp: “o *comprovante*” em negrito passava despercebido)"""
    return bool(PEDE_COMP_SAIDA.search(re.sub(r"[*_~]", "", str(t or ""))))


def guarda_comprovante(chat, texto_cliente, resposta):
    """🧾 A resposta pede o comprovante de NOVO? Se ele já está na conversa (ou em conferência), o cliente disse que já
    mandou, ou está pedindo estorno/cancelamento → tira o pedido e responde o certo. Devolve o texto novo ou None."""
    if not pede_comprovante(resposta):
        return None
    with _lock:
        ag = dict(_ler().get("aguardando", {}).get(chat) or {})
    tem = ag.get("comprovante") if _comprovante_util(ag.get("comprovante")) else _comprovante_da_conversa(chat)
    # tira SÓ as frases que pedem o comprovante; frase com link fica inteira (link oficial/estorno nunca some)
    frases = re.split(r"(?<=[.!?\n])\s+", resposta or "")
    resto = " ".join(s for s in frases if not pede_comprovante(s) or re.search(r"https?://", s)).strip()
    resto = resto if len(re.sub(r"\W", "", resto)) > 25 else ""
    if tem:
        login = ag.get("login") or next(iter(_logins_da_conversa(chat)), "")
        nota = ("Seu comprovante já está comigo ✅ e está com o responsável para a conferência final — não precisa "
                "mandar de novo. Assim que confirmar, eu te aviso por aqui." if ag.get("conferindo") else
                "Seu comprovante já está comigo ✅ — não precisa mandar de novo."
                + ("" if login else " Só me manda o *login* do aplicativo (ou um print da tela com ele), que eu ativo."))
        return (resto + "\n\n" + nota).strip()
    if fala_de_estorno(texto_cliente):
        try:
            import auditor
            auditor.sinal(1, chat, "cliente pediu estorno/cancelamento e a IA ia pedir o comprovante de novo", "estorno")
        except Exception:  # noqa: BLE001
            pass
        return ("Entendo, e sinto muito pela demora 🙏 Já passei o seu caso para o responsável resolver agora, com "
                "prioridade. Você não precisa mandar nada de novo.")
    if ag.get("antigos") and time.time() - ag.get("ts", 0) < 86400:
        # o que ele “já mandou” é o comprovante ANTIGO: pedir o novo está certo (e “não encontrei o seu comprovante” era mentira)
        return None if re.search(r"antig|\b20\d\d\b|n[aã]o (serve|vale)|nov[oa]", resposta or "", re.I) or not JA_MANDEI.search(
            texto_cliente or "") else (f"O comprovante que você mandou é de *{ag.get('antigo_data')}*, então ele não vale para renovar agora. Para "
                                       "ativar, preciso do comprovante de um pagamento novo.")
    if JA_MANDEI.search(texto_cliente or ""):  # ele diz que já mandou e o sistema não tem: não pede pela 3ª vez
        try:
            import auditor
            auditor.sinal(1, chat, "cliente diz que já mandou o comprovante e o sistema não achou", "travou_renovacao")
        except Exception:  # noqa: BLE001
            pass
        return ((resto + "\n\n") if resto else "") + (
            "Não encontrei o seu comprovante por aqui 😕 Já chamei o responsável para verificar com você — "
            "não precisa reenviar agora.")
    return None


def login_trocado(chat, texto_cliente, resposta):
    """🔢 A resposta chama de LOGIN um número que nunca apareceu nesta conversa (ex.: o telefone/chave PIX da base, 2145183698)?
    Troca pelo login de verdade do cliente quando ele é um só. Devolve (texto, [números trocados])."""
    hist = ""
    try:
        import linhas
        for n_l in linhas.lista():
            hist += " ".join(str(m.get("x", "")) for m in linhas.modulos(n_l)[0]._historico(chat)[-40:])
    except Exception:  # noqa: BLE001
        pass
    hist += " " + str(texto_cliente or "")
    conhecidos = set(_logins_da_conversa(chat))
    perto = [m for m in re.finditer(r"(?:login|usu[aá]rio|acesso|cadastro)\W{0,4}(?:\w+\W{1,3}){0,3}?\*?(\d{6,12})\*?(?!\d)",
                                    resposta or "", re.I) if m.group(1) not in hist and m.group(1) not in conhecidos]
    falsos = sorted({m.group(1) for m in perto})
    if not falsos:
        return resposta, []
    if len(conhecidos) != 1:
        return resposta, falsos
    real = next(iter(conhecidos))
    for m in reversed(perto):  # troca SÓ onde o número aparece como login (o mesmo número como telefone fica)
        resposta = resposta[:m.start(1)] + real + resposta[m.end(1):]
    return resposta, falsos


def transferir_dias(chat, velho, novo, confirmado=False):
    """📲 Troca de app SEM pagamento: passa os dias que faltam do login antigo para o login do app novo.
    Só uma vez por login antigo, só um login antigo desta conversa, e o novo tem que estar sem assinatura."""
    import painel_api
    velho, novo = str(velho or "").strip("*` "), str(novo or "").strip("*` ")
    if not velho or not novo or velho.lower() == novo.lower():
        return None, "faltou o login antigo ou o novo"
    conv = {x.lower() for x in _logins_da_conversa(chat)}
    try:
        import atendimento
        s = (atendimento._ler_estado().get("logins") or {}).get(chat)
        if s:
            conv.add(s.lower())
    except Exception:  # noqa: BLE001
        pass
    if velho.lower() not in conv and not confirmado:  # confirmado: ele mandou antes nesta conversa, ou disse “sim, é esse”
        return None, f"o login antigo {velho} não apareceu nesta conversa"
    with _lock:
        if velho.lower() in (_ler().get("transferidos") or {}):
            return None, f"os dias do {velho} já foram transferidos antes"
    try:
        iv, inn = painel_api.consultar(velho), painel_api.consultar(novo)
    except painel_api.ErroPainel as x:
        return None, f"painel: {x}"
    dias = int(max(0, (float(iv.get("exp") or 0) - time.time()) / 86400 + 0.5))  # arredonda (11,9 dias = 12, não 11)
    if dias < 1:
        return None, f"o login antigo {velho} não tem dias para passar (vence {iv.get('vencimento')})"
    if float(inn.get("exp") or 0) > time.time() + 3 * 86400:
        return None, f"o login novo {novo} já tem assinatura (vence {inn.get('vencimento')})"
    r = painel_api.renovar(novo, dias=dias, referencia=f"transferência de {velho}")
    esquecer_validade(novo, velho)
    venc = r.get("vencimento") or ""
    with _lock:
        d = _ler()
        d.setdefault("transferidos", {})[velho.lower()] = {"novo": novo, "dias": dias, "chat": chat, "ts": time.time()}
        _salvar(d)
        if chat in d.get("aguardando", {}):
            for k in ("pedi_antigo", "antigo_sugerido", "sem_antigo"):
                d["aguardando"][chat].pop(k, None)
            _salvar(d)
    registrar_manual(chat, novo, venc, f"transf-{velho.lower()}")
    import atendimento
    atendimento.lembrar_login(chat, novo)
    _relatar(f"📲 troca de app: passei {dias} dia(s) de {velho} para {novo} (vence {venc}). O {velho} continua ativo no "
             "painel: desative se quiser.", "ok")
    import oficiais
    app = oficiais.app_texto() or "aplicativo novo"
    return (f"Pronto ✅ Passei os seus {dias} dia(s) para o login *{novo}* do {app}: ativo até *{venc}*. "
            "Feche e abra o aplicativo para atualizar. Qualquer coisa, me chama! 😉"), f"{dias} dia(s) {velho} → {novo}"


def _veio_do_app_novo(chat, login, texto=""):
    """Este login é o que apareceu no app OFICIAL (o cliente mandou depois de instalar, ou o print é dele)?"""
    try:
        import oficiais
        import atendimento
        of = oficiais.ler()
        hist = atendimento._historico(chat)[-30:]
    except Exception:  # noqa: BLE001
        return False
    app = (of.get("app") or "").lower()
    if not app or not login:
        return False
    try:
        import socorro
        if socorro.e_o_velho(chat, login):  # mandou o login do app que não abre DEPOIS de eu dizer “baixe o Xcloud”: não é o do Xcloud
            return False
    except Exception as x:  # noqa: BLE001
        print("pagamentos: login velho:", type(x).__name__, flush=True)
    velhos = _velhos(of)
    if texto and not any(m.get("p") == "cliente" and str(m.get("x", ""))[:80] == texto[:80] for m in hist[-3:]):
        hist = hist + [{"p": "cliente", "x": texto}]
    mandou = achou = False
    for m in hist:
        x = str(m.get("x", "")).lower()
        if m.get("p") != "cliente":
            mandou = mandou or (app in x and bool(re.search(r"baix|instal|download|troc", x)) and not DICA.search(x))
            continue
        if not re.search(rf"(?<![a-z0-9]){re.escape(login.lower())}(?![a-z0-9])", x):
            continue
        if any(v in x for v in velhos) or re.search(r"\b(velho|antigo|antiga)\b", x):
            return False
        achou = achou or mandou or app in x or bool(re.search(r"app (novo|oficial)|baixei|instalei|login novo|novo login", x))
    return achou or _depois_da_dica(hist, login)


def _e_do_oficial(chat, login):
    """Prova de que este login é o do app oficial: o print dele, ou a mensagem “baixei, apareceu 123”."""
    import app_certo
    import atendimento
    import oficiais
    dele = app_certo.app_do_login(login)
    if dele:
        return app_certo.e_oficial(dele)
    app = re.escape((oficiais.ler().get("app") or "?").lower())
    return _veio_do_app_novo(chat, login) and any(
        m.get("p") == "cliente" and login.lower() in str(m.get("x", "")).lower() and re.search(rf"\b(?:baixei|instalei|apareceu)\b|app novo|{app}", str(m.get("x", "")), re.I)
        for m in atendimento._historico(chat)[-30:])


def _antigo_sem_dias(chat):
    """O login do app antigo, que já conhecemos, está vencido? Então não há dias para passar: é só pagar e ativar o novo."""
    import painel_api
    import socorro
    lg = socorro._reg(chat).get("velho")
    try:
        return bool(lg) and float(painel_api.consultar(lg).get("exp") or 0) < time.time()
    except painel_api.ErroPainel:
        return False


def transferir_se_der(chat, texto="", novo=None):
    """📲 Troca de app sem pagamento, com os logins em QUALQUER ordem (o novo antes do antigo, ou o contrário): acha o
    login do app novo (sem assinatura) e o antigo com dias, e passa os dias. Na dúvida (dois logins com dias), não mexe."""
    if not _migrando_app(chat, texto=texto):
        return None, "não é troca de app"
    logins = _candidatos_login(_sem_midia(texto)) + _logins_da_conversa(chat)
    try:
        import atendimento
        logins.append((atendimento._ler_estado().get("logins") or {}).get(chat) or "")
    except Exception:  # noqa: BLE001
        pass
    vistos, novos, com_dias, agora = set(), [], [], time.time()
    with _lock:
        ja_passou = set(_ler().get("transferidos") or {})
    for lg in logins[:9]:
        if not lg or lg.lower() in vistos or lg.lower() in ja_passou:  # (os dias deste já foram para outro login)
            continue
        vistos.add(lg.lower())
        try:
            exp = float(_consultar_cache(lg).get("exp") or 0)
        except Exception:  # noqa: BLE001 — não existe no painel
            continue
        if exp <= agora + 3 * 86400 and ((novo and lg.lower() == novo.lower()) or _veio_do_app_novo(chat, lg, texto)):
            novos.append(lg)
        elif exp > agora + 86400:
            com_dias.append(lg)
    if not novos:
        return None, "falta o login do app novo"
    if not com_dias:
        return None, "falta o login do app antigo (com dias)"
    if len(com_dias) > 1:
        return None, f"dois logins com dias nesta conversa ({', '.join(com_dias[:3])}): não sei de qual passar"
    return transferir_dias(chat, com_dias[0], novos[0])


def _ja_era_cliente(chat, texto=""):
    """O cliente já tinha assinatura (falou do app que parou, dos dias que faltam…)? Cliente NOVO não tem login antigo."""
    import atendimento
    if _pedi_antigo(chat):
        return True
    t = " ".join([str(m.get("x", "")) for m in atendimento._historico(chat)[-40:] if m.get("p") == "cliente"] + [texto or ""])
    if re.search(r"quero assinar|nova assinatura|sou (cliente )?novo|primeira vez|como (fa[cç]o para )?assin", t, re.I):
        return False
    return bool(re.search(r"ainda (tenho|tem|restam|faltam)|tenho \d+ dias|em dia|parou|n[aã]o (funciona|abre|entra|carrega)|(app|login|usu[aá]rio) (antigo|velho)|"
                          r"vers[aã]o (antiga|velha)|j[aá] sou cliente|minha assinatura|meu (acesso|plano)|sempre usei|voltar a (assistir|usar)|"
                          r"n[aã]o venceu|n[aã]o est[aá] vencid", t, re.I))


def _no_app_antigo(chat, texto=""):
    """O cliente DISSE (ou o print mostrou) que usa o app antigo, ou que o app dele parou, e ainda não mandou nada do oficial?"""
    try:
        import oficiais
        import atendimento
        of = oficiais.ler()
        app = (of.get("app") or "").lower()
        velhos = _velhos(of)
        falas = [str(m.get("x", "")).lower() for m in atendimento._historico(chat)[-30:] if m.get("p") == "cliente"] + [(texto or "").lower()]
    except Exception:  # noqa: BLE001
        return False
    if not app or any(app in f for f in falas):
        return False
    import app_certo
    tem_lista = app_certo.tem_lista()
    if tem_lista and app_certo.usa_aceito(chat, texto):
        return False
    sinal = r"vers[aã]o (antiga|velha)|n[aã]o (é|e) mais suportad" + ("" if tem_lista else r"|(app|aplicativo)[^.?!\n]{0,25}(parou|n[aã]o (abre|funciona|entra|carrega))")
    return any(v in f for v in velhos for f in falas) or any(re.search(sinal, f) for f in falas)


def _passo_app_novo(chat, login):
    """Renovou o login do app ANTIGO, que não abre mais: sem este passo o cliente ficava com o acesso pago e sem assistir."""
    if not chat or not _no_app_antigo(chat) or _veio_do_app_novo(chat, login):
        return ""
    import oficiais
    app = oficiais.app_texto()
    return (f"\n\nComo o seu aplicativo antigo parou, falta só um passo: baixe o {app}, abra e me manda o login que aparece nele. Eu passo os seus dias "
            "para lá, sem cobrar nada.") if app else ""


def _ja_renovado(chat, nome, valor, login, venc, telas=""):
    """“Seu pagamento já foi confirmado e o acesso já está renovado”. Se o print dele é do app em manutenção, “é só usar” seria mentira:
    diz para baixar o oficial e mandar o login de lá (os dias passam para ele)."""
    atual = _login_final(login)
    if atual.lower() != str(login).lower():  # os dias já foram para o login do app oficial: é dele que se fala
        login, telas = atual, ""
        try:
            import painel_api
            venc = painel_api.consultar(login).get("vencimento") or venc
        except Exception:  # noqa: BLE001
            pass
    msg = _texto("pag_ja_renovado", None, nome, valor=valor, login=login, vencimento=venc, telas=telas)  # (login de outro app: _texto troca a mensagem)
    return msg if "passo os seus dias" in msg else msg + _dica_app(chat, login)


DICA = re.compile(r"se n[aã]o abrir, n[aã]o precisa insistir|se (?:o|esse) (?:aplicativo|app)[^.!?\n]{0,40} n[aã]o abrir|n[aã]o encontrei (?:o|esse|este) login|tamb[eé]m n[aã]o apareceu aqui", re.I)


_LOGIN_ERRADO = re.compile(r"n[aã]o (?:[eé]|eh) (?:o |esse |este )?(?:meu|login|esse)|\berr(?:ad\w+|ei|ou)\b|\bo (?:certo|correto)\b|\b(?:certo|correto) (?:[eé]|eh)\b", re.I)


def _depois_da_dica(hist, login=""):
    """A dica “se o seu aplicativo não abrir, baixe o Xcloud” sai em toda renovação: sozinha não quer dizer que ele está trocando de app. Está, quando DEPOIS dela
    ele fala que baixou ou manda um login que nunca tinha aparecido. login: é este?"""
    import oficiais
    app = (oficiais.ler().get("app") or "?").lower()
    i = max([k for k, m in enumerate(hist) if m.get("p") == "bot" and DICA.search(str(m.get("x", "")))], default=-1)
    if i < 0:
        return False
    antes = " ".join(str(m.get("x", "")) for m in hist[:i + 1]).lower()
    for m in hist[i + 1:]:
        if m.get("p") != "cliente":
            continue
        x = _sem_midia(str(m.get("x", "")))
        if _LOGIN_ERRADO.search(x) and not re.search(r"\b(?:baixei|instalei|apareceu)\b", x, re.I) and app not in x.lower():
            continue  # “esse não é o meu, o certo é 123”: corrigiu o login, não trocou de app
        novos = [c for c in _candidatos_login(x) if re.search(r"\d{3}", c) and not re.search(rf"(?<![a-z0-9]){re.escape(c.lower())}(?![a-z0-9])", antes)]
        if login:
            if login.lower() in [c.lower() for c in novos]:
                return True
        elif novos or app in x.lower() or re.search(r"\b(?:baixei|instalei)\b", x, re.I):
            return True
    return False


def _dica_app(chat, login):
    """Depois de renovar, sempre: se o app dele não abrir, não insistir nele; baixar o oficial e mandar o login (o dono, 29/12/2026: “tem cliente que insiste com um app que
    para ele não está funcionando”). Quem já está no oficial não recebe; uma vez por dia."""
    try:
        import app_certo
        import oficiais
        import atendimento
        app = (oficiais.ler().get("app") or "").strip()
        dele = app_certo.app_do_login(login)
        if not app or (dele and app_certo.e_oficial(dele)) or (chat and _veio_do_app_novo(chat, login)):
            return ""
        if not dele and chat and app_certo.ja_no_oficial(chat):
            return ""
        for m in (atendimento._historico(chat)[-20:] if chat else []):
            if m.get("p") == "bot" and "passo os seus dias" in str(m.get("x", "")).lower() and m.get("t", 0) > time.time() - 86400:
                return ""
        return (f"\n\n📲 Se o aplicativo que você usa não abrir, não precisa insistir nele: baixe o {oficiais.app_texto()} na Play Store (só Android), abra e me manda o *login* "
                "que aparece nele. Eu passo os seus dias para lá, sem cobrar nada.")
    except Exception as x:  # noqa: BLE001
        print("pagamentos: dica do app:", type(x).__name__, flush=True)
        return ""


DISSE_PAGOU = re.compile(r"\b(j[aá] pag\w*|paguei|pago j[aá]|t[aá] pago|transferi|depositei|fiz o (pix|pagamento)|mandei o (pix|valor|comprovante)|"
                         r"segue o comprovante|(pix|pagamento)[^.?!\n]{0,25}(caiu|feito|realizad|enviad)|n[aã]o (liberou|ativou|renovou))", re.I)


def _disse_que_pagou(chat, texto):
    """O cliente DISSE que pagou (nesta mensagem ou nas últimas)? Só mandar o login não é dizer que pagou."""
    import atendimento
    falas = [str(m.get("x", "")) for m in atendimento._historico(chat)[-14:] if m.get("p") == "cliente"] + [texto or ""]
    return any(DISSE_PAGOU.search(re.sub(r"n[aã]o (paguei|fiz o pag\w*)", "", _sem_midia(f), flags=re.I))
               or "COMPROVANTE_LIDO" in f for f in falas)


def _linha_do_chat(chat):
    """Em qual número (Juliana) esta conversa está."""
    try:
        import linhas
        ts = [((linhas.modulos(n)[0]._historico(chat)[-1:] or [{}])[0].get("t", 0), -n) for n in linhas.atendimento_lista()]
        return -max(ts)[1]
    except Exception:  # noqa: BLE001
        return 1


TROCA = re.compile(r"n[aã]o (é|e|eh) (o |esse |este )?(meu|login)|login (novo|certo|correto|diferente|outro)|novo login|"
                   r"reinstal|outro login|login errad|errad|troquei|trocou|mudou o login|n[aã]o (é|e) esse|"
                   r"(esse|este) (é|e) o (meu|certo|correto)|o certo (é|e)|o correto (é|e)|renov\w* (o )?(login )?errad", re.I)


def ja_ativou_depois(chat, desde):
    """O pagamento deste cliente já foi usado para ativar um login depois de `desde` (e não há outro esperando login)?"""
    with _lock:
        d = _ler()
    if chat in d.get("pendentes", {}):
        return False
    r = _renovacao_recente(chat)
    return bool(r) and r["ts"] >= float(desde or 0) - 60


def _login_final(login):
    """Depois da renovação os dias foram passados para outro login (troca de app)? Vale o último."""
    with _lock:
        t = _ler().get("transferidos") or {}
    for _ in range(3):
        n = (t.get(str(login or "").lower()) or {}).get("novo")
        if not n:
            break
        login = n
    return login


def _renovacao_recente(chat, horas=48):
    """A última renovação feita para ESTA conversa (por comprovante ou pelo pagamento do FastFlow), nas últimas horas."""
    tel = _tel_do_chat(chat)
    corte = time.time() - horas * 3600
    achados = []
    with _lock:
        d = _ler()
    for imp, c in d.get("comprovantes", {}).items():
        if c.get("ts", 0) > corte and (c.get("chat") == chat or (tel and c.get("tel") == tel)) and c.get("login") not in (None, "", "(acesso novo)"):
            achados.append({"fonte": "comprovante", "chave": imp, "login": c["login"], "valor": c.get("valor"), "ts": c["ts"],
                            "pagador": c.get("pagador"), "corrigido": c.get("corrigido"), "data": c.get("data")})
    for k, r in d.get("recebidos", {}).items():
        if r.get("situacao") == "renovado" and r.get("ts", 0) > corte and r.get("login") and (
                r.get("chat") == chat or (tel and r.get("tel") == tel)) and not str(k).startswith(("comp-", "corr-")):
            achados.append({"fonte": "fastflow", "chave": k, "login": r["login"], "valor": r.get("valor"), "ts": r["ts"],
                            "pagador": r.get("pagador"), "corrigido": r.get("corrigido"), "vencimento": r.get("vencimento")})
    return max(achados, key=lambda x: x["ts"]) if achados else None


def _corrigir_login(chat, login, info, texto, c=None):
    """🔁 “O login que você renovou não é o meu, o certo é este”: o pagamento já foi usado num login desta conversa
    nas últimas 48 h. Renova o login certo com ESSE pagamento (sem pedir comprovante de novo) e avisa você para
    conferir o login que recebeu por engano. Uma correção por pagamento."""
    rec = _renovacao_recente(chat)
    if not rec or not login or rec["login"].lower() == login.lower():
        return None
    if rec.get("corrigido"):
        if rec["corrigido"]["para"].lower() != login.lower() and TROCA.search(_sem_midia(texto)):
            _relatar(f"🔁 o cliente +{_tel_do_chat(chat) or chat} pede OUTRA troca de login (agora {login}); o pagamento já foi "
                     f"usado em {rec['login']} e corrigido para {rec['corrigido']['para']}. Confira antes de renovar.",
                     "precisa", f"troca2-{chat}")
        return None
    mesmo_comp = bool(c) and rec["fonte"] == "comprovante" and _impressao(c) == rec["chave"]
    explicito = login.lower() in [x.lower() for x in _candidatos_login(_sem_midia(texto))] and not _ativo(info)
    if not (TROCA.search(_sem_midia(texto)) or mesmo_comp or explicito):
        return None
    if _migrando_app(chat, texto=texto):
        # 📲 renovou o login do app ANTIGO e agora ele manda o do app NOVO: os dias PASSAM para o novo (antes renovava
        # o novo de novo com o mesmo pagamento: dois meses por um)
        msg_t, motivo_t = transferir_dias(chat, rec["login"], login)
        if msg_t:
            with _lock:
                d = _ler()
                alvo = d.get("comprovantes" if rec["fonte"] == "comprovante" else "recebidos", {}).get(rec["chave"])
                if alvo is not None:
                    alvo["corrigido"] = {"para": login, "ts": time.time(), "como": "transferência"}
                d.get("aguardando", {}).pop(chat, None)
                _salvar(d)
            return msg_t
        print(f"pagamentos: troca de app depois de renovar {rec['login']} → {login}: transferência não feita ({motivo_t})", flush=True)
    pag = {"id": f"corr-{str(rec['chave'])[:12]}", "telefone": re.sub(r"\D", "", _tel_do_chat(chat)) or "",
           "valor": rec.get("valor"), "pagador": rec.get("pagador") or ""}
    msg, resumo, ok = liberar(login, pag, info, chat=chat)
    if not ok:
        return None
    with _lock:
        d = _ler()
        alvo = d.get("comprovantes" if rec["fonte"] == "comprovante" else "recebidos", {}).get(rec["chave"])
        if alvo is not None:
            alvo["corrigido"] = {"para": login, "ts": time.time()}
        d.get("aguardando", {}).pop(chat, None)
        _salvar(d)
    import atendimento
    atendimento.lembrar_login(chat, login)
    _relatar(f"🔁 troca de login: o cliente +{_tel_do_chat(chat) or chat} disse que o login certo é {login} (não {rec['login']}). "
             f"Renovei {login} com o mesmo pagamento (R$ {rec.get('valor') or '?'}) · {resumo}. Confira o {rec['login']}, que "
             "recebeu a renovação por engano.", "precisa", f"troca-{chat}")
    return msg


def liberar_pendente(chat, login=None):
    """🤖 O cliente já mandou tudo (pagamento + login) e ainda não foi liberado? Libera AGORA, com o pagamento que é
    dele e ainda não foi usado: (1) o comprovante guardado nesta conversa; (2) o PIX do FastFlow deste telefone que
    ficou sem login ou falhou. Nunca usa um pagamento duas vezes. Devolve (mensagem_ao_cliente | None, motivo)."""
    import painel_api
    if not painel_api.configurado():
        return None, "painel não configurado"
    import app_certo
    cands = ([login] if login else []) + _logins_da_conversa(chat)
    if cands and all(app_certo.errado(x) for x in cands if x):
        return None, "o login é de outro app (em manutenção): aguardando o login do app oficial"
    validos = []
    for cand in cands:
        if not cand or app_certo.errado(cand) or cand.lower() in [v[0].lower() for v in validos]:
            continue
        try:
            validos.append((cand, painel_api.consultar(cand)))
        except painel_api.ErroPainel:
            continue
    if _pediu_o_dinheiro(chat):
        return None, "o cliente pediu o estorno deste pagamento: quem decide é o responsável"
    if not validos:
        return None, "nenhum login válido na conversa"
    if not login and _migrando_app(chat):
        with _lock:
            mig = (_ler().get("aguardando", {}).get(chat) or {}).get("migracao")
        if mig:
            return None, "trocando para o app oficial: aguardando o login NOVO"
    lg, info = (validos[0] if login or len(validos) == 1 else
                next(((a, b) for a, b in validos if not _ativo(b)), validos[0]))  # o mais recente que não está ativo de verdade
    with _lock:
        d = _ler()
    ag = d.get("aguardando", {}).get(chat) or {}
    c = ag.get("comprovante") if _comprovante_util(ag.get("comprovante")) else None
    c = c or _comprovante_da_conversa(chat)  # mandou em outra mensagem / outro número: vale igual
    if c:
        ok, motivo = _validar_comprovante(c, ATRASO_MAX if _nao_atendido(chat, lg, info, c) else 3)
        if ok:
            msg = _renovar_por_comprovante(chat, lg, info, c, "")
            return msg, f"comprovante guardado → {lg}"
        if "recebedor" in motivo or "já foi usado" in motivo or "últimos 3 dias" in motivo or "não confirmada" in motivo:
            return None, f"comprovante guardado não serve sozinho: {motivo}"
    tel = _tel_do_chat(chat)
    pend = sorted([(k, r) for k, r in d.get("recebidos", {}).items() if r.get("situacao") in ("sem_login", "falhou")
                   and (r.get("chat") == chat or (tel and r.get("tel") == tel)) and time.time() - r.get("ts", 0) < 10 * 86400],
                  key=lambda kr: -kr[1]["ts"])
    for k, r in pend:
        pag = {"id": k, "telefone": r.get("telefone") or tel, "valor": r.get("valor"), "pagador": r.get("pagador") or ""}
        msg, resumo, ok = liberar(lg, pag, info, chat=chat)
        if ok:
            import atendimento
            atendimento.lembrar_login(chat, lg)
            _relatar(f"🤖 liberado sozinho: {lg} com o PIX #{k} (R$ {r.get('valor')}) que estava em aberto · {resumo}", "ok",
                     f"lib-{k}")
            return msg, f"PIX #{k} → {lg}"
        return None, f"PIX #{k}: {resumo}"
    msg_t, motivo_t = transferir_se_der(chat)  # 📲 sem pagamento, mas trocando de app com dias: passa os dias
    if msg_t:
        return msg_t, motivo_t
    return None, "não há pagamento deste cliente sem uso (nem comprovante guardado, nem PIX em aberto)"


_TENTADOS = {}


def varrer_pendentes():
    """🤖 A cada poucos minutos: quem já mandou pagamento e login e ainda não foi liberado, é liberado agora — sem
    esperar você nem o cliente cobrar. Devolve [(chat, o que foi feito)]."""
    import atendimento
    with _lock:
        d = _ler()
    agora = time.time()
    try:
        resolver_incertos()
    except Exception as x:  # noqa: BLE001
        print("pagamentos: status incerto:", type(x).__name__, str(x)[:120], flush=True)
    chats = {c for c, a in d.get("aguardando", {}).items() if a.get("comprovante") and agora - a.get("ts", agora) < 2 * 86400}
    pend = [r for r in d.get("recebidos", {}).values() if r.get("situacao") in ("sem_login", "falhou")
            and agora - r.get("ts", 0) < 7 * 86400]
    if pend:
        e = atendimento._ler_estado()
        por_tel = {}
        for c in atendimento.caixa_lista(600):
            tl = _tel(atendimento._numero(e, c["chat"]))
            if tl:
                por_tel.setdefault(tl, c["chat"])
        chats |= {r.get("chat") or por_tel.get(r.get("tel")) for r in pend} - {None}
    feitos = []
    for chat in chats:
        if agora - _TENTADOS.get(chat, 0) < 10 * 60 or _pediu_o_dinheiro(chat):
            continue
        _TENTADOS[chat] = agora
        try:
            msg, motivo = liberar_pendente(chat)
        except Exception as x:  # noqa: BLE001
            print("pagamentos: varredura:", type(x).__name__, str(x)[:120], flush=True)
            continue
        if not msg:
            continue
        try:
            if atendimento._no_silencio(atendimento.C.protecao()) and not atendimento.escreveu_ha_pouco(chat):
                atendimento.enviar_sistema(chat, msg)  # 🌙 liberado de madrugada, mas o cliente já dormiu: avisa às 8h
            else:
                atendimento.enviar(chat, msg)
                atendimento._guardar(chat, "bot", msg, caixa_papel="sistema")
        except Exception as x:  # noqa: BLE001
            print("pagamentos: varredura (enviar):", x, flush=True)
        try:
            import auditor
            for cs in auditor.casos():
                if cs["chat"] == chat and cs["tipo"] in ("travou_renovacao", "conferir_plano", "nao_resolvido", "humano"):
                    auditor.devolver(cs["id"], "resolvido", f"liberado sozinho ({motivo})")
        except Exception:  # noqa: BLE001
            pass
        feitos.append((chat, motivo))
    return feitos


def relatorio_comprovantes(dias=10):
    """🧾 Renovações feitas por COMPROVANTE nos últimos dias, com o que é suspeito marcado, para você conferir.
    Suspeito: lido pela versão antiga (sem conferência dupla), sem ID PIX válido, ou o PIX nunca apareceu no FastFlow."""
    import comprovante_leitor
    import atendimento
    with _lock:
        d = _ler()
    corte = time.time() - dias * 86400
    out = []
    for imp, c in sorted(d.get("comprovantes", {}).items(), key=lambda kv: -kv[1].get("ts", 0)):
        if c.get("ts", 0) < corte:
            continue
        sinais = []
        if "conferido" not in c:
            sinais.append("lido pela versão antiga (sem conferência dupla)")
        dia = comprovante_leitor._dia(c.get("data"))
        if not comprovante_leitor.e2e_confere(c.get("id"), dia):
            sinais.append("sem ID PIX válido" if not comprovante_leitor.E2E.search(str(c.get("id") or "")) else
                          "ID PIX não bate com a data")
        if c.get("meu_pix") is False:
            pass  # pago a outro recebedor (outro revendedor): o FastFlow não vê, não é sinal de problema
        elif not c.get("conciliado") and time.time() - c.get("ts", 0) > 3600:
            sinais.append("o PIX não apareceu no FastFlow" + ("" if c.get("meu_pix") else " (se foi para outro revendedor, é normal)"))
        midias = []
        try:  # a imagem/PDF que o cliente mandou perto da renovação (guardada na conversa)
            for m in atendimento.caixa_conversa(c.get("chat") or "", 200).get("mensagens", []):
                if m.get("m") and c["ts"] - 3 * 3600 <= m.get("t", 0) <= c["ts"] + 60:
                    midias += m["m"]
        except Exception:  # noqa: BLE001
            pass
        out.append({"chave": imp, "login": c.get("login"), "corrigido_para": (c.get("corrigido") or {}).get("para"),
                    "valor": c.get("valor"), "meses": c.get("meses"), "data": c.get("data"), "id": c.get("id"),
                    "pagador": c.get("pagador"), "chat": c.get("chat"), "tel": c.get("tel"), "ts": c.get("ts"),
                    "conciliado": c.get("conciliado"), "sinais": sinais, "recebedor": c.get("recebedor"),
                    "meu_pix": c.get("meu_pix"), "suspeito": bool(sinais), "midias": midias[-3:]})
    return out


def relatorio_comprovantes_texto(dias=10):
    ls = relatorio_comprovantes(dias)
    if not ls:
        return f"🧾 Nenhuma renovação por comprovante nos últimos {dias} dias."
    sus = [x for x in ls if x["suspeito"]]
    linhas = [f"🧾 *Renovações por comprovante ({dias} dias)*: {len(ls)} · ⚠️ para conferir: {len(sus)}"]
    for x in sus[:25]:
        linhas.append(f"• {time.strftime('%d/%m %H:%M', time.localtime(x['ts']))} {x['corrigido_para'] or x['login']} "
                      f"(+{x['tel'] or '?'}) R$ {x['valor']} · comprovante {x['data'] or '?'} — " + "; ".join(x["sinais"]))
    if len(sus) > 25:
        linhas.append(f"… e mais {len(sus) - 25} (veja no painel: 🕵️ Auditoria → 🧾 Renovações por comprovante)")
    linhas.append("Veja a imagem de cada um no painel e, se estiver errado, ajuste o vencimento no seu painel.")
    return "\n".join(linhas)


def registrar_manual(chat, login, vencimento, ref):
    """Renovação feita fora do fluxo automático (por você, pelo auditor): entra na memória da conversa."""
    with _lock:
        d = _ler()
        d.setdefault("manuais", {})[f"{ref}"] = {"chat": chat, "tel": _tel_do_chat(chat), "login": login,
                                                 "vencimento": vencimento, "ts": time.time()}
        d["manuais"] = dict(list(d["manuais"].items())[-300:])
        _salvar(d)


_EXP_CACHE = {}


def esquecer_validade(*logins):
    """O login acabou de ser renovado (ou recebeu/passou dias): a validade guardada não vale mais. Sem isto, por até 2 minutos o dossiê dizia
    “vencido” para um acesso recém-ativado, e a IA repetia ao cliente que o login novo dele estava vencido e que precisava pagar."""
    for lg in logins:
        k = str(lg or "").lower()
        _EXP_CACHE.pop(k, None)
        _DOSSIE_CACHE.pop(k, None)


def _consultar_cache(login, seg=90):
    """Painel com cache curto (o dossiê e a trava da verdade consultam o mesmo login várias vezes seguidas)."""
    import painel_api
    k = str(login).lower()
    hit = _EXP_CACHE.get(k)
    if not hit or time.time() - hit[0] > seg:
        hit = (time.time(), painel_api.consultar(login))
        _EXP_CACHE[k] = hit
        _anotar_exp(login, hit[1])
    return hit[1]


def _anotar_exp(login, info):
    """Guarda o vencimento do login na PRIMEIRA vez que o vemos (vale 7 dias): se depois ele subir 20+ dias, foi
    renovado de verdade — não importa por quem (sistema, Paulo, você no painel, outro número)."""
    try:
        exp = float((info or {}).get("exp") or 0)
    except (TypeError, ValueError):
        return
    if not exp:
        return
    k = str(login).lower()
    with _lock:
        d = _ler()
        ev = d.setdefault("exp_visto", {})
        atual = ev.get(k)
        if atual and time.time() - atual.get("t", 0) < 7 * 86400:
            return
        ev[k] = {"exp": exp, "t": time.time()}
        if len(ev) > 3000:
            d["exp_visto"] = dict(sorted(ev.items(), key=lambda kv: kv[1].get("t", 0))[-2000:])
        _salvar(d)


def renovados_no_painel(logins):
    """[(login, ts, vencimento)] dos logins cujo vencimento no painel subiu 20+ dias desde que o vimos pela 1ª vez."""
    out = []
    with _lock:
        ev = dict(_ler().get("exp_visto", {}))
    for lg in logins[:6]:
        base = ev.get(str(lg).lower())
        try:
            info = _consultar_cache(lg)
        except Exception:  # noqa: BLE001
            continue
        try:
            exp = float(info.get("exp") or 0)
        except (TypeError, ValueError):
            continue
        if base and exp - base["exp"] >= 20 * 86400:
            out.append((lg, time.time(), info.get("vencimento")))
    return out


def renovacoes_reais(chat, horas=24, painel=False):
    """Logins renovados de verdade para esta conversa nas últimas horas: [(login, ts, vencimento)]. Casa pelo chat,
    pelo telefone OU pelo login que o cliente citou (o mesmo cliente pode estar no número da Juliana e no do Paulo).
    painel=True: também confere no painel se o vencimento subiu (renovação feita por qualquer caminho)."""
    tel = _tel_do_chat(chat)
    corte = time.time() - horas * 3600
    with _lock:
        d = _ler()
    out = []
    logins_conv = {x.lower() for x in _logins_da_conversa(chat)}
    try:
        import atendimento
        lg_l = (atendimento._ler_estado().get("logins") or {}).get(chat)
        if lg_l:
            logins_conv.add(str(lg_l).lower())
    except Exception:  # noqa: BLE001
        pass
    casa = lambda x: (x.get("chat") == chat or (tel and x.get("tel") == tel)  # noqa: E731
                      or str(x.get("login") or "").lower() in logins_conv
                      or str((x.get("corrigido") or {}).get("para") or "").lower() in logins_conv)
    for r in d.get("recebidos", {}).values():
        if r.get("situacao") == "renovado" and r.get("ts", 0) > corte and r.get("login") and casa(r):
            out.append((r["login"], r["ts"], r.get("vencimento")))
    for c in d.get("comprovantes", {}).values():
        if c.get("ts", 0) > corte and casa(c) and c.get("login") and c["login"] != "(acesso novo)":
            out.append(((c.get("corrigido") or {}).get("para") or c["login"], c["ts"], None))
    for m in d.get("manuais", {}).values():
        if m.get("ts", 0) > corte and casa(m):
            out.append((m["login"], m["ts"], m.get("vencimento")))
    try:
        import auditor
        for cs in auditor.casos(abertos=False):
            if cs.get("chat") == chat and (cs.get("bonus") or {}).get("t", 0) > corte:
                out.append((cs.get("login"), cs["bonus"]["t"], cs["bonus"].get("vencimento")))
    except Exception:  # noqa: BLE001
        pass
    if painel:
        ja = {str(x[0]).lower() for x in out}
        try:
            out += [r for r in renovados_no_painel(sorted(logins_conv)) if r[0].lower() not in ja]
        except Exception as x:  # noqa: BLE001
            print("pagamentos: renovados no painel:", x, flush=True)
    return out


AFIRMA_RENOVOU = re.compile(
    r"\b(renovei|ativei|liberei|reativei|ativamos|renovamos|liberamos)\b|"
    r"\b(foi|est[aá]|j[aá] (foi|est[aá])|t[aá]|ficou)\s+(renovad|ativad|liberad|reativad)|"
    r"renova[cç][aã]o\s+(j[aá]\s+)?(foi\s+)?(feita|conclu[ií]da|realizada|confirmada)|"
    r"acesso\s+(\*?[\w.@-]+\*?\s+)?(j[aá]\s+)?(est[aá]\s+)?(renovado|liberado|reativado)", re.I)


AFIRMA_ATIVO = re.compile(r"(acesso|login|assinatura|conta|sinal)[^.!?\n]{0,40}\b(j[aá] )?(est[aá]|ficou|t[aá])\s+"
                         r"(ativ[oa]|liberad[oa]|funcionando|normal|em dia)|j[aá] (pode|consegue) (usar|assistir)", re.I)


_NEGADO = re.compile(r"\b(n[aã]o|nunca|nem)\s+(?:(?:ainda|me|te|lhe|o|a|consta que|tem como)\s+)?$", re.I)
_CONDICAO = re.compile(r"\b(se|caso)\s+(?:\w+\s+){0,4}$", re.I)
_FUTURO = re.compile(r"\b(assim que|depois que|quando|logo que|at[eé] que|s[oó] depois|para|pra|antes de)\b[^.!?]*$", re.I)
_FEITO = re.compile(r"^(renovei|ativei|liberei|reativei|j[aá]|ativamos|renovamos|liberamos)", re.I)
_PASSADO = re.compile(r"naquel[ea]|na [eé]poca|anterior|antig[oa]|daquele|do m[eê]s passado|/20(1\d|2[0-5])\b", re.I)


def frases_que_afirmam(resposta, regex=None):
    """As frases que AFIRMAM que o acesso foi renovado/liberado. “Ainda NÃO foi liberado”, “assim que confirmar é
    liberado”, “se já foi liberado…”, perguntas e “foi renovado naquela época” não afirmam — e a trava barrava essas
    respostas honestas, trocando tudo por “deixa eu conferir aqui”."""
    regex = regex or AFIRMA_RENOVOU
    out = []
    for f in re.split(r"(?<=[.!?\n])\s*", re.sub(r"[*_~]", "", resposta or "")):
        if not f.strip() or (f.rstrip().endswith("?") and not re.search(r"\b(n[eé]|ok|okay|certo|t[aá]|beleza|viu)\s*\?$", f.rstrip(), re.I)):
            continue
        for m in regex.finditer(f):
            antes = f[:m.start()]
            if _NEGADO.search(antes) or _CONDICAO.search(antes) or _PASSADO.search(f):
                continue
            if _FUTURO.search(antes) and not _FEITO.match(m.group(0).strip()):
                continue
            if re.search(r"\bn[aã]o\b", m.group(0), re.I):
                continue
            out.append(f.strip())
            break
    return out


PAGAMENTO_OK = re.compile(
    r"(j[aá] )?(recebeu|recebemos|recebi|identificou|identificamos|identifiquei|confirmou|confirmamos|confirmei|localizei|localizamos|achei)\s+"
    r"(?:aqui\s+)?(?:o\s+|a\s+|o seu\s+|seu\s+)?(?:pagamento|pix)|(pagamento|pix)\s+(?:de [^.!?\n]{1,14}\s+)?(?:j[aá]\s+)?(?:foi\s+|est[aá]\s+)?"
    r"(recebido|confirmado|aprovado|identificado|localizado|caiu)", re.I)
COMPROVANTE_OK = re.compile(r"recebi\s+(?:aqui\s+)?(?:o\s+|o seu\s+|seu\s+)?comprovante|comprovante\s+(?:j[aá]\s+)?(?:foi\s+|est[aá]\s+)?"
                            r"(recebido|ok|certo|v[aá]lido|aceito|confirmado)", re.I)


def pagamento_inventado(chat, resposta):
    """🧾 A IA vai dizer “recebemos o seu pagamento” (ou “recebi o comprovante, me manda o login”) e só existe um comprovante ANTIGO, ou
    nada? Devolve a mensagem certa, ou "" se está tudo bem."""
    limpo = re.sub(r"[*_~]", "", resposta or "")
    disse_pag, disse_comp = bool(frases_que_afirmam(limpo, PAGAMENTO_OK)), bool(frases_que_afirmam(limpo, COMPROVANTE_OK))
    if not (disse_pag or disse_comp):
        return ""
    tel = _tel_do_chat(chat)
    with _lock:
        d = _ler()
    ag = d.get("aguardando", {}).get(chat) or {}
    corte = time.time() - 35 * 86400
    if chat in d.get("pendentes", {}) or ag.get("comprovante") or _comprovante_da_conversa(chat, 72) or any(
            x.get("ts", 0) > corte and (x.get("chat") == chat or (tel and x.get("tel") == tel))
            and not str(x.get("id") or "").startswith(("transf-", "dono-disse"))
            for x in list(d.get("recebidos", {}).values()) + list(d.get("comprovantes", {}).values())):
        return ""
    import oficiais
    lk = oficiais.ler().get("link_pagamento") or ""
    lk = f" pelo link {lk}" if lk else ""
    if ag.get("antigos"):
        return (f"O comprovante que eu tenho aqui é de *{ag.get('antigo_data')}*, então ele não vale para renovar agora. Para ativar, é só pagar{lk} "
                "e me mandar o comprovante novo, que eu renovo na hora.")
    if disse_comp and not disse_pag:
        import atendimento
        if any(re.search(r"\[(IMAGEM|PDF|ARQUIVO|V[IÍ]DEO|M[IÍ]DIA)", str(m.get("x", "")), re.I) and not re.search(r"TIPO:\s*TELA DE APLICATIVO", str(m.get("x", "")), re.I)
               for m in atendimento._historico(chat)[-40:] if m.get("p") == "cliente"):
            return ""  # recebeu algum arquivo que não deu para ler como comprovante: não é invenção
        lgs = _logins_da_conversa(chat)
        return ("O comprovante ainda não chegou aqui para mim 😕 Pode mandar de novo, como foto ou PDF? Se não conseguir, me diz o *nome completo* de quem fez o "
                "PIX, o *valor* e a *hora*, que eu localizo." + ("" if lgs else " E me manda também o *login* que aparece no aplicativo."))
    return ("Ainda não encontrei o seu pagamento no sistema. Se você já pagou, me manda o *comprovante* do PIX que eu ativo na hora. "
            f"Se ainda não pagou, dá para pagar{lk}.")


def afirmacao_falsa(chat, resposta):
    """🛑 A IA vai dizer que renovou/ativou/liberou, mas o sistema NÃO renovou (ou renovou OUTRO login)? Devolve o
    motivo (texto) ou ""."""
    limpo = re.sub(r"[*_~]", "", resposta or "")
    if not frases_que_afirmam(limpo):  # “foi *renovado*” também conta
        if frases_que_afirmam(limpo, AFIRMA_ATIVO) and not re.search(r"\bn[aã]o\b[^.!?]{0,25}(est[aá]|ficou) (ativ|liberad)", limpo, re.I):
            # “seu acesso está ativo/já pode usar”: só se algum login desta conversa está ativo DE VERDADE no painel
            lgs = _logins_da_conversa(chat)
            if not lgs:
                return ""
            for lg in lgs[:4]:
                try:
                    if float(_consultar_cache(lg).get("exp") or 0) > time.time():
                        return ""
                except Exception:  # noqa: BLE001
                    continue
            return "disse que o acesso está ativo/liberado, mas no painel nenhum login desta conversa está ativo"
        return ""
    reais = renovacoes_reais(chat, 24, painel=True)  # inclui o que o PAINEL mostra (renovado por qualquer caminho)
    if not reais:
        return "disse que renovou/liberou, mas nem o sistema nem o painel mostram renovação para este cliente nas últimas 24 h"
    feitos = {str(lg).lower() for lg, _t, _v in reais if lg}
    # Só conta como “login citado” o que é login de verdade: um login que o cliente mandou nesta conversa, ou um código
    # com número que não seja data/hora. (Antes, *XCloud*, *renovado*, *Juliana* contavam como login e a trava
    # barrava a verdade: “ainda não foi concluída”.)
    conv = {x.lower() for x in _logins_da_conversa(chat)}
    citados = [x for x in re.findall(r"\*([\w.@-]{3,40})\*", resposta or "")
               if x.lower() in conv or (re.search(r"\d", x) and not re.fullmatch(r"[\d/:.-]+", x) and not re.search(r"[a-z]{6,}", x, re.I))]
    if citados and not any(x.lower() in feitos for x in citados):
        return f"disse que renovou {', '.join(citados)}, mas o renovado foi {', '.join(sorted(feitos))}"
    return ""


def confirmar_depois(linha, chat, esperas=(90, 300, 900)):
    """Depois que a trava barrou um “renovei”: confere de novo (sistema + painel) e, se renovou, CONFIRMA ao cliente
    sozinho — ele não fica com o “ainda não” se já foi feito."""
    def rodar():
        for s in esperas:
            time.sleep(s)
            try:
                reais = renovacoes_reais(chat, 6, painel=True)
            except Exception:  # noqa: BLE001
                continue
            if not reais:
                continue
            import linhas
            at = linhas.modulos(linha)[0]
            hist = at._historico(chat)[-6:]
            lg, _t, venc = reais[-1]
            if any(m.get("p") == "bot" and ("Conferi aqui" in str(m.get("x", "")) or (
                    str(lg).lower() in str(m.get("x", "")).lower() and re.search(r"renovad|ativ[oa]|liberad", str(m.get("x", "")), re.I)))
                   for m in hist):
                return  # já confirmou (pelo sistema ou pela Juliana): não repete
            txt = f"Conferi aqui ✅ O login *{lg}* já está renovado" + (f", ativo até *{venc}*" if venc else "") + \
                  ". Se ainda não aparecer no aplicativo, feche e abra de novo. Qualquer coisa, me chama! 😉" + _dica_app(chat, lg)
            try:
                at.enviar(chat, txt)
                at._guardar(chat, "bot", txt, caixa_papel="sistema")
            except Exception as x:  # noqa: BLE001
                print("pagamentos: confirmar depois:", x, flush=True)
            return
    threading.Thread(target=rodar, daemon=True).start()


_DOSSIE_CACHE = {}


def _logins_da_conversa(chat, n=30):
    """Logins que o cliente citou (texto e LOGIN_NA_TELA dos prints) nas últimas mensagens, do mais novo ao mais velho
    (olha a conversa em todos os números: Juliana, 2º número e Paulo)."""
    hist = []
    try:
        import linhas
        for n_l in linhas.lista():
            hist += linhas.modulos(n_l)[0]._historico(chat)[-n:]
        hist.sort(key=lambda m: m.get("t", 0))
        hist = hist[-n:]
    except Exception:  # noqa: BLE001
        try:
            import atendimento
            hist = atendimento._historico(chat)[-n:]
        except Exception:  # noqa: BLE001
            return []
    vistos = []
    for m in reversed(hist):
        if m.get("p") != "cliente":
            continue
        for x in _candidatos_login(_sem_midia(m.get("x", ""))):
            if x.lower() not in [v.lower() for v in vistos]:
                vistos.append(x)
    return vistos[:5]


def dossie(chat):
    """📂 O que o sistema SABE (não o que a IA acha): pagamentos deste telefone, comprovantes desta conversa e os
    logins citados, conferidos no painel agora. Vai para a Juliana e para o auditor em toda resposta."""
    tel = _tel_do_chat(chat)
    partes = []
    with _lock:
        d = _ler()
    hm = lambda t: time.strftime("%d/%m %H:%M", time.localtime(t))  # noqa: E731
    pags = sorted([r for r in d.get("recebidos", {}).values() if (tel and r.get("tel") == tel) or r.get("chat") == chat],
                  key=lambda r: -r.get("ts", 0))[:4]
    if pags:
        partes.append("PAGAMENTOS DESTE CLIENTE: " + "; ".join(
            f"{hm(r['ts'])} R$ {r.get('valor') or '?'} → " + (f"renovou {r['login']} (até {r.get('vencimento')})"
                                                          if r.get("situacao") == "renovado" else
                                                          f"{r.get('situacao')}" + (f" ({r['login']})" if r.get("login") else ""))
            for r in pags))
    comps = sorted([c for c in d.get("comprovantes", {}).values() if c.get("chat") == chat and c.get("ts", 0) > time.time() - 7 * 86400],
                   key=lambda c: -c["ts"])[:3]
    outro = next((x.get("pagador") for x in pags + comps if x.get("pagador") and _primeiro_nome(x["pagador"])
                  and not _nome_para(chat, x["pagador"])), "")
    if outro:
        partes.append(f"QUEM PAGOU FOI OUTRA PESSOA ({outro}): NÃO chame o cliente por esse nome")
    ag = d.get("aguardando", {}).get(chat) or {}
    if comps or ag.get("comprovante"):
        itens = [f"{hm(c['ts'])} R$ {c.get('valor')} ({c.get('data')}) usado em {(c.get('corrigido') or {}).get('para') or c.get('login')}"
                 for c in comps]
        if ag.get("comprovante"):
            itens.append(f"R$ {ag['comprovante'].get('valor')} ({ag['comprovante'].get('data')}) GUARDADO, esperando o login")
        partes.append("COMPROVANTES DESTA CONVERSA: " + "; ".join(itens))
    logins = _logins_da_conversa(chat)
    if logins:
        import painel_api
        conf = []
        for lg in logins[:4]:
            k = lg.lower()
            hit = _DOSSIE_CACHE.get(k)
            if not hit or time.time() - hit[0] > 120:
                try:
                    hit = (time.time(), _consultar_cache(lg))
                except painel_api.ErroPainel as e:
                    hit = (time.time(), {"erro": "NÃO EXISTE no painel" if e.nao_encontrado else "painel não respondeu"})
                except Exception:  # noqa: BLE001
                    hit = (time.time(), {"erro": "painel não respondeu"})
                _DOSSIE_CACHE[k] = hit
            inf = hit[1]
            if inf.get("erro"):
                conf.append(f"{lg}: {inf['erro']}")
                continue
            dias = (float(inf.get("exp") or 0) - time.time()) / 86400
            estado = ("VENCIDO" if dias <= 0 else f"ativo por só mais {dias:.0f} dia(s) — provável login novo gerado pelo app "
                      "ou teste: PRECISA ser renovado com o pagamento" if dias < 5 else "ATIVO de verdade")
            conf.append(f"{lg}: vence {inf.get('vencimento')} ({estado})")
        partes.append("LOGINS QUE O CLIENTE CITOU, CONFERIDOS NO PAINEL AGORA (o primeiro é o mais recente): " + "; ".join(conf))
    feitas = renovacoes_reais(chat, 24, painel=True)
    partes.append("RENOVAÇÕES FEITAS NAS ÚLTIMAS 24 H (sistema, Paulo, dono ou painel): " +
                  ("; ".join(f"{lg} às {hm(t)}" + (f" (ativo até {v})" if v else "") for lg, t, v in feitas)
                   + " — JÁ FOI FEITO: se o cliente PERGUNTAR, confirme que está renovado (não diga que ainda vai fazer); "
                     "se ele só agradecer ou voltar a conversar, NÃO repita a confirmação"
                   if feitas else "NENHUMA — então NUNCA diga que renovou, ativou ou liberou"))
    return "📂 DOSSIÊ DO SISTEMA (fatos; confie nisto e não no que você acha): " + " | ".join(partes)


def estado_conversa(chat, horas=48):
    """O que o sistema JÁ SABE do pagamento desta conversa (para a Juliana nunca pedir de novo o que já recebeu)."""
    partes = []
    with _lock:
        d = _ler()
    ag = d.get("aguardando", {}).get(chat) or {}
    hm = lambda t: time.strftime("%H:%M", time.localtime(t))  # noqa: E731
    if ag.get("comprovante") and ag.get("conferindo"):
        partes.append(f"o comprovante JÁ FOI RECEBIDO (R$ {ag['comprovante'].get('valor')}) e está COM O RESPONSÁVEL para "
                      f"conferir ({ag['conferindo']['motivo']}) desde {time.strftime('%H:%M', time.localtime(ag['conferindo']['ts']))}"
                      " — NÃO peça de novo e NÃO diga que renovou; diga que o responsável já está finalizando")
    elif ag.get("comprovante"):
        c = ag["comprovante"]
        partes.append(f"o comprovante JÁ FOI RECEBIDO (R$ {c.get('valor')}, {c.get('data') or '?'}) e está guardado; falta só "
                      "o login (usuário) certo do aplicativo — NÃO peça o comprovante de novo")
    elif ag.get("ts") and ag.get("login"):
        partes.append(f"o cliente informou o login {ag['login']} e ainda falta o comprovante")
    rec = _renovacao_recente(chat, horas)
    if rec:
        txt = (f"às {hm(rec['ts'])} o login {rec['login']} FOI RENOVADO com o pagamento deste cliente "
               f"({'comprovante' if rec['fonte'] == 'comprovante' else 'PIX do FastFlow'}, R$ {rec.get('valor') or '?'})")
        if rec.get("corrigido"):
            txt += f"; depois foi CORRIGIDO para o login {rec['corrigido']['para']} às {hm(rec['corrigido']['ts'])}"
        else:
            txt += ("; se o cliente disser que esse login não é o dele, peça só o login certo (o comprovante já foi "
                    "recebido) — o sistema renova o certo com o mesmo pagamento")
        partes.append(txt)
    usados = [c for c in d.get("comprovantes", {}).values() if c.get("chat") == chat and c.get("ts", 0) > time.time() - horas * 3600
              and c.get("login") == "(acesso novo)"]
    if usados:
        partes.append("o comprovante já foi usado para criar um acesso novo")
    return ("MEMÓRIA DO PAGAMENTO DESTA CONVERSA (confirmado pelo sistema): " + "; ".join(partes) + ".") if partes else ""


PAGOU_FORTE = re.compile(r"pagu|j[aá] pag|pagamento|comprovante|\bpix\b|transferi|depositei|mandei o valor", re.I)
EM_DIA = re.compile(r"em dia|(est[aá]|t[aá]|tudo) pag[oa]|pago at[eé]|n[aã]o (est[aá] |t[aá] )?vencid|ainda tem dias|"
                    r"n[aã]o venceu|(est[aá]|t[aá]) ativ|tenho (\d+ )?dias", re.I)
TECNICO = re.compile(r"n[aã]o (carrega|abre|funciona|entra|conecta|aparece|passa|roda|pega)|tela preta|trav|congel|"
                     r"carregando|\blista\b|canais? (n[aã]o|sumi|fora|parad)|sem sinal|\berro\b|buffer|lent|"
                     r"caiu o sinal|parou|fora do ar|desconect|instabil", re.I)
APP_NOVO = re.compile(r"app (novo|oficial)|aplicativo novo|\bbaix|instal|outro app|trocar (de )?app|"
                      r"n[aã]o (consigo|to conseguindo|t[oô] conseguindo|estou conseguindo) (entrar|usar|assistir|abrir)", re.I)
PEDE_RENOVAR = re.compile(r"renov|mais (um|1|uns|outro) m[eê]s|pr[oó]ximo m[eê]s|adiant|antecip|mais telas?|"
                          r"\bliber|\bativ[ae]r?\b|n[aã]o (liberou|ativou|renovou|caiu)", re.I)


def _ativo(info, folga_h=5 * 24):
    """Ativo DE VERDADE: vence daqui a 5+ dias. Um login novo, que o app gera sozinho ao reinstalar (ou um teste), vem
    com pouco tempo e NÃO conta como ativo: ele precisa ser renovado com o pagamento."""
    try:
        return bool(info) and float(info.get("exp") or 0) > time.time() + folga_h * 3600
    except (TypeError, ValueError):
        return False


def _dias_plano(valor):
    meses = plano_para_valor(valor)[0]
    return round(float(meses) * 30) if meses else None


def _fato(chat, texto, horas=6):
    """Um fato para a IA desta conversa (vale algumas horas): entra no FATO DO SISTEMA da próxima resposta."""
    with _lock:
        d = _ler()
        d.setdefault("fatos", {})[chat] = {"x": texto, "ts": time.time(), "ate": time.time() + horas * 3600}
        d["fatos"] = {c: f for c, f in d["fatos"].items() if f.get("ate", 0) > time.time()}
        _salvar(d)


def _link_pagamento_txt():
    try:
        import oficiais
        lk = oficiais.ler().get("link_pagamento") or ""
    except Exception:  # noqa: BLE001
        lk = ""
    return (f" Se ele ainda não pagou este mês (ou pedir para renovar / o link), mande o LINK DE PAGAMENTO oficial {lk} "
            "na mesma resposta e diga que, depois de pagar, é só mandar o comprovante novo e o login.") if lk else ""


def _responder_antigo(chat, login, data, texto=""):
    """“Esse comprovante é de 10/05/2024”: quem diz é o SISTEMA (a IA agradecia o comprovante velho e pedia o login). Na 1ª
    e na 2ª vez, mensagem pronta; na 3ª, o Paulo. Devolve o texto ou "" (a IA responde com o fato)."""
    if fala_de_estorno(texto):
        return ""  # pediu estorno: não é hora de mandar link de pagamento
    import oficiais
    with _lock:
        d = _ler()
        ag = d.setdefault("aguardando", {}).setdefault(chat, {"tel": _tel_do_chat(chat), "texto": "", "ts": time.time()})
        n = ag["antigos"] = int(ag.get("antigos") or 0) + 1
        ag["antigo_data"] = str(data).split()[0]
        ag["ts"] = time.time()
        _salvar(d)
    lk = oficiais.ler().get("link_pagamento") or ""
    if n > 2:
        try:
            import auditor
            auditor.sinal(_linha_do_chat(chat), chat, f"cliente já mandou {n} vezes um comprovante antigo ({data}) dizendo que é "
                          "de agora", "nao_resolvido", login=login or "")
        except Exception as x:  # noqa: BLE001
            print("pagamentos: auditor (antigo):", x, flush=True)
        return ""
    return _texto("pag_comprovante_antigo" if n == 1 else "pag_comprovante_antigo_de_novo", None, "", login=login or "", data=str(data).split()[0],
                  link=f" pelo link {lk}" if lk else "", falta="" if login else " e o seu *login*")


def _comprovante_antigo(chat, login, info, c, texto=""):
    """O cliente mandou um comprovante de outro mês/ano (ex.: 2024). Não renova de novo. Compara com o vencimento:
    - acesso ativo → diz que está ativo (o problema é técnico);
    - venceu ANTES do que esse pagamento cobria → possível corte antes do tempo: o auditor/dono confere;
    - venceu no prazo normal → era de uma renovação anterior: pede o comprovante do pagamento novo, se houver.
    Devolve "" (a IA responde com o fato) ou None (segue o fluxo normal)."""
    data = c.get("data") or time.strftime("%d/%m/%Y", time.localtime(c["ts"]))
    dias = _dias_plano(c.get("valor"))
    cobre_ate = c["ts"] + dias * 86400 if dias else None
    tel = _tel_do_chat(chat) or chat
    if not login or not info:
        _fato(chat, f"COMPROVANTE ANTIGO: o comprovante que o cliente mandou é de {data} (não é deste período). Ele não "
                    "renova de novo. Diga a data com gentileza." + _link_pagamento_txt()
                    + " Peça o login só UMA vez (se ele ainda não mandou); não repita a mesma mensagem. NUNCA diga que "
                      "recebeu o pagamento nem que vai ativar com este comprovante.")
        _guardar_aguardando(chat, None, "", None)
        return _responder_antigo(chat, None, data, texto)
    venc = info.get("vencimento")
    exp = float(info.get("exp") or 0)
    if _ativo(info):
        _fato(chat, f"COMPROVANTE ANTIGO de {data}, de uma renovação anterior. O acesso {login} está ATIVO até {venc}: não "
                    "é pagamento. Diga isso e oriente a parte técnica (fechar e abrir o app, atualizar/recarregar, "
                    "reiniciar roteador e aparelho).")
        return ""
    if cobre_ate and exp and cobre_ate > exp + 2 * 86400 and cobre_ate > time.time():
        quando = time.strftime("%d/%m/%Y", time.localtime(cobre_ate))
        _fato(chat, f"COMPROVANTE de {data} (R$ {c.get('valor'):g}) deveria cobrir até {quando}, mas o acesso {login} "
                    f"venceu em {venc}: POSSÍVEL CORTE ANTES DO TEMPO. Não prometa nada nem renove: diga que você viu a "
                    "diferença e que a auditoria já está conferindo para resolver hoje.")
        _relatar(f"⏱️ possível corte antes do tempo: {login} (+{tel}) mandou comprovante de {data} (R$ {c.get('valor'):g}, "
                 f"cobriria até {quando}) e o acesso venceu em {venc}. Confira.", "precisa", f"corte-{chat}")
        try:
            import auditor
            auditor.sinal(1, chat, f"comprovante de {data} cobriria até {quando}; venceu em {venc}", "corte_cedo",
                          login=login)
        except Exception as x:  # noqa: BLE001
            print("pagamentos: auditor:", x, flush=True)
        return ""
    _fato(chat, f"COMPROVANTE ANTIGO de {data}: é de uma renovação anterior (o acesso {login} venceu em {venc}, dentro do "
                "prazo daquele pagamento). Não renova de novo. Diga a data com gentileza e, se ele pagou agora, peça o "
                "comprovante DESTE pagamento (com a data de hoje ou dos últimos dias). NUNCA diga que vai ativar com este."
          + _link_pagamento_txt())
    _guardar_aguardando(chat, login, "", None)
    return _responder_antigo(chat, login, data, texto)


def _guardar_aguardando(chat, login, texto, comprovante):
    with _lock:
        d = _ler()
        ant = d.setdefault("aguardando", {}).get(chat) or {}
        d["aguardando"][chat] = {**ant, "login": login or ant.get("login"), "tel": _tel_do_chat(chat),
                                 "texto": (ant.get("texto", "") + "\n" + texto)[-1500:], "ts": time.time(),
                                 "comprovante": comprovante or ant.get("comprovante")}
        if comprovante and ant.get("comprovante") and _impressao(comprovante) != _impressao(ant["comprovante"]):
            d["aguardando"][chat].pop("conferindo", None)  # comprovante NOVO: confere de novo
        _salvar(d)
    if login:
        import atendimento
        atendimento.lembrar_login(chat, login)


def _conciliar(pag, login):
    """FastFlow avisou um pagamento: ele é de uma renovação que já fiz pelo comprovante? (mesmo login, telefone ou
    pagador, mesmo valor, até 3 dias). Se sim, NÃO renova de novo. Devolve o registro do comprovante ou None."""
    tel = _tel(pag.get("telefone"))
    with _lock:
        d = _ler()
        abertos = [(k, x) for k, x in d.get("comprovantes", {}).items()
                   if not x.get("conciliado") and time.time() - x["ts"] < 3 * 86400 and x.get("valor") == pag.get("valor")]
        cands = [(k, x) for k, x in abertos if (login and x["login"].lower() == str(login).lower()) or (tel and x.get("tel") == tel)
                 or (_mesmo_pix(pag, x) and not _tel_de_outra_conversa(tel, x.get("chat") or ""))]
        if len(cands) != 1:
            return None
        k, x = cands[0]
        d["comprovantes"][k]["conciliado"] = pag["id"]
        _salvar(d)
    return x


def comprovantes_sem_fastflow():
    """Renovações por comprovante cujo pagamento não apareceu no FastFlow em 24 h (vão para o resumo)."""
    with _lock:
        d = _ler()
        out = []
        for k, x in d.get("comprovantes", {}).items():
            if not x.get("conciliado") and 86400 < time.time() - x["ts"] < 4 * 86400 and not x.get("cobrado") \
                    and x.get("meu_pix") is not False:  # pago a outro revendedor: o FastFlow nunca vai ver
                x["cobrado"] = time.time()
                out.append(x)
        if out:
            _salvar(d)
    for x in out:
        _relatar(f"🧾 {x['login']} foi renovado pelo comprovante (R$ {x['valor']:g}, {x.get('data')}, pagador "
                 f"{x.get('pagador') or '?'}, id {x.get('id') or '?'}) e o aviso desse pagamento NÃO chegou no Telegram em 24 h. "
                 "Confira no banco.", "precisa", f"conc-{x['login']}")
    return out


def fato_para_ia(chat):
    """Para a IA do atendimento: o pagamento deste cliente já foi confirmado e renovado? (diz logo que está ativo)."""
    tel = _tel_do_chat(chat)
    try:
        import atendimento
        sabido = (atendimento._ler_estado().get("logins", {}).get(chat) or "").lower()
    except Exception:  # noqa: BLE001
        sabido = ""
    with _lock:
        fat = (_ler().get("fatos", {}).get(chat) or {})
    extra = f"FATO DO SISTEMA (confirmado agora): {fat['x']}" if fat.get("ate", 0) > time.time() else ""
    try:
        mem = estado_conversa(chat)
    except Exception as x:  # noqa: BLE001
        print("pagamentos: memória:", x, flush=True)
        mem = ""
    if mem:
        extra = (extra + " " if extra else "") + mem
    try:
        dos = dossie(chat)
    except Exception as x:  # noqa: BLE001
        print("pagamentos: dossiê:", x, flush=True)
        dos = ""
    if dos:
        extra = (extra + " " if extra else "") + dos
    with _lock:
        d = _ler()
        rec = [x for x in d.get("recebidos", {}).values() if x["situacao"] == "renovado" and time.time() - x["ts"] < 2 * 86400
               and x.get("login")
               and ((tel and x.get("tel") == tel) or x.get("chat") == chat or (sabido and (x.get("login") or "").lower() == sabido))]
        if not rec:
            return extra
        x = max(rec, key=lambda r: r["ts"])
        novo = not x.get("avisado")
        if novo:
            d["recebidos"][str(x["id"])]["avisado"] = True
            d["recebidos"][str(x["id"])]["chat"] = chat
            _salvar(d)
    v = f"R$ {x['valor']:.2f}".replace(".", ",") if isinstance(x.get("valor"), (int, float)) else "do cliente"
    return (f"FATO DO SISTEMA (confirmado): o pagamento {v} recebido em "
            f"{time.strftime('%d/%m %H:%M', time.localtime(x['ts']))} renovou o login {x['login']} (vence {x.get('vencimento')}). "
            + ("Se o cliente ainda não sabe, conte isso. " if novo else "")
            + f"ATENÇÃO: isso vale SÓ para o login {x['login']}. Se o cliente está usando OUTRO login (reinstalou o app e "
            "apareceu um usuário novo, ou mandou outro login), NÃO diga que está renovado: o sistema renova o login novo "
            "com esse mesmo pagamento quando ele mandar o login (ou print da tela)." + (" " + extra if extra else ""))


def _casar_aguardando(pag):
    """Pagamento novo SEM login: algum cliente já mandou o login esperando este pagamento? (telefone ou nome)"""
    with _lock:
        ag = {c: x for c, x in _ler().get("aguardando", {}).items() if time.time() - x["ts"] < 2 * 86400}
    tel = _tel(pag.get("telefone"))
    cands = [(c, x) for c, x in ag.items() if tel and (x.get("tel") or _tel_do_chat(c)) == tel]
    if not cands:
        try:
            import atendimento
            nomes = atendimento._ler_estado().get("nomes", {})
        except Exception:  # noqa: BLE001
            nomes = {}
        cands = [(c, x) for c, x in ag.items() if _nome_bate(pag.get("pagador"), x.get("texto", "") + " " + nomes.get(c, ""))
                 and not _tel_de_outra_conversa(tel, c)]
    return cands[0] if len(cands) == 1 else (None, None)


def _lembrar_app_oficial(chat, texto):
    """📲 O cliente usa o app ANTIGO e ele parou: a saída é instalar o oficial, sempre. (Mandou o print do erro 503 do app velho e o
    atendimento foi “verificar o servidor com o responsável”, com o cliente esperando à toa.)"""
    import atendimento
    import oficiais
    of = oficiais.ler()
    velhos = _velhos(of)
    if not of["app"] or not velhos or _pedi_antigo(chat):
        return
    falas = [str(m.get("x", "")) for m in atendimento._historico(chat)[-14:] if m.get("p") == "cliente"] + [texto or ""]
    tudo = _sa(" \n ".join(falas))
    velho = next((v for v in velhos if re.search(r"\b" + re.escape(_sa(v)) + r"\b", tudo)), "")
    if not velho or re.search(r"\b" + re.escape(_sa(of["app"])) + r"\b", _sa(_sem_midia(texto))) or not re.search(
            r"parou|nao (funciona|abre|entra|carrega|pega|vai)|erro|tela preta|trav|suportad|desatualiz|antig|velh", tudo):
        return
    dev = f" (desenvolvedor {of['desenvolvedor']})" if of.get("desenvolvedor") else ""
    velho = "aplicativo da foto (outro app)" if velho.startswith("app_na_tela") else velho.title()
    _fato(chat, f"APP ANTIGO: o cliente usa o {velho}, que NÃO funciona mais; qualquer erro nele (tela preta, código 503, lista que não "
                f"carrega) é por isso. Não adianta reiniciar, conferir servidor nem chamar o responsável. Diga AGORA: 1) instale o {of['app']}{dev}; "
                "2) abra e me mande o número do login que aparece nele. Depois o sistema passa os dias que ele ainda tem, sem cobrar. NÃO mande "
                "usar o login antigo no app novo e não escreva [[DONO]] nem [[HUMANO]] por causa disso.")


def _resposta_ao_sugerido(chat, texto):
    """“O login do app antigo é o 98455614?” → “sim”: passa os dias. “não”: esquece a sugestão (e pede o certo)."""
    with _lock:
        ag = dict(_ler().get("aguardando", {}).get(chat) or {})
    velho, t = ag.get("antigo_sugerido"), _sem_midia(texto).strip()
    if not velho or not ag.get("login") or not _pedi_antigo(chat):
        return None
    if _SIM.match(t) or velho.lower() in [x.lower() for x in _candidatos_login(t)]:
        msg, motivo = transferir_dias(chat, velho, ag["login"], confirmado=True)
        if msg:
            return msg
        print("pagamentos: sugestão do login antigo:", motivo, flush=True)
    elif not _NAO.match(t):
        return None
    with _lock:
        d = _ler()
        if chat in d.get("aguardando", {}):
            d["aguardando"][chat]["antigo_sugerido"] = ""
            _salvar(d)
    return None if _candidatos_login(t) else _texto("pag_troca_pedir_antigo", None, "", login=ag["login"])


def atender_cliente(chat, texto):
    """MODO PASSIVO: o cliente chamou dizendo que pagou. Acha o pagamento pelo telefone (ou login citado) e responde.
    Devolve a resposta ao cliente, ou None (segue o atendimento normal)."""
    if not texto:
        return None
    troca = _trocar_para_unitv(chat, texto)
    if troca:
        return troca
    _lembrar_app_oficial(chat, texto)
    sug = _resposta_ao_sugerido(chat, texto)
    if sug:
        return sug
    import painel_api
    import rotinas
    p = _achar_pagamento(chat, texto)
    if not p:
        return _sem_pagamento(chat, texto)
    # sem a palavra “paguei”: só entra se há pagamento SEM LOGIN deste telefone e a mensagem traz um login (ou é TV)
    if not PAGOU.search(_sem_midia(texto)) and not ATIVAR.search(_sem_midia(texto)) and not _ler_comprovante(texto) and not TROCA.search(
            _sem_midia(texto)) and not _login_novo_explicito(chat, texto) and not (
            p["situacao"] == "sem_login" and (_candidatos_login(_sem_midia(texto)) or TV.search(_sem_midia(texto)))) and not (
            p["situacao"] == "renovado" and not p.get("avisado") and p.get("login") and p["login"].lower() in texto.lower()) and not (
            p["situacao"] == "sem_login" and _nome_bate(p.get("pagador"), texto)):  # “foi no nome de Fulano de Tal”
        return None
    with _lock:
        d = _ler()
        if str(p["id"]) in d.get("recebidos", {}):
            d["recebidos"][str(p["id"])]["chat"] = chat  # para avisar o cliente se você completar pelo Telegram
            _salvar(d)
    nome = _nome_para(chat, p.get("pagador"))
    valor = f"R$ {p['valor']:.2f}".replace(".", ",") if p.get("valor") else "seu pagamento"
    if p["situacao"] == "renovado" and p.get("login") and _login_final(p["login"]) != p["login"]:
        p = dict(p, login=_login_final(p["login"]), vencimento=None)  # os dias já estão no login do app novo: é dele que se fala
    if p["situacao"] == "renovado" and p.get("login"):
        login_b, info_b = _login_conhecido(chat, texto, evitar=p["login"])
        if login_b and login_b.lower() != p["login"].lower() and (TROCA.search(_sem_midia(texto)) or not _ativo(info_b)):
            # 🔁 o cliente manda OUTRO login (ex.: reinstalou e o app gerou um novo): renova o que ele usa
            corr = _corrigir_login(chat, login_b, info_b, texto)
            if corr:
                return corr
        venc = p.get("vencimento")
        try:  # validade atual (o painel é a fonte da verdade)
            venc = painel_api.consultar(p["login"])["vencimento"] or venc
        except Exception:  # noqa: BLE001
            pass
        import atendimento
        atendimento.lembrar_login(chat, p["login"], p.get("telefone"))
        sm = _sem_midia(texto)
        ja_disse = any(m.get("p") == "bot" and p["login"].lower() in str(m.get("x", "")).lower()
                       and re.search(r"renovad|v[aá]lid|vale at[eé]|ativo at[eé]", str(m.get("x", "")), re.I)
                       for m in atendimento._historico(chat)[-8:])
        status_q = re.search(r"\b(foi|caiu|renov|liber|ativ|confirm|deu certo|compens|entrou)", sm, re.I)
        if ja_disse and "?" not in sm and re.search(r"\b(obrigad[oa]|valeu|vlw|obg|show|top|perfeito|beleza|funcionou|deu certo)\b", sm, re.I) and not \
                re.search(r"\bn[aã]o\b", sm, re.I):
            status_q = None  # está agradecendo, não perguntando
        if TECNICO.search(sm) or APP_NOVO.search(sm) or (ja_disse and not status_q):
            # “o app parou, posso baixar o novo?” depois da renovação: a mensagem pronta repetia “já foi renovado”
            # duas vezes e ignorava a pergunta. A IA responde, sabendo o que já foi feito.
            import app_certo
            import oficiais
            of = oficiais.ler()
            _fato(chat, f"JÁ FEITO: o pagamento de {valor} renovou o login {p['login']} até {venc} (o cliente já foi "
                        "avisado; não repita a confirmação). Responda a pergunta dele agora."
                        + (" Se ele disser que o app não abre ou não funciona, escreva [[TROCAR_APP]] numa linha sozinha: o sistema resolve." if app_certo.tem_lista() else
                           f" Se o app que ele usa parou ou ele quer o app novo: oriente instalar o {of['app']}"
                           + (f" (desenvolvedor {of['desenvolvedor']})" if of.get("desenvolvedor") else "")
                           + " e mandar o login que aparece nele; o sistema passa os dias para o login novo, sem cobrar."
                           if of.get("app") else ""))
            return None
        telas = p.get("telas")
        with _lock:
            d = _ler()
            if str(p["id"]) in d.get("recebidos", {}):
                d["recebidos"][str(p["id"])]["avisado"] = True
                _salvar(d)
        return _ja_renovado(chat, nome, valor, p["login"], venc,
                      telas=f" ({telas} tela{'s' if str(telas) != '1' else ''})" if telas else "")
    if p["situacao"] == "renovado":  # o seu sistema renovou, mas o aviso não trouxe um login que o painel reconheça
        _fato(chat, f"PAGAMENTO RECEBIDO ({valor}) e JÁ RENOVADO pelo sistema. Não peça comprovante nem pagamento. Pergunte só qual é o "
                    "login que ele usa, para confirmar a validade.")
        return None
    if p["situacao"] == "conferir" and p.get("login"):
        try:
            info_c = painel_api.consultar(p["login"])
        except painel_api.ErroPainel:
            info_c = {}
        if _cobre(p, info_c.get("exp")):
            with _lock:
                d = _ler()
                if p["id"] in d.get("recebidos", {}):
                    d["recebidos"][p["id"]].update(situacao="renovado", origem="sistema", vencimento=info_c.get("vencimento"), avisado=True)
                    _salvar(d)
            return _ja_renovado(chat, nome, valor, p["login"], info_c.get("vencimento"))
    if p["situacao"] == "sem_login":
        with _lock:
            d = _ler()
            d["pendentes"][chat] = {**{k: p.get(k) for k in ("id", "telefone", "valor", "pagador")}, "ts": time.time(),
                                    "tentativas": 0}
            _salvar(d)
        ag = d.get("aguardando", {}).get(chat) or {}
        cands = _candidatos_login(_sem_midia(texto))
        if ag.get("login") and cands and not any(_existe(x) for x in cands[:3]):
            cands = []  # nenhum número desta mensagem é login, e o login ele já tinha mandado: vale o guardado
        if cands or (TV.search(_sem_midia(texto)) and not ag.get("login")):
            return concluir_pendente(chat, texto)
        if ag.get("login") and time.time() - ag.get("ts", 0) < 2 * 86400:  # o login ele já mandou antes: não pede de novo
            return concluir_pendente(chat, ag["login"])
        return _texto("pag_pedir_login", None, nome, valor=valor)
    _relatar(f"#{p['id']}: o cliente {p.get('login') or ''} (+{p.get('telefone')}) chamou dizendo que pagou, e "
             + (f"o Status do aviso veio como “{p.get('status') or '(vazio)'}”. Renove: /pagamentos login {p['id']} {p.get('login') or 'LOGIN'}"
                if p["situacao"] == "conferir" else "a renovação automática tinha falhado. Renove manualmente."),
             "precisa", f"ren-{p['id']}")
    return _texto("pag_liberando", None, nome, valor=valor, login=p.get("login"))


def pendente(chat):
    vale = lambda p: p and time.time() - p.get("ts", 0) < 3 * 86400  # noqa: E731
    pend = _ler().get("pendentes", {})
    p = pend.get(chat)
    if vale(p):
        return p
    tel = _tel_do_chat(chat)
    k = next((k for k, x in pend.items() if tel and vale(x) and _tel(x.get("telefone")) == tel), None)
    if not k:
        return None
    with _lock:  # perguntei pelo telefone, ele respondeu por outra identificação do WhatsApp: é a mesma pessoa
        d = _ler()
        if k in d.get("pendentes", {}):
            d["pendentes"][chat] = d["pendentes"].pop(k)
            _salvar(d)
    return pend[k]


def _primeiro_nome(nome):
    n = (nome or "").strip().split(" ")[0].capitalize()
    return n if n and not any(c.isdigit() for c in n) else ""


def _nome_para(chat, pagador):
    """O nome para chamar o CLIENTE. Quem pagou pode ser outra pessoa (a Sandra ouviu “Regina, recebi seu PIX”): se o nome do WhatsApp
    não bate com o do pagador, não chama por nome nenhum."""
    p1 = _primeiro_nome(pagador)
    if not p1 or not chat:
        return p1
    try:
        import linhas
        contato = next((x for x in ((linhas.modulos(n)[0]._ler_estado().get("nomes") or {}).get(chat) for n in linhas.lista()) if x), "")
    except Exception:  # noqa: BLE001
        contato = ""
    pal = re.findall(r"[a-z]{2,}", _sa(contato))
    return p1 if not pal or _sa(p1) in pal else ""


RETENTAR_MIN = (3, 15, 60)  # falha técnica na renovação: tenta de novo sozinho (madrugada não espera você acordar)


def _retentar(login, pag, chat, exp_antes, passo=0):
    """Nova tentativa de renovar após falha TÉCNICA. Se o vencimento já mudou (você renovou à mão), não renova de novo."""
    import painel_api
    import rotinas
    if passo >= len(RETENTAR_MIN):
        _relatar(f"#{pag['id']} · {login}: a renovação automática falhou {len(RETENTAR_MIN) + 1} vezes. Renove manualmente.",
                 "precisa", f"ren-{pag['id']}")
        return

    def depois():
        try:
            info = painel_api.consultar(login)
            if exp_antes and info.get("exp") and info["exp"] > exp_antes:
                _relatar(f"#{pag['id']} · {login}: já estava renovado por fora até {info['vencimento']}; não renovei de novo.",
                         "info", f"ren-{pag['id']}")
                return
            if exp_antes is None and _cobre(pag, info.get("exp")):  # não sei como estava antes, e o painel já mostra estes dias
                _registrar(pag, login, "conferir", info.get("vencimento"))
                _relatar(f"❓ #{pag['id']} · {login}: o painel voltou e já mostra vencimento em {info['vencimento']}. Não renovei para não dar "
                         f"dias em dobro. Se faltou: /pagamentos login {pag['id']} {login}", "precisa", f"ren-{pag['id']}")
                return
            msg, resumo, ok = liberar(login, pag, info, chat=chat, retentativa=True)
        except painel_api.ErroPainel as e:
            msg, resumo, ok = None, str(e), False
        if ok:
            enviado = ""
            if chat and msg and avisar_ativo():
                enviado = " · " + _avisar_cliente(msg, tel=pag.get("telefone") or "", chat=chat)[0]
            _relatar(f"#{pag['id']} · {login}: deu certo na nova tentativa — {resumo}{enviado}", "ok", f"ren-{pag['id']}")
            return
        print(f"pagamentos: nova tentativa {passo + 1} falhou ({login}): {resumo[:160]}", flush=True)
        _retentar(login, pag, chat, exp_antes, passo + 1)
    t = threading.Timer(RETENTAR_MIN[passo] * 60, depois)
    t.daemon = True
    t.start()


def _pediu_o_dinheiro(chat):
    """O cliente insistiu no estorno deste atendimento: nada renova sozinho com o pagamento dele."""
    if not chat:
        return False
    try:
        import saida
        return saida.quer_dinheiro(chat)
    except Exception:  # noqa: BLE001
        return False


def marcar_estornado(chat):
    """Você devolveu o dinheiro: os pagamentos deste cliente nunca mais valem para renovar."""
    tel = _tel_do_chat(chat)
    comp = None
    try:
        comp = _comprovante_da_conversa(chat, 24 * ATRASO_MAX)
    except Exception:  # noqa: BLE001
        pass
    with _lock:
        d = _ler()
        ag = d.get("aguardando", {}).pop(chat, None) or {}
        for c in (comp, ag.get("comprovante")):
            if c:
                d.setdefault("comprovantes", {}).setdefault(_impressao(c), {
                    "login": "(estornado)", "chat": chat, "valor": c.get("valor"), "tel": tel, "pagador": c.get("pagador"),
                    "data": c.get("data"), "id": c.get("id"), "ts": time.time(), "conciliado": True})["estornado"] = time.time()
        for r in d.get("recebidos", {}).values():
            if (r.get("chat") == chat or (tel and r.get("tel") == tel)) and time.time() - r.get("ts", 0) < 40 * 86400:
                r["estornado"] = time.time()
                if r.get("situacao") in ("sem_login", "falhou"):
                    r["situacao"] = "estornado"
        d.get("pendentes", {}).pop(chat, None)
        _salvar(d)


def liberar(login, pag, ja_conferido=None, chat=None, retentativa=False, dono=False):
    """Confere/renova um login para um pagamento. Devolve (mensagem_cliente, resumo_para_voce, ok)."""
    nome = _nome_para(chat, pag.get("pagador"))
    import painel_api
    if not dono and _pediu_o_dinheiro(chat):  # 💸 pediu (e insistiu) no estorno: quem decide é você
        return None, "o cliente pediu ESTORNO deste pagamento: não renovei (decida no 🕵️ caso)", False
    import app_certo
    if not dono and app_certo.errado(login):  # 📲 este login só apareceu em print de OUTRO app: nunca ativa o que não funciona
        _registrar(pag, None, "sem_login")
        return (_texto("app_errado_pago", pag, nome, visual=app_certo.visual()),
                f"o login {login} é de outro app (em manutenção): não ativei; pedi para baixar o oficial e mandar o login dele", False)
    if ja_conferido:
        _anotar_exp(login, ja_conferido)
    if not dono and not retentativa:
        with _lock:
            rec_a = dict(_ler().get("recebidos", {}).get(str(pag.get("id"))) or {})
        inf_a = (ja_conferido or painel_api.consultar(login)) if rec_a.get("status") else {}
        if rec_a.get("status") and _ja_aplicado(dict(rec_a, valor=pag.get("valor")), inf_a):
            # o login só chegou agora, mas o painel já mostra os dias deste pagamento (você renovou à mão?): não soma de novo
            _registrar(dict(pag, **{k: rec_a[k] for k in ("gateway", "data", "status") if rec_a.get(k)}), login, "renovado",
                       inf_a.get("vencimento"), inf_a.get("telas"))
            _relatar(f"❓ #{pag['id']} · {login}: o painel já mostrava vencimento em {inf_a.get('vencimento')}, então não renovei de novo. "
                     "Se o cliente pagou adiantado e faltou somar, renove pelo 📋 Status.", "precisa", f"ren-{pag['id']}")
            return (_texto("pag_confirmado", pag, nome, login=login, vencimento=inf_a.get("vencimento"),
                           valor=f"R$ {pag['valor']:.2f}".replace(".", ",") if pag.get("valor") else "seu pagamento") + _dica_app(chat, login),
                    f"já estava com dias até {inf_a.get('vencimento')}: não renovei de novo", True)
    meses, telas, v_plano, exato = plano_para_valor(pag.get("valor"))
    valor = f"R$ {pag.get('valor'):.2f}".replace(".", ",") if pag.get("valor") else "o valor"
    info = ja_conferido or painel_api.consultar(login)
    if meses and not exato:  # 🤖 valor fora da tabela: aplica o maior plano que cabe no valor (você só fica sabendo)
        _relatar(f"💰 {login}: pagou {valor}, que não está na tabela; apliquei o plano de R$ {v_plano:.2f} "
                 f"({dias_txt(meses)}{f', {telas} tela(s)' if telas else ''}). Ajuste a tabela se esse valor for de outro plano.",
                 "info", f"plano-{pag.get('id')}")
    if not meses:  # valor que não está na tabela (mais telas, período maior…): não promete; pede a você na hora
        _registrar(pag, login, "falhou", info.get("vencimento"), None)
        tabela = ", ".join(f"R$ {v:.2f}".replace(".", ",") for v in sorted(planos_detalhe()))
        try:
            import auditor
            auditor.sinal(1, chat or "", f"pagou {valor} para o login {login}, valor que não está na tabela de planos "
                                         f"({tabela}): diga quantos meses/telas", "conferir_plano", login=login,
                          nome=pag.get("pagador") or "") if chat else None
        except Exception as x:  # noqa: BLE001
            print("pagamentos: auditor (plano):", x, flush=True)
        return (_texto("pag_plano_conferir", pag, nome, valor=valor, login=login),
                f"⚠️ {valor} não está na tabela de planos ({tabela}): diga os meses/telas (no WhatsApp da auditoria: "
                f"“A… renova 3 2” = 3 meses, 2 telas) ou renove manualmente", False)
    try:
        novo = painel_api.renovar(login, meses, referencia=f"fastflow-{pag['id']}", conexoes=telas)
        esquecer_validade(login)
        _registrar(pag, login, "renovado", novo["vencimento"], novo.get("telas") or telas)
        return (_texto("pag_renovado", pag, nome, valor=valor, login=login, vencimento=novo["vencimento"]) + (_passo_app_novo(chat, login) or _dica_app(chat, login)),
                f"renovado pela API até {novo['vencimento']}" + (f" · {telas} tela(s)" if telas else ""), True)
    except painel_api.ErroPainel as e:
        if retentativa:
            return None, f"{e}", False
        if not e.nao_encontrado:  # falha técnica: tenta de novo sozinho em 3, 15 e 60 min
            _retentar(login, pag, chat, info.get("exp"))
            _registrar(pag, login, "falhou", info.get("vencimento"), None)
            return (_texto("pag_liberando", pag, nome, valor=valor, login=login),
                    f"⚠️ a renovação falhou: {e} (vence {info.get('vencimento')}). Vou tentar de novo sozinho em "
                    f"{', '.join(str(m) for m in RETENTAR_MIN)} min e te aviso; se preferir, renove manualmente.", False)
        _registrar(pag, login, "falhou", info.get("vencimento"), None)
        return (_texto("pag_liberando", pag, nome, valor=valor, login=login),
                f"⚠️ renove manualmente: {e} (vence {info.get('vencimento')})", False)


def _comprovante_atendido(chat, login, pag):
    """O aviso do banco renovou, e este cliente tinha um comprovante guardado (“está em conferência com o responsável”): é o mesmo pagamento. Sem
    isto ele continuava ouvindo “ainda está em conferência” com o acesso já renovado, e o comprovante podia renovar de novo."""
    with _lock:
        d = _ler()
        ag = d.get("aguardando", {}).get(chat) or {}
        c = ag.get("comprovante")
        if not c or (c.get("conferido") and pag.get("valor") and abs(float(c.get("valor") or 0) - float(pag["valor"])) > .01):
            return  # valor confirmado e diferente: são dois pagamentos
        d.setdefault("comprovantes", {}).setdefault(_impressao(c), {
            "login": login, "chat": chat, "valor": c.get("valor"), "tel": _tel_do_chat(chat), "pagador": c.get("pagador"), "data": c.get("data"),
            "id": c.get("id"), "ts": time.time(), "conciliado": str(pag["id"]), "conferido": c.get("conferido"), "leitura": c.get("leitura"),
            "recebedor": c.get("recebedor"), "meu_pix": True})
        d["aguardando"].pop(chat, None)
        _salvar(d)


def _unico_login_da_conversa(chat, horas=48):
    """(login, dados) quando o cliente deste telefone mandou UM login só, que existe, nas últimas horas. Dois logins, troca de app no meio ou app em
    manutenção: não adivinha (o fluxo pergunta)."""
    import app_certo
    import atendimento
    import painel_api
    if not painel_api.configurado() or _pedi_antigo(chat) or _migrando_app(chat) or _pediu_o_dinheiro(chat):
        return None, None
    corte, achados = time.time() - horas * 3600, {}
    for m in atendimento._historico(chat)[-30:]:
        if m.get("p") != "cliente" or m.get("t", 0) < corte:
            continue
        for lg in _candidatos_login(_sem_midia(m.get("x", ""))):
            if not re.search(r"\d", lg) or lg.lower() in achados:
                continue
            try:
                achados[lg.lower()] = _consultar_cache(lg)
            except Exception as x:  # noqa: BLE001
                if not getattr(x, "nao_encontrado", False):
                    return None, None  # painel fora do ar: não dá para saber se é um só
    if len(achados) != 1:
        return None, None
    lg, info = next(iter(achados.items()))
    return (None, None) if app_certo.errado(lg) else (info.get("login") or lg, dict(info))


def processar(texto, fonte="telegram", forcar=False):
    """Processa a mensagem de pagamento. Devolve um dict com o que foi feito. forcar=True processa mesmo se o #id
    já passou (use só se ele NÃO foi renovado: “/pagamentos refazer …”)."""
    import atendimento
    import painel_api
    import rotinas
    med = ler_med(texto)
    if med:  # 🧾 contestação (MED) de um PIX recebido
        return processar_med(med, fonte)
    pag = ler_mensagem(texto)
    if not pag:
        return {"ok": False, "erro": "não é um aviso de pagamento reconhecido"}
    if pag.get("renovou"):
        with _lock:
            repetido = pag["id"] in _ler()["processados"]
        if repetido and not forcar:  # o mesmo aviso de novo: só interessa se o Status mudou (“não renovado” → “renovado”)
            return _status_mudou(pag) or {"ok": True, "repetido": True, "id": pag["id"]}
    with _lock:
        d = _ler()
        if pag["id"] in d["processados"] and not forcar:
            return {"ok": True, "repetido": True, "id": pag["id"]}
        d["processados"][pag["id"]] = time.time()
        d.setdefault("textos", {})[pag["id"]] = texto[:3000]
        d["textos"] = dict(list(d["textos"].items())[-300:])
        _salvar(d)
    if not C.recurso("pagamentos"):  # automação desligada no 📱: só avisa você
        _relatar(f"#{pag['id']} · {pag['pagador']} · +{pag['telefone']} · R$ {pag.get('valor') or '?'} · login informado: "
                 f"{pag['nome_informado'] or '-'} (automação de pagamentos DESLIGADA no 📱: não renovei)", "precisa")
        return {"ok": True, "id": pag["id"], "resumo": "automação desligada: só avisei você", "whatsapp": "não enviado"}
    if pag.get("renovou"):
        with _lock:
            d = _ler()
            d["sistema_renova"] = time.time()  # o seu sistema também renova: antes de renovar por comprovante, confere
            _salvar(d)
    if pag.get("renovou") == "renovado":
        return _sistema_renovou(pag, fonte)
    if pag.get("renovou") in ("pendente", "?"):
        return _status_incerto(pag, fonte)
    ativo = avisar_ativo() and bool(pag["telefone"]) and not _calado(pag, fonte)  # sem telefone: não há para quem escrever
    linha_c = _linha_para(pag["telefone"], precisa_resposta=True) if ativo else None
    chat = linha_c[2] if ativo else (re.sub(r"\D", "", pag["telefone"]) + "@c.us" if pag["telefone"] else "")
    nome = _nome_para(chat, pag["pagador"])
    login, info = None, None
    errado = fora = ""  # o login que veio e não existe · o login que o painel, fora do ar, não conseguiu conferir
    for cand in [c for c in (pag.get("login"), pag["nome_informado"]) if c]:  # linha “Login:” primeiro
        if LOGIN_RE.match(cand) and painel_api.configurado():
            try:
                info = painel_api.consultar(cand)
                login = cand
                break
            except painel_api.ErroPainel as e_p:
                if not e_p.nao_encontrado:
                    fora = fora or cand
                elif re.search(r"\d", cand):
                    errado = errado or cand
                login = None  # "Nome informado" era um nome, não um login
    if fora and not login:  # o painel não respondeu: tenta de novo sozinho; não diz ao cliente que o login faltou
        _registrar(pag, fora, "falhou")
        with _lock:
            d = _ler()
            d["recebidos"][str(pag["id"])]["chat"] = chat if ativo else None
            _salvar(d)
        _retentar(fora, pag, chat if ativo else None, None)
        _relatar(f"#{pag['id']} · {pag['pagador']} · R$ {pag.get('valor') or '?'} · login {fora}: o painel não respondeu. Tento de novo em "
                 f"{', '.join(str(m) for m in RETENTAR_MIN)} min.", "info", f"ren-{pag['id']}")
        return {"ok": True, "id": pag["id"], "login": fora, "resumo": "painel fora do ar: tento de novo sozinho", "whatsapp": "-"}
    import app_certo
    app_ruim = ""
    if login and pag.get("renovou") != "sim" and app_certo.errado(login):  # 📲 login de outro app: guarda o pagamento e espera o do oficial
        app_ruim, login, info = login, None, None
    chat_ag = None
    if not login:  # alguém já mandou o login esperando este pagamento?
        chat_ag, ag = _casar_aguardando(pag)
        if chat_ag and app_certo.errado(ag.get("login")):
            chat_ag = None
        if chat_ag:
            try:
                info = painel_api.consultar(ag["login"])
                login = ag["login"]
                with _lock:
                    d = _ler()
                    d.get("aguardando", {}).pop(chat_ag, None)
                    _salvar(d)
            except painel_api.ErroPainel:
                chat_ag = None
    if not login and chat and not app_ruim and pag.get("renovou") != "sim":  # o aviso veio sem login, mas ele acabou de mandar aqui na conversa
        unico, info_u = _unico_login_da_conversa(chat)
        if unico:
            login, info = unico, info_u
    if login and pag.get("renovou") != "sim":  # 🛟 este login foi trocado por um novo porque o app não abria: o pagamento vai para o que ele usa agora
        with _lock:
            trocado = ((_ler().get("transferidos") or {}).get(login.lower()) or {}).get("motivo") == "app não abria"
        if trocado:
            try:
                atual = _login_final(login)
                login, info = atual, painel_api.consultar(atual)
            except painel_api.ErroPainel:
                pass
    comp = _conciliar(pag, login)
    if comp:  # já renovei pelo comprovante: só concilia (não renova duas vezes)
        _registrar(pag, comp["login"], "renovado", None, None)
        with _lock:
            d = _ler()
            d["recebidos"][str(pag["id"])].update({"chat": comp.get("chat"), "origem": "comprovante", "avisado": True})
            _salvar(d)
        _relatar(f"#{pag['id']} · R$ {pag.get('valor')} · {pag['pagador']}: é o pagamento do comprovante de {comp['login']} "
                 "(já renovado antes) — conciliado, não renovei de novo.", "ok")
        return {"ok": True, "id": pag["id"], "login": comp["login"], "resumo": "conciliado com comprovante", "whatsapp": "-"}
    if login and _pediu_o_dinheiro(chat_ag or chat):
        _registrar(pag, login, "estorno_pedido", info.get("vencimento") if info else None)
        _relatar(f"💸 #{pag['id']} · R$ {pag.get('valor')} · {pag['pagador']}: o pagamento apareceu, mas este cliente pediu ESTORNO. "
                 f"Não renovei o {login}: decida no caso da 🕵️ auditoria.", "precisa", f"est-{pag['id']}")
        return {"ok": True, "id": pag["id"], "login": login, "resumo": "cliente pediu estorno: não renovei", "whatsapp": "-"}
    if login and pag.get("renovou") == "nao" and _ja_aplicado(pag, info, fonte):
        # aviso recuperado (o leitor ficou desligado, ou acabou de ser ligado): você pode ter renovado à mão nesse meio tempo
        _registrar(pag, login, "conferir", info.get("vencimento"))
        _relatar(f"❓ #{pag['id']} · {login} · R$ {pag.get('valor')} · {pag['pagador']}: o aviso diz “{pag['status']}”, mas o painel já "
                 f"mostra vencimento em {info.get('vencimento')}. Não renovei para não dar dias em dobro. Se faltou renovar: "
                 f"/pagamentos login {pag['id']} {login}", "precisa", f"ren-{pag['id']}")
        return {"ok": True, "id": pag["id"], "login": login, "resumo": "já está com dias no painel: não renovei, confira", "whatsapp": "-"}
    if login:
        msg, resumo, ok = liberar(login, pag, info, chat=(chat_ag or chat) if (ativo or chat_ag) else None)
        if chat_ag or chat:
            atendimento.lembrar_login(chat_ag or chat, login, pag["telefone"])
            if ok:
                _comprovante_atendido(chat_ag or chat, login, pag)
        if chat_ag:  # o cliente está esperando: avisa ele mesmo no modo passivo
            with _lock:
                d = _ler()
                if str(pag["id"]) in d.get("recebidos", {}):
                    d["recebidos"][str(pag["id"])]["chat"] = chat_ag
                    _salvar(d)
            resumo += f" · login que o cliente mandou no WhatsApp: {login}"
            with _lock:
                d = _ler()
                if str(pag["id"]) in d.get("recebidos", {}):
                    d["recebidos"][str(pag["id"])]["avisado"] = True
                    _salvar(d)
            ja_foi = _avisar_cliente(msg, chat=chat_ag, agora=_pagou_agora(pag))[0]
    else:
        _registrar(pag, None, "sem_login")
        if ativo:
            with _lock:
                d = _ler()
                d["pendentes"][chat] = dict(pag, ts=time.time(), tentativas=0)
                _salvar(d)
        valor = f"R$ {pag['valor']:.2f}".replace(".", ",") if pag.get("valor") else "seu pagamento"
        chave = ("pag_nao_ativou_errado" if errado else "pag_nao_ativou") if pag.get("renovou") == "nao" else "pag_pedir_login"
        if app_ruim:
            chave = "app_errado_pago"
        msg = _texto(chave, pag, nome, valor=valor, login=errado, visual=app_certo.visual()) if ativo else ""
        resumo, ok = ((f"o login {app_ruim} é de outro app (em manutenção): não ativei; " if app_ruim else "") + (f"o login “{errado}” não existe no painel: " if errado else "") +
                      ("pedi o login no WhatsApp" if ativo else "sem login: espero o cliente chamar")), True
    if login and chat_ag:
        enviado, ok = ja_foi, ok and not ja_foi.startswith("⚠️")
    elif not ativo:
        enviado = ("📴 cliente não avisado (" + ("o aviso veio sem telefone" if not pag["telefone"] else "pagamento de antes de ligar o "
                   "leitor" if _calado(pag, fonte) else "modo passivo: respondo quando ele chamar") + ")")
    else:
        if login and "renovado pela API" in resumo:  # ele não chamou: a mensagem precisa se explicar sozinha
            with _lock:
                venc_n = (_ler().get("recebidos", {}).get(str(pag["id"])) or {}).get("vencimento")
            if venc_n:
                msg = _texto("pag_aviso_renovado", None, nome, login=login, vencimento=venc_n,
                             valor=f"R$ {pag['valor']:.2f}".replace(".", ",") if pag.get("valor") else "seu pagamento")
                if "passo os seus dias" not in msg:
                    msg += _dica_app(chat, login)
        # acabou de pagar (mesmo de madrugada): a confirmação sai agora, não às 8h
        enviado = _avisar_cliente(msg, agora=_pagou_agora(pag), linha=linha_c)[0]
        if enviado.startswith("⚠️"):
            ok, resumo = False, resumo.replace("pedi o login no WhatsApp", "falta o login")
        if login and ok:
            with _lock:
                d = _ler()
                if str(pag["id"]) in d.get("recebidos", {}):
                    d["recebidos"][str(pag["id"])].update(avisado=True, chat=chat)
                    _salvar(d)
    _relatar(f"#{pag['id']} · {pag['pagador']} · +{pag['telefone']} · R$ {pag.get('valor') or '?'} · login: "
             f"{login or '(não informado)'} · {resumo} · {enviado}", "ok" if ok and login else "info" if ok else "precisa")
    rotinas.registrar({"id": f"pag-{pag['id']}", "rotina": f"Pagamento {pag.get('gateway') or 'FastFlow'} #{pag['id']}", "acao": "pagamento",
                       "projeto": "", "ok": ok, "resultado": f"{resumo} · {enviado}"})
    return {"ok": ok, "id": pag["id"], "login": login, "resumo": resumo, "whatsapp": enviado}


def _cobre(pag, exp, folga=2):
    """O vencimento no painel já inclui este pagamento? (vai além do dia do pagamento + o plano comprado)"""
    import aviso_pagamento
    dias = (plano_para_valor(pag.get("valor"))[0] or 0) * 30
    t = aviso_pagamento.quando(pag.get("data")) or pag.get("ts") or time.time()
    return bool(dias and exp and float(exp) >= t + (dias - folga) * 86400)


def _aviso_velho(pag, fonte="", minutos=20):
    """O aviso não é de agora (o leitor ficou desligado e recuperou as últimas 24 h)?"""
    import aviso_pagamento
    t = aviso_pagamento.quando(pag.get("data"))
    return bool("recuperada" in str(fonte) if t is None else time.time() - t > minutos * 60)


def _parado_desde_antes(pag, info):
    """Prova de que ninguém renovou: antes do pagamento o painel já mostrava ESTE mesmo vencimento (ele só pagou adiantado)."""
    import aviso_pagamento
    exp = float((info or {}).get("exp") or 0)
    t = aviso_pagamento.quando(pag.get("data")) or pag.get("ts")
    with _lock:
        ev = dict(_ler().get("exp_visto", {}).get(str((info or {}).get("login") or "").lower()) or {})
    return bool(exp and t and ev.get("exp") and ev.get("t", 0) < float(t) and abs(float(ev["exp"]) - exp) < 3600)


def _ja_aplicado(pag, info, fonte=""):
    """Aviso ANTIGO dizendo “não renovado”, mas o painel já mostra os dias: alguém renovou depois."""
    return _aviso_velho(pag, fonte) and _cobre(pag, (info or {}).get("exp")) and not _parado_desde_antes(pag, info)


def _login_do_aviso(pag):
    """(login, info) do aviso. O painel confirma; com o painel fora do ar, vale o que o aviso diz."""
    import painel_api
    for cand in [c for c in (pag.get("login"), pag.get("nome_informado")) if c and LOGIN_RE.match(c)]:
        if not painel_api.configurado():
            return cand, {}
        try:
            info = painel_api.consultar(cand)
            return info.get("login") or cand, info
        except painel_api.ErroPainel as e:
            if not e.nao_encontrado:
                return cand, {}
    return None, {}


def _em_dobro(login, info, comp=None, venc_antes=None):
    """Depois de o Jarvis renovar, o seu sistema também renovou? (o vencimento passou do que um plano só daria)"""
    exp = float((info or {}).get("exp") or 0)
    if not exp:
        return False
    if venc_antes:
        return exp > venc_antes + 5 * 86400
    with _lock:
        base = (_ler().get("exp_visto", {}).get(str(login).lower()) or {}).get("exp") or 0
    t = (comp or {}).get("ts") or time.time()
    return exp > max(base, t) + ((plano_para_valor((comp or {}).get("valor"))[0] or 1) * 30 + 5) * 86400


def _avisar_renovado(pag, login, info, chat=""):
    """📤 “Recebemos o pagamento e o seu app está renovado” (com login e validade, quando dá para confirmar no painel)."""
    valor = f"R$ {pag['valor']:.2f}".replace(".", ",") if pag.get("valor") else "seu pagamento"
    linha = _linha_para(pag["telefone"]) if pag.get("telefone") and not chat else None
    nome = _nome_para(chat or (linha[2] if linha else ""), pag.get("pagador"))
    if login and (info or {}).get("vencimento"):
        msg = _texto("pag_aviso_renovado", None, nome, valor=valor, login=login, vencimento=info["vencimento"])
    else:
        msg = _texto("pag_app_renovado", None, nome, valor=valor)
    if "passo os seus dias" not in msg:
        msg += _dica_app(chat or (linha[2] if linha else ""), login)
    enviado, alvo = _avisar_cliente(msg, tel=pag.get("telefone") or "", chat=chat, agora=_pagou_agora(pag), linha=linha)
    if alvo and not enviado.startswith("⚠️"):
        with _lock:
            d = _ler()
            if str(pag["id"]) in d.get("recebidos", {}):
                d["recebidos"][str(pag["id"])].update(avisado=True, chat=alvo)
            d.get("aguardando", {}).pop(alvo, None)
            d.get("pendentes", {}).pop(alvo, None)
            _salvar(d)
        if login:
            import atendimento
            atendimento.lembrar_login(alvo, login, pag.get("telefone"))
    return enviado


def _sistema_renovou(pag, fonte=""):
    """✅ O aviso diz que o SEU sistema já renovou: o Jarvis não renova. Guarda, para responder o cliente quando ele chamar e
    para o comprovante deste mesmo pagamento não renovar de novo."""
    import atendimento
    import rotinas
    login, info = _login_do_aviso(pag)
    chat_ag, _ag = _casar_aguardando(pag)
    comp = _conciliar(pag, login)
    quem = f"#{pag['id']} · {pag.get('gateway')} · {pag['pagador'] or '-'} · R$ {pag.get('valor') or '?'} · login: {login or '(não achei)'}"
    _registrar(pag, login, "renovado", info.get("vencimento"), info.get("telas"))
    with _lock:
        d = _ler()
        d["recebidos"][pag["id"]].update({"origem": "sistema"}, **({"chat": chat_ag or comp.get("chat")} if chat_ag or comp else {}))
        if comp:
            d["recebidos"][pag["id"]]["avisado"] = True
        _salvar(d)
    if comp and login and _em_dobro(login, info, comp):
        resumo = f"⚠️ renovado DUAS vezes: por mim (comprovante) e pelo seu sistema. O {login} vence {info.get('vencimento')}: confira"
        _relatar(f"{quem} · {resumo}", "precisa", f"dobro-{pag['id']}")
        return {"ok": True, "id": pag["id"], "login": login, "resumo": resumo, "whatsapp": "-"}
    resumo = "o seu sistema já renovou" + (f" (vence {info['vencimento']})" if info.get("vencimento") else "") + ": não renovei de novo"
    enviado = "-"
    if login and (pag["telefone"] or chat_ag):
        atendimento.lembrar_login(chat_ag or re.sub(r"\D", "", pag["telefone"]) + "@c.us", login, pag["telefone"])
    if _pediu_o_dinheiro(chat_ag or re.sub(r"\D", "", pag["telefone"]) + "@c.us"):
        _relatar(f"💸 {quem}: este cliente pediu ESTORNO e o seu sistema renovou. Decida no caso da 🕵️ auditoria.", "precisa",
                 f"est-{pag['id']}")
    elif not comp and not _calado(pag, fonte) and (chat_ag or avisar_ativo()):  # 📤 todo pagamento avisa o cliente
        enviado = _avisar_renovado(pag, login, info, chat_ag or "")
    _relatar(f"{quem} · {resumo}" + (f" · {enviado}" if enviado != "-" else ""), "ok" if login else "info")
    rotinas.registrar({"id": f"pag-{pag['id']}", "rotina": f"Pagamento {pag.get('gateway')} #{pag['id']}", "acao": "pagamento",
                       "projeto": "", "ok": True, "resultado": resumo})
    return {"ok": True, "id": pag["id"], "login": login, "resumo": resumo, "whatsapp": enviado}


def _status_incerto(pag, fonte=""):
    """❓ Status pendente ou que não dá para entender: não renova (poderia ser em dobro). `resolver_incertos` volta nele."""
    login, info = _login_do_aviso(pag)
    if login and _cobre(pag, info.get("exp")):
        return _sistema_renovou(pag, fonte)
    _registrar(pag, login, "conferir", info.get("vencimento"))
    with _lock:
        d = _ler()
        d["recebidos"][pag["id"]]["fonte"] = str(fonte)[:60]
        _salvar(d)
    return {"ok": True, "id": pag["id"], "login": login, "whatsapp": "-",
            "resumo": f"o Status veio como “{pag.get('status') or '(vazio)'}”: não renovei; confiro no painel em 10 min"}


def _status_mudou(pag):
    """O aviso foi editado/reenviado com outro Status."""
    with _lock:
        rec = dict(_ler().get("recebidos", {}).get(pag["id"]) or {})
    if pag["renovou"] == "nao" and rec.get("situacao") == "conferir" and not rec.get("conferir_avisado"):
        with _lock:
            d = _ler()
            d["processados"].pop(pag["id"], None)
            _salvar(d)
        return processar(_montar(pag), "status mudou")
    if pag["renovou"] != "renovado" or not rec or rec.get("origem") == "sistema":
        return None
    if rec["situacao"] in ("sem_login", "falhou", "conferir"):
        r = _sistema_renovou(dict(pag, login=pag.get("login") or rec.get("login") or ""))
        if rec.get("chat"):
            with _lock:
                d = _ler()
                d["recebidos"][pag["id"]].setdefault("chat", rec["chat"])
                d.get("pendentes", {}).pop(rec["chat"], None)
                _salvar(d)
        return r
    if rec["situacao"] == "renovado":  # o Jarvis já tinha renovado e agora o sistema diz que renovou também
        with _lock:
            d = _ler()
            d["recebidos"][pag["id"]]["origem"] = "sistema"
            _salvar(d)
        login, info = _login_do_aviso(dict(pag, login=rec.get("login") or ""))
        try:
            antes = time.mktime(time.strptime(str(rec.get("vencimento"))[:10], "%d/%m/%Y"))
        except (ValueError, OverflowError):
            antes = None
        mesma = str(rec.get("vencimento"))[:10] == str(info.get("vencimento"))[:10]
        if login and antes and not mesma and _em_dobro(login, info, venc_antes=antes):
            _relatar(f"⚠️ #{pag['id']} · {login}: eu renovei até {rec.get('vencimento')} e o seu sistema renovou também "
                     f"(agora vence {info.get('vencimento')}). Confira se foi em dobro.", "precisa", f"dobro-{pag['id']}")
            return {"ok": True, "id": pag["id"], "login": login, "resumo": "⚠️ pode ter renovado em dobro: confira", "whatsapp": "-"}
    return None


def _montar(pag):
    """O aviso de volta em texto (para processar de novo com o Status novo)."""
    with _lock:
        t = _ler().get("textos", {}).get(pag["id"], "")
    linhas = [x for x in t.splitlines() if not re.match(r"^\W*(status|situa[cç][aã]o)\b", x, re.I)]
    return "\n".join(linhas + [f"Status: {pag.get('status')}"])


LEMBRETE_H = 2  # horas sem resposta ao pedido do login → um único lembrete


def lembrar_login():
    """⏰ Pagou, pedi o login e ele não respondeu (ou só disse “ok”) em 2 h: UM lembrete por pagamento, de dia. Quem fica sem
    resposta acha que perdeu o dinheiro e pede a devolução no banco. Devolve os chats lembrados."""
    if not avisar_ativo() or not C.recurso("pagamentos"):
        return []
    agora = time.time()
    with _lock:
        d = _ler()
    feitos = []
    for chat, p in list(d.get("pendentes", {}).items()):
        rec = d.get("recebidos", {}).get(str(p.get("id"))) or {}
        if rec.get("situacao") != "sem_login" or rec.get("lembrete") or not agora - 86400 < p.get("ts", 0) < agora - LEMBRETE_H * 3600:
            continue
        mod, _n = _numero_da_conversa(chat)
        depois = [m for m in mod._historico(chat) if m.get("t", 0) >= p["ts"] - 5]
        pedido = max([m["t"] for m in depois if m.get("p") == "bot"] or [0])
        if not pedido or agora - pedido < LEMBRETE_H * 3600:
            continue  # o pedido ainda não saiu (fila, número caído) ou saiu há pouco
        if any(m.get("p") == "dono" or (m.get("p") == "cliente" and not mod._so_ack(m.get("x"))) for m in depois):
            continue  # ele respondeu, ou você está cuidando
        if mod._no_silencio(mod.C.protecao()) or mod._ler_estado().get("humano", {}).get(chat, 0) > agora or _pediu_o_dinheiro(chat):
            continue
        with _lock:  # marca antes de mandar: nunca dois lembretes do mesmo pagamento
            d2 = _ler()
            r2 = d2.get("recebidos", {}).get(str(p["id"])) or {}
            if chat not in d2.get("pendentes", {}) or r2.get("situacao") != "sem_login" or r2.get("lembrete"):
                continue
            r2["lembrete"] = agora
            _salvar(d2)
        valor = f"R$ {p['valor']:.2f}".replace(".", ",") if p.get("valor") else "seu pagamento"
        enviado, _c = _avisar_cliente(_texto("pag_lembrete_login", None, _nome_para(chat, p.get("pagador")), valor=valor), chat=chat)
        _relatar(f"⏰ #{p['id']} · {p.get('pagador') or '-'} · {valor}: pagou e não mandou o login; mandei um lembrete · {enviado}",
                 "info", f"lembrete-{p['id']}")
        feitos.append(chat)
    return feitos


_NAO_PAGO = re.compile(r"aguard\w*[^.;]{0,15}pag|n[aã]o pag|cancel|expir|estorn|recus|devolv|negad|contest", re.I)


def _resolver_sozinho(r):
    """❓ → 🤖 O aviso diz “Pagamento recebido”, o Status não deu para entender e, 10 min depois, o painel NÃO mostra os dias: o seu
    sistema não renovou. Trata como “não renovado” (renova com o login do aviso, ou pede o login ao cliente)."""
    if "primeira" in str(r.get("fonte") or "") or _NAO_PAGO.search(str(r.get("status") or "")) or not C.recurso("pagamentos"):
        return False
    with _lock:
        d = _ler()
        if not d.get("textos", {}).get(r["id"]):
            return False
        d["processados"].pop(r["id"], None)
        _salvar(d)
    try:
        res = processar(_montar(dict(r, status="Não renovado (conferido no painel)")), r.get("fonte") or "status incerto")
    except Exception as x:  # noqa: BLE001
        print("pagamentos: status incerto:", type(x).__name__, str(x)[:120], flush=True)
        res = {}
    if not res.get("id"):  # não reprocessou: volta a valer como visto (nunca duas vezes)
        with _lock:
            d = _ler()
            d["processados"].setdefault(r["id"], time.time())
            _salvar(d)
        return False
    return True


def resolver_incertos():
    """❓ Avisos com Status pendente/ilegível há mais de 10 min: o painel já mostra os dias → resolvido; senão, renova (ou pede o
    login) sozinho. Só chama você quando o próprio Status fala em pagamento não concluído."""
    import painel_api
    with _lock:
        rec = [dict(x) for x in _ler().get("recebidos", {}).values() if x.get("situacao") == "conferir"
               and not x.get("conferir_avisado") and 600 < time.time() - x["ts"] < 3 * 86400]
    for r in rec:
        info = {}
        if r.get("login"):
            try:
                info = painel_api.consultar(r["login"])
            except painel_api.ErroPainel as e:
                if not e.nao_encontrado:
                    continue  # painel fora do ar: tenta na próxima volta
        aplicado = _cobre(r, info.get("exp"))
        with _lock:
            d = _ler()
            x = d["recebidos"].get(r["id"])
            if not x or x.get("situacao") != "conferir":
                continue
            if aplicado:
                x.update(situacao="renovado", origem="sistema", vencimento=info.get("vencimento"))
            else:
                x["conferir_avisado"] = time.time()
            _salvar(d)
        if aplicado and avisar_ativo() and not r.get("avisado") and not _calado(r, r.get("fonte")):
            _avisar_renovado(r, r.get("login"), info, r.get("chat") or "")
        if not aplicado and _resolver_sozinho(r):
            continue
        if not aplicado:
            _relatar(f"❓ #{r['id']} · {r.get('gateway') or ''} · {r.get('pagador') or '-'} · R$ {r.get('valor')} · login "
                     f"{r.get('login') or '(não informado)'}: o Status do aviso veio como “{r.get('status') or '(vazio)'}” e o painel não "
                     f"mostra a renovação. Para eu renovar: /pagamentos login {r['id']} {r.get('login') or 'LOGIN'}",
                     "precisa", f"ren-{r['id']}")


def _fase_estorno(chat):
    """0 = não pediu o dinheiro; 1 = pediu e estamos tentando resolver; 2 = insistiu (nada renova sozinho)."""
    try:
        import auditor
        import saida
        if saida.quer_dinheiro(chat):
            return 2
        with auditor._trava:
            cs = [c for c in auditor._ler()["casos"].values() if c.get("chat") == chat and c.get("saida")
                  and c.get("status") in ("aberto", "com_auditor", "aguardando_dono")]
        return max([int(c["saida"].get("etapa") or 0) for c in cs if c["saida"].get("tipo") == "estorno"] or [0])
    except Exception as x:  # noqa: BLE001
        print("pagamentos: fase do estorno:", type(x).__name__, flush=True)
        return 0


def _pago_e_ja_renovado(chat, login, info, c, texto):
    """O comprovante é de um pagamento que JÁ renovou (o aviso chegou e o seu sistema, ou eu, renovou)? Então não renova de
    novo: usa o comprovante, liga o cliente a esse pagamento e responde. Devolve a mensagem, "" (a IA responde) ou None."""
    if not c.get("ts") or not c.get("valor"):
        return None
    tel = _tel_do_chat(chat)
    imp = _impressao(c)
    dia = str(c.get("data") or "")[:10]

    def mesmo_dia(r):
        d_r = str(r.get("data") or "")[:10]
        return d_r == dia if re.match(r"\d{2}/\d{2}/\d{4}", d_r) and re.match(r"\d{2}/\d{2}/\d{4}", dia) else \
            c["ts"] - 14 * 3600 <= r.get("ts", 0) <= c["ts"] + 36 * 3600
    with _lock:
        d = _ler()
        livres = [r for r in d.get("recebidos", {}).values() if r.get("situacao") == "renovado" and r.get("valor") == c["valor"]
                  and not str(r["id"]).startswith(("comp-", "corr-")) and r.get("comprovante") in (None, imp)
                  and r.get("origem") != "comprovante" and mesmo_dia(r)]
        por = [[r for r in livres if login and str(r.get("login") or "").lower() == login.lower()],
               [r for r in livres if tel and r.get("tel") == tel],
               [r for r in livres if _mesmo_pix(c, r) and not _tel_de_outra_conversa(r.get("tel"), chat)]]
        r = next((g[0] for g in por if g), None)
        if r:
            r.update(comprovante=imp, chat=chat)
            d.setdefault("comprovantes", {})[imp] = {
                "login": r.get("login") or login, "chat": chat, "valor": c["valor"], "tel": tel, "pagador": c.get("pagador"),
                "data": c.get("data"), "id": c.get("id"), "ts": time.time(), "conciliado": r["id"], "conferido": c.get("conferido"),
                "leitura": c.get("leitura"), "recebedor": c.get("recebedor"), "meu_pix": True}
            d.get("aguardando", {}).pop(chat, None)
            _salvar(d)
        sistema = time.time() - d.get("sistema_renova", 0) < 7 * 86400
    if r:
        feito = r.get("login") or login
        if login and feito.lower() != login.lower() and not _ativo(info) and (
                _login_explicito(texto, login) or TROCA.search(_sem_midia(texto))):
            # ele DISSE agora que usa outro login (só o login guardado na memória não basta: renovaria dois com um pagamento)
            corr = _corrigir_login(chat, login, info, texto, c)
            if corr:
                return corr
        venc = r.get("vencimento") or ""
        try:
            import painel_api
            venc = painel_api.consultar(feito).get("vencimento") or venc
        except Exception:  # noqa: BLE001
            pass
        with _lock:
            d = _ler()
            if r["id"] in d.get("recebidos", {}):
                d["recebidos"][r["id"]]["avisado"] = True
                _salvar(d)
        import atendimento
        atendimento.lembrar_login(chat, feito)
        return _ja_renovado(chat, _nome_para(chat, r.get("pagador")), f"R$ {c['valor']:.2f}".replace(".", ","), feito, venc)
    # o painel já mostra os dias deste pagamento: pagou ANTES de hoje e o vencimento já inclui o plano comprado (pagou há 2 dias, foi
    # renovado, mandou o comprovante e ganhava outro mês), ou o seu sistema renova sozinho e o aviso não chegou (leitor desligado?)
    fase_e = _fase_estorno(chat)
    antes_de_hoje = time.strftime("%Y%m%d", time.localtime(c["ts"])) < time.strftime("%Y%m%d")
    if login and (antes_de_hoje or fase_e or (sistema and _recebedor_ok(c) is not False)) and _cobre(
            {"valor": c["valor"], "data": "", "ts": c["ts"]}, (info or {}).get("exp")):
        with _lock:
            d = _ler()
            d.setdefault("comprovantes", {})[imp] = {
                "login": login, "chat": chat, "valor": c["valor"], "tel": tel, "pagador": c.get("pagador"), "data": c.get("data"),
                "id": c.get("id"), "ts": time.time(), "conciliado": None, "conferido": c.get("conferido"), "leitura": c.get("leitura"),
                "recebedor": c.get("recebedor"), "meu_pix": True}
            d.get("aguardando", {}).pop(chat, None)
            _salvar(d)
        _relatar(f"🧾 {login}: chegou o comprovante (R$ {c['valor']:g}, {c.get('data')}, pagador {c.get('pagador') or '?'}), mas o painel já "
                 f"mostra vencimento em {info.get('vencimento')}. Entendi que este pagamento já está incluído e NÃO renovei de novo. Se o "
                 "cliente pagou adiantado e faltou somar, renove pelo 📋 Status.", "info" if antes_de_hoje else "precisa", f"jatem-{login}")
        if fase_e:
            _fato(chat, f"O COMPROVANTE ({c.get('data')}, R$ {c['valor']:g}) é do pagamento que JÁ ESTÁ VALENDO: o login {login} está ativo até "
                        f"{info.get('vencimento')}. Não falta liberar nada: ele quer o dinheiro de volta por outro motivo. Não peça login nem "
                        "comprovante e não fale em renovação; trate do pedido dele.")
            return ""
        return _texto("pag_confirmado", None, _nome_para(chat, c.get("pagador")), login=login, vencimento=info.get("vencimento") or "",
                      valor=f"R$ {c['valor']:.2f}".replace(".", ",")) + _dica_app(chat, login)
    return None


def _teste_e_ativar(chat, pag, motivo):
    """O cliente pagou mas não sabe o login (ou não acha): cria um teste no painel para o telefone dele e ativa esse
    mesmo login com o plano do pagamento. Manda usuário + senha + validade e a dica do UniTV Brasil."""
    import painel_api
    import atendimento
    tel = _tel_completo(chat) or re.sub(r"\D", "", pag.get("telefone") or "")
    try:
        if len(tel) < 10:
            raise painel_api.ErroPainel("sem telefone do cliente")
        teste = painel_api.criar_teste(tel)
        login = teste.get("login")
        if not login:
            raise painel_api.ErroPainel("o painel não devolveu o login do teste")
        msg_ren, resumo, ok = liberar(login, pag, None, chat=chat)
    except painel_api.ErroPainel as e:
        with _lock:
            d = _ler()
            d.get("pendentes", {}).pop(chat, None)
            _salvar(d)
        _relatar(f"#{pag['id']} (+{pag.get('telefone') or tel}): {motivo}; tentei criar um acesso novo e falhou "
                 f"({str(e)[:100]}). Responda em 💬 Conversas.", "precisa", f"teste-{chat}")
        return _texto("pag_login_desisto", None, _nome_para(chat, pag.get("pagador")))
    with _lock:
        d = _ler()
        d.get("pendentes", {}).pop(chat, None)
        d.setdefault("acesso_novo", {})[chat] = {"login": login, "pag": pag, "ts": time.time(), "trocado": None}
        _salvar(d)
    atendimento.lembrar_login(chat, login, pag.get("telefone"))
    _relatar(f"#{pag['id']} · {motivo}: criei o acesso {login} e ativei com o pagamento · {resumo}",
             "ok" if ok else "precisa", f"teste-{chat}")
    if not ok:
        return msg_ren
    m_v = re.search(r"até \*?(\d{1,2}/\d{1,2}/\d{2,4}[^*\n]*)", msg_ren or "")
    venc = m_v.group(1).strip() if m_v else ""
    texto = _texto("pag_acesso_novo", None, _nome_para(chat, pag.get("pagador")), login=login, vencimento=venc,
                   ate=f" (até *{venc}*)" if venc else "")
    return f"{texto}\n\n{_dados_acesso(teste, login)}" + (f"\n📅 Válido até: {venc}" if venc else "")


def _dados_acesso(teste, login):
    """Usuário e senha do acesso recém-criado, do jeito que o painel mandou (não passam pelo texto variado), sem a validade do teste."""
    cred = teste.get("mensagem") or f"Usuário: {login}"
    return re.sub(r"(?im)^(?!.*(usu[aá]rio|senha|login|user|pass)).*(v[aá]lid|vence|expira|teste).*$\n?", "", cred).strip()


def _trocar_para_unitv(chat, texto):
    """Depois de ganhar um acesso novo, o cliente diz que o app não tem login e manda o login do UniTV Brasil:
    ativa o login do UniTV com o mesmo pagamento (uma vez só, até 3 dias) e avisa você para bloquear o acesso novo."""
    import painel_api
    with _lock:
        a = dict((_ler().get("acesso_novo", {}) or {}).get(chat) or {})
    if not a or a.get("trocado") or time.time() - a["ts"] > 3 * 86400:
        return None
    sem_img = _sem_midia(texto or "")
    if TV.search(sem_img) and not _candidatos_login(sem_img)[:1]:
        return _texto("pag_unitv", None, _nome_para(chat, a["pag"].get("pagador")))
    for cand in _candidatos_login(sem_img)[:3]:
        if cand.lower() == a["login"].lower():
            continue
        try:
            info = painel_api.consultar(cand)
        except painel_api.ErroPainel:
            continue
        pag = dict(a["pag"], id=f"{a['pag']['id']}-unitv")
        msg, resumo, ok = liberar(cand, pag, info, chat=chat)
        with _lock:
            d = _ler()
            d["acesso_novo"][chat]["trocado"] = cand
            _salvar(d)
        import atendimento
        atendimento.lembrar_login(chat, cand, a["pag"].get("telefone"))
        _relatar(f"#{a['pag']['id']}: o cliente trocou o acesso novo {a['login']} pelo login do UniTV {cand} · {resumo}. "
                 f"⚠️ Bloqueie/apague o acesso {a['login']} no painel (ele também ficou ativo).", "precisa", f"troca-{chat}")
        return msg
    return None


def concluir_pendente(chat, texto):
    """Cliente respondeu enquanto esperamos o login. Devolve a resposta ao cliente, ou None se não havia pendência."""
    import painel_api
    import rotinas
    p = pendente(chat)
    if not p:
        return None
    sem_img0 = _sem_midia(texto or "")
    if TV.search(sem_img0) and not UNITV.search(sem_img0) and not _candidatos_login(sem_img0) and not p.get("unitv"):
        # o app dele não tem onde pôr login/senha → baixa o UniTV Brasil e manda o login que aparece lá
        with _lock:
            d = _ler()
            if chat in d["pendentes"]:
                d["pendentes"][chat].update({"unitv": time.time(), "tentativas": 0})
                _salvar(d)
        _relatar(f"#{p['id']} (R$ {p.get('valor')}, +{p.get('telefone')}): o app do cliente não tem login; pedi para "
                 "baixar o UniTV Brasil e mandar o login de lá.", "info", f"unitv-{chat}")
        return _texto("pag_unitv", None, _nome_para(chat, p.get("pagador")))
    if NAO_SEI.search(sem_img0) and not _candidatos_login(sem_img0)[:1]:
        if not p.get("unitv"):  # o app oficial mostra o login na tela: primeiro ele (acesso novo só se nem assim)
            with _lock:
                d = _ler()
                if chat in d["pendentes"]:
                    d["pendentes"][chat].update({"unitv": time.time(), "tentativas": 0})
                    _salvar(d)
            return _texto("pag_unitv", None, _nome_para(chat, p.get("pagador")))
        return _teste_e_ativar(chat, p, "o cliente não sabe o login")
    sem_img = _sem_midia(texto or "")
    candidatos = _candidatos_login(sem_img)
    if not candidatos and _ler_comprovante(texto):  # mandou o comprovante: o pagamento já está aqui, falta o login
        valor = f"R$ {p['valor']:.2f}".replace(".", ",") if p.get("valor") else "seu pagamento"
        return _texto("pag_pedir_login", None, _nome_para(chat, p.get("pagador")), valor=valor)
    import app_certo
    if candidatos and all(app_certo.errado(x) for x in candidatos[:3]):  # 📲 só o login do app que não funciona: o pagamento continua esperando
        return _texto("app_errado_pago", None, _nome_para(chat, p.get("pagador")), visual=app_certo.visual())
    for cand in candidatos[:3]:
        if app_certo.errado(cand):
            continue
        try:
            info = painel_api.consultar(cand)
        except painel_api.ErroPainel as e:
            if not e.nao_encontrado:  # o painel não respondeu: não é culpa do login dele
                _retentar(cand, p, chat, None)
                with _lock:
                    d = _ler()
                    d["pendentes"].pop(chat, None)
                    _salvar(d)
                _registrar(p, cand, "falhou")
                with _lock:
                    d = _ler()
                    d["recebidos"][str(p["id"])]["chat"] = chat
                    _salvar(d)
                return _texto("pag_liberando", None, _nome_para(chat, p.get("pagador")), login=cand)
            continue
        msg, resumo, ok = liberar(cand, p, info, chat=chat)
        with _lock:
            d = _ler()
            d["pendentes"].pop(chat, None)
            _salvar(d)
        import atendimento
        atendimento.lembrar_login(chat, cand, p.get("telefone"))  # RLock: seguro mesmo chamado de dentro do atendimento
        _relatar(f"#{p['id']} · login informado no WhatsApp: {cand} · {resumo}", "ok" if ok else "precisa")
        return msg
    if not any(re.search(r"\d", x) or re.search(rf"(login|usu[aá]rio|user|acesso)\W+(?:\w+\W+){{0,2}}{re.escape(x)}", sem_img, re.I)
               for x in candidatos):
        # “ok”, “obrigado”, “onde vejo?”: ele não tentou mandar um login (antes ouvia “não encontrei esse login”)
        valor = f"R$ {p['valor']:.2f}".replace(".", ",") if p.get("valor") else "do cliente"
        _fato(chat, f"PAGAMENTO JÁ RECEBIDO ({valor}): NÃO peça pagamento nem comprovante. Falta SÓ o login (usuário) do aplicativo para "
                    "ativar; ajude o cliente a achar (tela de conta/perfil do app, ou um print). Quando ele mandar, o sistema ativa sozinho.")
        return None
    with _lock:
        d = _ler()
        if chat in d["pendentes"]:
            d["pendentes"][chat]["tentativas"] = d["pendentes"][chat].get("tentativas", 0) + 1
            tent = d["pendentes"][chat]["tentativas"]
            _salvar(d)
        else:
            tent = 0
    if tent >= 2 and not p.get("unitv") and not app_certo.ja_no_oficial(chat) or tent >= 3 and not p.get("unitv"):  # o app oficial mostra o login na tela
        with _lock:
            d = _ler()
            if chat in d["pendentes"]:
                d["pendentes"][chat].update({"unitv": time.time(), "tentativas": 0})
                _salvar(d)
        return _nao_achei(chat, "pag_login_nao_achado", _nome_para(chat, p.get("pagador"))) or _texto("pag_unitv", None, _nome_para(chat, p.get("pagador")))
    if tent >= 3:  # nem assim: cria um acesso novo e já ativa com o pagamento
        return _teste_e_ativar(chat, p, f"3 logins que não existem (último: {texto[:60]})")
    return _nao_achei(chat, "pag_login_nao_achado", _nome_para(chat, p.get("pagador"))) or _texto("pag_unitv", None, _nome_para(chat, p.get("pagador")))
