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
    "XAI_API_KEY_2": ("Grok (xAI) · conta 2 (reserva: entra quando a principal bate o limite)", "IAs", "console.x.ai (na outra conta)"),
    "XAI_API_KEY_3": ("Grok (xAI) · conta 3 (reserva)", "IAs", "console.x.ai (em outra conta)"),
    "XAI_API_KEY_4": ("Grok (xAI) · conta 4 (reserva)", "IAs", "console.x.ai (em outra conta)"),
    "ELEVENLABS_API_KEY_2": ("ElevenLabs · conta 2 (reserva da voz; a principal fica em 🎙 Voz)", "IAs", "elevenlabs.io → Profile → API keys (na outra conta)"),
    "ELEVENLABS_API_KEY_3": ("ElevenLabs · conta 3 (reserva da voz)", "IAs", "elevenlabs.io → API keys (em outra conta)"),
    "ELEVENLABS_API_KEY_4": ("ElevenLabs · conta 4 (reserva da voz)", "IAs", "elevenlabs.io → API keys (em outra conta)"),
    "CLAUDE_RESERVA_KEY": ("Claude · RESERVA (entra sozinha quando o gateway principal cai): chave direta da Anthropic "
                           "ou de outro gateway", "IAs", "console.anthropic.com → API keys (ou o painel do outro gateway)"),
    "CLAUDE_RESERVA_URL": ("Claude · RESERVA · endereço (vazio = Anthropic direto; ou https://outro-gateway/v1)", "IAs",
                           "deixe vazio para a API oficial da Anthropic"),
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
        return {k: v for k, v in d.items() if (k in CATALOGO or k in GATEWAY_ENVS) and isinstance(v, str)}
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


# ------------------------------------------------------------ gateway do Claude pelo painel
# ANTHROPIC_BASE_URL + chave (x-api-key e/ou Bearer) + os modelos padrão. Vale para tudo que o Jarvis roda por Python
# (agentes, Estúdio, Reginaldo, robô do WhatsApp) a partir da próxima tarefa. Trocar o endereço exige colar a chave
# junto (a chave antiga nunca vai para um endereço novo).
GATEWAY_ENVS = ("ANTHROPIC_BASE_URL", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_DEFAULT_OPUS_MODEL",
                "ANTHROPIC_DEFAULT_SONNET_MODEL", "ANTHROPIC_DEFAULT_HAIKU_MODEL")


def base_gateway(url):
    """Aceita a base ou o endereço completo (…/v1/messages) e devolve a base que o Claude usa (sem /v1)."""
    import ipaddress
    import urllib.parse
    u = (url or "").strip().rstrip("/")
    u = re.sub(r"/v1/messages$|/messages$|/v1$", "", u, flags=re.I).rstrip("/")
    p = urllib.parse.urlparse(u)
    if p.scheme not in ("https", "http") or not p.hostname or p.username or p.password or p.query or p.fragment:
        raise ValueError("endereço inválido (ex.: https://meu-gateway.com ou https://meu-gateway.com/v1/messages)")
    if p.scheme == "http":
        interno = "." not in p.hostname
        try:
            interno = interno or ipaddress.ip_address(p.hostname).is_private
        except ValueError:
            pass
        if not interno:
            raise ValueError("use https (http só para um gateway dentro da própria VPS)")
    return u


def gateway_info():
    aplicar()
    painel = _ler()
    k = os.environ.get("ANTHROPIC_AUTH_TOKEN") or os.environ.get("ANTHROPIC_API_KEY") or ""
    modo = ("ambos" if os.environ.get("ANTHROPIC_AUTH_TOKEN") and os.environ.get("ANTHROPIC_API_KEY") else
            "bearer" if os.environ.get("ANTHROPIC_AUTH_TOKEN") else "x-api-key" if k else "")
    return {"base": os.environ.get("ANTHROPIC_BASE_URL", "") or "https://api.anthropic.com (direto)",
            "origem": "painel" if painel.get("ANTHROPIC_BASE_URL") or painel.get("ANTHROPIC_API_KEY") or
            painel.get("ANTHROPIC_AUTH_TOKEN") else ".env.claude", "final": _final(k), "modo": modo,
            "opus": os.environ.get("ANTHROPIC_DEFAULT_OPUS_MODEL", ""),
            "sonnet": os.environ.get("ANTHROPIC_DEFAULT_SONNET_MODEL", ""),
            "haiku": os.environ.get("ANTHROPIC_DEFAULT_HAIKU_MODEL", "")}


