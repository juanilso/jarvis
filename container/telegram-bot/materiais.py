"""🎬 Materiais da Juliana: imagens, vídeos e PDFs que ela manda ao cliente (tutoriais, qual app usar, como configurar…).

Você sobe pelo painel (💬 Conversas → 🎬 Materiais) ou manda no Telegram do Jarvis com a legenda
“material: título | quando usar”. Cada material tem: título, QUANDO USAR (o que o cliente pergunta/precisa) e uma
legenda opcional que vai junto no WhatsApp.

A Juliana recebe a lista (só título + quando usar, nunca o arquivo) e escreve [[MATERIAL:id]] na resposta quando um
material ajuda; o sistema manda o arquivo logo depois do texto. Vídeo vira MP4 que o WhatsApp aceita (até 15 MB):
o que vier maior ou em outro formato é convertido no servidor antes de ficar disponível.
"""
import json
import os
import re
import shutil
import subprocess
import threading
import time
import uuid

import jarvis_core as core
import linhas

MAX_ENVIO_BYTES = 500 * 1024 * 1024
MAX_WHATS = 15 * 1024 * 1024
POR_RESPOSTA = 2
EXT_IMG = (".jpg", ".jpeg", ".png", ".webp", ".gif", ".heic")
EXT_VID = (".mp4", ".mov", ".m4v", ".webm", ".mkv", ".avi", ".3gp")
EXT_DOC = (".pdf",)
_trava = threading.Lock()


class Erro(ValueError):
    pass


def _dir(linha=1):
    try:  # a auditoria usa os materiais do número 1; os números 4 e 5 também, até ganharem materiais próprios
        linha = int(linha)
        if linha == getattr(linhas, "AUDITOR", 3):
            linha = 1
        elif linha in getattr(linhas, "HERDAM", ()) and not os.path.exists(
                os.path.join(core.CONFIG_DIR, f"atendimento-{linha}", "materiais", "indice.json")):
            linha = 1
    except (TypeError, ValueError):
        linha = 1
    return os.path.join(linhas.modulos(linha)[0].DIR, "materiais")


def _idx(linha):
    return os.path.join(_dir(linha), "indice.json")


def _ler(linha=1):
    try:
        return json.load(open(_idx(linha), encoding="utf-8"))
    except (OSError, ValueError):
        return []


def _salvar(linha, itens):
    os.makedirs(_dir(linha), exist_ok=True)
    tmp = _idx(linha) + ".tmp"
    json.dump(itens, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    os.replace(tmp, _idx(linha))


def tipo_de(nome):
    ext = os.path.splitext(str(nome or "").lower())[1]
    return "imagem" if ext in EXT_IMG else "video" if ext in EXT_VID else "pdf" if ext in EXT_DOC else ""


def _novo_id(itens):
    usados = {i["id"] for i in itens}
    n = len(itens) + 1
    while f"m{n}" in usados:
        n += 1
    return f"m{n}"


def lista(linha=1):
    return _ler(linha)


def caminho(linha, item):
    c = os.path.realpath(os.path.join(_dir(linha), item.get("arquivo") or ""))
    return c if c.startswith(os.path.realpath(_dir(linha)) + os.sep) and os.path.isfile(c) else ""


def _limpar_texto(t, n):
    return re.sub(r"\s+", " ", str(t or "")).strip()[:n]


def adicionar(linha, nome_original, leitor, tamanho, titulo, quando="", legenda=""):
    """Grava o arquivo em partes (sem carregar na memória) e cadastra. Vídeo é preparado para o WhatsApp em segundo plano."""
    tipo = tipo_de(nome_original)
    if not tipo:
        raise Erro("formato não aceito: mande imagem (jpg, png, webp), vídeo (mp4, mov, webm…) ou PDF")
    titulo = _limpar_texto(titulo, 80)
    if not titulo:
        raise Erro("dê um título (ex.: “Como instalar o UniTV na TV Box”)")
    if tamanho <= 0:
        raise Erro("arquivo vazio")
    if tamanho > MAX_ENVIO_BYTES:
        raise Erro("arquivo grande demais (máx. 500 MB)")
    os.makedirs(_dir(linha), exist_ok=True)
    ext = os.path.splitext(nome_original.lower())[1]
    arq = uuid.uuid4().hex[:12] + ext
    destino = os.path.join(_dir(linha), arq)
    falta = tamanho
    with open(destino, "wb") as f:
        while falta > 0:
            bloco = leitor(min(1 << 20, falta))
            if not bloco:
                break
            f.write(bloco)
            falta -= len(bloco)
    if falta:
        os.unlink(destino)
        raise Erro("envio interrompido")
    return _cadastrar(linha, destino, tipo, titulo, quando, legenda, nome_original)


def adicionar_arquivo(linha, origem, titulo, quando="", legenda=""):
    """Para o Telegram: copia um arquivo já baixado."""
    tipo = tipo_de(origem)
    if not tipo:
        raise Erro("formato não aceito (imagem, vídeo ou PDF)")
    titulo = _limpar_texto(titulo, 80)
    if not titulo:
        raise Erro("dê um título")
    os.makedirs(_dir(linha), exist_ok=True)
    destino = os.path.join(_dir(linha), uuid.uuid4().hex[:12] + os.path.splitext(origem.lower())[1])
    shutil.copyfile(origem, destino)
    return _cadastrar(linha, destino, tipo, titulo, quando, legenda, os.path.basename(origem))


def _cadastrar(linha, destino, tipo, titulo, quando, legenda, nome_original):
    with _trava:
        itens = _ler(linha)
        item = {"id": _novo_id(itens), "tipo": tipo, "arquivo": os.path.basename(destino), "titulo": titulo,
                "quando": _limpar_texto(quando, 400) or titulo, "legenda": str(legenda or "").strip()[:900],
                "nome": os.path.basename(nome_original)[:80], "t": time.time(), "envios": 0,
                "tamanho": os.path.getsize(destino), "status": "pronto"}
        if tipo == "video" and _precisa_converter(destino):
            item["status"] = "convertendo"
        if tipo == "imagem" and os.path.splitext(destino)[1] in (".heic", ".gif", ".webp"):
            item["status"] = "convertendo"
        itens.append(item)
        _salvar(linha, itens)
    if item["status"] == "convertendo":
        threading.Thread(target=_converter, args=(linha, item["id"]), daemon=True, name="material-converter").start()
    return item


def _sonda(caminho_v):
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type,codec_name",
                            "-of", "json", caminho_v], capture_output=True, text=True, timeout=60)
        j = json.loads(r.stdout or "{}")
        return float(j.get("format", {}).get("duration") or 0), {s.get("codec_type"): s.get("codec_name") for s in j.get("streams", [])}
    except Exception:  # noqa: BLE001
        return 0.0, {}


