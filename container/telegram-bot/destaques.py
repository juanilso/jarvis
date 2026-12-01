"""⭐ Destaques dos times: a FOTO REAL do jogador que representa cada time no banner dos jogos (o camisa 10, por padrão).

Como funciona:
- Você cadastra, por time, o jogador e a foto (de preferência PNG já recortado, sem fundo: o Canva tem "remover fundo").
  É obrigatório dizer de onde veio a foto (origem/licença): o uso e a fonte são decisão sua.
- O Jarvis sugere quem veste a 10 pelo elenco da ESPN (só o NOME) e ACHA fotos do jogador no Wikimedia Commons, só
  as de licença livre (CC BY, CC BY-SA, CC0, domínio público); você escolhe qual usar e o crédito (autor/licença)
  sai na capa, como a licença pede. Ou você manda a sua.
- Quando os DOIS times do jogo destaque têm foto, a IA gera só o estádio (sem pessoas) e o banner ganha uma CAPA
  (1ª imagem) com as duas fotos reais: da cintura para cima, um de cada lado (mandante à esquerda), virados um para o
  outro, e embaixo o jogo, a hora e o canal. As páginas com a lista usam o mesmo estádio, sem jogadores.
- A capa NÃO vai para o Instagram (só canal/WhatsApp/Telegram), como combinado com o dono.
  A foto não é alterada além de recorte, tamanho, espelhamento (se você ligar) e a fusão com o fundo.
- AUTOMÁTICO (padrão): ao gerar o banner, para o time sem foto o Jarvis acha o camisa 10 e uma foto dele com licença
  livre. Se não achar, entra um MODELO fictício (IA) com o uniforme do time no lugar dele (até nos dois lados).
  Se a IA falhar no modelo, o banner sai como antes.
- A IA NUNCA gera o rosto de um jogador real.
"""
import io
import json
import os
import re
import time
import unicodedata
import urllib.parse
import urllib.request

from PIL import Image, ImageFilter

UA = "Jarvis/1.78 (+https://github.com/juanilso/jarvis)"


def _dir():
    import jogos
    return os.path.join(jogos.DIR, "destaques")


def _arq():
    return os.path.join(_dir(), "destaques.json")


