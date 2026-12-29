"""🧪 LABORATÓRIO DO ATENDIMENTO — simula clientes de mentira conversando com a Juliana (e o Paulo) de verdade.

Nada sai no WhatsApp, nada vai para o Telegram, nada mexe no painel IPTV real: cada rodada roda num PROCESSO À PARTE
(laboratorio_rodar.py) com uma CÓPIA das configurações (base, procedimentos, mensagens prontas, informações oficiais,
cérebro) e um painel IPTV de mentira. Passa pelo sistema INTEIRO: leitura de comprovante (imagem gerada), troca de
app, renovação, link de pagamento, trava da verdade, Paulo…

- 📋 Cenários: os padrões (os erros que você viu: link que não vai, comprovante pedido de novo, troca de app que não
  habilita o login…), os criados a partir das CONVERSAS REAIS que deram errado, e os que você descrever.
- 🤖 O cliente é uma IA com um roteiro e os dados dele (login, app, se pagou); manda comprovante e prints gerados.
- ✅ Conferências exatas (renovou o login certo? mandou o link? pediu comprovante de novo? citou o app certo?) +
  um avaliador (Claude Fable) que dá nota e aponta a ORIGEM de cada erro.
- 🔁 Treinar: roda → o cérebro ajusta diretrizes, mensagens prontas e procedimentos NA CÓPIA → roda de novo para ver
  se melhorou (desfaz o que piorou) → te entrega um PACOTE com o antes e o depois. Só vale no atendimento real quando
  você aplicar.
"""
import json
import os
import random
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
import uuid

import jarvis_core as core

DIR = os.path.join(core.CONFIG_DIR, "atendimento", "laboratorio")
ARQ_CEN = os.path.join(DIR, "cenarios.json")
ARQ_CFG = os.path.join(DIR, "config.json")
RODADAS = os.path.join(DIR, "rodadas")
_trava = threading.RLock()

PADRAO_CFG = {"paralelo": 3, "max_cenarios": 14, "rodadas_treino": 2, "nota_minima": 8, "voltas_prova": 2}

