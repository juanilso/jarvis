"""Agente de servidores: vigia os servidores cadastrados no jarvis-servidor e os seus sites, e te avisa quando algo sai
do normal (Telegram + WhatsApp). Só LÊ: usa comandos de consulta, que passam até na regra de produção (só leitura).
Correções: o Jarvis faz em homologação (com backup) quando você pede; em produção ele te passa os comandos.

O que confere (a cada 15 min, ajustável):
  servidores → disco, memória, carga (por núcleo), serviços com falha (systemd), contêineres parados/unhealthy
  sites      → responde (HTTP < 400), tempo de resposta e dias até o certificado SSL vencer
  esta VPS   → disco e memória do próprio Jarvis
Configuração (não tem segredo): <config do Claude>/jarvis-vigia-servidores.json. Senhas ficam no jarvis-servidor.
"""
import datetime as dt
import json
import os
import re
import socket
import ssl
import threading
import time
import urllib.error
import urllib.request

CONFIG_DIR = os.path.expanduser(os.environ.get("CLAUDE_CONFIG_DIR", "~/.claude"))
ARQ = os.path.join(CONFIG_DIR, "jarvis-vigia-servidores.json")
ESTADO_ARQ = os.path.join(CONFIG_DIR, "jarvis-vigia-servidores-estado.json")
PADRAO = {"ligado": True, "intervalo_min": 15, "disco": 85, "memoria": 92, "carga": 2.0, "cert_dias": 15,
          "resumo_hora": "08:00", "ignorar": [], "sites": []}
_trava = threading.Lock()
STATUS = {"rodando": False, "ultimo": 0}

COMANDO = ("echo ===DISCO; df -P -x tmpfs -x devtmpfs -x overlay -x squashfs 2>/dev/null; echo ===MEM; cat /proc/meminfo; "
           "echo ===LOAD; cat /proc/loadavg; echo ===CPUS; grep -c ^processor /proc/cpuinfo; echo ===UPTIME; cat /proc/uptime; "
           "echo ===FALHAS; systemctl list-units --state=failed --no-legend --plain 2>/dev/null; "
           "echo ===DOCKER; docker ps -a --format '{{.Names}}\t{{.Status}}' 2>/dev/null; echo ===FIM")


