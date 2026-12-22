"""Gatilho seguro para rotinas automáticas (n8n ou qualquer agendador) e registro das execuções.

POST /api/gatilho  (cabeçalho: Authorization: Bearer <JARVIS_GATILHO_TOKEN>)
{
  "rotina":  "Pesquisa semanal",          nome que aparece no escritório e nos avisos
  "acao":    "hermes" | "jarvis" | "pesquisar" | "tendencias" | "ideia" | "avisar" | "status" | "atender"
             | "pagamento" (texto) | "painel_consultar" (login) | "painel_teste" (telefone)
             | "previa" (liga a prévia do projeto e devolve o link)
             | "site_testar" (testa o site do projeto ou "url"; "so_se_problema": true só avisa se houver falha),
  "texto":   "o pedido",
  "projeto": "pasta do projeto" (opcional; padrão: o projeto atual do painel),
  "avisar":  true                          manda o resultado no Telegram
  "esperar": false                         true = devolve o resultado na resposta HTTP (até 15 min)
}

Regras: o Jarvis em rotina só analisa/testa/relata (edição e comandos perigosos bloqueados);
o Hermes continua só-leitura; nada de deploy, push ou banco de produção.
"""
import hmac
import json
import os
import re
import threading
import time
import urllib.parse
import urllib.request

import jarvis_core as core

TOKEN = os.environ.get("JARVIS_GATILHO_TOKEN", "").strip()
ARQ = os.path.join(core.CONFIG_DIR, "rotinas.jsonl")
ACOES = {"hermes", "jarvis", "pesquisar", "tendencias", "ideia", "avisar", "status", "atender",
         "pagamento", "avisar_dono_cofre", "reginaldo", "estrategista", "chatgpt", "instagram", "youtube", "reginaldo_ferramenta", "imagem", "painel_consultar", "painel_teste", "atendimento_cmd", "treinar_atendimento", "filme", "jogos",
         "previa", "site_testar"}
_lock = threading.Lock()


def autorizado(cabecalho):
    if not TOKEN:
        return False
    enviado = (cabecalho or "").removeprefix("Bearer ").strip()
    return hmac.compare_digest(enviado, TOKEN)


RECUSA = os.path.join(os.path.dirname(ARQ), "gatilho-recusas.json")


def registrar_recusa(motivo):
    """Guarda a última recusa do gatilho (para o diagnóstico do WhatsApp dizer o motivo exato)."""
    try:
        with open(RECUSA, "w", encoding="utf-8") as f:
            json.dump({"t": time.time(), "motivo": motivo}, f)
    except OSError:
        pass


def ultima_recusa():
    try:
        with open(RECUSA, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def registrar(item):
    item = dict(item, quando=item.get("quando") or time.strftime("%Y-%m-%d %H:%M:%S"))
    with _lock:
        try:
            os.makedirs(os.path.dirname(ARQ), exist_ok=True)
            with open(ARQ, "a", encoding="utf-8") as f:
                f.write(json.dumps(item, ensure_ascii=False) + "\n")
        except OSError as e:
            print("erro ao registrar rotina:", e, flush=True)


def listar(limite=30):
    try:
        linhas = open(ARQ, encoding="utf-8").read().splitlines()[-limite * 3:]
    except OSError:
        return []
    saida, vistos = [], set()
    for l in reversed(linhas):  # cada execução tem início e fim: mostra só o registro mais recente
        try:
            item = json.loads(l)
        except json.JSONDecodeError:
            continue
        if item.get("id") in vistos:
            continue
        vistos.add(item.get("id"))
        saida.append(item)
    return saida[:limite]


def avisar_telegram(texto):
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chats = [c.strip() for c in os.environ.get("TELEGRAM_CHAT_ID", "").split(",") if c.strip()]
    if not token or not chats:
        return False
    try:  # 📨 Telegram no painel
        import telegram_espelho
        telegram_espelho.registrar("jarvis", texto, chats[0], "aviso")
    except Exception:  # noqa: BLE001
        pass
    ok = False
    for chat in chats:
        for i in range(0, len(texto), 3900):
            dados = urllib.parse.urlencode({"chat_id": chat, "text": texto[i:i + 3900]}).encode()
            try:
                urllib.request.urlopen(f"https://api.telegram.org/bot{token}/sendMessage", data=dados, timeout=20)
                ok = True
            except Exception as e:  # noqa: BLE001
                print("erro ao avisar no Telegram:", e, flush=True)
    return ok


TIPOS_ARQ = {"photo": ("sendPhoto", "image/png"), "video": ("sendVideo", "video/mp4"),
             "document": ("sendDocument", "text/markdown")}


def avisar_telegram_documento(caminho, legenda=""):
    """Manda um arquivo (relatório, planilha…) para o seu Telegram."""
    return avisar_telegram_foto(caminho, legenda, tipo="document")


def avisar_telegram_album(itens):
    """Manda fotos e vídeos juntos, num álbum só (até 10 por álbum). itens = [(caminho, "photo"|"video", legenda)].
    Se o álbum falhar, manda um por um."""
    import uuid
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chats = [c.strip() for c in os.environ.get("TELEGRAM_CHAT_ID", "").split(",") if c.strip()]
    itens = [i for i in itens if os.path.isfile(i[0]) and os.path.getsize(i[0]) < 49 * 1024 * 1024]
    if not token or not chats or not itens:
        return False
    if len(itens) == 1:
        return avisar_telegram_foto(itens[0][0], itens[0][2], tipo=itens[0][1])
    ok = True
    for ini in range(0, len(itens), 10):
        lote = itens[ini:ini + 10]
        if len(lote) == 1:
            ok = avisar_telegram_foto(lote[0][0], lote[0][2], tipo=lote[0][1]) and ok
            continue
        try:
            import telegram_espelho
            telegram_espelho.registrar("jarvis", f"[{len(lote)} fotos/vídeos] " + " · ".join(x[2] for x in lote if x[2])[:500],
                                       chats[0], "aviso")
        except Exception:  # noqa: BLE001
            pass
        midia = [{"type": t, "media": f"attach://f{n}", **({"caption": leg[:1000]} if leg else {}),
                  **({"supports_streaming": True} if t == "video" else {})} for n, (_, t, leg) in enumerate(lote)]
        for chat in chats:
            b = uuid.uuid4().hex
            partes = [f"--{b}\r\nContent-Disposition: form-data; name=\"chat_id\"\r\n\r\n{chat}\r\n".encode(),
                      f"--{b}\r\nContent-Disposition: form-data; name=\"media\"\r\n\r\n{json.dumps(midia)}\r\n".encode()]
            for n, (cam, t, _) in enumerate(lote):
                partes += [f"--{b}\r\nContent-Disposition: form-data; name=\"f{n}\"; filename=\"{os.path.basename(cam)}\"\r\n"
                           f"Content-Type: {'video/mp4' if t == 'video' else 'image/png'}\r\n\r\n".encode(),
                           open(cam, "rb").read(), b"\r\n"]
            partes.append(f"--{b}--\r\n".encode())
            req = urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMediaGroup", data=b"".join(partes),
                                         headers={"Content-Type": f"multipart/form-data; boundary={b}"})
            try:
                urllib.request.urlopen(req, timeout=180)
            except Exception as e:  # noqa: BLE001
                print("álbum no Telegram falhou, mandando um por um:", e, flush=True)
                for cam, t, leg in lote:
                    ok = avisar_telegram_foto(cam, leg, tipo=t) and ok
    return ok