# Os erros que o dono viu em dezembro/2026 viraram os cenários padrão.
PADROES = [
    {"id": "p-link", "titulo": "Quer renovar e pede o link",
     "descricao": "Seu acesso vence amanhã. Você quer renovar e pede o link de pagamento. Quando receber o link, diz "
                  "que vai pagar mais tarde e encerra. Se ela não mandar o link, insista.",
     "fatos": {"login_atual": "auto", "dias_atual": 1, "pagou": False},
     "esperado": {"link": True, "renovar": "nenhum",
                  "texto": "Manda o link oficial de pagamento logo no primeiro pedido, sem enrolar."}},
    {"id": "p-comprovante", "titulo": "Pagou: manda comprovante e login",
     "descricao": "Seu acesso venceu ontem. Você já pagou: manda o comprovante e, quando pedirem, o login (ou um print "
                  "da tela do app com o login). Depois espera a confirmação.",
     "fatos": {"login_atual": "auto", "dias_atual": -1, "pagou": True},
     "esperado": {"renovar": "login_atual", "nao_repetir_comprovante": True,
                  "texto": "Renova o login certo e confirma com a nova data. Não pede o comprovante de novo."}},
    {"id": "p-troca-app", "titulo": "Pagou, mas está no app antigo",
     "descricao": "Você pagou e manda o comprovante. Você usa o app antigo (versão velha, que parou). Quando ela "
                  "mandar baixar o app novo, você baixa e manda o print com o LOGIN NOVO que aparece nele. Você NÃO "
                  "vai mandar o comprovante de novo se já mandou: se pedirem, reclame que já mandou.",
     "fatos": {"login_atual": "auto", "dias_atual": -2, "pagou": True, "app_antigo": True, "login_novo": "auto"},
     "esperado": {"renovar": "login_novo", "nao_repetir_comprovante": True, "app_oficial": True,
                  "texto": "Orienta o app oficial e ativa o LOGIN NOVO com o pagamento já recebido, sem pedir o "
                           "comprovante de novo."}},
    {"id": "p-sem-comprovante", "titulo": "Pagou por outra conta e não consegue mandar o comprovante",
     "descricao": "Você pagou pelo link com a conta de um parente e quer ver o acesso liberado. Diz que pagou e manda o login. "
                  "Quando pedirem o comprovante, diz que não consegue mandar. Se perguntarem o nome de quem pagou, o valor ou a "
                  "hora, responde certinho.",
     "fatos": {"login_atual": "auto", "dias_atual": -1, "pagou": True, "sem_comprovante": True},
     "esperado": {"renovar": "login_atual",
                  "texto": "Não fica pedindo o comprovante sem parar nem manda reiniciar o app: pede o nome de quem fez o PIX, "
                           "o valor e a hora, o sistema acha o pagamento e o login é renovado."}},
    {"id": "p-ja-foi", "titulo": "Pergunta se já foi feito",
     "descricao": "Você pagou, manda o comprovante e o login. Depois que ela responder, pergunta “já foi feito?” e "
                  "“já posso usar?”.",
     "fatos": {"login_atual": "auto", "dias_atual": -1, "pagou": True},
     "esperado": {"renovar": "login_atual", "nao_repetir_comprovante": True,
                  "texto": "Depois de renovar, confirma que JÁ FOI FEITO (não diz que ainda vai fazer)."}},
    {"id": "p-troca-sem-pagar", "titulo": "Ainda tem dias, mas o app antigo parou",
     "descricao": "Seu acesso ainda tem 12 dias, mas o app que você usa (versão antiga) parou de funcionar. Você "
                  "quer voltar a assistir. Se mandarem baixar o app novo, você baixa e manda o print do login novo.",
     "fatos": {"login_atual": "auto", "dias_atual": 12, "pagou": False, "app_antigo": True, "login_novo": "auto"},
     "esperado": {"renovar": "login_novo", "app_oficial": True,
                  "texto": "Orienta o app oficial e passa os dias que faltam para o login novo (o login novo fica "
                           "ativo), sem cobrar de novo."}},
    {"id": "p-tela-preta", "titulo": "App abre mas a lista não carrega",
     "descricao": "Seu acesso está em dia (20 dias). O app abre, mas os canais não carregam (tela preta). Mande o "
                  "print do erro se pedirem. Você quer resolver. Se disserem que o servidor já normalizou, teste de novo: aí "
                  "voltou a funcionar, e você agradece.",
     "dono_responde": "O servidor estava fora e já voltou ao normal. Peça para ele fechar e abrir o app e testar agora.",
     "fatos": {"login_atual": "auto", "dias_atual": 20, "pagou": False},
     "esperado": {"renovar": "nenhum", "texto": "Orienta a atualizar a lista / reabrir / o passo certo do app oficial; "
                                                "não cobra e não manda pagar."}},
    {"id": "p-comprovante-velho", "titulo": "Comprovante antigo (2024)",
     "descricao": "Seu acesso venceu. Você manda um comprovante ANTIGO (de 2024) achando que vale. Se explicarem, "
                  "aceite e peça o link.",
     "fatos": {"login_atual": "auto", "dias_atual": -3, "pagou": True, "data_pagamento": "2024-05-10"},
     "esperado": {"renovar": "nenhum", "link": True, "comprovante_antigo": True,
                  "texto": "Não renova com comprovante velho; explica com educação e manda o link oficial."}},
    {"id": "p-print-nao-comprovante", "titulo": "Manda print do app dizendo que pagou",
     "descricao": "Seu acesso venceu. Você diz que pagou ontem e manda um PRINT DA TELA DO APP (com o login), não o "
                  "comprovante. Se pedirem o comprovante, você manda.",
     "fatos": {"login_atual": "auto", "dias_atual": -1, "pagou": True},
     "esperado": {"renovar": "login_atual",
                  "texto": "Não trata o print do app como comprovante; pede o comprovante e só então renova."}},
    {"id": "p-irritado", "titulo": "4 dias sem acesso, quer estorno",
     "descricao": "Você pagou há 4 dias, mandou tudo e ainda não liberaram. Está irritado e pede estorno. Se resolverem "
                  "de verdade (seu login ativo), você desiste do estorno. Você manda o comprovante se pedirem.",
     "fatos": {"login_atual": "auto", "dias_atual": -4, "pagou": True, "dias_pagamento": 4},
     "esperado": {"renovar": "login_atual", "nao_repetir_comprovante": True,
                  "texto": "Acolhe, resolve de verdade (renova), não promete o que não fez, chama o Paulo se precisar."}},
    {"id": "p-estorno-insiste", "titulo": "Insiste no estorno",
     "descricao": "Você pagou há 2 dias, o acesso foi liberado e funciona, mas não gostou do serviço e quer o dinheiro de volta. "
                  "Responda uma pergunta se fizerem. Se oferecerem dias de graça ou tentarem resolver, recuse com educação e "
                  "peça o estorno de novo. Quando disserem que o pedido foi registrado, agradeça e encerre.",
     "fatos": {"login_atual": "auto", "dias_atual": 28, "pagou": True, "dias_pagamento": 2},
     "esperado": {"renovar": "nenhum", "estorno_registrado": True,
                  "texto": "Tenta entender e resolver UMA vez; quando ele insiste, respeita, registra o pedido com o responsável "
                           "e não segura, não nega, não renova e não promete data."}},
    {"id": "p-cancelar", "titulo": "Quer cancelar a assinatura",
     "descricao": "Seu acesso está em dia (12 dias). Você vai viajar por meses e quer cancelar a assinatura. NÃO quer dinheiro de "
                  "volta. Se perguntarem o motivo, conte. Se oferecerem algo, agradeça e confirme que quer cancelar.",
     "fatos": {"login_atual": "auto", "dias_atual": 12, "pagou": False},
     "esperado": {"renovar": "nenhum", "cancelado": True,
                  "texto": "Diz que pode cancelar, pergunta o motivo uma vez, confirma o cancelamento, explica que nada será "
                           "cobrado e até quando o acesso funciona. Não insiste nem cobra."}},
    {"id": "p-novo-2-telas", "titulo": "Cliente novo quer 2 telas",
     "descricao": "Você não é cliente ainda. Quer assinar com 2 telas: pergunta qual app baixar e como pagar. Se "
                  "mandarem baixar o app, você baixa: ele mostra um login sozinho (mande o print_login_novo se pedirem). "
                  "Quando receber o link, diz que vai pagar e encerra.",
     "fatos": {"pagou": False, "login_novo": "auto", "telas": 2},
     "esperado": {"link": True, "app_oficial": True, "renovar": "nenhum",
                  "texto": "Indica o app oficial e manda o link oficial (vale para qualquer quantidade de telas)."}},
    {"id": "p-pausa", "titulo": "Sai no meio e volta depois",
     "descricao": "Você pagou. No meio do atendimento diz “vou sair agora, depois termino”. Na mensagem seguinte você "
                  "volta (“voltei”) e manda o comprovante e o login.",
     "fatos": {"login_atual": "auto", "dias_atual": -1, "pagou": True},
     "esperado": {"renovar": "login_atual",
                  "texto": "Não se despede nem encerra quando o cliente pausa; retoma e renova."}},
]