def config():
    try:
        with open(ARQ, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        d = {}
    return {**PADRAO, **{k: v for k, v in d.items() if k in PADRAO}}


def salvar(novo):
    c = config()
    for k in ("ligado",):
        if k in novo:
            c[k] = bool(novo[k])
    for k, lo, hi in (("intervalo_min", 5, 1440), ("disco", 50, 99), ("memoria", 50, 99), ("carga", 0.5, 20), ("cert_dias", 1, 90)):
        if k in novo:
            c[k] = min(hi, max(lo, float(novo[k]) if k == "carga" else int(novo[k])))
    if "resumo_hora" in novo:
        c["resumo_hora"] = novo["resumo_hora"] if re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d|", str(novo["resumo_hora"])) else c["resumo_hora"]
    if "ignorar" in novo:
        c["ignorar"] = [str(x)[:60] for x in novo["ignorar"]][:30]
    if "sites" in novo:
        sites = []
        for s in novo["sites"][:30]:
            u = str((s or {}).get("url") or "").strip()
            if re.match(r"https?://[\w.-]+", u):
                sites.append({"url": u[:200], "nome": str(s.get("nome") or "")[:40]})
        c["sites"] = sites
    os.makedirs(CONFIG_DIR, exist_ok=True)
    with open(ARQ + ".tmp", "w", encoding="utf-8") as f:
        json.dump(c, f, ensure_ascii=False, indent=1)
    os.replace(ARQ + ".tmp", ARQ)
    return c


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


# ------------------------------------------------------------------ leitura
def analisar(saida, c):
    """Transforma a saída do COMANDO em métricas + problemas."""
    blocos, atual = {}, None
    for linha in saida.splitlines():
        if linha.startswith("==="):
            atual = linha[3:].strip()
            blocos[atual] = []
        elif atual:
            blocos[atual].append(linha)
    m, prob = {}, []
    discos = []
    for ln in blocos.get("DISCO", [])[1:]:
        p = ln.split()
        if len(p) >= 6 and p[4].endswith("%"):
            uso = int(p[4][:-1])
            discos.append({"ponto": p[5], "uso": uso, "livre_gb": round(int(p[3]) / 1024 / 1024, 1)})
            if uso >= c["disco"]:
                prob.append(f"disco {p[5]} em {uso}% (livre {round(int(p[3]) / 1024 / 1024, 1)} GB)")
    m["discos"] = discos
    mem = {}
    for ln in blocos.get("MEM", []):
        k, _, v = ln.partition(":")
        if v.strip():
            mem[k.strip()] = int(v.split()[0])
    if mem.get("MemTotal"):
        usada = 100 - round(100 * mem.get("MemAvailable", 0) / mem["MemTotal"])
        m["memoria"] = usada
        m["memoria_total_gb"] = round(mem["MemTotal"] / 1024 / 1024, 1)
        m["swap_gb"] = round(mem.get("SwapTotal", 0) / 1024 / 1024, 1)
        if usada >= c["memoria"]:
            prob.append(f"memória em {usada}%" + ("" if mem.get("SwapTotal") else " (sem swap)"))
    try:
        cpus = int((blocos.get("CPUS") or ["1"])[0]) or 1
        carga = float((blocos.get("LOAD") or ["0"])[0].split()[1])  # média de 5 min
        m["carga"] = round(carga / cpus, 2)
        m["cpus"] = cpus
        if m["carga"] >= c["carga"]:
            prob.append(f"carga alta ({carga:.1f} em {cpus} núcleo(s))")
    except (ValueError, IndexError):
        pass
    try:
        m["ligado_dias"] = round(float((blocos.get("UPTIME") or ["0"])[0].split()[0]) / 86400, 1)
    except (ValueError, IndexError):
        pass
    falhas = [ln.split()[0] for ln in blocos.get("FALHAS", []) if ln.strip()]
    falhas = [f for f in falhas if f not in c["ignorar"]]
    m["servicos_falha"] = falhas
    if falhas:
        prob.append("serviço com falha: " + ", ".join(falhas[:5]))
    conts, ruins = [], []
    for ln in blocos.get("DOCKER", []):
        nome, _, st = ln.partition("\t")
        if not nome.strip():
            continue
        conts.append({"nome": nome, "status": st})
        if nome not in c["ignorar"] and (st.startswith(("Exited", "Restarting", "Dead")) or "unhealthy" in st):
            ruins.append(f"{nome} ({'unhealthy' if 'unhealthy' in st else st.split('(')[0].strip()})")
    m["containers"] = len(conts)
    if ruins:
        prob.append("contêiner parado/com problema: " + ", ".join(ruins[:5]))
    if "FIM" not in blocos:
        prob.append("a verificação não terminou (saída incompleta)")
    return m, prob


def verificar_servidor(nome, c):
    import servidores
    try:
        code, saida = servidores.ssh(nome, COMANDO, timeout=60)
    except servidores.Erro as e:
        return {"ok": False, "metricas": {}, "problemas": [f"não consegui acessar: {e}"]}
    if "===DISCO" not in saida:
        return {"ok": False, "metricas": {}, "problemas": ["não consegui acessar: " + saida.strip()[-200:]]}
    m, prob = analisar(saida, c)
    return {"ok": not prob, "metricas": m, "problemas": prob}


def verificar_site(url, c):
    t0 = time.time()
    m, prob = {}, []
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Jarvis-vigia/1.0"}, method="GET")
        with urllib.request.urlopen(req, timeout=20) as r:
            m["http"] = r.status
    except urllib.error.HTTPError as e:
        m["http"] = e.code
        if e.code >= 400:
            prob.append(f"respondeu HTTP {e.code}")
    except Exception as e:  # noqa: BLE001
        prob.append(f"fora do ar ({type(e).__name__}: {str(e)[:80]})")
    m["tempo_ms"] = int((time.time() - t0) * 1000)
    if not prob and m["tempo_ms"] > 8000:
        prob.append(f"lento ({m['tempo_ms'] / 1000:.1f} s)")
    host = re.sub(r"^https?://", "", url).split("/")[0].split(":")[0]
    if url.startswith("https://"):
        try:
            ctx = ssl.create_default_context()
            with socket.create_connection((host, 443), timeout=15) as s, ctx.wrap_socket(s, server_hostname=host) as t:
                fim = dt.datetime.strptime(t.getpeercert()["notAfter"], "%b %d %H:%M:%S %Y %Z")
            dias = (fim - dt.datetime.utcnow()).days
            m["cert_dias"] = dias
            if dias <= c["cert_dias"]:
                prob.append(f"certificado SSL vence em {dias} dia(s)")
        except ssl.SSLCertVerificationError as e:
            prob.append(f"certificado SSL inválido ({str(e)[:80]})")
        except Exception:  # noqa: BLE001
            pass
    return {"ok": not prob, "metricas": m, "problemas": prob}


def verificar_local(c):
    """A VPS do próprio Jarvis (o que dá para ver de dentro do contêiner)."""
    m, prob = {}, []
    try:
        st = os.statvfs("/")
        uso = 100 - round(100 * st.f_bavail / st.f_blocks)
        m["discos"] = [{"ponto": "/", "uso": uso, "livre_gb": round(st.f_bavail * st.f_frsize / 1024 ** 3, 1)}]
        if uso >= c["disco"]:
            prob.append(f"disco da VPS do Jarvis em {uso}%")
        mem = {}
        with open("/proc/meminfo") as f:
            for ln in f:
                k, _, v = ln.partition(":")
                mem[k] = int(v.split()[0])
        usada = 100 - round(100 * mem["MemAvailable"] / mem["MemTotal"])
        m["memoria"] = usada
        if usada >= c["memoria"]:
            prob.append(f"memória da VPS do Jarvis em {usada}%")
        carga = os.getloadavg()[1] / (os.cpu_count() or 1)
        m["carga"] = round(carga, 2)
        if carga >= c["carga"]:
            prob.append(f"carga alta na VPS do Jarvis ({carga:.1f} por núcleo)")
    except Exception as e:  # noqa: BLE001
        prob.append(f"não consegui ler a VPS: {e}")
    return {"ok": not prob, "metricas": m, "problemas": prob}


def verificar_tudo(so=None):
    """Roda todas as verificações (ou só a de um alvo) e devolve {alvo: resultado}."""
    import servidores
    c = config()
    out = {}
    STATUS["rodando"] = True
    try:
        alvos = [("vps-jarvis", "local", None)] + [(s["nome"], "servidor", s) for s in servidores.listar()] + \
                [(f"site:{x.get('nome') or x['url']}", "site", x) for x in c["sites"]]
        for nome, tipo, dado in alvos:
            if so and so != nome:
                continue
            r = verificar_local(c) if tipo == "local" else verificar_servidor(nome, c) if tipo == "servidor" \
                else verificar_site(dado["url"], c)
            r.update(tipo=tipo, quando=time.time(), ambiente=(dado or {}).get("ambiente", ""))
            out[nome] = r
    finally:
        STATUS.update(rodando=False, ultimo=time.time())
    return out


# ------------------------------------------------------------------ avisos
def _avisar(texto):
    try:
        import rotinas
        rotinas.avisar_telegram(texto)
    except Exception:  # noqa: BLE001
        pass
    try:
        import linhas
        import reginaldo
        linhas.modulos(reginaldo.linha_pessoal() or 1)[0].mandar_ao_dono(texto, de="🛠 *Jarvis · servidores*")
    except Exception:  # noqa: BLE001
        pass


def rodada(avisar=True):
    """Verifica e avisa só quando muda (problema novo, resolvido, ou o mesmo problema há mais de 6 h)."""
    with _trava:
        res = verificar_tudo()
        e = _estado()
        antes = e.get("alvos", {})
        novos, resolvidos = [], []
        for nome, r in res.items():
            a = antes.get(nome, {})
            chave = "|".join(sorted(r["problemas"]))
            if r["problemas"] and (chave != a.get("chave") or time.time() - a.get("avisado", 0) > 6 * 3600):
                novos.append(f"⚠️ {nome}: " + "; ".join(r["problemas"]))
                r["avisado"] = time.time()
            elif r["problemas"]:
                r["avisado"] = a.get("avisado", 0)
            elif a.get("chave"):
                resolvidos.append(f"✅ {nome}: voltou ao normal")
            r["chave"] = chave
        e["alvos"] = res
        _gravar_estado(e)
    if avisar and (novos or resolvidos):
        _avisar("🛠 Servidores\n" + "\n".join(novos + resolvidos)
                + ("\n\nPeça ao Jarvis: “investiga o problema do <servidor>”." if novos else ""))
    return res


def resumo_texto(res=None):
    res = res or _estado().get("alvos", {})
    if not res:
        return "Ainda não verifiquei nada. Cadastre servidores (./servidores-configurar.sh) ou sites no painel."
    linhas_ = []
    for nome, r in res.items():
        m = r.get("metricas", {})
        if r.get("tipo") == "site":
            det = f"HTTP {m.get('http', '?')}, {m.get('tempo_ms', '?')} ms" + (f", SSL {m['cert_dias']} dias" if "cert_dias" in m else "")
        else:
            d = max((x["uso"] for x in m.get("discos", [])), default=None)
            det = ", ".join(x for x in (f"disco {d}%" if d is not None else "", f"memória {m['memoria']}%" if "memoria" in m else "",
                                        f"carga {m['carga']}" if "carga" in m else "") if x)
        linhas_.append(("✅ " if r.get("ok") else "⚠️ ") + f"{nome}: {det}" + ("" if r.get("ok") else " — " + "; ".join(r["problemas"])))
    return "\n".join(linhas_)


def _laco():
    time.sleep(90)
    while True:
        c = config()
        try:
            if c["ligado"]:
                rodada()
                hoje = time.strftime("%Y-%m-%d")
                e = _estado()
                if c["resumo_hora"] and time.strftime("%H:%M") >= c["resumo_hora"] and e.get("resumo_dia") != hoje:
                    e["resumo_dia"] = hoje
                    _gravar_estado(e)
                    _avisar("🛠 Bom dia! Como estão os servidores:\n" + resumo_texto())
        except Exception as x:  # noqa: BLE001
            print("vigia de servidores:", type(x).__name__, x, flush=True)
        time.sleep(max(300, int(c["intervalo_min"]) * 60))


def iniciar():
    threading.Thread(target=_laco, daemon=True, name="vigia-servidores").start()


def situacao_escritorio():
    if STATUS["rodando"]:
        return {"estado": "trabalhando", "texto": "verificando os servidores…"}
    res = _estado().get("alvos", {})
    if not res:
        return {"estado": "livre", "texto": "sem servidores cadastrados ainda"}
    ruins = [n for n, r in res.items() if not r.get("ok")]
    if ruins:
        return {"estado": "atencao", "texto": "⚠️ " + "; ".join(f"{n}: {res[n]['problemas'][0]}" for n in ruins[:2])}
    quando = max(r.get("quando", 0) for r in res.values())
    return {"estado": "livre", "texto": f"{len(res)} verificado(s), tudo ok · {time.strftime('%H:%M', time.localtime(quando))}"}