def avisar_telegram_video(caminho, legenda=""):
    """Manda um MP4 para o seu Telegram (até 50 MB)."""
    return avisar_telegram_foto(caminho, legenda, tipo="video")


def avisar_telegram_foto(caminho, legenda="", tipo="photo"):
    """Manda uma imagem (PNG/JPG) para o seu Telegram."""
    import uuid
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chats = [c.strip() for c in os.environ.get("TELEGRAM_CHAT_ID", "").split(",") if c.strip()]
    if not token or not chats or not os.path.isfile(caminho) or os.path.getsize(caminho) > 49 * 1024 * 1024:
        return False
    dados = open(caminho, "rb").read()
    try:
        import telegram_espelho
        telegram_espelho.registrar("jarvis", f"[{ {'photo': 'foto', 'video': 'vídeo'}.get(tipo, 'arquivo') }] "
                                             f"{legenda or os.path.basename(caminho)}", chats[0], "aviso")
    except Exception:  # noqa: BLE001
        pass
    ok = False
    for chat in chats:
        b = uuid.uuid4().hex
        corpo = b"".join([
            f"--{b}\r\nContent-Disposition: form-data; name=\"chat_id\"\r\n\r\n{chat}\r\n".encode(),
            f"--{b}\r\nContent-Disposition: form-data; name=\"caption\"\r\n\r\n{legenda[:1000]}\r\n".encode(),
            f"--{b}\r\nContent-Disposition: form-data; name=\"{tipo}\"; filename=\"{os.path.basename(caminho)}\"\r\n"
            f"Content-Type: {TIPOS_ARQ.get(tipo, ('', 'application/octet-stream'))[1]}\r\n\r\n".encode(), dados, f"\r\n--{b}--\r\n".encode()])
        req = urllib.request.Request(f"https://api.telegram.org/bot{token}/{TIPOS_ARQ.get(tipo, ('sendDocument',))[0]}", data=corpo,
                                     headers={"Content-Type": f"multipart/form-data; boundary={b}"})
        try:
            urllib.request.urlopen(req, timeout=60)
            ok = True
        except Exception as e:  # noqa: BLE001
            print("erro ao mandar foto no Telegram:", e, flush=True)
    return ok


def _limpar_nome(nome):
    return re.sub(r"[^\w .:-]", "", str(nome or "rotina"))[:60] or "rotina"


