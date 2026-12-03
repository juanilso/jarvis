"""🧰 Central de ferramentas: quais ferramentas os agentes usam para cada tipo de trabalho, em que ordem, e se estão
funcionando de verdade.

Por que existe: um agente fez um mascote "de Paint" dizendo que tinha estourado o limite das ferramentas, sem ter
usado nenhuma. Agora:
- Você escolhe, por tipo de trabalho (imagem/ilustração, vídeo, voz…), a ordem das ferramentas e se é ESTRITO
  (só essas; se todas falharem, o agente PARA e te avisa, em vez de improvisar).
- Toda chamada registra sucesso ou o ERRO REAL (limite, crédito, chave inválida…) com a data. O painel mostra, e um
  botão testa na hora.
- Quando uma ferramenta falha, você recebe o aviso com a causa e onde resolver (chave, crédito, plano). Os agentes
  recebem no prompt o estado atual e são proibidos de inventar limite ou substituir por desenho feito à mão.
- `jarvis-imagem` é o caminho único para imagem: segue a sua ordem, registra e avisa.
Guardado em <config do Claude>/jarvis-ferramentas.json (preferências) e jarvis-ferramentas-status.json (estado).
"""
import base64
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request

CONFIG_DIR = os.path.expanduser(os.environ.get("CLAUDE_CONFIG_DIR", "~/.claude"))
ARQ = os.path.join(CONFIG_DIR, "jarvis-ferramentas.json")
ARQ_ST = os.path.join(CONFIG_DIR, "jarvis-ferramentas-status.json")
_trava = threading.Lock()

# id: (nome, categoria, onde configurar)
FERRAMENTAS = {
    "chatgpt_imagem": ("ChatGPT (gpt-image) · imagem e edição, fundo transparente", "imagem",
                       "🧠 Cérebro › 🎨 ChatGPT (chave/gateway, modelo de imagem)"),
    "canva_imagem": ("Canva · gerar imagem (conta Pro: não gasta as contas do Gemini)", "imagem",
                     "🧠 Cérebro › 🔑 Chaves e conexões › Canva"),
    "gemini_imagem": ("Gemini (Nano Banana) · imagem e edição", "imagem", "🔑 Chaves › GEMINI_API_KEY (+ contas reserva GEMINI_API_KEY_2…4; créditos no Google AI Studio)"),
    "cloudflare_imagem": ("Cloudflare Workers AI (FLUX) · imagem rápida", "imagem",
                          "🔑 Chaves › CLOUDFLARE_ACCOUNT_ID e CLOUDFLARE_API_TOKEN"),
    "gemini_video": ("Gemini Omni · vídeo com IA (motor do Flow)", "video", "🔑 Chaves › GEMINI_API_KEY (+ contas reserva GEMINI_API_KEY_2…4; créditos no AI Studio)"),
    "chatgpt_video": ("ChatGPT · vídeo pelo seu gateway", "video", "🧠 Cérebro › 🎨 ChatGPT (modelo de vídeo)"),
    "grok_video": ("Grok Imagine (xAI) · vídeo com IA, com áudio", "video",
                   "🔑 Chaves › Grok (xAI): XAI_API_KEY (+ contas reserva XAI_API_KEY_2…4), com créditos em console.x.ai (a assinatura SuperGrok não vale para a API)"),
    "animar": ("Animar imagem (ffmpeg, grátis)", "video", "sempre disponível"),
    "elevenlabs": ("ElevenLabs · voz", "voz", "🧠 Cérebro › voz/ElevenLabs (chave e créditos) + 🔑 Chaves › ElevenLabs · conta 2…4 (reservas)"),
    "voz_gratis": ("Voz gratuita (Edge)", "voz", "sempre disponível"),
    "canva": ("Canva · modelos, kit de marca da equipe, edição; exporta PNG/MP4", "design",
              "🧠 Cérebro › 🔑 Chaves e conexões › Canva (conta e equipe)"),
    "html": ("HTML/CSS + Chromium · texto nítido, layout, peças", "design", "sempre disponível (jarvis-youtube quadro)"),
}
CATEGORIAS = {
    "imagem": "🖼 Imagem e ilustração (mascote, personagem, fundo, foto, arte)",
    "video": "🎥 Vídeo com IA (clipes)",
    "voz": "🎙 Voz e narração",
    "design": "🧩 Texto na arte, layout e peças",
}
PADRAO = {
    "ordem": {"imagem": ["canva_imagem", "chatgpt_imagem", "gemini_imagem", "cloudflare_imagem"],
              "video": ["gemini_video", "grok_video", "chatgpt_video", "animar"],
              "voz": ["elevenlabs", "voz_gratis"], "design": ["canva", "html"]},
    "estrito": {"imagem": True, "video": True, "voz": False, "design": False},
    "notas": "",  # outras ferramentas que você tem e quando usar (ex.: Canva)
}


