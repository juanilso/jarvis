#!/usr/bin/env python3
"""Jarvis Telegram: conversa com o Claude Code da VPS pelo Telegram (texto e áudio).

Variáveis: TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID (IDs autorizados, separados por vírgula),
JARVIS_WORKSPACE, JARVIS_TIMEOUT_MIN, WHISPER_MODEL, TTS_VOICE. Long polling: nenhuma porta aberta.
"""
import json
import re
import mimetypes
import os
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.request
import uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import jarvis_core as core
import telegram_espelho  # noqa: E402
import kb  # noqa: E402

TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
ALLOWED = {c.strip() for c in os.environ.get("TELEGRAM_CHAT_ID", "").split(",") if c.strip()}
API = f"https://api.telegram.org/bot{TOKEN}/"
FILE_API = f"https://api.telegram.org/file/bot{TOKEN}/"

estado = core.Estado("telegram")
pool = core.Execucoes()

AJUDA = (
    "🤖 Jarvis no Telegram\n\n"
    "/projetos: lista os projetos\n"
    "/projeto <nome>: escolhe o projeto\n"
    "/status: o que está rodando\n"
    "/novo: conversa nova no projeto atual\n"
    "/parar: interrompe o trabalho\n"
    "/audio auto|sempre|nunca: resposta em áudio (auto = quando você manda áudio)\n"
    "/agentes on|off: avisos de cada agente trabalhando\n\n"
    "Mande texto ou ÁUDIO com a demanda."
)


# ---------------------------------------------------------------- Telegram
def tg(method, **params):
    data = urllib.parse.urlencode(params).encode()
    with urllib.request.urlopen(API + method, data=data, timeout=70) as r:
        res = json.loads(r.read().decode())
    if method == "sendMessage" and params.get("text"):  # 📨 Telegram no painel (só texto)
        telegram_espelho.registrar("jarvis", params["text"], params.get("chat_id", ""))
    return res


def tg_upload(method, campo, caminho, **params):
    boundary = uuid.uuid4().hex
    partes = [f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
              for k, v in params.items()]
    tipo = mimetypes.guess_type(caminho)[0] or "application/octet-stream"
    with open(caminho, "rb") as f:
        conteudo = f.read()
    partes.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{campo}"; '
                  f'filename="{os.path.basename(caminho)}"\r\nContent-Type: {tipo}\r\n\r\n'.encode()
                  + conteudo + b"\r\n")
    partes.append(f"--{boundary}--\r\n".encode())
    req = urllib.request.Request(API + method, data=b"".join(partes),
                                 headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    with urllib.request.urlopen(req, timeout=120) as r:
        res = json.loads(r.read().decode())
    rot = {"photo": "[foto]", "video": "[vídeo]", "voice": "[áudio]", "audio": "[áudio]"}.get(campo, "[arquivo]")
    telegram_espelho.registrar("jarvis", f"{rot} {params.get('caption') or os.path.basename(caminho)}", params.get("chat_id", ""))
    return res


def enviar(chat_id, texto):
    texto = texto or "(sem resposta)"
    for i in range(0, len(texto), 3900):
        try:
            tg("sendMessage", chat_id=chat_id, text=texto[i:i + 3900])
        except Exception as e:  # noqa: BLE001
            print("erro ao enviar:", e, flush=True)


def responder_hermes(chat_id, tipo, texto):
    if tipo != "hermes":
        return enviar(chat_id, texto)
    enviar(chat_id, "☤ Hermes:\n\n" + texto)
    if estado.ler()["audio"] != "nunca":
        falar(chat_id, texto, hermes=True)


def responder_juliana(chat_id, texto, audio=""):
    """Resposta da Juliana: o áudio (voz do atendimento) primeiro, depois o texto."""
    if audio and os.path.exists(audio):
        with tempfile.TemporaryDirectory() as tmp:
            ogg = os.path.join(tmp, "juliana.ogg")
            try:
                subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", audio, "-c:a", "libopus", "-b:a", "32k", ogg],
                               check=True, capture_output=True, timeout=120)
                tg_upload("sendVoice", "voice", ogg, chat_id=chat_id)
            except Exception as e:  # noqa: BLE001
                print("juliana: erro no áudio:", e, flush=True)
    enviar(chat_id, "📱 Juliana:\n\n" + texto)


def para_juliana(chat_id, texto, voz):
    """Modo conversa (/juliana): a mensagem vai para a Juliana em vez do Jarvis."""
    import atendente
    linha = estado.ler().get("juliana") or 1
    if atendente.ocupado(linha):
        enviar(chat_id, "⏳ A Juliana ainda está respondendo a mensagem anterior.")
        return
    threading.Thread(target=atendente._seguro, args=(atendente.conversar, texto, linha, "telegram",
                     lambda t, audio="": responder_juliana(chat_id, t, audio)), kwargs={"voz": voz}, daemon=True).start()


def para_coach(chat_id, pedido, voz):
    import coach
    import reuniao
    final = coach.conversar("dono", pedido, voz, "o dono", origem="telegram")
    final, imgs = coach.separar_imagens(final, "dono")
    falado, _, detalhes = final.partition("\n---")
    if voz and falado.strip() and not final.startswith("⚠"):
        try:
            ogg = reuniao.gerador_voz("coach")(falado.strip())
            with tempfile.TemporaryDirectory() as tmp:
                caminho = os.path.join(tmp, "coach.ogg")
                with open(caminho, "wb") as f:
                    f.write(ogg[0] if isinstance(ogg, tuple) else ogg)
                tg_upload("sendVoice", "voice", caminho, chat_id=chat_id)
        except Exception as e:  # noqa: BLE001
            print("coach: erro no áudio:", e, flush=True)
    enviar(chat_id, "🏋️ Coach:\n\n" + final.replace("\n---", "\n\n📋", 1))
    for cam, leg in imgs:
        try:
            if cam.lower().endswith(".mp4"):
                tg_upload("sendVideo", "video", cam, chat_id=chat_id, caption=leg[:1000])
            else:
                tg_upload("sendPhoto", "photo", cam, chat_id=chat_id, caption=leg[:1000])
        except Exception as e:  # noqa: BLE001
            print("coach: foto não enviada:", e, flush=True)