def definir_gateway(dados):
    aplicar()
    with _trava:
        d = _ler()
        atual = os.environ.get("ANTHROPIC_BASE_URL", "")
        mudou_url = False
        if str(dados.get("url") or "").strip():
            nova = base_gateway(dados["url"])
            mudou_url = nova.rstrip("/") != atual.rstrip("/")
            d["ANTHROPIC_BASE_URL"] = nova
        chave = str(dados.get("chave") or "").strip()
        if mudou_url and not chave:
            raise ValueError("trocou o endereço: cole a chave junto (a chave antiga não vai para um endereço novo)")
        if chave:
            if not re.fullmatch(r"[\x21-\x7e]{8,600}", chave):
                raise ValueError("formato de chave inesperado (sem espaços ou acentos)")
            modo = dados.get("modo") if dados.get("modo") in ("x-api-key", "bearer", "ambos") else "ambos"
            d["ANTHROPIC_API_KEY"] = chave if modo in ("x-api-key", "ambos") else ""  # "" = desliga a do .env
            d["ANTHROPIC_AUTH_TOKEN"] = chave if modo in ("bearer", "ambos") else ""
        for campo, env in (("opus", "ANTHROPIC_DEFAULT_OPUS_MODEL"), ("sonnet", "ANTHROPIC_DEFAULT_SONNET_MODEL"),
                           ("haiku", "ANTHROPIC_DEFAULT_HAIKU_MODEL")):
            if campo in dados:
                v = str(dados[campo] or "").strip()
                if v and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/@-]{1,100}", v):
                    raise ValueError(f"nome de modelo inválido: {v}")
                if v:
                    d[env] = v
                else:
                    d.pop(env, None)
        _gravar(d)
    aplicar(forcar=True)
    _registrar("gateway do Claude alterado" + (" (endereço novo)" if mudou_url else ""), "ANTHROPIC_BASE_URL", quem="painel")
    return gateway_info()


def gateway_voltar_env():
    with _trava:
        d = {k: v for k, v in _ler().items() if k not in GATEWAY_ENVS}
        _gravar(d)
    aplicar(forcar=True)
    _registrar("gateway do Claude voltou ao .env.claude", "ANTHROPIC_BASE_URL", quem="painel")
    return gateway_info()