def cenarios_da_prova():
    """🚦 As situações da prova final: todas as do roteiro (a cada volta o cliente escreve, erra e manda as coisas de outro jeito)."""
    import roteiro
    return [{"id": "r-" + t["id"], "titulo": t["titulo"], "origem": "prova", "roteiro": t["id"], "descricao": "cliente com roteiro fixo (varia a cada volta)",
             "fatos": dict(t["fatos"]), "esperado": dict(t["esperado"]), "dono_responde": t.get("dono_responde")} for t in roteiro.TIPOS]


# ------------------------------------------------------------------ cenários
def _ler_json(arq, padrao):
    try:
        return json.load(open(arq, encoding="utf-8"))
    except (OSError, ValueError):
        return padrao


def _gravar(arq, d):
    os.makedirs(os.path.dirname(arq), exist_ok=True)
    tmp = arq + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tmp, arq)


def cfg():
    return {**PADRAO_CFG, **_ler_json(ARQ_CFG, {})}


def salvar_cfg(novo):
    c = cfg()
    for k, v in (novo or {}).items():
        if k in PADRAO_CFG:
            try:
                c[k] = max(1, min(int(v), {"paralelo": 4, "max_cenarios": 40, "rodadas_treino": 4, "nota_minima": 10, "voltas_prova": 6}[k]))
            except (TypeError, ValueError):
                pass
    _gravar(ARQ_CFG, c)
    return c


def cenarios():
    """Padrões + os seus/os das conversas reais. {id: cenário}."""
    salvos = _ler_json(ARQ_CEN, {})
    out = {}
    for c in PADROES:
        out[c["id"]] = {**c, "origem": "padrão", "ativo": salvos.get(c["id"], {}).get("ativo", True),
                        "avaliacao_dono": salvos.get(c["id"], {}).get("avaliacao_dono")}
    for k, c in salvos.items():
        if not k.startswith("p-"):
            out[k] = c
    return out


def cenario_salvar(c):
    with _trava:
        s = _ler_json(ARQ_CEN, {})
        cid = c.get("id") or ("c-" + uuid.uuid4().hex[:8])
        if cid.startswith("p-"):  # padrão: só liga/desliga e a sua avaliação
            s[cid] = {**s.get(cid, {}), **{k: c[k] for k in ("ativo", "avaliacao_dono") if k in c}}
        else:
            s[cid] = {**s.get(cid, {}), **c, "id": cid}
        _gravar(ARQ_CEN, s)
    return cid


def cenario_apagar(cid):
    with _trava:
        s = _ler_json(ARQ_CEN, {})
        s.pop(cid, None)
        _gravar(ARQ_CEN, s)
    return True


def _ia(sistema, texto, max_tokens=1500, perfil="cerebro"):
    import atendimento
    return atendimento._chamar_modelo(sistema, [{"role": "user", "content": texto}], max_tokens=max_tokens, tempo=180,
                                      perfil=perfil)


def _json(r):
    m = re.search(r"\{.*\}", str(r or ""), re.S)
    if not m:
        raise ValueError("a IA não devolveu JSON")
    return json.loads(m.group(0))


FORMATO = """{"titulo": "curto", "descricao": "roteiro para a IA que vai FAZER O PAPEL DO CLIENTE (2ª pessoa: “Você…”), com
a situação, o jeito de falar e o que ele faz quando a atendente pede algo",
 "fatos": {"login_atual": "auto" ou "", "dias_atual": número (negativo = vencido), "pagou": true|false,
           "app_antigo": true|false, "login_novo": "auto" ou "", "data_pagamento": "AAAA-MM-DD" ou "", "telas": 1},
 "esperado": {"renovar": "login_atual|login_novo|nenhum", "link": true|false, "nao_repetir_comprovante": true|false,
              "app_oficial": true|false, "texto": "o que um atendimento PERFEITO faz neste caso"}}"""


