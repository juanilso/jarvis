"""📌 Informações OFICIAIS do dono: valem mais que tudo (base, procedimentos, lições, memória, histórico e as
mensagens prontas do sistema).

Problema que isto resolve: você instruía “agora é o app XCloud, do Iron Play” ou “o link de pagamento é outro”, a
Juliana confirmava, mas continuava mandando o antigo — porque o “baixe o UniTV Brasil” estava em mensagens prontas que
o sistema envia sozinho, e a base/lições/memória ainda tinham o link antigo.

- Você define aqui (painel → 💬 Conversas → 🎬 Materiais → 📌 Informações oficiais) ou simplesmente instrui a Juliana /
  o Paulo (“agora o app é o XCloud do desenvolvedor Iron Play”, “o link de pagamento é https://…”): a IA reconhece e
  atualiza sozinha, e te confirma.
- Vai no topo de toda resposta da Juliana e do Paulo como verdade.
- Na SAÍDA, toda mensagem ao cliente é corrigida: o app antigo vira o oficial e link de pagamento diferente do oficial
  vira o oficial — inclusive nas mensagens prontas.
- “🔎 Procurar o que está desatualizado” mostra onde o antigo ainda aparece (base, procedimentos, lições, guia).
"""
import json
import os
import re
import threading

import jarvis_core as core

ARQ = os.path.join(core.CONFIG_DIR, "atendimento", "oficiais.json")
_trava = threading.RLock()
PADRAO = {"app": "XCloud", "desenvolvedor": "Iron Play", "app_extra": "", "app_antigo": "UniTV Brasil, UniTV",
          "link_pagamento": "https://pg1.valor123.lat", "links_antigos": "", "links_permitidos": "",
          "link_estorno": "https://bc.valor123.lat", "outras": ""}  # dono, 18/12/2026


NAO_E_PAGAMENTO = re.compile(r"play\.google|apps\.apple|youtu|wa\.me|whatsapp|drive\.google|instagram|facebook|t\.me/|"
                             r"\.apk(\b|$)|mediafire|aptoide|uptodown|apkpure|downloader|tiktok", re.I)


def link_valido(u):
    """Link de PAGAMENTO de verdade (não loja de app, vídeo, WhatsApp, download de APK…)."""
    u = str(u or "").strip()
    return bool(re.match(r"https?://[^\s/]+\.[^\s/]+", u)) and not NAO_E_PAGAMENTO.search(u)