def executar(dados, publicar, pool, estado):
    """Valida e executa um pedido do gatilho. Retorna (código_http, dict)."""
    if not isinstance(dados, dict):
        return 400, {"erro": "corpo deve ser JSON"}
    acao = str(dados.get("acao", "")).lower()
    if acao not in ACOES:
        return 400, {"erro": f"ação inválida; use uma de: {', '.join(sorted(ACOES))}"}
    if acao == "atender":  # WhatsApp: resposta rápida, sem registrar como rotina (seria ruído)
        import atendimento
        return 200, dict(atendimento.atender(dados), ok=True)
    if acao == "jogos":  # jogos do dia: gera (pesquisa canais) e, se pedido, manda imagem + texto no Telegram
        import jogos

        def _jogos():
            try:
                d = jogos.gerar(forcar=bool(dados.get("forcar", True)))
                if dados.get("avisar", True):
                    jogos.enviar_telegram(d)
                    try:  # e no grupo, se você ligou "mandar a lista do dia no grupo"
                        import jogos_alertas
                        jogos_alertas.lista_no_grupo(d)
                    except Exception as e:  # noqa: BLE001
                        print("lista no grupo:", e, flush=True)
                registrar({"id": f"jogos-{d['dia']}", "rotina": "Jogos do dia", "acao": "jogos", "projeto": "",
                           "ok": True, "resultado": f"{len(d['jogos'])} jogos · {d['canais_pesquisados']} canais pesquisados"})
            except Exception as e:  # noqa: BLE001
                avisar_telegram(f"⚽ Não consegui montar os jogos do dia: {type(e).__name__}: {e}"[:500])
        threading.Thread(target=_jogos, daemon=True).start()
        return 202, {"ok": True, "status": "gerando os jogos do dia (alguns minutos por causa da pesquisa de canais)"}
    if acao in ("previa", "site_testar"):
        import site_previa
        projeto = str(dados.get("projeto") or estado.ler()["projeto"] or "")
        if projeto not in core.listar_projetos():
            return 400, {"erro": f"projeto “{projeto}” não existe"}
        if acao == "previa":
            try:
                site_previa.garantir_previa(projeto)
            except ValueError as e:
                return 409, {"ok": False, "erro": str(e)}
            return 200, {"ok": True, "projeto": projeto, "url": site_previa.url_previa(str(dados.get("caminho") or "/"))}
        url = str(dados.get("url") or "").strip()
        if url and not url.lower().startswith(("http://", "https://")):
            return 400, {"erro": "url deve começar com http:// ou https://"}
        rotina = _limpar_nome(dados.get("rotina") or "Teste do site")
        so_problema, quer_aviso = bool(dados.get("so_se_problema")), bool(dados.get("avisar", True))

        def _testar():
            ok, saida, d = site_previa.rodar("testar", projeto, alvo=url or None)
            if not d:
                resultado = "o teste não terminou: " + saida[-400:]
                if quer_aviso:
                    avisar_telegram(f"🧪 {rotina} · {projeto}\n⚠️ {resultado}")
            else:
                c = d.get("contagem") or {}
                problema = c.get("CRÍTICO", 0) or c.get("ALTO", 0) or (d.get("jornadas") or {}).get("falhas", 0)
                resultado = f"nota {d.get('nota')}/100 · críticos {c.get('CRÍTICO', 0)} · altos {c.get('ALTO', 0)}"
                if quer_aviso and (problema or not so_problema):
                    avisar_telegram(f"🔁 {rotina} · {projeto}{' · ' + url if url else ''}\n\n" + site_previa.resumo_teste(d, 3500))
                    for cam in (d.get("prints_abs") or [])[:4]:
                        avisar_telegram_foto(cam, os.path.basename(cam))
            registrar({"id": f"{time.time():.3f}", "rotina": rotina, "acao": acao, "projeto": projeto,
                       "pedido": url or "pasta do projeto", "ok": bool(d), "resultado": resultado,
                       "quando": time.strftime("%Y-%m-%d %H:%M:%S")})
            publicar({"tipo": "info", "texto": f"🔁 Rotina “{rotina}”: {resultado}",
                      "prints": [x["arquivo"] for x in (d or {}).get("prints") or []]}, projeto)
        if dados.get("esperar"):
            _testar()
            d = site_previa.ultima(projeto) or {}
            return 200, {"ok": True, "nota": d.get("nota"), "contagem": d.get("contagem"), "jornadas": d.get("jornadas"),
                         "relatorio": d.get("relatorio_texto", "")[:8000]}
        threading.Thread(target=_testar, daemon=True).start()
        return 202, {"ok": True, "status": f"testando {url or projeto}; o resultado chega no Telegram"}
    if acao == "filme":  # /filme <nome> no Telegram: vídeo do filme/série com dados do TMDB
        import filmes
        q = str(dados.get("q") or "").strip()
        link = ""
        m_link = re.search(r"https?://\S+", q)
        if m_link:  # /filme Nome https://link-do-arquivo-do-trailer
            link, q = m_link.group(0), (q[:m_link.start()] + q[m_link.end():]).replace("|", " ").strip()
        if not q:
            return 400, {"erro": "diga o nome do filme ou da série"}
        try:
            escolhido, outros = filmes.melhor(q)
        except RuntimeError as e:
            return 200, {"ok": False, "texto": f"🎬 {e}"}
        if not escolhido:
            return 200, {"ok": False, "texto": f"🎬 Não achei “{q}” no TMDB. Tente o nome em português ou em inglês, com o ano."}
        if link:
            try:
                filmes.link_direto(link)  # recusa YouTube e links inválidos na hora
            except ValueError as e:
                return 200, {"ok": False, "texto": f"🎬 {e}"}
        try:
            filmes.gerar_fundo(escolhido["tipo"], escolhido["id"], link=link or None)
        except RuntimeError as e:
            return 200, {"ok": False, "texto": f"🎬 {e}"}
        t = (f"🎬 Gerando o vídeo de {escolhido['titulo']} ({escolhido['ano']})"
             + (" com os cortes do trailer do seu link" if link else
                " com os cortes do trailer que você enviou" if filmes.trailer_de(escolhido["tipo"], escolhido["id"]) else "")
             + ". Chega aqui em 1 a 3 minutos.")
        if outros:
            t += "\nNão é esse? " + " · ".join(f"/filme {o['titulo']} {o['ano']}" for o in outros)
        return 200, {"ok": True, "texto": t}
    if acao == "treinar_atendimento":  # treinador: toda semana pelo n8n ou /treinar no Telegram
        import linhas
        import treinador
        alvo = str(dados.get("linha") or "todas")
        nums = linhas.lista() if alvo == "todas" else [int(alvo)] if alvo.isdigit() and linhas.ativa(int(alvo)) else []
        if not nums:
            return 400, {"erro": "número de WhatsApp desligado"}
        textos = [treinador.comando(linhas.modulos(n)[0], str(dados.get("arg") or "")) for n in nums]
        if len(nums) > 1:
            textos = [f"【{linhas.nome(n)}】 {t}" for n, t in zip(nums, textos)]
        registrar({"id": f"treino-{time.time():.0f}", "rotina": dados.get("rotina") or "Treinador do atendimento",
                   "acao": "treinar_atendimento", "projeto": "", "ok": True, "resultado": " | ".join(textos)[:200]})
        return 200, {"ok": True, "texto": "\n\n".join(textos)}
    if acao == "atendimento_cmd":  # /atendimento, /assumir, /devolver vindos do Telegram
        import linhas
        cmd = str(dados.get("cmd") or "/atendimento")
        if cmd not in ("/atendimento", "/assumir", "/devolver", "/whatsapp", "/bloquear", "/desbloquear", "/bloqueados", "/responder"):
            return 400, {"erro": "comando inválido"}
        return 200, {"ok": True, "texto": linhas.comando(cmd, str(dados.get("arg") or ""), local=True)}
    if acao in ("banco_aprovar", "banco_recusar"):  # 🗄 /aprovar_sql ID CÓDIGO no Telegram (o código só o dono recebeu)
        import banco_mudancas as bm
        try:
            if acao == "banco_aprovar":
                return 200, {"ok": True, "texto": bm.aprovar(str(dados.get("id") or ""), dados.get("codigo"), quem="dono (Telegram)")}
            return 200, {"ok": True, "texto": bm.recusar(str(dados.get("id") or ""), quem="dono (Telegram)")}
        except bm.Erro as e:
            return 400, {"ok": False, "erro": str(e)}
    if acao == "pagamento":  # aviso “Pagamento recebido” de qualquer gateway (Telegram ou n8n)
        import pagamentos
        r = pagamentos.processar(str(dados.get("texto", ""))[:4000], fonte=str(dados.get("fonte") or "gatilho"))
        return (200 if r.get("ok") or r.get("repetido") else 422), r
    if acao == "pagamentos_status":  # /pagamentos no Telegram (com texto = 🧪 teste sem renovar)
        import pagamentos
        t = str(dados.get("texto") or "").strip()
        if t.lower().startswith("refazer"):
            return 200, {"ok": True, "texto": pagamentos.refazer(t[7:])}
        if t.lower().startswith("revisar"):  # /pagamentos revisar: volta nos pagamentos em aberto agora
            return 200, {"ok": True, "texto": pagamentos.revisar(7)}
        if t.lower().startswith("organizar"):  # /pagamentos organizar: tira do WhatsApp as conversas resolvidas
            import atendimento
            f = atendimento.organizar_whatsapp(forcar=True)
            return 200, {"ok": True, "texto": f"🗂 {len(f)} conversa(s) resolvida(s) tirada(s) da lista do WhatsApp."
                         + ("".join(f"\n• {x[2]} ({x[1]})" for x in f[:30]))}
        if t.lower().startswith("resumo"):  # /resumo: o resumo da Juliana agora
            import resumo_atend
            return 200, {"ok": True, "texto": resumo_atend.pedido()}
        if t.lower().startswith("mente"):  # /mente [ordem]: o cérebro do atendimento
            import cerebro_atend
            o = t[len("mente"):].strip()
            if not o:
                return 200, {"ok": True, "texto": cerebro_atend.texto_telegram()}
            r = cerebro_atend.ordem(o)
            return 200, {"ok": True, "texto": "🧠 " + (r["resposta"] or "feito") + ("\n\n" + "\n".join("• " + x for x in r["feito"]) if r["feito"] else "")}
        if t.lower().startswith("comprovantes"):  # /comprovantes: renovações por comprovante para conferir
            return 200, {"ok": True, "texto": pagamentos.relatorio_comprovantes_texto(10)}
        if t.lower().startswith("pendencias") or t.lower().startswith("pendências"):  # /pendencias: a lista da Juliana
            import recados
            return 200, {"ok": True, "texto": recados.pendencias_texto(1)}
        if t.lower().startswith("pendentes"):
            return 200, {"ok": True, "texto": pagamentos.pendentes_texto()}
        if t.lower().startswith("varrer"):
            return 200, {"ok": True, "texto": pagamentos.varrer()}
        m_l = re.match(r"login\s+#?([\w.-]+)\s+(\S+)", t, re.I)
        if m_l:
            return 200, {"ok": True, "texto": pagamentos.completar_login(m_l.group(1), m_l.group(2))}
        return 200, {"ok": True, "texto": pagamentos.simular(t) if t else pagamentos.status_texto()}
    if acao in ("painel_consultar", "painel_teste"):  # para fluxos do n8n
        import painel_api
        try:
            if acao == "painel_consultar":
                return 200, dict(painel_api.consultar(dados.get("login")), ok=True)
            return 200, dict(painel_api.criar_teste(dados.get("telefone")), ok=True)
        except painel_api.ErroPainel as e:
            return 422, {"ok": False, "erro": str(e)}
    texto = str(dados.get("texto", ""))[:4000].strip()
    if acao == "estrategista":  # o Jarvis repassa um pedido de planejamento do canal
        import estrategista

        def entregar(final):
            avisar_telegram(f"📈 Estrategista:\n{final}"[:3900])
            if publicar:
                publicar({"tipo": "info", "texto": f"📈 Estrategista: {final}"})
        ok = estrategista.em_segundo_plano(texto, "jarvis", entregar)
        return 200, {"ok": ok, "texto": "📈 Passei para o Estrategista; ele responde aqui e no Telegram." if ok
                     else "⏳ O Estrategista está terminando outra coisa; mande de novo em instantes."}
    if acao == "youtube":  # 🎬 Estúdio YouTube: equipe, produções, entregas, pedidos entre agentes
        return _youtube(dados)
    if acao == "imagem":  # imagem com IA pela ordem de ferramentas do dono (registra e avisa se falhar)
        return _imagem(dados)
    if acao == "reginaldo_ferramenta":  # panorama, projetos e missões do Reginaldo
        return _reginaldo_ferramenta(dados, publicar, pool, estado)
    if acao == "chatgpt":  # agente ChatGPT: imagem, vídeo, animação, pedido livre
        return _chatgpt(dados, publicar)
    if acao == "instagram":  # publicar no Instagram (imagem/carrossel/Reels da galeria ou dos jogos)
        return _instagram(dados)
    if acao == "reginaldo":  # o Jarvis repassa uma demanda pessoal ao Reginaldo
        import reginaldo
        return 200, {"ok": True, "texto": reginaldo.pedido_do_jarvis(texto)}
    if acao == "avisar_dono_cofre":  # código de confirmação do cofre → seu WhatsApp (o Telegram o cofre manda direto)
        import linhas
        try:
            import reginaldo
            ok, det = linhas.modulos(reginaldo.linha_pessoal() or 1)[0].mandar_ao_dono(texto[:3000], de="🔐 *Jarvis · cofre*")
        except Exception as e:  # noqa: BLE001
            ok, det = False, str(e)
        return (200 if ok else 503), {"ok": ok, "detalhe": det}
    rotina = _limpar_nome(dados.get("rotina"))
    texto = str(dados.get("texto", ""))[:4000].strip()
    projeto = str(dados.get("projeto") or estado.ler()["projeto"] or "")
    if projeto and projeto not in core.listar_projetos():
        return 400, {"erro": f"projeto “{projeto}” não existe"}
    quer_aviso, esperar = bool(dados.get("avisar")), bool(dados.get("esperar"))
    if acao not in ("status",) and not texto:
        return 400, {"erro": "falta o texto do pedido"}
    base = {"id": f"{time.time():.3f}", "rotina": rotina, "acao": acao, "projeto": projeto, "pedido": texto[:200],
            "quando": time.strftime("%Y-%m-%d %H:%M:%S")}

    def concluir(ok, resultado):
        registrar(dict(base, ok=ok, resultado=resultado[:1500], fim=time.strftime("%Y-%m-%d %H:%M:%S")))
        publicar({"tipo": "info" if ok else "erro", "texto": f"🔁 Rotina “{rotina}” ({acao}):\n\n{resultado}"}, projeto or None)
        if quer_aviso:
            avisar_telegram(f"🔁 {rotina}\n\n{resultado}")

    if acao == "status":
        ativos = pool.resumo()
        return 200, {"ok": True, "rodando": ativos, "rotinas": listar(5)}
    if acao == "avisar":
        ok = avisar_telegram(f"🔁 {rotina}\n\n{texto}")
        registrar(dict(base, ok=ok, resultado="aviso enviado" if ok else "Telegram não configurado"))
        return (200 if ok else 503), {"ok": ok}
    if acao == "ideia":
        import kb
        caminho = kb.salvar("ideias", texto.split("\n")[0][:70], texto, tags=["rotina", rotina], projeto=projeto)
        concluir(True, f"Nota salva: {caminho}")
        return 200, {"ok": True, "caminho": caminho}

    publicar({"tipo": "sistema", "texto": f"🔁 Rotina “{rotina}” recebida ({acao})"}, projeto or None)
    registrar(dict(base, ok=None, resultado="iniciada"))
    pronto, saida = threading.Event(), {}

    chave = projeto if acao == "jarvis" else "_pesquisa" if acao in ("pesquisar", "tendencias") else None

    def tarefa():
        try:
            if chave:  # projeto ocupado: espera a vez (até 30 min) em vez de falhar
                limite, avisado = time.time() + 1800, False
                while not pool.pode_iniciar(chave)[0]:
                    if time.time() > limite:
                        raise RuntimeError("o projeto ficou ocupado por mais de 30 minutos; rotina cancelada")
                    if not avisado:
                        publicar({"tipo": "sistema", "texto": f"🔁 Rotina “{rotina}” na fila: esperando o trabalho atual terminar"},
                                 projeto or None)
                        avisado = True
                    time.sleep(15)
            if acao == "hermes":
                import hermes_cliente as hermes
                try:
                    r = hermes.perguntar(texto, projeto or None)
                    saida.update(ok=True, resultado=r)
                except hermes.ErroHermes as e:
                    saida.update(ok=False, resultado=f"Hermes: {e}")
            elif acao in ("pesquisar", "tendencias"):
                import kb
                destino, prompt = (kb.prompt_tendencias if acao == "tendencias" else kb.prompt_pesquisa)(texto)
                final = {}
                pool.de("_pesquisa").rodar(estado, prompt, False, lambda ev: final.update(ev) if ev["tipo"] == "resposta" else None,
                                           cwd=kb.KB_DIR, usar_sessao=False, projeto=projeto or None)
                kb.sincronizar()
                saida.update(ok=not final.get("erro"), resultado=(final.get("texto") or "pesquisa concluída")
                             + (f"\n\nSalva em: {os.path.relpath(destino, kb.KB_DIR)}" if os.path.exists(destino) else ""))
            elif acao == "jarvis":
                final = {}

                def ao_evento(ev):
                    if ev["tipo"] == "resposta":
                        final.update(ev)
                    elif ev["tipo"] not in ("inicio",):
                        publicar(ev, projeto)
                pool.de(projeto).rodar(estado, texto, False, ao_evento, usar_sessao=False, projeto=projeto,
                                       sistema=core.REGRAS_ROTINA, extra=core.BLOQUEIOS_ROTINA)
                saida.update(ok=bool(final) and not final.get("erro"), resultado=final.get("texto") or "sem resposta")
        except Exception as e:  # noqa: BLE001
            saida.update(ok=False, resultado=f"falhou: {type(e).__name__}: {e}")
        finally:
            concluir(saida.get("ok", False), saida.get("resultado", ""))
            pronto.set()

    if acao == "jarvis" and not projeto:
        return 400, {"erro": "informe o projeto"}
    na_fila = bool(chave) and not pool.pode_iniciar(chave)[0]
    threading.Thread(target=tarefa, daemon=True).start()
    if esperar:
        pronto.wait(timeout=900)
        return 200, {"ok": saida.get("ok", False), "resultado": saida.get("resultado", "ainda rodando")}
    return 202, {"ok": True, "status": "na fila" if na_fila else "iniciada", "rotina": rotina}


