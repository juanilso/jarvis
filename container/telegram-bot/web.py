#!/usr/bin/env python3
"""Jarvis Web: página de chat com microfone e respostas faladas, no navegador.

Mesmo motor do bot do Telegram (jarvis_core). Acesse pelo Tailscale (HTTPS) ou túnel SSH.
Variáveis: JARVIS_WEB_PASSWORD (ou PASSWORD), JARVIS_WEB_PORT (padrão 8090) e as do núcleo.
"""
import hmac
import re
import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import jarvis_core as core  # noqa: E402
import projetos  # noqa: E402
import kb  # noqa: E402
import hermes_cliente as hermes  # noqa: E402
import rotinas  # noqa: E402
import atendimento  # noqa: E402
import escritorio  # noqa: E402
import atend_config  # noqa: E402
atendimento.iniciar_fila()  # mensagens que o robô inicia saem por uma fila protegida
import vigia_whatsapp  # noqa: E402
vigia_whatsapp.iniciar()  # testa a corrente do atendimento de 5 em 5 min, conserta e avisa no Telegram
import vigia_servidores  # noqa: E402
vigia_servidores.iniciar()  # agente de servidores: saúde dos servidores e sites, avisa quando muda
import xtream as _xtream  # noqa: E402
_xtream.iniciar()  # 📡 agente do Xtream UI: canais e servidores de streaming (só leitura)
try:  # ⏰ lembretes do Coach (prescrição, exames, retorno) no WhatsApp da pessoa
    import coach as _coach
    _coach.iniciar_lembretes()
except Exception as _e:  # noqa: BLE001
    print("coach: lembretes não iniciaram:", _e, flush=True)
atendimento.iniciar_guarda()  # 🛡 autoteste do robô do WhatsApp a cada 15 min (modelo, print, áudio, login): avisa no Telegram
import instagram  # noqa: E402
instagram.iniciar()
import reginaldo as _reginaldo  # noqa: E402
_reginaldo.iniciar_vigia()  # missões do Reginaldo: acompanha as produções e chama ele quando algo muda  # servidor público mínimo (só mídia com link que vence) + renovação do token do Instagram
import linhas  # noqa: E402
for _n_l in linhas.EXTRAS:  # 2º, 4º, 5º WhatsApp e 🕵️ auditoria: vigia próprio (grava o webhook direto no WAHA e confere a conexão)
    if linhas.ativa(_n_l):
        linhas.modulos(_n_l)[1].iniciar()
import jogos_alertas  # noqa: E402
jogos_alertas.iniciar()  # alerta X minutos antes de cada jogo (seu Telegram e/ou grupo)

SENHA = os.environ.get("JARVIS_WEB_PASSWORD") or os.environ.get("PASSWORD", "")
ERRO_SENHA = ("não confirmou: a senha do painel não bate e não é um código válido. Toque em “📲 Código no Telegram” "
              "e digite o código que chegar")


_codigos = {"lista": {}, "erros": 0}  # código de confirmação mandado no Telegram: {codigo: vence_em}


def mandar_codigo():
    """Manda no Telegram do dono um código de 6 dígitos que vale 10 min e uma vez (no lugar da senha do painel)."""
    agora = time.time()
    _codigos["lista"] = {c: t for c, t in _codigos["lista"].items() if t > agora}
    if len(_codigos["lista"]) >= 3:
        return False, "já mandei códigos há pouco; use o último que chegou no Telegram"
    cod = f"{secrets.randbelow(1000000):06d}"
    if not rotinas.avisar_telegram(f"🔐 Código para confirmar a troca no painel do Jarvis: {cod}\n"
                                   "Vale 10 minutos, uma vez. Se não foi você, ignore e troque a senha do painel."):
        return False, "não consegui mandar no Telegram (o bot do Telegram está configurado?)"
    _codigos["lista"][cod] = agora + 600
    _codigos["erros"] = 0
    return True, "📲 mandei o código no seu Telegram; digite no campo de confirmação"


def senha_confere(senha):
    """Confirmação de troca de chave/endereço: a senha do painel OU o código mandado no Telegram.
    Ignora espaço no começo/fim (teclado do celular)."""
    senha = str(senha or "").strip()
    if re.fullmatch(r"\d{6}", senha):
        vence = _codigos["lista"].get(senha, 0)
        if vence > time.time():
            _codigos["lista"].pop(senha, None)
            return True
        _codigos["erros"] += 1
        if _codigos["erros"] >= 5:  # muitos erros: invalida os códigos pendentes
            _codigos["lista"].clear()
    return bool(SENHA) and (hmac.compare_digest(senha, SENHA) or hmac.compare_digest(senha, SENHA.strip()))
PORTA = int(os.environ.get("JARVIS_WEB_PORT", "8090"))
HTML = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "web.html"), encoding="utf-8").read()

estado = core.Estado("web")
pool = core.Execucoes()
tokens = set()
eventos, ev_lock = [], threading.Lock()
VOZ_DIR = tempfile.mkdtemp(prefix="jarvis-voz-")


HIST_DIR = os.path.join(core.CONFIG_DIR, "historico-web")
PERSISTIR = {"hermes", "ollama", "deepseek", "usuario", "resposta", "info", "erro", "agente_inicio", "agente_fim", "sistema"}
_contador = [0]


def _arquivo_hist(projeto):
    return os.path.join(HIST_DIR, re.sub(r"[^A-Za-z0-9._-]", "_", projeto or "_geral") + ".jsonl")


ESCRITORIO = {}  # agente -> {projeto, descricao, acao, desde, estado, fim}


def _escritorio(ev):
    ag = ev.get("agente")
    if ev["tipo"] == "agente_inicio" and ag:
        ESCRITORIO[ag] = {"projeto": ev["projeto"], "descricao": ev.get("descricao", ""), "acao": "",
                          "desde": time.time(), "estado": "ativo"}
    elif ev["tipo"] == "agente_fim" and ag:
        e = ESCRITORIO.setdefault(ag, {"projeto": ev["projeto"], "descricao": "", "acao": "", "desde": time.time()})
        e.update(estado="erro" if ev.get("erro") else "ok", fim=time.time())
    elif ev["tipo"] in ("acao", "pensando") and ag and ag in ESCRITORIO and ESCRITORIO[ag].get("estado") == "ativo":
        ESCRITORIO[ag]["acao"] = ev.get("texto", "")[:120]


def publicar(ev, projeto=None):
    """Registra um evento no histórico do projeto (cada projeto tem o seu, salvo em disco)."""
    ev.pop("prints_abs", None)  # o painel usa os caminhos relativos ("prints") pelo /api/site/arquivo
    with ev_lock:
        _contador[0] += 1
        ev["id"] = _contador[0]
        ev["hora"] = ev.get("hora") or time.strftime("%d/%m %H:%M")
        ev["projeto"] = ev.get("projeto") or projeto or estado.ler()["projeto"] or "_geral"
        eventos.append(ev)
        del eventos[:-3000]
        _escritorio(ev)
        if ev["tipo"] in PERSISTIR:
            try:
                os.makedirs(HIST_DIR, exist_ok=True)
                with open(_arquivo_hist(ev["projeto"]), "a", encoding="utf-8") as f:
                    f.write(json.dumps({k: v for k, v in ev.items() if k not in ("id", "voz")}, ensure_ascii=False) + "\n")
            except OSError as e:
                print("erro ao salvar histórico:", e, flush=True)


def carregar_historico(limite=150):
    if not os.path.isdir(HIST_DIR):
        return
    for nome in sorted(os.listdir(HIST_DIR)):
        try:
            linhas = open(os.path.join(HIST_DIR, nome), encoding="utf-8").read().splitlines()[-limite:]
        except OSError:
            continue
        for l in linhas:
            try:
                ev = json.loads(l)
            except json.JSONDecodeError:
                continue
            _contador[0] += 1
            ev["id"] = _contador[0]
            eventos.append(ev)


def publicar_hermes(tipo, texto, proj):
    """Resposta do Hermes no painel; fala com a voz dele, exceto com áudio em "nunca"."""
    ev = {"tipo": tipo, "texto": texto}
    if tipo == "hermes" and estado.ler()["audio"] != "nunca":
        nome = secrets.token_hex(8) + ".mp3"
        try:
            if core.falar_hermes(texto, os.path.join(VOZ_DIR, nome)):
                ev["voz"] = "/voz/" + nome
        except Exception as e:  # noqa: BLE001
            print("erro na voz do Hermes:", e, flush=True)
    publicar(ev, proj)


def rodar(texto, responder_audio, compactar=False, proj=None):
    proj = proj or estado.ler()["projeto"]
    def ao_evento(ev):
        if ev["tipo"] == "resposta" and ev.get("prints"):
            try:  # o Jarvis mexeu no site: a prévia passa a mostrar este projeto
                import site_previa
                site_previa.garantir_previa(proj)
                ev["previa"] = True
            except Exception as e:  # noqa: BLE001
                print("prévia:", e, flush=True)
        if ev["tipo"] == "resposta" and ev.get("audio"):
            nome = secrets.token_hex(8) + ".mp3"
            try:
                if core.gerar_mp3(ev["resumo"], os.path.join(VOZ_DIR, nome)):
                    ev["voz"] = "/voz/" + nome
            except Exception as e:  # noqa: BLE001
                print("erro no áudio:", e, flush=True)
        publicar(ev, proj)

    pool.de(proj).rodar(estado, texto, responder_audio, ao_evento, compactar=compactar, projeto=proj)


PORTA_PREVIA = int(os.environ.get("JARVIS_PREVIA_PORT", "8081"))


def previa(acao):
    """Prévia navegável do projeto atual (php -S fixo na porta 8081, sempre ligado; ver site_previa)."""
    import site_previa
    if acao != "iniciar":
        site_previa.parar_previa()
        site_previa.PREVIA["desligada"] = True
        return "Prévia desligada (volta a ligar quando você clicar em 👁 ou o Jarvis mexer no site)."
    proj = estado.ler()["projeto"]
    try:
        raiz = site_previa.garantir_previa(proj)
    except ValueError as e:
        raise projetos.Erro(str(e))
    return f"👁 Prévia de {proj} ligada (pasta {os.path.relpath(raiz, core.WORKSPACE)})."


def _previa_ligada():
    import site_previa
    return site_previa.previa_ligada()


def _url_previa(caminho="/"):
    import site_previa
    return site_previa.url_previa(caminho)


def pesquisar(tema, tipo="pesquisa"):
    proj = estado.ler()["projeto"]
    destino, prompt = (kb.prompt_tendencias if tipo == "tendencias" else kb.prompt_pesquisa)(tema)
    pool.de("_pesquisa").rodar(estado, prompt, False, lambda ev: publicar(ev, proj), cwd=kb.KB_DIR, usar_sessao=False,
                               projeto=proj)
    kb.sincronizar()
    if os.path.exists(destino):
        publicar({"tipo": "info", "texto": f"📚 Pesquisa salva na base de conhecimento: {os.path.relpath(destino, kb.KB_DIR)}"}, proj)


def site_no_painel(modo, arg="", paginas=None):
    """Prints/teste do site do projeto atual; o resultado aparece no chat com as imagens."""
    import site_previa
    proj = estado.ler()["projeto"]
    alvo = arg if arg.lower().startswith("http") and " " not in arg else None
    if modo == "print" and not paginas and not alvo:
        paginas = [p for p in arg.split() if p.startswith("/")] or None
    ok, saida, d = site_previa.rodar(modo, proj, alvo=alvo, paginas=paginas)
    if not d:
        publicar({"tipo": "erro", "texto": "Não consegui " + ("tirar os prints" if modo == "print" else "testar o site") +
                  ".\n" + saida[-1500:]}, proj)
        return
    texto = site_previa.resumo_teste(d) if modo == "testar" else f"📸 Prints de {proj} ({len(d.get('prints') or [])})"
    if modo == "testar" and not alvo and d.get("nota", 100) < 100:
        texto += "\n\n🛠 Para o Jarvis corrigir e conferir: /testar corrigir"
    publicar({"tipo": "info", "texto": texto, "prints": [x["arquivo"] for x in d.get("prints") or []],
              "previa": not alvo}, proj)


def iniciar(texto, veio_de_audio):
    import pessoal
    r_conf = pessoal.confirmacao(texto)  # "ok 123456": confirma no cofre (enviar e-mail etc.) sem passar pela IA
    if r_conf:
        publicar({"tipo": "usuario", "texto": texto})
        publicar({"tipo": "info", "texto": r_conf})
        return None
    if texto.split() and texto.split()[0].lower() == "/fable" and len(texto.split()) > 1:  # /fable <pedido>: este pedido usa o Fable
        import cerebro
        cerebro.marcar_fable(estado.ler()["projeto"])
        texto = texto.partition(" ")[2].strip()
    if texto.split() and texto.split()[0].lower() == "/pagina":  # atalho: criar uma página (skill criar-pagina)
        texto = "/jarvis:pagina" + texto[len(texto.split()[0]):]
    if texto.split() and texto.split()[0].lower() == "/planejar":  # atalho para o planejamento
        texto = "/jarvis:planejar" + texto[len(texto.split()[0]):]
    if texto.startswith("/"):
        resposta, acao = core.comando(estado, pool, texto)
        if resposta is not None:
            publicar({"tipo": "usuario", "texto": texto})
            publicar({"tipo": "info", "texto": resposta})
            if acao == "compactar":
                threading.Thread(target=rodar, args=("", False, True, estado.ler()["projeto"]), daemon=True).start()
            elif acao == "pesquisar":
                threading.Thread(target=pesquisar, args=(texto.partition(" ")[2].strip(),), daemon=True).start()
            elif acao == "tendencias":
                threading.Thread(target=pesquisar, args=(texto.partition(" ")[2].strip(), "tendencias"), daemon=True).start()
            elif acao == "ajudante":
                def _aj(pedido=texto.partition(" ")[2].strip()):
                    import ajudantes
                    ia, _, resto = pedido.partition(" ")
                    if ia.lower() not in ajudantes.PROVEDORES:
                        ia, resto = "auto", pedido
                    try:
                        r = ajudantes.perguntar(resto, ia=ia.lower())
                    except ajudantes.Recusado as e:
                        return publicar({"tipo": "erro", "texto": str(e)})
                    publicar({"tipo": "info" if r["ok"] else "erro",
                              "texto": (r["texto"] + (f"\n\n— {r['ia']} · {r['modelo']}" if r["ok"] else
                                        "\n" + "\n".join(r.get("tentativas", []))))})
                threading.Thread(target=_aj, daemon=True).start()
            elif acao == "piloto":
                import piloto
                proj = estado.ler()["projeto"]
                objetivo = texto.partition(" ")[2].strip()
                if objetivo.lower() == "continuar":
                    objetivo = (piloto.ler(proj) or {}).get("objetivo", "")

                def ao_fim(situacao, txt, d, proj=proj):
                    teste = d.get("teste") or {}
                    publicar({"tipo": "info", "texto": piloto.mensagem_final(proj, situacao, txt, d),
                              "prints": [x["arquivo"] for x in teste.get("prints") or []], "previa": True}, proj)
                ok, msg = piloto.iniciar(estado, pool, proj, objetivo,
                                         lambda t, proj=proj: publicar({"tipo": "info", "texto": t}, proj), ao_fim)
                publicar({"tipo": "info" if ok else "erro", "texto": msg}, proj)
            elif acao == "piloto_parar":
                import piloto
                piloto.parar(estado.ler()["projeto"], pool)
            elif acao == "site_previa":
                try:
                    msg = previa("iniciar")
                    url = _url_previa()
                    publicar({"tipo": "info", "texto": msg + (f"\n🌐 {url}" if url else "\nAbra pelo botão 👁.")})
                except projetos.Erro as e:
                    publicar({"tipo": "erro", "texto": str(e)})
            elif acao in ("site_print", "site_testar"):
                threading.Thread(target=site_no_painel, args=("print" if acao == "site_print" else "testar",
                                 texto.partition(" ")[2].strip()), daemon=True).start()
            elif acao == "site_corrigir":
                import site_previa
                return iniciar(site_previa.PROMPT_CORRIGIR, veio_de_audio)
            elif acao == "atendente":
                import atendente
                proj = estado.ler()["projeto"]
                arg_at = texto.partition(" ")[2].strip()
                m_at = re.match(r"^([12])\s+", arg_at)
                threading.Thread(target=atendente._seguro, args=(
                    atendente.conversar, arg_at[m_at.end():] if m_at else arg_at, int(m_at.group(1)) if m_at else 1,
                    "painel", lambda t, audio="": publicar({"tipo": "info", "texto": "📱 Juliana:\n\n" + t}, proj)),
                    daemon=True).start()
            elif acao in core.IAS_DIRETAS:
                proj = estado.ler()["projeto"]
                threading.Thread(target=core.rodar_ia, args=(acao, texto.partition(" ")[2].strip(), proj,
                                 lambda tipo, t: publicar({"tipo": tipo, "texto": t}, proj)), daemon=True).start()
            elif acao == "hermes":
                proj = estado.ler()["projeto"]
                threading.Thread(target=core.rodar_hermes, args=(texto.partition(" ")[2].strip(), proj,
                                 lambda tipo, t: publicar_hermes(tipo, t, proj)), daemon=True).start()
            return None
    est = estado.ler()
    if not est["projeto"]:
        return "Escolha um projeto primeiro."
    ok, motivo = pool.pode_iniciar(est["projeto"])
    if not ok:
        return motivo
    audio = est["audio"] == "sempre" or (est["audio"] == "auto" and veio_de_audio)
    publicar({"tipo": "usuario", "texto": texto, "projeto": est["projeto"]})
    threading.Thread(target=rodar, args=(texto, audio, False, est["projeto"]), daemon=True).start()
    return None


_PARAR = re.compile(r"^\W*(?:para|pare|parar|cancela|cancelar|interrompe|interromper|chega|espera|aguarda)\b", re.I)


def maos_livres_audio(caminho, aberta, modo="normal"):
    """Uma fala captada no modo mãos livres. modo: normal | tocando (ele está falando: você quer interromper)
    | trabalhando (ele está executando um pedido). Devolve {"acao": ..., "texto": ..., "sem": semelhança da voz}."""
    import voz_dono
    cfg = voz_dono.config()
    so_dono = bool(cfg["ligado"] and cfg.get("assinatura"))
    sem = None
    if so_dono:
        try:
            ok, sem = voz_dono.verificar(caminho)
        except Exception as e:  # noqa: BLE001 (se o reconhecimento falhar, segue sem ele)
            print("reconhecimento de voz falhou:", e, flush=True)
            ok = True
        if not ok:
            return {"acao": "outra_voz", "sem": sem}
    if modo == "tocando" and not cfg.get("interromper", True):
        return {"acao": "ignorar", "sem": sem}
    try:
        texto = core.transcrever(caminho, dica="Jarvis.")
    except Exception as e:  # noqa: BLE001
        print("erro na transcrição:", e, flush=True)
        return {"acao": "ignorar", "erro": "falha na transcrição", "sem": sem}
    # interromper a fala dele: com a sua voz reconhecida, qualquer frase sua; sem reconhecimento, só com "Jarvis, ..."
    acao, pedido = core.maos_livres(texto, aberta or (modo == "tocando" and so_dono))
    if modo == "trabalhando":  # ele está executando: só "Jarvis, para" (ou cancela/espera) faz efeito
        if acao == "pedido" and _PARAR.search(pedido) and len(pedido.split()) <= 5:
            pool.de(estado.ler()["projeto"]).parar()
            publicar({"tipo": "sistema", "texto": "⏹ Parado por voz."})
            return {"acao": "parou", "texto": pedido, "sem": sem}
        return {"acao": "ocupado" if acao in ("pedido", "chamou") else acao, "texto": pedido or texto, "sem": sem}
    if acao != "pedido":
        return {"acao": acao, "texto": texto, "sem": sem}
    if modo == "tocando":
        pedido = "(Interrompi sua fala para corrigir/acrescentar) " + pedido
    erro = iniciar(pedido, veio_de_audio=True)
    return {"acao": "pedido", "texto": pedido.replace("(Interrompi sua fala para corrigir/acrescentar) ", ""), "erro": erro,
            "sem": sem, "interrompeu": modo == "tocando"}


