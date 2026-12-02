"""Central de chaves do Jarvis: trocar, testar e remover as chaves pelo painel, sem editar arquivo na VPS.

- As chaves trocadas pelo painel ficam em <config do Claude>/jarvis-chaves.json (600, volume do Jarvis) e valem
  por cima do .env (.env.ajudantes). Remover pelo painel desliga a chave mesmo que ela esteja no .env.
- Vale na hora, em todos os contêineres (Telegram, painel, agentes): quem usa chama aplicar(), que relê o arquivo
  quando ele muda.
- O painel só mostra o final da chave (···abcd). Trocar ou remover pede a senha do painel de novo, fica registrado
  e avisa você no Telegram (sem a chave).
- Endereços (URL base) NÃO são editáveis por aqui: trocar o endereço desviaria tudo o que o Jarvis manda para outro
  servidor; isso continua só no .env da VPS.
"""
import json
import os
import re
import threading
import time

CONFIG_DIR = os.path.expanduser(os.environ.get("CLAUDE_CONFIG_DIR", "~/.claude"))
ARQ = os.path.join(CONFIG_DIR, "jarvis-chaves.json")
LOG = os.path.join(CONFIG_DIR, "jarvis-chaves.log")
_trava = threading.Lock()
_lido = {"mtime": None, "aplicadas": set()}
_original = {}  # valor do .env antes do painel (para "voltar ao .env")

# env: (nome, grupo, onde gerar)
CATALOGO = {
    "GEMINI_API_KEY": ("Google Gemini (ajudante, vídeos com IA, arte do banner)", "IAs", "aistudio.google.com/apikey"),
    "GEMINI_API_KEY_2": ("Google Gemini · conta 2 (reserva: entra quando a principal bate o limite)", "IAs", "aistudio.google.com/apikey (na outra conta Google)"),
    "GEMINI_API_KEY_3": ("Google Gemini · conta 3 (reserva)", "IAs", "aistudio.google.com/apikey (em outra conta Google)"),
    "GEMINI_API_KEY_4": ("Google Gemini · conta 4 (reserva)", "IAs", "aistudio.google.com/apikey (em outra conta Google)"),
    "OPENAI_API_KEY": ("ChatGPT / gateway OpenAI (imagem, vídeo e texto)", "IAs", "platform.openai.com/api-keys ou o painel do seu gateway"),
    "DEEPSEEK_API_KEY": ("DeepSeek", "IAs", "platform.deepseek.com/api_keys"),
    "OLLAMA_API_KEY": ("Ollama Cloud", "IAs", "ollama.com/settings/keys"),
    "GROQ_API_KEY": ("Groq", "IAs", "console.groq.com/keys"),
    "OPENROUTER_API_KEY": ("OpenRouter", "IAs", "openrouter.ai/keys"),
    "MISTRAL_API_KEY": ("Mistral", "IAs", "console.mistral.ai/api-keys"),
    "XAI_API_KEY": ("Grok (xAI)", "IAs", "console.x.ai"),
    "NVIDIA_API_KEY": ("NVIDIA", "IAs", "build.nvidia.com"),
    "CLOUDFLARE_API_TOKEN": ("Cloudflare Workers AI (token)", "IAs", "dash.cloudflare.com/profile/api-tokens"),
    "CLOUDFLARE_ACCOUNT_ID": ("Cloudflare Workers AI (ID da conta)", "IAs", "dash.cloudflare.com"),
}
TESTE_PROVEDOR = {"GEMINI_API_KEY": "gemini", "DEEPSEEK_API_KEY": "deepseek", "OLLAMA_API_KEY": "ollama",
                  "GROQ_API_KEY": "groq", "OPENROUTER_API_KEY": "openrouter", "MISTRAL_API_KEY": "mistral",
                  "XAI_API_KEY": "grok", "OPENAI_API_KEY": "chatgpt", "NVIDIA_API_KEY": "nvidia", "CLOUDFLARE_API_TOKEN": "cloudflare"}


def _ler():
    try:
        with open(ARQ, encoding="utf-8") as f:
            d = json.load(f)
        return {k: v for k, v in d.items() if k in CATALOGO and isinstance(v, str)}
    except (OSError, ValueError):
        return {}


def aplicar(forcar=False):
    """Põe as chaves do painel no ambiente deste processo (só relê quando o arquivo muda)."""
    try:
        mt = os.path.getmtime(ARQ)
    except OSError:
        mt = 0
    if not forcar and mt == _lido["mtime"]:
        return
    with _trava:
        dados = _ler()
        for k in _lido["aplicadas"] - set(dados):  # tirada do painel: volta ao valor do .env
            if k in _original:
                os.environ[k] = _original[k]
        for k, v in dados.items():
            _original.setdefault(k, os.environ.get(k, ""))
            os.environ[k] = v  # "" = desligada pelo painel
        _lido.update(mtime=mt, aplicadas=set(dados))