# ------------------------------------------------------------------ preferências
def config():
    try:
        with open(ARQ, encoding="utf-8") as f:
            c = json.load(f)
    except (OSError, ValueError):
        c = {}
    ordem = {k: [f for f in (c.get("ordem", {}).get(k) or v) if f in FERRAMENTAS and FERRAMENTAS[f][1] == k]
             for k, v in PADRAO["ordem"].items()}
    for k, v in PADRAO["ordem"].items():  # ferramenta nova que você ainda não ordenou entra no fim
        ordem[k] = ordem[k] or v
        ordem[k] += [f for f in v if f not in ordem[k]]
    if c and not c.get("migr_1_92"):  # 1.92: Canva (conta Pro) vira a 1ª opção de imagem também
        ordem["imagem"] = ["canva_imagem"] + [f for f in ordem["imagem"] if f != "canva_imagem"]
        if "html" in ordem.get("design", []):  # HTML é a última opção de layout
            ordem["design"] = [f for f in ordem["design"] if f != "html"] + ["html"]
        try:
            c.update(ordem=ordem, migr_1_92=True)
            with open(ARQ, "w", encoding="utf-8") as f:
                json.dump(c, f, ensure_ascii=False, indent=1)
        except OSError:
            pass
    if c and not c.get("migr_1_85"):  # 1.85: Canva vira a 1ª opção de layout; Grok entra logo depois do Gemini
        ordem["design"] = ["canva"] + [f for f in ordem["design"] if f != "canva"]
        if "grok_video" in ordem["video"] and "gemini_video" in ordem["video"]:
            ordem["video"].remove("grok_video")
            ordem["video"].insert(ordem["video"].index("gemini_video") + 1, "grok_video")
        try:
            c.update(ordem=ordem, migr_1_85=True)
            with open(ARQ, "w", encoding="utf-8") as f:
                json.dump(c, f, ensure_ascii=False, indent=1)
        except OSError:
            pass
    desligadas = [f for f in c.get("desligadas", []) if f in FERRAMENTAS]
    return {"ordem": ordem, "estrito": {**PADRAO["estrito"], **(c.get("estrito") or {})}, "desligadas": desligadas,
            "notas": c.get("notas", "")}


def salvar(novo):
    c = config()
    for k in CATEGORIAS:
        o = (novo.get("ordem") or {}).get(k)
        if isinstance(o, list):
            c["ordem"][k] = [f for f in o if f in FERRAMENTAS and FERRAMENTAS[f][1] == k] or c["ordem"][k]
        if k in (novo.get("estrito") or {}):
            c["estrito"][k] = bool(novo["estrito"][k])
    if isinstance(novo.get("desligadas"), list):
        c["desligadas"] = [f for f in novo["desligadas"] if f in FERRAMENTAS]
    if "notas" in novo:
        c["notas"] = str(novo["notas"] or "")[:4000]
    os.makedirs(CONFIG_DIR, exist_ok=True)
    c["migr_1_85"] = True
    c["migr_1_92"] = True
    with open(ARQ, "w", encoding="utf-8") as f:
        json.dump(c, f, ensure_ascii=False, indent=1)
    return c


