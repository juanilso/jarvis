"""📡 Agente do Xtream UI: vigia o servidor do Xtream UI e ajuda o atendimento a separar problema GERAL de problema do
cliente.

Como acessa: pelo jarvis-servidor (SSH + banco por túnel). Cadastre o servidor do Xtream UI como PRODUÇÃO
(./servidores-configurar.sh na VPS), com o banco xtream_iptvpro (porta 7999 no próprio servidor) e, de preferência,
um usuário do MySQL só com SELECT. Este módulo só faz consultas fixas de LEITURA (sql_dados recusa escrita);
não reinicia nem altera nada.

O que faz:
- Vigia (a cada 5 min, ajustável): servidores de streaming (sem sinal há mais de 6 min = fora) e canais ao vivo
  (rodando, iniciando, caído, parado, sob demanda), com a mesma regra de status do painel do Xtream UI. Canal que
  estava no ar e cai (por 2 rodadas seguidas) → aviso no Telegram/WhatsApp; quando volta → aviso também.
- Diagnóstico para o atendimento: o robô do WhatsApp escreve [[DIAGNOSTICO:login|canal]] quando o cliente reclama.
  O Jarvis confere a linha (existe, ativa, vencida, bloqueada, limite de telas), o canal citado e o servidor, e
  conta as reclamações recentes. Problema geral → avisa o dono e responde ao cliente que a equipe já está
  resolvendo; problema só do cliente → orientação certa (renovar, fechar outros aparelhos, reiniciar app/roteador).
- Ao cliente vai só o que é dele (situação e vencimento do próprio login). Nunca senha, IP ou dados de outros.
"""
import datetime as dt
import difflib
import hashlib
import json
import os
import re
import threading
import time
import unicodedata

CONFIG_DIR = os.path.expanduser(os.environ.get("CLAUDE_CONFIG_DIR", "~/.claude"))
ARQ = os.path.join(CONFIG_DIR, "jarvis-xtream.json")
ESTADO_ARQ = os.path.join(CONFIG_DIR, "jarvis-xtream-estado.json")
RECLAMACOES = os.path.join(CONFIG_DIR, "jarvis-xtream-reclamacoes.jsonl")
PADRAO = {"ligado": False, "servidor": "", "nome": "Xtream UI", "intervalo_min": 5, "rodadas_para_alerta": 2,
          "reclamacoes_alerta": 3, "janela_min": 30, "ignorar": [], "avisar_volta": True,
          "bouquets_adulto": [], "adulto_auto": True,
          "linha_teste": {}, "testes_por_hora": 0, "reiniciar_auto": False}  # 📺 teste de canais  # 🔞 pacote adulto: IDs dos bouquets (canais + filmes)
ESTADOS = {"no_ar": "🟢 no ar", "iniciando": "🟡 iniciando", "caido": "🔴 caído", "parado": "⚫ parado",
           "sob_demanda": "🔵 sob demanda", "direto": "🔵 direto (sem passar pelo servidor)"}
RUINS = ("caido", "iniciando", "parado")
_trava = threading.Lock()
STATUS = {"rodando": False, "ultimo": 0, "erro": ""}


class Erro(Exception):
    pass


# ------------------------------------------------------------------ configuração
def config():
    c = dict(PADRAO)
    try:
        with open(ARQ, encoding="utf-8") as f:
            c.update({k: v for k, v in json.load(f).items() if k in PADRAO})
    except (OSError, ValueError):
        pass
    return c