def _final(v):
    return ("···" + v[-4:]) if len(v) > 8 else ("definida" if v else "")


def lista():
    aplicar()
    painel = _ler()
    itens = []
    for env, (nome, grupo, onde) in CATALOGO.items():
        v = os.environ.get(env, "")
        origem = "painel" if env in painel and painel[env] else "desligada no painel" if env in painel else \
            (".env" if v else "")
        item = {"env": env, "nome": nome, "grupo": grupo, "onde": onde, "final": _final(v),
                "configurada": bool(v), "origem": origem, "testavel": env in TESTE_PROVEDOR or env.startswith("GEMINI_API_KEY_")}
        if env in GEMINI_ENVS and v:
            st = next((x for x in gemini_status() if x["env"] == env), None)
            if st and st["descansando"]:
                item["aviso"] = f"⏸ no limite até {st['ate']}; usando a próxima conta"
        itens.append(item)
    return itens


def _registrar(acao, env, quem="painel"):
    try:
        fd = os.open(LOG, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as f:
            f.write(json.dumps({"quando": time.strftime("%Y-%m-%d %H:%M:%S"), "acao": acao, "chave": env,
                                "quem": quem}, ensure_ascii=False) + "\n")
    except OSError:
        pass


def _gravar(dados):
    os.makedirs(CONFIG_DIR, exist_ok=True)
    tmp = ARQ + ".tmp"
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
        json.dump(dados, f)
    os.replace(tmp, ARQ)


def definir(env, valor):
    if env not in CATALOGO:
        raise ValueError("chave desconhecida")
    valor = (valor or "").strip()
    if not valor:
        raise ValueError("cole a chave")
    if env == "CLOUDFLARE_ACCOUNT_ID":
        if not re.fullmatch(r"[0-9a-f]{32}", valor):
            raise ValueError("o ID da conta Cloudflare tem 32 caracteres (0-9, a-f)")
    elif env == "OPENAI_API_KEY":  # chaves de gateway variam muito: qualquer caractere visível, sem espaço
        if not re.fullmatch(r"[\x21-\x7e]{8,600}", valor):
            raise ValueError("formato inesperado (sem espaços ou acentos; confira se copiou a chave inteira)")
    elif not re.fullmatch(r"[A-Za-z0-9_\-.:/+=]{12,400}", valor):
        raise ValueError("formato inesperado (sem espaços; confira se copiou a chave inteira)")
    with _trava:
        d = _ler()
        d[env] = valor
        _gravar(d)
    _registrar("trocou", env)
    aplicar(forcar=True)
    return _final(valor)


def remover(env, voltar_env=False):
    """Desliga a chave (mesmo que esteja no .env). voltar_env=True: tira só a do painel e volta a valer a do .env."""
    if env not in CATALOGO:
        raise ValueError("chave desconhecida")
    with _trava:
        d = _ler()
        if voltar_env:
            d.pop(env, None)
        else:
            d[env] = ""
        _gravar(d)
    _registrar("voltou ao .env" if voltar_env else "removeu", env)
    aplicar(forcar=True)


def testar(env):
    aplicar()
    if env.startswith("GEMINI_API_KEY_"):  # reserva: testa a própria chave (lista os modelos)
        return _testar_gemini(os.environ.get(env, ""))
    if env == "OPENAI_API_KEY":  # testa no endereço do gateway configurado no 🎨 ChatGPT
        import chatgpt
        return chatgpt.testar()
    nome = TESTE_PROVEDOR.get(env)
    if not nome:
        return {"ok": False, "texto": "esta chave não tem teste automático"}
    if not os.environ.get(env):
        return {"ok": False, "texto": "chave não configurada"}
    import ajudantes
    try:
        r = ajudantes.perguntar("Responda só: ok", contexto="teste de chave", ia=nome, maximo=20)
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "texto": f"{type(e).__name__}: {str(e)[:200]}"}
    if r.get("ok"):
        return {"ok": True, "texto": f"funcionando ({r.get('modelo', nome)})"}
    return {"ok": False, "texto": ("; ".join(r.get("tentativas", [])) or r.get("erro", "não respondeu"))[:300]}


def historico(n=12):
    try:
        with open(LOG, encoding="utf-8") as f:
            return [json.loads(x) for x in f.readlines()[-n:]][::-1]
    except (OSError, ValueError):
        return []


