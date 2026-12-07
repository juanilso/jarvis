"""🗃 Base de clientes do Xtream UI: contar, fazer backup e limpar (testes, vencidos, bloqueados…) com segurança.

Definições (as mesmas que o Jarvis usa no diagnóstico, testadas no seu servidor):
  teste           users.is_trial = 1
  vencido         exp_date preenchido e já passou (e NÃO é teste)
  teste_vencido   teste com exp_date que já passou
  bloqueado       admin_enabled = 0  (bloqueado pelo administrador)
  desativado      enabled = 0
  ativo           enabled = 1, admin_enabled = 1 e (sem vencimento ou vencimento no futuro)  → NUNCA se limpa
Datas no banco são UNIX timestamp (segundos): created_at = quando o login foi criado; exp_date = vencimento.
O período (--de/--ate, dias inteiros no horário de Brasília) usa created_at (--campo criado, padrão) ou
exp_date (--campo vence).

Limpar = PROPOSTA (o dono aprova, como no 🗄): conta, faz backup das linhas que vão sair (users e as tabelas
ligadas ao login: user_output, user_activity, aparelhos MAG/Enigma… — as que existirem com coluna user_id) e da
tabela users inteira, apaga numa transação e registra. ⟲ Desfazer devolve tudo. Nunca apaga quem está assistindo
agora (user_activity_now) nem login ativo.
"""
import datetime as dt
import gzip
import hashlib
import json
import os
import re
import secrets
import tempfile
import time

import jarvis_core as core

TIPOS = {
    "teste": "u.is_trial = 1",
    "vencido": "u.is_trial = 0 AND u.exp_date IS NOT NULL AND u.exp_date > 0 AND u.exp_date < UNIX_TIMESTAMP()",
    "teste_vencido": "u.is_trial = 1 AND u.exp_date IS NOT NULL AND u.exp_date > 0 AND u.exp_date < UNIX_TIMESTAMP()",
    "bloqueado": "u.admin_enabled = 0",
    "desativado": "u.enabled = 0",
    "ativo": "u.enabled = 1 AND u.admin_enabled = 1 AND (u.exp_date IS NULL OR u.exp_date = 0 OR u.exp_date >= UNIX_TIMESTAMP())",
}
LIMPAVEIS = ("teste", "vencido", "teste_vencido", "bloqueado", "desativado")
CAMPOS = {"criado": "created_at", "vence": "exp_date"}
MAX_LIMPEZA = 300000
FUSO = dt.timezone(dt.timedelta(hours=-3))


class Erro(Exception):
    pass


def _srv():
    import xtream
    nome = xtream.config().get("servidor")
    if not nome:
        raise Erro("o servidor do Xtream UI não está escolhido (painel → 📡 Xtream UI)")
    return nome


def _sql(q, timeout=120):
    import servidores
    return servidores.sql_dados(_srv(), q, timeout=timeout)


def _dia(texto, fim=False):
    m = re.fullmatch(r"\s*(\d{4})-(\d{1,2})(?:-(\d{1,2}))?\s*", str(texto or ""))
    if not m:
        raise Erro(f"data inválida: {texto} (use AAAA-MM-DD ou AAAA-MM)")
    a, mes, d = int(m.group(1)), int(m.group(2)), int(m.group(3) or 0)
    if not d:  # mês inteiro
        d = 1 if not fim else ((dt.date(a + (mes == 12), mes % 12 + 1, 1) - dt.timedelta(days=1)).day)
    base = dt.datetime(a, mes, d, 23, 59, 59, tzinfo=FUSO) if fim else dt.datetime(a, mes, d, 0, 0, 0, tzinfo=FUSO)
    return int(base.timestamp())


def condicao(tipo, de=None, ate=None, campo="criado"):
    """WHERE montado só a partir de modelos fixos (nada de texto livre)."""
    if tipo not in TIPOS:
        raise Erro(f"tipo desconhecido: {tipo} (use {', '.join(TIPOS)})")
    col = CAMPOS.get(campo)
    if not col:
        raise Erro("campo do período: criado ou vence")
    partes = [f"({TIPOS[tipo]})"]
    if de:
        partes.append(f"u.{col} >= {_dia(de)}")
    if ate:
        partes.append(f"u.{col} <= {_dia(ate, fim=True)}")
    return " AND ".join(partes)


def contar(tipo, de=None, ate=None, campo="criado", por_mes=False):
    w = condicao(tipo, de, ate, campo)
    n = int(_sql(f"SELECT COUNT(*) AS n FROM users u WHERE {w}")[0]["n"] or 0)
    out = {"tipo": tipo, "de": de, "ate": ate, "campo": campo, "total": n}
    if por_mes:
        col = CAMPOS[campo]
        rs = _sql(f"SELECT FROM_UNIXTIME(u.{col}, '%Y-%m') AS mes, COUNT(*) AS n FROM users u WHERE {w} "
                  "GROUP BY mes ORDER BY mes")
        out["por_mes"] = {r["mes"] or "sem data": int(r["n"]) for r in rs}
    return out


