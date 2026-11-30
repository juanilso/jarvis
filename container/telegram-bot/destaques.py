"""⭐ Destaques dos times: a FOTO REAL do jogador que representa cada time no banner dos jogos (o camisa 10, por padrão).

Como funciona:
- Você cadastra, por time, o jogador e a foto (de preferência PNG já recortado, sem fundo: o Canva tem "remover fundo").
  É obrigatório dizer de onde veio a foto (origem/licença): o uso e a fonte são decisão sua.
- O Jarvis sugere quem veste a 10 pelo elenco da ESPN (só o NOME; a foto é sempre você que manda).
- Quando os DOIS times do jogo destaque têm foto, a IA gera só o estádio (sem pessoas) e o banner ganha uma CAPA
  (1ª imagem) com as duas fotos reais: da cintura para cima, um de cada lado (mandante à esquerda), virados um para o
  outro, e embaixo o jogo, a hora e o canal. As páginas com a lista usam o mesmo estádio, sem jogadores.
- A capa NÃO vai para o Instagram (só canal/WhatsApp/Telegram), como combinado com o dono.
  A foto não é alterada além de recorte, tamanho, espelhamento (se você ligar) e a fusão com o fundo.
- Sem foto de um dos dois: o banner sai como antes (jogadores genéricos nas cores dos times).
- A IA NUNCA gera o rosto de um jogador real.
"""
import io
import json
import os
import re
import time
import unicodedata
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


def salvar(time_nome, jogador=None, origem=None, espelhar=None, numero=None):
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


def _ligas():
    import jogos
    return {**jogos.LIGAS, **jogos.INTERNACIONAIS}


# ------------------------------------------------------------------ montagem no banner
def _recorte(r, alvo_h, espelhar):
    im = Image.open(r["foto"]).convert("RGBA")
    if espelhar:
        im = im.transpose(Image.FLIP_LEFT_RIGHT)
    if not r.get("recortada"):  # foto com fundo: funde as bordas (sem recortar a pessoa)
        from PIL import ImageDraw
        w, h = im.size
        mask = Image.new("L", (w, h), 0)
        borda = max(12, int(min(w, h) * 0.12))
        dr = ImageDraw.Draw(mask)
        for d in range(borda, -1, -1):  # retângulos de dentro para fora: borda em degradê (em cima e nos lados)
            dr.rectangle((borda - d, borda - d, w - 1 - (borda - d), h - 1), fill=int(255 * (borda - d) / borda))
        dr.rectangle((borda, borda, w - 1 - borda, h - 1), fill=255)
        im.putalpha(mask.filter(ImageFilter.GaussianBlur(borda / 3)))
    else:  # recortada: tira a sobra transparente em volta, para o tamanho valer para a pessoa
        caixa = im.getchannel("A").point(lambda v: 255 if v > 16 else 0).getbbox()
        if caixa:
            im = im.crop(caixa)
    esc = alvo_h / im.height
    return im.resize((max(1, int(im.width * esc)), alvo_h), Image.LANCZOS)


def montar(fundo, jogo, W=1080, H=1920):
    """Capa do jogo destaque: as fotos reais dos dois destaques sobre o estádio (sem pessoas), da cintura para cima,
    mandante à esquerda e visitante à direita, virados um para o outro. A parte de baixo (y > ~1110) fica livre para
    o texto do jogo (jogos_imagem.abertura). Devolve a imagem RGB ou None se faltar foto."""
    from PIL import ImageChops
    casa, fora = de(jogo.get("casa")), de(jogo.get("fora"))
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
            "watermarks. Keep the central vertical strip darker and clean. Cinematic, high detail.")