# ------------------------------------------------------------ conexões por login (Canva, Picsart…)

CONEXOES = {"canva": "Canva", "picsart-gen-ai": "Picsart"}


def conexoes():
    """Status das conexões MCP por login (OAuth), pelo `claude mcp list`."""
    import subprocess
    try:
        r = subprocess.run(["claude", "mcp", "list"], capture_output=True, text=True, timeout=60)
        saida = r.stdout + r.stderr
    except Exception as e:  # noqa: BLE001
        return [{"id": k, "nome": n, "status": f"não consegui verificar ({type(e).__name__})"} for k, n in CONEXOES.items()]
    res = []
    for k, n in CONEXOES.items():
        linha = next((ln for ln in saida.splitlines() if re.search(rf"(^|[:\s]){re.escape(k)}\b", ln, re.I)), "")
        if not linha:
            st = "não instalado"
        elif "✓" in linha or "connected" in linha.lower() and "not" not in linha.lower():
            st = "conectado"
        elif "auth" in linha.lower():
            st = "precisa entrar na conta"
        else:
            st = "com erro"
        res.append({"id": k, "nome": n, "status": st})
    return res


# ------------------------------------------------------------ entrar/sair da conta (Canva, Picsart) pelo painel
# Usa o próprio Claude: `claude mcp logout <nome>` e `claude mcp login <nome> --no-browser` (que mostra o link de
# autorização e espera o endereço final colado de volta). O painel guarda o processo esperando até 10 min.
_logins = {}


def _nome_mcp(cid):
    """O nome com que o servidor aparece no `claude mcp list` (ex.: "canva" ou "plugin:canva:canva")."""
    import subprocess
    r = subprocess.run(["claude", "mcp", "list"], capture_output=True, text=True, timeout=60)
    for ln in (r.stdout + r.stderr).splitlines():
        m = re.match(r"^\s*(\S+?):\s+\S", ln)
        if m and re.search(rf"(^|:){re.escape(cid)}(:|$)", m.group(1), re.I):
            return m.group(1)
    raise ValueError(f"{CONEXOES.get(cid, cid)} não está instalado no Claude do Jarvis (rode jarvis-extras na VPS)")


def conexao_sair(cid):
    import subprocess
    if cid not in CONEXOES:
        raise ValueError("conexão desconhecida")
    nome = _nome_mcp(cid)
    r = subprocess.run(["claude", "mcp", "logout", nome], capture_output=True, text=True, timeout=60)
    _registrar("saiu da conta", cid, quem="painel")
    return (r.stdout + r.stderr).strip()[-300:]


_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]|\x1b\][^\x07]*\x07|\x1b[()][A-Z0-9]")


def _limpo(t):
    return _ANSI.sub("", t).replace("\r", "")


def conexao_entrar(cid):
    """Começa o login: devolve o link para abrir no navegador. O `claude mcp login` só espera o endereço colado num
    terminal de verdade, então ele roda num pseudo-terminal (pty) que fica aberto até 10 min."""
    import fcntl
    import pty
    import select
    import struct
    import subprocess
    import termios
    if cid not in CONEXOES:
        raise ValueError("conexão desconhecida")
    velho = _logins.pop(cid, None)
    if velho:
        try:
            velho["p"].kill()
        except Exception:  # noqa: BLE001
            pass
    nome = _nome_mcp(cid)
    subprocess.run(["claude", "mcp", "logout", nome], capture_output=True, text=True, timeout=60)  # trocar = sair antes
    mestre, escravo = pty.openpty()
    fcntl.ioctl(escravo, termios.TIOCSWINSZ, struct.pack("HHHH", 50, 2000, 0, 0))  # largo: o link não quebra
    p = subprocess.Popen(["claude", "mcp", "login", nome, "--no-browser"], stdin=escravo, stdout=escravo,
                         stderr=escravo, close_fds=True, start_new_session=True)
    os.close(escravo)
    estado = {"p": p, "fd": mestre, "saida": "", "url": "", "t": time.time()}
    _logins[cid] = estado

    def ler():
        while True:
            try:
                r, _w, _x = select.select([mestre], [], [], 1)
                if r:
                    pedaco = os.read(mestre, 4096)
                    if not pedaco:
                        break
                    estado["saida"] = (estado["saida"] + pedaco.decode(errors="replace"))[-8000:]
                    if not estado["url"]:
                        m = re.search(r"https?://\S+", _limpo(estado["saida"]))
                        if m and "localhost" not in m.group(0).split("?")[0]:
                            estado["url"] = m.group(0)
                elif p.poll() is not None:
                    break
            except OSError:
                break
        try:
            os.close(mestre)
        except OSError:
            pass

    threading.Thread(target=ler, daemon=True).start()

    def prazo():  # 10 min esperando: desiste
        time.sleep(600)
        if _logins.get(cid) is estado and p.poll() is None:
            p.kill()
            _logins.pop(cid, None)

    threading.Thread(target=prazo, daemon=True).start()
    fim = time.time() + 40
    while time.time() < fim and not estado["url"] and p.poll() is None:
        time.sleep(0.3)
    if estado["url"]:
        return estado["url"]
    saida = _limpo(estado["saida"]).strip()
    if p.poll() is not None and re.search(r"authenticated|already", saida, re.I):
        _logins.pop(cid, None)
        return ""
    raise ValueError("o Claude não mostrou o link de login: " + (saida[-300:] or "sem resposta"))