def ordem(cat):
    c = config()
    return [f for f in c["ordem"][cat] if f not in c["desligadas"]]


# ------------------------------------------------------------------ estado (sucesso / erro real)
def _st():
    try:
        with open(ARQ_ST, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _gravar_st(d):
    os.makedirs(CONFIG_DIR, exist_ok=True)
    tmp = ARQ_ST + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)
    os.replace(tmp, ARQ_ST)


def classificar(erro):
    e = str(erro)
    if re.search(r"\b429\b|quota|rate.?limit|RESOURCE_EXHAUSTED|too many", e, re.I):
        return "limite", "limite/cota atingido: espere, aumente o plano ou use outra conta/chave"
    if re.search(r"billing|credit|insufficient|payment|saldo|balance|402", e, re.I):
        return "credito", "sem crédito/faturamento: recarregue ou ative o faturamento na plataforma"
    if re.search(r"\b401\b|\b403\b|invalid.*key|unauthori|permission|forbidden|sem chave|não configurad|API key", e, re.I):
        return "chave", "chave ausente, inválida ou sem permissão: troque/cadastre a chave"
    if re.search(r"safety|blocked|policy|recus|SAFETY|PROHIBITED", e, re.I):
        return "conteudo", "a plataforma recusou o pedido (regras de conteúdo): reescreva o pedido"
    if re.search(r"timed out|timeout|conex|connection|5\d\d", e, re.I):
        return "instavel", "a plataforma está instável ou fora do ar agora"
    return "erro", "erro da ferramenta"


def ok(fid):
    with _trava:
        d = _st()
        d[fid] = {**d.get(fid, {}), "estado": "ok", "ultimo_ok": time.time()}
        _gravar_st(d)


def falhou(fid, erro, avisar=True):
    tipo, explica = classificar(erro)
    with _trava:
        d = _st()
        ant = d.get(fid, {})
        d[fid] = {**ant, "estado": "erro", "tipo": tipo, "erro": str(erro)[:500], "quando": time.time(),
                  "explica": explica}
        avisado = ant.get("avisado", 0)
        mandar = avisar and time.time() - avisado > 2 * 3600 and tipo != "conteudo"
        if mandar:
            d[fid]["avisado"] = time.time()
        _gravar_st(d)
    if mandar:
        nome, _cat, onde = FERRAMENTAS.get(fid, (fid, "", ""))
        _aviso(f"🧰 A ferramenta {nome} falhou: {explica}.\nErro: {str(erro)[:300]}\nOnde resolver: {onde}. "
               "Depois toque em 🧪 Testar em 🧠 Cérebro › 🧰 Ferramentas.")
    return tipo, explica


def _aviso(txt):
    try:
        import reginaldo
        reginaldo.ao_dono(txt, "Ferramentas")
    except Exception:  # noqa: BLE001
        try:
            import rotinas
            rotinas.avisar_telegram(txt)
        except Exception:  # noqa: BLE001
            pass


def configurada(fid):
    try:
        import chaves
        chaves.aplicar()
    except Exception:  # noqa: BLE001
        pass
    if fid in ("chatgpt_imagem", "chatgpt_video"):
        try:
            import chatgpt
            return chatgpt.configurado() and (fid != "chatgpt_video" or bool(chatgpt.config().get("modelo_video")))
        except Exception:  # noqa: BLE001
            return False
    if fid in ("gemini_imagem", "gemini_video"):
        return any(os.environ.get(e) for e in ("GEMINI_API_KEY", "GEMINI_API_KEY_2", "GEMINI_API_KEY_3", "GEMINI_API_KEY_4"))
    if fid == "cloudflare_imagem":
        return bool(os.environ.get("CLOUDFLARE_ACCOUNT_ID") and os.environ.get("CLOUDFLARE_API_TOKEN"))
    if fid == "elevenlabs":
        try:
            import elevenlabs
            return bool(elevenlabs.config().get("token"))
        except Exception:  # noqa: BLE001
            return False
    if fid == "grok_video":
        return any(os.environ.get(e) for e in ("XAI_API_KEY", "XAI_API_KEY_2", "XAI_API_KEY_3", "XAI_API_KEY_4"))
    if fid in ("canva", "canva_imagem"):
        return _canva_conectado()
    return True