def slug(time_nome):
    t = unicodedata.normalize("NFKD", str(time_nome or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")[:60]


def _ler():
    try:
        with open(_arq(), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _gravar(d):
    os.makedirs(_dir(), exist_ok=True)
    tmp = _arq() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tmp, _arq())


def de(time_nome):
    """Destaque de um time (com foto que existe) ou None."""
    r = _ler().get(slug(time_nome))
    if r and r.get("foto") and os.path.isfile(r["foto"]):
        return r
    return None


def lista():
    return [{**v, "slug": k, "tem_foto": bool(v.get("foto") and os.path.isfile(v["foto"]))}
            for k, v in sorted(_ler().items(), key=lambda kv: kv[1].get("time", kv[0]))]


def salvar(time_nome, jogador=None, origem=None, espelhar=None, numero=None, credito=None):
    s = slug(time_nome)
    if not s:
        raise ValueError("diga o time")
    d = _ler()
    r = d.get(s, {"time": str(time_nome).strip()[:60]})
    if jogador is not None:
        r["jogador"] = " ".join(str(jogador).split())[:60]
    if origem is not None:
        r["origem"] = " ".join(str(origem).split())[:200]
    if espelhar is not None:
        r["espelhar"] = bool(espelhar)
    if numero is not None:
        r["numero"] = str(numero)[:3]
    if credito is not None:
        r["credito"] = str(credito)[:120]
    r["atualizado"] = time.strftime("%Y-%m-%d %H:%M")
    d[s] = r
    _gravar(d)
    return r


def salvar_foto(time_nome, dados, origem):
    """Guarda a foto (até 15 MB). Origem/licença é obrigatória."""
    if not (origem or "").strip():
        raise ValueError("diga de onde veio a foto (origem/licença), ex.: “assessoria do clube”, “agência X, licença nº…”")
    if not dados or len(dados) > 15 * 1024 * 1024:
        raise ValueError("mande uma imagem de até 15 MB")
    try:
        im = Image.open(io.BytesIO(dados))
        im.load()
    except Exception:  # noqa: BLE001
        raise ValueError("não consegui abrir a imagem") from None
    im = im.convert("RGBA")
    im.thumbnail((1600, 2000))
    s = slug(time_nome)
    os.makedirs(_dir(), exist_ok=True)
    caminho = os.path.join(_dir(), f"{s}.png")
    im.save(caminho)
    r = salvar(time_nome, origem=origem)
    d = _ler()
    d[s]["foto"] = caminho
    d[s]["recortada"] = _tem_transparencia(im)
    if not origem.startswith("Wikimedia Commons"):
        d[s].pop("credito", None)
    _gravar(d)
    return d[s]


def apagar(time_nome):
    d = _ler()
    r = d.pop(slug(time_nome), None)
    if r and r.get("foto"):
        try:
            os.remove(r["foto"])
        except OSError:
            pass
    _gravar(d)


def _tem_transparencia(im):
    a = im.getchannel("A")
    lo, _hi = a.getextrema()
    return lo < 250


# ------------------------------------------------------------------ quem veste a 10 (só o nome, pela ESPN)
def sugerir_camisa10(jogo, lado):
    """Procura no elenco (ESPN) quem usa a camisa 10 do time. Devolve o nome ou ''."""
    logo = jogo.get(f"logo_{lado}") or ""
    m = re.search(r"/(\d+)\.png", logo)
    liga = next((k for k, v in _ligas().items() if v == jogo.get("liga")), "")
    if not (m and liga):
        return ""
    url = f"https://site.api.espn.com/apis/site/v2/sports/soccer/{liga}/teams/{m.group(1)}/roster"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=20) as r:
            dados = json.loads(r.read())
    except Exception:  # noqa: BLE001
        return ""
    atletas = dados.get("athletes") or []
    if atletas and isinstance(atletas[0], dict) and "items" in atletas[0]:  # alguns elencos vêm por posição
        atletas = [a for g in atletas for a in g.get("items") or []]
    for a in atletas:
        if str(a.get("jersey") or "").strip() == "10":
            return a.get("displayName") or a.get("fullName") or ""
    return ""


# ------------------------------------------------------------------ achar a foto (Wikimedia Commons, licença livre)
COMMONS = os.environ.get("JARVIS_COMMONS_URL") or "https://commons.wikimedia.org/w/api.php"
LIVRES = ("cc by", "cc-by", "cc0", "public domain", "domínio público", "pd")


def _livre(lic):
    """CC BY, CC BY-SA, CC0 ou domínio público. Fora: NC (não comercial) e ND (sem recorte/montagem)."""
    t = str(lic or "").lower()
    return bool(t) and any(x in t for x in LIVRES) and not re.search(r"\b(nc|nd)\b", t)


def _sem_html(t):
    return " ".join(re.sub(r"<[^>]+>", " ", str(t or "")).split())[:120]


def buscar_fotos(jogador, time_nome="", limite=8):
    """Procura fotos do jogador no Wikimedia Commons e devolve só as de licença livre (CC BY, CC BY-SA, CC0, domínio
    público), com autor e licença para o crédito. Nada é baixado aqui: o dono escolhe qual usar."""
    jogador = " ".join(str(jogador or "").split())
    if not jogador:
        raise ValueError("diga o nome do jogador (use 🔎 Quem é o 10? ou escreva)")
    achadas, vistos = [], set()
    for termo in (f"{jogador} {time_nome}".strip(), jogador):
        q = urllib.parse.urlencode({"action": "query", "format": "json", "generator": "search", "gsrnamespace": 6,
                                    "gsrsearch": f"{termo} filetype:bitmap", "gsrlimit": 20, "prop": "imageinfo",
                                    "iiprop": "url|extmetadata|size", "iiurlwidth": 480})
        try:
            with urllib.request.urlopen(urllib.request.Request(f"{COMMONS}?{q}", headers={"User-Agent": UA}), timeout=25) as r:
                dados = json.loads(r.read())
        except Exception as e:  # noqa: BLE001
            raise RuntimeError(f"Wikimedia Commons não respondeu: {str(e)[:120]}") from None
        paginas = sorted((dados.get("query") or {}).get("pages", {}).values(), key=lambda p: p.get("index", 99))
        for pg in paginas:
            info = (pg.get("imageinfo") or [{}])[0]
            meta = info.get("extmetadata") or {}
            lic = _sem_html((meta.get("LicenseShortName") or {}).get("value"))
            if not _livre(lic):
                continue
            if pg.get("title") in vistos or (info.get("height") or 0) < 400:
                continue
            vistos.add(pg.get("title"))
            achadas.append({"titulo": pg.get("title", ""), "miniatura": info.get("thumburl") or "",
                            "url": info.get("url") or "", "pagina": info.get("descriptionurl") or "",
                            "autor": _sem_html((meta.get("Artist") or {}).get("value")) or "autor não informado",
                            "licenca": lic, "tamanho": f"{info.get('width')}x{info.get('height')}"})
        if len(achadas) >= limite:
            break
    return achadas[:limite]


def usar_foto_commons(time_nome, titulo, jogador=""):
    """Baixa a foto escolhida PELO DONO no Commons (só de upload.wikimedia.org) e guarda com o crédito."""
    q = urllib.parse.urlencode({"action": "query", "format": "json", "titles": titulo, "prop": "imageinfo",
                                "iiprop": "url|extmetadata", "iiurlwidth": 1400})
    with urllib.request.urlopen(urllib.request.Request(f"{COMMONS}?{q}", headers={"User-Agent": UA}), timeout=25) as r:
        pg = next(iter(json.loads(r.read()).get("query", {}).get("pages", {}).values()), {})
    info = (pg.get("imageinfo") or [{}])[0]
    meta = info.get("extmetadata") or {}
    lic = _sem_html((meta.get("LicenseShortName") or {}).get("value"))
    if not _livre(lic):
        raise ValueError("essa foto não tem licença livre para uso e recorte")
    url = info.get("thumburl") or info.get("url") or ""
    if not (url.startswith("https://upload.wikimedia.org/") or os.environ.get("JARVIS_COMMONS_URL")):
        raise ValueError("endereço da foto inesperado")
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=60) as r:
        dados = r.read(16 * 1024 * 1024)
    autor = _sem_html((meta.get("Artist") or {}).get("value")) or "autor não informado"
    origem = f"Wikimedia Commons · {autor} · {lic} · {info.get('descriptionurl', '')}"
    salvar_foto(time_nome, dados, origem)
    return salvar(time_nome, jogador=jogador or None, credito=f"Foto: {autor} / {lic}")