MANIFESTO = {
    "name": "Jarvis", "short_name": "Jarvis", "lang": "pt-BR", "start_url": "/?app=1", "scope": "/", "id": "/",
    "display": "standalone", "background_color": "#05090f", "theme_color": "#05090f",
    "description": "Seu Jarvis: projetos, agentes, Reginaldo, Juliana e servidores.",
    "icons": [{"src": "/static/icone-192.png", "sizes": "192x192", "type": "image/png"},
              {"src": "/static/icone-512.png", "sizes": "512x512", "type": "image/png"},
              {"src": "/static/icone-mask-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"}],
    "shortcuts": [{"name": "Reginaldo", "short_name": "Reginaldo", "url": "/#reginaldo", "icons": [{"src": "/static/icone-192.png", "sizes": "192x192"}]},
                  {"name": "Estúdio YouTube", "short_name": "YouTube", "url": "/youtube", "icons": [{"src": "/static/icone-192.png", "sizes": "192x192"}]},
                  {"name": "Servidores", "short_name": "Servidores", "url": "/#servidores", "icons": [{"src": "/static/icone-192.png", "sizes": "192x192"}]},
                  {"name": "Escritório", "short_name": "Escritório", "url": "/escritorio", "icons": [{"src": "/static/icone-192.png", "sizes": "192x192"}]}],
    # compartilhar do celular (foto, vídeo, PDF, link) direto para o Jarvis
    "share_target": {"action": "/compartilhar", "method": "POST", "enctype": "multipart/form-data",
                     "params": {"title": "titulo", "text": "texto", "url": "link",
                                "files": [{"name": "arquivos", "accept": ["image/*", "video/*", "application/pdf", "audio/*"]}]}},
}
SERVICE_WORKER = """// Jarvis: só o necessário para instalar como app. Não guarda dados da API (tudo sempre vem do servidor).
self.addEventListener('install', e => self.skipWaiting());
self.addEventListener('activate', e => e.waitUntil(self.clients.claim()));
self.addEventListener('fetch', e => {
  if (e.request.mode !== 'navigate') return;
  e.respondWith(fetch(e.request).catch(() => new Response(
    '<meta charset=utf-8><meta name=viewport content="width=device-width"><body style="background:#05090f;color:#d6f1ff;font:16px system-ui;padding:30px">' +
    '<h2>Sem conexão com o Jarvis</h2><p>Confira a internet e o Tailscale do celular, e tente de novo.</p></body>',
    {headers: {'Content-Type': 'text/html; charset=utf-8'}})));
});
"""


def _compartilhado(handler):
    """Recebe o que foi compartilhado do celular (share target) e abre o painel com os anexos prontos para enviar."""
    import anexos
    import email.policy
    from email.parser import BytesParser
    tam = int(handler.headers.get("Content-Length") or 0)
    if tam > 200 * 1024 * 1024:
        return None, "maior que 200 MB"
    corpo = handler.rfile.read(tam)
    msg = BytesParser(policy=email.policy.default).parsebytes(b"Content-Type: " + (handler.headers.get("Content-Type") or "").encode() + b"\r\n\r\n" + corpo)
    textos, lista = [], []
    for parte in msg.iter_parts() if msg.is_multipart() else []:
        nome_campo = parte.get_param("name", header="content-disposition")
        arq = parte.get_filename()
        dado = parte.get_payload(decode=True) or b""
        if arq and dado:
            import io
            caminho = anexos.receber(arq, io.BytesIO(dado).read, len(dado))
            lista.append({"arquivo": os.path.basename(caminho), "tipo": anexos.tipo(caminho), "nome": os.path.basename(arq)[:80]})
        elif nome_campo in ("titulo", "texto", "link") and dado.strip():
            textos.append(dado.decode("utf-8", "replace").strip())
    return {"anexos": lista, "texto": "\n".join(dict.fromkeys(textos))[:2000]}, None