def diagnostico_gateway(modelo=""):
    """Chamada mínima e CRUA ao gateway do Claude (POST /v1/messages) e à lista de modelos, para mandar ao
    fornecedor: status HTTP, cabeçalhos úteis (server, cf-ray, cf-mitigated…), tempo e o começo do corpo como veio.
    A chave nunca aparece."""
    import urllib.error
    import urllib.request
    aplicar()
    base = (os.environ.get("ANTHROPIC_BASE_URL") or "https://api.anthropic.com").rstrip("/")
    url = base + ("/messages" if base.endswith("/v1") else "/v1/messages")
    k_api, k_bearer = os.environ.get("ANTHROPIC_API_KEY", ""), os.environ.get("ANTHROPIC_AUTH_TOKEN", "")
    cab = {"content-type": "application/json", "anthropic-version": "2023-06-01", "accept": "application/json",
           "user-agent": os.environ.get("JARVIS_USER_AGENT", "Jarvis/1.88 (+https://github.com/juanilso/jarvis)")}
    if k_api:
        cab["x-api-key"] = k_api
    if k_bearer or k_api:
        cab["authorization"] = "Bearer " + (k_bearer or k_api)
    modelo = modelo or os.environ.get("ANTHROPIC_DEFAULT_HAIKU_MODEL") or "claude-haiku-5-5"
    corpo = json.dumps({"model": modelo, "max_tokens": 8, "messages": [{"role": "user", "content": "ping"}]}).encode()
    uteis = ("server", "cf-ray", "cf-mitigated", "cf-cache-status", "content-type", "date", "retry-after",
             "request-id", "x-request-id", "x-ratelimit-remaining-requests", "anthropic-ratelimit-requests-remaining",
             "via", "x-cache")

    def chamar(u, dados=None):
        t0 = time.time()
        try:
            req = urllib.request.Request(u, data=dados, headers=cab, method="POST" if dados else "GET")
            with urllib.request.urlopen(req, timeout=60) as r:
                st, hd, corpo_r = r.status, r.headers, r.read(4000)
        except urllib.error.HTTPError as e:
            st, hd, corpo_r = e.code, e.headers, e.read(4000)
        except Exception as e:  # noqa: BLE001
            return {"url": u, "erro": f"{type(e).__name__}: {str(e)[:300]}", "ms": int((time.time() - t0) * 1000)}
        txt = corpo_r.decode("utf-8", "replace")
        tit = re.search(r"<title>(.*?)</title>", txt, re.I | re.S)
        return {"url": u, "status": st, "ms": int((time.time() - t0) * 1000),
                "cabecalhos": {h: hd.get(h) for h in uteis if hd.get(h)},
                "titulo_html": " ".join(tit.group(1).split())[:200] if tit else "",
                "corpo": txt[:2000]}
    r = {"quando": time.strftime("%Y-%m-%d %H:%M:%S"), "base": base, "modelo_testado": modelo,
         "chave": _final(k_bearer or k_api) + (" (x-api-key + Bearer)" if k_api and k_bearer else
                                               " (Bearer)" if k_bearer else " (x-api-key)" if k_api else " (sem chave!)"),
         "mensagem": chamar(url, corpo),
         "modelos": chamar(base + ("/models" if base.endswith("/v1") else "/v1/models"))}
    # uso de ferramentas: é o que os agentes fazem o tempo todo (ler/gravar arquivo). Gateway que não repassa
    # tool_use faz o agente repetir "Vou ler o arquivo:" sem nunca ler.
    modelo_f = os.environ.get("ANTHROPIC_DEFAULT_SONNET_MODEL") or modelo
    corpo_f = json.dumps({"model": modelo_f, "max_tokens": 200, "tool_choice": {"type": "any"},
                          "tools": [{"name": "ler_arquivo", "description": "Lê um arquivo do projeto.",
                                     "input_schema": {"type": "object", "properties": {"caminho": {"type": "string"}},
                                                      "required": ["caminho"]}}],
                          "messages": [{"role": "user", "content": "Leia o arquivo storyboard.json usando a ferramenta."}]
                          }).encode()
    r["ferramentas"] = chamar(url, corpo_f)
    r["ferramentas"]["modelo"] = modelo_f
    try:
        blocos = json.loads(r["ferramentas"].get("corpo") or "{}").get("content") or []
        r["ferramentas"]["chamou"] = any(isinstance(b, dict) and b.get("type") == "tool_use" for b in blocos)
    except ValueError:
        r["ferramentas"]["chamou"] = None
    for parte in ("mensagem", "modelos", "ferramentas"):  # a chave nunca volta, nem se o fornecedor ecoar
        for kk in (k_api, k_bearer):
            if kk and len(kk) > 6:
                r[parte]["corpo"] = r[parte].get("corpo", "").replace(kk, "***")
    return r