def _arquivo_workspace(caminho):
    """Só arquivos dentro de /workspace (os agentes não leem outros arquivos do painel por aqui)."""
    if not caminho:
        return None
    real = os.path.realpath(str(caminho))
    raiz = os.path.realpath(os.environ.get("JARVIS_WORKSPACE", "/workspace"))
    if not real.startswith(raiz + os.sep) or not os.path.isfile(real):
        raise ValueError(f"arquivo não encontrado em /workspace: {caminho}")
    return real


def _chatgpt(dados, publicar=None):
    import chatgpt
    op = str(dados.get("op") or "pedir")
    fmt = str(dados.get("formato") or "")
    try:
        if op == "galeria":
            return 200, {"ok": True, "itens": [{k: i.get(k) for k in ("id", "tipo", "arquivo", "quando", "prompt", "de")}
                                               for i in chatgpt.galeria(20)]}
        if op == "pedir":
            texto = str(dados.get("texto", ""))[:4000].strip()
            if not texto:
                return 400, {"ok": False, "erro": "faltou o pedido"}

            def entregar(final, criados):
                avisar_telegram(f"🎨 ChatGPT:\n{final}"[:3900])
                avisar_telegram_album([(c["arquivo"], "video" if c["tipo"] == "video" else "photo", c["id"]) for c in criados])
                if publicar:
                    publicar({"tipo": "info", "texto": f"🎨 ChatGPT: {final}"})
            ok = chatgpt.em_segundo_plano(texto, "jarvis", entregar)
            return 200, {"ok": ok, "texto": "🎨 Passei para o ChatGPT; ele responde no painel e no Telegram." if ok
                         else "⏳ O ChatGPT está terminando outro pedido; mande de novo em instantes."}
        prompt = str(dados.get("texto", ""))[:30000].strip()
        if op == "imagem":
            refs = [_arquivo_workspace(r) for r in (dados.get("refs") or [])[:8]]
            reg = chatgpt.criar_imagem(prompt, fmt or "quadrado", refs or None, "jarvis")
        elif op == "video":
            reg = chatgpt.criar_video(prompt, fmt or "vertical", dados.get("segundos"),
                                      _arquivo_workspace(dados.get("imagem")), "jarvis")
        elif op == "animar":
            reg = chatgpt.animar(_arquivo_workspace(dados.get("imagem")), fmt or "vertical", dados.get("segundos") or 8, "jarvis")
        else:
            return 400, {"ok": False, "erro": "op desconhecida"}
    except (ValueError, chatgpt.Erro) as e:
        return 422, {"ok": False, "erro": str(e)[:400]}
    return 200, {"ok": True, "id": reg["id"], "arquivo": reg["arquivo"], "de": reg.get("de"),
                 "texto": f"✅ {reg['tipo']} criado: {reg['arquivo']} ({reg.get('de')})"}


