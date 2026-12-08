"""🗄 Alterações no banco de PRODUÇÃO com a sua aprovação (ex.: logins antigos na tabela `users` do Xtream UI).

Produção continua só leitura para os agentes. O caminho para alterar é este, e sempre passa por você:
1. PROPOR (o Jarvis, por `jarvis-servidor propor`): só UPDATE ou DELETE, um comando, com WHERE, numa tabela
   liberada no painel (padrão: `users` — clientes; nunca `reg_users`, os administradores). O Jarvis confere quantas
   linhas o WHERE pega e mostra uma amostra (sem colunas de senha). Nada é alterado.
2. APROVAR (só você): no painel (🗄 Alterações no banco, com a senha do painel ou o 📲 código) ou no Telegram
   (`/aprovar_sql ID CÓDIGO`, com o código que chegou junto da proposta). O código fica só na memória do painel e o
   SQL aprovado é conferido por hash: se alguém trocar a proposta depois, não executa.
3. EXECUTAR: confere de novo a contagem (mudou muito → não executa), faz o BACKUP das linhas que vão mudar (para
   desfazer) e da tabela inteira (segurança extra), executa com LIMIT no número de linhas da prévia e registra.
4. RELATÓRIO + ⟲ DESFAZER: cada alteração fica registrada (quem, quando, SQL, motivo, linhas, backups). Desfazer
   regrava as linhas como estavam (REPLACE), também com a sua aprovação.
"""
import datetime
import gzip
import hashlib
import json
import os
import re
import secrets
import tempfile
import threading
import time

import jarvis_core as core

DIR = os.path.join(core.CONFIG_DIR, "banco-mudancas")
BACKUPS = os.path.join(DIR, "backups")
MAX_LINHAS = 20000
TOLERANCIA = 0.10  # a contagem na hora de executar pode variar até 10% (mín. 5 linhas) da prévia
SENSIVEIS = re.compile(r"pass|senha|token|secret|hash|salt|key", re.I)
_lock = threading.Lock()
_codigos = {}  # id → {"cod": "123456", "hash": sha do SQL, "erros": 0, "t": ...}  (só na memória do painel)


class Erro(Exception):
    pass


def _cfg():
    try:
        import painel_api
        tabs = str(painel_api.config().get("tabelas_editaveis", "users") or "")
    except Exception:  # noqa: BLE001
        tabs = "users"
    return [t.strip().lower() for t in tabs.split(",") if re.fullmatch(r"\w+", t.strip())]


def _arq(pid):
    if not re.fullmatch(r"[a-z0-9]{6,12}", str(pid)):
        raise Erro("id inválido")
    return os.path.join(DIR, f"{pid}.json")


def _ler(pid):
    try:
        return json.load(open(_arq(pid), encoding="utf-8"))
    except (OSError, ValueError):
        raise Erro(f"proposta {pid} não encontrada")


def _gravar(p):
    os.makedirs(DIR, exist_ok=True)
    tmp = _arq(p["id"]) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(p, f, ensure_ascii=False, indent=1)
    os.replace(tmp, _arq(p["id"]))


def _hash(sql):
    return hashlib.sha256(re.sub(r"\s+", " ", sql.strip()).encode()).hexdigest()


# ------------------------------------------------------------------ validação
CMD = re.compile(r"^\s*(UPDATE)\s+`?(\w+)`?\s+SET\s+(.+?)\s+WHERE\s+(.+?)\s*;?\s*$|"
                 r"^\s*(DELETE)\s+FROM\s+`?(\w+)`?\s+WHERE\s+(.+?)\s*;?\s*$", re.I | re.S)