def tabelas_ligadas():
    """Tabelas do mesmo banco que guardam algo de um login (têm coluna user_id), menos user_activity_now."""
    rs = _sql("SELECT TABLE_NAME AS t FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() "
              "AND COLUMN_NAME = 'user_id' AND TABLE_NAME NOT IN ('users', 'user_activity_now')")
    return sorted({r["t"] for r in rs if re.fullmatch(r"\w+", r["t"] or "")})


def esquema():
    """O que existe de verdade no banco: tabelas (com linhas), colunas de users e quantos de cada tipo."""
    tabs = _sql("SELECT TABLE_NAME AS t, TABLE_ROWS AS n FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() "
                "ORDER BY TABLE_ROWS DESC")
    cols = _sql("SELECT COLUMN_NAME AS c, COLUMN_TYPE AS tipo FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() "
                "AND TABLE_NAME = 'users' ORDER BY ORDINAL_POSITION")
    cont = {t: int(_sql(f"SELECT COUNT(*) AS n FROM users u WHERE {TIPOS[t]}")[0]["n"] or 0) for t in TIPOS}
    return {"tabelas": [(r["t"], int(r["n"] or 0)) for r in tabs], "colunas_users": [(r["c"], r["tipo"]) for r in cols],
            "por_tipo": cont, "ligadas_ao_login": tabelas_ligadas()}


def backup_completo():
    """Backup do banco INTEIRO (só leitura no servidor): fica no volume do Jarvis; guarda os 5 últimos."""
    import servidores
    nome = _srv()
    s = servidores.servidor(nome)
    banco = s["db"]["banco"]
    pasta = os.path.join(core.CONFIG_DIR, "banco-mudancas", "backups", nome)
    os.makedirs(pasta, mode=0o700, exist_ok=True)
    destino = os.path.join(pasta, f"{dt.datetime.now().strftime('%Y%m%d-%H%M%S')}-banco-completo-{banco}.sql.gz")
    with servidores._Banco(s) as b:
        with tempfile.TemporaryFile() as tmp:
            code, err = b.rodar(["mysqldump", "--single-transaction", "--quick", "--no-tablespaces", "--routines",
                                 "--triggers", banco], timeout=3600, saida_bin=tmp)
            if code:
                raise Erro("o backup falhou: " + err[-300:])
            tmp.seek(0)
            with gzip.open(destino, "wb") as gz:
                while True:
                    bloco = tmp.read(1 << 20)
                    if not bloco:
                        break
                    gz.write(bloco)
    completos = sorted(n for n in os.listdir(pasta) if "-banco-completo-" in n)
    for velho in completos[:-5]:
        os.remove(os.path.join(pasta, velho))
    servidores._auditar(s, "backup-completo", banco, True, {"arquivo": destino})
    return {"arquivo": destino, "tamanho_mb": round(os.path.getsize(destino) / 1048576, 1)}


# ------------------------------------------------------------------ limpeza = proposta aprovada pelo dono
def propor_limpeza(tipo, de=None, ate=None, campo="criado", motivo=""):
    import banco_mudancas as bm
    import servidores
    if tipo not in LIMPAVEIS:
        raise Erro(f"limpeza só de: {', '.join(LIMPAVEIS)} (login ativo nunca)")
    if not (de or ate) and tipo in ("vencido", "bloqueado", "desativado"):
        raise Erro("para vencidos/bloqueados/desativados informe o período (--de/--ate)")
    w = condicao(tipo, de, ate, campo) + " AND u.id NOT IN (SELECT user_id FROM user_activity_now)"
    n = int(_sql(f"SELECT COUNT(*) AS n FROM users u WHERE {w}")[0]["n"] or 0)
    if n == 0:
        raise Erro("nenhum login nessa condição: nada a limpar")
    if n > MAX_LIMPEZA:
        raise Erro(f"{n} logins (máximo {MAX_LIMPEZA} por vez): divida o período")
    total = int(_sql("SELECT COUNT(*) AS n FROM users")[0]["n"] or 0)
    ligadas = {}
    for t in tabelas_ligadas():
        try:
            ligadas[t] = int(_sql(f"SELECT COUNT(*) AS n FROM `{t}` WHERE user_id IN (SELECT u.id FROM users u WHERE {w})",
                                  timeout=300)[0]["n"] or 0)
        except Exception:  # noqa: BLE001
            ligadas[t] = -1
    amostra = _sql(f"SELECT u.id, u.username, FROM_UNIXTIME(u.created_at) AS criado, FROM_UNIXTIME(u.exp_date) AS vence, "
                   f"u.is_trial, u.enabled, u.admin_enabled FROM users u WHERE {w} ORDER BY u.id LIMIT 12")
    s = servidores.servidor(_srv())
    motivo = " ".join(str(motivo or "").split())[:400] or f"limpeza de {tipo}"
    params = {"tipo": tipo, "de": de, "ate": ate, "campo": campo}
    periodo = f" {('criados' if campo == 'criado' else 'vencidos')} de {de or 'início'} a {ate or 'hoje'}" if (de or ate) else ""
    p = {"id": secrets.token_hex(4), "servidor": _srv(), "banco": s["db"]["banco"], "ambiente": s["ambiente"],
         "tipo": "LIMPEZA", "tabela": "users", "params": params, "where": w, "motivo": motivo, "linhas": n,
         "total_tabela": total, "ligadas": {k: v for k, v in ligadas.items() if v}, "amostra": amostra,
         "sql": f"LIMPEZA de {tipo}{periodo}: apaga {n} login(s) de users + o que for deles em "
                + (", ".join(f"{k} ({v})" for k, v in ligadas.items() if v) or "nenhuma outra tabela"),
         "status": "nova", "criada": time.time(), "origem": "jarvis"}
    p["hash"] = hashlib.sha256(json.dumps([params, w], sort_keys=True).encode()).hexdigest()
    bm._gravar(p)
    return p