def conexao_concluir(cid, endereco):
    """Entrega ao Claude o endereço final (a página de “localhost” que deu erro)."""
    estado = _logins.get(cid)
    if not estado:
        raise ValueError("o login expirou (passou de 10 min ou o painel reiniciou): toque em Trocar de conta de novo")
    if estado["p"].poll() is not None:
        _logins.pop(cid, None)
        raise ValueError("o Claude encerrou o login antes: " + _limpo(estado["saida"]).strip()[-300:])
    endereco = str(endereco or "").strip()
    if not endereco:
        raise ValueError("cole o endereço da página final")
    if "code=" not in endereco:
        raise ValueError("esse endereço não tem o código (code=…): copie o endereço inteiro da página final")
    os.write(estado["fd"], (endereco + "\r").encode())
    try:
        estado["p"].wait(timeout=90)
    except Exception:  # noqa: BLE001
        estado["p"].kill()
        _logins.pop(cid, None)
        raise ValueError("o Claude não terminou o login: " + _limpo(estado["saida"]).strip()[-300:]) from None
    time.sleep(0.5)
    _logins.pop(cid, None)
    saida = _limpo(estado["saida"]).strip()
    ok = estado["p"].returncode == 0 or bool(re.search(r"Authenticated", saida))
    _registrar("entrou na conta" if ok else "login falhou", cid, quem="painel")
    if not ok:
        raise ValueError("o login não foi aceito: " + saida[-300:])
    return saida.splitlines()[-1][:200] if saida else "ok"


# ------------------------------------------------------------ Gemini com várias contas (reserva automática)
# A principal é GEMINI_API_KEY; GEMINI_API_KEY_2.._4 são de outras contas. Quando uma bate o limite (429, cota,
# RESOURCE_EXHAUSTED), ela "descansa" e a próxima assume: por 2 min se o limite é por minuto, até a virada da cota
# diária do Google (meia-noite do Pacífico) se é por dia, e 1 h nos outros casos. Vale para todos os contêineres
# (o descanso fica em jarvis-gemini-descanso.json). Uma geração em andamento termina na mesma conta em que começou.
GEMINI_ENVS = ("GEMINI_API_KEY", "GEMINI_API_KEY_2", "GEMINI_API_KEY_3", "GEMINI_API_KEY_4")
ARQ_DESCANSO = os.path.join(CONFIG_DIR, "jarvis-gemini-descanso.json")
_fixa = threading.local()


_descanso_mem = {}  # cópia em memória (se o arquivo não puder ser gravado)


def _descanso():
    try:
        with open(ARQ_DESCANSO, encoding="utf-8") as f:
            d = json.load(f)
        return {k: v for k, v in d.items() if isinstance(v, dict)}
    except (OSError, ValueError):
        return dict(_descanso_mem)


def gemini_contas():
    """[(env, chave)] das contas do Gemini cadastradas, na ordem."""
    aplicar()
    return [(e, os.environ.get(e, "")) for e in GEMINI_ENVS if os.environ.get(e, "")]


def gemini_atual():
    """A chave do Gemini a usar agora: a fixada nesta geração, senão a 1ª conta que não está descansando
    (todas descansando: a que volta primeiro). "" se não há nenhuma."""
    if getattr(_fixa, "chave", ""):
        return _fixa.chave
    return _livre_agora()


def _livre_agora():
    contas = gemini_contas()
    if not contas:
        return ""
    d, agora = _descanso(), time.time()
    for env, k in contas:
        r = d.get(env) or {}
        if r.get("ate", 0) <= agora or r.get("final") != k[-6:]:  # chave trocada = descanso não vale mais
            return k
    return min(contas, key=lambda c: (d.get(c[0]) or {}).get("ate", 0))[1]