_canva = {"t": 0, "ok": False}


def _canva_conectado():
    """Alguma conta do Canva conectada no Claude do Jarvis? (`claude mcp list`, guardado por 10 min)"""
    return bool(canva_contas())


def canva_contas():
    """Ids das contas do Canva conectadas, na ordem (canva, canva-2, …)."""
    if time.time() - _canva["t"] >= 600:
        try:
            import chaves
            _canva["contas"] = [c["id"] for c in chaves.conexoes()
                                if (c["id"] == "canva" or c["id"].startswith("canva-")) and c["status"] == "conectado"]
        except Exception:  # noqa: BLE001
            _canva["contas"] = []
        _canva["ok"] = bool(_canva["contas"])
        _canva["t"] = time.time()
    return _canva.get("contas", ["canva"] if _canva.get("ok") else [])


def estado():
    d, c = _st(), config()
    out = {}
    for fid, (nome, cat, onde) in FERRAMENTAS.items():
        s = d.get(fid, {})
        out[fid] = {"nome": nome, "categoria": cat, "onde": onde, "configurada": configurada(fid),
                    "ligada": fid not in c["desligadas"], "estado": s.get("estado", "nunca usada"),
                    "erro": s.get("erro", ""), "explica": s.get("explica", ""), "quando": s.get("quando"),
                    "ultimo_ok": s.get("ultimo_ok")}
    return out


# ------------------------------------------------------------------ imagem (caminho único)
TAMANHOS = {"quadrado": ("1024x1024", "1:1"), "retrato": ("1024x1536", "2:3"), "vertical": ("1024x1536", "9:16"),
            "horizontal": ("1536x1024", "16:9")}


def _gemini_imagem(prompt, formato, refs):
    import chaves
    chaves.aplicar()
    chave = chaves.gemini_atual()  # a conta fixada por chaves.com_gemini (reserva automática)
    if not chave:
        raise RuntimeError("sem chave do Gemini (GEMINI_API_KEY)")
    base = os.environ.get("JARVIS_GEMINI_URL", "https://generativelanguage.googleapis.com/v1beta").rstrip("/")
    cab = {"x-goog-api-key": chave, "Content-Type": "application/json"}

    def http(url, corpo=None):
        req = urllib.request.Request(url, data=json.dumps(corpo).encode() if corpo is not None else None, headers=cab)
        try:
            with urllib.request.urlopen(req, timeout=240) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"HTTP {e.code}: {e.read().decode(errors='replace')[:300]}") from None
    fixo = os.environ.get("JARVIS_GEMINI_MODELO_IMAGEM", "").strip()
    if fixo:
        modelos = [fixo]
    else:
        nomes = [m["name"].split("/", 1)[-1] for m in http(base + "/models?pageSize=200").get("models", [])
                 if "generateContent" in (m.get("supportedGenerationMethods") or []) and "image" in m.get("name", "")
                 and "gemini" in m.get("name", "")]
        nomes.sort(key=lambda n: ("preview" in n or "exp" in n, [-int(x) for x in re.findall(r"\d+", n)[:2]]))
        modelos = nomes[:3]
    if not modelos:
        raise RuntimeError("nenhum modelo de imagem do Gemini disponível para esta chave")
    partes = [{"inline_data": {"mime_type": "image/png", "data": base64.b64encode(open(r, "rb").read()).decode()}}
              for r in (refs or [])[:6]] + [{"text": prompt}]
    erros = []
    for m in modelos:
        try:
            r = http(f"{base}/models/{m}:generateContent", {"contents": [{"parts": partes}], "generationConfig": {
                "responseModalities": ["IMAGE"], "imageConfig": {"aspectRatio": TAMANHOS.get(formato, ("", "1:1"))[1]}}})
            for c in r.get("candidates") or []:
                for p in (c.get("content") or {}).get("parts") or []:
                    dado = (p.get("inlineData") or p.get("inline_data") or {}).get("data")
                    if dado:
                        return base64.b64decode(dado), f"Gemini ({m})"
            erros.append(f"{m}: respondeu sem imagem ({str(r.get('promptFeedback') or '')[:120]})")
        except RuntimeError as e:
            erros.append(f"{m}: {e}")
            if re.search(r"429|quota|billing|401|403", str(e)):
                break
    raise RuntimeError("; ".join(erros)[:600])