def executar_limpeza(p, b, pasta, marca):
    """Chamado por banco_mudancas.aprovar (já conferido): backup das linhas (users + ligadas) e da users, apaga."""
    w = p["where"]
    backups = []
    tabelas = list(p.get("ligadas") or {})
    ids = f"(SELECT id FROM (SELECT u.id FROM users u WHERE {w}) AS x)"
    for t, cond_dump in [(t, f"user_id IN {ids}") for t in tabelas] + [("users", f"id IN {ids}")]:
        destino = os.path.join(pasta, f"{marca}-{p['id']}-linhas-{t}.sql.gz")
        with tempfile.TemporaryFile() as tmp:
            code, err = b.rodar(["mysqldump", "--single-transaction", "--quick", "--no-tablespaces", "--skip-triggers",
                                 "--no-create-info", "--replace", f"--where={cond_dump}", p["banco"], t],
                                timeout=3600, saida_bin=tmp)
            if code:
                raise Erro(f"o backup de {t} falhou, então não apaguei nada: " + err[-300:])
            tmp.seek(0)
            with gzip.open(destino, "wb") as gz:
                gz.write(tmp.read())
        backups.append(destino)
    tabela_bkp = os.path.join(pasta, f"{marca}-{p['id']}-tabela-users.sql.gz")
    with tempfile.TemporaryFile() as tmp:
        code, err = b.rodar(["mysqldump", "--single-transaction", "--quick", "--no-tablespaces", "--skip-triggers",
                             p["banco"], "users"], timeout=3600, saida_bin=tmp)
        if code:
            raise Erro("o backup da tabela users falhou, então não apaguei nada: " + err[-300:])
        tmp.seek(0)
        with gzip.open(tabela_bkp, "wb") as gz:
            gz.write(tmp.read())
    script = "START TRANSACTION;\n"
    for t in tabelas:
        script += f"DELETE FROM `{t}` WHERE user_id IN {ids};\n"
    script += f"DELETE FROM users WHERE id IN {ids} LIMIT {p['linhas'] + 50};\n"
    script += "SELECT ROW_COUNT() AS afetadas;\nCOMMIT;\n"
    code, saida = b.rodar(["mysql", "-B", p["banco"]], entrada=script, timeout=3600)
    if code:
        raise Erro("o banco recusou (nada foi apagado): " + saida.strip()[-300:])
    m = re.search(r"afetadas\s*\n\s*(-?\d+)", saida)
    return (int(m.group(1)) if m else -1), backups, tabela_bkp


# ------------------------------------------------------------------ CLI (jarvis-xtream base …)
def cli(args):
    import argparse
    ap = argparse.ArgumentParser(prog="jarvis-xtream base")
    ap.add_argument("acao", choices=["esquema", "contar", "backup", "limpar"])
    ap.add_argument("tipo", nargs="?", default="teste")
    ap.add_argument("--de")
    ap.add_argument("--ate")
    ap.add_argument("--campo", default="criado", choices=list(CAMPOS))
    ap.add_argument("--por-mes", action="store_true")
    ap.add_argument("--motivo", default="")
    a = ap.parse_args(args)
    try:
        if a.acao == "esquema":
            e = esquema()
            print("Quantos de cada tipo:", json.dumps(e["por_tipo"], ensure_ascii=False))
            print("Tabelas ligadas ao login (user_id):", ", ".join(e["ligadas_ao_login"]))
            print("Colunas de users:", ", ".join(f"{c} {t}" for c, t in e["colunas_users"]))
            print("Maiores tabelas:", ", ".join(f"{t} (~{n})" for t, n in e["tabelas"][:15]))
        elif a.acao == "contar":
            print(json.dumps(contar(a.tipo, a.de, a.ate, a.campo, a.por_mes), ensure_ascii=False, indent=1))
        elif a.acao == "backup":
            r = backup_completo()
            print(f"✅ backup completo: {os.path.basename(r['arquivo'])} ({r['tamanho_mb']} MB) — guardado no Jarvis "
                  "(os 5 últimos ficam).")
        else:
            import banco_mudancas as bm
            p = propor_limpeza(a.tipo, a.de, a.ate, a.campo, a.motivo)
            print(bm.texto_proposta(p))
            print(f"Proposta #{p['id']} enviada ao dono. Só executa quando ELE aprovar (backup antes, dá para desfazer).")
    except Exception as e:  # noqa: BLE001
        print("erro:", e)
        return 1
    return 0