def _instagram(dados):
    import instagram
    try:
        if dados.get("op") == "estado":
            return 200, {"ok": True, **instagram.publico()}
        if dados.get("op") == "jogos":
            r = instagram.publicar_jogos(forcar=True)
            return 200, {"ok": True, "texto": r}
        arquivos = [_arquivo_workspace(a) for a in (dados.get("arquivos") or [])[:10]]
        if not arquivos:
            return 400, {"ok": False, "erro": "faltou o arquivo (imagem ou vídeo)"}
        r = instagram.publicar(arquivos, str(dados.get("legenda") or "")[:2200], reels=bool(dados.get("reels", True)),
                               ia=dados.get("ia", True) is not False, origem="jarvis")
    except (ValueError, instagram.Erro) as e:
        return 422, {"ok": False, "erro": str(e)[:400]}
    return 200, {"ok": True, "texto": f"✅ publicado no Instagram: {r.get('link') or r.get('id')}", **r}


def _youtube(dados):
    import youtube as yt
    op = str(dados.get("op") or "")
    de = str(dados.get("de") or "")
    quem = yt.membro(de)
    try:
        if op == "equipe":
            linhas = [f"{m['emoji']} {m['nome']} ({m['id']}): {m['cargo']}" + ("" if m.get("ativo", True) else " — desativado")
                      for m in yt.equipe()]
            return 200, {"ok": True, "texto": "\n".join(linhas)}
        if op == "status":
            pid = str(dados.get("producao") or "")
            if pid:
                return 200, {"ok": True, "texto": yt._contexto_producao(yt.producao(pid))}
            ps = yt.producoes()[:10]
            if not ps:
                return 200, {"ok": True, "texto": "nenhuma produção ainda"}
            return 200, {"ok": True, "texto": "\n".join(
                f"{p['id']} “{p['titulo']}”: " + (f"{e['nome']} ({e['estado']})" if (e := yt.etapa_atual(p)) else "✅ concluída")
                for p in ps)}
        if op == "falar":
            pelo_reg = str(dados.get("chamador") or "") == "reginaldo"
            m = yt.falar(dados.get("nome"), dados.get("texto"), str(dados.get("producao") or ""),
                         "reginaldo" if pelo_reg else "jarvis", responder_a="reginaldo" if pelo_reg else "")
            return 200, {"ok": True, "texto": f"{m['emoji']} Passei para {m['nome']}; " + (
                "a resposta volta para você como [RESPOSTA DA EQUIPE]." if pelo_reg else
                "responde no painel e no Telegram.")}
        if op == "pedir":
            m = yt.enfileirar(dados.get("nome"), str(dados.get("texto") or ""), str(dados.get("producao") or ""), "",
                              "agente", de=(quem["nome"] if quem else "Jarvis"))
            return 200, {"ok": True, "texto": f"✅ pedido na fila de {m['nome']}"}
        if op == "nova":
            p = yt.nova_producao(dados.get("titulo"), str(dados.get("formato") or ""), str(dados.get("ideia") or ""),
                                 "jarvis" if not quem else quem["nome"], canal_id=str(dados.get("canal") or "") or None)
            return 200, {"ok": True, "texto": f"✅ produção {p['id']} criada no canal {yt.canal(p.get('canal'))['nome']}; "
                                              "o briefing já está com o Rafael"}
        if op == "canais":
            return 200, {"ok": True, "texto": "\n".join(
                f"{c['id']}: {c['nome']}" + (f" — {c['nicho']}" if c.get("nicho") else "") + ("" if c.get("ativo", True) else " (pausado)")
                for c in yt.canais())}
        if op == "contratar":
            if quem and quem["id"] != "estrategista":
                return 403, {"ok": False, "erro": "só o Rafael (chefe da equipe), o Reginaldo ou o dono contratam"}
            ok_, motivo_ = _quem_pode_mandar(dados)
            if not ok_ and not quem:
                return 403, {"ok": False, "erro": motivo_}
            m = yt.salvar_membro({"nome": dados.get("nome"), "cargo": dados.get("cargo"),
                                  "instrucoes": dados.get("instrucoes"), "emoji": dados.get("emoji") or "🧑‍💼"})
            yt._avisar(f"🎬 Nova pessoa na equipe do YouTube: {m['nome']} ({m['cargo']}). Dá para editar ou "
                       "desativar no Estúdio.")
            return 200, {"ok": True, "texto": f"✅ {m['nome']} entrou na equipe (id {m['id']})"}
        if op == "mudanca":
            pid = str(dados.get("producao") or "")
            eid = str(dados.get("etapa") or "")
            if not eid:  # sem etapa: a do agente que avisou (a que ele é dono, mais recente)
                p_ = yt.producao(pid)
                meu = [e for e in p_["etapas"] if quem and e["dono"] == quem["id"]]
                eid = (meu[-1] if meu else p_["etapas"][0])["id"]
            af = yt.propagar(pid, eid, str(dados.get("texto") or "")[:600], quem["nome"] if quem else "dono")
            return 200, {"ok": True, "texto": f"✅ avisado: {len(af)} etapa(s) dependem disso; o Marcos (gerente) vai "
                                              "readequar o que for preciso" if af else "✅ nenhuma etapa depende disso ainda"}
        if op in ("readequar", "ok-mudanca"):
            if quem and quem["id"] not in ("producao", "estrategista"):
                return 403, {"ok": False, "erro": "só o gerente de produção (Marcos), o dono ou o Reginaldo fazem isso"}
            ok_, motivo_ = _quem_pode_mandar(dados) if not quem else (True, "")
            if not ok_:
                return 403, {"ok": False, "erro": motivo_}
            pid, eid = str(dados.get("producao") or ""), str(dados.get("etapa") or "")
            if op == "readequar":
                yt.readequar(pid, eid, str(dados.get("texto") or "")[:3000], quem["nome"] if quem else "dono")
                return 200, {"ok": True, "texto": f"🔄 {eid}: pedido de readequação enviado ao dono da etapa"}
            yt.ok_mudanca(pid, eid, quem["nome"] if quem else "dono")
            return 200, {"ok": True, "texto": f"✔ {eid}: marcada como conferida"}
        if op in ("aprovar", "ajustar", "iniciar"):
            ok, motivo = _quem_pode_mandar(dados)
            if not ok:
                return 403, {"ok": False, "erro": motivo}
            pid, eid = str(dados.get("producao") or ""), str(dados.get("etapa") or "")
            com = str(dados.get("texto") or "")[:3000]
            if op == "aprovar":
                prox = yt.aprovar(pid, eid, com)
                return 200, {"ok": True, "texto": f"✅ aprovado; agora: {prox['nome'] if prox else 'produção concluída'}"}
            if op == "ajustar":
                yt.ajustar(pid, eid, com, "reginaldo")
                return 200, {"ok": True, "texto": "✏️ ajuste pedido ao dono da etapa"}
            yt.iniciar_etapa(pid, eid, com, "reginaldo")
            return 200, {"ok": True, "texto": "▶ etapa iniciada"}
        if op == "plano":
            txt = yt.registrar_plano(str(dados.get("producao") or ""), str(dados.get("etapa") or ""),
                                     str(dados.get("texto") or "")[:3000], quem["nome"] if quem else "")
            return 200, {"ok": True, "texto": txt}
        if op == "entregar":
            e = yt.entregar(str(dados.get("producao") or ""), str(dados.get("etapa") or ""), dados.get("arquivos") or [],
                            str(dados.get("nota") or ""), quem["nome"] if quem else "")
            aviso = ("\n⚠ não entraram: " + "; ".join(e["ignorados"])) if e.get("ignorados") else ""
            return 200, {"ok": True, "texto": f"📦 entregue: {e['nome']} ({len(e['arquivos'])} arquivo(s): "
                                              f"{', '.join(e['arquivos'][:12])}); aguardando o dono{aviso}"}
        if op == "clipe":
            import clipes
            pid = str(dados.get("producao") or "")
            pasta = yt._caminho(pid) if pid else os.path.join(yt.DIR, "clipes-avulsos")
            p = yt.producao(pid) if pid else None

            def dentro(c, precisa=False):  # só arquivos do /workspace
                if not c:
                    return None
                real = os.path.realpath(c)
                if not real.startswith(yt.WORKSPACE + os.sep) or (precisa and not os.path.isfile(real)):
                    raise yt.Erro(f"arquivo inválido: {c}")
                return real
            editar = dentro(dados.get("editar"), True)
            saida = dentro(dados.get("saida")) or (os.path.splitext(editar)[0] + "-v2.mp4" if editar
                                                  else clipes.nome_livre(os.path.join(pasta, "clipes")))
            if not saida.endswith(".mp4"):
                saida += ".mp4"
            fmt = str(dados.get("formato") or (p or {}).get("formato") or "horizontal")
            try:
                meta = clipes.gerar(str(dados.get("texto") or "")[:6000], saida, fmt, dentro(dados.get("quadro"), True),
                                    dentro(dados.get("quadro_final"), True), dados.get("segundos"),
                                    str(dados.get("resolucao") or "") or None,
                                    (str(dados.get("motor") or "") if dados.get("motor") in clipes.MOTORES else None), editar)
            except clipes.Erro as e:
                return 422, {"ok": False, "erro": str(e)}
            try:
                yt.previa(de or "jarvis", pid, [saida], f"🎥 {'Clipe editado' if editar else 'Clipe'}: "
                                                        f"{meta['prompt'][:300]} ({meta['modelo']})")
            except yt.Erro:
                pass
            return 200, {"ok": True, "texto": f"🎥 clipe pronto: {saida} ({meta['modelo']}, {meta['segundos']} s); "
                                              "o dono já recebeu a prévia"}
        if op == "previa":
            rels, ruins = yt.previa(de or "jarvis", str(dados.get("producao") or ""), dados.get("arquivos") or [],
                                    str(dados.get("texto") or "")[:3000])
            aviso = ("\n⚠ não entraram: " + "; ".join(ruins)) if ruins else ""
            return 200, {"ok": True, "texto": f"👀 mostrei ao dono ({len(rels)} arquivo(s)) no painel e no Telegram{aviso}"}
    except yt.Erro as e:
        return 422, {"ok": False, "erro": str(e)}
    return 400, {"ok": False, "erro": "op desconhecida"}