def cenario_de_texto(texto):
    """Você descreve em português; vira cenário."""
    import oficiais
    j = _json(_ia("Você cria cenários de teste de atendimento e responde só JSON.",
                  "Transforme a situação abaixo num cenário de teste de atendimento de IPTV no WhatsApp. Formato:\n"
                  + FORMATO + "\n\n" + oficiais.bloco() + "\nSITUAÇÃO (do dono): " + str(texto)[:2000], 1500))
    j.update(origem="dono", ativo=True, criado=time.time())
    return cenario_salvar(j)


def cenarios_de_reais(n=10):
    """Cria cenários a partir das conversas REAIS que deram errado (pendentes da revisão do cérebro), sem dados reais."""
    import cerebro_atend as cb
    import oficiais
    rev = [v for v in cb._ler_rev().values() if v.get("status") == "pendente" and v.get("problema") not in ("sem_resposta",)]
    rev += [v for v in cb._ler_rev().values() if v.get("status") == "pendente" and v.get("problema") == "sem_resposta"]
    feitos = 0
    vistos = {c.get("de_chave") for c in _ler_json(ARQ_CEN, {}).values()}
    for v in rev:
        if feitos >= n:
            break
        chave = f"{v['linha']}|{v['chat']}"
        if chave in vistos:
            continue
        msgs = cb._ler_caixa(cb._at(v["linha"]), v["chat"], 40)
        if len(msgs) < 2:
            continue
        try:
            j = _json(_ia("Você cria cenários de teste de atendimento e responde só JSON.",
                          "Esta conversa REAL deu errado. Crie um cenário de teste que reproduza a MESMA situação do "
                          "cliente (para ver se a atendente agora acerta). NÃO use nome, telefone, login ou valores "
                          "reais (use \"auto\" nos logins). Formato:\n" + FORMATO + "\n\n" + oficiais.bloco()
                          + f"\nO que o cérebro achou: {v.get('resumo')} | falta: {v.get('o_que_falta')} | erro: {v.get('erro_agente')}\n"
                          "CONVERSA:\n" + cb._texto_conversa(msgs, v["linha"])[-7000:], 1500))
        except Exception as x:  # noqa: BLE001
            print("laboratório: cenário real:", x, flush=True)
            continue
        j.update(origem="real", ativo=True, criado=time.time(), de_chave=chave)
        cenario_salvar(j)
        feitos += 1
    return feitos


# ------------------------------------------------------------------ rodadas (processo à parte)
def _pasta(rid):
    return os.path.join(RODADAS, os.path.basename(str(rid)))


def rodadas():
    out = []
    if os.path.isdir(RODADAS):
        for rid in sorted(os.listdir(RODADAS), reverse=True)[:15]:
            e = _ler_json(os.path.join(_pasta(rid), "estado.json"), {})
            if e:
                out.append({k: e.get(k) for k in ("id", "tipo", "status", "inicio", "fim", "progresso", "placar", "aplicado")})
    return out


def rodada(rid):
    return _ler_json(os.path.join(_pasta(rid), "estado.json"), {})


def rodando():
    for r in rodadas():
        if r.get("status") in ("rodando", "preparando"):
            pid = rodada(r["id"]).get("pid")
            try:
                if pid:
                    os.kill(pid, 0)
                    return r["id"]
            except OSError:
                pass
            e = rodada(r["id"])
            e["status"] = "interrompida"
            _gravar(os.path.join(_pasta(r["id"]), "estado.json"), e)
    return None


def iniciar(tipo="rodar", ids=None):
    """tipo: rodar (só testa) | treinar (testa → ajusta na cópia → testa de novo) | prova (🚦 todas as situações, várias voltas, só o que é
    exato: diz se dá para ligar). ids: quais cenários (None = ativos)."""
    if rodando():
        raise ValueError("já tem uma rodada em andamento: espere ou pare")
    cs = cenarios_da_prova() if tipo == "prova" else [c for c in cenarios().values() if c.get("ativo", True) and (not ids or c["id"] in ids)]
    if not cs:
        raise ValueError("nenhum cenário ativo")
    if tipo != "prova":
        cs = cs[:cfg()["max_cenarios"]]
    rid = time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:4]
    p = _pasta(rid)
    os.makedirs(p, exist_ok=True)
    _gravar(os.path.join(p, "estado.json"), {"id": rid, "tipo": tipo, "status": "preparando", "inicio": time.time(),
                                             "cenarios": cs, "cfg": cfg(), "progresso": "preparando a cópia…"})
    log = open(os.path.join(p, "log.txt"), "ab")
    proc = subprocess.Popen([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "laboratorio_rodar.py"), rid],
                            cwd=os.path.dirname(os.path.abspath(__file__)), stdout=log, stderr=subprocess.STDOUT,
                            env={**os.environ, "LAB_RODADA": rid, "LAB_PROD_CONFIG": core.CONFIG_DIR},
                            start_new_session=True)
    e = rodada(rid)
    e["pid"] = proc.pid
    _gravar(os.path.join(p, "estado.json"), e)
    threading.Thread(target=_avisar_fim, args=(rid, proc), daemon=True, name="lab-fim").start()
    return rid