def texto_diagnostico(r):
    linhas = [f"Diagnóstico do gateway — {r['quando']} (horário da VPS)", f"Base: {r['base']}",
              f"Chave: {r['chave']} · modelo testado: {r['modelo_testado']}"]
    for nome, parte in (("POST /v1/messages", r["mensagem"]), ("GET /v1/models", r["modelos"])):
        linhas.append(f"\n== {nome} → {parte['url']}")
        if parte.get("erro"):
            linhas.append(f"ERRO DE CONEXÃO: {parte['erro']} ({parte['ms']} ms)")
            continue
        linhas.append(f"HTTP {parte['status']} em {parte['ms']} ms")
        for h, v in parte["cabecalhos"].items():
            linhas.append(f"{h}: {v}")
        if parte["titulo_html"]:
            linhas.append(f"<title>: {parte['titulo_html']}")
        linhas.append("Corpo (início, como veio):\n" + parte["corpo"][:1500])
    f = r.get("ferramentas") or {}
    if f:
        veredito = ("✅ o gateway repassa chamadas de ferramenta (tool_use)" if f.get("chamou") else
                    "❌ o gateway NÃO devolveu tool_use: os agentes não conseguem ler/gravar arquivos e entram em "
                    "repetição (“Vou ler o arquivo:”). Mostre isto ao fornecedor." if f.get("chamou") is False else
                    "❓ resposta não é JSON")
        linhas.append(f"\n== Uso de ferramentas (modelo {f.get('modelo')}) → {veredito}")
        if f.get("erro"):
            linhas.append(f"ERRO DE CONEXÃO: {f['erro']}")
        else:
            linhas.append(f"HTTP {f.get('status')} em {f.get('ms')} ms\nCorpo (início):\n" + (f.get("corpo") or "")[:800])
    return "\n".join(linhas)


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
                "configurada": bool(v), "origem": origem,
                "testavel": env in TESTE_PROVEDOR or bool(re.match(r"(GEMINI|XAI|ELEVENLABS)_API_KEY_\d", env))}
        g_conta = next((g for g, (_n, envs) in GRUPOS.items() if env in envs), "")
        if g_conta and v:
            st = next((x for x in status_contas(g_conta) if x["env"] == env), None)
            if st and st["descansando"]:
                item["aviso"] = f"⏸ no limite até {st['ate']}; usando a próxima conta"
            elif st and st.get("parcial"):
                item["aviso"] = ("⏸ só no limite para " + ", ".join(st["parcial"])
                                 + " (o resto funciona normal; nesse uso, vai para a próxima conta)")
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
    if env.startswith("XAI_API_KEY_"):
        return _testar_simples("https://api.x.ai/v1/models", {"Authorization": f"Bearer {os.environ.get(env, '')}"})
    if env.startswith("ELEVENLABS_API_KEY_"):
        return _testar_simples("https://api.elevenlabs.io/v1/user/subscription", {"xi-api-key": os.environ.get(env, "")})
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


def _mcp_list():
    import subprocess
    r = subprocess.run(["claude", "mcp", "list"], capture_output=True, text=True, timeout=60)
    return r.stdout + r.stderr


def _todas_conexoes(saida):
    """As de CONEXOES + as contas extras do Canva que você adicionou (canva-2, canva-3…)."""
    extras = sorted({m.group(1) for m in re.finditer(r"(?m)^\s*(canva-\d+):\s", saida)},
                    key=lambda x: int(x.split("-")[1]))
    return {**CONEXOES, **{e: f"Canva · conta {e.split('-')[1]}" for e in extras}}


def _conexao_valida(cid):
    return cid in CONEXOES or bool(re.fullmatch(r"canva-\d{1,2}", cid or ""))