def _cloudflare_imagem(prompt, formato, refs):
    import jogos_arte
    if refs:
        raise RuntimeError("a Cloudflare (FLUX) não usa imagem de referência")
    return jogos_arte._cloudflare(prompt), "Cloudflare (FLUX)"


def _chatgpt_imagem(prompt, formato, refs, transparente=False):
    import chatgpt
    if transparente:
        return chatgpt.imagem_bytes(prompt, formato, refs or None, fundo="transparent")
    return chatgpt.imagem_bytes(prompt, formato, refs or None)


def imagem(prompt, formato="quadrado", refs=None, transparente=False, so=None, reaproveitar=False):
    """Gera imagem seguindo a SUA ordem. Devolve (png, de, tentativas). Se todas falharem: RuntimeError com o motivo
    de cada uma (o agente deve parar e avisar, não improvisar)."""
    if not reaproveitar:
        return _imagem_gerar(prompt, formato, refs, transparente, so)
    import hashlib
    chave_cache = hashlib.sha256(json.dumps([prompt, formato, transparente, so,
                                             [hashlib.sha256(r).hexdigest() if isinstance(r, bytes) else str(r)
                                              for r in (refs or [])]]).encode()).hexdigest()[:32]
    cache = os.path.join(CONFIG_DIR, "jarvis-cache-imagens", chave_cache + ".png")
    if os.path.isfile(cache) and time.time() - os.path.getmtime(cache) < 14 * 86400:
        with open(cache, "rb") as f:  # mesmo pedido de novo: reaproveita (não gasta crédito)
            return f.read(), "reaproveitada (mesmo pedido já gerado)", []
    png, de, tent = _imagem_gerar(prompt, formato, refs, transparente, so)
    try:
        os.makedirs(os.path.dirname(cache), exist_ok=True)
        with open(cache, "wb") as f:
            f.write(png)
        velhas = sorted((os.path.join(os.path.dirname(cache), x) for x in os.listdir(os.path.dirname(cache))),
                        key=os.path.getmtime)
        for v in velhas[:-300]:
            os.remove(v)
    except OSError:
        pass
    return png, de, tent


def _imagem_gerar(prompt, formato, refs, transparente, so):
    lista = [so] if so else ordem("imagem")
    funcoes = {"chatgpt_imagem": lambda: _chatgpt_imagem(prompt, formato, refs, transparente),
               "gemini_imagem": lambda: __import__("chaves").com_gemini(_gemini_imagem, prompt, formato, refs, uso="imagem"),
               "cloudflare_imagem": lambda: _cloudflare_imagem(prompt, formato, refs)}
    tentativas = []
    for fid in lista:
        if fid not in funcoes:
            continue
        if not configurada(fid):
            tentativas.append(f"{FERRAMENTAS[fid][0]}: não configurada ({FERRAMENTAS[fid][2]})")
            continue
        try:
            dados, de = funcoes[fid]()
            if transparente and fid != "chatgpt_imagem":
                de += " (sem fundo transparente: recorte depois)"
            ok(fid)
            return dados, de, tentativas
        except Exception as e:  # noqa: BLE001
            _tipo, explica = falhou(fid, e)
            tentativas.append(f"{FERRAMENTAS[fid][0]}: {explica} ({str(e)[:160]})")
    raise RuntimeError("nenhuma ferramenta de imagem funcionou:\n- " + "\n- ".join(tentativas or ["nenhuma ligada"]))