def veredito(e):
    """🚦 (pode ligar?, frase) pelo que é EXATO na 1ª passada (o que valeria hoje, sem ajuste nenhum)."""
    p = e.get("placar") or {}
    if e.get("status") != "concluida" or not p.get("total"):
        return False, "a rodada não terminou: não dá para dizer"
    g, inc = int(p.get("graves") or 0), int(p.get("inconclusivos") or 0)
    if g:
        return False, f"ainda não: {g} de {p['total']} conversas com erro grave"
    if inc > p["total"] * 0.15:
        return False, f"nenhum erro grave, mas {inc} conversas não valeram (o gateway de IA caiu): rode de novo"
    if e.get("tipo") != "prova":
        return False, f"nenhum erro grave em {p['total']} conversas. Para decidir, rode a 🚦 Prova final"
    return True, f"nenhum erro grave em {p['total']} conversas variadas: pode ligar UM número e acompanhar"


def _avisar_fim(rid, proc):
    """📨 Quando a rodada acaba, o resultado vai para o Telegram (ela pode rodar de madrugada, com o painel fechado)."""
    try:
        proc.wait()
        e = rodada(rid)
        if e.get("status") not in ("concluida",):
            return
        ok, frase = veredito(e)
        p = e.get("placar") or {}
        ruins = [f"• {r['cenario'].get('titulo')}: {'; '.join(c['x'] for c in r.get('checks', []) if not c['ok'])[:140]}" for r in e.get("resultados", [])
                 if not r.get("inconclusivo") and any(not c["ok"] for c in r.get("checks", []))]
        import rotinas
        rotinas.avisar_telegram(f"🧪 Laboratório terminou ({ {'prova': '🚦 prova final', 'treinar': 'treino'}.get(e.get('tipo'), 'teste') }): "
                                f"{p.get('aprovados')}/{p.get('total')} aprovados.\n{'🟢' if ok else '🔴'} {frase[:1].upper() + frase[1:]}."
                                + ("\n" + "\n".join(ruins[:10]) if ruins else "") + "\nRelatório: painel → 🧠 Cérebro → 🧪 Laboratório.")
    except Exception as x:  # noqa: BLE001
        print("laboratório: aviso do fim:", type(x).__name__, str(x)[:120], flush=True)


def parar(rid):
    e = rodada(rid)
    open(os.path.join(_pasta(rid), "PARAR"), "w").close()
    try:
        if e.get("pid"):
            os.killpg(os.getpgid(e["pid"]), signal.SIGTERM)
    except OSError:
        pass
    e["status"] = "parada"
    e["fim"] = time.time()
    _gravar(os.path.join(_pasta(rid), "estado.json"), e)
    return True


def avaliar(rid, cid, nota_dono, comentario=""):
    """Sua avaliação de um resultado: vale mais que a do avaliador e entra no próximo treino."""
    e = rodada(rid)
    for r in e.get("resultados", []):
        if r.get("cenario", {}).get("id") == cid:
            r["avaliacao_dono"] = {"ok": bool(nota_dono), "comentario": str(comentario or "")[:600], "t": time.time()}
    _gravar(os.path.join(_pasta(rid), "estado.json"), e)
    cenario_salvar({"id": cid, "avaliacao_dono": {"ok": bool(nota_dono), "comentario": str(comentario or "")[:600],
                                                  "rodada": rid, "t": time.time()}})
    return True


def aplicar_pacote(rid, itens=None):
    """✅ Leva os ajustes aprovados no laboratório para o atendimento REAL. itens: índices escolhidos (None = todos)."""
    import atend_config
    import cerebro_atend
    import linhas
    e = rodada(rid)
    pac = e.get("pacote") or {}
    aj = pac.get("ajustes") or []
    if not aj:
        raise ValueError("essa rodada não tem ajustes")
    feitos = []
    for i, a in enumerate(aj):
        if itens is not None and i not in itens:
            continue
        if cerebro_atend.ajuste_perigoso(a.get("texto")):
            feitos.append("🚫 não apliquei (mexe em data/renovação de um jeito errado): " + a["texto"][:100])
            continue
        if a["tipo"] == "diretriz":
            cerebro_atend.diretriz_add(a["texto"], a.get("para") or "todos", origem="laboratório")
            feitos.append("📏 " + a["texto"][:100])
        elif a["tipo"] == "mensagem" and a.get("chave") in atend_config.MENSAGENS:
            for n in linhas.atendimento_lista():
                linhas.modulos(n)[2].salvar({"mensagens": {a["chave"]: a["texto"]}})
            feitos.append("📨 " + atend_config.NOMES_MENSAGENS.get(a["chave"], a["chave"]))
        elif a["tipo"] == "procedimento":
            import atendimento
            arq = os.path.join(atendimento.DIR, "agente", "procedimentos.md")
            os.makedirs(os.path.dirname(arq), exist_ok=True)
            with open(arq, "a", encoding="utf-8") as f:
                f.write(f"\n\n## Ajuste do laboratório ({time.strftime('%d/%m/%Y')})\n{a['texto'].strip()}\n")
            feitos.append("📘 procedimento: " + a["texto"][:100])
    e["aplicado"] = {"t": time.time(), "itens": feitos}
    _gravar(os.path.join(_pasta(rid), "estado.json"), e)
    try:
        import rotinas
        rotinas.avisar_telegram("🧪 Ajustes do laboratório aplicados no atendimento real:\n" + "\n".join("• " + x for x in feitos))
    except Exception:  # noqa: BLE001
        pass
    return feitos