# ------------------------------------------------------------------ automático: acha o 10 e a foto; se não, modelo
def _norm(t):
    return unicodedata.normalize("NFKD", str(t or "")).encode("ascii", "ignore").decode().lower()


def auto(jogo, lado):
    """Ao gerar o banner: acha quem é o camisa 10 (ESPN) e uma foto dele com licença livre (Commons). Só aceita foto
    cujo arquivo tenha o sobrenome do jogador (evita pegar outra pessoa). Tenta no máximo 1 vez a cada 7 dias por time.
    Devolve o destaque salvo ou None."""
    time_nome = jogo.get(lado)
    if not time_nome:
        return None
    s = slug(time_nome)
    d = _ler()
    r = d.get(s) or {}
    if r.get("auto_tentado") and time.time() - r["auto_tentado"] < 7 * 86400:
        return None
    jogador = r.get("jogador") or sugerir_camisa10(jogo, lado)
    try:
        if jogador:
            sobrenome = _norm(jogador).split()[-1]
            for f in buscar_fotos(jogador, time_nome, limite=10):
                if sobrenome in _norm(f["titulo"]):
                    usar_foto_commons(time_nome, f["titulo"], jogador)
                    salvar(time_nome, espelhar=False)
                    return de(time_nome)
    except Exception as e:  # noqa: BLE001
        print("destaque automático", time_nome, str(e)[:160], flush=True)
    d = _ler()
    d.setdefault(s, {"time": str(time_nome)[:60]})
    d[s]["auto_tentado"] = time.time()
    if jogador and not d[s].get("jogador"):
        d[s]["jogador"] = jogador
    _gravar(d)
    return None