def falar(chat_id, texto, hermes=False):
    with tempfile.TemporaryDirectory() as tmp:
        mp3, ogg = os.path.join(tmp, "r.mp3"), os.path.join(tmp, "resposta.ogg")
        try:
            if not (core.falar_hermes(texto, mp3) if hermes else core.gerar_mp3(texto, mp3)):
                return
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", mp3, "-c:a", "libopus", "-b:a", "32k", ogg],
                           check=True, capture_output=True, timeout=120)
            tg_upload("sendVoice", "voice", ogg, chat_id=chat_id)
        except Exception as e:  # noqa: BLE001
            print("erro no áudio:", e, flush=True)
            enviar(chat_id, "(não consegui gerar o áudio desta vez)")


def baixar_arquivo(file_id, destino):
    info = tg("getFile", file_id=file_id)
    urllib.request.urlretrieve(FILE_API + info["result"]["file_path"], destino)


# ---------------------------------------------------------------- pedidos
class Progresso:
    """Uma única mensagem no Telegram, atualizada a cada poucos segundos com o que está acontecendo."""

    def __init__(self, chat_id, projeto):
        self.chat_id, self.projeto, self.linhas, self.inicio = chat_id, projeto, [], time.time()
        self.msg_id, self.ativo, self.mudou = None, True, True
        try:
            r = tg("sendMessage", chat_id=chat_id, text=f"⏳ Trabalhando em {projeto}…")
            self.msg_id = r["result"]["message_id"]
        except Exception as e:  # noqa: BLE001
            print("erro ao criar progresso:", e, flush=True)
        threading.Thread(target=self._laco, daemon=True).start()

    def add(self, linha):
        self.linhas = (self.linhas + [linha])[-5:]
        self.mudou = True

    def _texto(self, fim=None):
        s = int(time.time() - self.inicio)
        cab = fim or f"⏳ Trabalhando em {self.projeto} · {s // 60}m{s % 60:02d}s"
        return cab + ("\n\n" + "\n".join(self.linhas) if self.linhas else "")

    def _editar(self, texto):
        if self.msg_id:
            try:
                tg("editMessageText", chat_id=self.chat_id, message_id=self.msg_id, text=texto[:3900])
            except Exception:  # noqa: BLE001
                pass

    def _laco(self):
        ultimo = 0
        while self.ativo:
            time.sleep(1)
            if self.ativo and (self.mudou and time.time() - ultimo >= 4 or time.time() - ultimo >= 15):
                self._editar(self._texto())
                ultimo, self.mudou = time.time(), False

    def fim(self, ok=True):
        self.ativo = False
        s = int(time.time() - self.inicio)
        self._editar(self._texto(f"{'✅ Concluído' if ok else '⚠️ Terminou com problema'} em {s // 60}m{s % 60:02d}s"))
        telegram_espelho.registrar("jarvis", f"{'✅ Concluído' if ok else '⚠️ Terminou com problema'} em {s // 60}m{s % 60:02d}s"
                                   f" · {self.projeto}", self.chat_id)


def rodar(chat_id, texto, responder_audio, compactar=False, proj=None):
    proj = proj or estado.ler()["projeto"]
    prog = None if compactar else Progresso(chat_id, proj)

    def ao_evento(ev):
        if ev["tipo"] in ("acao", "pensando"):
            if prog:
                prog.add(f"{ev.get('emoji', '🧠')} {ev.get('agente', 'jarvis')} · {ev['texto'][:140]}")
            return
        if ev["tipo"] == "inicio":
            return
        if ev["tipo"] in ("resposta", "erro") and prog:
            prog.fim(ev["tipo"] == "resposta" and not ev.get("erro"))
        tag = f"[{proj}] "  # deixa claro de qual projeto é cada mensagem (vários podem rodar ao mesmo tempo)
        if ev["tipo"] == "agente_inicio":
            enviar(chat_id, f"{tag}{ev['emoji']} {ev['agente']} começou: {ev['descricao']}")
        elif ev["tipo"] == "agente_fim":
            st = "⚠️ terminou com erro" if ev["erro"] else "✅ concluiu"
            enviar(chat_id, f"{tag}{ev['emoji']} {ev['agente']} {st} ({ev['segundos']}s)")
        elif ev["tipo"] == "info":
            enviar(chat_id, tag + ev["texto"])
        elif ev["tipo"] == "erro":
            enviar(chat_id, f"{tag}⚠️ " + ev["texto"])
        elif ev["tipo"] == "resposta":
            rodape = f"\n\n💲 custo estimado: US$ {ev['custo']:.4f}" if ev.get("custo") else ""
            enviar(chat_id, f"📁 {proj}\n" + ("⚠️ " if ev["erro"] else "") + ev["texto"] + rodape)
            if ev.get("prints_abs"):
                enviar_prints(chat_id, ev["prints_abs"], f"📸 {proj} · prévia")
                url, _ = link_previa(proj)
                if url:
                    enviar(chat_id, f"🌐 Navegue no site (ao vivo, sem upload): {url}")
            if ev["audio"]:
                falar(chat_id, ev["resumo"])

    pool.de(proj).rodar(estado, texto, responder_audio, ao_evento, compactar=compactar, projeto=proj)