def salvar(novo):
    c = config()
    if "servidor" in novo:
        nome = str(novo["servidor"] or "").strip()
        if nome:
            import servidores
            s = servidores.servidor(nome)  # existe?
            if not (s.get("db") or {}).get("usuario"):
                raise Erro(f"o servidor {nome} está cadastrado sem banco: cadastre o banco do Xtream UI "
                           "(xtream_iptvpro, porta 7999) no ./servidores-configurar.sh")
        c["servidor"] = nome
    for k in ("ligado", "avisar_volta"):
        if k in novo:
            c[k] = bool(novo[k])
    for k, lo, hi in (("intervalo_min", 2, 60), ("rodadas_para_alerta", 1, 10), ("reclamacoes_alerta", 2, 50),
                      ("janela_min", 5, 240)):
        if k in novo:
            try:
                c[k] = max(lo, min(hi, int(novo[k])))
            except (TypeError, ValueError):
                pass
    if "nome" in novo:
        c["nome"] = " ".join(str(novo["nome"] or "Xtream UI").split())[:40] or "Xtream UI"
    if "bouquets_adulto" in novo:
        c["bouquets_adulto"] = sorted({int(x) for x in re.findall(r"\d+", str(novo["bouquets_adulto"]))})[:50]
    if "adulto_auto" in novo:
        c["adulto_auto"] = bool(novo["adulto_auto"])
    if "linha_teste_usuario" in novo:  # senha vazia = mantém a guardada
        lt = dict(c.get("linha_teste") or {})
        u = str(novo.get("linha_teste_usuario") or "").strip()
        if u and not LOGIN_OK.fullmatch(u):
            raise Erro("login da linha de teste inválido")
        lt["usuario"] = u
        if str(novo.get("linha_teste_senha") or ""):
            lt["senha"] = str(novo["linha_teste_senha"]).strip()[:60]
        c["linha_teste"] = lt if u else {}
    if "testes_por_hora" in novo:
        c["testes_por_hora"] = max(0, min(_int(novo["testes_por_hora"]), 120))
    if "reiniciar_auto" in novo:
        c["reiniciar_auto"] = bool(novo["reiniciar_auto"])
    if "ignorar" in novo:
        c["ignorar"] = sorted({int(x) for x in re.findall(r"\d+", str(novo["ignorar"]))})[:500]
    os.makedirs(CONFIG_DIR, exist_ok=True)
    with open(ARQ + ".tmp", "w", encoding="utf-8") as f:
        json.dump(c, f, ensure_ascii=False, indent=1)
    os.replace(ARQ + ".tmp", ARQ)
    return c


def configurado():
    c = config()
    return bool(c["ligado"] and c["servidor"])


def _sql(consulta):
    import servidores
    c = config()
    if not c["servidor"]:
        raise Erro("servidor do Xtream UI não configurado (painel → 📡 Xtream UI)")
    try:
        return servidores.sql_dados(c["servidor"], consulta)
    except servidores.Erro as e:
        raise Erro(str(e)) from None


def _int(v, padrao=0):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return padrao


def _norm(t):
    t = unicodedata.normalize("NFKD", str(t or "")).encode("ascii", "ignore").decode().lower()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", t).split())


# ------------------------------------------------------------------ leitura do Xtream UI
Q_CANAIS = ("SELECT s.id, s.stream_display_name AS nome, s.direct_source, ss.server_id, ss.pid, ss.monitor_pid, "
            "ss.stream_status, ss.on_demand, ss.stream_started FROM streams s JOIN streams_sys ss ON ss.stream_id = s.id "
            "WHERE s.type IN (1, 3)")
Q_CANAIS_SIMPLES = ("SELECT s.id, s.stream_display_name AS nome, ss.server_id, ss.pid, ss.monitor_pid, ss.stream_status, "
                    "ss.on_demand, ss.stream_started FROM streams s JOIN streams_sys ss ON ss.stream_id = s.id "
                    "WHERE s.type IN (1, 3)")
Q_SERVIDORES = "SELECT id, server_name, status, last_check_ago FROM streaming_servers"
Q_ASSISTINDO = "SELECT stream_id, COUNT(stream_id) AS n FROM user_activity_now GROUP BY stream_id"


def estado_canal(r):
    """Mesma regra do painel do Xtream UI (admin/functions.php, getStreams → actual_status)."""
    if _int(r.get("direct_source")) == 1:
        return "direto"
    if r.get("monitor_pid") not in (None, "", "0"):
        if _int(r.get("pid")) > 0:
            return "no_ar"
        return "iniciando" if _int(r.get("stream_status")) == 0 else "caido"
    if _int(r.get("on_demand")) == 1:
        return "sob_demanda"
    return "parado"


_cache = {"t": 0, "sit": None}


def situacao(max_idade=60):
    """Foto do momento (guardada por até 1 min, para o atendimento não abrir um túnel a cada cliente)."""
    if _cache["sit"] and time.time() - _cache["t"] < max_idade:
        return _cache["sit"]
    sit = _situacao()
    _cache.update(t=time.time(), sit=sit)
    return sit


def _situacao():
    """Servidores, canais (por servidor) e quantas pessoas assistem."""
    agora = time.time()
    try:
        linhas = _sql(Q_CANAIS)
    except Erro as e:
        if "direct_source" not in str(e):
            raise
        linhas = _sql(Q_CANAIS_SIMPLES)
    servs = {}
    for r in _sql(Q_SERVIDORES):
        visto = _int(r.get("last_check_ago"))
        fora = bool(visto) and agora - visto > 360
        servs[str(r["id"])] = {"id": _int(r["id"]), "nome": r.get("server_name") or f"servidor {r['id']}",
                               "fora": fora, "visto_ha_min": round((agora - visto) / 60) if visto else None}
    try:
        assistindo = {str(r["stream_id"]): _int(r["n"]) for r in _sql(Q_ASSISTINDO)}
    except Erro:
        assistindo = {}
    canais = {}
    for r in linhas:
        chave = f"{r['id']}@{r.get('server_id')}"
        canais[chave] = {"id": _int(r["id"]), "nome": r.get("nome") or f"canal {r['id']}",
                         "servidor": (servs.get(str(r.get("server_id"))) or {}).get("nome", str(r.get("server_id"))),
                         "estado": estado_canal(r), "assistindo": assistindo.get(str(r["id"]), 0),
                         "no_ar_ha_min": round((agora - _int(r.get("stream_started"))) / 60)
                         if _int(r.get("stream_started")) and _int(r.get("pid")) > 0 else None}
    tot = {}
    for c in canais.values():
        tot[c["estado"]] = tot.get(c["estado"], 0) + 1
    return {"quando": time.strftime("%Y-%m-%d %H:%M"), "servidores": list(servs.values()), "canais": canais,
            "totais": tot, "assistindo": sum(assistindo.values())}


