"""📋 Pendências e 📣 recados da Juliana.

pendencias_texto(linha) → a lista de cada problema ainda não resolvido (por tipo), com cliente, login, o que falta
    e a dificuldade que a Juliana relatou. Painel (💬 Conversas → 📋 Status → 📋 Lista de pendências),
    /pendencias no Telegram ou “Juliana, pendências” no WhatsApp.

Recado para os clientes: você escreve UMA mensagem e a Juliana manda para todos que falaram com você (ou só quem
está com pendência), cada cliente recebendo um TEXTO DIFERENTE (reescrito pela IA mantendo links, números, datas e
valores; nunca dois iguais no mesmo recado). Sai devagar, como uma pessoa: respeita o horário de silêncio, o limite
por hora da proteção do número e dá a vez às mensagens de pagamento. Só começa com a senha do painel (ou 📲 código).
Nunca vai para grupos, para você mesmo nem para números bloqueados.
"""
import hashlib
import json
import os
import random
import re
import threading
import time

import linhas

_trava = threading.Lock()
_vivos = set()
MAX_ALVOS = 1500

GRUPOS = [  # (começo do rótulo do caso, título do grupo)
    ("🙋", "🙋 Pediram para falar com você"),
    ("⏳", "⏳ Mandaram o login, mas o pagamento não foi achado"),
    ("💰", "💰 Pagaram e falta o login"),
    ("⚠️", "⚠️ Renovação falhou"),
    ("💬", "💬 Em conversa com você"),
    ("📌", "📌 Marcados em aberto"),
]


# ------------------------------------------------------------------ 📋 pendências
def _dificuldades(dias=7):
    try:
        import resumo_atend
        ev, _ = resumo_atend.eventos(dias)
    except Exception:  # noqa: BLE001
        return {}, []
    dif, avisos = {}, []
    for e in ev:  # do mais novo para o mais antigo
        ch = e.get("chave") or ""
        if ch.startswith("dif-") and ch[4:] not in dif:
            dif[ch[4:]] = re.sub(r"^.*?:\s*", "", e["x"], count=1) if ": " in e["x"] else e["x"]
        elif e.get("tipo") == "precisa" and e.get("novo") and not ch.startswith("dif-"):
            avisos.append(e)
    return dif, avisos


def pendencias(linha=1, dias=7):
    at = linhas.modulos(linha)[0]
    dif, avisos = _dificuldades(dias)
    est = at._ler_estado()
    itens = []
    for c in at.casos(dias):
        if c["status"] not in ("aberto", "andamento"):
            continue
        ficha = est.get("fichas", {}).get(c.get("chat") or "", {}).get("f", {})
        grupo = next((t for ic, t in GRUPOS if c["rotulo"].startswith(ic)), "📌 Outros")
        itens.append(dict(c, grupo=grupo, falta=ficha.get("falta") or "", etapa=ficha.get("etapa") or "",
                          dificuldade=dif.get(c.get("chat") or "", "")))
    return itens, avisos


def pendencias_texto(linha=1, dias=7):
    itens, avisos = pendencias(linha, dias)
    if not itens and not avisos:
        return "📋 Nenhuma pendência nos últimos 7 dias. ✅"
    partes = [f"📋 Pendências da Juliana ({time.strftime('%d/%m %H:%M')}) — {len(itens)} cliente(s)"]
    ordem = [t for _, t in GRUPOS] + ["📌 Outros"]
    for g in ordem:
        do_g = [i for i in itens if i["grupo"] == g]
        if not do_g:
            continue
        partes.append(f"\n{g} ({len(do_g)}):")
        for i in do_g:
            quem = i.get("nome") or "sem nome"
            linha_t = f"• {quem} (+{i['numero']})" if i.get("numero") else f"• {quem}"
            det = [f"login {i['login']}" if i.get("login") else "", i.get("assunto") or "",
                   f"motivo: {i['motivo']}" if i.get("motivo") else "", f"falta: {i['falta']}" if i.get("falta") else ""]
            det = [d for d in det if d]
            if det:
                linha_t += " — " + " · ".join(det)
            if i.get("dificuldade"):
                linha_t += f"\n   🧩 {i['dificuldade'][:220]}"
            partes.append(linha_t)
    if avisos:
        partes.append(f"\n⚠️ Avisos ainda não vistos ({len(avisos)}):")
        partes += [f"• {time.strftime('%d/%m %H:%M', time.localtime(a['t']))} {a['x'][:220]}" for a in avisos[:20]]
    partes.append("\nNo painel: 💬 Conversas → 📋 Status (abrir a conversa, marcar resolvido) · 📣 Recado para avisar os clientes.")
    return "\n".join(partes)