def testar(fid):
    """Teste real e barato da ferramenta (gera algo mínimo). Devolve {ok, texto}."""
    try:
        if fid in ("chatgpt_imagem", "gemini_imagem", "cloudflare_imagem"):
            _png, de, _t = imagem("a small simple blue circle icon on white background", "quadrado", so=fid)
            return {"ok": True, "texto": f"✅ funcionando ({de})"}
        if fid == "gemini_video":
            if not configurada(fid):
                raise RuntimeError("sem chave do Gemini")
            import clipes
            clipes._http(f"{clipes._base()}/models?pageSize=1", tempo=30)
            ok(fid)
            return {"ok": True, "texto": "✅ chave aceita pelo Gemini (o vídeo em si é cobrado por segundo; não gerei para não gastar)"}
        if fid == "grok_video":
            if not configurada(fid):
                raise RuntimeError("sem XAI_API_KEY")
            import chaves
            r = chaves.testar("XAI_API_KEY")
            if not r.get("ok"):
                raise RuntimeError(r.get("texto") or "chave recusada")
            ok(fid)
            return {"ok": True, "texto": "✅ chave do xAI aceita (o vídeo é cobrado por segundo; não gerei para não gastar)"}
        if fid in ("canva", "canva_imagem"):
            _canva["t"] = 0
            if not _canva_conectado():
                raise RuntimeError("Canva não conectado no Jarvis")
            ok(fid)
            return {"ok": True, "texto": "✅ Canva conectado"}
        if fid == "chatgpt_video":
            import chatgpt
            if not chatgpt.config().get("modelo_video"):
                raise RuntimeError("sem modelo de vídeo escolhido no 🎨 ChatGPT")
            r = chatgpt.testar()
            if not r["ok"]:
                raise RuntimeError(r["texto"])
            ok(fid)
            return {"ok": True, "texto": "✅ gateway respondendo (o vídeo em si não foi gerado, para não gastar)"}
        if fid == "elevenlabs":
            import elevenlabs
            elevenlabs.gerar_ogg("Teste.")
            ok(fid)
            return {"ok": True, "texto": "✅ voz gerada"}
        ok(fid)
        return {"ok": True, "texto": "✅ disponível"}
    except Exception as e:  # noqa: BLE001
        _tipo, explica = falhou(fid, e, avisar=False)
        return {"ok": False, "texto": f"⚠ {explica}: {str(e)[:300]}"}