def buscar_canal(texto, sit=None, n=3):
    """Canais cujo nome parece com o que o cliente escreveu (ex.: “canal 5”, “aula de inglês”)."""
    alvo = _norm(texto)
    if not alvo:
        return []
    sit = sit or situacao()
    vistos, res = set(), []
    for c in sit["canais"].values():
        nome = _norm(c["nome"])
        if alvo in nome or nome in alvo:
            nota = 1.0
        else:
            nota = difflib.SequenceMatcher(None, alvo, nome).ratio()
            palavras = set(alvo.split()) & set(nome.split())
            nota = max(nota, len(palavras) / max(1, len(set(alvo.split()))) * 0.9)
        if nota >= 0.6:
            res.append((nota, c))
    res.sort(key=lambda x: (-x[0], x[1]["estado"] != "no_ar"))
    out = []
    for _n, c in res:
        if c["id"] not in vistos:
            vistos.add(c["id"])
            # o mesmo canal em vários servidores: junta (no ar se em algum está no ar)
            mesmos = [x for x in sit["canais"].values() if x["id"] == c["id"]]
            melhor = min(mesmos, key=lambda x: (x["estado"] != "no_ar", x["estado"] not in ("sob_demanda", "direto")))
            out.append({**melhor, "servidores": [f"{x['servidor']}: {ESTADOS[x['estado']]}" for x in mesmos]})
        if len(out) >= n:
            break
    return out


LOGIN_OK = re.compile(r"[A-Za-z0-9._@-]{3,40}")


def linha(login):
    """Situação do login (linha) do cliente. Só dados seguros: nada de senha, IP ou aparelho."""
    login = str(login or "").strip()
    try:
        import painel_api
        vs = painel_api.variantes_login(login)
    except Exception:  # noqa: BLE001
        vs = [login] if LOGIN_OK.fullmatch(login) else []
    vs = [v for v in vs if LOGIN_OK.fullmatch(v)]
    if not vs:
        return {"login": login, "situacao": "invalido"}
    rs = []
    for v in vs:  # o que o cliente mandou pode vir com *negrito*, espaço, ponto ou maiúscula
        rs = _sql("SELECT id, username, exp_date, enabled, admin_enabled, max_connections, is_trial FROM users "
                  f"WHERE username = '{v}' LIMIT 1")
        if rs:
            break
    if not rs:
        return {"login": login, "situacao": "nao_encontrada"}
    r = rs[0]
    uid = _int(r["id"])
    try:
        conex = _sql("SELECT a.stream_id, s.stream_display_name AS nome FROM user_activity_now a "
                     f"LEFT JOIN streams s ON s.id = a.stream_id WHERE a.user_id = {uid}")
    except Erro:
        conex = []
    exp = _int(r.get("exp_date")) or None
    maxc = _int(r.get("max_connections"), 1) or 1
    info = {"login": r.get("username") or login, "vencimento": dt.datetime.fromtimestamp(exp).strftime("%d/%m/%Y %H:%M")
            if exp else "sem vencimento", "exp": exp, "telas": maxc, "em_uso": len(conex),
            "assistindo": [c.get("nome") or f"canal {c.get('stream_id')}" for c in conex][:5],
            "teste": _int(r.get("is_trial")) == 1}
    if _int(r.get("admin_enabled"), 1) == 0:
        info["situacao"] = "bloqueada"
    elif _int(r.get("enabled"), 1) == 0:
        info["situacao"] = "desativada"
    elif exp and exp < time.time():
        info["situacao"] = "vencida"
    elif len(conex) >= maxc:
        info["situacao"] = "limite"
    else:
        info["situacao"] = "ok"
    return info