def pedir_ajudante(chat_id, pedido):
    """/ajudante [gemini|grok|openrouter|groq] <tarefa>"""
    import ajudantes
    ia, _, resto = pedido.partition(" ")
    if ia.lower() not in ajudantes.PROVEDORES:
        ia, resto = "auto", pedido
    try:
        r = ajudantes.perguntar(resto, ia=ia.lower())
    except ajudantes.Recusado as e:
        return enviar(chat_id, f"⛔ {e}")
    if not r["ok"]:
        return enviar(chat_id, "⚠️ " + r["texto"] + ("\n" + "\n".join(r.get("tentativas", [])) if r.get("tentativas") else ""))
    rodape = f"\n\n— {r['ia']} · {r['modelo']}" + (f" · {r['removidos']} dado(s) sensível(is) apagado(s) antes de enviar"
                                                   if r.get("removidos") else "")
    enviar(chat_id, r["texto"][:3800] + rodape)


def iniciar_piloto(chat_id, objetivo):
    """/piloto <objetivo>: rodadas sozinho até a homologação; só te chama no fim."""
    import piloto
    proj = estado.ler()["projeto"]
    if objetivo.lower() == "continuar":
        objetivo = (piloto.ler(proj) or {}).get("objetivo", "")

    def ao_fim(situacao, texto, d):
        enviar(chat_id, piloto.mensagem_final(proj, situacao, texto, d))
        teste = d.get("teste") or {}
        if teste.get("prints_abs"):
            enviar_prints(chat_id, teste["prints_abs"], f"📸 {proj}")
        url, _ = link_previa(proj)
        if url:
            enviar(chat_id, f"🌐 Navegue e valide: {url}")
        if situacao in ("pronto", "bloqueado"):
            falar(chat_id, ("O projeto " + proj + " está pronto para a sua validação.") if situacao == "pronto"
                  else ("O piloto de " + proj + " precisa de você para continuar."))

    ok, msg = piloto.iniciar(estado, pool, proj, objetivo, lambda t: enviar(chat_id, t), ao_fim)
    enviar(chat_id, msg)