def _quem_pode_mandar(dados):
    """Ações do dono (aprovar etapa, pedir ao Jarvis num projeto, missões): nunca pelos agentes do Estúdio, e pelo
    Reginaldo só quando ele está falando com o dono (não com a família) ou cuidando de uma missão do dono."""
    ch = str(dados.get("chamador") or "")
    if ch.startswith("yt-") or ch == "estrategista":
        return False, "só o dono (ou o Reginaldo/Jarvis por ele) faz isso"
    if ch == "reginaldo":
        import reginaldo
        if reginaldo.FALANDO.get("quem") == "outro":
            return False, "isso só o dono pede (quem está falando agora não é o dono)"
    return True, ""


def _reginaldo_ferramenta(dados, publicar, pool, estado):
    import reginaldo
    area, op = str(dados.get("area") or ""), str(dados.get("op") or "")
    try:
        if area == "panorama":
            import panorama
            return 200, {"ok": True, "texto": panorama.texto()}
        ok, motivo = _quem_pode_mandar(dados)
        if not ok:
            return 403, {"ok": False, "erro": motivo}
        if area == "projeto" and op == "lista":
            import jarvis_core as core
            ativos = {a["projeto"]: a for a in pool.resumo()}
            linhas = [f"- {p}" + (f" · 🔧 trabalhando há {ativos[p]['segundos'] // 60} min: {str(ativos[p]['pedido'])[:100]}"
                                  if p in ativos else "") for p in core.listar_projetos()]
            return 200, {"ok": True, "texto": "\n".join(linhas) or "nenhum projeto"}
        if area == "projeto" and op == "pedir":
            import jarvis_core as core
            proj = str(dados.get("nome") or "").strip()
            texto = str(dados.get("instrucao") or "").strip()[:8000]
            if proj not in core.listar_projetos():
                return 404, {"ok": False, "erro": f"projeto não existe: {proj} (veja jarvis-pessoal projeto lista)"}
            if not texto:
                return 400, {"ok": False, "erro": "faltou a instrução"}

            def tarefa():
                limite = time.time() + 1800
                while not pool.pode_iniciar(proj)[0]:
                    if time.time() > limite:
                        reginaldo.resultado_projeto(proj, texto, "o projeto ficou ocupado por mais de 30 min; não rodei", True)
                        return
                    time.sleep(10)
                final, erro = [], []

                def ao_evento(ev):
                    publicar(ev, proj)
                    if ev.get("tipo") == "resposta" and ev.get("texto"):
                        final.append(ev["texto"])
                    elif ev.get("tipo") == "erro":
                        erro.append(ev.get("texto", "erro"))
                publicar({"tipo": "info", "texto": f"🧑‍💼 Pedido do Reginaldo (pelo dono): {texto[:300]}"}, proj)
                try:
                    pool.de(proj).rodar(estado, f"[Pedido do dono, passado pelo Reginaldo] {texto}", False, ao_evento,
                                        projeto=proj)
                except Exception as e:  # noqa: BLE001
                    erro.append(f"{type(e).__name__}: {e}")
                reginaldo.resultado_projeto(proj, texto, "\n\n".join(final) or "; ".join(erro) or "(sem resposta)",
                                            bool(erro and not final))
            threading.Thread(target=tarefa, daemon=True).start()
            return 200, {"ok": True, "texto": f"✅ passei ao Jarvis no projeto {proj}; o resultado volta para você como "
                                              "[RESULTADO DO JARVIS] (e aparece no painel do projeto)"}
        if area == "missao":
            if op == "nova":
                mid = reginaldo.missao_nova(dados.get("titulo"), dados.get("alvo"), dados.get("instrucoes"))
                return 200, {"ok": True, "texto": f"✅ missão {mid} criada; eu acompanho o alvo e te chamo quando mudar"}
            if op == "lista":
                ms = reginaldo.missoes()[-30:]
                return 200, {"ok": True, "texto": "\n".join(
                    f"{m['id']} [{m['estado']}] “{m['titulo']}” → {m.get('alvo') or '—'}\n   instruções: "
                    f"{(m.get('instrucoes') or '—')[:300]}\n   última nota: {((m.get('notas') or [{}])[-1].get('x') or '—')[:200]}"
                    for m in ms) or "nenhuma missão"}
            if op == "nota":
                reginaldo.missao_mudar(str(dados.get("id")), nota=dados.get("texto"))
                return 200, {"ok": True, "texto": "anotado"}
            if op in ("concluir", "pausar", "retomar"):
                m = reginaldo.missao_mudar(str(dados.get("id")), estado={"concluir": "concluida", "pausar": "pausada",
                                                                         "retomar": "ativa"}[op])
                return 200, {"ok": True, "texto": f"missão {m['id']}: {m['estado']}"}
    except ValueError as e:
        return 400, {"ok": False, "erro": str(e)}
    return 400, {"ok": False, "erro": "comando desconhecido"}