def conexoes():
    """Status das conexões MCP por login (OAuth), pelo `claude mcp list`."""
    try:
        saida = _mcp_list()
    except Exception as e:  # noqa: BLE001
        return [{"id": k, "nome": n, "status": f"não consegui verificar ({type(e).__name__})"} for k, n in CONEXOES.items()]
    res = []
    for k, n in _todas_conexoes(saida).items():
        linha = next((ln for ln in saida.splitlines() if re.search(rf"(^|[:\s]){re.escape(k)}(:|\s|$)", ln, re.I)), "")
        if not linha:
            st = "não instalado"
        elif "✓" in linha or "connected" in linha.lower() and "not" not in linha.lower():
            st = "conectado"
        elif "auth" in linha.lower():
            st = "precisa entrar na conta"
        else:
            st = "com erro"
        res.append({"id": k, "nome": n, "status": st, "extra": k not in CONEXOES})
    return res


def conexao_adicionar_canva():
    """Mais uma conta do Canva (reserva): registra o mesmo servidor do Canva com outro nome (canva-2, canva-3…),
    com login próprio. Devolve o id; depois é só entrar na conta (conexao_entrar)."""
    import subprocess
    saida = _mcp_list()
    linha = next((ln for ln in saida.splitlines() if re.search(r"(^|[:\s])canva(:|\s)", ln, re.I)), "")
    m = re.search(r"https://\S+", linha)
    if not m:
        raise ValueError("não achei o Canva principal instalado (rode jarvis-extras na VPS)")
    usados = {int(x) for x in re.findall(r"(?m)^\s*canva-(\d+):", saida)}
    n = next(i for i in range(2, 10) if i not in usados)
    cid = f"canva-{n}"
    r = subprocess.run(["claude", "mcp", "add", "-s", "user", "--transport", "http", cid, m.group(0)],
                       capture_output=True, text=True, timeout=60)
    if r.returncode:
        raise ValueError("não consegui adicionar: " + (r.stdout + r.stderr).strip()[-300:])
    _registrar("conta extra adicionada", cid, quem="painel")
    return cid


def conexao_remover(cid):
    import subprocess
    if not re.fullmatch(r"canva-\d{1,2}", cid or ""):
        raise ValueError("só as contas extras do Canva saem por aqui")
    subprocess.run(["claude", "mcp", "logout", cid], capture_output=True, text=True, timeout=60)
    r = subprocess.run(["claude", "mcp", "remove", "-s", "user", cid], capture_output=True, text=True, timeout=60)
    if r.returncode:
        raise ValueError((r.stdout + r.stderr).strip()[-300:])
    _registrar("conta extra removida", cid, quem="painel")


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
    if not _conexao_valida(cid):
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
    if not _conexao_valida(cid):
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


# ------------------------------------------------------------ várias contas por serviço (reserva automática)
# Gemini (GEMINI_API_KEY + _2.._4), Grok/xAI (XAI_API_KEY + _2.._4) e ElevenLabs (a chave do painel de voz +
# ELEVENLABS_API_KEY_2.._4). Quando uma conta bate o limite (429, cota, créditos), ela "descansa" e a próxima
# assume na hora: 2 min se o limite é por minuto, até a virada da cota diária se é por dia, 1 h nos outros casos.
# O descanso vale para todos os contêineres (jarvis-gemini-descanso.json). Uma geração em andamento termina na
# mesma conta em que começou.
GRUPOS = {
    "gemini": ("Gemini", ("GEMINI_API_KEY", "GEMINI_API_KEY_2", "GEMINI_API_KEY_3", "GEMINI_API_KEY_4")),
    "xai": ("Grok (xAI)", ("XAI_API_KEY", "XAI_API_KEY_2", "XAI_API_KEY_3", "XAI_API_KEY_4")),
    "elevenlabs": ("ElevenLabs", ("ELEVENLABS_PAINEL", "ELEVENLABS_API_KEY_2", "ELEVENLABS_API_KEY_3",
                                  "ELEVENLABS_API_KEY_4")),
}
GEMINI_ENVS = GRUPOS["gemini"][1]
ARQ_DESCANSO = os.path.join(CONFIG_DIR, "jarvis-gemini-descanso.json")
_fixa = threading.local()
_descanso_mem = {}  # cópia em memória (se o arquivo não puder ser gravado)