def modelo(jogo, lado, pasta, dia):
    """Sem foto do jogador: um MODELO fictício (gerado pela IA) com o uniforme do time, de perfil, virado para o
    adversário. Fica só no banner do dia (não vira destaque). Devolve um registro como o de().
    O modelo não é ninguém real e não imita o rosto de jogador nenhum."""
    os.makedirs(pasta, exist_ok=True)
    cam = os.path.join(pasta, f"{dia.isoformat()}-modelo-{slug(jogo.get(lado))}.png")
    if not os.path.exists(cam):
        import ferramentas
        import jogos_arte
        olhar = "to the RIGHT" if lado == "casa" else "to the LEFT"
        prompt = ("Photorealistic sports portrait of a FICTIONAL soccer player (a generic athlete, not any real person, "
                  f"face in profile and partly in shadow), from the waist up, body and face turned {olhar}, intense "
                  f"matchday look, arms crossed or relaxed. He wears {jogos_arte.camisa(jogo, lado)}. The jersey has NO "
                  "crest, NO sponsor, NO brand logo, NO number, NO name. Plain dark studio background, rim light. "
                  "No text, no letters, no watermark.")
        png, _de, _t = ferramentas.imagem(prompt, "vertical", transparente=True)
        im = Image.open(io.BytesIO(png)).convert("RGBA")
        im.thumbnail((1600, 2000))
        im.save(cam)
    im = Image.open(cam)
    return {"time": jogo.get(lado), "foto": cam, "recortada": _tem_transparencia(im.convert("RGBA")),
            "espelhar": False, "credito": "Ilustração (IA)", "modelo": True}


def preparar(jogo, dia, pasta):
    """Os dois lados da capa: foto real cadastrada → (automático) foto achada → modelo fictício.
    Devolve (casa, fora), ou None se a capa não der (desligado, ou o modelo falhou: aí sai o banner de sempre)."""
    import jogos
    cfg = jogos.config()
    lados = {}
    for lado in ("casa", "fora"):
        r = de(jogo.get(lado))
        if not r and cfg.get("destaques_auto", True):
            r = auto(jogo, lado)
        lados[lado] = r
    if not (lados["casa"] or lados["fora"]) and not cfg.get("destaques_auto", True):
        return None
    for lado in ("casa", "fora"):
        if not lados[lado]:
            try:
                lados[lado] = modelo(jogo, lado, pasta, dia)
            except Exception as e:  # noqa: BLE001
                print("modelo do destaque:", str(e)[:160], flush=True)
                return None
    return lados["casa"], lados["fora"]


def _ligas():
    import jogos
    return {**jogos.LIGAS, **jogos.INTERNACIONAIS}