def analisar(sql):
    """Devolve {"tipo","tabela","set","where"} ou levanta Erro explicando o que não pode."""
    import servidores
    sql = servidores._sem_comentarios(str(sql or "")).strip()
    if not sql:
        raise Erro("SQL vazio")
    if len(servidores._comandos_sql(sql)) != 1:
        raise Erro("um comando por vez")
    m = CMD.match(sql)
    if not m:
        raise Erro("só UPDATE <tabela> SET … WHERE … ou DELETE FROM <tabela> WHERE … (sempre com WHERE)")
    if m.group(1):
        tipo, tabela, sets, where = "UPDATE", m.group(2), m.group(3), m.group(4)
    else:
        tipo, tabela, sets, where = "DELETE", m.group(6), "", m.group(7)
    if re.search(r"\b(join|select|union|limit|order\s+by|into|sleep|benchmark|load_file|outfile)\b|@@|;", f"{sets} {where}", re.I):
        raise Erro("sem JOIN, subconsulta, LIMIT, ORDER BY ou funções do servidor (o Jarvis põe o LIMIT sozinho)")
    if re.fullmatch(r"\s*\(?\s*(1\s*=\s*1|true|1)\s*\)?\s*", where, re.I):
        raise Erro("WHERE que pega a tabela inteira não é aceito")
    if tabela.lower() not in _cfg():
        raise Erro(f"a tabela {tabela} não está liberada para alteração (painel → 🗄 Alterações no banco; "
                   f"liberadas: {', '.join(_cfg()) or 'nenhuma'})")
    return {"tipo": tipo, "tabela": tabela, "set": sets.strip(), "where": where.strip(), "sql": sql.rstrip(";").strip()}


# ------------------------------------------------------------------ propor (agente) — não altera nada
def propor(servidor, sql, motivo, origem="jarvis"):
    import servidores
    s = servidores.servidor(servidor)
    if not (s.get("db") or {}).get("banco"):
        raise Erro(f"o servidor {servidor} não tem banco cadastrado")
    a = analisar(sql)
    motivo = " ".join(str(motivo or "").split())[:400]
    if len(motivo) < 5:
        raise Erro("diga o motivo (--motivo \"...\"): ele vai no relatório")
    cont = servidores.sql_dados(servidor, f"SELECT COUNT(*) AS n FROM `{a['tabela']}` WHERE {a['where']}", auditar=True)
    n = int((cont or [{"n": 0}])[0]["n"] or 0)
    total = int((servidores.sql_dados(servidor, f"SELECT COUNT(*) AS n FROM `{a['tabela']}`") or [{"n": 0}])[0]["n"] or 0)
    if n == 0:
        raise Erro("o WHERE não pega nenhuma linha: nada a alterar")
    if n > MAX_LINHAS:
        raise Erro(f"o WHERE pega {n} linhas (máximo {MAX_LINHAS} por alteração): divida em partes")
    amostra = servidores.sql_dados(servidor, f"SELECT * FROM `{a['tabela']}` WHERE {a['where']} LIMIT 12")
    amostra = [{k: v for k, v in r.items() if not SENSIVEIS.search(k)} for r in amostra]
    pid = secrets.token_hex(4)
    p = {"id": pid, "servidor": servidor, "banco": s["db"]["banco"], "ambiente": s["ambiente"], **a, "motivo": motivo,
         "linhas": n, "total_tabela": total, "amostra": amostra, "status": "nova", "criada": time.time(), "origem": origem,
         "hash": _hash(a["sql"])}
    _gravar(p)
    return p


def texto_proposta(p, codigo=None):
    if p.get("tipo") == "SISTEMA":
        import servidor_mudancas
        t = servidor_mudancas.texto(p)
        if codigo:
            t += (f"\n🔐 Para executar: /aprovar_sql {p['id']} {codigo}\n(ou aprove no painel → 🗄 Alterações no banco).")
        return t
    pct = f" ({p['linhas'] * 100 / p['total_tabela']:.1f}% da tabela)" if p.get("total_tabela") else ""
    t = (f"🗄 Proposta de alteração #{p['id']} — {p['servidor']} ({p['ambiente']})\n"
         f"Motivo: {p['motivo']}\n{p['tipo']} em `{p['tabela']}`: {p['linhas']} linha(s){pct}\n"
         f"SQL: {p['sql'][:600]}\n")
    if codigo:
        t += (f"\n🔐 Para executar: /aprovar_sql {p['id']} {codigo}\n(ou aprove no painel → 🗄 Alterações no banco). "
              "Antes de executar eu faço backup das linhas e da tabela; dá para desfazer.")
    return t