# ------------------------------------------------------------------ 📣 recado para os clientes
def _arq(linha):
    return os.path.join(linhas.modulos(linha)[0].DIR, "recados.json")


def _ler(linha):
    try:
        return json.load(open(_arq(linha), encoding="utf-8"))
    except (OSError, ValueError):
        return {"atual": None, "historico": []}


def _salvar(linha, d):
    arq = _arq(linha)
    os.makedirs(os.path.dirname(arq), exist_ok=True)
    tmp = arq + ".tmp"
    json.dump(d, open(tmp, "w", encoding="utf-8"), ensure_ascii=False)
    os.replace(tmp, arq)


def _primeiro_nome(nome):
    n = re.sub(r"[^\wÀ-ÿ ]", " ", str(nome or "")).strip().split()
    n = n[0] if n else ""
    return n.capitalize() if 2 <= len(n) <= 15 and not re.search(r"\d", n) else ""


def publico(linha=1, quem="todos", dias=30):
    """Quem recebe: todos que conversaram no WhatsApp nos últimos `dias` (a caixa guarda 60) ou só quem tem pendência."""
    at = linhas.modulos(linha)[0]
    e = at._ler_estado()
    if quem == "pendentes":
        chats = [c["chat"] for c in at.casos(7) if c["status"] in ("aberto", "andamento") and c.get("chat")]
    else:
        try:
            idx = json.load(open(os.path.join(at.CAIXA, "indice.json"), encoding="utf-8"))
        except (OSError, ValueError):
            idx = {}
        corte = time.time() - max(1, min(int(dias or 30), 60)) * 86400
        chats = [c for c, v in sorted(idx.items(), key=lambda kv: -kv[1].get("t", 0)) if v.get("t", 0) > corte]
    out, vistos = [], set()
    for chat in chats:
        if not chat or chat in vistos or "@" not in chat or chat.split("@")[1] in ("g.us", "broadcast", "newsletter"):
            continue
        numero = at._numero(e, chat)
        if at.e_dono(chat, numero, e) or at.bloqueado(chat, numero, e) or (e.get("saiu") or {}).get(chat):
            continue  # (quem cancelou ou recebeu estorno não recebe recado)
        vistos.add(chat)
        out.append({"chat": chat, "numero": numero, "nome": e.get("nomes", {}).get(chat, "")})
    return out[:MAX_ALVOS]


def _fatos(texto):
    """O que não pode mudar em nenhuma versão: links, tudo que tem número (datas, valores, horários) e *negrito*."""
    f = re.findall(r"https?://\S+|www\.\S+", texto) + re.findall(r"\*[^*\n]{1,60}\*", texto)
    f += [x.strip(".,;:!?)") for x in re.findall(r"\S*\d\S*", texto)]
    return sorted({x for x in f if x}, key=len, reverse=True)


def _norm(t):
    return re.sub(r"[\W\d_]+", " ", str(t or "").lower()).strip()


def _h(t):
    return hashlib.sha256(_norm(t).encode()).hexdigest()[:16]


def versao(texto, nome="", evitar=(), usar_ia=True):
    """Uma versão nova do recado para um cliente: mesmos fatos, outras palavras. Nunca igual a uma de `evitar`."""
    import variar
    fatos = _fatos(texto)
    ja = {_h(x) for x in evitar}
    recentes = list(evitar)[-3:]
    for tentativa in range(3):
        novo = ""
        if usar_ia:
            try:
                import ajudantes
                pedido = ("Você é a Juliana, do atendimento por WhatsApp. Reescreva o recado abaixo para UM cliente, de um "
                          "jeito NOVO e natural, em português do Brasil, como uma pessoa escreveria: mude a saudação, as "
                          "palavras, a ordem das frases e o emoji (pode não usar emoji). Tamanho parecido com o original. "
                          "Não invente informação, promessa, prazo, link ou preço que não estejam no recado."
                          + (" Mantenha EXATAMENTE, caractere por caractere, estes dados: " + "; ".join(fatos) + "." if fatos else "")
                          + (f" Pode chamar o cliente de {nome}." if nome else " Não use nome do cliente.")
                          + (" Tem que ficar bem diferente destas versões já enviadas:\n- " + "\n- ".join(r[:300] for r in recentes)
                             if recentes else "")
                          + "\nResponda SÓ com a mensagem.\n\nRecado: " + texto)
                r = ajudantes.perguntar(pedido, ia="auto", maximo=900)
                novo = (r.get("texto") or "").strip().strip('"').strip() if r.get("ok") else ""
                if novo and (len(novo) > max(900, len(texto) * 2.5) or not all(f in novo for f in fatos)):
                    novo = ""
            except Exception as x:  # noqa: BLE001
                print("recados: IA indisponível:", str(x)[:120], flush=True)
                novo = ""
        if not novo:
            novo = variar._local(texto, nome)
        if _h(novo) not in ja and _norm(novo) != _norm(texto):
            import oficiais
            return oficiais.corrigir(novo)
    # último recurso: a variação local + um fecho sorteado até ficar diferente
    for _ in range(20):
        novo = variar._local(texto, nome) + random.choice(["", " 🙂", " 👍", "\nAbraço!", "\nQualquer coisa me chama.", " 😉"])
        if _h(novo) not in ja:
            return novo
    return novo