def link_previa(proj):
    """Pede ao painel (onde a prévia roda) para ligar a prévia do projeto e devolve o link."""
    token = os.environ.get("JARVIS_GATILHO_TOKEN", "")
    if not token or not proj:
        return None, "sem gatilho"
    req = urllib.request.Request(os.environ.get("JARVIS_GATILHO_URL", "http://jarvisweb:8090/api/gatilho"),
                                 data=json.dumps({"acao": "previa", "projeto": proj}).encode(),
                                 headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            d = json.loads(r.read().decode())
        return d.get("url"), d.get("erro")
    except Exception as e:  # noqa: BLE001
        return None, type(e).__name__


def texto_previa(proj):
    url, erro = link_previa(proj)
    if url:
        return (f"🌐 Prévia de {proj}: {url}\nO site roda no servidor: cada mudança do Jarvis aparece ao recarregar a página, "
                "sem upload. Abra com o Tailscale ligado no celular/PC.")
    if erro == "sem gatilho":
        return "🌐 Para o link da prévia, ligue as automações (./automacoes-configurar.sh) e rode ./previa-configurar.sh na VPS."
    if not erro:
        return "🌐 Prévia ligada, mas falta publicar o endereço: rode ./previa-configurar.sh na VPS (uma vez)."
    return f"⚠️ Não consegui ligar a prévia ({erro})."


def enviar_prints(chat_id, caminhos, legenda=""):
    """Manda os prints como foto; se o Telegram recusar (imagem muito alta), manda como arquivo."""
    for i, cam in enumerate(caminhos[:8]):
        nome = os.path.basename(cam).rsplit(".", 1)[0].replace("-desktop", " · computador").replace("-celular", " · celular")
        leg = (legenda + "\n" if legenda and i == 0 else "") + nome
        try:
            r = tg_upload("sendPhoto", "photo", cam, chat_id=chat_id, caption=leg[:1000])
            if not r.get("ok"):
                raise ValueError(r)
        except Exception:  # noqa: BLE001
            try:
                tg_upload("sendDocument", "document", cam, chat_id=chat_id, caption=leg[:1000])
            except Exception as e:  # noqa: BLE001
                print("erro ao enviar print:", e, flush=True)


def site_no_telegram(chat_id, acao, arg):
    """/print [páginas] e /testar [url]: roda o jarvis-site e devolve imagens + resumo."""
    import site_previa
    proj = estado.ler()["projeto"]
    if acao == "site_print":
        paginas = [p for p in arg.split() if p.startswith("/") or p.lower().startswith("http")] or None
        alvo = paginas[0] if paginas and len(paginas) == 1 and paginas[0].lower().startswith("http") else None
        ok, saida, d = site_previa.rodar("print", proj, alvo=alvo, paginas=None if alvo else paginas)
        if d and d.get("prints_abs"):
            enviar_prints(chat_id, d["prints_abs"], f"📸 {proj}")
        else:
            enviar(chat_id, "⚠️ Não consegui tirar os prints.\n" + saida[-1500:])
        return
    alvo = arg if arg.lower().startswith("http") else None
    ok, saida, d = site_previa.rodar("testar", proj, alvo=alvo)
    if not d:
        enviar(chat_id, "⚠️ O teste não terminou.\n" + saida[-1500:])
        return
    enviar(chat_id, f"[{proj}] " + site_previa.resumo_teste(d) +
           ("\n\n🛠 Para o Jarvis corrigir e conferir: /testar corrigir" if not alvo and d.get("nota", 100) < 100 else ""))
    if d.get("prints_abs"):
        enviar_prints(chat_id, d["prints_abs"], "📸 página inicial")
    if not alvo:
        url, _ = link_previa(proj)
        if url:
            enviar(chat_id, f"🌐 Navegue no site: {url}")


def pesquisar(chat_id, tema, tipo="pesquisa"):
    destino, prompt = (kb.prompt_tendencias if tipo == "tendencias" else kb.prompt_pesquisa)(tema)

    def ao_evento(ev):
        if ev["tipo"] == "resposta":
            enviar(chat_id, ev["texto"] + (f"\n\n💲 custo estimado: US$ {ev['custo']:.4f}" if ev.get("custo") else ""))
        elif ev["tipo"] in ("erro", "info"):
            enviar(chat_id, ev["texto"])
    pool.de("_pesquisa").rodar(estado, prompt, False, ao_evento, cwd=kb.KB_DIR, usar_sessao=False)
    kb.sincronizar()
    if os.path.exists(destino):
        enviar(chat_id, f"📚 Pesquisa salva na base de conhecimento: {os.path.relpath(destino, kb.KB_DIR)}")


ESPERA_ANEXO = 40  # segundos esperando a explicação de um anexo mandado sem legenda
anexos_pendentes, pendentes_lock = {}, threading.Lock()


def _anexo_sem_legenda(chat_id, caminhos):
    """Guarda o anexo por alguns segundos: a próxima mensagem (texto ou áudio) vira a explicação dele."""
    with pendentes_lock:
        antigo = anexos_pendentes.pop(chat_id, None)
        if antigo:
            antigo["timer"].cancel()
            caminhos = antigo["caminhos"] + caminhos
        timer = threading.Timer(ESPERA_ANEXO, lambda: _anexo_vencido(chat_id))
        anexos_pendentes[chat_id] = {"caminhos": caminhos, "timer": timer}
        timer.start()


def _anexo_vencido(chat_id):
    with pendentes_lock:
        p = anexos_pendentes.pop(chat_id, None)
    if p:
        _rodar_anexos(chat_id, "", p["caminhos"])


def _rodar_anexos(chat_id, pedido, caminhos, veio_de_audio=False):
    import anexos
    est = estado.ler()
    ok, motivo = pool.pode_iniciar(est["projeto"])
    if not ok:
        enviar(chat_id, motivo + " Mande o arquivo de novo depois.")
        return
    try:
        texto = anexos.montar_pedido(pedido, caminhos, "Telegram", avisar=lambda t: enviar(chat_id, t))
    except Exception as e:  # noqa: BLE001
        enviar(chat_id, f"Não consegui preparar o anexo: {type(e).__name__}: {str(e)[:200]}")
        return
    audio = est["audio"] == "sempre" or (est["audio"] == "auto" and veio_de_audio)
    rodar(chat_id, texto, audio, False, est["projeto"])


def iniciar_pedido(chat_id, texto, veio_de_audio):
    with pendentes_lock:  # anexo mandado sem legenda logo antes: esta mensagem é a explicação dele
        p = anexos_pendentes.pop(chat_id, None)
    if p and not texto.startswith("/"):
        p["timer"].cancel()
        threading.Thread(target=_rodar_anexos, args=(chat_id, texto, p["caminhos"], veio_de_audio), daemon=True).start()
        return
    if p:  # era um comando: devolve o anexo para a espera
        _anexo_sem_legenda(chat_id, p["caminhos"])
    import coach
    pedido_c = coach.chamado(texto)
    if pedido_c:  # 🏋️ "Coach, …": o seu personal (perfil "dono")
        threading.Thread(target=para_coach, args=(chat_id, pedido_c, veio_de_audio), daemon=True).start()
        return
    import pessoal
    r_conf = pessoal.confirmacao(texto)  # "ok 123456": confirma no cofre (enviar e-mail etc.) sem passar pela IA
    if r_conf:
        enviar(chat_id, r_conf)
        return
    if estado.ler().get("juliana") and not texto.startswith("/"):  # modo conversa com a Juliana
        para_juliana(chat_id, texto, voz=veio_de_audio)
        return
    est = estado.ler()
    if not est["projeto"]:
        enviar(chat_id, "Escolha um projeto antes: /projetos e depois /projeto <nome>")
    elif not pool.pode_iniciar(est["projeto"])[0]:
        enviar(chat_id, pool.pode_iniciar(est["projeto"])[1])
    else:
        audio = est["audio"] == "sempre" or (est["audio"] == "auto" and veio_de_audio)
        threading.Thread(target=rodar, args=(chat_id, texto, audio, False, est["projeto"]), daemon=True).start()


def tratar_audio(chat_id, msg):
    arq = msg.get("voice") or msg.get("audio")
    enviar(chat_id, "🎙️ Transcrevendo…")
    try:
        with tempfile.TemporaryDirectory() as tmp:
            caminho = os.path.join(tmp, "entrada.ogg")
            baixar_arquivo(arq["file_id"], caminho)
            texto = core.transcrever(caminho)
    except Exception as e:  # noqa: BLE001
        print("erro na transcrição:", e, flush=True)
        enviar(chat_id, "Não consegui transcrever o áudio. Pode mandar por texto?")
        return
    if not texto:
        enviar(chat_id, "Não entendi o áudio. Pode repetir?")
        return
    enviar(chat_id, f"📝 Entendi: “{texto}”")
    if estado.ler().get("juliana") and not re.match(r"^\s*/", texto):  # modo conversa com a Juliana
        para_juliana(chat_id, texto, voz=True)
        return
    m = re.match(r"^\s*(ideia|anota|anote|anotar)\b[\s:,.-]*(.+)", texto, re.I | re.S)
    if m:  # "ideia: ..." por voz vira /ideia
        enviar(chat_id, core.comando(estado, pool, "/ideia " + m.group(2).strip())[0])
        return
    iniciar_pedido(chat_id, texto, veio_de_audio=True)


grupos, grupos_lock = {}, threading.Lock()  # álbuns (várias fotos de uma vez)


def receber_anexo(chat_id, msg):
    """Fotos e arquivos: salva na VPS e manda o caminho para o Claude ler."""
    grupo = msg.get("media_group_id")
    if not grupo:
        threading.Thread(target=processar_anexos, args=(chat_id, [msg]), daemon=True).start()
        return
    with grupos_lock:  # espera o álbum chegar inteiro antes de processar
        if grupo not in grupos:
            grupos[grupo] = []
            threading.Timer(2.5, lambda: processar_anexos(chat_id, grupos.pop(grupo, []))).start()
        grupos[grupo].append(msg)


def _anexos_coach(chat_id, msgs):
    """Foto/vídeo com legenda “Coach, …”: vai para o 🏋️ Coach (postura, aparelho, execução)."""
    import coach
    legenda = next(((m.get("caption") or "").strip() for m in msgs if (m.get("caption") or "").strip()), "")
    pedido = coach.chamado(legenda)
    if not pedido:
        return False
    partes = []
    for m in msgs:
        if m.get("photo"):
            arq, ext, tipo = m["photo"][-1], ".jpg", "image/jpeg"
        elif m.get("video") or m.get("video_note"):
            arq, ext, tipo = m.get("video") or m.get("video_note"), ".mp4", "video/mp4"
        else:
            continue
        if (arq.get("file_size") or 0) > 20 * 1024 * 1024:
            enviar(chat_id, "Vídeo maior que 20 MB: o Telegram não deixa o bot baixar. Mande um trecho menor.")
            continue
        with tempfile.TemporaryDirectory() as tmp:
            cam = os.path.join(tmp, "a" + ext)
            baixar_arquivo(arq["file_id"], cam)
            with open(cam, "rb") as f:
                partes.append(coach.guardar_midia(f.read(), ext, tipo))
    if not partes:
        return False
    enviar(chat_id, "🏋️ Recebi, o Coach está olhando…")
    threading.Thread(target=para_coach, args=(chat_id, "\n".join(partes) + "\n" + pedido, False), daemon=True).start()
    return True


def _anexos_material(chat_id, msgs):
    """🎬 Foto/vídeo/PDF com a legenda “material: título | quando usar” → vira material da Juliana."""
    leg = next(((m.get("caption") or "").strip() for m in msgs if (m.get("caption") or "").strip()), "")
    mt = re.match(r"^\s*(?:🎬\s*)?materia(?:l|is)\b\s*[:\-]?\s*(.*)$", leg, re.I | re.S)
    if not mt:
        return False
    partes = [p.strip() for p in mt.group(1).split("|")]
    titulo = partes[0] if partes else ""
    quando = partes[1] if len(partes) > 1 else ""
    legenda = partes[2] if len(partes) > 2 else ""
    if not titulo:
        enviar(chat_id, "🎬 Faltou o título. Mande de novo com a legenda:\nmaterial: título | quando usar | legenda (opcional)")
        return True
    import materiais
    feitos, erros = [], []
    for i, m in enumerate(msgs):
        if m.get("photo"):
            arq, ext = m["photo"][-1], ".jpg"
        elif m.get("video") or m.get("animation"):
            arq = m.get("video") or m.get("animation")
            ext = os.path.splitext(arq.get("file_name") or "")[1] or ".mp4"
        elif m.get("document"):
            arq = m["document"]
            ext = os.path.splitext(arq.get("file_name") or "")[1] or ".bin"
        else:
            continue
        if (arq.get("file_size") or 0) > 20 * 1024 * 1024:
            erros.append("arquivo maior que 20 MB (o Telegram não deixa o bot baixar): mande pelo painel → 💬 Conversas → 🎬 Materiais")
            continue
        with tempfile.TemporaryDirectory() as tmp:
            cam = os.path.join(tmp, "material" + ext.lower())
            try:
                baixar_arquivo(arq["file_id"], cam)
                it = materiais.adicionar_arquivo(1, cam, titulo if len(msgs) == 1 else f"{titulo} ({i + 1})", quando, legenda)
                feitos.append(it)
            except Exception as e:  # noqa: BLE001
                erros.append(str(e)[:120])
    txt = "".join(f"\n✅ {it['id']} · {it['titulo']}" + (" (⏳ preparando o vídeo para o WhatsApp)" if it["status"] == "convertendo" else "")
                  for it in feitos)
    enviar(chat_id, (f"🎬 Material da Juliana salvo:{txt}\nUsa quando: {feitos[0]['quando']}" if feitos else "🎬 Não salvei nada.")
           + ("".join(f"\n⚠ {x}" for x in erros)))
    return True


def processar_anexos(chat_id, msgs):
    if _anexos_material(chat_id, msgs):
        return
    if _anexos_coach(chat_id, msgs):
        return
    est = estado.ler()
    if not est["projeto"]:
        enviar(chat_id, "Escolha um projeto antes de mandar arquivos: /projetos e depois /projeto <nome>")
        return
    ok, motivo = pool.pode_iniciar(est["projeto"])
    if not ok:
        enviar(chat_id, motivo + " Mande o arquivo de novo depois.")
        return
    caminhos, legenda = [], ""
    for i, m in enumerate(msgs):
        legenda = legenda or (m.get("caption") or "").strip()
        if m.get("photo"):
            arq, ext = m["photo"][-1], ".jpg"  # a última é a de maior resolução
        elif m.get("video") or m.get("video_note") or m.get("animation"):
            arq = m.get("video") or m.get("video_note") or m.get("animation")
            ext = os.path.splitext(arq.get("file_name") or "")[1] or ".mp4"
        else:
            arq = m["document"]
            ext = os.path.splitext(arq.get("file_name") or "")[1] or ".bin"
        if (arq.get("file_size") or 0) > 20 * 1024 * 1024:
            enviar(chat_id, "Arquivo maior que 20 MB: o Telegram não deixa o bot baixar. Mande pelo painel "
                            "(botão 📎 do chat, até 500 MB) ou envie compactado.")
            continue
        import anexos
        destino = anexos.novo_caminho((arq.get("file_name") or "telegram") if "." in (arq.get("file_name") or "") else "telegram" + ext)
        try:
            baixar_arquivo(arq["file_id"], destino)
            caminhos.append(destino)
        except Exception as e:  # noqa: BLE001
            print("erro ao baixar anexo:", e, flush=True)
            enviar(chat_id, "Não consegui baixar um dos arquivos.")
    if not caminhos:
        return
    import anexos
    tipos = [anexos.tipo(c) for c in caminhos]
    resumo = ", ".join(f"{tipos.count(t)} {n}" for t, n in (("imagem", "imagem(ns)"), ("video", "vídeo(s)"),
                                                           ("arquivo", "arquivo(s)")) if tipos.count(t))
    if not legenda:
        enviar(chat_id, f"📎 Recebi {resumo}. O que devo fazer com isso? Escreva ou mande um áudio explicando "
                        f"(se não disser nada em {ESPERA_ANEXO} s, eu analiso e sugiro).")
        _anexo_sem_legenda(chat_id, caminhos)
        return
    enviar(chat_id, f"📎 Recebi {resumo}.")
    _rodar_anexos(chat_id, legenda, caminhos)


PAGAMENTOS_CHATS = {c.strip() for c in os.environ.get("PAGAMENTOS_CHAT_ID", "").split(",") if c.strip()}


def encaminhar_pagamento(texto, origem):
    """Passa a mensagem do FastFlow ao painel (é lá que ficam as chaves do WhatsApp e da API)."""
    import urllib.request
    token = os.environ.get("JARVIS_GATILHO_TOKEN", "")
    if not token:
        print("pagamento ignorado: falta JARVIS_GATILHO_TOKEN (rode ./automacoes-configurar.sh)", flush=True)
        return None
    req = urllib.request.Request("http://jarvisweb:8090/api/gatilho",
                                 data=json.dumps({"acao": "pagamento", "texto": texto, "fonte": origem}).encode(),
                                 headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            return json.loads(r.read().decode())
    except Exception as e:  # noqa: BLE001
        print("erro ao processar pagamento:", e, flush=True)
        return {"ok": False, "erro": str(e)}


def tratar_pagamento(msg):
    """Mensagens de pagamento: do grupo/canal configurado ou encaminhadas por você. True = era pagamento."""
    texto = msg.get("text") or msg.get("caption") or ""
    t_up = texto.upper()
    if "FASTFLOW" not in t_up or not ("RECEBIDO" in t_up or "MED FASTFLOW" in t_up or "MED:" in t_up):
        return False
    chat_id = str(msg["chat"]["id"])
    if chat_id not in PAGAMENTOS_CHATS and chat_id not in ALLOWED:
        return False
    r = encaminhar_pagamento(texto, "telegram")
    if chat_id in ALLOWED and r is not None:  # você encaminhou: responde com o resultado
        enviar(chat_id, "💰 " + ("já processado antes" if r.get("repetido") else
                                 r.get("resumo") or r.get("erro") or "processado") + (f" · {r['whatsapp']}" if r.get("whatsapp") else ""))
    return True


def tratar(msg):
    chat_id = str(msg["chat"]["id"])
    if chat_id not in ALLOWED:
        enviar(chat_id, f"Acesso não autorizado. Seu chat ID é {chat_id}. "
                        "Coloque-o em TELEGRAM_CHAT_ID no .env.claude da VPS.")
        print("chat não autorizado:", chat_id, flush=True)
        return
    if msg.get("voice") or msg.get("audio"):
        threading.Thread(target=tratar_audio, args=(chat_id, msg), daemon=True).start()
        return
    if msg.get("photo") or msg.get("document") or msg.get("video") or msg.get("video_note") or msg.get("animation"):
        receber_anexo(chat_id, msg)
        return
    texto = (msg.get("text") or "").strip()
    if not texto:
        return
    if texto.startswith("/jarvis_"):
        texto = "/jarvis:" + texto[len("/jarvis_"):].split("@")[0]
    if texto.split()[0].split("@")[0].lower() == "/fable" and len(texto.split()) > 1:  # /fable <pedido>: este pedido usa o Fable
        import cerebro
        cerebro.marcar_fable(estado.ler()["projeto"])
        texto = texto.partition(" ")[2].strip()
    if texto.split()[0].split("@")[0].lower() == "/pagina":  # atalho: criar uma página (skill criar-pagina)
        texto = "/jarvis:pagina" + texto[len(texto.split()[0]):]
    if texto.split()[0].split("@")[0].lower() in ("/aprovar_sql", "/recusar_sql"):  # 🗄 alteração no banco de produção
        if msg.get("do_painel"):  # aprovação só pelo app do Telegram (ou pelos botões do painel, com senha)
            enviar(chat_id, "🔒 Aprovação de alteração no banco não vale pelo campo de texto do painel: use "
                            "🗄 Alterações no banco (com a senha) ou o app do Telegram.")
            return
        partes = texto.split()
        import urllib.request
        try:
            req = urllib.request.Request("http://jarvisweb:8090/api/gatilho",
                                         data=json.dumps({"acao": "banco_" + ("aprovar" if "aprovar" in partes[0] else "recusar"),
                                                          "id": partes[1] if len(partes) > 1 else "",
                                                          "codigo": partes[2] if len(partes) > 2 else ""}).encode(),
                                         headers={"Authorization": "Bearer " + os.environ.get("JARVIS_GATILHO_TOKEN", ""),
                                                  "Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=900) as r:
                enviar(chat_id, json.loads(r.read().decode()).get("texto") or "sem resposta")
        except urllib.error.HTTPError as e:
            enviar(chat_id, "⚠ " + (json.loads(e.read().decode() or "{}").get("erro") or str(e)))
        except Exception as e:  # noqa: BLE001
            enviar(chat_id, f"Não consegui falar com o painel: {e}")
        return
    if texto.split()[0].split("@")[0].lower() == "/resumo":  # 📋 resumo do atendimento agora
        texto = "/pagamentos resumo"
    if texto.split()[0].split("@")[0].lower() == "/aviso":  # 🚨 aviso do momento para a Juliana e o auditor
        import aviso_momento
        enviar(chat_id, aviso_momento.comando(texto.split(maxsplit=1)[1] if len(texto.split()) > 1 else ""))
        return
    if texto.split()[0].split("@")[0].lower() == "/mente":  # 🧠 cérebro do atendimento (o /cerebro é o do Jarvis)
        texto = "/pagamentos mente " + (texto.split(maxsplit=1)[1] if len(texto.split()) > 1 else "")
    if texto.split()[0].split("@")[0].lower() == "/comprovantes":  # 🧾 renovações por comprovante para conferir
        texto = "/pagamentos comprovantes"
    if texto.split()[0].split("@")[0].lower() in ("/pendencias", "/pendências"):  # 📋 cada problema ainda não resolvido
        texto = "/pagamentos pendencias"
    if texto.split()[0].split("@")[0].lower() == "/pagamentos":  # 💰 últimos pagamentos e o que o Jarvis fez
        import urllib.request
        try:
            req = urllib.request.Request("http://jarvisweb:8090/api/gatilho",
                                         data=json.dumps({"acao": "pagamentos_status",
                                                          "texto": texto.partition(" ")[2].strip()}).encode(),
                                         headers={"Authorization": "Bearer " + os.environ.get("JARVIS_GATILHO_TOKEN", ""),
                                                  "Content-Type": "application/json"})
            if texto.startswith("/pagamentos mente "):
                enviar(chat_id, "🧠 pensando…")
            with urllib.request.urlopen(req, timeout=300 if texto.startswith("/pagamentos mente ") else 30) as r:
                enviar(chat_id, json.loads(r.read().decode()).get("texto") or "sem dados")
        except Exception as e:  # noqa: BLE001
            enviar(chat_id, f"Não consegui ler os pagamentos: {e}")
        return
    if texto.split()[0].split("@")[0].lower() == "/planejar":  # atalho para o planejamento (skill planejar-projeto)
        texto = "/jarvis:planejar" + texto[len(texto.split()[0]):]
    if texto.split()[0].split("@")[0].lower() in ("/compactar", "/modelo", "/custo", "/ajuda", "/novo", "/status",
                                                  "/ideia", "/lembrar", "/memoria", "/servidores", "/navegador", "/juliana", "/atendente", "/pesquisar", "/sincronizar", "/guia",
                                                  "/modelos", "/hermes", "/ollama", "/deepseek", "/cerebro", "/esforco", "/equipe", "/conselho", "/escalar", "/fable", "/filme", "/tendencias",
                                                  "/atendimento", "/assumir", "/devolver", "/jogos", "/whatsapp", "/treinar", "/bloquear", "/desbloquear", "/bloqueados",
                                                  "/print", "/testar", "/previa", "/piloto",
                                                  "/ajudantes", "/ajudante") \
            or texto.split()[0].split("@")[0].lower() in core.INTERATIVOS:
        resposta, acao = core.comando(estado, pool, texto)
        enviar(chat_id, resposta)
        if acao == "compactar":
            threading.Thread(target=rodar, args=(chat_id, "", False, True, estado.ler()["projeto"]), daemon=True).start()
        elif acao == "pesquisar":
            threading.Thread(target=pesquisar, args=(chat_id, texto.partition(" ")[2].strip()), daemon=True).start()
        elif acao == "tendencias":
            threading.Thread(target=pesquisar, args=(chat_id, texto.partition(" ")[2].strip(), "tendencias"),
                             daemon=True).start()
        elif acao == "ajudante":
            threading.Thread(target=pedir_ajudante, args=(chat_id, texto.partition(" ")[2].strip()), daemon=True).start()
        elif acao == "piloto":
            iniciar_piloto(chat_id, texto.partition(" ")[2].strip())
        elif acao == "piloto_parar":
            import piloto
            piloto.parar(estado.ler()["projeto"], pool)
        elif acao == "site_previa":
            threading.Thread(target=lambda: enviar(chat_id, texto_previa(estado.ler()["projeto"])), daemon=True).start()
        elif acao in ("site_print", "site_testar"):
            threading.Thread(target=site_no_telegram, args=(chat_id, acao, texto.partition(" ")[2].strip()),
                             daemon=True).start()
        elif acao == "site_corrigir":
            import site_previa
            iniciar_pedido(chat_id, site_previa.PROMPT_CORRIGIR, veio_de_audio=False)
        elif acao == "atendente":
            import atendente
            arg_at = texto.partition(" ")[2].strip()
            m_at = re.match(r"^([12])\s+", arg_at)
            threading.Thread(target=atendente._seguro, args=(atendente.conversar, arg_at[m_at.end():] if m_at else arg_at,
                             int(m_at.group(1)) if m_at else 1, "telegram",
                             lambda t, audio="": responder_juliana(chat_id, t, audio)), daemon=True).start()
        elif acao in core.IAS_DIRETAS:
            rot = core.IAS_DIRETAS[acao]["rotulo"]
            threading.Thread(target=core.rodar_ia, args=(acao, texto.partition(" ")[2].strip(), estado.ler()["projeto"],
                             lambda tipo, t, rot=rot: enviar(chat_id, (f"{rot}:\n\n" if tipo != "erro" else "") + t)),
                             daemon=True).start()
        elif acao == "hermes":
            threading.Thread(target=core.rodar_hermes, args=(texto.partition(" ")[2].strip(), estado.ler()["projeto"],
                             lambda tipo, t: responder_hermes(chat_id, tipo, t)), daemon=True).start()
        return
    est = estado.ler()
    cmd, _, resto = texto.partition(" ")
    cmd, arg = cmd.split("@")[0].lower(), resto.strip().lower()

    if cmd in ("/start", "/ajuda", "/help"):
        enviar(chat_id, AJUDA + f"\n\nProjeto: {est['projeto'] or 'nenhum'} · áudio: {est['audio']} · "
                                f"agentes: {'on' if est['agentes'] else 'off'}")
    elif cmd == "/projetos":
        ps = core.listar_projetos()
        enviar(chat_id, "📁 Projetos:\n" + "\n".join(f"• {p}" for p in ps) if ps else "Nenhum projeto em /workspace.")
    elif cmd == "/projeto":
        nome = resto.strip()
        if nome not in core.listar_projetos():
            enviar(chat_id, "Projeto não encontrado. Use /projetos para ver os nomes.")
        else:
            est["projeto"] = nome
            estado.salvar(est)
            enviar(chat_id, f"✅ Projeto atual: {nome}")
    elif cmd == "/status":
        enviar(chat_id, core.comando(estado, pool, "/status")[0])
    elif cmd == "/novo":
        est["sessoes"].pop(est["projeto"], None)
        estado.salvar(est)
        enviar(chat_id, "🆕 A próxima mensagem começa uma conversa nova.")
    elif cmd == "/parar":
        enviar(chat_id, "Parando…" if pool.de(est["projeto"]).parar() else "Nada rodando neste projeto.")
    elif cmd == "/audio":
        if arg not in ("auto", "sempre", "nunca"):
            enviar(chat_id, f"Áudio está em: {est['audio']}. Use /audio auto, /audio sempre ou /audio nunca.")
        else:
            est["audio"] = arg
            estado.salvar(est)
            enviar(chat_id, f"🔊 Resposta em áudio: {arg}")
    elif cmd == "/agentes":
        if arg not in ("on", "off"):
            enviar(chat_id, f"Avisos de agentes: {'on' if est['agentes'] else 'off'}. Use /agentes on ou off.")
        else:
            est["agentes"] = arg == "on"
            estado.salvar(est)
            enviar(chat_id, f"👥 Avisos de agentes: {arg}")
    else:
        iniciar_pedido(chat_id, texto, veio_de_audio=False)


def _fila_do_painel():
    """📨 O que você escreveu no Telegram do painel é tratado como se tivesse escrito no app (no seu chat)."""
    while True:
        time.sleep(2)
        try:
            if not ALLOWED:
                continue
            chat = sorted(ALLOWED)[0]
            for texto in telegram_espelho.pegar_fila():
                telegram_espelho.registrar("voce", texto, chat, "painel")
                threading.Thread(target=tratar, args=({"chat": {"id": chat}, "text": texto, "do_painel": True},),
                                 daemon=True).start()
        except Exception as e:  # noqa: BLE001
            print("fila do painel (Telegram):", e, flush=True)


def main():
    if not TOKEN:
        raise SystemExit("Defina TELEGRAM_BOT_TOKEN no .env.claude")
    try:  # menu que aparece ao digitar "/" no Telegram (nomes sem ":" por regra do Telegram)
        cmds = [{"command": c[1:], "description": d[:60]} for c, d in core.COMANDOS if ":" not in c]
        cmds += [{"command": "jarvis_" + c.split(":")[1], "description": d[:60]} for c, d in core.COMANDOS if ":" in c]
        tg("setMyCommands", commands=json.dumps(cmds))
    except Exception as e:  # noqa: BLE001
        print("não consegui registrar o menu de comandos:", e, flush=True)
    print("Jarvis Telegram iniciado. Autorizados:", ALLOWED or "nenhum (configure TELEGRAM_CHAT_ID)", flush=True)
    threading.Thread(target=_fila_do_painel, daemon=True).start()
    offset = 0
    while True:
        try:
            r = tg("getUpdates", offset=offset, timeout=50)
            for upd in r.get("result", []):
                offset = upd["update_id"] + 1
                if "channel_post" in upd:  # canal de pagamentos (o bot precisa ser admin do canal)
                    telegram_espelho.mensagem_recebida(upd["channel_post"], canal=True)
                    tratar_pagamento(upd["channel_post"])
                elif "message" in upd:
                    c_id = str(upd["message"]["chat"]["id"])
                    if c_id in ALLOWED or c_id in PAGAMENTOS_CHATS:
                        telegram_espelho.mensagem_recebida(upd["message"], canal=c_id not in ALLOWED)
                    if not tratar_pagamento(upd["message"]):
                        if str(upd["message"]["chat"]["id"]) in PAGAMENTOS_CHATS and \
                                str(upd["message"]["chat"]["id"]) not in ALLOWED:
                            continue  # grupo de pagamentos: ignora o resto das conversas
                        tratar(upd["message"])
        except Exception as e:  # noqa: BLE001
            print("erro no polling:", e, flush=True)
            time.sleep(5)


if __name__ == "__main__":
    main()