def _precisa_converter(c):
    if not c.lower().endswith(".mp4") or os.path.getsize(c) > MAX_WHATS:
        return True
    _, cod = _sonda(c)
    return cod.get("video") != "h264" or cod.get("audio") not in (None, "aac")


def _converter(linha, mid):
    """Vídeo → MP4 H.264 até 720p (cabe nos 15 MB do WhatsApp; se não couber, baixa a taxa). HEIC/GIF/WEBP → JPG."""
    with _trava:
        item = next((i for i in _ler(linha) if i["id"] == mid), None)
    if not item:
        return
    origem = caminho(linha, item)
    base = os.path.splitext(origem)[0]
    erro, novo = "", ""
    try:
        if item["tipo"] == "imagem":
            from PIL import Image
            novo = base + ".jpg"
            Image.open(origem).convert("RGB").save(novo, "JPEG", quality=88)
        else:
            dur, cod = _sonda(origem)
            novo = base + ".wa.mp4"
            filtro = "scale='min(1280,iw)':'min(720,ih)':force_original_aspect_ratio=decrease,scale=trunc(iw/2)*2:trunc(ih/2)*2"
            audio = ["-c:a", "aac", "-b:a", "96k", "-ac", "2"] if cod.get("audio") else ["-an"]
            cmd = ["ffmpeg", "-y", "-v", "error", "-i", origem, "-vf", filtro, "-c:v", "libx264", "-preset", "veryfast",
                   "-pix_fmt", "yuv420p", "-movflags", "+faststart"]
            subprocess.run(cmd + ["-crf", "28"] + audio + [novo], check=True, capture_output=True, timeout=3600)
            if os.path.getsize(novo) > MAX_WHATS and dur > 0:  # não coube: taxa calculada para ~14 MB
                kbps = max(150, int(14 * 8 * 1024 / dur) - 100)
                subprocess.run(cmd + ["-b:v", f"{kbps}k", "-maxrate", f"{kbps}k", "-bufsize", f"{2 * kbps}k"] + audio + [novo],
                               check=True, capture_output=True, timeout=3600)
            if os.path.getsize(novo) > MAX_WHATS:
                erro = "vídeo longo demais para o WhatsApp (passa de 15 MB mesmo comprimido): corte em partes menores"
    except Exception as x:  # noqa: BLE001
        erro = f"não consegui converter ({type(x).__name__})"
        print("materiais: conversão:", x, flush=True)
    with _trava:
        itens = _ler(linha)
        for i in itens:
            if i["id"] == mid:
                if erro:
                    i["status"], i["erro"] = "erro", erro
                    if novo and os.path.exists(novo):
                        os.unlink(novo)
                else:
                    if os.path.realpath(novo) != os.path.realpath(origem):
                        os.unlink(origem)
                    i["arquivo"], i["status"], i["tamanho"] = os.path.basename(novo), "pronto", os.path.getsize(novo)
                    i.pop("erro", None)
        _salvar(linha, itens)