def previa(linha=1, texto="", quem="todos", dias=30, n=3):
    texto = str(texto or "").strip()
    if len(texto) < 5:
        raise ValueError("escreva o recado")
    alvos = publico(linha, quem, dias)
    ex, feitos = [], []
    for a in (alvos[:n] or [{"nome": ""}]):
        v = versao(texto, _primeiro_nome(a.get("nome")), feitos)
        feitos.append(v)
        ex.append({"para": a.get("nome") or (("+" + a["numero"]) if a.get("numero") else "exemplo"), "texto": v})
    return {"total": len(alvos), "exemplos": ex, "fatos": _fatos(texto),
            "nomes": [a.get("nome") or "+" + a.get("numero", "") for a in alvos[:60]]}


def criar(linha=1, texto="", quem="todos", dias=30):
    texto = str(texto or "").strip()
    if len(texto) < 5:
        raise ValueError("escreva o recado")
    alvos = publico(linha, quem, dias)
    if not alvos:
        raise ValueError("nenhum cliente para receber")
    with _trava:
        d = _ler(linha)
        if d.get("atual") and d["atual"]["status"] in ("enviando", "pausado"):
            raise ValueError("já tem um recado em andamento: termine, pause ou cancele antes")
        d["atual"] = {"id": time.strftime("%Y%m%d%H%M%S"), "criado": time.time(), "texto": texto, "quem": quem, "dias": dias,
                      "status": "enviando", "alvos": [dict(a, st="fila") for a in alvos], "hashes": [], "ultimas": []}
        _salvar(linha, d)
    iniciar(linha)
    return d["atual"]


def mudar(linha, acao):
    with _trava:
        d = _ler(linha)
        a = d.get("atual")
        if not a:
            raise ValueError("nenhum recado")
        if acao == "pausar" and a["status"] == "enviando":
            a["status"] = "pausado"
        elif acao == "continuar" and a["status"] == "pausado":
            a["status"] = "enviando"
        elif acao == "cancelar" and a["status"] in ("enviando", "pausado"):
            a["status"] = "cancelado"
            a["fim"] = time.time()
        else:
            raise ValueError("não dá para " + acao + " agora")
        _salvar(linha, d)
    if acao == "continuar":
        iniciar(linha)
    return estado(linha)


def estado(linha=1):
    d = _ler(linha)
    a = d.get("atual")
    if not a:
        return {"atual": None, "historico": d.get("historico", [])[-10:]}
    cont = {}
    for x in a["alvos"]:
        cont[x["st"]] = cont.get(x["st"], 0) + 1
    return {"atual": {"id": a["id"], "criado": a["criado"], "texto": a["texto"], "quem": a["quem"], "status": a["status"],
                      "total": len(a["alvos"]), "enviados": cont.get("ok", 0), "falhas": cont.get("falhou", 0),
                      "fila": cont.get("fila", 0), "proximo": a.get("proximo", 0), "espera": a.get("espera", ""),
                      "ultimas": a.get("ultimas", [])[-8:]},
            "historico": d.get("historico", [])[-10:]}


def _pode_agora(at, linha):
    """Respeita a proteção do número (silêncio, limite por hora, intervalo) e dá a vez à fila de pagamentos."""
    p = at.C.protecao()
    if at._no_silencio(p):
        return False, f"horário de silêncio (volta às {p.get('silencio_fim')})"
    with at._fila_lock:
        f = at._ler_fila()
        agora = time.time()
        env = [t for t in f.get("enviadas", []) if t > agora - 3600]
        if f.get("itens"):
            return False, "mensagens de pagamento na frente"
        if len(env) >= max(1, int(p.get("max_proativas_hora") or 30)):
            return False, "limite de mensagens por hora (proteção do número)"
        intervalo = max(int(p.get("intervalo_proativas") or 45), 60)
        if env and agora - max(env) < intervalo:
            return False, ""
    return True, ""


