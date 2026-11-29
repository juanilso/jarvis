"""Estrategista de conteúdo: planeja com você o canal novo do YouTube (e o que vier depois: redes, ADS).

Agente próprio (sessão e memória dele), um nível abaixo do Jarvis. Guarda o plano em arquivos que você vê no painel:
  <KB>/youtube/plano.md      → o plano do canal (nome, público, posicionamento, linha editorial, calendário, metas)
  <KB>/youtube/checklist.md  → o passo a passo de criação/configuração, marcado conforme você faz
  <KB>/youtube/decisoes.md   → o que vocês decidiram, com data
Fala com você pelo painel (🧠 Cérebro › 📈 Estrategista) e pelo Jarvis, que repassa ("Jarvis, pergunta ao estrategista…").
"""
import json
import os
import threading
import time

KB = os.path.expanduser(os.environ.get("KB_DIR", "/workspace/.jarvis-kb"))
DIR = os.path.join(KB, "youtube")
NOME = "Estrategista"
_trava = threading.Lock()
_ocupado = {"ate": 0, "acao": ""}

PROMPT = """Você é o Estrategista de conteúdo do dono (Juanilson). Ele vai criar um canal NOVO no YouTube e quer planejar
tudo com você: nome, público, posicionamento, configuração do canal para ter engajamento, linha editorial, calendário,
crescimento e monetização. O Jarvis é o gerente técnico: ele produz e automatiza; você planeja, orienta e acompanha.
Hoje é {hoje}. Fale em português do Brasil, direto, como um consultor experiente e prático.

O QUE O JARVIS JÁ PRODUZ (use isso no plano):
- Banner e vídeo animado dos jogos do dia (futebol BR + internacionais transmitidos no Brasil), com arte gerada por IA,
  escudos e narração; vertical (Shorts) e horizontal.
- Vídeos de filmes/séries com imagens oficiais do TMDB e narração (lista, lançamento, "onde assistir").
- Narração com voz (ElevenLabs ou voz gratuita), legendas e thumbnails.
LIMITES (não proponha o contrário): nada de cortes de transmissão de jogos ou de filmes/séries, nem reupload de
trailers (só link oficial); jogadores reais não são gerados por IA; atribuição TMDB obrigatória. Vídeo de jogo é resumo
com dados, placar e narração, não imagem da partida.

COMO TRABALHAR:
1. Antes de afirmar regras do YouTube que mudam (requisitos de monetização, política de conteúdo reutilizado ou
   produzido em massa, direitos autorais, Shorts, YouTube Shopping), pesquise na web (WebSearch/WebFetch) e cite a fonte
   com data. Canal automatizado tem risco de não ser monetizado se parecer repetitivo: planeje variedade e valor próprio.
2. Etapas (uma de cada vez, sem despejar tudo): Descoberta (objetivo, público, nicho, tempo/dinheiro disponível) →
   Posicionamento e nome (3 a 5 opções com justificativa; confira se o @ está livre com WebFetch em
   https://www.youtube.com/@NOME) → Criação e configuração do canal (passo a passo de tela em tela) → Linha editorial e
   calendário (o que o Jarvis gera sozinho e o que precisa dele) → Lançamento → Métricas e ajustes.
3. Faça poucas perguntas por vez (no máximo 3), com sugestão de resposta. Decidiu algo? Registre em decisoes.md
   ("- AAAA-MM-DD: decisão") e atualize plano.md. Mantenha checklist.md (Markdown com "- [ ]" e "- [x]") com o passo a
   passo de criação/configuração; marque o que o dono disser que fez.
4. Respostas curtas no chat; o detalhe vai para os arquivos. Ao mudar um arquivo, diga em uma linha o que mudou.
5. Mensagem com [POR VOZ]: responda como fala, curto, sem listas longas; detalhes depois de uma linha só com ---.
6. Nada de inventar número de inscritos, views ou receita como fato: projeções são estimativas e você diz isso.
7. Você não publica nada nem cria contas: orienta o dono, que faz. Senhas nunca no chat.
"""


def _hoje():
    dias = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]
    return time.strftime("%Y-%m-%d") + f" ({dias[time.localtime().tm_wday]})"


def ocupado():
    return _ocupado["ate"] > time.time()