def iniciar_com_anexos(texto, nomes, veio_de_audio=False):
    """Mensagem do painel com imagens/vídeos: prepara os anexos (quadros e fala do vídeo) e roda."""
    import anexos
    caminhos = [os.path.join(anexos.DIR, os.path.basename(str(n))) for n in nomes][:20]
    caminhos = [c for c in caminhos if anexos.valido(c)]
    if not caminhos:
        return "Os anexos não foram encontrados (mande de novo)."
    est = estado.ler()
    if not est["projeto"]:
        return "Escolha um projeto primeiro."
    ok, motivo = pool.pode_iniciar(est["projeto"])
    if not ok:
        return motivo
    proj = est["projeto"]
    publicar({"tipo": "usuario", "texto": texto or "(sem texto: analise os anexos)", "projeto": proj,
              "anexos": [{"n": os.path.basename(c), "tipo": anexos.tipo(c)} for c in caminhos]})

    def _trabalho():
        try:
            pedido = anexos.montar_pedido(texto, caminhos, "painel",
                                          avisar=lambda t: publicar({"tipo": "info", "texto": t}, proj))
        except Exception as e:  # noqa: BLE001
            publicar({"tipo": "erro", "texto": f"Não consegui preparar o anexo: {type(e).__name__}: {str(e)[:200]}"}, proj)
            return
        audio = est["audio"] == "sempre" or (est["audio"] == "auto" and veio_de_audio)
        rodar(pedido, audio, False, proj)
    threading.Thread(target=_trabalho, daemon=True).start()
    return None


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):  # silencioso
        pass

    # -- utilidades
    def _json(self, obj, code=200):
        dados = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(dados)))
        self.end_headers()
        self.wfile.write(dados)

    def _corpo(self):
        n = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(n) if n else b""

    def _logado(self):
        c = SimpleCookie(self.headers.get("Cookie", ""))
        return "jarvis" in c and c["jarvis"].value in tokens

    def _bytes(self, dados, tipo, cache="max-age=3600"):
        self.send_response(200)
        self.send_header("Content-Type", tipo)
        self.send_header("Cache-Control", cache)
        self.send_header("Content-Length", str(len(dados)))
        self.end_headers()
        self.wfile.write(dados)

    def _arquivo(self, caminho, tipo=None):
        """Arquivo grande (vídeo/áudio) em pedaços, com Range (para o player poder avançar)."""
        import mimetypes
        tipo = tipo or mimetypes.guess_type(caminho)[0] or "application/octet-stream"
        html = caminho.lower().endswith((".html", ".htm", ".svg"))
        if html:  # modelo de layout: abre como página, mas sem script nenhum (CSP) e só com arquivos do próprio painel
            tipo = "image/svg+xml" if caminho.lower().endswith(".svg") else "text/html; charset=utf-8"
        elif tipo.startswith("text/") or caminho.endswith((".md", ".srt", ".txt", ".json")):
            tipo = "text/plain; charset=utf-8"  # texto sempre como texto puro
        tam = os.path.getsize(caminho)
        ini, fim = 0, tam - 1
        faixa = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range") or "")
        if faixa and tam:
            a, b = faixa.groups()
            if a:
                ini, fim = int(a), min(int(b) if b else tam - 1, tam - 1)
            elif b:
                ini = max(0, tam - int(b))
            if ini > fim:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{tam}")
                self.end_headers()
                return
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {ini}-{fim}/{tam}")
        else:
            self.send_response(200)
        self.send_header("Content-Type", tipo)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Cache-Control", "private, no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        if html:
            self.send_header("Content-Security-Policy", "default-src 'self' data:; script-src 'none'; object-src 'none'; "
                             "style-src 'self' 'unsafe-inline' data: https://fonts.googleapis.com; "
                             "font-src 'self' data: https://fonts.gstatic.com; img-src 'self' data: blob:; "
                             "media-src 'self' data: blob:; base-uri 'none'; form-action 'none'; frame-ancestors 'self'")
        self.send_header("Content-Length", str(fim - ini + 1 if tam else 0))
        self.end_headers()
        with open(caminho, "rb") as f:
            f.seek(ini)
            falta = fim - ini + 1 if tam else 0
            while falta > 0:
                b = f.read(min(1 << 16, falta))
                if not b:
                    break
                try:
                    self.wfile.write(b)
                except (BrokenPipeError, ConnectionResetError):
                    return
                falta -= len(b)

    def _html(self, html, code=200):
        dados = html.encode()
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(dados)))
        self.end_headers()
        self.wfile.write(dados)

    def _senha_ok(self, dados):
        return senha_confere(dados.get("senha"))

    def _chatgpt_post(self, acao, dados):
        import chatgpt
        import chaves
        if acao == "config":
            atual = chatgpt.config()
            try:
                url_nova = chatgpt.validar_url(dados["url"]) if "url" in dados else None
            except ValueError as e:
                return self._json({"erro": str(e)}, 400)
            muda_url = url_nova is not None and (url_nova if url_nova != chatgpt.URL_PADRAO else "") != atual["url"]
            chave = str(dados.get("chave") or "").strip()
            if (muda_url or chave) and not self._senha_ok(dados):  # endereço e chave: pede a senha do painel de novo
                return self._json({"erro": ERRO_SENHA}, 403)
            try:
                if chave:  # a chave primeiro: se ela for recusada, nada é salvo (nem o endereço)
                    chaves.definir(chatgpt.ENV_CHAVE, chave)
                _, mudou = chatgpt.salvar_config(dados)
                if mudou and not chave:  # endereço novo sem chave junto: a chave antiga não segue para outro servidor
                    chaves.remover(chatgpt.ENV_CHAVE)
            except ValueError as e:
                return self._json({"erro": "não salvei: " + str(e)}, 400)
            if mudou or chave:
                try:
                    rotinas.avisar_telegram("🎨 ChatGPT alterado pelo painel: " + ", ".join(
                        x for x in (f"endereço → {chatgpt.base()}" if mudou else "",
                                    f"chave nova (final {chave[-4:]})" if chave else
                                    ("chave apagada (cole de novo)" if mudou else "")) if x))
                except Exception:  # noqa: BLE001
                    pass
            return self._json({"ok": True, "config": chatgpt.publico()})
        if acao == "testar":
            return self._json(chatgpt.testar())
        if acao == "falar":
            t = str(dados.get("texto") or "").strip()[:4000]
            if not t:
                return self._json({"ok": False, "erro": "escreva o pedido"}, 400)
            ok = chatgpt.em_segundo_plano(t, "painel")
            return self._json({"ok": ok, "erro": None if ok else "ele ainda está terminando o pedido anterior"})
        it = chatgpt.item(str(dados.get("id") or ""))
        if not it:
            return self._json({"ok": False, "erro": "item não encontrado"}, 404)
        if acao == "apagar":
            chatgpt.apagar(it["id"])
            return self._json({"ok": True})
        if acao == "telegram":
            ok = (rotinas.avisar_telegram_video if it["tipo"] == "video" else rotinas.avisar_telegram_foto)(
                it["arquivo"], "🎨 " + it["prompt"][:900])
            return self._json({"ok": bool(ok), "erro": None if ok else "não consegui mandar (Telegram configurado?)"})
        if acao == "animar":
            if it["tipo"] != "imagem":
                return self._json({"ok": False, "erro": "só dá para animar imagem"}, 400)
            if chatgpt.ocupado():
                return self._json({"ok": False, "erro": "o ChatGPT está ocupado; tente em instantes"})
            fmt = "horizontal" if dados.get("formato") == "horizontal" else "vertical"

            def rodar_animar():
                chatgpt._ocupado.update(ate=time.time() + 600, acao="animando a imagem")
                try:
                    chatgpt.animar(it["arquivo"], fmt, int(dados.get("segundos") or 8), "painel", it["prompt"])
                except Exception as e:  # noqa: BLE001
                    chatgpt._anotar("chatgpt", f"⚠ não consegui animar: {str(e)[:200]}", "painel")
                finally:
                    chatgpt._ocupado.update(ate=0, acao="")
            threading.Thread(target=rodar_animar, daemon=True).start()
            return self._json({"ok": True})
        return self._json({"erro": "ação desconhecida"}, 404)

    def _youtube_post(self, acao, dados):
        import youtube as yt
        pid, eid = str(dados.get("producao") or ""), str(dados.get("etapa") or "")
        try:
            if acao == "falar":
                if pid == "auto":  # pela Empresa: a produção citada na fala (ou a única em andamento)
                    try:
                        import reuniao
                        pid = reuniao._producao_citada(str(dados.get("texto") or ""))
                    except Exception:  # noqa: BLE001
                        pid = ""
                origem = "empresa" if dados.get("origem") == "empresa" else "painel"
                m = yt.falar(dados.get("membro"), dados.get("texto"), pid, origem, dados.get("anexos") or [])
                return self._json({"ok": True, "nome": m["nome"]})
            if acao == "membro":
                return self._json({"ok": True, "membro": yt.salvar_membro(dados)})
            if acao == "membro_remover":
                yt.remover_membro(str(dados.get("id") or ""))
                return self._json({"ok": True})
            if acao == "nova":
                return self._json({"ok": True, "producao": yt.nova_producao(dados.get("titulo"), dados.get("formato"),
                                                                            dados.get("ideia"), "painel",
                                                                            canal_id=str(dados.get("canal") or "") or None)})
            if acao == "canal":
                return self._json({"ok": True, "canal": yt.salvar_canal(dados), "canais": yt.canais()})
            if acao == "apagar":
                yt.apagar_producao(pid)
                return self._json({"ok": True})
            if acao == "iniciar":
                yt.iniciar_etapa(pid, eid, str(dados.get("texto") or "")[:3000])
                return self._json({"ok": True})
            if acao == "aprovar":
                prox = yt.aprovar(pid, eid, str(dados.get("texto") or ""), dados.get("seguir", True) is not False)
                return self._json({"ok": True, "proxima": prox["nome"] if prox else None})
            if acao == "ajustar":
                yt.ajustar(pid, eid, str(dados.get("texto") or "")[:3000])
                return self._json({"ok": True})
            if acao == "reabrir":
                yt.reabrir(pid, eid)
                return self._json({"ok": True})
            if acao == "readequar":
                yt.readequar(pid, eid, str(dados.get("texto") or "")[:3000], "dono", confirmado=True)
                return self._json({"ok": True})
            if acao == "esquecer":
                yt.esquecer(pid, dados.get("indice", -1))
                return self._json({"ok": True})
            if acao == "plano_decidir":
                yt.decidir_plano(pid, eid, bool(dados.get("ok")), str(dados.get("texto") or "")[:2000])
                return self._json({"ok": True})
            if acao == "readequar_decidir":
                yt.readequar_decidir(pid, eid, bool(dados.get("pode")))
                return self._json({"ok": True})
            if acao == "versoes":
                return self._json({"ok": True, "versoes": yt.versoes(pid, eid)})
            if acao == "restaurar":
                yt.restaurar_versao(pid, eid, str(dados.get("versao") or ""))
                return self._json({"ok": True})
            if acao == "ok_mudanca":
                yt.ok_mudanca(pid, eid, "dono")
                return self._json({"ok": True})
            if acao == "mudanca":
                return self._json({"ok": True, "afetadas": [e["id"] for e in yt.propagar(
                    pid, eid, str(dados.get("texto") or "mudança feita pelo dono")[:600], "dono")]})
            if acao == "prompt_gerar":
                yt.gerar_prompt(str(dados.get("id") or ""), str(dados.get("objetivo") or "")[:1500],
                                lambda m, t: yt._avisar(f"✨ O Jarvis escreveu um papel novo para {m['nome']}. Revise e "
                                                        "aplique no Estúdio (⚙️ do agente).") if t else None)
                return self._json({"ok": True})
            if acao == "prompt_aplicar":
                return self._json({"ok": True, "membro": yt.aplicar_proposta(str(dados.get("id") or ""))})
            if acao == "aprendizados":
                yt.salvar_aprendizados(str(dados.get("id") or ""), str(dados.get("texto") or ""))
                return self._json({"ok": True})
            if acao == "marca":
                cn = str(dados.get("canal") or "") or None
                yt.salvar_marca(str(dados.get("texto") or ""), cn)
                return self._json({"ok": True, "marca": yt.marca(cn)})
            if acao == "marca_apagar":
                cn = str(dados.get("canal") or "") or None
                yt.apagar_da_marca(str(dados.get("arquivo") or ""), cn)
                return self._json({"ok": True, "marca": yt.marca(cn)})
            if acao == "publicado":
                return self._json({"ok": True, "publicado": yt.marcar_publicado(pid, dados.get("url"))})
            if acao == "promover":
                return self._json({"ok": True, "copiados": yt.promover_layout(pid),
                                   "marca": yt.marca(yt.producao(pid).get("canal"))})
            if acao == "testar_canva":
                return self._json({"ok": True, "texto": yt.testar_canva()})
            if acao == "estudio_config":
                return self._json({"ok": True, "config": yt.salvar_config_estudio(dados)})
            if acao == "clipes_config":
                import clipes
                return self._json({"ok": True, "config": clipes.salvar_config(dados)})
            if acao == "clipe":  # gerar, refazer ou editar um clipe pelo painel (fica em segundo plano)
                import clipes
                p = yt.producao(pid)
                pasta = yt._caminho(pid)

                def dentro(rel):
                    if not rel:
                        return None
                    real = os.path.realpath(os.path.join(pasta, str(rel)))
                    if not real.startswith(os.path.realpath(pasta) + os.sep) or not os.path.isfile(real):
                        raise yt.Erro("arquivo não encontrado na produção")
                    return real
                texto = str(dados.get("texto") or "").strip()[:6000]
                if not texto:
                    raise yt.Erro("descreva o clipe (ou o que mudar)")

                def pronto(saida, meta, erro):
                    if erro:
                        yt._avisar(f"🎥 O clipe de “{p['titulo']}” falhou: {str(erro)[:300]}")
                        return
                    try:
                        yt.previa("editor", pid, [saida],
                                  f"🎥 Clipe pedido por você no painel: {meta['prompt'][:300]} ({meta['modelo']})", "painel")
                    except yt.Erro:
                        pass
                tid = clipes.em_segundo_plano(pid, pasta, texto, p.get("formato", "horizontal"),
                                              dentro(dados.get("quadro")), dentro(dados.get("editar")),
                                              dados.get("segundos"), dados.get("motor") or None, pronto)
                return self._json({"ok": True, "tarefa": tid})
        except (yt.Erro, ValueError) as e:
            return self._json({"ok": False, "erro": str(e)}, 400)
        except Exception as e:  # noqa: BLE001  (clipes.Erro e afins)
            return self._json({"ok": False, "erro": str(e)[:300]}, 400)
        return self._json({"erro": "ação desconhecida"}, 404)

    def _instagram_post(self, acao, dados):
        if acao in ("conectar", "desconectar") and not self._senha_ok(dados):
            return self._json({"erro": ERRO_SENHA}, 403)
        try:
            if acao == "conectar":
                r = instagram.conectar(dados.get("token"))
                try:
                    rotinas.avisar_telegram(f"📸 Instagram conectado pelo painel: @{r['usuario']} ({r['tipo_conta']})")
                except Exception:  # noqa: BLE001
                    pass
                return self._json({"ok": True, **r})
            if acao == "desconectar":
                instagram.desconectar()
                return self._json({"ok": True, **instagram.publico()})
            if acao == "config":
                return self._json({"ok": True, **instagram.salvar_config(dados)})
            if acao == "testar_publico":
                return self._json(instagram.testar_publico())
            if acao == "limite":
                return self._json({"ok": True, **instagram.limite()})
        except (ValueError, instagram.Erro) as e:
            return self._json({"ok": False, "erro": str(e)[:300]}, 400)
        if acao in ("publicar", "jogos"):
            if instagram.ocupado():
                return self._json({"ok": False, "erro": "já estou publicando outra coisa; espere terminar"})
            arquivos = []
            if acao == "publicar":
                import chatgpt
                for gid in (dados.get("ids") or [])[:10]:
                    it = chatgpt.item(str(gid))
                    if it:
                        arquivos.append(it["arquivo"])
                if not arquivos:
                    return self._json({"ok": False, "erro": "escolha o que publicar"}, 400)
            legenda = str(dados.get("legenda") or "")[:2200]

            def rodar_pub():
                try:
                    if acao == "jogos":
                        r = instagram.publicar_jogos(forcar=True)
                    else:
                        reg = instagram.publicar(arquivos, legenda, ia=dados.get("ia", True) is not False)
                        r = f"✅ publicado: {reg.get('link') or reg['id']}"
                except Exception as e:  # noqa: BLE001
                    r = f"❌ {str(e)[:250]}"
                with instagram._trava:
                    c = instagram._ler()
                    c["historico"] = (c["historico"] + [{"quando": time.strftime("%Y-%m-%d %H:%M"), "aviso": r}])[-100:] \
                        if r.startswith("❌") or acao == "jogos" else c["historico"]
                    instagram._gravar(c)
                try:
                    rotinas.avisar_telegram(f"📸 Instagram: {r}")
                except Exception:  # noqa: BLE001
                    pass
            instagram._ocupado.update(ate=time.time() + 60, acao="preparando")
            threading.Thread(target=rodar_pub, daemon=True).start()
            return self._json({"ok": True})
        return self._json({"erro": "ação desconhecida"}, 404)

    # -- rotas
    def _linha(self, url):
        return urllib.parse.parse_qs(url.query).get("linha", ["1"])[0]

    def do_GET(self):
        url = urllib.parse.urlparse(self.path)
        atendimento, vigia_whatsapp, atend_config = linhas.modulos(self._linha(url))  # número do WhatsApp (?linha=2)
        if self._linha(url) in [str(x) for x in linhas.EXTRAS] and not linhas.ativa(self._linha(url)) and url.path.startswith(("/api/whatsapp", "/api/atendimento")):
            return self._json({"erro": f"O número {self._linha(url)} não está ligado neste serviço. Na VPS: "
                                       + linhas.script(self._linha(url))
                                       + " e reinicie o painel."}, 409)
        if url.path == "/":
            return self._html(HTML if self._logado() else LOGIN)
        if url.path == "/manifest.webmanifest":  # app no celular (PWA): instalar na tela inicial
            return self._bytes(json.dumps(MANIFESTO, ensure_ascii=False).encode(), "application/manifest+json")
        if url.path == "/sw.js":
            return self._bytes(SERVICE_WORKER.encode(), "text/javascript", cache="no-cache")
        if url.path.startswith("/static/"):
            nome = os.path.basename(url.path)
            caminho = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", nome)
            if not nome.endswith((".jpg", ".png")) or not os.path.isfile(caminho):
                return self._json({"erro": "não encontrado"}, 404)
            with open(caminho, "rb") as f:
                dados = f.read()
            self.send_response(200)
            self.send_header("Content-Type", "image/png" if nome.endswith(".png") else "image/jpeg")
            self.send_header("Cache-Control", "max-age=86400")
            self.send_header("Content-Length", str(len(dados)))
            self.end_headers()
            return self.wfile.write(dados)
        if not self._logado():
            return self._json({"erro": "login"}, 401)
        if url.path == "/api/cerebro":
            import cerebro
            return self._json({**cerebro.ler(), "falhas": cerebro.falhas(estado.ler()["projeto"])})
        if url.path == "/api/navegador/kit":  # atalho do Chrome do Jarvis para o Windows (zip)
            import io
            import zipfile
            pasta = next((p for p in ("/opt/jarvis/pc-windows",
                                      os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "pc-windows"))
                          if os.path.isdir(p)), None)
            if not pasta:
                return self._json({"erro": "kit não encontrado"}, 404)
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
                for n in sorted(os.listdir(pasta)):
                    z.write(os.path.join(pasta, n), "Chrome-do-Jarvis/" + n)
            dados_zip = buf.getvalue()
            self.send_response(200)
            self.send_header("Content-Type", "application/zip")
            self.send_header("Content-Disposition", 'attachment; filename="Chrome-do-Jarvis.zip"')
            self.send_header("Content-Length", str(len(dados_zip)))
            self.end_headers()
            self.wfile.write(dados_zip)
            return
        if url.path == "/api/chaves":  # central de chaves: só o final de cada uma
            import chaves
            import elevenlabs
            import filmes
            extra = [{"env": "ELEVENLABS", "nome": "ElevenLabs (voz do atendimento)", "grupo": "Voz e vídeo",
                      "final": elevenlabs.publico()["token"], "configurada": bool(elevenlabs.config()["token"]),
                      "origem": "painel", "onde": "elevenlabs.io/app/settings/api-keys", "testavel": False,
                      "secao": "WhatsApp → 🔊 Respostas em áudio"},
                     {"env": "TMDB", "nome": "TMDB (vídeos de filmes e séries)", "grupo": "Voz e vídeo",
                      "final": filmes.mascarado() if hasattr(filmes, "mascarado") else "",
                      "configurada": bool(filmes.token()), "origem": "painel", "onde": "themoviedb.org/settings/api",
                      "testavel": False, "secao": "🎬 Filmes"}]
            q = urllib.parse.parse_qs(url.query)
            return self._json({"chaves": chaves.lista() + extra, "historico": chaves.historico(),
                               "conexoes": chaves.conexoes() if q.get("conexoes") else None})
        if url.path == "/api/atendente/voz":
            import atendente
            q = urllib.parse.parse_qs(url.query)
            cam = atendente.arquivo_voz(self._linha(url), q.get("n", [""])[0])
            if not cam:
                return self._json({"erro": "não encontrado"}, 404)
            with open(cam, "rb") as f:
                dados_v = f.read()
            self.send_response(200)
            self.send_header("Content-Type", "audio/mpeg")
            self.send_header("Content-Length", str(len(dados_v)))
            self.end_headers()
            self.wfile.write(dados_v)
            return
        if url.path == "/api/atendente":
            import atendente
            n = self._linha(url)
            at = atendente.at_linha(n)
            p = atendente.pendente(at)
            return self._json({"mensagens": atendente.historico_chat(at), "ocupado": atendente.ocupado(n),
                               "pendente": ({"motivo": p["motivo"], "qual": p["qual"], "quando": p["quando"]} if p else None),
                               "procedimentos": atendente.ler_proc(at)})
        if url.path == "/api/jogos/destaques":  # ⭐ fotos reais dos destaques por time
            import destaques
            import jogos
            n = urllib.parse.parse_qs(url.query).get("ver", [""])[0]
            if n:
                r = destaques.de(n)
                if not r:
                    return self._json({"erro": "não encontrado"}, 404)
                with open(r["foto"], "rb") as f:
                    dados_img = f.read()
                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.send_header("Content-Length", str(len(dados_img)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(dados_img)
                return
            hoje = jogos.do_dia() or {}
            times = []
            for j in (hoje.get("jogos") or [])[:12]:
                for k in ("casa", "fora"):
                    if j.get(k) and j[k] not in times:
                        times.append(j[k])
            destaque = ((hoje.get("jogos") or [None])[0]) or {}
            return self._json({"destaques": destaques.lista(), "times_hoje": times,
                               "jogo_destaque": f"{destaque.get('casa', '')} x {destaque.get('fora', '')}" if destaque else "",
                               "ligado": jogos.config().get("destaques_reais", True),
                               "prompt_extra": jogos.config().get("arte_prompt_extra", ""),
                               "auto": jogos.config().get("destaques_auto", True)})
        if url.path == "/api/jogos/uniformes":
            import jogos
            import jogos_arte
            n = urllib.parse.parse_qs(url.query).get("ver", [""])[0]
            if n:
                cam = os.path.join(jogos.DIR, jogos_arte.UNIFORMES, jogos_arte._slug_time(n) + ".jpg")
                if not os.path.exists(cam):
                    return self._json({"erro": "não encontrado"}, 404)
                with open(cam, "rb") as f:
                    dados_img = f.read()
                self.send_response(200)
                self.send_header("Content-Type", "image/jpeg")
                self.send_header("Content-Length", str(len(dados_img)))
                self.end_headers()
                self.wfile.write(dados_img)
                return
            return self._json({"uniformes": jogos_arte.uniformes(jogos.DIR), "descricoes": jogos_arte.descricoes()})
        if url.path == "/api/voz":  # voz do atendimento (ElevenLabs): chave só mascarada
            import elevenlabs
            r = elevenlabs.publico()
            if elevenlabs.config()["token"]:
                try:
                    r["vozes"] = elevenlabs.vozes()
                except Exception as e:  # noqa: BLE001
                    r["vozes"], r["erro_vozes"] = [], str(e)[:200]
            return self._json(r)
        if url.path == "/api/anexo/ver":  # miniatura/arquivo de um anexo enviado (só da pasta de anexos)
            import anexos
            import mimetypes
            caminho = os.path.join(anexos.DIR, os.path.basename(urllib.parse.parse_qs(url.query).get("n", [""])[0]))
            if not anexos.valido(caminho):
                return self._json({"erro": "não encontrado"}, 404)
            tamanho = os.path.getsize(caminho)
            self.send_response(200)
            self.send_header("Content-Type", mimetypes.guess_type(caminho)[0] or "application/octet-stream")
            self.send_header("Content-Length", str(tamanho))
            self.send_header("Cache-Control", "private, max-age=86400")
            self.end_headers()
            with open(caminho, "rb") as f:
                shutil.copyfileobj(f, self.wfile)
            return
        if url.path == "/api/filmes":
            import filmes
            res = filmes.TRABALHO.get("resultado") or filmes.ultimo()
            return self._json({"config": filmes.config(), "token": filmes.mascarado(),
                               "trabalho": {k: filmes.TRABALHO[k] for k in ("rodando", "etapa", "erro", "titulo")},
                               "resultado": {"titulo": res["titulo"], "ano": res["ano"], "formatos": list(res["videos"]),
                                             "trailer_link": res.get("trailer_link", ""), "com_trailer": res.get("com_trailer")}
                               if res else None})
        if url.path == "/api/filmes/arquivo":
            import filmes
            q = urllib.parse.parse_qs(url.query)
            res = filmes.TRABALHO.get("resultado") or filmes.ultimo() or {}
            f = q.get("f", ["vertical"])[0]
            cam = (res.get("imagens") if q.get("img") else res.get("videos") or {}).get(f, "") if res else ""
            if not cam or not os.path.exists(cam) or not os.path.realpath(cam).startswith(os.path.realpath(filmes.DIR)):
                return self._json({"erro": "sem arquivo"}, 404)
            dados_arq = open(cam, "rb").read()
            self.send_response(200)
            self.send_header("Content-Type", "image/png" if cam.endswith(".png") else "video/mp4")
            if "baixar" in q:
                self.send_header("Content-Disposition", f'attachment; filename="{os.path.basename(cam)}"')
            self.send_header("Content-Length", str(len(dados_arq)))
            self.end_headers()
            return self.wfile.write(dados_arq)
        if url.path == "/api/estado":
            est = estado.ler()
            return self._json({"projeto": est["projeto"], "projetos": core.listar_projetos(),
                               "audio": est["audio"], "agentes": est["agentes"],
                               "ocupado": pool.de(est["projeto"]).ocupado, "pedido": pool.de(est["projeto"]).pedido,
                               "rodando": pool.resumo(), "limite": pool.limite,
                               "previa": _previa_ligada(), "porta_previa": PORTA_PREVIA,
                               "previa_url": _url_previa()})
        if url.path in ("/api/github/repos", "/api/github/status"):
            try:
                if url.path.endswith("repos"):
                    return self._json({"repos": projetos.gh_repos()})
                proj = estado.ler()["projeto"]
                return self._json(projetos.status(proj) if proj else {"git": False, "gh": projetos.gh_ok()})
            except projetos.Erro as e:
                return self._json({"erro": str(e)}, 400)
        if url.path.startswith("/api/kb/"):
            q = urllib.parse.parse_qs(url.query)
            try:
                if url.path == "/api/kb/recentes":
                    return self._json({"notas": kb.recentes(q.get("tipo", [None])[0], 40)})
                if url.path == "/api/kb/buscar":
                    return self._json({"notas": kb.buscar(q.get("q", [""])[0], 20)})
                if url.path == "/api/kb/ler":
                    return self._json({"texto": kb.ler(q.get("c", [""])[0])})
            except projetos.Erro as e:
                return self._json({"erro": str(e)}, 400)
        if url.path == "/api/modelos/video":  # modelos do gateway que parecem gerar vídeo (sugestões no painel)
            g = core.modelos_gateway()
            ids = [m["id"] for m in g.get("modelos", [])]
            video = [i for i in ids if re.search(r"video|veo|sora|omni|kling|runway|gen-?4|wan|hailuo|seedance|luma|ray|pika|hunyuan", i, re.I)]
            return self._json({"ok": g.get("ok"), "erro": g.get("erro", ""), "video": video, "todos": ids[:300]})
        if url.path == "/api/modelos":
            forcar = urllib.parse.parse_qs(url.query).get("atualizar", [""])[0] == "1"
            return self._json({"texto": core.texto_modelos_gateway(forcar)})
        if url.path == "/api/whatsapp":
            v = vigia_whatsapp._ler()
            return self._json({"whatsapp": atendimento.status_whatsapp(), "atendimento": atendimento.resumo(),
                               "vigia": {"ligado": v.get("ligado", True), "ultimo": v.get("ultimo"),
                                         "min": vigia_whatsapp.INTERVALO // 60},
                               "linhas": [{"n": n, "nome": linhas.nome(n)} for n in linhas.lista()],
                               "bloqueados": atendimento.bloqueados()})
        if url.path == "/api/whatsapp/qr":
            try:
                png = atendimento.qr_png()
            except Exception as e:  # noqa: BLE001
                return self._json({"erro": f"QR indisponível ({type(e).__name__})"}, 404)
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(png)))
            self.end_headers()
            return self.wfile.write(png)
        if url.path == "/api/jogos":
            import jogos
            d = jogos.do_dia() or {}
            return self._json({"config": jogos.config(), "ligas": jogos.LIGAS, "ligas_int": jogos.INTERNACIONAIS, "dia": d.get("dia"), "texto": d.get("texto", ""),
                               "imagens": len(d.get("imagens") or []), "total": len(d.get("jogos") or []),
                               "gerado": d.get("gerado"), "canais_pesquisados": d.get("canais_pesquisados", 0),
                               "estilo": d.get("estilo", "simples"), "arte": d.get("arte", ""),
                               "avisos": [a for a in d.get("avisos") or [] if "arte com IA" in a or "vídeo" in a],
                               "video": bool(d.get("video") and os.path.exists(d["video"])), "video_fundo": d.get("video_fundo", ""),
                               "video_gasto": __import__("jogos_video").gasto_mes(jogos.DIR),
                               "video_tv": bool(d.get("video_tv") and os.path.exists(d["video_tv"])),
                               "imagens_tv": len(d.get("imagens_tv") or []), "video_som": d.get("video_som", ""),
                               "musica": bool(__import__("jogos_video").musica(jogos.DIR)),
                               "alertas": __import__("jogos_alertas").publico()})
        if url.path == "/api/site":
            import site_previa
            proj = estado.ler()["projeto"]
            d = site_previa.ultima(proj) or {}
            t = site_previa.ultima(proj, arquivo="ultimo-teste.json") or {}
            return self._json({"projeto": proj, "rodando": site_previa.ocupado(proj),
                               "quando": site_previa.quando(d) if d else "", "prints": d.get("prints") or [],
                               "teste_quando": site_previa.quando(t) if t else "", "nota": t.get("nota"),
                               "contagem": t.get("contagem"), "relatorio": t.get("relatorio_texto", "")})
        if url.path == "/api/site/arquivo":
            import site_previa
            q = urllib.parse.parse_qs(url.query)
            proj = (q.get("projeto") or [estado.ler()["projeto"]])[0]
            if proj not in core.listar_projetos():
                return self._json({"erro": "projeto"}, 404)
            cam = site_previa.seguro(proj, (q.get("c") or [""])[0])
            if not cam or not cam.lower().endswith(".png"):
                return self._json({"erro": "sem imagem"}, 404)
            png = open(cam, "rb").read()
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Cache-Control", "private, max-age=86400")
            self.send_header("Content-Length", str(len(png)))
            self.end_headers()
            return self.wfile.write(png)
        if url.path == "/api/jogos/video":
            import jogos
            q = urllib.parse.parse_qs(url.query)
            dd = jogos.do_dia() or {}
            cam = dd.get("video_tv" if q.get("f", [""])[0] == "tv" else "video") or ""
            if q.get("f", [""])[0] == "musica":
                cam = __import__("jogos_video").musica(jogos.DIR) or ""
            if q.get("f", [""])[0] == "tvimg":
                try:
                    cam = (dd.get("imagens_tv") or [])[int(q.get("n", ["1"])[0]) - 1]
                except (ValueError, IndexError):
                    cam = ""
            if not cam or not os.path.exists(cam):
                return self._json({"erro": "sem vídeo"}, 404)
            mp4 = open(cam, "rb").read()
            self.send_response(200)
            self.send_header("Content-Type", "image/png" if cam.endswith(".png") else ("audio/mp4" if cam.endswith(".m4a") else "video/mp4"))
            if "baixar" in q:
                self.send_header("Content-Disposition", f'attachment; filename="{os.path.basename(cam)}"')
            self.send_header("Cache-Control", "private, max-age=3600")
            self.send_header("Content-Length", str(len(mp4)))
            self.end_headers()
            return self.wfile.write(mp4)
        if url.path == "/api/jogos/imagem":
            import jogos
            d = jogos.do_dia() or {}
            try:
                n = int(urllib.parse.parse_qs(url.query).get("n", ["1"])[0])
                cam = (d.get("imagens") or [])[n - 1]
                png = open(cam, "rb").read()
            except (ValueError, IndexError, OSError):
                return self._json({"erro": "sem imagem"}, 404)
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(png)))
            self.end_headers()
            return self.wfile.write(png)
        if url.path == "/api/whatsapp/grupos":  # grupos em que este número recebeu mensagem (para o grupo do Reginaldo)
            return self._json({"grupos": atendimento.grupos_vistos()})
        if url.path == "/api/atendimento/config":
            return self._json(dict(atend_config.carregar(), nomes=atend_config.NOMES_MENSAGENS,
                                   padrao=atend_config.MENSAGENS))
        if url.path == "/api/painel/config":
            import painel_api
            return self._json(painel_api.publico())
        if url.path == "/api/whatsapp/treino":
            import treinador
            e = treinador.estado(atendimento)
            return self._json({k: e.get(k) for k in ("quando", "conversas", "analisadas", "pendente", "aviso", "aplicada",
                                                     "relatorio", "proposta", "rodando")})
        if url.path == "/api/whatsapp/faq":
            return self._json({"texto": atendimento.ler_faq(), "caminho": atendimento.FAQ})
        if url.path == "/api/chatgpt":  # agente ChatGPT: configuração (sem a chave), conversa e galeria
            import chatgpt
            return self._json({"config": chatgpt.publico(), "historico": chatgpt.historico(),
                               "galeria": [{k: i.get(k) for k in ("id", "tipo", "quando", "prompt", "de", "formato", "origem")}
                                           for i in chatgpt.galeria(60)]})
        if url.path == "/api/chatgpt/modelos":
            import chatgpt
            try:
                return self._json({"ok": True, **chatgpt.modelos()})
            except Exception as e:  # noqa: BLE001
                return self._json({"ok": False, "erro": str(e)[:300]})
        if url.path == "/api/chatgpt/arquivo":  # imagem/vídeo da galeria
            import chatgpt
            it = chatgpt.item(urllib.parse.parse_qs(url.query).get("id", [""])[0])
            if not it:
                return self._json({"erro": "não encontrado"}, 404)
            with open(it["arquivo"], "rb") as f:
                return self._bytes(f.read(), "video/mp4" if it["tipo"] == "video" else "image/png", "private, max-age=86400")
        if url.path == "/api/gateway":  # 🌐 gateway do Claude (endereço, forma da chave, modelos)
            import chaves
            g = core.modelos_gateway(urllib.parse.parse_qs(url.query).get("atualizar", [""])[0] == "1")
            return self._json({"info": chaves.gateway_info(), "modelos": [m["id"] for m in g.get("modelos", [])][:400],
                               "erro_modelos": g.get("erro", "")})
        if url.path == "/api/reunioes":  # 🤝 reuniões e 📞 linha direta
            import reuniao
            return self._json(reuniao.para_painel())
        if url.path == "/api/xtream":  # 📡 agente do Xtream UI
            import servidores
            import xtream
            try:
                lista = servidores.listar()
            except Exception:  # noqa: BLE001
                lista = []
            return self._json({"config": xtream.config(), "servidores": lista, "resumo": xtream.resumo_texto()})
        if url.path == "/api/ferramentas":  # 🧰 central de ferramentas
            import ferramentas
            return self._json({"config": ferramentas.config(), "estado": ferramentas.estado(),
                               "categorias": ferramentas.CATEGORIAS})
        if url.path == "/api/papeis":  # papéis (prompts) dos agentes fora do Estúdio
            import papeis
            return self._json({"agentes": papeis.todos()})
        if url.path == "/api/instagram":
            return self._json(instagram.publico())
        if url.path == "/api/estrategista":  # conversa + plano/checklist/decisões do canal do YouTube
            import estrategista
            return self._json({"historico": estrategista.historico(), "arquivos": estrategista.arquivos(),
                               "ocupado": estrategista.ocupado()})
        if url.path == "/api/servidores":  # agente de servidores: configuração + último resultado
            import servidores as srv_mod
            try:
                lista_s = srv_mod.listar()
            except Exception:  # noqa: BLE001
                lista_s = []
            return self._json({"config": vigia_servidores.config(), "servidores": lista_s,
                               "alvos": vigia_servidores._estado().get("alvos", {}), "rodando": vigia_servidores.STATUS["rodando"]})
        if url.path == "/api/pessoal/conversa":  # conversa do Reginaldo + missões + panorama (o que ele vê)
            import panorama
            import reginaldo
            q = urllib.parse.parse_qs(url.query)
            r = {"mensagens": reginaldo.historico(100), "ocupado": reginaldo.ocupado(),
                 "fila": reginaldo.na_fila_tamanho(), "missoes": reginaldo.missoes()[-30:][::-1]}
            if q.get("panorama"):
                r["panorama"] = panorama.texto()
            return self._json(r)
        if url.path == "/api/pessoal/notas":  # anotações e pesquisas do Reginaldo
            import pessoal
            q = urllib.parse.parse_qs(url.query)
            return self._json({"notas": pessoal.notas(q.get("q", [""])[0] or None, q.get("tag", [""])[0] or None, limite=60)})
        if url.path == "/api/pessoal/anexo":  # imagem/PDF de uma anotação
            import pessoal
            nome_a = os.path.basename(urllib.parse.parse_qs(url.query).get("n", [""])[0])
            arq_a = os.path.join(pessoal.ANEXOS, nome_a)
            if not nome_a or not os.path.isfile(arq_a):
                return self._json({"erro": "anexo não encontrado"}, 404)
            tipo_a = {"png": "image/png", "webp": "image/webp", "gif": "image/gif", "pdf": "application/pdf"}.get(
                nome_a.rsplit(".", 1)[-1].lower(), "image/jpeg")
            with open(arq_a, "rb") as f:
                b = f.read()
            self.send_response(200)
            self.send_header("Content-Type", tipo_a)
            self.send_header("Content-Length", str(len(b)))
            self.send_header("Cache-Control", "private, max-age=86400")
            self.end_headers()
            self.wfile.write(b)
            return
        if url.path == "/api/pessoal":  # assistente pessoal: cofre, pendências, lista, roteiros
            import pessoal
            out = {"ligado": bool(os.environ.get("COFRE_TOKEN")), "roteiros": pessoal.roteiros(),
                   "compras": pessoal.lista("compras")}
            if out["ligado"]:
                try:
                    out["cofre"] = pessoal.cofre("/estado")
                    out["pendentes"] = pessoal.cofre("/pendentes")
                except pessoal.Erro as e:
                    out["erro"] = str(e)
            return self._json(out)
        if url.path == "/api/voz-dono":
            import voz_dono
            return self._json(voz_dono.publico())
        if url.path == "/api/escritorio":
            agora = time.time()
            agentes = {n: dict(e, segundos=int(agora - e["desde"])) for n, e in ESCRITORIO.items()
                       if e.get("estado") == "ativo" or agora - e.get("fim", agora) < 60}
            ias = [n for n, v in core.IAS_OCUPADAS.items() if v > 0] + (["ollama"] if core.OLLAMA["ocupado"] > 0 else [])
            ctx = {"agentes": agentes, "rodando": pool.resumo(), "hermes": hermes.ocupado(), "ias": ias,
                   "atendimento": atendimento.resumo(), "hermes_ligado": hermes.configurado(), "rotinas": rotinas.listar(20),
                   "n8n": bool(os.environ.get("JARVIS_GATILHO_TOKEN"))}
            try:
                sit = escritorio.situacao(ctx)
            except Exception as e:  # noqa: BLE001 (o escritório nunca derruba o painel)
                sit = {"jarvis": {"estado": "erro", "texto": f"erro ao ler o escritório: {e}"}}
            ctx.pop("atendimento")
            return self._json(dict(ctx, mesas=escritorio.mesas(), situacao=sit, setores=escritorio.SETORES,
                                   projeto=estado.ler()["projeto"]))
        if url.path == "/youtube":  # 🎬 Estúdio YouTube
            with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "youtube.html"), encoding="utf-8") as f:
                return self._html(f.read())
        if url.path == "/api/youtube":
            import youtube as yt
            sit = yt.situacao()
            eq = []
            for m in yt.equipe():
                ultimo = (yt.conversa(m["id"], 1) or [{}])[-1]
                eq.append({**m, "instrucoes_base": yt.PAPEIS[m["id"]][4] if m["id"] in yt.PAPEIS else "",
                           "aprendizados": yt.aprendizados(m["id"]),
                           "trabalhando": sum(1 for r in sit["rodando"] if r["agente"] == m["id"]),
                           "fazendo": next(({"ferramenta": r["ferramenta"], "fazendo": r["fazendo"],
                                             "usadas": r.get("usadas", [])}
                                            for r in sit["rodando"] if r["agente"] == m["id"] and r.get("fazendo")), None),
                           "na_fila": sum(1 for j in sit["fila"] if j["agente"] == m["id"]),
                           "ultimo": {"t": ultimo.get("t"), "p": ultimo.get("p")}})
            import clipes
            prods = yt.producoes()[:40]
            for pr in prods:
                pr["storyboard"] = yt.storyboard(pr["id"])
                pr["clipes"] = clipes.listar(yt._caminho(pr["id"]))
                pr["tarefas_clipe"] = clipes.tarefas(pr["id"])
                pasta = yt._caminho(pr["id"])
                pr["imagens"] = sorted(os.path.relpath(os.path.join(r, n), pasta) for r, _, ns in os.walk(pasta)
                                       for n in ns if n.lower().endswith((".png", ".jpg", ".jpeg")))[:80]
            return self._json({"equipe": eq, "producoes": prods, "situacao": sit,
                               "clipes": {"config": clipes.config(), "gasto": clipes.gasto_mes()},
                               "marca": yt.marca(urllib.parse.parse_qs(url.query).get("canal", [""])[0] or None),
                               "canais": yt.canais(),
                               "antigos": yt.arquivos_antigos(), "etapas": [{"id": i, "nome": n, "dono": d, "entregar": o}
                                                                          for i, n, d, o in yt.ETAPAS]})
        if url.path == "/api/youtube/conversa":
            import youtube as yt
            q = urllib.parse.parse_qs(url.query)
            return self._json({"mensagens": yt.conversa(q.get("m", [""])[0], 120)})
        if url.path.startswith("/youtube/arquivos/"):  # caminho "de verdade": o HTML do modelo acha as imagens dele
            import youtube as yt
            c = yt.caminho_arquivo(urllib.parse.unquote(url.path[len("/youtube/arquivos/"):]))
            if not c:
                return self._json({"erro": "não encontrado"}, 404)
            return self._arquivo(c)
        if url.path.startswith("/api/coach/"):  # 🏋️ Coach: perfis, dados, conversa, arquivos, voz
            import coach
            q = urllib.parse.parse_qs(url.query)
            pessoa = q.get("p", ["dono"])[0]
            try:
                if url.path == "/api/coach/perfis":
                    return self._json({"perfis": coach.perfis()})
                if url.path == "/api/coach/dados":
                    return self._json({**coach.dados(pessoa), "conversa": coach.historico(pessoa, 80),
                                       "ocupado": coach.ocupado(pessoa)})
                if url.path == "/api/coach/arquivo":
                    cam = coach.arquivo(pessoa, q.get("f", [""])[0])
                    tipo = "video/mp4" if cam.endswith(".mp4") else "image/png" if cam.endswith(".png") else "image/jpeg"
                    return self._arquivo(cam, tipo)
                if url.path == "/api/coach/voz":
                    return self._arquivo(coach.voz_mensagem(pessoa, q.get("t", [""])[0]), "audio/mpeg")
            except (ValueError, OSError) as e:
                return self._json({"erro": str(e)}, 404)
            return self._json({"erro": "não encontrado"}, 404)
        if url.path == "/api/youtube/voz":  # resposta do membro falada com a voz dele
            import youtube as yt
            q = urllib.parse.parse_qs(url.query)
            try:
                return self._arquivo(yt.voz_mensagem(q.get("m", [""])[0], q.get("t", [""])[0]), "audio/mpeg")
            except yt.Erro as e:
                return self._json({"erro": str(e)}, 404)
        if url.path == "/api/youtube/arquivo":
            import youtube as yt
            c = yt.caminho_arquivo(urllib.parse.parse_qs(url.query).get("c", [""])[0])
            if not c:
                return self._json({"erro": "não encontrado"}, 404)
            return self._arquivo(c)
        if url.path == "/api/whatsapp/caixa":  # 💬 lista de conversas ou uma conversa (linha=1|2, chat=…)
            q = urllib.parse.parse_qs(url.query)
            at_l = linhas.modulos(q.get("linha", ["1"])[0])[0]
            if q.get("midia"):  # 📎 imagem/PDF que o cliente mandou
                c_m = at_l.caixa_midia(q["midia"][0])
                if not c_m:
                    return self._json({"erro": "não encontrado"}, 404)
                return self._arquivo(c_m)
            if q.get("chat"):
                return self._json(at_l.caixa_conversa(q["chat"][0]))
            if q.get("casos"):
                return self._json({"casos": at_l.casos()})
            if q.get("q"):  # 🔎 busca em todas as conversas guardadas
                return self._json({"conversas": at_l.caixa_buscar(q["q"][0]), "linhas": [{"n": n, "nome": linhas.nome(n)} for n in linhas.lista()],
                                   "ligado": at_l.resumo().get("ligado", True), "busca": True})
            return self._json({"conversas": at_l.caixa_lista(), "linhas": [{"n": n, "nome": linhas.nome(n)} for n in linhas.lista()],
                               "ligado": at_l.resumo().get("ligado", True)})
        if url.path == "/api/tgweb/status":  # 🌐 Telegram Web: vigia do servidor ligado? último reinício?
            d_tw = os.path.join(core.CONFIG_DIR, "telegramweb")
            try:
                vigia = float(open(os.path.join(d_tw, "vigia")).read().strip() or 0)
            except (OSError, ValueError):
                vigia = 0
            try:
                ult = json.load(open(os.path.join(d_tw, "ultimo.json"), encoding="utf-8"))
            except (OSError, ValueError):
                ult = {}
            return self._json({"vigia": vigia and time.time() - vigia < 180, "ultimo": ult,
                               "pedido": os.path.exists(os.path.join(d_tw, "reiniciar"))})
        if url.path == "/api/canais":  # 📺 últimos testes de canais
            import xtream_canais
            return self._json({"itens": xtream_canais.historico(300)})
        if url.path == "/api/banco":  # 🗄 propostas e alterações no banco de produção
            import banco_mudancas as bm
            try:
                import xtream
                auto = xtream.alteracoes(100)
            except Exception:  # noqa: BLE001
                auto = []
            return self._json({"itens": bm.listar(), "tabelas": ", ".join(bm._cfg()), "automaticas": auto})
        if url.path == "/api/banco/relatorio.csv":
            import banco_mudancas as bm
            corpo = bm.relatorio_csv().encode("utf-8-sig")
            self.send_response(200)
            self.send_header("Content-Type", "text/csv; charset=utf-8")
            self.send_header("Content-Disposition", "attachment; filename=alteracoes-banco.csv")
            self.send_header("Content-Length", str(len(corpo)))
            self.end_headers()
            self.wfile.write(corpo)
            return None
        if url.path == "/api/cerebro-atend":  # (nome próprio: “/api/cerebro” é o cérebro do Jarvis, e respondia no lugar deste) 🧠 cérebro do atendimento (tudo para a página)
            import cerebro_atend
            return self._json(cerebro_atend.estado())
        if url.path == "/api/laboratorio":  # 🧪 laboratório do atendimento
            import laboratorio
            return self._json(laboratorio.estado())
        if url.path == "/api/laboratorio/relatorio":  # 📤 relatório completo (texto) de uma rodada
            import laboratorio
            try:
                q_r = urllib.parse.parse_qs(url.query)
                txt_r = (laboratorio.relatorio if q_r.get("completo") else laboratorio.relatorio_curto)(q_r.get("id", [""])[0]).encode("utf-8")
            except ValueError as e_r:
                return self._json({"erro": str(e_r)}, 404)
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Disposition", "attachment; filename=laboratorio.txt")
            self.send_header("Content-Length", str(len(txt_r)))
            self.end_headers()
            return self.wfile.write(txt_r)
        if url.path == "/api/laboratorio/rodada":
            import laboratorio
            r_l = laboratorio.rodada(urllib.parse.parse_qs(url.query).get("id", [""])[0])
            for x in r_l.get("resultados", []) or []:
                x.pop("rastro", None)
            if r_l.get("status") == "concluida":
                ok_v, frase_v = laboratorio.veredito(r_l)
                r_l["veredito"] = {"ok": ok_v, "frase": frase_v}
            return self._json(r_l)
        if url.path == "/api/cerebro/diagnostico":  # 🩺 rastro de uma conversa (ou a busca de conversas)
            import cerebro_atend
            q = urllib.parse.parse_qs(url.query)
            if q.get("chave"):
                try:
                    return self._json(cerebro_atend.diagnostico(q["chave"][0]))
                except (ValueError, KeyError) as e_d:
                    return self._json({"erro": str(e_d)}, 400)
            return self._json({"conversas": cerebro_atend.buscar_conversas(q.get("q", [""])[0])})
        if url.path == "/api/cerebro/print":  # 📱 print de um app
            import cerebro_atend
            q = urllib.parse.parse_qs(url.query)
            c_p = cerebro_atend.print_caminho(q.get("app", [""])[0], q.get("f", [""])[0])
            if not c_p:
                return self._json({"erro": "não achei"}, 404)
            dados_p = open(c_p, "rb").read()
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Content-Length", str(len(dados_p)))
            self.send_header("Cache-Control", "private, max-age=86400")
            self.end_headers()
            return self.wfile.write(dados_p)
        if url.path == "/api/oficiais":  # 📌 informações oficiais (+ onde o antigo ainda aparece)
            import oficiais
            q = urllib.parse.parse_qs(url.query)
            r = {"oficiais": oficiais.ler()}
            if q.get("procurar"):
                import conhecimento
                at_o = linhas.modulos(1)[0]
                textos = {"Base de respostas": at_o.ler_faq(), "Procedimentos": at_o.ler_procedimentos(),
                          "Guia dos aplicativos": conhecimento.guia(),
                          "Lições": "\n".join(x["x"] for x in conhecimento.licoes())}
                try:
                    import materiais
                    textos["Materiais"] = "\n".join(f"{m['titulo']} · {m['quando']} · {m.get('legenda', '')}" for m in materiais.lista(1))
                except Exception:  # noqa: BLE001
                    pass
                r["desatualizados"] = oficiais.desatualizados(textos)
            return self._json(r)
        if url.path == "/api/auditoria/comprovantes":  # 🧾 renovações por comprovante para conferir
            import pagamentos
            q = urllib.parse.parse_qs(url.query)
            return self._json({"itens": pagamentos.relatorio_comprovantes(int((q.get("dias") or ["10"])[0]))})
        if url.path == "/api/conhecimento":  # 📚 guia dos aplicativos + lições dos casos resolvidos
            import conhecimento
            return self._json({"guia": conhecimento.guia(), "exemplo": conhecimento.EXEMPLO_GUIA,
                               "licoes": list(reversed(conhecimento.licoes()))})
        if url.path == "/api/auditoria":  # 🕵️ casos, configuração e aviso do momento
            import auditor
            import aviso_momento
            q = urllib.parse.parse_qs(url.query)
            import retorno
            return self._json({"cfg": auditor.cfg(), "ligado": auditor.ligado(), "numero": auditor.numero_publico(),
                               "esperando": retorno.esperando(),
                               "casos": auditor.casos(abertos=not q.get("todos")), "tipos": auditor.TIPOS,
                               "aviso": aviso_momento.ler()})
        if url.path == "/api/materiais":  # 🎬 lista dos materiais da Juliana
            import materiais
            return self._json({"itens": materiais.lista(urllib.parse.parse_qs(url.query).get("linha", ["1"])[0])})
        if url.path == "/api/materiais/arquivo":  # prévia no painel
            import materiais
            q = urllib.parse.parse_qs(url.query)
            ln = q.get("linha", ["1"])[0]
            item = next((i for i in materiais.lista(ln) if i["id"] == q.get("id", [""])[0]), None)
            c = materiais.caminho(ln, item) if item else ""
            if not c:
                return self._json({"erro": "não encontrado"}, 404)
            return self._arquivo(c)
        if url.path == "/api/recados":  # 📣 recado em andamento + 📋 pendências
            import recados
            q = urllib.parse.parse_qs(url.query)
            ln = q.get("linha", ["1"])[0]
            if q.get("pendencias"):
                return self._json({"texto": recados.pendencias_texto(ln)})
            return self._json(recados.estado(ln))
        if url.path == "/api/resumo":  # 🗒 resumo da Juliana (eventos dos últimos 7 dias)
            import resumo_atend
            ev, visto = resumo_atend.eventos()
            return self._json({"eventos": ev, "visto": visto})
        if url.path == "/api/telegram":  # 📨 Telegram no painel (textos)
            import telegram_espelho
            q = urllib.parse.parse_qs(url.query)
            try:
                desde = float(q.get("desde", ["0"])[0] or 0)
            except ValueError:
                desde = 0
            return self._json({"mensagens": telegram_espelho.listar(desde, 400, q.get("busca", [""])[0])})
        if url.path in ("/conversas", "/telegram", "/tgpessoal", "/tgweb", "/banco", "/canais", "/cerebro"):
            caminho = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                   {"/conversas": "conversas.html", "/cerebro": "cerebro.html", "/telegram": "telegram.html", "/banco": "banco.html",
                                    "/canais": "canais.html",
                                    "/tgweb": "tgweb.html"}.get(url.path, "tgpessoal.html"))
            with open(caminho, "rb") as f:
                corpo = f.read()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            return self.wfile.write(corpo)
        if url.path == "/escritorio":
            caminho = os.path.join(os.path.dirname(os.path.abspath(__file__)), "escritorio.html")
            with open(caminho, encoding="utf-8") as f:
                return self._html(f.read())
        if url.path == "/api/comandos":
            return self._json([{"cmd": c, "desc": d} for c, d in core.COMANDOS])
        if url.path == "/api/painel":
            return self._json(core.painel_projeto(estado.ler()["projeto"]))
        if url.path == "/api/eventos":
            q = urllib.parse.parse_qs(url.query)
            desde = int(q.get("desde", ["0"])[0])
            proj = q.get("projeto", [""])[0] or estado.ler()["projeto"] or "_geral"
            with ev_lock:
                novos = [e for e in eventos if e["id"] > desde and e.get("projeto") == proj]
                ultimo = _contador[0]
            ex = pool.de(proj)
            return self._json({"eventos": novos, "ultimo": ultimo, "ocupado": ex.ocupado, "hermes": hermes.ocupado(), "ollama": core.OLLAMA["ocupado"] > 0, "ias": [n for n, v in core.IAS_OCUPADAS.items() if v > 0], "projeto_ocupado": proj if ex.ocupado else None,
                               "pedido": ex.pedido, "rodando": pool.resumo(),
                               "desde_inicio": int(time.time() - ex.inicio) if ex.inicio else 0})
        if url.path == "/api/mapa":
            proj = estado.ler()["projeto"]
            caminho = os.path.join(core.WORKSPACE, proj or "", "docs", "mapa.html")
            if not proj or not os.path.isfile(caminho):
                return self._html("<body style='font-family:sans-serif;background:#05090f;color:#d6f1ff;padding:30px'>"
                                  "<h2>Mapa ainda não gerado</h2><p>No painel, envie <b>/jarvis:mapa</b> para gerar o "
                                  "mapa deste projeto (requer o Floorplan, instalado pelo <code>jarvis-extras</code>).</p></body>", 404)
            with open(caminho, encoding="utf-8") as f:
                return self._html(f.read())
        if url.path.startswith("/voz/"):
            nome = os.path.basename(url.path)
            caminho = os.path.join(VOZ_DIR, nome)
            if not os.path.isfile(caminho):
                return self._json({"erro": "não encontrado"}, 404)
            with open(caminho, "rb") as f:
                dados = f.read()
            self.send_response(200)
            self.send_header("Content-Type", "audio/mpeg")
            self.send_header("Content-Length", str(len(dados)))
            self.end_headers()
            return self.wfile.write(dados)
        return self._json({"erro": "não encontrado"}, 404)

    def do_POST(self):
        url = urllib.parse.urlparse(self.path)
        atendimento, vigia_whatsapp, atend_config = linhas.modulos(self._linha(url))  # número do WhatsApp (?linha=2)
        if self._linha(url) in [str(x) for x in linhas.EXTRAS] and not linhas.ativa(self._linha(url)) and url.path.startswith(("/api/whatsapp", "/api/atendimento")):
            return self._json({"erro": f"O número {self._linha(url)} não está ligado neste serviço. Na VPS: "
                                       + linhas.script(self._linha(url))
                                       + " e reinicie o painel."}, 409)
        if url.path == "/login":
            senha = urllib.parse.parse_qs(self._corpo().decode()).get("senha", [""])[0]
            if SENHA and hmac.compare_digest(senha, SENHA):
                tok = secrets.token_urlsafe(32)
                tokens.add(tok)
                self.send_response(303)
                self.send_header("Set-Cookie", f"jarvis={tok}; HttpOnly; SameSite=Strict; Path=/; Max-Age=2592000")
                self.send_header("Location", "/")
                return self.end_headers()
            time.sleep(1.5)
            return self._html(LOGIN.replace("<!--erro-->", "<p class='erro'>Senha incorreta.</p>"), 401)
        if url.path == "/compartilhar":  # compartilhado pelo celular (app instalado)
            if not self._logado():
                self.send_response(303)
                self.send_header("Location", "/#compartilhado=" + urllib.parse.quote(json.dumps(
                    {"erro": "entre no Jarvis pelo app e compartilhe de novo"}, ensure_ascii=False)))
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            r_c, erro_c = _compartilhado(self)
            destino = "/#compartilhado=" + urllib.parse.quote(json.dumps(r_c or {"erro": erro_c}, ensure_ascii=False))
            self.send_response(303)
            self.send_header("Location", destino)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if url.path == "/api/gatilho":  # rotinas (n8n): autenticação por token, não por cookie
            if not rotinas.autorizado(self.headers.get("Authorization")):
                rotinas.registrar_recusa("sem token no Jarvis (JARVIS_GATILHO_TOKEN vazio)" if not rotinas.TOKEN
                                         else "token diferente do Jarvis" if self.headers.get("Authorization")
                                         else "pedido sem token")
                time.sleep(1)
                return self._json({"erro": "token inválido ou gatilho desligado"}, 401)
            try:
                dados = json.loads(self._corpo() or b"{}")
            except json.JSONDecodeError:
                return self._json({"erro": "JSON inválido"}, 400)
            codigo, resp = rotinas.executar(dados, publicar, pool, estado)
            return self._json(resp, codigo)
        m_waha = re.fullmatch(r"/api/waha/(\d)", url.path)
        if m_waha:  # o WAHA do número 2 entrega as mensagens aqui (senha no endereço; só na rede interna)
            at_l = linhas.linha_do_webhook(m_waha.group(1), urllib.parse.parse_qs(url.query).get("k", [""])[0])
            if not at_l:
                time.sleep(1)
                return self._json({"erro": "não autorizado"}, 401)
            try:
                evento = json.loads(self._corpo() or b"{}")
            except json.JSONDecodeError:
                return self._json({"erro": "JSON inválido"}, 400)
            if str(evento.get("event", "")).startswith("message"):
                threading.Thread(target=at_l.atender, args=(linhas.dados_do_waha(evento),), daemon=True).start()
            return self._json({"ok": True})
        if not self._logado():
            return self._json({"erro": "login"}, 401)

        if url.path == "/api/whatsapp/acao":
            try:
                d = json.loads(self._corpo() or b"{}")
            except json.JSONDecodeError:
                return self._json({"erro": "JSON inválido"}, 400)
            a = d.get("acao")
            if a in ("caso_resolver", "caso_reabrir"):  # 📋 status dos atendimentos
                linhas.modulos(d.get("linha") or 1)[0].caso_marcar(str(d.get("id") or ""), "resolvido" if a == "caso_resolver" else "aberto")
                return self._json({"ok": True})
            if a == "ensinar":  # 🎓 você instrui a Juliana numa conversa (e ela aprende a regra)
                try:
                    feito = linhas.modulos(d.get("linha") or 1)[0].ensinar(str(d.get("chat") or ""), d.get("texto"),
                                                                           bool(d.get("salvar", True)), bool(d.get("responder", True)))
                except ValueError as e:
                    return self._json({"ok": False, "erro": str(e)}, 400)
                return self._json({"ok": True, "texto": "\n".join("• " + x for x in feito)})
            if a == "revisar_pendencias":  # 🔁 a Juliana volta nos pagamentos em aberto agora
                import pagamentos
                return self._json({"ok": True, "texto": pagamentos.revisar(7)})
            if a == "organizar_whatsapp":  # 🗂 tira do WhatsApp as conversas resolvidas agora
                f = linhas.modulos(1)[0].organizar_whatsapp(forcar=True)
                return self._json({"ok": True, "texto": f"🗂 {len(f)} conversa(s) resolvida(s) tirada(s) da lista do WhatsApp."
                                   + "".join(f"\n• {x[2]} ({x[1]})" for x in f[:40])})
            if a == "pagamento_login":  # completar um pagamento sem login pelo painel (renova e avisa o cliente)
                import pagamentos
                return self._json({"ok": True, "texto": pagamentos.completar_login(str(d.get("id") or ""), str(d.get("login") or "").strip())})
            if a == "caixa_sou_eu":  # 🙋 “esta conversa sou eu”: a Juliana/o auditor passam a te reconhecer nela
                at_l = linhas.modulos(d.get("linha") or 1)[0]
                ch = str(d.get("chat") or "")
                with at_l._lock:
                    e_l = at_l._ler_estado()
                    lst = [x for x in (e_l.get("donos_chat") or []) if x != ch]
                    if d.get("sim", True):
                        lst.append(ch)
                    e_l["donos_chat"] = lst[-20:]
                    at_l._salvar_estado(e_l)
                return self._json({"ok": True, "dono": ch in lst})
            if a in ("caixa_nova", "caixa_historico"):  # ➕ nova conversa pelo número · 📥 histórico do WhatsApp
                at_l = linhas.modulos(d.get("linha") or 1)[0]
                try:
                    if a == "caixa_nova":
                        return self._json(dict(at_l.caixa_nova(str(d.get("telefone") or "")), ok=True))
                    return self._json({"ok": True, "importados": at_l.caixa_importar_whatsapp(str(d.get("chat") or ""))})
                except ValueError as x:
                    return self._json({"ok": False, "erro": str(x)}, 400)
                except Exception as x:  # noqa: BLE001
                    return self._json({"ok": False, "erro": f"o WhatsApp não devolveu o histórico ({type(x).__name__}); "
                                                            "veja se o QR Code está conectado"}, 502)
            if a in ("caixa_enviar", "caixa_assumir", "caixa_devolver"):  # 💬 Conversas do painel
                at_l = linhas.modulos(d.get("linha") or 1)[0]
                chat = str(d.get("chat") or "")
                try:
                    if a == "caixa_enviar":
                        at_l.caixa_enviar(chat, str(d.get("texto") or "")[:4000])
                    else:
                        at_l.caixa_assumir(chat, a == "caixa_assumir")
                except ValueError as x:
                    return self._json({"ok": False, "erro": str(x)}, 400)
                except Exception as x:  # noqa: BLE001
                    return self._json({"ok": False, "erro": f"WhatsApp não enviou ({type(x).__name__}): veja se o QR Code está conectado"}, 502)
                return self._json({"ok": True})
            if a == "iniciar":
                return self._json({"ok": atendimento.iniciar_sessao()})
            if a == "ligar":
                atendimento.ligar(bool(d.get("valor")))
                return self._json({"ok": True})
            if a == "devolver":
                return self._json({"ok": True, "msg": atendimento.devolver(str(d.get("numero", "")))})
            if a in ("bloquear", "desbloquear"):
                try:
                    if a == "bloquear":
                        atendimento.bloquear(str(d.get("numero", "")), str(d.get("nome", "")))
                    else:
                        atendimento.desbloquear(str(d.get("numero", "")))
                except ValueError as x:
                    return self._json({"ok": False, "erro": str(x)}, 400)
                return self._json({"ok": True, "bloqueados": atendimento.bloqueados()})
            if a == "faq":
                atendimento.salvar_faq(str(d.get("texto", "")))
                return self._json({"ok": True})
            if a in ("alerta_salvar", "alerta_detectar", "alerta_testar"):
                import jogos_alertas
                try:
                    if a == "alerta_salvar":
                        return self._json({"ok": True, "config": jogos_alertas.salvar(d.get("config") or {})})
                    if a == "alerta_detectar":
                        return self._json({"ok": True, "grupos": jogos_alertas.detectar_grupos()})
                    return self._json({"ok": True, "resultados": jogos_alertas.testar()})
                except ValueError as e:
                    return self._json({"ok": False, "erro": str(e)}, 400)
            if a in ("jogos_gerar", "jogos_config", "jogos_telegram"):
                import jogos
                if a == "jogos_config":
                    try:
                        return self._json({"ok": True, "config": jogos.salvar_config(d.get("config") or {})})
                    except ValueError as e:
                        return self._json({"ok": False, "erro": str(e)}, 400)
                if a == "jogos_telegram":
                    jd = jogos.do_dia()
                    if not jd:
                        return self._json({"ok": False, "erro": "gere os jogos primeiro"}, 400)
                    threading.Thread(target=jogos.enviar_telegram, args=(jd,), daemon=True).start()
                    return self._json({"ok": True})
                if d.get("nova_arte"):  # apaga a arte do dia: a IA desenha outra
                    try:
                        os.remove(os.path.join(jogos.DIR, f"{jogos.hoje().isoformat()}-arte.png"))
                    except OSError:
                        pass
                    try:  # o vídeo com IA usa a arte como primeiro quadro: refaz junto (custa outro clipe)
                        os.remove(os.path.join(jogos.DIR, f"{jogos.hoje().isoformat()}-fundo.mp4"))
                    except OSError:
                        pass
                def _gerar_e_mandar():
                    jd = jogos.gerar(forcar=True)
                    if jogos.config().get("telegram_ao_gerar", True) and (jd.get("jogos") or jd.get("imagens")):
                        jogos.enviar_telegram(jd)
                threading.Thread(target=_gerar_e_mandar, daemon=True).start()
                envia = " · quando ficar pronto, chega no seu Telegram" if jogos.config().get("telegram_ao_gerar", True) else ""
                return self._json({"ok": True, "msg": "gerando (alguns minutos por causa da pesquisa de canais)" + envia})
            if a == "diagnostico":
                return self._json(atendimento.diagnostico())
            if a in ("treinar", "treino_aplicar", "treino_descartar"):
                import treinador
                if a == "treinar":
                    return self._json({"ok": True, "msg": treinador.comando(atendimento, "")})
                ok, t = (treinador.aplicar if a == "treino_aplicar" else treinador.descartar)(atendimento)
                return self._json({"ok": ok, "msg": t})
            if a in ("reiniciar", "reconectar", "vigia_testar", "vigia_ligar"):
                if a == "reiniciar":
                    ok, t = atendimento.reiniciar_sessao()
                    return self._json({"ok": ok, "msg": t})
                if a == "reconectar":
                    ok, t = atendimento.reconectar_sessao()
                    if ok:
                        vigia_whatsapp.mandar_qr_depois()
                    return self._json({"ok": ok, "msg": t})
                if a == "vigia_ligar":
                    vigia_whatsapp.ligar(bool(d.get("valor")))
                    return self._json({"ok": True})
                return self._json(vigia_whatsapp.checar(consertar=True, avisar=False))
            if a == "atend_salvar":
                return self._json({"ok": True, "config": atend_config.salvar(d.get("config") or {})})
            if a == "dono_testar":  # o agente deste número manda um "oi" no seu WhatsApp
                rotulo = linhas.nome(atendimento.LINHA) if len(linhas.lista()) > 1 else "o atendimento"
                if atendimento._agente_do_dono() == "reginaldo":
                    texto_oi = (f"Oi! Aqui é o Reginaldo, seu assistente pessoal, falando pelo {rotulo}. 👋 Pode me chamar "
                                "por aqui, por texto ou áudio: lista de compras, agenda, e-mail e o que mais precisar.")
                else:
                    texto_oi = (f"Oi! Sou a Juliana, do atendimento ({rotulo}). 👋 A partir de agora te aviso por aqui quando "
                                "um cliente precisar de você. Pode me responder aqui mesmo, por texto ou áudio.")
                ok, det = atendimento.mandar_ao_dono(texto_oi)
                meu = atendimento._meu_numero() if ok else ""
                return self._json({"ok": ok, "msg": f"{det} (saiu do número {atendimento.LINHA}"
                                                    + (f", {meu}" if meu else "") + ")" if ok else det})
            if a == "painel_dominio":  # 🔀 trocar o domínio da API: testar lado a lado · trocar · desfazer (com a sua senha)
                import painel_api
                if not senha_confere(str(d.get("senha") or "")):
                    return self._json({"ok": False, "erro": ERRO_SENHA}, 403)
                try:
                    sub = str(d.get("sub") or "testar")
                    if sub == "testar":
                        return self._json(painel_api.comparar_dominio(str(d.get("url") or ""), str(d.get("login") or "")))
                    if sub == "trocar":
                        r = painel_api.trocar_dominio(str(d.get("url") or ""), str(d.get("login") or ""), bool(d.get("forcar")))
                        try:
                            rotinas.avisar_telegram("🔀 O domínio da API do painel foi trocado pelo painel do Jarvis: "
                                                    + painel_api._host(painel_api.config()["url"]))
                        except Exception:  # noqa: BLE001
                            pass
                        return self._json(r)
                    if sub == "desfazer":
                        return self._json(painel_api.desfazer_dominio())
                    return self._json({"ok": False, "erro": "ação desconhecida"}, 400)
                except ValueError as e:
                    return self._json({"ok": False, "erro": str(e)}, 400)
            if a == "painel_endereco":  # 🧪 abrir um endereço pela VPS (comparar com o navegador)
                import painel_api
                try:
                    return self._json({"ok": True, "texto": painel_api.buscar_endereco(d.get("url"))})
                except ValueError as e:
                    return self._json({"ok": False, "erro": str(e)}, 400)
            if a == "pagamento_simular":  # 🧪 sem renovar e sem mandar nada
                import pagamentos
                return self._json({"ok": True, "texto": pagamentos.simular(str(d.get("texto") or "")[:4000])})
            if a in ("painel_salvar", "painel_testar"):
                import painel_api
                if a == "painel_salvar":
                    try:
                        return self._json({"ok": True, "config": painel_api.salvar_config(d.get("config") or {})})
                    except ValueError as e:
                        return self._json({"ok": False, "erro": str(e)}, 400)
                return self._json(painel_api.testar(str(d.get("login") or "")))
            return self._json({"erro": "ação inválida"}, 400)
        if url.path == "/api/jogos/uniforme":  # foto de referência do uniforme de um time (corpo = imagem)
            import jogos
            import jogos_arte
            q = urllib.parse.parse_qs(url.query)
            if q.get("apagar"):
                jogos_arte.apagar_uniforme(jogos.DIR, q["apagar"][0])
                return self._json({"ok": True, "uniformes": jogos_arte.uniformes(jogos.DIR)})
            try:
                slug = jogos_arte.salvar_uniforme(jogos.DIR, q.get("time", [""])[0], self._corpo())
            except Exception as e:  # noqa: BLE001
                return self._json({"ok": False, "erro": str(e)[:200]}, 400)
            return self._json({"ok": True, "salvo": slug, "uniformes": jogos_arte.uniformes(jogos.DIR)})
        if url.path == "/api/jogos/destaque_foto":  # ⭐ foto real do destaque de um time (corpo = imagem)
            import destaques
            q = urllib.parse.parse_qs(url.query)
            try:
                r = destaques.salvar_foto(q.get("time", [""])[0], self._corpo(), q.get("origem", [""])[0])
            except ValueError as e:
                return self._json({"ok": False, "erro": str(e)}, 400)
            return self._json({"ok": True, "destaque": r, "destaques": destaques.lista()})
        if url.path == "/api/jogos/musica":  # música de fundo do vídeo dos jogos (o arquivo vem no corpo)
            import jogos
            import jogos_video
            if urllib.parse.parse_qs(url.query).get("apagar"):
                jogos_video.apagar_musica(jogos.DIR)
                return self._json({"ok": True})
            try:
                seg = jogos_video.salvar_musica(jogos.DIR, self._corpo())
            except ValueError as e:
                return self._json({"ok": False, "erro": str(e)}, 400)
            return self._json({"ok": True, "segundos": seg})
        if url.path == "/api/coach/falar":
            import coach
            try:
                d_c = json.loads(self._corpo() or b"{}")
            except ValueError:
                d_c = {}
            try:
                slug = coach.painel_falar(str(d_c.get("pessoa") or "dono"), str(d_c.get("texto") or "")[:4000])
            except ValueError as e:
                return self._json({"ok": False, "erro": str(e)}, 400)
            return self._json({"ok": True, "pessoa": slug})
        if url.path == "/api/youtube/ouvir":  # sua fala para um membro (Estúdio/Empresa): só transcreve
            tipo_ct = self.headers.get("Content-Type") or ""
            sufixo = ".mp4" if "mp4" in tipo_ct else ".wav" if "wav" in tipo_ct else ".ogg" if "ogg" in tipo_ct else ".webm"
            with tempfile.NamedTemporaryFile(suffix=sufixo, delete=False) as f:
                f.write(self._corpo())
                caminho = f.name
            try:
                try:
                    import atendimento as atend_mod
                    texto = atend_mod._transcrever(caminho)  # whisper → Gemini → ChatGPT
                except ImportError:
                    texto = core.transcrever(caminho)
            except Exception as e:  # noqa: BLE001
                print("estúdio/ouvir:", str(e)[:300], flush=True)
                return self._json({"ok": False, "erro": "Não consegui transcrever o áudio."}, 500)
            finally:
                os.unlink(caminho)
            texto = (texto or "").strip()
            if not texto:
                return self._json({"ok": False, "erro": "Não entendi o áudio. Pode repetir?"}, 400)
            return self._json({"ok": True, "texto": texto})
        if url.path == "/api/youtube/upload":  # arquivo do dono para a equipe do YouTube (gravado em partes)
            import youtube as yt
            q = urllib.parse.parse_qs(url.query)
            try:
                rel = yt.receber_arquivo(q.get("prod", [""])[0], q.get("nome", ["arquivo"])[0], self.rfile.read,
                                         int(self.headers.get("Content-Length") or 0), q.get("marca", [""])[0],
                                         q.get("canal", [""])[0] or None)
            except yt.Erro as e:
                return self._json({"ok": False, "erro": str(e)}, 400)
            return self._json({"ok": True, "arquivo": rel})
        if url.path == "/api/materiais/upload":  # 🎬 material da Juliana (gravado em partes, até 500 MB)
            import materiais
            q = urllib.parse.parse_qs(url.query)
            pega = lambda k: q.get(k, [""])[0]  # noqa: E731
            try:
                item = materiais.adicionar(pega("linha") or 1, pega("nome") or "arquivo", self.rfile.read,
                                           int(self.headers.get("Content-Length") or 0), pega("titulo"), pega("quando"),
                                           pega("legenda"))
            except materiais.Erro as e:
                return self._json({"ok": False, "erro": str(e)}, 400)
            return self._json({"ok": True, "item": item})
        if url.path == "/api/anexo":  # imagem/vídeo/arquivo para o chat (gravado em partes, até 500 MB)
            import anexos
            nome = urllib.parse.parse_qs(url.query).get("nome", ["anexo"])[0]
            try:
                caminho = anexos.receber(nome, self.rfile.read, int(self.headers.get("Content-Length") or 0))
            except ValueError as e:
                return self._json({"erro": str(e)}, 400)
            return self._json({"ok": True, "arquivo": os.path.basename(caminho), "tipo": anexos.tipo(caminho),
                               "nome": os.path.basename(nome)[:80]})
        if url.path == "/api/upload":
            q = urllib.parse.parse_qs(url.query)
            try:
                msg = projetos.receber_upload(q.get("projeto", [""])[0], q.get("arquivo", ["arquivo"])[0], self._corpo())
                est = estado.ler()
                est["projeto"] = q.get("projeto", [""])[0]
                estado.salvar(est)
                publicar({"tipo": "info", "texto": "📦 " + msg})
                return self._json({"ok": True, "msg": msg})
            except projetos.Erro as e:
                return self._json({"erro": str(e)}, 400)
        if url.path == "/api/voz-dono/amostra":  # cadastro da sua voz: uma frase por vez (wav no corpo)
            import voz_dono
            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
                f.write(self._corpo())
                caminho = f.name
            try:
                n = urllib.parse.parse_qs(url.query).get("n", ["0"])[0]
                if n == "teste":
                    sem, passa = voz_dono.semelhanca(caminho)
                    return self._json({"ok": True, "sem": sem, "passa": passa})
                return self._json({"ok": True, "segundos": voz_dono.salvar_amostra(n, caminho)})
            except (ValueError, OSError, RuntimeError) as e:
                return self._json({"ok": False, "erro": str(e)}, 400)
            finally:
                os.unlink(caminho)
        if url.path in ("/api/audio", "/api/atendente/audio"):
            tipo_ct = self.headers.get("Content-Type") or ""
            sufixo = ".mp4" if "mp4" in tipo_ct else ".wav" if "wav" in tipo_ct else ".webm"
            q_a = urllib.parse.parse_qs(url.query)
            maos = url.path == "/api/audio" and q_a.get("maos", ["0"])[0] == "1"
            with tempfile.NamedTemporaryFile(suffix=sufixo, delete=False) as f:
                f.write(self._corpo())
                caminho = f.name
            if maos:
                try:
                    return self._json(maos_livres_audio(caminho, q_a.get("aberta", ["0"])[0] == "1", q_a.get("modo", ["normal"])[0]))
                finally:
                    os.unlink(caminho)
            try:
                texto = core.transcrever(caminho)
            except Exception as e:  # noqa: BLE001
                print("erro na transcrição:", e, flush=True)
                return self._json({"erro": "Não consegui transcrever o áudio."}, 500)
            finally:
                os.unlink(caminho)
            if not texto:
                return self._json({"erro": "Não entendi o áudio. Pode repetir?"}, 400)
            if url.path == "/api/atendente/audio":  # conversa por voz com a Juliana
                import atendente
                n = self._linha(url)
                if atendente.ocupado(n):
                    return self._json({"texto": texto, "erro": "a Juliana ainda está respondendo"}, 409)
                threading.Thread(target=atendente._seguro, args=(atendente.conversar, texto, n, "painel", None),
                                 kwargs={"voz": True}, daemon=True).start()
                return self._json({"texto": texto})
            erro = iniciar(texto, veio_de_audio=True)
            return self._json({"texto": texto, "erro": erro})

        if url.path.startswith("/api/filmes/"):
            import filmes
            acao = url.path.rsplit("/", 1)[1]
            q = urllib.parse.parse_qs(url.query)
            try:
                if acao == "trailer":  # o arquivo vem no corpo
                    filmes.salvar_trailer(q.get("tipo", ["movie"])[0], int(q.get("id", ["0"])[0]), self._corpo())
                    return self._json({"ok": True})
                d = json.loads(self._corpo() or b"{}")
                if acao == "trailer_link":
                    filmes.baixar_trailer(d.get("tipo", "movie"), int(d["id"]), str(d.get("url", "")))
                    return self._json({"ok": True})
                if acao == "token":
                    filmes.salvar_token(d.get("token", ""))
                    return self._json({"ok": True, "token": filmes.mascarado()})
                if acao == "config":
                    return self._json({"ok": True, "config": filmes.salvar_config(d)})
                if acao == "buscar":
                    return self._json({"ok": True, "resultados": [
                        {**r, "trailer": bool(filmes.trailer_de(r["tipo"], r["id"]))} for r in filmes.buscar(str(d.get("q", ""))[:100])]})
                if acao == "gerar":
                    filmes.gerar_fundo(d.get("tipo", "movie"), int(d["id"]), bool(d.get("trailer", True)),
                                       avisar=bool(d.get("telegram", True)))
                    return self._json({"ok": True})
                if acao == "telegram":
                    res = filmes.TRABALHO.get("resultado") or filmes.ultimo()
                    if not res:
                        return self._json({"ok": False, "erro": "nenhum vídeo gerado ainda"})
                    threading.Thread(target=filmes.mandar_telegram, args=(res,), daemon=True).start()
                    return self._json({"ok": True})
            except (ValueError, RuntimeError, KeyError, OSError) as e:
                return self._json({"ok": False, "erro": str(e)[:300]}, 400)
            return self._json({"erro": "ação desconhecida"}, 404)
        dados = json.loads(self._corpo() or b"{}")
        if url.path == "/api/confirmacao/codigo":  # código no Telegram no lugar da senha do painel
            ok, txt = mandar_codigo()
            return self._json({"ok": ok, "texto": txt, "erro": None if ok else txt})
        if url.path.startswith("/api/youtube/"):
            return self._youtube_post(url.path.rsplit("/", 1)[1], dados)
        if url.path in ("/api/ferramentas/salvar", "/api/ferramentas/testar"):
            import ferramentas
            if url.path.endswith("/salvar"):
                return self._json({"ok": True, "config": ferramentas.salvar(dados)})
            fid = str(dados.get("id") or "")
            if fid not in ferramentas.FERRAMENTAS:
                return self._json({"ok": False, "texto": "ferramenta desconhecida"}, 400)
            return self._json(ferramentas.testar(fid))
        if url.path.startswith("/api/papeis/"):
            import papeis
            acao_p, aid = url.path.rsplit("/", 1)[1], str(dados.get("id") or "")
            try:
                if acao_p == "salvar":
                    r = papeis.salvar(aid, {k: dados[k] for k in ("prompt", "extra") if k in dados})
                    try:
                        rotinas.avisar_telegram(f"🧩 Papel de {papeis.AGENTES[aid][0]} alterado pelo painel.")
                    except Exception:  # noqa: BLE001
                        pass
                    return self._json({"ok": True, "agente": r})
                if acao_p == "gerar":
                    papeis.gerar(aid, str(dados.get("objetivo") or "")[:1500])
                    return self._json({"ok": True})
                if acao_p == "aplicar":
                    return self._json({"ok": True, "agente": papeis.aplicar(aid)})
                if acao_p == "descartar":
                    return self._json({"ok": True, "agente": papeis.salvar(aid, {"descartar_proposta": True})})
            except (ValueError, KeyError) as e:
                return self._json({"ok": False, "erro": str(e)}, 400)
            return self._json({"erro": "ação desconhecida"}, 404)
        if url.path.startswith("/api/chatgpt/"):
            return self._chatgpt_post(url.path.rsplit("/", 1)[1], dados)
        if url.path.startswith("/api/instagram/"):
            return self._instagram_post(url.path.rsplit("/", 1)[1], dados)
        if url.path == "/api/estrategista/falar":
            import estrategista
            t_e = str(dados.get("texto") or "").strip()[:4000]
            if not t_e:
                return self._json({"ok": False, "erro": "escreva algo"}, 400)
            ok_e = estrategista.em_segundo_plano(t_e, "painel")
            return self._json({"ok": ok_e, "erro": None if ok_e else "ele ainda está respondendo a anterior"})
        if url.path == "/api/estrategista/marcar":
            import estrategista
            estrategista.marcar_item(int(dados.get("n", -1)), bool(dados.get("feito")))
            return self._json({"ok": True})
        if url.path == "/api/servidores/config":
            return self._json({"ok": True, "config": vigia_servidores.salvar(dados)})
        if url.path == "/api/servidores/remover":  # máquina cancelada: sai do cadastro e dos alertas (pede a senha)
            if not self._senha_ok(dados):
                return self._json({"ok": False, "erro": "senha do painel incorreta"}, 403)
            import servidores as srv_mod
            nome_r = str(dados.get("nome") or "")
            try:
                srv_mod.remover(nome_r)
            except srv_mod.Erro as e:
                return self._json({"ok": False, "erro": str(e)}, 400)
            try:
                e_v = vigia_servidores._estado()
                e_v.get("alvos", {}).pop(nome_r, None)
                vigia_servidores._gravar_estado(e_v)
            except Exception:  # noqa: BLE001
                pass
            rotinas.avisar_telegram(f"🗑 Servidor “{nome_r}” removido do cadastro pelo painel (não será mais vigiado).")
            return self._json({"ok": True})
        if url.path == "/api/tgp":  # 🔒 Telegram pessoal (sua conta): nada é gravado nem passa por IA
            import tg_pessoal as tgp
            ac = str(dados.get("acao") or "")
            try:
                if ac in ("conectar", "desconectar") and not self._senha_ok(dados):
                    return self._json({"ok": False, "erro": "senha do painel incorreta"}, 403)
                cta = str(dados.get("conta") or "pessoal")
                if ac == "estado":
                    return self._json(dict(tgp.estado(cta), ok=True))
                if ac == "conectar":
                    return self._json({"ok": True, "msg": tgp.iniciar_login(dados.get("api_id"), dados.get("api_hash"),
                                                                            dados.get("telefone"), dados.get("senha_local"),
                                                                            cta, dados.get("rotulo") or "")})
                if ac == "codigo":
                    return self._json({"ok": True, "msg": tgp.confirmar_codigo(dados.get("codigo"), cta)})
                if ac == "2fa":
                    return self._json({"ok": True, "msg": tgp.confirmar_2fa(dados.get("senha_tg"), cta)})
                if ac == "cancelar":
                    tgp.cancelar_login(cta)
                    return self._json({"ok": True})
                if ac == "abrir":
                    return self._json({"ok": True, "msg": tgp.abrir(dados.get("senha_local") or "", cta)})
                if ac == "fechar":
                    return self._json({"ok": True, "msg": tgp.fechar(cta)})
                if ac == "desconectar":
                    return self._json({"ok": True, "msg": tgp.desconectar(dados.get("senha_local") or "", cta)})
                if ac == "conversas":
                    return self._json({"ok": True, "conversas": tgp.conversas(conta=cta)})
                if ac == "mensagens":
                    return self._json({"ok": True, "mensagens": tgp.mensagens(dados.get("chat"), int(dados.get("limite") or 20),
                                                                         bool(dados.get("lido", True)), float(dados.get("horas") or 0), cta)})
                if ac == "clicar":
                    return self._json({"ok": True, "msg": tgp.clicar(dados.get("chat"), dados.get("msg"), dados.get("linha", 0),
                                                                     dados.get("coluna", 0), cta)})
                if ac == "recentes":
                    return self._json({"ok": True, "mensagens": tgp.recentes(float(dados.get("horas") or 6), cta)})
                if ac == "enviar":
                    return self._json({"ok": True, "msg": tgp.enviar(dados.get("chat"), dados.get("texto"), cta)})
                return self._json({"ok": False, "erro": "ação desconhecida"}, 400)
            except tgp.Erro as e:
                return self._json({"ok": False, "erro": str(e)}, 400)
            except Exception as e:  # noqa: BLE001
                return self._json({"ok": False, "erro": f"{type(e).__name__}"}, 500)
        if url.path == "/api/tgweb/reiniciar":  # ♻️ pede ao vigia do servidor (cron) para reiniciar o navegador
            d_tw = os.path.join(core.CONFIG_DIR, "telegramweb")
            os.makedirs(d_tw, exist_ok=True)
            open(os.path.join(d_tw, "reiniciar"), "w").write(str(time.time()))
            return self._json({"ok": True})
        if url.path == "/api/canais":  # 📺 testar / amostra / executar (executar = clique do dono, com senha)
            import xtream_canais
            ac = str(dados.get("acao") or "")
            try:
                if ac == "testar":
                    r = xtream_canais.testar(dados.get("canal"))
                    return self._json({"ok": True, "item": r, "texto": xtream_canais.texto(r)})
                if ac == "amostra":
                    r = xtream_canais.amostra(max(1, min(int(dados.get("n") or 10), 60)))
                    return self._json({"ok": True, "texto": f"Testei {r['testados']} canais: {r['problemas']} com problema."})
                if ac == "executar":
                    if not senha_confere(str(dados.get("senha") or "")):
                        return self._json({"ok": False, "erro": ERRO_SENHA}, 403)
                    idx = dados.get("idx")
                    return self._json({"ok": True, "texto": xtream_canais.acao(int(dados.get("id")), str(dados.get("qual")),
                                                                              None if idx in (None, "") else int(idx))})
                return self._json({"ok": False, "erro": "ação desconhecida"}, 400)
            except Exception as e:  # noqa: BLE001
                return self._json({"ok": False, "erro": str(e)[:300]}, 400)
        if url.path == "/api/banco":  # 🗄 aprovar / recusar / desfazer / tabelas liberadas (sempre com a senha ou código)
            import banco_mudancas as bm
            ac = str(dados.get("acao") or "")
            pid = str(dados.get("id") or "")
            try:
                if ac == "recusar":
                    return self._json({"ok": True, "texto": bm.recusar(pid, "dono (painel)")})
                if ac == "codigo":
                    ok_c, msg_c = mandar_codigo()
                    return self._json({"ok": ok_c, "texto": msg_c, "erro": "" if ok_c else msg_c})
                senha = str(dados.get("senha") or "")
                if ac == "aprovar":
                    if senha_confere(senha):
                        return self._json({"ok": True, "texto": bm.aprovar(pid, senha_ok=True, quem="dono (painel)",
                                                                             hash_visto=dados.get("hash"))})
                    return self._json({"ok": True, "texto": bm.aprovar(pid, codigo=senha, quem="dono (painel)",
                                                                         hash_visto=dados.get("hash"))})
                if not senha_confere(senha):
                    return self._json({"ok": False, "erro": ERRO_SENHA}, 403)
                if ac == "desfazer":
                    return self._json({"ok": True, "texto": bm.desfazer(pid, "dono (painel)")})
                if ac == "desfazer_auto":  # ⟲ alteração automática da Juliana (pacote adulto)
                    import xtream
                    try:
                        return self._json({"ok": True, "texto": xtream.desfazer_alteracao(pid)})
                    except xtream.Erro as e:
                        return self._json({"ok": False, "erro": str(e)}, 400)
                if ac == "tabelas":
                    import painel_api
                    tabs = ",".join(x for x in re.findall(r"\w+", str(dados.get("tabelas") or "")) if x.lower() != "reg_users")
                    painel_api.salvar_config({"tabelas_editaveis": tabs})
                    rotinas.avisar_telegram(f"🗄 Tabelas liberadas para alteração (com sua aprovação): {tabs or 'nenhuma'}")
                    return self._json({"ok": True, "texto": f"liberadas: {tabs or 'nenhuma'}"})
                return self._json({"ok": False, "erro": "ação desconhecida"}, 400)
            except bm.Erro as e:
                return self._json({"ok": False, "erro": str(e)}, 400)
        if url.path == "/api/recados":  # 📣 prévia · enviar (senha) · pausar · continuar · cancelar
            import recados
            ac, ln = str(dados.get("acao") or ""), dados.get("linha") or 1
            try:
                if ac == "previa":
                    return self._json(dict(recados.previa(ln, dados.get("texto"), dados.get("quem") or "todos",
                                                          int(dados.get("dias") or 30)), ok=True))
                if ac == "enviar":
                    if not senha_confere(str(dados.get("senha") or "")):
                        return self._json({"ok": False, "erro": ERRO_SENHA}, 403)
                    a = recados.criar(ln, dados.get("texto"), dados.get("quem") or "todos", int(dados.get("dias") or 30))
                    rotinas.avisar_telegram(f"📣 Recado da Juliana começou: {len(a['alvos'])} cliente(s), cada um com um "
                                            "texto diferente (acompanhe no painel → 💬 Conversas → 📣 Recado).")
                    return self._json(dict(recados.estado(ln), ok=True))
                if ac in ("pausar", "continuar", "cancelar"):
                    return self._json(dict(recados.mudar(ln, ac), ok=True))
                return self._json({"ok": False, "erro": "ação desconhecida"}, 400)
            except ValueError as e:
                return self._json({"ok": False, "erro": str(e)}, 400)
        if url.path == "/api/laboratorio":  # 🧪 ações do laboratório
            import laboratorio as lab
            ac = dados.get("acao")
            try:
                if ac == "iniciar":
                    return self._json({"ok": True, "id": lab.iniciar(dados.get("tipo") or "rodar", dados.get("ids") or None)})
                if ac == "parar":
                    return self._json({"ok": lab.parar(str(dados.get("id") or ""))})
                if ac == "cenario_texto":
                    return self._json({"ok": True, "id": lab.cenario_de_texto(dados.get("texto"))})
                if ac == "cenarios_reais":
                    threading.Thread(target=lab.cenarios_de_reais, args=(max(1, min(int(dados.get("n") or 10), 30)),), daemon=True).start()
                    return self._json({"ok": True, "msg": "criando os cenários a partir das conversas reais… (1–3 min)"})
                if ac == "cenario_salvar":
                    return self._json({"ok": True, "id": lab.cenario_salvar(dados.get("cenario") or {})})
                if ac == "cenario_apagar":
                    return self._json({"ok": lab.cenario_apagar(str(dados.get("id") or ""))})
                if ac == "avaliar":
                    return self._json({"ok": lab.avaliar(str(dados.get("rodada") or ""), str(dados.get("cenario") or ""),
                                                         bool(dados.get("ok")), dados.get("comentario") or "")})
                if ac == "aplicar":
                    return self._json({"ok": True, "feitos": lab.aplicar_pacote(str(dados.get("rodada") or ""), dados.get("itens"))})
                if ac == "cfg":
                    return self._json({"ok": True, "cfg": lab.salvar_cfg(dados.get("cfg") or {})})
            except (ValueError, KeyError) as e_l:
                return self._json({"ok": False, "erro": str(e_l)}, 400)
            except Exception as e_l:  # noqa: BLE001
                return self._json({"ok": False, "erro": f"{type(e_l).__name__}: {str(e_l)[:200]}"}, 500)
            return self._json({"ok": False, "erro": "ação desconhecida"}, 400)
        if url.path == "/api/cerebro-atend":  # (nome próprio: “/api/cerebro” é o cérebro do Jarvis, e respondia no lugar deste) 🧠 ações do cérebro do atendimento
            import cerebro_atend as cb
            ac = dados.get("acao")
            try:
                if ac in ("retomar_todos",) or (ac == "cfg" and (dados.get("cfg") or {}).get("retomar") == "auto"
                                                 and cb.cfg().get("retomar") != "auto"):
                    if not self._senha_ok(dados):  # manda mensagem para vários clientes: pede a senha do painel
                        return self._json({"ok": False, "erro": "senha do painel incorreta", "senha": True}, 403)
                if ac == "cfg":
                    return self._json({"ok": True, "cfg": cb.salvar_cfg(dados.get("cfg") or {})})
                if ac == "revisar":
                    threading.Thread(target=cb.revisar, kwargs={"forcar": True}, daemon=True).start()
                    return self._json({"ok": True, "msg": "revisando… (a lista atualiza sozinha)"})
                if ac == "consolidar":
                    return self._json({"ok": True, "msg": cb.consolidar(forcar=True)})
                if ac == "simular":
                    extras = [x for x in str(dados.get("msgs") or "").splitlines() if x.strip()][:6]
                    threading.Thread(target=cb.simular, args=(extras,), daemon=True).start()
                    return self._json({"ok": True, "msg": "simulando… (leva 1–2 min)"})
                if ac == "ordem":
                    return self._json({"ok": True, **cb.ordem(dados.get("texto"))})
                if ac == "retomar":
                    return self._json({"ok": True, "enviado": cb.retomar(str(dados.get("chave") or ""), dados.get("instrucao"))})
                if ac == "retomar_todos":
                    return self._json({"ok": True, "msg": f"{cb.retomar_todos()} conversa(s) na fila (saem com 1–2 min de intervalo)"})
                if ac == "ignorar":
                    return self._json({"ok": cb.ignorar(str(dados.get("chave") or ""))})
                if ac == "app_salvar":
                    return self._json({"ok": True, "app": cb.app_salvar(dados.get("app") or {})})
                if ac == "app_apagar":
                    return self._json({"ok": cb.app_apagar(str(dados.get("id") or ""))})
                if ac == "app_print":
                    import base64 as b64m
                    bruto = b64m.b64decode(str(dados.get("b64") or "").split(",")[-1])
                    return self._json({"ok": True, "f": cb.app_print(str(dados.get("id") or ""), bruto),
                                       "msg": "guardado: o cérebro está olhando o print (1 min)"})
                if ac == "app_print_apagar":
                    return self._json({"ok": cb.print_apagar(str(dados.get("id") or ""), str(dados.get("f") or ""))})
                if ac == "app_link":
                    return self._json({"ok": True, "link": cb.app_link(str(dados.get("id") or ""), dados.get("url"))})
                if ac == "app_analisar":
                    return self._json({"ok": True, "visao": cb.app_analisar(str(dados.get("id") or ""))})
                if ac == "diretriz_add":
                    return self._json({"ok": True, "d": cb.diretriz_add(dados.get("texto"), dados.get("para") or "todos")})
                if ac == "diretriz":
                    return self._json({"ok": cb.diretriz_mudar(str(dados.get("id") or ""), dados.get("estado"))})
                if ac == "modelo_apagar":
                    return self._json({"ok": cb.modelo_apagar(str(dados.get("id") or ""))})
                if ac == "visao":  # 👁 testa de novo quais modelos enxergam imagem
                    import atendimento as at_v
                    return self._json({"ok": True, "ok_modelos": at_v.modelos_visao(forcar=True),
                                       "visao": {k: v for k, v in at_v._VISAO.items() if k != "codigo"}})
                if ac == "diagnosticar":
                    return self._json({"ok": True, **cb.diagnosticar(str(dados.get("chave") or ""))})
                if ac == "prontas_revisar":
                    return self._json({"ok": True, "propostas": cb.prontas_revisar()})
                if ac == "pronta_aplicar":
                    return self._json({"ok": cb.pronta_aplicar(str(dados.get("chave") or ""), dados.get("texto"))})
            except (ValueError, KeyError) as e_cb:
                return self._json({"ok": False, "erro": str(e_cb)}, 400)
            except Exception as e_cb:  # noqa: BLE001
                return self._json({"ok": False, "erro": f"{type(e_cb).__name__}: {str(e_cb)[:200]}"}, 500)
            return self._json({"ok": False, "erro": "ação desconhecida"}, 400)
        if url.path == "/api/oficiais":  # 📌 salvar as informações oficiais
            import oficiais
            try:
                return self._json({"ok": True, "oficiais": oficiais.salvar(dados.get("oficiais") or {})})
            except ValueError as e_of:
                return self._json({"ok": False, "erro": str(e_of)}, 400)
        if url.path == "/api/conhecimento":  # 📚 salvar o guia · apagar uma lição
            import conhecimento
            if dados.get("acao") == "guia":
                return self._json({"ok": True, "guia": conhecimento.salvar_guia(dados.get("texto") or "")})
            if dados.get("acao") == "apagar_licao":
                conhecimento.apagar_licao(str(dados.get("id") or ""))
                return self._json({"ok": True})
            return self._json({"ok": False, "erro": "ação desconhecida"}, 400)
        if url.path == "/api/auditoria":  # 🕵️ salvar_cfg · assumir · devolver · resolver · instruir · aviso
            import auditor
            import aviso_momento
            ac, cid = str(dados.get("acao") or ""), str(dados.get("id") or "").upper()
            try:
                if ac == "salvar_cfg":
                    return self._json({"ok": True, "cfg": auditor.salvar_cfg(dados.get("cfg") or {})})
                if ac == "aviso":
                    a = aviso_momento.definir(dados.get("texto") or "", dados.get("horas") or 6)
                    return self._json({"ok": True, "aviso": a})
                if ac == "assumir":
                    auditor.assumir(cid, por="painel")
                elif ac == "devolver":
                    auditor.devolver(cid)
                elif ac == "resolver":
                    auditor.devolver(cid, "resolvido", "você marcou no painel")
                elif ac == "bonus":  # 🎁 dias a mais (MED / fidelização)
                    venc = auditor.aplicar_bonus(cid, dados.get("dias"), quem="você (painel)")
                    return self._json({"ok": True, "texto": f"🎁 vence agora em {venc}", "caso": auditor.caso(cid)})
                elif ac == "instruir":
                    mats = [m for m in re.findall(r"\bm\d{1,4}\b", str(dados.get("materiais") or ""))]
                    enviado = auditor.instruir(cid, dados.get("texto") or "", (), mats)
                    return self._json({"ok": True, "enviado": enviado, "caso": auditor.caso(cid)})
                else:
                    return self._json({"ok": False, "erro": "ação desconhecida"}, 400)
                return self._json({"ok": True, "caso": auditor.caso(cid)})
            except ValueError as e:
                return self._json({"ok": False, "erro": str(e)}, 400)
            except Exception as e:  # noqa: BLE001
                return self._json({"ok": False, "erro": f"{type(e).__name__}: {str(e)[:160]}"}, 500)
        if url.path == "/api/materiais":  # 🎬 editar · pausar · ativar · apagar · mandar para mim (teste)
            import materiais
            ac, ln, mid = str(dados.get("acao") or ""), dados.get("linha") or 1, str(dados.get("id") or "")
            try:
                if ac == "editar":
                    return self._json({"ok": True, "item": materiais.editar(ln, mid, dados.get("titulo"), dados.get("quando"),
                                                                             dados.get("legenda"))})
                if ac in ("pausar", "ativar"):
                    return self._json({"ok": True, "item": materiais.editar(ln, mid, ativo=ac == "ativar")})
                if ac == "apagar":
                    materiais.apagar(ln, mid)
                    return self._json({"ok": True})
                if ac == "testar":  # manda para o seu WhatsApp, do jeito que o cliente recebe
                    at_m = linhas.modulos(ln)[0]
                    dono = at_m._chat_dono()
                    if not dono:
                        return self._json({"ok": False, "erro": "cadastre o seu número em Atendimento → Dono"}, 400)
                    r = materiais.enviar(at_m, dono, [mid], ln)
                    ok = r and r[0][1]
                    return self._json({"ok": bool(ok), "texto": "📲 mandei para o seu WhatsApp" if ok else "",
                                       "erro": "" if ok else (r[0][2] if r else "?")})
                return self._json({"ok": False, "erro": "ação desconhecida"}, 400)
            except materiais.Erro as e:
                return self._json({"ok": False, "erro": str(e)}, 400)
        if url.path == "/api/resumo/visto":
            import resumo_atend
            resumo_atend.marcar_visto()
            return self._json({"ok": True})
        if url.path == "/api/telegram/enviar":  # escreve no Telegram do Jarvis como se fosse você no app
            import telegram_espelho
            try:
                telegram_espelho.do_painel(dados.get("texto"))
            except ValueError as e:
                return self._json({"ok": False, "erro": str(e)}, 400)
            return self._json({"ok": True})
        if url.path == "/api/servidores/form":  # campos para editar (sem senhas) + chave pública do Jarvis
            import servidores as srv_mod
            try:
                f_s = srv_mod.formulario(str(dados.get("nome") or "")) if dados.get("nome") else {}
            except Exception as e:  # noqa: BLE001
                return self._json({"ok": False, "erro": str(e)}, 400)
            try:
                chave_p = srv_mod.chave_publica()
            except Exception as e:  # noqa: BLE001
                chave_p = f"(não consegui gerar a chave: {e})"
            return self._json({"ok": True, "form": f_s, "chave": chave_p})
        if url.path == "/api/servidores/salvar":  # cadastrar/editar pelo painel (pede a senha do painel)
            if not self._senha_ok(dados):
                return self._json({"ok": False, "erro": "senha do painel incorreta"}, 403)
            import servidores as srv_mod
            try:
                nome_s, mud = srv_mod.salvar_painel(dados.get("servidor") or {})
            except srv_mod.Erro as e:
                return self._json({"ok": False, "erro": str(e)}, 400)
            rotinas.avisar_telegram(f"🛠 Servidor “{nome_s}” alterado pelo painel: " + "; ".join(mud))
            try:
                teste = srv_mod.testar(nome_s)
            except Exception as e:  # noqa: BLE001
                teste = f"❌ {e}"
            return self._json({"ok": True, "nome": nome_s, "mudancas": mud, "teste": teste})
        if url.path == "/api/servidores/testar":
            import servidores as srv_mod
            try:
                return self._json({"ok": True, "teste": srv_mod.testar(str(dados.get("nome") or ""))})
            except Exception as e:  # noqa: BLE001
                return self._json({"ok": False, "erro": str(e)}, 400)
        if url.path == "/api/servidores/verificar":
            if vigia_servidores.STATUS["rodando"]:
                return self._json({"ok": False, "erro": "já estou verificando"}, 409)
            threading.Thread(target=vigia_servidores.rodada, daemon=True).start()
            return self._json({"ok": True})
        if url.path in ("/api/pessoal/falar", "/api/pessoal/missao"):  # conversa com o Reginaldo no painel
            import reginaldo
            if url.path.endswith("/falar"):
                t = str(dados.get("texto") or "").strip()[:6000]
                if not t:
                    return self._json({"ok": False, "erro": "escreva a mensagem"}, 400)
                try:
                    n = reginaldo.na_fila(t, "painel")
                except RuntimeError as e:
                    return self._json({"ok": False, "erro": str(e)})
                return self._json({"ok": True, "fila": n})
            try:
                m = reginaldo.missao_mudar(str(dados.get("id") or ""), nota=dados.get("nota"),
                                           estado=dados.get("estado"))
            except ValueError as e:
                return self._json({"ok": False, "erro": str(e)}, 400)
            return self._json({"ok": True, "missao": m})
        if url.path.startswith("/api/pessoal/"):
            import pessoal
            a_p = url.path.rsplit("/", 1)[1]
            try:
                if a_p == "google_iniciar":
                    r = pessoal.cofre("/google/iniciar")
                elif a_p == "google_codigo":
                    r = pessoal.cofre("/google/codigo", url=str(dados.get("url") or ""))
                elif a_p in ("confirmar", "cancelar"):
                    r = {"texto": pessoal.confirmacao(("ok " if a_p == "confirmar" else "cancela ") + str(dados.get("codigo") or ""))
                         or "🔐 o código tem 6 dígitos"}
                elif a_p == "lista_add":
                    r = {"faltando": pessoal.lista_adicionar(str(dados.get("itens") or ""))}
                elif a_p == "lista_ok":
                    r = {"faltando": pessoal.lista_marcar(str(dados.get("itens") or ""), remover=bool(dados.get("remover")))}
                elif a_p == "lista_limpar":
                    r = {"faltando": pessoal.lista_limpar()}
                elif a_p == "roteiro_ver":
                    r = pessoal.roteiro(str(dados.get("id") or ""))
                elif a_p == "roteiro_salvar":
                    r = {"id": pessoal.salvar_roteiro(str(dados.get("titulo") or ""), dados.get("texto"), dados.get("id"))}
                elif a_p == "nota_add":
                    r = {"nota": pessoal.nota_add(str(dados.get("titulo") or ""), str(dados.get("texto") or ""),
                                                  [t for t in str(dados.get("tags") or "").replace(",", " ").split() if t],
                                                  quem="dono (painel)")}
                elif a_p == "nota_apagar":
                    pessoal.nota_apagar(str(dados.get("id") or ""))
                    r = {}
                elif a_p == "roteiro_apagar":
                    pessoal.apagar_roteiro(str(dados.get("id") or ""))
                    r = {}
                else:
                    return self._json({"ok": False, "erro": "ação desconhecida"}, 404)
                return self._json(dict(r, ok=True))
            except pessoal.Erro as e:
                return self._json({"ok": False, "erro": str(e)}, 400)
        if url.path in ("/api/voz-dono/concluir", "/api/voz-dono/config", "/api/voz-dono/apagar"):
            import voz_dono
            try:
                acao_v = url.path.rsplit("/", 1)[1]
                r = (voz_dono.concluir_cadastro() if acao_v == "concluir" else voz_dono.apagar() if acao_v == "apagar"
                     else voz_dono.salvar(dados))
                return self._json(dict(r, ok=True))
            except (ValueError, OSError, RuntimeError) as e:
                return self._json({"ok": False, "erro": f"{e}"}, 400)
        if url.path in ("/api/escritorio/mesa", "/api/escritorio/apagar"):
            try:
                if url.path.endswith("apagar"):
                    escritorio.apagar_mesa(str(dados.get("id") or ""))
                    return self._json({"ok": True})
                return self._json({"ok": True, "id": escritorio.salvar_mesa(dados)})
            except ValueError as e:
                return self._json({"ok": False, "erro": str(e)}, 400)
        if url.path == "/api/atendente":
            import atendente
            n = self._linha(url)
            texto_at = (dados.get("texto") or "").strip()
            voz_at = bool(dados.get("voz"))
            if not texto_at:
                return self._json({"erro": "escreva a mensagem"}, 400)
            if atendente.ocupado(n):
                return self._json({"erro": "o agente ainda está respondendo a mensagem anterior"}, 409)
            threading.Thread(target=atendente._seguro, args=(atendente.conversar, texto_at, n, "painel", None),
                             kwargs={"voz": voz_at}, daemon=True).start()
            return self._json({"ok": True})
        if url.path == "/api/gateway":
            import chaves
            acao = str(dados.get("acao") or "")
            if acao == "testar":
                r = chaves.diagnostico_gateway(str(dados.get("modelo") or ""))
                return self._json({"ok": True, "texto": chaves.texto_diagnostico(r), "cru": r})
            if acao in ("salvar", "voltar"):
                if not senha_confere(dados.get("senha")):
                    return self._json({"ok": False, "erro": ERRO_SENHA}, 403)
                try:
                    info = chaves.definir_gateway(dados) if acao == "salvar" else chaves.gateway_voltar_env()
                except ValueError as e:
                    return self._json({"ok": False, "erro": str(e)}, 400)
                core._cache_gateway.update(quando=0, dados=None)
                try:
                    rotinas.avisar_telegram(f"🌐 Gateway do Claude {'alterado' if acao == 'salvar' else 'voltou ao .env'} "
                                            f"pelo painel: {info['base']} (chave {info['final'] or '—'})")
                except Exception:  # noqa: BLE001
                    pass
                return self._json({"ok": True, "info": info})
            return self._json({"ok": False, "erro": "ação desconhecida"}, 400)
        if url.path == "/api/reunioes":
            import reuniao
            try:
                if dados.get("acao") == "salvar":
                    return self._json({"ok": True, "config": reuniao.salvar_config(dados)})
                if dados.get("acao") == "iniciar":
                    reuniao.iniciar_do_painel(dados.get("pauta"), [str(x) for x in (dados.get("quem") or [])],
                                              bool(dados.get("whatsapp", True)))
                    return self._json({"ok": True})
            except ValueError as e:
                return self._json({"ok": False, "erro": str(e)}, 400)
            return self._json({"ok": False, "erro": "ação desconhecida"}, 400)
        if url.path == "/api/xtream":  # 📡 salvar, conferir agora, simular reclamação
            import xtream
            acao = str(dados.get("acao") or "")
            try:
                if acao == "salvar":
                    return self._json({"ok": True, "config": xtream.salvar(dados)})
                if acao == "testar":
                    r = xtream.rodada(avisar=False)
                    if r.get("erro"):
                        return self._json({"ok": False, "erro": r["erro"], "resumo": xtream.resumo_texto()})
                    return self._json({"ok": True, "resumo": xtream.resumo_texto()})
                if acao == "bouquets":
                    return self._json({"ok": True, "bouquets": xtream.bouquets()})
                if acao == "diagnostico":
                    r = xtream.diagnostico(str(dados.get("login") or ""), str(dados.get("canal") or ""),
                                           avisar=False, registrar=False)
                    return self._json({"ok": True, "tipo": r["tipo"], "cliente": r["cliente"], "dono": r["dono"]})
            except Exception as e:  # noqa: BLE001
                return self._json({"ok": False, "erro": str(e)[:300]})
            return self._json({"ok": False, "erro": "ação desconhecida"}, 400)
        if url.path == "/api/jogos/destaque":  # ⭐ salvar nome/origem/espelhar, apagar ou sugerir o camisa 10
            import destaques
            import jogos
            acao = str(dados.get("acao") or "salvar")
            time_nome = str(dados.get("time") or "").strip()
            try:
                if acao == "apagar":
                    destaques.apagar(time_nome)
                elif acao == "sugerir":
                    jogo = next((j for j in ((jogos.do_dia() or {}).get("jogos") or [])
                                 if time_nome in (j.get("casa"), j.get("fora"))), None)
                    if not jogo:
                        return self._json({"erro": "esse time não está nos jogos de hoje"}, 400)
                    nome = destaques.sugerir_camisa10(jogo, "casa" if jogo.get("casa") == time_nome else "fora")
                    return self._json({"ok": True, "sugestao": nome})
                elif acao == "ligar":
                    jogos.salvar_config({"destaques_reais": bool(dados.get("ligado"))})
                elif acao == "auto":
                    jogos.salvar_config({"destaques_auto": bool(dados.get("ligado"))})
                elif acao == "prompt":
                    jogos.salvar_config({"arte_prompt_extra": str(dados.get("texto") or "")})
                    return self._json({"ok": True})
                elif acao == "buscar_fotos":
                    try:
                        fotos = destaques.buscar_fotos(dados.get("jogador"), time_nome)
                    except RuntimeError as e:
                        return self._json({"erro": str(e)}, 502)
                    return self._json({"ok": True, "fotos": fotos})
                elif acao == "usar_foto":
                    try:
                        destaques.usar_foto_commons(time_nome, str(dados.get("titulo") or ""), str(dados.get("jogador") or ""))
                    except (OSError, RuntimeError) as e:
                        return self._json({"erro": f"não consegui baixar: {str(e)[:150]}"}, 502)
                else:
                    destaques.salvar(time_nome, jogador=dados.get("jogador"), origem=dados.get("origem"),
                                     espelhar=dados.get("espelhar"))
            except ValueError as e:
                return self._json({"erro": str(e)}, 400)
            return self._json({"ok": True, "destaques": destaques.lista()})
        if url.path == "/api/jogos/uniforme_texto":  # descrição do uniforme de um time (corrigir/apagar)
            import jogos_arte
            try:
                jogos_arte.salvar_descricao(str(dados.get("time") or ""), str(dados.get("texto") or ""))
            except ValueError as e:
                return self._json({"erro": str(e)}, 400)
            return self._json({"ok": True, "descricoes": jogos_arte.descricoes()})
        if url.path.startswith("/api/chaves/"):
            import chaves
            acao = url.path.rsplit("/", 1)[1]
            env = str(dados.get("env") or "")
            if acao == "testar":
                return self._json(chaves.testar(env))
            if acao in ("conexao_sair", "conexao_entrar", "conexao_concluir", "conexao_adicionar", "conexao_remover"):
                if acao != "conexao_concluir" and not senha_confere(dados.get("senha")):
                    return self._json({"erro": ERRO_SENHA}, 403)
                cid = str(dados.get("id") or "")
                try:
                    if acao == "conexao_adicionar":  # mais uma conta do Canva: registra e já começa o login
                        cid = chaves.conexao_adicionar_canva()
                        r = {"ok": True, "id": cid, "url": chaves.conexao_entrar(cid)}
                    elif acao == "conexao_remover":
                        chaves.conexao_remover(cid)
                        r = {"ok": True}
                    elif acao == "conexao_sair":
                        r = {"ok": True, "texto": chaves.conexao_sair(cid)}
                    elif acao == "conexao_entrar":
                        r = {"ok": True, "url": chaves.conexao_entrar(cid)}
                    else:
                        r = {"ok": True, "texto": chaves.conexao_concluir(cid, dados.get("endereco"))}
                except Exception as e:  # noqa: BLE001
                    return self._json({"erro": str(e)[:400]}, 400)
                if acao in ("conexao_sair", "conexao_concluir", "conexao_remover"):
                    try:
                        rotinas.avisar_telegram(f"🔑 {chaves.CONEXOES.get(cid, cid)}: "
                                                + {"conexao_sair": "saiu da conta pelo painel", "conexao_remover":
                                                   "conta extra removida pelo painel"}.get(acao, "conta conectada pelo painel"))
                    except Exception:  # noqa: BLE001
                        pass
                return self._json(r)
            if acao in ("definir", "remover"):  # muda chave: confirma a senha do painel de novo
                if not senha_confere(dados.get("senha")):
                    return self._json({"erro": ERRO_SENHA}, 403)
                try:
                    if acao == "definir":
                        final = chaves.definir(env, dados.get("valor"))
                    else:
                        chaves.remover(env, voltar_env=bool(dados.get("voltar_env")))
                        final = ""
                except ValueError as e:
                    return self._json({"erro": str(e)}, 400)
                nome = chaves.CATALOGO.get(env, (env,))[0]
                try:
                    rotinas.avisar_telegram(f"🔑 Chave {'trocada' if acao == 'definir' else 'removida'} pelo painel: "
                                            f"{nome}" + (f" (final {final})" if final else ""))
                except Exception:  # noqa: BLE001
                    pass
                return self._json({"ok": True, "final": final})
            return self._json({"erro": "ação desconhecida"}, 404)
        if url.path == "/api/voz/salvar":
            import elevenlabs
            try:
                return self._json(elevenlabs.salvar(dados))
            except ValueError as e:
                return self._json({"erro": str(e)}, 400)
        if url.path == "/api/voz/testar":
            import elevenlabs
            try:
                if urllib.parse.parse_qs(url.query).get("agente", [""])[0] == "reginaldo":
                    import reginaldo
                    ogg, origem = reginaldo.gerar_ogg("Oi, Juanilson! Aqui é o Reginaldo, seu assistente pessoal. "
                                                      "Pode me mandar áudio ou texto que eu cuido do resto.")
                else:
                    ogg, origem = elevenlabs.testar()
            except Exception as e:  # noqa: BLE001
                return self._json({"erro": str(e)[:200]}, 500)
            self.send_response(200)
            self.send_header("Content-Type", "audio/ogg")
            self.send_header("Content-Length", str(len(ogg)))
            self.send_header("X-Origem", origem)
            self.end_headers()
            self.wfile.write(ogg)
            return
        if url.path == "/api/mensagem":
            texto = (dados.get("texto") or "").strip()
            if dados.get("anexos"):
                return self._json({"erro": iniciar_com_anexos(texto, dados["anexos"])})
            if not texto:
                return self._json({"erro": "Escreva uma mensagem."}, 400)
            return self._json({"erro": iniciar(texto, veio_de_audio=False)})
        if url.path == "/api/cerebro":
            import cerebro
            try:
                return self._json({"ok": True, **cerebro.salvar(dados)})
            except ValueError as e:
                return self._json({"ok": False, "erro": str(e)}, 400)
        if url.path == "/api/config":
            est = estado.ler()
            if dados.get("projeto") in core.listar_projetos():
                est["projeto"] = dados["projeto"]
                import site_previa
                if not site_previa.PREVIA["desligada"]:  # a prévia acompanha o projeto escolhido
                    threading.Thread(target=site_previa.garantir_previa, args=(dados["projeto"],), daemon=True).start()
            if dados.get("audio") in ("auto", "sempre", "nunca"):
                est["audio"] = dados["audio"]
            if isinstance(dados.get("agentes"), bool):
                est["agentes"] = dados["agentes"]
            estado.salvar(est)
            return self._json({"ok": True})
        if url.path.startswith("/api/projeto/novo") or url.path.startswith("/api/github/"):
            try:
                est = estado.ler()
                if url.path == "/api/projeto/novo":
                    nome = (dados.get("nome") or "").strip()
                    projetos.criar(nome)
                    est["projeto"] = nome
                    estado.salvar(est)
                    msg = f"✅ Projeto {nome} criado"
                    if dados.get("github"):
                        projetos.criar_repo(nome, privado=dados.get("privado", True))
                        msg += " e repositório criado no GitHub"
                elif url.path == "/api/github/clonar":
                    nome = projetos.clonar((dados.get("repo") or "").strip())
                    est["projeto"] = nome
                    estado.salvar(est)
                    msg = f"⬇️ {dados.get('repo')} clonado em {nome}"
                elif not est["projeto"]:
                    return self._json({"erro": "Escolha um projeto primeiro."}, 400)
                elif url.path == "/api/github/criar":
                    projetos.criar_repo(est["projeto"], privado=dados.get("privado", True))
                    msg = f"✅ Repositório {est['projeto']} criado no GitHub"
                elif url.path == "/api/github/enviar":
                    msg = "⬆️ " + projetos.enviar(est["projeto"], dados.get("mensagem", ""))
                elif url.path == "/api/github/atualizar":
                    msg = "🔄 " + projetos.atualizar(est["projeto"])
                else:
                    return self._json({"erro": "não encontrado"}, 404)
                publicar({"tipo": "info", "texto": msg})
                return self._json({"ok": True, "msg": msg})
            except projetos.Erro as e:
                return self._json({"erro": str(e)}, 400)
        if url.path == "/api/site/acao":
            import site_previa
            a = dados.get("acao")
            proj = estado.ler()["projeto"]
            if not proj:
                return self._json({"erro": "Escolha um projeto primeiro."}, 400)
            if site_previa.ocupado(proj):
                return self._json({"erro": f"Já estou fazendo {site_previa.ocupado(proj)}."}, 409)
            if a == "corrigir":
                erro = iniciar(site_previa.PROMPT_CORRIGIR, False)
                return self._json({"erro": erro}, 409) if erro else self._json({"ok": True})
            if a not in ("print", "testar"):
                return self._json({"erro": "ação inválida"}, 400)
            paginas = [p.strip() for p in str(dados.get("paginas") or "").replace(",", " ").split() if p.strip().startswith("/")]
            threading.Thread(target=site_no_painel, args=(a, str(dados.get("url") or "").strip(), paginas or None),
                             daemon=True).start()
            return self._json({"ok": True})
        if url.path == "/api/previa":
            try:
                msg = previa(dados.get("acao", "iniciar"))
                publicar({"tipo": "sistema", "texto": msg})
                return self._json({"ok": True, "msg": msg, "porta": PORTA_PREVIA})
            except projetos.Erro as e:
                return self._json({"erro": str(e)}, 400)
        if url.path == "/api/kb/ideia":
            texto = (dados.get("texto") or "").strip()
            if not texto:
                return self._json({"erro": "Escreva a ideia."}, 400)
            caminho = kb.salvar("ideias", texto.split("\n")[0][:70], texto, tags=["ideia"], projeto=estado.ler()["projeto"])
            publicar({"tipo": "info", "texto": f"💡 Ideia guardada: {caminho}"})
            return self._json({"ok": True, "caminho": caminho})
        if url.path == "/api/parar":
            return self._json({"ok": pool.de(estado.ler()["projeto"]).parar()})
        if url.path == "/api/novo":
            est = estado.ler()
            est["sessoes"].pop(est["projeto"], None)
            estado.salvar(est)
            publicar({"tipo": "sistema", "texto": "Conversa nova iniciada neste projeto."})
            return self._json({"ok": True})
        return self._json({"erro": "não encontrado"}, 404)