def gemini_env(chave):
    return next((e for e, k in gemini_contas() if k == chave), "")


def eh_limite(msg):
    return bool(re.search(r"\b429\b|RESOURCE_EXHAUSTED|quota|rate.?limit|too many requests|limit exceeded|exceeded your"
                          r"|billing|credits? (?:exhausted|depleted)|insufficient",
                          str(msg or ""), re.I))


def _ate(msg):
    agora = time.time()
    if re.search(r"per.?minute|PerMinute|RPM|TPM", str(msg), re.I):
        return agora + 120
    if re.search(r"per.?day|PerDay|daily|RPD", str(msg), re.I):
        try:
            from zoneinfo import ZoneInfo
            import datetime as dt
            pac = dt.datetime.now(ZoneInfo("America/Los_Angeles"))
            virada = (pac + dt.timedelta(days=1)).replace(hour=0, minute=5, second=0, microsecond=0)
            return virada.timestamp()
        except Exception:  # noqa: BLE001
            return agora + 6 * 3600
    return agora + 3600


def gemini_cansou(chave, msg=""):
    """Marca a conta desta chave como no limite. Devolve True se há outra conta para tentar."""
    env = gemini_env(chave)
    if not env:
        return False
    with _trava:
        d = _descanso()
        d[env] = {"ate": _ate(msg), "final": chave[-6:], "motivo": str(msg)[:200], "quando": time.strftime("%Y-%m-%d %H:%M")}
        _descanso_mem.clear()
        _descanso_mem.update(d)
        try:
            os.makedirs(CONFIG_DIR, exist_ok=True)
            fd = os.open(ARQ_DESCANSO + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(d, f)
            os.replace(ARQ_DESCANSO + ".tmp", ARQ_DESCANSO)
        except OSError:
            pass
    _registrar(f"limite: passou para a próxima conta ({str(msg)[:80]})", env, quem="automático")
    return _livre_agora() != chave


def com_gemini(func, *a, chave=None, **k):
    """Roda func(*a, **k) com uma conta do Gemini fixada (gemini_atual() devolve ela durante a chamada). Se der
    limite e houver outra conta, tenta na próxima. chave=…: só aquela conta (ex.: editar um clipe feito nela)."""
    tentadas, ultimo_erro = set(), "nenhuma chave do Gemini cadastrada"
    while True:
        k_atual = chave or gemini_atual()
        if not k_atual or k_atual in tentadas:
            raise RuntimeError("todas as contas do Gemini estão no limite agora; " + str(ultimo_erro)[:300])
        tentadas.add(k_atual)
        anterior = getattr(_fixa, "chave", "")
        _fixa.chave = k_atual
        try:
            return func(*a, **k)
        except Exception as e:  # noqa: BLE001
            ultimo_erro = e
            if chave or not eh_limite(str(e)) or not gemini_cansou(k_atual, str(e)):
                raise
        finally:
            _fixa.chave = anterior


def _hora_br(ts):
    try:
        from zoneinfo import ZoneInfo
        import datetime as dt
        return dt.datetime.fromtimestamp(ts, ZoneInfo(os.environ.get("TZ") or "America/Sao_Paulo")).strftime("%d/%m %H:%M")
    except Exception:  # noqa: BLE001
        return time.strftime("%d/%m %H:%M", time.localtime(ts))


def gemini_status():
    """Para o painel: cada conta, se está ativa ou descansando (até quando)."""
    d, agora, res = _descanso(), time.time(), []
    for env, k in gemini_contas():
        r = d.get(env) or {}
        desc = r.get("ate", 0) > agora and r.get("final") == k[-6:]
        res.append({"env": env, "final": _final(k), "descansando": desc,
                    "ate": _hora_br(r["ate"]) if desc else "",
                    "motivo": r.get("motivo", "") if desc else ""})
    return res


def _testar_gemini(chave):
    if not chave:
        return {"ok": False, "texto": "chave não configurada"}
    import urllib.error
    import urllib.request
    base = os.environ.get("JARVIS_GEMINI_URL", "https://generativelanguage.googleapis.com/v1beta").rstrip("/")
    try:
        with urllib.request.urlopen(urllib.request.Request(base + "/models?pageSize=5",
                                                           headers={"x-goog-api-key": chave}), timeout=30) as r:
            n = len(json.loads(r.read()).get("models", []))
        return {"ok": True, "texto": f"funcionando ({n} modelos visíveis)"}
    except urllib.error.HTTPError as e:
        return {"ok": False, "texto": f"HTTP {e.code}: {e.read().decode(errors='replace')[:200]}"}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "texto": f"{type(e).__name__}: {str(e)[:200]}"}