# ------------------------------------------------------------------ diagnóstico de reclamação
def _reclamacoes(janela_min, canal_id=None):
    desde = time.time() - janela_min * 60
    n, chats = 0, set()
    try:
        with open(RECLAMACOES, encoding="utf-8") as f:
            for x in f.readlines()[-2000:]:
                try:
                    r = json.loads(x)
                except ValueError:
                    continue
                if r.get("t", 0) >= desde and (canal_id is None or r.get("canal") == canal_id) and r.get("chat") not in chats:
                    chats.add(r.get("chat"))
                    n += 1
    except OSError:
        pass
    return n


def _anotar_reclamacao(chat, login, canal_id, tipo):
    os.makedirs(CONFIG_DIR, exist_ok=True)
    with open(RECLAMACOES, "a", encoding="utf-8") as f:
        f.write(json.dumps({"t": time.time(), "quando": time.strftime("%Y-%m-%d %H:%M"),
                            "chat": hashlib.sha1(str(chat or login).encode()).hexdigest()[:12],
                            "canal": canal_id, "tipo": tipo}) + "\n")


def diagnostico(login="", canal="", chat="", avisar=True, registrar=True):
    """Confere se o problema que o cliente relatou existe de verdade. Devolve
    {"tipo", "cliente": texto para o cliente, "dono": texto para o dono ou "", "detalhes"}."""
    c = config()
    sit = situacao()
    achados = buscar_canal(canal, sit) if canal else []
    ch = achados[0] if achados else None
    servs_fora = [s["nome"] for s in sit["servidores"] if s["fora"]]
    total_canais = len({x["id"] for x in sit["canais"].values()})
    ruins = {x["id"] for x in sit["canais"].values() if x["estado"] in ("caido", "iniciando")}
    li = linha(login) if login else None
    tipo, cliente, dono = "pontual", "", ""
    nome_ch = f"*{ch['nome']}*" if ch else "o canal"
    if servs_fora and len(servs_fora) == len(sit["servidores"]):
        tipo = "geral_servidor"
    elif ch and ch["estado"] in ("caido", "iniciando", "parado"):
        tipo = "geral_canal"
    elif total_canais and len(ruins) >= max(3, total_canais * 0.3):
        tipo = "geral_servidor"
    if tipo == "pontual" and li:
        if li["situacao"] in ("nao_encontrada", "invalido"):
            tipo = "login_errado"
        elif li["situacao"] in ("vencida", "bloqueada", "desativada", "limite"):
            tipo = "linha_" + li["situacao"]
    if registrar:
        _anotar_reclamacao(chat, login, ch["id"] if ch else None, tipo)
    recentes = _reclamacoes(c["janela_min"], ch["id"] if ch and tipo == "pontual" else None)
    if tipo == "pontual" and recentes >= c["reclamacoes_alerta"]:
        tipo = "possivel_geral"
    if tipo == "geral_servidor":
        cliente = ("Conferi aqui e identifiquei uma instabilidade geral no nosso servidor agora. 🙏 A equipe técnica já "
                   "foi avisada e está resolvendo. Não precisa mexer em nada aí: assim que normalizar, volta sozinho.")
        dono = (f"🔴 {c['nome']}: cliente reclamou e o servidor está com problema geral"
                + (f" (sem sinal: {', '.join(servs_fora)})" if servs_fora else f" ({len(ruins)} canais caídos/iniciando)"))
    elif tipo == "geral_canal":
        cliente = (f"Conferi aqui: {nome_ch} está "
                   + ("fora do ar no momento" if ch["estado"] == "parado" else "com instabilidade no nosso servidor neste momento")
                   + ". 🙏 A equipe técnica já foi avisada. Enquanto isso os outros canais funcionam normalmente.")
        dono = f"🔴 {c['nome']}: cliente reclamou de {ch['nome']} e ele está {ESTADOS[ch['estado']]} ({'; '.join(ch['servidores'])})"
    elif tipo == "possivel_geral":
        cliente = ("Recebi! 🙏 Estou vendo outras pessoas relatando o mesmo agora, então já passei para a equipe técnica "
                   "conferir no servidor. Te aviso por aqui.")
        dono = (f"🟠 {c['nome']}: {recentes} clientes reclamaram nos últimos {c['janela_min']} min"
                + (f" de {ch['nome']}" if ch else "") + ", mas o painel mostra tudo no ar. Vale conferir a fonte/qualidade.")
    elif tipo == "linha_vencida":
        cliente = (f"Conferi o seu acesso *{li['login']}*: ele venceu em {li['vencimento']}, por isso não está "
                   "carregando. Quer renovar? Te passo como fazer. 🙂")
    elif tipo in ("linha_bloqueada", "linha_desativada"):
        cliente = (f"Conferi o seu acesso *{li['login']}* e ele está bloqueado no sistema. Já chamei o atendente para "
                   "verificar com você. 🙏")
        dono = f"🟠 {c['nome']}: o login {li['login']} reclamou e está {li['situacao']} no painel"
    elif tipo == "linha_limite":
        cliente = (f"Conferi o seu acesso *{li['login']}*: ele já está aberto em {li['em_uso']} de {li['telas']} "
                   f"tela{'s' if li['telas'] > 1 else ''} agora. Feche o aplicativo nos outros aparelhos, espere 1 ou 2 "
                   "minutinhos e abra de novo. 🙂")
    elif tipo == "login_errado":
        cliente = (f"Não encontrei o login *{login}* aqui. 🤔 Confere pra mim como ele aparece no aplicativo "
                   "(usuário), letra por letra?")
    else:
        partes = []
        if li and li["situacao"] == "ok":
            partes.append(f"seu acesso *{li['login']}* está ativo" + (f" (vence {li['vencimento']})" if li.get("exp") else ""))
        if ch:
            partes.append(f"{nome_ch} está funcionando normalmente no servidor")
        elif not servs_fora:
            partes.append("o servidor está funcionando normalmente")
        cliente = ("Conferi aqui: " + " e ".join(partes) + ". ✅ Então deve ser algo na conexão ou no aparelho. Tenta "
                   "assim:\n1️⃣ Feche e abra o aplicativo\n2️⃣ Desligue o roteador (e a TV/TV box) da tomada por 30 "
                   "segundos e ligue de novo\n3️⃣ Teste outro canal\nSe continuar, me avisa que chamo o atendente. 🙏")
    if dono and avisar:
        _avisar_uma_vez(f"diag:{tipo}:{ch['id'] if ch else ''}", dono, 30 * 60)
    return {"tipo": tipo, "cliente": cliente, "dono": dono, "linha": li, "canal": ch, "reclamacoes_recentes": recentes,
            "servidores_fora": servs_fora}