def _descanso():
    try:
        with open(ARQ_DESCANSO, encoding="utf-8") as f:
            d = json.load(f)
        d = {k: v for k, v in d.items() if isinstance(v, dict)}
        if not any(k == "_v2" for k in d):  # 1.96: descanso agora é por USO (texto/imagem/vídeo); os antigos (conta
            d = {k: v for k, v in d.items() if "#" in k}  # inteira) caem — a conta volta a servir para o resto
            d["_v2"] = {"ate": 0}
            try:
                with open(ARQ_DESCANSO, "w", encoding="utf-8") as f:
                    json.dump(d, f)
            except OSError:
                pass
        return d
    except (OSError, ValueError):
        return dict(_descanso_mem)


def _valor(env):
    if env == "ELEVENLABS_PAINEL":  # a principal da ElevenLabs fica no painel de voz (não no cofre de chaves)
        try:
            import elevenlabs
            return elevenlabs.config().get("token", "")
        except Exception:  # noqa: BLE001
            return ""
    return os.environ.get(env, "")


def contas(grupo):
    """[(env, chave)] das contas cadastradas do serviço, na ordem."""
    aplicar()
    return [(e, _valor(e)) for e in GRUPOS[grupo][1] if _valor(e)]


def _fixas():
    if not hasattr(_fixa, "d"):
        _fixa.d = {}
    return _fixa.d


def atual(grupo):
    """A chave a usar agora: a fixada nesta geração, senão a 1ª conta que não está descansando
    (todas descansando: a que volta primeiro). "" se não há nenhuma."""
    return _fixas().get(grupo) or _livre_agora(grupo)


def _ate_conta(d, env, k, uso=None):
    """Até quando esta conta está no limite para este uso (0 = livre). Descanso da conta inteira vale para tudo;
    descanso de um uso (ex.: imagem) só vale para ele. Chave trocada = descanso não vale mais."""
    agora, ate = time.time(), 0
    for chave_d in ([env] + ([f"{env}#{uso}"] if uso else [])):
        r = d.get(chave_d) or {}
        if r.get("ate", 0) > agora and r.get("final") == k[-6:]:
            ate = max(ate, r["ate"])
    return ate


def _livre_agora(grupo="gemini", uso=None):
    cs = contas(grupo)
    if not cs:
        return ""
    d = _descanso()
    for env, k in cs:
        if not _ate_conta(d, env, k, uso):
            return k
    return min(cs, key=lambda c: _ate_conta(d, c[0], c[1], uso))[1]


USOS = {"texto": "texto/visão", "imagem": "imagem", "video": "vídeo"}


def env_de(grupo, chave):
    return next((e for e, k in contas(grupo) if k == chave), "")