# ------------------------------------------------------------------ montagem no banner
def _recorte(r, alvo_h, espelhar):
    im = Image.open(r["foto"]).convert("RGBA")
    if espelhar:
        im = im.transpose(Image.FLIP_LEFT_RIGHT)
    if not r.get("recortada"):  # foto com fundo: vinheta oval (a pessoa fica, o fundo da foto some no estádio)
        from PIL import ImageDraw
        w, h = im.size
        mask = Image.new("L", (w, h), 0)
        ImageDraw.Draw(mask).ellipse((int(w * 0.1), int(h * 0.09), int(w * 0.9), int(h * 1.4)), fill=255)
        im.putalpha(mask.filter(ImageFilter.GaussianBlur(max(w, h) * 0.06)))
    else:  # recortada: tira a sobra transparente em volta, para o tamanho valer para a pessoa
        caixa = im.getchannel("A").point(lambda v: 255 if v > 16 else 0).getbbox()
        if caixa:
            im = im.crop(caixa)
        alvo_h = int(alvo_h * 0.84)  # recortada é só a pessoa; a foto com fundo tem margem: assim ficam do mesmo tamanho
    esc = alvo_h / im.height
    return im.resize((max(1, int(im.width * esc)), alvo_h), Image.LANCZOS)


def montar(fundo, jogo, W=1080, H=1920, lados=None):
    """Capa do jogo destaque: as fotos reais dos dois destaques sobre o estádio (sem pessoas), da cintura para cima,
    mandante à esquerda e visitante à direita, virados um para o outro. A parte de baixo (y > ~1110) fica livre para
    o texto do jogo (jogos_imagem.abertura). Devolve a imagem RGB ou None se faltar foto."""
    from PIL import ImageChops
    casa, fora = lados or (de(jogo.get("casa")), de(jogo.get("fora")))
    if not (casa and fora):
        return None
    img = fundo.convert("RGBA").copy()
    alvo_h, base_y, larg_max = int(H * 0.55), int(H * 0.64), int(W * 0.58)
    for r, lado in ((casa, "casa"), (fora, "fora")):
        # "espelhar" vira a foto quando ela chega olhando para o lado de fora (o certo é olhar para o adversário)
        p = _recorte(r, alvo_h, bool(r.get("espelhar")))
        if p.width > larg_max:
            p = p.resize((larg_max, max(1, int(p.height * larg_max / p.width))), Image.LANCZOS)
        x = -int(W * 0.02) if lado == "casa" else W - p.width + int(W * 0.02)
        y = base_y - p.height
        g = Image.new("L", p.size, 255)  # a cintura some no fundo (degradê embaixo)
        faixa = int(p.height * 0.22)
        for yy in range(faixa):
            g.paste(int(255 * yy / faixa), (0, p.height - 1 - yy, p.width, p.height - yy))
        p.putalpha(ImageChops.multiply(p.getchannel("A"), g))
        sombra = Image.new("RGBA", p.size, (0, 0, 0, 0))
        sombra.putalpha(p.getchannel("A").point(lambda v: int(v * 0.55)).filter(ImageFilter.GaussianBlur(18)))
        img.alpha_composite(sombra, (x + (12 if lado == "casa" else -12), y + 14))
        img.alpha_composite(p, (x, y))
    return img.convert("RGB")


def pedido_estadio(jogo):
    """Fundo sem nenhuma pessoa (as pessoas são as fotos reais)."""
    import jogos_arte
    c1 = jogos_arte.nome_cor(jogo.get("cor_casa") or "") or "the home team color"
    c2 = jogos_arte.nome_cor(jogo.get("cor_fora") or "") or "the away team color"
    return ("Vertical 9:16 dramatic matchday poster background, photorealistic sports photography. A packed soccer "
            "stadium at night seen from pitch level, bright floodlights, light beams and haze, green pitch, crowd "
            f"bokeh. Left side lit with {c1} light, right side lit with {c2} light. NO players, NO people in the "
            "foreground, empty space on the left and right thirds for overlays. Absolutely NO text, letters, logos or "
            "watermarks. Keep the central vertical strip darker and clean. Cinematic, high detail." + jogos_arte.prompt_extra())