# ------------------------------------------------------------------ vigia
def _estado():
    try:
        with open(ESTADO_ARQ, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _gravar_estado(e):
    os.makedirs(CONFIG_DIR, exist_ok=True)
    with open(ESTADO_ARQ + ".tmp", "w", encoding="utf-8") as f:
        json.dump(e, f, ensure_ascii=False)
    os.replace(ESTADO_ARQ + ".tmp", ESTADO_ARQ)


def _avisar(texto):
    try:
        import vigia_servidores
        vigia_servidores._avisar(texto)
    except Exception:  # noqa: BLE001
        pass
    try:
        import panorama
        panorama.registrar_aviso("xtream", texto)
    except Exception:  # noqa: BLE001
        pass


def _avisar_uma_vez(chave, texto, intervalo):
    with _trava:
        e = _estado()
        av = e.setdefault("avisos", {})
        if time.time() - av.get(chave, 0) < intervalo:
            return False
        av[chave] = time.time()
        _gravar_estado(e)
    _avisar(texto)
    return True


def rodada(avisar=True):
    """Uma verificação: compara com a anterior e avisa o que caiu e o que voltou."""
    c = config()
    with _trava:
        e = _estado()
        try:
            sit = situacao(max_idade=0)
        except Exception as x:  # noqa: BLE001
            e["falhas"] = e.get("falhas", 0) + 1
            e["ultimo_erro"] = str(x)[:300]
            _gravar_estado(e)
            STATUS["erro"] = str(x)[:300]
            if avisar and e["falhas"] == 2:
                _avisar(f"⚠️ {c['nome']}: não consegui consultar o servidor 2 vezes seguidas ({str(x)[:150]}). "
                        "Pode ser o servidor fora ou o acesso SSH/banco.")
            return {"erro": str(x)}
        voltou_conexao = e.get("falhas", 0) >= 2
        e["falhas"], STATUS["erro"] = 0, ""
        ant = e.get("canais", {})
        novos, caidos, voltaram = {}, [], []
        ign = set(c["ignorar"])
        for k, ch in sit["canais"].items():
            a = ant.get(k, {})
            ruim = ch["estado"] in ("caido", "iniciando") or (ch["estado"] == "parado" and a.get("ja_no_ar"))
            n = {"estado": ch["estado"], "ruim_seguidas": (a.get("ruim_seguidas", 0) + 1) if ruim else 0,
                 "ja_no_ar": ch["estado"] == "no_ar" or (a.get("ja_no_ar") and ch["estado"] != "parado"),
                 "alertado": a.get("alertado", False), "desde": a.get("desde") if a.get("estado") == ch["estado"]
                 else time.strftime("%H:%M")}
            if ch["estado"] == "parado" and not a.get("ja_no_ar"):
                n["ja_no_ar"] = False  # parado de propósito (nunca esteve no ar desde que vigio): não alerta
            if ch["id"] not in ign:
                if ruim and n["ruim_seguidas"] >= c["rodadas_para_alerta"] and not n["alertado"]:
                    n["alertado"] = True
                    caidos.append(ch)
                elif not ruim and a.get("alertado"):
                    n["alertado"] = False
                    if ch["estado"] in ("no_ar", "sob_demanda", "direto"):
                        voltaram.append(ch)
            novos[k] = n
        servs_ant = e.get("servidores", {})
        serv_fora, serv_volta, sv = [], [], {}
        for s in sit["servidores"]:
            a = servs_ant.get(str(s["id"]), {})
            sv[str(s["id"])] = {"fora": s["fora"]}
            if s["fora"] and not a.get("fora"):
                serv_fora.append(s)
            elif not s["fora"] and a.get("fora"):
                serv_volta.append(s)
        e.update(canais=novos, servidores=sv, ultima=sit["quando"], totais=sit["totais"], assistindo=sit["assistindo"],
                 problemas=[{"nome": ch["nome"], "servidor": ch["servidor"], "estado": ch["estado"],
                             "desde": novos[k].get("desde")} for k, ch in sit["canais"].items()
                            if novos[k]["ruim_seguidas"] and ch["id"] not in ign][:50])
        _gravar_estado(e)
    STATUS["ultimo"] = time.time()
    if avisar:
        msgs = []
        if voltou_conexao:
            msgs.append("🟢 voltei a conseguir consultar o servidor")
        msgs += [f"🔴 servidor {s['nome']} sem sinal há {s['visto_ha_min']} min" for s in serv_fora]
        msgs += [f"🟢 servidor {s['nome']} voltou" for s in serv_volta]
        if caidos:
            msgs.append("🔴 caiu: " + "; ".join(f"{x['nome']} ({x['servidor']}, {ESTADOS[x['estado']]}"
                                                 + (f", {x['assistindo']} assistindo" if x['assistindo'] else "") + ")"
                                                 for x in caidos[:15]) + (f" e mais {len(caidos) - 15}" if len(caidos) > 15 else ""))
        if voltaram and c["avisar_volta"]:
            msgs.append("🟢 voltou: " + ", ".join(x["nome"] for x in voltaram[:15]))
        if msgs:
            _avisar(f"📡 *{c['nome']}*\n" + "\n".join(msgs))
    return {"ok": True, "totais": sit["totais"], "caidos": [x["nome"] for x in caidos],
            "voltaram": [x["nome"] for x in voltaram], "assistindo": sit["assistindo"]}


# ------------------------------------------------------------------ 🔞 pacote adulto (escrita única e fixa)
ALTERACOES = os.path.join(CONFIG_DIR, "jarvis-xtream-alteracoes.jsonl")


def bouquets():
    """Pacotes (bouquets) do servidor, para você marcar quais são os de conteúdo adulto."""
    rs = _sql("SELECT id, bouquet_name FROM bouquets ORDER BY id")
    sugestao = re.compile(r"adult|xxx|\+ ?18|18 ?\+|hot|sexy|er[oó]tic|playboy|venus", re.I)
    return [{"id": int(r["id"]), "nome": r.get("bouquet_name") or "", "parece_adulto": bool(sugestao.search(r.get("bouquet_name") or ""))}
            for r in rs]


def _gravar_bouquet(uid, novo_json):
    """A ÚNICA escrita do agente do Xtream UI: o campo bouquet de UM cliente (id numérico, JSON de números)."""
    import servidores
    if not re.fullmatch(r"\[[\d,\" ]*\]", novo_json):
        raise Erro("pacote em formato inesperado")
    s = servidores.servidor(config()["servidor"])
    with servidores._Banco(s) as b:
        code, saida = b.rodar(["mysql", "-B", s["db"]["banco"]],
                              entrada=f"UPDATE users SET bouquet='{novo_json}' WHERE id={int(uid)} LIMIT 1;\n"
                                      "SELECT ROW_COUNT() AS n;\n", timeout=60)
    if code:
        raise Erro("o banco recusou (o usuário do MySQL precisa de UPDATE na tabela users): " + saida.strip()[-200:])
    servidores._auditar(s, "sql-auto", f"UPDATE users SET bouquet=… WHERE id={int(uid)}", True, {"pacote": novo_json})


def pacote_adulto(login, incluir=True, chat="", quem="Juliana"):
    """Inclui (ou tira) os pacotes adulto no cadastro do cliente. Guarda o antes/depois para desfazer."""
    c = config()
    ids = [int(x) for x in c.get("bouquets_adulto") or []]
    if not ids:
        raise Erro("os pacotes adulto não estão configurados (painel → 📡 Xtream UI → Pacotes adulto)")
    login = str(login or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9._@-]{3,60}", login):
        raise Erro("login inválido")
    rs = _sql(f"SELECT id, username, bouquet FROM users WHERE username = '{login}' LIMIT 2")
    if len(rs) != 1:
        raise Erro("login não encontrado no servidor" if not rs else "mais de um cadastro com esse login")
    r = rs[0]
    try:
        atual = json.loads(r.get("bouquet") or "[]")
    except ValueError:
        raise Erro("o pacote atual do cliente está num formato que eu não conheço: faça pelo painel do Xtream")
    como_texto = bool(atual) and all(isinstance(x, str) for x in atual)
    atual_int = [int(x) for x in atual if str(x).isdigit()]
    if incluir:
        novo = atual_int + [i for i in ids if i not in atual_int]
    else:
        novo = [i for i in atual_int if i not in ids]
    if novo == atual_int:
        return {"mudou": False, "login": login, "texto": "já estava assim"}
    novo_json = json.dumps([str(x) for x in novo] if como_texto else novo, separators=(",", ":"))
    _gravar_bouquet(r["id"], novo_json)
    reg = {"t": time.time(), "id": secrets_token(), "login": login, "uid": int(r["id"]), "acao": "incluir" if incluir else "remover",
           "antes": r.get("bouquet") or "[]", "depois": novo_json, "chat": chat, "quem": quem}
    with open(ALTERACOES, "a", encoding="utf-8") as f:
        f.write(json.dumps(reg, ensure_ascii=False) + "\n")
    try:
        import resumo_atend
        resumo_atend.registrar(f"🔞 pacote adulto {'incluído no' if incluir else 'retirado do'} login {login} ({quem})", "ok")
    except Exception:  # noqa: BLE001
        pass
    return {"mudou": True, "login": login, "reg": reg["id"]}


def secrets_token():
    import secrets
    return secrets.token_hex(4)


def alteracoes(n=100):
    try:
        linhas = open(ALTERACOES, encoding="utf-8").readlines()[-n:]
    except OSError:
        return []
    out = []
    for ln in reversed(linhas):
        try:
            out.append(json.loads(ln))
        except ValueError:
            continue
    return out


def desfazer_alteracao(reg_id):
    """Volta o pacote do cliente para como estava antes daquela alteração automática."""
    a = next((x for x in alteracoes(1000) if x.get("id") == reg_id), None)
    if not a:
        raise Erro("alteração não encontrada")
    if a.get("via") == "api":  # 🔞 feito pela API do painel: desfazer = a ação contrária
        import painel_api
        try:
            r = painel_api.adulto(a["login"], a.get("acao") != "incluir")
        except painel_api.ErroPainel as e:
            raise Erro(f"a API não desfez: {e}")
        return f"⟲ conteúdo adulto {'retirado do' if a.get('acao') == 'incluir' else 'devolvido ao'} login {a['login']}" + ("" if r["mudou"] else " (já estava assim)")
    if a.get("tabela") == "streams":  # troca de fonte de canal: volta a ordem antiga das fontes
        import servidores
        antes = a["antes"]
        if "'" in antes:
            raise Erro("não consigo desfazer com segurança: ajuste pelo painel do Xtream")
        s = servidores.servidor(config()["servidor"])
        with servidores._Banco(s) as b:
            code, saida = b.rodar(["mysql", "-B", s["db"]["banco"]],
                                  entrada=f"UPDATE streams SET stream_source='{antes}' WHERE id={int(a['uid'])} LIMIT 1;\n",
                                  timeout=60)
        if code:
            raise Erro("o banco recusou: " + saida.strip()[-200:])
    else:
        antes = re.sub(r"\s", "", a["antes"] or "[]")
        _gravar_bouquet(a["uid"], antes)
    with open(ALTERACOES, "a", encoding="utf-8") as f:
        f.write(json.dumps({"t": time.time(), "id": secrets_token(), "login": a["login"], "uid": a["uid"],
                            "acao": f"desfez {a['id']}", "antes": a["depois"], "depois": antes, "quem": "dono (painel)"},
                           ensure_ascii=False) + "\n")
    return f"⟲ {a['login']} voltou como estava" if a.get("tabela") == "streams" else f"⟲ pacote do login {a['login']} voltou como estava"


def resumo_texto():
    c, e = config(), _estado()
    if not c["servidor"]:
        return f"📡 {c['nome']}: não configurado."
    t = e.get("totais") or {}
    linhas = [f"📡 {c['nome']} ({c['servidor']}) · última verificação {e.get('ultima', '—')}"
              + (f" · ⚠️ {e.get('ultimo_erro')}" if e.get("falhas") else ""),
              "Canais: " + (", ".join(f"{ESTADOS[k]} {v}" for k, v in t.items()) or "—")
              + f" · {e.get('assistindo', 0)} pessoas assistindo"]
    for p in (e.get("problemas") or [])[:20]:
        linhas.append(f"  {ESTADOS.get(p['estado'], p['estado'])} {p['nome']} ({p['servidor']}) desde {p.get('desde') or '?'}")
    return "\n".join(linhas)


_amostra = {"t": 0}


def _laco():
    while True:
        c = config()
        try:
            if c["ligado"] and c["servidor"]:
                STATUS["rodando"] = True
                rodada()
                if c.get("testes_por_hora") and time.time() - _amostra["t"] > 3600:  # 📺 teste por amostragem
                    _amostra["t"] = time.time()
                    import xtream_canais
                    threading.Thread(target=xtream_canais.amostra, args=(c["testes_por_hora"],), daemon=True).start()
        except Exception as x:  # noqa: BLE001
            print("xtream: rodada falhou:", x, flush=True)
        finally:
            STATUS["rodando"] = False
        time.sleep(max(2, c["intervalo_min"]) * 60)


def iniciar():
    threading.Thread(target=_laco, daemon=True, name="xtream").start()


REGRA = """XTREAM UI (servidor de streaming do dono): `jarvis-xtream situacao` (canais e servidores agora),
`jarvis-xtream linha <login>` (situação da linha de um cliente), `jarvis-xtream canal <nome>` e
`jarvis-xtream diagnostico <login> [canal]` (é geral ou só do cliente?).
BASE DE CLIENTES (leia antes /opt/jarvis-bots/referencias/xtream-banco.md — tabelas, o que é teste/vencido/bloqueado/
desativado/ativo, datas em UNIX timestamp): `jarvis-xtream base esquema` · `jarvis-xtream base contar <tipo> --de AAAA-MM
--ate AAAA-MM [--por-mes] [--campo vence]` · `jarvis-xtream base backup` (banco inteiro, pode fazer quando o dono
pedir) · `jarvis-xtream base limpar <tipo> --de … --ate … --motivo "…"` (proposta: o dono aprova; backup e desfazer).
Alteração pontual em login: `jarvis-servidor propor`. O dono QUER que você faça essas tarefas quando ele pedir
(recorrentes, por voz): siga esse caminho com aprovação em vez de dizer que é produção. Canais/servidores do Xtream:
só leitura, menos o teste e o ajuste de canal:
CANAL COM PROBLEMA (cliente reclamou, a Juliana ou o dono pediu): `jarvis-xtream canais testar <id|nome>` testa as fontes
(no próprio servidor) e a saída, e diz o diagnóstico; `jarvis-xtream canais amostra --n 20` testa por amostragem
(reclamados → caídos → mais assistidos → sorteio); para ajustar, PROPONHA: `jarvis-xtream canais propor <canal>
reiniciar` ou `… propor <canal> fonte --fonte N` (põe a fonte boa em 1º e reinicia) — o dono aprova no 🗄.
Todas as fontes fora = a origem caiu: diga ao dono para trocar a fonte/fornecedor. Rotina: o painel testa sozinho
`testes_por_hora` canais por hora se o dono ligar (📡 Xtream UI)."""


def main(argv=None):
    import argparse
    import sys
    ap = argparse.ArgumentParser(prog="jarvis-xtream", description="Agente do Xtream UI (só leitura)")
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == "canais":  # 📺 testar / amostra / historico / propor (xtream_canais.py)
        import xtream_canais
        return xtream_canais.cli(argv[1:])
    if argv and argv[0] == "base":  # 🗃 contar / esquema / backup / limpar (xtream_base.py)
        import xtream_base
        return xtream_base.cli(argv[1:])
    ap.add_argument("acao", choices=["situacao", "linha", "canal", "diagnostico", "rodada", "config", "base"])
    ap.add_argument("args", nargs="*")
    a = ap.parse_args(argv)
    try:
        if a.acao == "situacao":
            rodada(avisar=False)
            print(resumo_texto())
        elif a.acao == "linha":
            print(json.dumps(linha(a.args[0] if a.args else ""), ensure_ascii=False, indent=1))
        elif a.acao == "canal":
            print(json.dumps(buscar_canal(" ".join(a.args)), ensure_ascii=False, indent=1))
        elif a.acao == "diagnostico":
            r = diagnostico(a.args[0] if a.args else "", " ".join(a.args[1:]), avisar=False, registrar=False)
            print(json.dumps({k: r[k] for k in ("tipo", "cliente", "dono", "reclamacoes_recentes")}, ensure_ascii=False, indent=1))
        elif a.acao == "rodada":
            print(json.dumps(rodada(avisar=False), ensure_ascii=False))
        else:
            print(json.dumps(config(), ensure_ascii=False, indent=1))
    except (Erro, Exception) as e:  # noqa: BLE001
        print("erro:", e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