def _contar_envio(at):
    with at._fila_lock:
        f = at._ler_fila()
        f.setdefault("enviadas", []).append(time.time())
        at._salvar_fila(f)


def _trabalhar(linha):
    at = linhas.modulos(linha)[0]
    proximo = 0
    while True:
        try:
            d = _ler(linha)
            a = d.get("atual")
            if not a or a["status"] != "enviando":
                break
            alvo = next((x for x in a["alvos"] if x["st"] == "fila"), None)
            if not alvo:
                with _trava:
                    d = _ler(linha)
                    a = d["atual"]
                    a["status"], a["fim"] = "concluido", time.time()
                    d.setdefault("historico", []).append({"id": a["id"], "texto": a["texto"][:200], "total": len(a["alvos"]),
                                                          "enviados": sum(1 for x in a["alvos"] if x["st"] == "ok"),
                                                          "fim": a["fim"]})
                    d["historico"] = d["historico"][-30:]
                    _salvar(linha, d)
                try:
                    import resumo_atend
                    resumo_atend.registrar(f"📣 recado enviado para {sum(1 for x in a['alvos'] if x['st'] == 'ok')} de "
                                           f"{len(a['alvos'])} cliente(s), cada um com um texto diferente.", "ok", f"recado-{a['id']}")
                except Exception:  # noqa: BLE001
                    pass
                break
            pode, porque = _pode_agora(at, linha)
            if not pode or time.time() < proximo:
                with _trava:
                    d = _ler(linha)
                    if d.get("atual"):
                        d["atual"]["espera"] = porque
                        d["atual"]["proximo"] = proximo
                        _salvar(linha, d)
                time.sleep(5)
                continue
            texto = versao(a["texto"], _primeiro_nome(alvo.get("nome")), a.get("ultimas", []) + [])
            with _trava:  # confere que ninguém pausou/cancelou enquanto a IA escrevia, e que o texto é inédito
                d = _ler(linha)
                a = d["atual"]
                if a["status"] != "enviando":
                    continue
                if _h(texto) in a.get("hashes", []):
                    texto = versao(a["texto"], "", [], usar_ia=False) + " " + random.choice(["🙂", "👍", "😉", "🙏"])
            ok, erro = True, ""
            try:
                at.enviar(alvo["chat"], texto)
                at._guardar(alvo["chat"], "bot", texto)  # a Juliana lembra do recado se o cliente responder
                with at._lock:
                    e = at._ler_estado()
                    at._evento(e, alvo["chat"], "📣 recado enviado", texto)
                    at._salvar_estado(e)
            except Exception as x:  # noqa: BLE001
                ok, erro = False, f"{type(x).__name__}: {str(x)[:120]}"
                print("recados: falha ao enviar:", erro, flush=True)
            _contar_envio(at)
            proximo = time.time() + random.uniform(60, 150)  # ritmo de gente: 1 a 2,5 min entre um cliente e outro
            with _trava:
                d = _ler(linha)
                a = d["atual"]
                for x in a["alvos"]:
                    if x["chat"] == alvo["chat"] and x["st"] == "fila":
                        x["st"] = "ok" if ok else "falhou"
                        x["t"] = time.time()
                        if erro:
                            x["erro"] = erro
                if ok:
                    a.setdefault("hashes", []).append(_h(texto))
                    a.setdefault("ultimas", []).append(texto)
                    a["ultimas"] = a["ultimas"][-8:]
                    a.setdefault("enviadas_txt", []).append({"para": alvo.get("nome") or "+" + alvo.get("numero", ""), "x": texto,
                                                             "t": time.time()})
                    a["enviadas_txt"] = a["enviadas_txt"][-MAX_ALVOS:]
                a["espera"], a["proximo"] = "", proximo
                _salvar(linha, d)
        except Exception as x:  # noqa: BLE001
            print("recados:", x, flush=True)
            time.sleep(15)
    with _trava:
        _vivos.discard(linha)


def iniciar(linha=None):
    """Liga o envio (no serviço do painel, que tem a chave do WhatsApp). Sem linha: retoma os recados pendentes."""
    for n in ([linha] if linha else linhas.lista()):
        try:
            n = int(n)
            at = linhas.modulos(n)[0]
            if not getattr(at, "WAHA_KEY", ""):
                continue
            a = _ler(n).get("atual")
            if not a or a["status"] != "enviando":
                continue
            with _trava:
                if n in _vivos:
                    continue
                _vivos.add(n)
            threading.Thread(target=_trabalhar, args=(n,), daemon=True, name=f"recados-{n}").start()
        except Exception as x:  # noqa: BLE001
            print("recados: iniciar:", x, flush=True)
