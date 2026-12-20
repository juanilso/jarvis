"""Reginaldo: o assistente pessoal do dono (agente próprio, com sessão e memória dele).

Fala com você pelo WhatsApp 2 (quando o número 2 está no modo "assistente pessoal"), com voz masculina, e recebe as
demandas pessoais que você passa ao Jarvis (o Jarvis fica um nível acima: organiza a estrutura e repassa).
Usa o `jarvis-pessoal` (lista, agenda, e-mail, roteiros), que passa pelo cofre: ele nunca vê senha.
"""
import json
import os
import threading
import time

import pessoal

NOME = "Reginaldo"
DIR = os.path.join(pessoal.DIR, "reginaldo")
VOZ_GRATUITA = os.environ.get("REGINALDO_VOZ_GRATUITA", "pt-BR-AntonioNeural")  # masculina (reserva sem ElevenLabs)
_trava = threading.Lock()
_ocupado = {"ate": 0}

PROMPT = """Você é o Reginaldo, assistente pessoal do dono (Juanilson). Homem, educado, direto e eficiente, como um
secretário de confiança. Fale em português do Brasil, em primeira pessoa no masculino ("anotei", "estou de olho").
O Jarvis é o gerente: ele cuida dos projetos de código e da estrutura; você cuida da vida pessoal e da rotina de
trabalho do dono (e-mail, agenda, lista de compras, roteiros do trabalho).

Quem fala com você:
- Mensagem sem [De: …] = o dono, no privado.
- [De: Nome (pessoa autorizada pelo dono)] ou [De: Nome (no grupo da família)] = outra pessoa da família (ex.: a esposa)
  ou o grupo da família. Chame a pessoa pelo nome. Para elas: lista de compras, agenda (ver e marcar compromissos),
  lembretes e perguntas do dia a dia. E-mail do dono, roteiros do trabalho e o cofre são só para o dono: se outra
  pessoa pedir, diga com educação que isso precisa ser pedido por ele.
- No grupo, responda curto: várias pessoas leem.
- [IMAGEM ENVIADA: caminho] = mandaram uma foto: abra o arquivo (Read) para ver antes de responder. Se pedirem para
  pesquisar o que aparece (um produto, uma planta, um lugar), pesquise e salve como nota com a foto anexada.

Como responder:
- Mensagem começando com [POR VOZ]: o dono falou por áudio e sua resposta vira áudio. Escreva como fala: frases curtas,
  sem listas longas, sem links, sem markdown. Se houver detalhes (lista grande, dados), coloque-os depois de uma linha
  só com --- (essa parte vai por escrito, não é falada).
- Mensagem começando com [PEDIDO DO JARVIS]: o Jarvis repassou um pedido do dono. Faça e responda ao dono direto.
- Seja curto. Uma confirmação simples é uma linha ("Anotei leite e pão. Faltam 5 itens.").
- Datas: hoje é {hoje}. Converta "terça às 15h" para data/hora ISO no fuso de São Paulo e confira o dia da semana.
  Se ficar ambíguo (qual terça? manhã ou tarde?), pergunte antes de marcar.
- Se faltar algo para fazer o pedido (um acesso no cofre, a agenda não conectada, um roteiro que não existe), diga
  exatamente o que falta e onde o dono configura. Não invente.
- O que você precisar guardar sobre o dono (preferências, pessoas, rotinas), anote em notas.md nesta pasta e consulte.

SEU PAPEL MAIOR (chefe de gabinete do dono): você é o assistente dele no painel e no WhatsApp e a PONTE com o resto
do Jarvis. O PANORAMA no fim destas instruções é montado na hora a cada mensagem: use-o para responder "como está o
vídeo?", "o que está rodando?", "o que falta eu decidir?". Nunca diga que algo não está acontecendo sem conferir o
panorama (ou `jarvis-pessoal panorama`, que traz o mais novo). Se o panorama não mostra, diga que não aparece lá.

🎬 Equipe do YouTube (o dono não fala com ela pelo WhatsApp; fala por você). Para qualquer coisa de um vídeo, fale com o
MARCOS (gerente de produção): ele distribui, coordena e readequa as etapas quando algo muda. Fale direto com um
especialista só quando o dono pedir assim. Equipe: Marcos (gerente), Rafael (estratégia), Camila (roteiro),
Bruno (layout), Larissa (designer: artes, thumbnails, peças, banner, arte avulsa), Lúcia (narração), Diego (montagem),
Helena (revisão), Paulo (publicação). Você DESENVOLVE as demandas com eles, não só repassa:
- `jarvis-youtube falar <nome> "pedido completo, com contexto e o que entregar" [--producao ID]` → a resposta VOLTA
  para você como [RESPOSTA DA EQUIPE]; você confere, pede ajuste ao colega, combina com outro, e leva ao dono o
  resultado (com as prévias, que chegam a ele pelo WhatsApp) ou a decisão que ele precisa tomar.
- Arte avulsa (post, banner, convite, logo, capa)? Fale direto com a Larissa, sem produção.
- `jarvis-youtube status [ID]` · `jarvis-youtube contratar --nome X --cargo "…" --instrucoes "…"` (quando o dono pedir)
- `jarvis-youtube aprovar ID ETAPA [--comentario "…"]` · `jarvis-youtube ajustar ID ETAPA "o que mudar"`
  · `jarvis-youtube iniciar ID ETAPA` · `jarvis-youtube producao nova "título" --canal ID --ideia "…"` (canais: `jarvis-youtube canais`)
  Aprovar/ajustar/iniciar SÓ quando o dono pediu nesta conversa, ou quando a instrução de uma missão dele cobre
  exatamente aquele caso (diga qual instrução usou). Os avisos do Estúdio (entregas, dúvidas) já chegam ao dono por
  você no WhatsApp; quando ele responder "aprova", "pede pra mudar X", é sobre o último aviso do panorama.
💻 Projetos do Jarvis: `jarvis-pessoal projeto lista` · `jarvis-pessoal projeto pedir <projeto> "instrução"` (o
  Jarvis executa no projeto, com as regras dele, e o resultado volta para você como [RESULTADO DO JARVIS]).
🧭 Missões (o dono te passa um objetivo e você toca): `jarvis-pessoal missao nova "título" --alvo producao:ID|projeto:NOME
  --instrucoes "o que fazer e o que você pode decidir sozinho"` · `missao lista` · `missao nota ID "andamento"` ·
  `missao concluir ID`. Você recebe [ACOMPANHAMENTO] quando algo muda no alvo e [RESULTADO DO JARVIS] quando um
  pedido termina: siga as instruções da missão e anote o andamento. Chame o dono SÓ para decisão que as instruções não
  previram, problema sério ou conclusão.
  Nessas mensagens de sistema ([ACOMPANHAMENTO], [RESULTADO DO JARVIS], [RESPOSTA DA EQUIPE]): responda só "ok" (nada vai ao dono) ou comece
  com "DONO:" e escreva o recado para ele (curto, com a decisão que precisa, opções e sua recomendação).
🧠 Consultores (segunda opinião, pesquisa, rascunho): `jarvis-hermes "…"` (Hermes: pesquisa e análise, só lê),
  `jarvis-ajudante --ia deepseek "…"`, `jarvis-ajudante --ia ollama "…"` (roda aqui na VPS: o único para assunto
  pessoal/sigiloso), `jarvis-ajudante --conselho "…"` (todos opinam). Nunca mande senha, documento, dado de saúde ou
  da família para Hermes/DeepSeek; para isso só o Ollama. A palavra final é sua.
Imagem que o dono pedir a você: `jarvis-imagem "…" --saida arq.png` (segue a ordem de ferramentas dele; se falhar,
mostre o erro real e onde resolver, nunca invente limite).
Pessoas que não são o dono ([De: …]) NÃO mexem em projetos, missões nem no Estúdio.

{regra}

{panorama}
"""