def anunciar_novas():
    """Painel (processo web): propostas novas → código na memória + aviso no Telegram."""
    import rotinas
    if not os.path.isdir(DIR):
        return
    for n in os.listdir(DIR):
        if not n.endswith(".json"):
            continue
        try:
            p = json.load(open(os.path.join(DIR, n), encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if p.get("status") != "nova":
            continue
        cod = f"{secrets.randbelow(1000000):06d}"
        with _lock:
            _codigos[p["id"]] = {"cod": cod, "hash": p["hash"], "erros": 0, "t": time.time()}
            p["status"] = "aguardando"
            _gravar(p)
        rotinas.avisar_telegram(texto_proposta(p, cod))


# ------------------------------------------------------------------ aprovar / executar
def _conferir(pid, codigo=None, senha_ok=False, hash_visto=None):
    p = _ler(pid)
    if p["status"] != "aguardando":
        raise Erro(f"a proposta #{pid} está {p['status']}")
    if time.time() - p["criada"] > 24 * 3600:
        p["status"] = "expirada"
        _gravar(p)
        raise Erro("proposta expirada (24 h): peça ao Jarvis para propor de novo")
    mem = _codigos.get(pid)
    if p["tipo"] == "CANAL":
        ok_h = p["hash"] == hashlib.sha256(json.dumps(p["params"], sort_keys=True).encode()).hexdigest()
    elif p["tipo"] == "SISTEMA":
        import servidor_mudancas
        ok_h = p["hash"] == servidor_mudancas._hash(p)
    elif p["tipo"] == "LIMPEZA":
        import xtream_base
        ok_h = p["hash"] == hashlib.sha256(json.dumps([p["params"], xtream_base.condicao(**p["params"]) +
                                                       " AND u.id NOT IN (SELECT user_id FROM user_activity_now)"],
                                                      sort_keys=True).encode()).hexdigest() and \
            p["where"] == xtream_base.condicao(**p["params"]) + " AND u.id NOT IN (SELECT user_id FROM user_activity_now)"
    else:
        ok_h = p["hash"] == _hash(p["sql"])
    if not ok_h or (mem and mem["hash"] != p["hash"]) or (hash_visto and hash_visto != p["hash"]):
        raise Erro("o SQL da proposta mudou depois de proposto: não executo (peça para propor de novo)")
    if senha_ok:
        return p
    if not mem:
        raise Erro("o código desta proposta expirou (o painel reiniciou): aprove pelo painel com a senha")
    if str(codigo or "").strip() != mem["cod"]:
        mem["erros"] += 1
        if mem["erros"] >= 5:
            _codigos.pop(pid, None)
            p["status"] = "recusada"
            p["nota"] = "5 códigos errados"
            _gravar(p)
        raise Erro("código errado")
    return p


def aprovar(pid, codigo=None, senha_ok=False, quem="dono", hash_visto=None):
    """Executa a proposta aprovada. Devolve o texto do relatório."""
    import servidores
    with _lock:
        p = _conferir(pid, codigo, senha_ok, hash_visto)
        p["status"] = "executando"
        _gravar(p)
        _codigos.pop(pid, None)
    try:
        s = servidores.servidor(p["servidor"])
        if p["tipo"] == "LIMPEZA":
            return _executar_limpeza(p, s, quem)
        if p["tipo"] == "SISTEMA":
            import servidor_mudancas
            return servidor_mudancas.executar(p, quem)
        if p["tipo"] == "CANAL":
            import xtream_canais
            q = p["params"]
            msg = xtream_canais.acao(q["stream_id"], q["qual"], q.get("idx"), quem)
            p.update({"status": "executada", "executada": time.time(), "afetadas": 1, "quem": quem, "saida": msg})
            _gravar(p)
            return "✅ " + msg + ("\nTroca de fonte: ⟲ em 🗄 → Alterações automáticas." if q["qual"] == "fonte" else "")
        n = int(servidores.sql_dados(p["servidor"], f"SELECT COUNT(*) AS n FROM `{p['tabela']}` WHERE {p['where']}")[0]["n"])
        if abs(n - p["linhas"]) > max(5, p["linhas"] * TOLERANCIA):
            raise Erro(f"o WHERE agora pega {n} linhas (na proposta eram {p['linhas']}): não executei; peça de novo")
        marca = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        pasta = os.path.join(BACKUPS, p["servidor"])
        os.makedirs(pasta, mode=0o700, exist_ok=True)
        linhas_bkp = os.path.join(pasta, f"{marca}-{p['id']}-linhas.sql.gz")
        tabela_bkp = os.path.join(pasta, f"{marca}-{p['id']}-tabela-{p['tabela']}.sql.gz")
        with servidores._Banco(s) as b:
            for destino, extra in ((linhas_bkp, ["--no-create-info", "--replace", f"--where={p['where']}"]),
                                   (tabela_bkp, [])):
                with tempfile.TemporaryFile() as tmp:
                    code, err = b.rodar(["mysqldump", "--single-transaction", "--quick", "--no-tablespaces",
                                         "--skip-triggers"] + extra + [p["banco"], p["tabela"]], timeout=900, saida_bin=tmp)
                    if code:
                        raise Erro("o backup falhou, então não executei: " + err[-300:])
                    tmp.seek(0)
                    with gzip.open(destino, "wb") as gz:
                        gz.write(tmp.read())
            script = (f"START TRANSACTION;\n{p['sql']} LIMIT {max(n, p['linhas'])};\n"
                      "SELECT ROW_COUNT() AS afetadas;\nCOMMIT;\n")
            code, saida = b.rodar(["mysql", "-B", p["banco"]], entrada=script, timeout=900)
        if code:
            raise Erro("o banco recusou: " + saida.strip()[-300:])
        m = re.search(r"afetadas\s*\n\s*(-?\d+)", saida)
        afetadas = int(m.group(1)) if m else -1
        p.update({"status": "executada", "executada": time.time(), "afetadas": afetadas, "quem": quem,
                  "backup_linhas": linhas_bkp, "backup_tabela": tabela_bkp})
        _gravar(p)
        servidores._auditar(s, "sql-aprovado", p["sql"], True, {"proposta": p["id"], "afetadas": afetadas,
                                                                 "backup": linhas_bkp})
        return (f"✅ Alteração #{p['id']} executada: {afetadas} linha(s) em `{p['tabela']}` ({p['servidor']}).\n"
                f"Backup das linhas: {os.path.basename(linhas_bkp)} · da tabela: {os.path.basename(tabela_bkp)}\n"
                f"Para voltar: painel → 🗄 Alterações no banco → ⟲ Desfazer #{p['id']}")
    except Exception as e:  # noqa: BLE001
        p["status"] = "falhou"
        p["erro"] = str(e)[:400]
        _gravar(p)
        raise Erro(str(e)) from None


def _executar_limpeza(p, s, quem):
    import servidores
    import xtream_base
    n = int(servidores.sql_dados(p["servidor"], f"SELECT COUNT(*) AS n FROM users u WHERE {p['where']}", timeout=300)[0]["n"])
    if abs(n - p["linhas"]) > max(5, p["linhas"] * TOLERANCIA):
        raise Erro(f"agora são {n} logins (na proposta eram {p['linhas']}): não executei; peça de novo")
    p["linhas"] = n
    marca = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    pasta = os.path.join(BACKUPS, p["servidor"])
    os.makedirs(pasta, mode=0o700, exist_ok=True)
    with servidores._Banco(s) as b:
        afetadas, backups, tabela_bkp = xtream_base.executar_limpeza(p, b, pasta, marca)
    p.update({"status": "executada", "executada": time.time(), "afetadas": afetadas, "quem": quem,
              "backup_linhas": backups[-1], "backups_ligadas": backups[:-1], "backup_tabela": tabela_bkp})
    _gravar(p)
    servidores._auditar(s, "limpeza-aprovada", p["sql"], True, {"proposta": p["id"], "afetadas": afetadas})
    return (f"✅ Limpeza #{p['id']} executada: {afetadas} login(s) apagados de users"
            + (f" + registros em {', '.join(p.get('ligadas') or {})}" if p.get("ligadas") else "") + f" ({p['servidor']}).\n"
            f"Backups: {len(backups)} arquivo(s) das linhas + a tabela users inteira.\n"
            f"Para voltar: painel → 🗄 Alterações no banco → ⟲ Desfazer #{p['id']}")


def recusar(pid, quem="dono"):
    p = _ler(pid)
    if p["status"] not in ("nova", "aguardando"):
        raise Erro(f"a proposta #{pid} está {p['status']}")
    p.update({"status": "recusada", "quem": quem, "recusada": time.time()})
    _gravar(p)
    _codigos.pop(pid, None)
    return f"❌ Proposta #{pid} recusada."


def desfazer(pid, quem="dono"):
    """Regrava as linhas como estavam antes (REPLACE das linhas guardadas). Só com a sua aprovação (painel)."""
    import servidores
    p = _ler(pid)
    if p["status"] != "executada":
        raise Erro(f"a alteração #{pid} está {p['status']}: só dá para desfazer uma executada")
    if p["tipo"] == "CANAL":
        raise Erro("reiniciar não tem desfazer; a troca de fonte se desfaz em 🗄 → Alterações automáticas (⟲)")
    if p["tipo"] == "SISTEMA":
        import servidor_mudancas
        msg = servidor_mudancas.desfazer(p)
        p.update({"status": "desfeita", "desfeita": time.time(), "quem_desfez": quem})
        _gravar(p)
        return msg
    s = servidores.servidor(p["servidor"])
    arquivos = [p["backup_linhas"]] + list(p.get("backups_ligadas") or [])  # users primeiro, depois o que é dele
    with servidores._Banco(s) as b:
        for arq in arquivos:
            with gzip.open(arq, "rt", encoding="utf-8", errors="replace") as f:
                dump = f.read()
            code, saida = b.rodar(["mysql", p["banco"]], entrada=dump, timeout=3600)
            if code:
                raise Erro(f"não consegui desfazer ({os.path.basename(arq)}): " + saida.strip()[-300:])
    p.update({"status": "desfeita", "desfeita": time.time(), "quem_desfez": quem})
    _gravar(p)
    servidores._auditar(s, "sql-desfeito", p["sql"], True, {"proposta": pid})
    return (f"⟲ Alteração #{pid} desfeita: as {p.get('afetadas')} linha(s) voltaram como estavam. "
            "(Linhas que mudaram depois disso, como uma renovação, também voltam para o valor antigo.)")


def listar(n=60):
    if not os.path.isdir(DIR):
        return []
    out = []
    for nome in os.listdir(DIR):
        if nome.endswith(".json"):
            try:
                p = json.load(open(os.path.join(DIR, nome), encoding="utf-8"))
            except (OSError, ValueError):
                continue
            p.pop("backup_linhas_conteudo", None)
            p["backup_linhas"] = os.path.basename(p.get("backup_linhas", "") or "")
            p["backup_tabela"] = os.path.basename(p.get("backup_tabela", "") or "")
            out.append(p)
    return sorted(out, key=lambda x: x["criada"], reverse=True)[:n]


def relatorio_csv():
    import csv
    import io
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["id", "criada", "servidor", "tabela", "tipo", "motivo", "linhas_previa", "afetadas", "status", "quem",
                "executada", "desfeita", "sql", "backup_linhas"])
    f = lambda t: datetime.datetime.fromtimestamp(t).strftime("%d/%m/%Y %H:%M") if t else ""  # noqa: E731
    for p in listar(1000):
        w.writerow([p["id"], f(p["criada"]), p["servidor"], p["tabela"], p["tipo"], p["motivo"], p["linhas"],
                    p.get("afetadas", ""), p["status"], p.get("quem", ""), f(p.get("executada")), f(p.get("desfeita")),
                    p["sql"], p.get("backup_linhas", "")])
    return buf.getvalue()