LOGIN = """<!doctype html><html lang="pt-br"><head><meta charset="utf-8"><link rel="manifest" href="/manifest.webmanifest">
<link rel="apple-touch-icon" href="/static/icone-apple-180.png"><meta name="theme-color" content="#05090f">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Jarvis</title>
<style>body{font-family:system-ui,sans-serif;background:#1e1e1e;color:#eee;display:flex;align-items:center;
justify-content:center;height:100vh;margin:0}form{background:#2a2a2a;padding:28px;border-radius:12px;width:280px}
input,button{width:100%;padding:10px;margin-top:10px;border-radius:8px;border:1px solid #444;background:#1e1e1e;
color:#eee;font-size:16px;box-sizing:border-box}button{background:#3b82f6;border:0;cursor:pointer}.erro{color:#f87171}
</style></head><body><form method="post" action="/login"><h2 style="margin:0">Jarvis</h2>
<input type="password" name="senha" placeholder="Senha" autofocus><button>Entrar</button><!--erro--></form></body></html>"""


def main():
    if not SENHA:
        raise SystemExit("Defina PASSWORD (ou JARVIS_WEB_PASSWORD) no .env.claude")
    print(f"Jarvis Web na porta {PORTA}", flush=True)
    carregar_historico()
    threading.Thread(target=kb.garantir, daemon=True).start()
    kb.iniciar_sincronizacao_periodica(10)
    import site_previa
    site_previa.vigiar_previa(lambda: estado.ler()["projeto"])  # prévia sempre ligada no projeto atual
    import resumo_atend
    resumo_atend.iniciar()  # 📋 avisos da Juliana em resumo
    try:
        import recados
        recados.iniciar()  # 📣 retoma um recado que estava saindo antes de reiniciar
        import auditor
        auditor.iniciar()  # 🕵️ avisos em lote, resumo nos horários, devolve casos parados
        import cerebro_atend
        cerebro_atend.iniciar()  # 🧠 revisa as conversas, aprende com os erros, retoma pendentes
    except Exception as e_r:  # noqa: BLE001
        print("recados:", e_r, flush=True)

    def _vigiar_propostas():  # 🗄 proposta nova do Jarvis → código (só na memória daqui) + aviso no Telegram
        import banco_mudancas as bm
        while True:
            time.sleep(3)
            try:
                bm.anunciar_novas()
            except Exception as e:  # noqa: BLE001
                print("propostas do banco:", e, flush=True)
    threading.Thread(target=_vigiar_propostas, daemon=True, name="banco-propostas").start()
    ThreadingHTTPServer(("0.0.0.0", PORTA), Handler).serve_forever()


if __name__ == "__main__":
    main()