def eh_limite(msg):
    return bool(re.search(r"\b429\b|RESOURCE_EXHAUSTED|quota|rate.?limit|too many requests|limit exceeded|exceeded your"
                          r"|billing|credits? (?:exhausted|depleted)|insufficient|out of credits|not enough credits",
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


def cansou(grupo, chave, msg="", segundos=None, uso=None):
    """Marca a conta desta chave como no limite (só para este USO, se informado: no Gemini gratuito cada modelo tem
    a sua cota — imagem esgotada não impede texto). Devolve True se há outra conta para tentar."""
    env = env_de(grupo, chave)
    if not env:
        return False
    with _trava:
        d = _descanso()
        d[f"{env}#{uso}" if uso else env] = {"ate": time.time() + segundos if segundos else _ate(msg), "final": chave[-6:],
                  "motivo": str(msg)[:200], "quando": time.strftime("%Y-%m-%d %H:%M")}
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
    _registrar(f"limite: passou para a próxima conta ({str(msg)[:80]})", env if env != "ELEVENLABS_PAINEL" else
               "ElevenLabs (principal)", quem="automático")
    return _livre_agora(grupo, uso) != chave


def com_conta(grupo, func, *a, chave=None, pular=None, uso=None, **k):
    """Roda func(*a, **k) com uma conta do serviço fixada (atual(grupo) devolve ela durante a chamada). Se der limite
    e houver outra conta, tenta na próxima. chave=…: só aquela conta. pular=regex: outros erros que também passam
    para a próxima conta (ex.: a voz não existe nesta conta da ElevenLabs), com 1 h de descanso."""
    nome = GRUPOS[grupo][0]
    tentadas, ultimo_erro = set(), f"nenhuma chave do {nome} cadastrada"
    while True:
        k_atual = chave or _fixas().get(grupo) or _livre_agora(grupo, uso)
        if not k_atual or k_atual in tentadas:
            raise RuntimeError(f"todas as contas do {nome} estão no limite agora"
                               + (f" para {USOS.get(uso, uso)}" if uso else "") + "; " + str(ultimo_erro)[:300])
        tentadas.add(k_atual)
        fx = _fixas()
        anterior = fx.get(grupo, "")
        fx[grupo] = k_atual
        try:
            return func(*a, **k)
        except Exception as e:  # noqa: BLE001
            ultimo_erro = e
            outro = bool(pular and re.search(pular, str(e), re.I))
            if chave or not (eh_limite(str(e)) or outro) or not cansou(grupo, k_atual, str(e), 3600 if outro and not eh_limite(str(e)) else None, uso):
                raise
        finally:
            fx[grupo] = anterior


def _hora_br(ts):
    try:
        from zoneinfo import ZoneInfo
        import datetime as dt
        return dt.datetime.fromtimestamp(ts, ZoneInfo(os.environ.get("TZ") or "America/Sao_Paulo")).strftime("%d/%m %H:%M")
    except Exception:  # noqa: BLE001
        return time.strftime("%d/%m %H:%M", time.localtime(ts))


def status_contas(grupo):
    """Para o painel: cada conta, se está ativa ou descansando (até quando)."""
    d, agora, res = _descanso(), time.time(), []
    for env, k in contas(grupo):
        r = d.get(env) or {}
        desc = r.get("ate", 0) > agora and r.get("final") == k[-6:]
        parcial = []
        for uso, rot in USOS.items():
            ru = d.get(f"{env}#{uso}") or {}
            if ru.get("ate", 0) > agora and ru.get("final") == k[-6:]:
                parcial.append(f"{rot} até {_hora_br(ru['ate'])}"
                               + (" — sem cota gratuita neste modelo" if re.search(r"limit:\s*0\b", ru.get("motivo", "")) else ""))
        res.append({"env": env, "final": _final(k), "descansando": desc,
                    "ate": _hora_br(r["ate"]) if desc else "",
                    "motivo": r.get("motivo", "") if desc else "", "parcial": parcial})
    return res


# compatibilidade (código que já usava os nomes do Gemini)
def gemini_contas():
    return contas("gemini")


def gemini_atual():
    return atual("gemini")


def gemini_env(chave):
    return env_de("gemini", chave)


def gemini_cansou(chave, msg=""):
    return cansou("gemini", chave, msg)


def com_gemini(func, *a, chave=None, uso=None, **k):
    return com_conta("gemini", func, *a, chave=chave, uso=uso, **k)


def gemini_status():
    return status_contas("gemini")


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


def _testar_simples(url, cab):
    import urllib.error
    import urllib.request
    if not any(v.split()[-1] for v in cab.values()):
        return {"ok": False, "texto": "chave não configurada"}
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={**cab, "User-Agent": "Jarvis"}), timeout=30) as r:
            r.read()
        return {"ok": True, "texto": "funcionando"}
    except urllib.error.HTTPError as e:
        return {"ok": False, "texto": f"HTTP {e.code}: {e.read().decode(errors='replace')[:200]}"}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "texto": f"{type(e).__name__}: {str(e)[:200]}"}