def ler():
    try:
        d = json.load(open(ARQ, encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    r = {k: str(d.get(k, v) or "") for k, v in PADRAO.items()}
    if r["link_pagamento"] and not link_valido(r["link_pagamento"]):
        # 🩹 o link de pagamento virou o da Play Store (a instrução “o link do app é…” era lida como link de
        # pagamento): volta para o último link de pagamento válido
        bom = next((x for x in reversed(re.split(r"[,\s]+", r["links_antigos"])) if link_valido(x)), "") or PADRAO["link_pagamento"]
        print(f"oficiais: link de pagamento inválido ({r['link_pagamento'][:60]}) → {bom}", flush=True)
        r["link_pagamento"] = bom
        try:
            with _trava:
                d["link_pagamento"] = bom
                tmp = ARQ + ".tmp"
                json.dump(d, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
                os.replace(tmp, ARQ)
        except OSError:
            pass
    return r


def salvar(novo):
    with _trava:
        d = ler()
        for k in PADRAO:
            if k in novo and novo[k] is not None:
                d[k] = re.sub(r"[ \t]+", " ", str(novo[k])).strip()[:2000]
        if d["link_pagamento"] and not d["link_pagamento"].startswith("http"):
            d["link_pagamento"] = "https://" + d["link_pagamento"]
        if d["link_pagamento"] and not link_valido(d["link_pagamento"]):
            raise ValueError("esse link não é de pagamento (loja de app, vídeo, WhatsApp ou download): não troquei o "
                             "link de pagamento")
        os.makedirs(os.path.dirname(ARQ), exist_ok=True)
        tmp = ARQ + ".tmp"
        json.dump(d, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        os.replace(tmp, ARQ)
    return d


def app_texto(d=None):
    d = d or ler()
    if not d["app"]:
        return ""
    return f"*{d['app']}*" + (f" (do desenvolvedor *{d['desenvolvedor']}*)" if d["desenvolvedor"] else "")


def bloco():
    """Topo das regras da Juliana e do Paulo."""
    d = ler()
    itens = []
    if d["app"]:
        itens.append(f"- APLICATIVO a indicar ao cliente: {app_texto(d).replace('*', '')}"
                     + (f". {d['app_extra']}" if d["app_extra"] else "")
                     + (f". NÃO indique mais: {d['app_antigo']}." if d["app_antigo"] else "."))
        itens.append("- SÓ ANDROID: o aplicativo funciona só em celular ou tablet Android, TV com Android (Google TV) e TV Box. NÃO existe para iPhone, iPad, iOS nem App Store: nunca diga "
                     "que tem, nem mande procurar lá.")
        try:
            import app_certo
            bons = [a["nome"] for a in app_certo.aceitos()]
        except Exception:  # noqa: BLE001
            bons = []
        if bons:
            itens.append(f"- APPS QUE TAMBÉM FUNCIONAM (quem já usa um destes e está assistindo: renove e ative NELE, não diga que está em manutenção): {', '.join(bons)}. "
                         f"Cliente novo, sem app: indique o {d['app']}.")
        itens.append(f"- O APP DO CLIENTE NÃO FUNCIONA PARA ELE (qualquer app que não seja o {d['app']}, mesmo um da lista acima): não tente consertar e não insista nele. "
                     f"Mande baixar o {d['app']} e mandar o login que aparece nele; os dias passam para lá sem cobrar. Escreva [[TROCAR_APP]] numa linha sozinha que o sistema cuida.")
    if d["link_pagamento"]:
        itens.append(f"- LINK DE PAGAMENTO (para qualquer plano e quantidade de telas): {d['link_pagamento']} — sempre "
                     "que o cliente pedir para pagar/renovar ou pedir o link, mande ESTE link, sem demora. Nunca mande outro link de pagamento.")
    if d["link_estorno"]:
        itens.append(f"- LINK DE ESTORNO ({d['link_estorno']}): quem manda é o SISTEMA, quando o cliente insiste no estorno depois de a "
                     "gente tentar resolver. Não mande por conta própria e nunca o use como link de pagamento.")
    if d["outras"]:
        itens.append("- " + d["outras"].replace("\n", "\n- "))
    if not itens:
        return ""
    return ("📌 INFORMAÇÕES OFICIAIS DO DONO (valem MAIS que a base, os procedimentos, as lições, a memória e o histórico; "
            "se qualquer outra coisa disser diferente, está DESATUALIZADA — siga estas):\n" + "\n".join(itens) + "\n\n")


_NEGA_APP = re.compile(r"n[aã]o (est[aá]|funciona|tem|é|e|serve|use|baixe|instale)\b|n[aã]o [^.!?\n]{0,20}\bmais\b|antig|"
                      r"descontinu|desativ|parou|substitu|no lugar d|em vez d|ao inv[eé]s|troc|desinstal|velh|"
                      r"deix\w* de usar|suspens|fora do ar|manuten|sem suporte|n[aã]o suportad", re.I)
_URL = re.compile(r"https?://[^\s)>\]*_\"']+", re.I)
_PAG = re.compile(r"pag|pix|assin|plano|renov|link de pag|valor|cobran|checkout|compra", re.I)
_HOST_PAG = re.compile(r"^pg\d*\.|pay|pag|checkout|cobran|fatura", re.I)
_NUNCA = re.compile(r"youtu|wa\.me|whatsapp|play\.google|apps\.apple|drive\.google|instagram|facebook|t\.me/", re.I)


def corrigir(texto):
    """Mensagem ao cliente: troca o app antigo pelo oficial e link de pagamento errado pelo oficial."""
    if not texto:
        return texto
    d = ler()
    t = texto
    try:
        import aparelho
        t = aparelho.conserta(t)  # 📱 “tem para iPhone” nunca sai: o app é só para Android
        if t != texto:
            print(f"oficiais: 📱 tirei a promessa de app fora do Android: {texto[:120]!r}", flush=True)
    except Exception as x:  # noqa: BLE001
        print("oficiais: aparelho:", type(x).__name__, flush=True)
    if d["app"]:
        velhos = sorted([x.strip() for x in d["app_antigo"].split(",") if x.strip() and x.strip().lower() != d["app"].lower()],
                        key=len, reverse=True)
        out = []
        for frase in re.split(r"(?<=[.!?\n])", t):
            # Só troca o app antigo quando a frase o INDICA. “O UniTV não está mais disponível, instale o XCloud” fica
            # como está (frase que fala mal do antigo, ou que já cita o oficial).
            if d["app"].lower() not in frase.lower() and not _NEGA_APP.search(frase):
                for velho in velhos:
                    frase = re.sub(r"\*?" + r"\s*".join(map(re.escape, velho.split())) + r"\*?", app_texto(d), frase, flags=re.I)
            out.append(frase)
        t = "".join(out)
        t = re.sub(r"(\(do desenvolvedor \*[^*]+\*\))(\s*\(do desenvolvedor \*[^*]+\*\))+", r"\1", t)
        for nome in (d["app"], d["desenvolvedor"]):  # grafia oficial (ex.: “XCloud” → “Xcloud”, se for assim que você escreveu)
            if nome:
                t = re.sub(r"(?<![\w/.])" + re.escape(nome) + r"(?![\w/])", nome, t, flags=re.I)
    if d["link_pagamento"]:
        oficial = d["link_pagamento"].rstrip("/")
        antigos = [x.strip().rstrip("/") for x in re.split(r"[,\s]+", d["links_antigos"]) if x.strip()]

        dom_of = ".".join((oficial.split("//", 1)[-1].split("/")[0]).split(".")[-2:]).lower()
        permitidos = [x.strip().rstrip("/") for x in re.split(r"[,\s]+", (d.get("links_permitidos") or "") + " " + (d.get("link_estorno") or "")) if x.strip()]

        def _troca(m):
            u = m.group(0)
            base = u.rstrip("/.,;")
            if base.rstrip("/") == oficial or base.startswith(oficial):
                return u
            host_u = base.split("//", 1)[-1].split("/")[0].lower()
            if host_u == dom_of or host_u.endswith("." + dom_of) or any(base.startswith(p) for p in permitidos):
                return u  # outro link SEU no mesmo domínio (ex.: estorno bc.valor123.lat) ou permitido: nunca troca
            if any(base.startswith(a) for a in antigos):
                return d["link_pagamento"]
            if _NUNCA.search(base):
                return u
            ini = max([0, m.start() - 45, t.rfind("\n", 0, m.start()) + 1] +
                      [x.end() for x in _URL.finditer(t, 0, m.start())])  # só o trecho logo antes, depois do link anterior
            antes = t[ini:m.start()]
            if re.search(r"estorn|reembols|devolu|cancel|suporte|contesta", antes, re.I):
                return u
            host = base.split("//", 1)[-1].split("/")[0]
            return d["link_pagamento"] if _PAG.search(antes) or _HOST_PAG.search(host) else u
        t = _URL.sub(_troca, t)
    return t


EXTRAIR = """O dono de um serviço de IPTV escreveu uma instrução para a atendente. Se ela muda alguma INFORMAÇÃO OFICIAL,
extraia. Responda SÓ JSON: {"app": "", "desenvolvedor": "", "app_antigo": "", "link_pagamento": "", "outras": ""}
- app: o aplicativo que agora deve ser indicado ao cliente (só o nome); desenvolvedor: quem publica o app na loja.
- app_antigo: o app que NÃO deve mais ser indicado, se ele citar.
- link_pagamento: o link de pagamento novo, se houver (copie exato).
- outras: outro fato fixo e geral que valha para todos os clientes (ex.: “o app só funciona em Android”), em uma frase.
Deixe "" o que não estiver na instrução. Instrução: """


_VOLTOU = re.compile(r"\bvolt(?:ou|aram|a)\b|\bfuncionando\b|\bfunciona\b|\bnormaliz|sa[ií](?:u|ram) d[ae] manuten|terminou a manuten|finalizei|pode (?:voltar a )?(?:renovar|ativar)|\bt[aá] ok\b|\bliberad", re.I)
_CAIU = re.compile(r"em manuten|n[aã]o (?:est[aá] |t[aá] )?(?:funciona|abre|abrindo|pega)|(?:t[aá]|est[aá]|segue|continua|ficou) (?:ruim|fora|parad|com problema)|\bparou\b|\bcaiu\b|n[aã]o (?:renov|ativ)|par[ae] de (?:renovar|ativar)", re.I)


def _mudar_status(texto):
    """“o Playsim entrou em manutenção” · “FutPlay e MegaTV voltaram” → muda o app em 🧠 Cérebro → 📱 Aplicativos. (Sem isto, “o app agora é o
    Playsim, voltou” trocava o app OFICIAL.) Só com o nome escrito e uma direção clara; na dúvida, não mexe."""
    try:
        import app_certo
        import cerebro_atend
        if re.search(r"\b(?:oficial|padr[aã]o|principal|indi[cq]\w+)\b|\?", texto, re.I) or len(texto) > 400:
            return []
        mudou = []
        for frase in re.split(r"[.!\n;]+|,? mas ", texto):
            caiu, voltou = _CAIU.search(frase), _VOLTOU.search(frase)
            if bool(caiu) == bool(voltou and not caiu):
                continue
            t = app_certo._sa(frase)
            for a in app_certo.lista():
                if a["status"] == "oficial" or not re.search(a["rx"], t):
                    continue
                if a["fraco"] and not re.search(r"(?:app|aplicativo|o)\s+(?:\W)*" + a["rx"], t):
                    continue
                novo = "nao_indicar" if caiu else "aceito"
                if a["status"] != novo:
                    cerebro_atend.app_salvar({"id": a["id"], "status": novo})
                    mudou.append(f"{a['nome']}: " + ("em manutenção (não renovo mais nele)" if caiu else "voltou a funcionar (renovo normalmente)"))
        return mudou
    except Exception as x:  # noqa: BLE001
        print("oficiais: status do app:", type(x).__name__, str(x)[:100], flush=True)
        return []


def aprender(texto, chamar_modelo):
    """Sua instrução (painel/WhatsApp) muda o app, o link ou um fato fixo? Atualiza e devolve o que mudou."""
    texto = str(texto or "")
    mudou_app = _mudar_status(texto)
    if mudou_app:
        return mudou_app
    if not re.search(r"app|aplicativo|link|pagamento|desenvolvedor|https?://|instal|baixar|baixe", texto, re.I):
        return []
    try:
        r = chamar_modelo("Você extrai informações oficiais de instruções e responde só JSON.",
                          [{"role": "user", "content": EXTRAIR + texto[:1500]}], max_tokens=300, tempo=60, perfil="rapido")
        j = json.loads(re.search(r"\{.*\}", r, re.S).group(0))
    except Exception as x:  # noqa: BLE001
        print("oficiais: aprender:", type(x).__name__, str(x)[:100], flush=True)
        j = {}
    m = next((u for u in re.findall(r"https?://\S+", texto) if link_valido(u.rstrip(".,;)"))), None)
    if m and not j.get("link_pagamento") and re.search(r"\b(pagamento|pagar|pague|pix|cobran)", texto, re.I):
        j["link_pagamento"] = m.rstrip(".,;)")
    if j.get("link_pagamento") and not link_valido(j["link_pagamento"]):
        j["link_pagamento"] = ""  # link da Play Store / APK / vídeo NUNCA vira link de pagamento
    atual = ler()
    novo, mudou = {}, []
    for k in ("app", "desenvolvedor", "link_pagamento"):
        v = str(j.get(k) or "").strip()
        if v and v != atual[k]:
            novo[k] = v
            mudou.append(f"{ {'app': 'app', 'desenvolvedor': 'desenvolvedor', 'link_pagamento': 'link de pagamento'}[k] }: {v}")
    if novo.get("app") and atual["app"] and atual["app"].lower() not in atual["app_antigo"].lower():
        novo["app_antigo"] = ", ".join(x for x in [atual["app_antigo"], atual["app"]] if x)
    if str(j.get("app_antigo") or "").strip() and j["app_antigo"].lower() not in (novo.get("app_antigo") or atual["app_antigo"]).lower():
        novo["app_antigo"] = ", ".join(x for x in [novo.get("app_antigo") or atual["app_antigo"], j["app_antigo"].strip()] if x)
    if novo.get("link_pagamento") and atual["link_pagamento"] and atual["link_pagamento"] not in atual["links_antigos"]:
        novo["links_antigos"] = " ".join(x for x in [atual["links_antigos"], atual["link_pagamento"]] if x)
    o = str(j.get("outras") or "").strip()
    if o and o.lower() not in atual["outras"].lower():
        novo["outras"] = (atual["outras"] + "\n" + o).strip()
        mudou.append(f"fato fixo: {o}")
    if novo:
        salvar(novo)
    return mudou


def desatualizados(textos):
    """Onde o app antigo ou um link de pagamento diferente ainda aparece. textos = {origem: texto}."""
    d = ler()
    velhos = [x.strip() for x in d["app_antigo"].split(",") if x.strip() and x.strip().lower() != d["app"].lower()]
    achados = []
    for origem, txt in textos.items():
        for n, ln in enumerate(str(txt or "").splitlines(), 1):
            motivo = ""
            if d["app"] and any(v.lower() in ln.lower() for v in velhos):
                motivo = "app antigo"
            elif d["link_pagamento"]:
                for u in _URL.findall(ln):
                    if not u.rstrip("/.,;").startswith(d["link_pagamento"].rstrip("/")) and not _NUNCA.search(u) and (_PAG.search(ln) or _PAG.search(u)):
                        motivo = "link de pagamento diferente"
            if motivo:
                achados.append({"onde": origem, "linha": n, "texto": ln.strip()[:300], "motivo": motivo})
    return achados