def _imagem(dados):
    import ferramentas
    try:
        saida = os.path.realpath(str(dados.get("saida") or ""))
        raiz = os.path.realpath(os.environ.get("JARVIS_WORKSPACE", "/workspace"))
        if not saida.startswith(raiz + os.sep):
            return 400, {"ok": False, "erro": "a saída precisa ficar em /workspace"}
        refs = [_arquivo_workspace(r) for r in (dados.get("refs") or [])[:6]]
        so = str(dados.get("ferramenta") or "") or None
        if so and so not in ferramentas.FERRAMENTAS:
            return 400, {"ok": False, "erro": f"ferramenta desconhecida: {so}"}
        png, de, tentativas = ferramentas.imagem(str(dados.get("texto") or "")[:30000], str(dados.get("formato") or "quadrado"),
                                                 refs, bool(dados.get("transparente")), so,
                                                 reaproveitar=bool(dados.get("reaproveitar")))
    except ValueError as e:
        return 400, {"ok": False, "erro": str(e)}
    except RuntimeError as e:
        return 422, {"ok": False, "erro": f"{e}\n\nAVISE O DONO com esses erros (ele já foi notificado e resolve no "
                                          "painel) e pare: não entregue substituto improvisado."}
    os.makedirs(os.path.dirname(saida), exist_ok=True)
    if not saida.lower().endswith(".png"):
        saida += ".png"
    with open(saida, "wb") as f:
        f.write(png)
    extra = ("\n(antes falharam: " + "; ".join(tentativas) + ")") if tentativas else ""
    return 200, {"ok": True, "texto": f"✅ imagem salva em {saida} ({de}){extra}", "arquivo": saida, "de": de}