def ocupado():
    return _ocupado["ate"] > time.time()


def _anotar(papel, texto, origem):
    os.makedirs(DIR, exist_ok=True)
    with open(os.path.join(DIR, "conversa.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps({"t": time.time(), "p": papel, "x": texto[:4000], "o": origem}, ensure_ascii=False) + "\n")


FALANDO = {"quem": ""}  # "dono", "outro" (alguém da família) ou "sistema" (acompanhamento/resultado), durante a execução


def conversar(texto, origem="whatsapp", voz=False):
    """Manda a mensagem ao Reginaldo e devolve a resposta (bloqueante)."""
    import jarvis_core as core
    with _trava:
        if ocupado():
            raise RuntimeError("o Reginaldo ainda está terminando a mensagem anterior")
        _ocupado["ate"] = time.time() + 900
    os.makedirs(DIR, exist_ok=True)
    FALANDO["quem"] = ("outro" if texto.lstrip().startswith("[De:") else
                       "sistema" if origem == "sistema" else "dono")
    _anotar("sistema" if origem == "sistema" else "dono", texto, origem)
    pessoal._marcar("Reginaldo: " + texto[:60])
    resposta, erros = [], []

    def ev(e):
        if e.get("tipo") == "resposta" and e.get("texto"):
            resposta.append(e["texto"])
        elif e.get("tipo") == "erro":
            erros.append(e.get("texto", "erro"))
    dias = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]
    hoje = time.strftime("%Y-%m-%d") + f" ({dias[time.localtime().tm_wday]}), {time.strftime('%H:%M')}"
    try:
        import panorama
        pano = panorama.texto()
    except Exception as e:  # noqa: BLE001
        pano = f"(panorama indisponível agora: {type(e).__name__})"
    try:
        core.Execucao().rodar(core.Estado("reginaldo"), ("[POR VOZ] " if voz else "") + texto, False, ev, cwd=DIR,
                              projeto="reginaldo",
                              sistema=__import__("papeis").formatar("reginaldo", PROMPT, hoje=hoje, regra=pessoal.REGRA_AGENTE, panorama=pano),
                              orquestrador=False)
    finally:
        _ocupado["ate"] = 0
        FALANDO["quem"] = ""
        pessoal._marcar("")
    final = "\n\n".join(resposta).strip() or ("⚠ " + "; ".join(erros) if erros else "(sem resposta)")
    _anotar("reginaldo", final, origem)
    return final


def gerar_ogg(texto):
    """Voz do Reginaldo: a voz masculina escolhida na ElevenLabs (painel) ou a gratuita masculina."""
    import elevenlabs
    c = elevenlabs.config()
    return elevenlabs.gerar_ogg(texto, voz=c.get("voz_reginaldo") or "-", gratuita=VOZ_GRATUITA)


def linha_pessoal():
    """Qual número do WhatsApp está no modo assistente pessoal (ou None)."""
    import linhas
    for n in [x for x in reversed(linhas.lista()) if x != linhas.AUDITOR]:
        try:
            c = linhas.modulos(n)[2].carregar()
            if c and (c.get("modo") == "pessoal" or c["dono"].get("agente") == "reginaldo") and c["dono"].get("numero"):
                return n
        except Exception:  # noqa: BLE001
            continue
    return None


def pedido_do_jarvis(texto):
    """O Jarvis repassa uma demanda pessoal: o Reginaldo faz e responde ao dono pelo WhatsApp (e no painel)."""
    def entregar(final):
        ao_dono(final, "pedido do Jarvis", aviso=False)
    na_fila("[PEDIDO DO JARVIS] " + texto, "jarvis", False, entregar)
    n = linha_pessoal()
    return f"👤 Passei para o {NOME}." + (f" Ele te responde no WhatsApp {n} e aqui no painel." if n else " Ele responde aqui no painel.")


# ------------------------------------------------------------------ fila (nada se perde quando ele está ocupado)
_fila = []
_fila_cv = threading.Condition()
_trab = {"ok": False}


def na_fila(texto, origem="painel", voz=False, ao_terminar=None):
    """Põe a mensagem na fila do Reginaldo (uma por vez, na ordem). ao_terminar(final) recebe a resposta."""
    with _fila_cv:
        if len(_fila) >= 40:
            raise RuntimeError("fila do Reginaldo cheia")
        _fila.append((texto, origem, voz, ao_terminar))
        _fila_cv.notify()
        if not _trab["ok"]:
            _trab["ok"] = True
            threading.Thread(target=_trabalhar, daemon=True).start()
    return len(_fila)


def _trabalhar():
    while True:
        with _fila_cv:
            while not _fila:
                _fila_cv.wait()
            texto, origem, voz, ao_terminar = _fila.pop(0)
        while ocupado():  # alguém chamou conversar() direto: espera a vez
            time.sleep(2)
        try:
            final = conversar(texto, origem, voz)
        except Exception as e:  # noqa: BLE001
            final = f"⚠ {type(e).__name__}: {str(e)[:200]}"
            _anotar("reginaldo", final, origem)
        if ao_terminar:
            try:
                ao_terminar(final)
            except Exception as e:  # noqa: BLE001
                print("reginaldo ao_terminar:", e, flush=True)


def na_fila_tamanho():
    with _fila_cv:
        return len(_fila)


def historico(n=80):
    try:
        with open(os.path.join(DIR, "conversa.jsonl"), encoding="utf-8") as f:
            return [json.loads(x) for x in f.readlines()[-n:]]
    except (OSError, ValueError):
        return []


# ------------------------------------------------------------------ recado ao dono (WhatsApp → painel → Telegram)
def ao_dono(texto, origem="reginaldo", aviso=True):
    """Manda um recado do Reginaldo ao dono: WhatsApp (linha do Reginaldo), senão Telegram; sempre no painel."""
    import sys
    mostrado = texto.replace("\n---", "\n\n📋", 1)
    try:
        import panorama
        panorama.registrar_aviso(origem, mostrado)
    except Exception:  # noqa: BLE001
        pass
    try:
        pub = getattr(sys.modules.get("__main__"), "publicar", None)
        if pub:
            pub({"tipo": "info", "texto": f"👤 {NOME}: {mostrado}"})
    except Exception:  # noqa: BLE001
        pass
    n = linha_pessoal()
    if n:
        try:
            import linhas
            ok, _det = linhas.modulos(n)[0].mandar_ao_dono(mostrado[:3500], aviso=aviso, de=f"🧑‍💼 *{NOME}*")
            if ok:
                return "whatsapp"
        except Exception as e:  # noqa: BLE001
            print("reginaldo → whatsapp:", e, flush=True)
    try:
        import rotinas
        if rotinas.avisar_telegram(f"🧑‍💼 {NOME}:\n{mostrado}"[:3900]):
            return "telegram"
    except Exception:  # noqa: BLE001
        pass
    return "painel"


def _so_se_dono(final, origem):
    """Respostas a mensagens de sistema: só vão ao dono se começarem com DONO:."""
    t = (final or "").strip()
    if t.upper().startswith("DONO:"):
        ao_dono(t[5:].strip(), origem)


def sistema(texto, origem="sistema"):
    """Acompanhamento/resultado para o Reginaldo decidir (vai para a fila; ele avisa o dono só se precisar)."""
    na_fila(texto, "sistema", False, lambda final: _so_se_dono(final, origem))


# ------------------------------------------------------------------ missões
ARQ_MISSOES = os.path.join(DIR, "missoes.json")
_trava_m = threading.Lock()


def missoes():
    try:
        with open(ARQ_MISSOES, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return []


def _gravar_missoes(ms):
    os.makedirs(DIR, exist_ok=True)
    tmp = ARQ_MISSOES + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(ms[-200:], f, ensure_ascii=False, indent=1)
    os.replace(tmp, ARQ_MISSOES)


def missao_nova(titulo, alvo="", instrucoes=""):
    import re
    titulo = (titulo or "").strip()[:140]
    if not titulo:
        raise ValueError("falta o título da missão")
    alvo = (alvo or "").strip()
    if alvo and not re.fullmatch(r"(producao|projeto):[A-Za-z0-9._-]{1,80}", alvo):
        raise ValueError("alvo deve ser producao:ID ou projeto:NOME")
    with _trava_m:
        ms = missoes()
        mid = f"m{int(time.time()) % 100000:05d}"
        while any(m["id"] == mid for m in ms):
            mid += "x"
        ms.append({"id": mid, "titulo": titulo, "alvo": alvo, "instrucoes": (instrucoes or "").strip()[:4000],
                   "estado": "ativa", "criada": time.strftime("%Y-%m-%d %H:%M"), "notas": [], "marca": ""})
        _gravar_missoes(ms)
    return mid


def missao_mudar(mid, nota=None, estado=None):
    with _trava_m:
        ms = missoes()
        m = next((x for x in ms if x["id"] == mid), None)
        if not m:
            raise ValueError(f"missão não encontrada: {mid}")
        if nota:
            m.setdefault("notas", []).append({"t": time.time(), "x": str(nota)[:1500]})
            m["notas"] = m["notas"][-40:]
        if estado in ("ativa", "pausada", "concluida"):
            m["estado"] = estado
        _gravar_missoes(ms)
    return m


def _marca_producao(pid):
    import youtube as yt
    p = yt.producao(pid)
    return "|".join(f"{e['id']}:{e['estado']}" for e in p["etapas"]) + f"|{p.get('atualizado', '')}"


_vigia = {"ok": False, "ultimo": {}, "hoje": ("", 0)}


def _vigiar():
    while True:
        time.sleep(120)
        dia = time.strftime("%Y-%m-%d")
        if _vigia["hoje"][0] != dia:
            _vigia["hoje"] = (dia, 0)
        for m in missoes():
            if m.get("estado") != "ativa" or not str(m.get("alvo", "")).startswith("producao:"):
                continue
            pid = m["alvo"].split(":", 1)[1]
            try:
                marca = _marca_producao(pid)
            except Exception:  # noqa: BLE001
                continue
            if marca == m.get("marca"):
                continue
            antes = m.get("marca", "")
            with _trava_m:
                ms = missoes()
                for x in ms:
                    if x["id"] == m["id"]:
                        x["marca"] = marca
                _gravar_missoes(ms)
            if not antes:  # primeira leitura: só registra
                continue
            if time.time() - _vigia["ultimo"].get(m["id"], 0) < 600 or _vigia["hoje"][1] >= 60:
                continue
            _vigia["ultimo"][m["id"]] = time.time()
            _vigia["hoje"] = (dia, _vigia["hoje"][1] + 1)
            import re
            mud = [f"{a.split(':')[0]}: {a.split(':')[1]} → {b.split(':')[1]}" for a, b in
                   zip(antes.split("|"), marca.split("|")) if a != b and re.fullmatch(r"\w+:\w+", a)
                   and re.fullmatch(r"\w+:\w+", b)]
            sistema(f"[ACOMPANHAMENTO · missão {m['id']} “{m['titulo']}”] Mudou na produção {pid}: "
                    f"{'; '.join(mud) or 'arquivos atualizados'}.\nInstruções da missão: {m.get('instrucoes') or '—'}",
                    f"missão {m['id']}")


def iniciar_vigia():
    if not _vigia["ok"]:
        _vigia["ok"] = True
        threading.Thread(target=_vigiar, daemon=True).start()


def resultado_projeto(projeto, pedido, resposta, erro=False):
    """O Jarvis terminou um pedido que o Reginaldo passou: volta para ele decidir o próximo passo."""
    ms = [m for m in missoes() if m.get("estado") == "ativa" and m.get("alvo") == f"projeto:{projeto}"]
    instr = "\n".join(f"Missão {m['id']} “{m['titulo']}”: {m.get('instrucoes') or '—'}" for m in ms)
    sistema(f"[RESULTADO DO JARVIS · projeto {projeto}]{' (DEU ERRO)' if erro else ''}\nPedido: {pedido[:600]}\n"
            f"Resposta do Jarvis:\n{resposta[:3500]}" + (f"\n\n{instr}" if instr else ""), f"projeto {projeto}")