# ------------------------------------------------------------------ regra para os agentes
def regra():
    c, st = config(), estado()
    linhas = ["## 🧰 FERRAMENTAS (definidas pelo dono; siga a ordem)"]
    for cat, titulo in CATEGORIAS.items():
        itens = []
        for fid in c["ordem"][cat]:
            s = st[fid]
            if not s["ligada"]:
                continue
            marca = ("❌ não configurada" if not s["configurada"] else
                     f"⚠ falhou em {time.strftime('%d/%m %H:%M', time.localtime(s['quando']))}: {s['explica']}"
                     if s["estado"] == "erro" else "✅" if s["estado"] == "ok" else "(disponível)")
            itens.append(f"{s['nome']} {marca}")
        linhas.append(f"- {titulo}: " + " → ".join(itens) + (" · ESTRITO" if c["estrito"].get(cat) else ""))
    if c["ordem"]["imagem"] and c["ordem"]["imagem"][0] == "canva_imagem" and "canva_imagem" not in c.get("desligadas", []):
        linhas.append("- Imagem/ilustração/fundo: PRIMEIRO o generate-image do CANVA (ferramenta MCP do Canva; conta Pro do "
                      "dono, não gasta as contas gratuitas do Gemini); exporte em PNG para a pasta da entrega. Só se o "
                      "Canva não servir (ex.: precisa de fundo transparente ou edição a partir de uma referência), use "
                      "`jarvis-imagem` (abaixo).")
        contas_cv = canva_contas()
        if contas_cv:
            linhas.append("- Contas do Canva conectadas: " + ", ".join(f"{c} (ferramentas mcp__{c}__…)" for c in contas_cv)
                          + ". Se uma der erro, use a outra conta antes de desistir.")
        linhas.append("- As ferramentas do Canva podem estar “adiadas” na sua lista: procure-as pela busca de ferramentas "
                      "(ex.: ToolSearch com \"canva\") antes de concluir que não tem Canva. Não tem mesmo? Diga ao dono, "
                      "em vez de trocar por HTML em silêncio.")

    linhas.append("- Layout e peças: a melhor ferramenta da lista (Canva primeiro); HTML é a ÚLTIMA opção. HTML "
                  "serve para RASCUNHO barato (discutir cores/posições antes de aprovar) e para a camada de TEXTO "
                  "VARIÁVEL por cima dos PNGs do Canva (legenda, número, nome). Peça já pronta no Canva nunca volta "
                  "a ser HTML: ajuste é na mesma peça do Canva. Editou no Canva? CONFIRME/SALVE a edição (o passo de "
                  "commit/salvar da ferramenta de edição) ANTES de exportar, e confira que o PNG exportado mudou; "
                  "exportar sem confirmar devolve a imagem antiga.")
    linhas.append(
        "- Imagem fora do Canva SEMPRE com `jarvis-imagem \"descrição em inglês, detalhada\" --saida arq.png [--formato "
        "quadrado|retrato|vertical|horizontal] [--ref img.png] [--transparente]` (segue a ordem acima, registra e avisa o "
        "dono se falhar). Mascote/personagem/ilustração = ferramenta de IA, nunca desenho feito em código "
        "(Pillow/SVG/HTML).\n"
        "- Layout, peças e thumbnail: siga a ordem de \"Texto na arte, layout e peças\". CANVA (ferramentas MCP do canva: "
        "list-brand-kits → use o kit de marca da equipe; generate-design ou create-design-from-brand-template; "
        "edit-design para texto/cores/posição; export-design em PNG e baixe com curl para a pasta da entrega; "
        "mostre com `previa`). Guarde o link de edição do Canva no .md da entrega para o dono ajustar à mão. "
        "HTML (`jarvis-youtube quadro`) quando o Canva não servir para a peça (ex.: legenda animada, quadro gerado "
        "por código) ou estiver fora.\n"
        + (f"- O dono tem {len(canva_contas())} contas do Canva conectadas ({', '.join(canva_contas())}): as ferramentas "
           "de cada uma têm o nome dela (ex.: mcp__canva-2__generate-design). Se uma der limite/cota/erro de crédito, "
           "continue a MESMA peça na próxima conta (exporte e importe o que precisar) e diga ao dono qual usou.\n"
           if len(canva_contas()) > 1 else "")
        + "- Se a ferramenta falhar: NÃO invente limite, NÃO entregue substituto improvisado. Diga ao dono o erro REAL que o "
        "comando mostrou, onde resolver (o comando mostra) e pare até ele responder. Em categoria ESTRITO isso é "
        "obrigatório; nas outras, pode usar a próxima da lista dizendo qual usou.")
    if c["notas"].strip():
        linhas.append("- Outras ferramentas e preferências do dono: " + c["notas"].strip()[:1500])
    return "\n".join(linhas)