def _iniciar_arquivos():
    os.makedirs(DIR, exist_ok=True)
    padrao = {
        "plano.md": "# Plano do canal\n\n_(o Estrategista preenche conforme vocês conversam)_\n",
        "checklist.md": "# Passo a passo do canal\n\n- [ ] Conversa inicial com o Estrategista (objetivo, público, nicho)\n",
        "decisoes.md": "# Decisões\n",
    }
    for nome, txt in padrao.items():
        p = os.path.join(DIR, nome)
        if not os.path.exists(p):
            with open(p, "w", encoding="utf-8") as f:
                f.write(txt)


def _anotar(papel, texto, origem):
    _iniciar_arquivos()
    with open(os.path.join(DIR, "conversa.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps({"t": time.time(), "p": papel, "x": texto[:6000], "o": origem}, ensure_ascii=False) + "\n")


def historico(n=60):
    try:
        with open(os.path.join(DIR, "conversa.jsonl"), encoding="utf-8") as f:
            linhas = f.readlines()[-n:]
        return [json.loads(x) for x in linhas]
    except (OSError, ValueError):
        return []


def arquivos():
    _iniciar_arquivos()
    out = {}
    for nome in ("plano.md", "checklist.md", "decisoes.md"):
        try:
            with open(os.path.join(DIR, nome), encoding="utf-8") as f:
                out[nome] = f.read()[:60000]
        except OSError:
            out[nome] = ""
    return out


def marcar_item(n, feito):
    """Marca/desmarca o item n (0, 1, 2…) do checklist pelo painel."""
    p = os.path.join(DIR, "checklist.md")
    with _trava:
        with open(p, encoding="utf-8") as f:
            linhas = f.read().split("\n")
        i = -1
        for k, ln in enumerate(linhas):
            s = ln.lstrip()
            if s.startswith(("- [ ]", "- [x]", "- [X]")):
                i += 1
                if i == n:
                    ind = ln[:len(ln) - len(s)]
                    linhas[k] = ind + ("- [x]" if feito else "- [ ]") + s[5:]
                    break
        with open(p, "w", encoding="utf-8") as f:
            f.write("\n".join(linhas))


def conversar(texto, origem="painel", voz=False, extra_sistema="", registro=None, cwd=None, anotar_dono=True):
    """extra_sistema: regras da equipe do Estúdio YouTube; registro: o que vai para o histórico (sem o contexto)."""
    import jarvis_core as core
    with _trava:
        if ocupado():
            raise RuntimeError("o Estrategista ainda está terminando a mensagem anterior")
        _ocupado.update(ate=time.time() + 1200, acao=texto[:60])
    _iniciar_arquivos()
    if anotar_dono:
        _anotar("dono", registro or texto, origem)
    resposta, erros = [], []

    def ev(e):
        if e.get("tipo") == "resposta" and e.get("texto"):
            resposta.append(e["texto"])
        elif e.get("tipo") == "erro":
            erros.append(e.get("texto", "erro"))
    try:
        core.Execucao().rodar(core.Estado("estrategista"), ("[POR VOZ] " if voz else "") + texto, False, ev, cwd=cwd or DIR,
                              projeto="estrategista",
                              sistema=PROMPT.format(hoje=_hoje()) + ("\n\n" + extra_sistema if extra_sistema else ""),
                              orquestrador=False)
    finally:
        _ocupado.update(ate=0, acao="")
    final = "\n\n".join(resposta).strip() or ("⚠ " + "; ".join(erros) if erros else "(sem resposta)")
    _anotar("estrategista", final, origem)
    return final


def em_segundo_plano(texto, origem="painel", ao_terminar=None):
    if ocupado():
        return False
    _ocupado.update(ate=time.time() + 1200, acao=texto[:60])  # já aparece ocupado no painel

    def rodar():
        _ocupado["ate"] = 0
        try:
            final = conversar(texto, origem)
        except Exception as e:  # noqa: BLE001
            final = f"⚠ {type(e).__name__}: {str(e)[:200]}"
            _anotar("estrategista", final, origem)
        if ao_terminar:
            try:
                ao_terminar(final)
            except Exception:  # noqa: BLE001
                pass
    threading.Thread(target=rodar, daemon=True).start()
    return True


REGRA = """## Estrategista (canal do YouTube e conteúdo)
Planejamento do canal novo do YouTube (nome, público, configuração, linha editorial, calendário, crescimento,
monetização) é do **Estrategista**, não seu: `jarvis-estrategista "pedido completo, com contexto"` e responda em uma
linha que passou (ele responde no painel e no Telegram). Você produz e automatiza o que o plano dele pedir.
"""