def editar(linha, mid, titulo=None, quando=None, legenda=None, ativo=None):
    with _trava:
        itens = _ler(linha)
        item = next((i for i in itens if i["id"] == mid), None)
        if not item:
            raise Erro("material não encontrado")
        if titulo is not None:
            item["titulo"] = _limpar_texto(titulo, 80) or item["titulo"]
        if quando is not None:
            item["quando"] = _limpar_texto(quando, 400) or item["titulo"]
        if legenda is not None:
            item["legenda"] = str(legenda).strip()[:900]
        if ativo is not None:
            item["pausado"] = not ativo
        _salvar(linha, itens)
        return item


def apagar(linha, mid):
    with _trava:
        itens = _ler(linha)
        item = next((i for i in itens if i["id"] == mid), None)
        if not item:
            raise Erro("material não encontrado")
        c = caminho(linha, item)
        if c:
            os.unlink(c)
        _salvar(linha, [i for i in itens if i["id"] != mid])


def disponiveis(linha=1):
    return [i for i in _ler(linha) if i.get("status") == "pronto" and not i.get("pausado")]


def bloco_prompt(linha=1, ja_enviados=()):
    """O que a Juliana vê: a lista (id, tipo, título, quando usar). Nunca o arquivo."""
    itens = disponiveis(linha)
    if not itens:
        return ""
    nome_t = {"imagem": "foto", "video": "vídeo", "pdf": "PDF"}
    linhas_t = [f"- {i['id']} ({nome_t.get(i['tipo'], i['tipo'])}) “{i['titulo']}”: usar quando {i['quando']}"
                + (" [JÁ ENVIADO a este cliente; só reenvie se ele pedir de novo]" if i["id"] in ja_enviados else "")
                for i in itens[:60]]
    return ("\n\nMATERIAIS PARA ENVIAR AO CLIENTE (fotos, vídeos e PDFs que o dono preparou: tutoriais, qual app usar, "
            "como configurar…). Quando um deles responde a dúvida do cliente, escreva [[MATERIAL:id]] na resposta "
            f"(no máximo {POR_RESPOSTA}) e diga numa frase curta o que está mandando (ex.: “te mandei o vídeo de como "
            "configurar 👇”); o arquivo sai logo depois do seu texto. Use só os ids desta lista e só quando ajudar de "
            "verdade; não descreva o que tem no arquivo além do título.\n" + "\n".join(linhas_t) + "\n")


def extrair(resposta):
    """[[MATERIAL:m3]] → (texto sem as marcas, ['m3'])."""
    ids = []
    for m in re.findall(r"\[\[MATERIAL:?\s*([A-Za-z0-9_-]+)\s*\]\]", resposta or ""):
        if m not in ids:
            ids.append(m)
    limpa = re.sub(r"\s*\[\[MATERIAL[^\]]*\]\]\s*", " ", resposta or "").strip()
    return re.sub(r"[ \t]{2,}", " ", limpa), ids[:POR_RESPOSTA]


def enviar(at, chat, ids, linha=1):
    """Manda os materiais pedidos pela Juliana (depois do texto). Devolve [(id, ok, detalhe)]."""
    feitos = []
    por_id = {i["id"]: i for i in disponiveis(linha)}
    for mid in ids:
        item = por_id.get(mid)
        if not item:
            feitos.append((mid, False, "não existe ou não está pronto"))
            continue
        c = caminho(linha, item)
        try:
            if not c:
                raise Erro("arquivo sumiu")
            if item["tipo"] == "pdf":
                at.enviar_pdf(chat, c, item.get("legenda") or "", item["titulo"])
            else:
                at.enviar_imagem(chat, c, item.get("legenda") or "")
            feitos.append((mid, True, item["titulo"]))
        except Exception as x:  # noqa: BLE001
            feitos.append((mid, False, f"{type(x).__name__}: {str(x)[:100]}"))
            print("materiais: falha ao enviar", mid, x, flush=True)
    if any(ok for _, ok, _ in feitos):
        with _trava:
            itens = _ler(linha)
            for i in itens:
                if any(i["id"] == m and ok for m, ok, _ in feitos):
                    i["envios"] = i.get("envios", 0) + 1
                    i["ultimo_envio"] = time.time()
            _salvar(linha, itens)
    return feitos