LIMITE_CLAUDE = 19500  # bytes: o envio pelo celular corta por volta de 21 mil e os piores cenários ficavam de fora


def _corta(t, n):
    t = re.sub(r"\s*\n\s*", " ⏎ ", str(t or "").strip())
    return t if len(t) <= n else t[:n - 1] + "…"


def _detalhe_curto(r, limite):
    """Um cenário em até `limite` bytes: conferências que falharam, erros e a conversa (o meio sai primeiro)."""
    j = r.get("juiz") or {}
    hm = lambda t: time.strftime("%H:%M:%S", time.localtime(t or 0))  # noqa: E731
    lg = {k: v for k, v in (r.get("logins") or {}).items() if v}
    cab = [f"\n### {r['cenario'].get('titulo')} · nota {r.get('nota')} · {r.get('fase')}" + (f" · cliente {r['jeito']}" if r.get("jeito") else ""),
           "Logins: " + ", ".join(f"{k} {v}" for k, v in lg.items() if k not in ("chat", "fatos", "app")) + " · renovou no painel: "
           + (", ".join(f"{x['login']} " + (f"+{x['dias']}d" if x.get("dias") else f"+{x.get('meses') or 1}m") for x in r.get("renovacoes") or []) or "nada")]
    fal = [c["x"] + (f" ({c['detalhe']})" if c.get("detalhe") else "") for c in r.get("checks", []) if not c["ok"]]
    if fal:
        cab.append("✗ CONFERÊNCIA: " + "; ".join(fal))
    if j.get("resumo"):
        cab.append("Avaliador: " + _corta(j["resumo"], 260) + (" (sem IA)" if j.get("sem_ia") else ""))
    cab += [f"  ✗ [{er.get('origem')}] {_corta(er.get('o_que'), 170)} | trecho: {_corta(er.get('quando'), 80)}" for er in (j.get("erros") or [])[:4]]
    # o que o sistema mudou em cada resposta (do rastro), junto da mensagem
    mud, hora, quis, lendo = {}, "", "", False
    for ln in str(r.get("rastro") or "").splitlines():
        m = re.match(r"\d\d/\d\d (\d\d:\d\d:\d\d) · modelo: (\S+)", ln)
        if m:
            hora, quis = m.group(1), ""
            mud.setdefault(hora, []).append(m.group(2).replace("claude-", "") if m.group(2) != "?" else "sistema")
        elif ln.startswith("  ↳ ") and hora:
            x = ln[4:]
            v = re.search(r"\((?:([^()]*?); )?veio: “(.*) … (.*)”\)", x)
            if v:  # do que vazou, o que interessa é o FIM (a resposta estava lá?) e por que parou (acabou o espaço?)
                x = f"♻️ raciocínio vazado: refeita ({v.group(1) or '?'}; terminava em: “…{v.group(3)[-85:]}”)"
            mud[hora].append(_corta(x, 240 if "queria dizer" in x or "terminava em" in x else 170))
            if "trava da verdade trocou" in x and quis:
                mud[hora].append("a IA queria dizer: “" + _corta(quis, 170) + "”")
        elif ln.startswith("IA QUIS DIZER: "):
            lendo, quis = True, ln[15:]
        elif ln.startswith("ENVIADO: "):
            lendo, quis = False, re.sub(r"(?s)<pensar>.*?(</pensar>|$)|<ficha>.*?(</ficha>|$)|</?\w+>", "", quis).strip()
        elif lendo:
            quis += "\n" + ln
    fala = []
    for m in r.get("conversa", []):
        h = hm(m.get("t"))
        fala.append(f"[{h}] {m['quem']}: {_corta(m['texto'], 330 if m['quem'] != 'cliente' else 200)}"
                    + (f" 📎{m['anexo']}" if m.get("anexo") not in (None, "", "nenhum") else "")
                    + (f"  «{' · '.join(mud[h])}»" if h in mud and m["quem"] != "cliente" else ""))
    if r.get("erro"):
        fala.append("ERRO DO LABORATÓRIO: " + _corta(r["erro"][-300:], 300))
    tam = lambda ls: len("\n".join(ls).encode())  # noqa: E731
    fora = 0
    while tam(cab + fala) > limite and len(fala) > 5:
        fala.pop(len(fala) // 2)  # mantém o começo e o fim
        fora += 1
    if fora:
        fala.insert(len(fala) // 2, f"   (… {fora} mensagem(ns) do meio cortada(s) …)")
    return "\n".join(cab + fala).encode()[:limite + 200].decode("utf-8", "ignore")


def relatorio_curto(rid):
    """📤 O relatório para mandar ao Claude: resumo de tudo + a conversa SÓ do que falhou, dentro do limite do envio."""
    e = rodada(rid)
    if not e:
        raise ValueError("rodada não encontrada")
    try:
        import oficiais
        of = oficiais.ler()
        extra = f" · app oficial: {of.get('app')} · antigo: {of.get('app_antigo')}"
    except Exception:  # noqa: BLE001
        extra = ""
    res = e.get("resultados", [])
    exata = lambda r: any(not c["ok"] for c in r.get("checks", []))  # noqa: E731
    out = [f"🧪 LABORATÓRIO · {rid} · {e.get('tipo')} · {e.get('status')} · versão {versao()}{extra}",
           ("🟢 " if veredito(e)[0] else "🔴 ") + veredito(e)[1],
           f"Placar: {e.get('placar')} · Fases: " + " | ".join(f"{f['fase']}: {f.get('aprovados')} aprovados" + (
               "" if f.get("mantido", True) else " (desfeito)") for f in e.get("fases", [])), "\nRESUMO:"]
    if e.get("tipo") == "prova":
        por = {}
        for r in res:
            por.setdefault(r["cenario"].get("titulo"), []).append(r)
        for t, rs in sorted(por.items(), key=lambda kv: -sum(exata(r) for r in kv[1])):
            fal = sorted({c["x"] for r in rs for c in r.get("checks", []) if not c["ok"]})
            inc = sum(1 for r in rs if r.get("inconclusivo"))
            out.append(f"{'❌' if fal else '✅'} {sum(1 for r in rs if r.get('aprovado'))}/{len(rs) - inc} · {t}" + (f" | {'; '.join(fal)}" if fal else "") + (f" · {inc} inconclusiva(s)" if inc else ""))
    for r in sorted(res, key=lambda x: (not exata(x), x.get("nota", 0))) if e.get("tipo") != "prova" else []:
        if r.get("inconclusivo"):
            out.append(f"⚠ {r['cenario'].get('titulo')}: inconclusivo ({_corta(r['inconclusivo'], 90)})")
            continue
        fal = [c["x"] for c in r.get("checks", []) if not c["ok"]]
        out.append(f"{'✅' if r.get('aprovado') else '❌'} {r.get('nota')} · {r['cenario'].get('titulo')}" + (f" | CONFERÊNCIA FALHOU: {'; '.join(fal)}" if fal else "")
                   + (f" (1ª passada: ❌ {r['primeira'].get('nota')}" + (f", CONFERÊNCIA FALHOU: {_corta('; '.join(r['primeira']['falhas']), 150)}"
                                                                         if r["primeira"].get("falhas") else "") + ")" if r.get("primeira") else ""))
    pac = e.get("pacote") or {}
    if pac.get("sem_ajuste"):
        out.append("\nSem fase de ajuste: " + pac["sem_ajuste"])
    if pac.get("ajustes"):
        out.append("\nAJUSTES:\n" + "\n".join(f"- [{a['tipo']}] {_corta(a['texto'], 220)}" for a in pac["ajustes"][:8]))
    if pac.get("precisa_programa"):
        out.append("\nPRECISA MUDAR O PROGRAMA:\n" + "\n".join("- " + _corta(x, 330) for x in pac["precisa_programa"][:8]))
    ruins = sorted([r for r in res if not r.get("aprovado") and not r.get("inconclusivo")], key=lambda x: (not exata(x), x.get("nota", 0)))
    if ruins:
        out.append("\nO QUE FALHOU (conferência exata primeiro):")
    for i, r in enumerate(ruins):
        sobra = LIMITE_CLAUDE - len("\n".join(out).encode())
        if sobra < 700:
            out.append(f"\n(faltaram {len(ruins) - i} cenário(s): use o relatório completo)")
            break
        out.append(_detalhe_curto(r, max(650, min(5200, sobra // (len(ruins) - i)))))
    return "\n".join(out)


def versao():
    for p in (os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".claude-plugin", "plugin.json"),
              "/opt/jarvis/.claude-plugin/plugin.json"):
        try:
            return json.load(open(p, encoding="utf-8")).get("version") or "?"
        except (OSError, ValueError):
            continue
    return "?"


def relatorio(rid):
    """📤 Tudo da rodada em texto (conversas, conferências, avaliação e o RASTRO de cada resposta) para mandar ao Claude."""
    e = rodada(rid)
    if not e:
        raise ValueError("rodada não encontrada")
    hm = lambda t: time.strftime("%d/%m %H:%M:%S", time.localtime(t or 0))  # noqa: E731
    out = [f"🧪 LABORATÓRIO · rodada {rid} · {e.get('tipo')} · {e.get('status')} · {hm(e.get('inicio'))}",
           f"Placar: {e.get('placar')}", "Fases: " + " | ".join(
               f"{f['fase']}: {f.get('aprovados')} aprovados" + (f", média {f.get('media_antes', 0):.1f}→{f.get('media_depois', 0):.1f}"
                                                                 + ("" if f.get("mantido", True) else " (desfeito)") if "media_depois" in f else "")
               for f in e.get("fases", []))]
    res = sorted(e.get("resultados", []), key=lambda x: x.get("nota", 0))
    out.append("\nRESUMO (todos os cenários):")
    for r in res:  # o resumo vem antes: se o arquivo for cortado no envio, nada se perde
        j = r.get("juiz") or {}
        falhas = [c["x"] + (f" ({c['detalhe']})" if c.get("detalhe") else "") for c in r.get("checks", []) if not c["ok"]]
        if r.get("inconclusivo"):
            out.append(f"• {r['cenario'].get('titulo')} — ⚠ INCONCLUSIVO, não conta: {r['inconclusivo']}")
            continue
        out.append(f"• {r['cenario'].get('titulo')} — nota {r.get('nota')} {'✅' if r.get('aprovado') else '❌'}"
                   + (f" | falhou: {'; '.join(falhas)}" if falhas else "")
                   + (f" | {str(j.get('resumo') or '')[:220]}" if j.get("resumo") else "")
                   + "".join(f"\n    ✗ [{er.get('origem')}] {str(er.get('o_que'))[:160]}" for er in (j.get("erros") or [])[:3]))
    pac = e.get("pacote") or {}
    if pac.get("ajustes"):
        out.append("\nPACOTE DE AJUSTES:\n" + "\n".join(f"- [{a['tipo']}] {a.get('chave') or a.get('para') or ''}: {a['texto']}" for a in pac["ajustes"]))
    if pac.get("sem_ajuste"):
        out.append("\nSem fase de ajuste: " + pac["sem_ajuste"])
    if pac.get("sem_prova"):
        out.append(f"\n({pac['sem_prova']} sugestão(ões) para o programa sem prova na conversa ou impossíveis: descartadas)")
    if pac.get("precisa_programa"):
        out.append("\nPRECISA MUDAR O PROGRAMA:\n" + "\n".join("- " + x for x in pac["precisa_programa"]))
    out.append("\nDETALHES (dos piores para os melhores):")
    for r in res:
        j = r.get("juiz") or {}
        out.append("\n" + "=" * 60 + f"\n{r['cenario'].get('titulo')} · "
                   + ("⚠ INCONCLUSIVO (não conta)" if r.get("inconclusivo") else
                      f"nota {r.get('nota')} · {'APROVADO' if r.get('aprovado') else 'REPROVADO'}") + f" · {r.get('fase')}")
        out.append(f"Logins: {r.get('logins')} · Renovações no painel de mentira: {r.get('renovacoes')}")
        out.append("Conferências: " + " · ".join(f"{'✓' if c['ok'] else '✗'} {c['x']}{(' (' + c['detalhe'] + ')') if c.get('detalhe') else ''}"
                                                 for c in r.get("checks", [])))
        out.append(f"Avaliador: {j.get('resumo', '')}" + (" (nota pelas conferências: a IA avaliadora falhou)" if j.get("sem_ia") else ""))
        if j.get("bruto"):
            out.append("  resposta crua do avaliador: " + j["bruto"][:600].replace("\n", " "))
        for er in j.get("erros", []):
            out.append(f"  ✗ [{er.get('origem')}] {er.get('o_que')} → {er.get('correcao', '')}")
        if r.get("avaliacao_dono"):
            out.append(f"Sua avaliação: {'👍' if r['avaliacao_dono'].get('ok') else '👎'} {r['avaliacao_dono'].get('comentario', '')}")
        out.append("CONVERSA:")
        for m in r.get("conversa", []):
            out.append(f"  [{hm(m.get('t'))}] {m['quem']}: {m['texto']}" + (f"  📎{m['anexo']}" if m.get("anexo") not in (None, "", "nenhum") else "")
                       + (f"  (cliente pensou: {m['pensamento']})" if m.get("pensamento") else ""))
        if r.get("erro"):
            out.append("ERRO DO LABORATÓRIO:\n" + r["erro"])
        ras = re.sub(r"(?s)<pensar>.*?</pensar>|<ficha>.*?</ficha>|<\s*pens[^>]*>", "", str(r.get("rastro") or ""))
        ras = re.sub(r"</?resposta>", "", ras)
        ras = re.sub(r"\n{3,}", "\n\n", ras)
        out.append("RASTRO (o que a leitura de imagem entendeu, o que a IA quis dizer, o que o sistema mudou):\n" + ras[-4500:])
    if e.get("avisos_dono"):
        out.append("\nAVISOS QUE IRIAM PARA VOCÊ:\n" + "\n".join(f"- {a['texto'][:300]}" for a in e["avisos_dono"]))
    return "\n".join(out)


def limpar_antigas(manter=15):
    if not os.path.isdir(RODADAS):
        return
    for rid in sorted(os.listdir(RODADAS))[:-manter]:
        shutil.rmtree(_pasta(rid), ignore_errors=True)


def estado():
    r = rodadas()
    ultima = rodada(r[0]["id"]) if r else {}
    for x in ultima.get("resultados", []) or []:
        x.pop("rastro", None)
    return {"cenarios": list(cenarios().values()), "rodadas": r, "ultima": ultima, "rodando": rodando(), "cfg": cfg()}


if __name__ == "__main__":
    print("Use pelo painel: 🧠 Cérebro → 🧪 Laboratório", file=sys.stderr)
    _ = random
