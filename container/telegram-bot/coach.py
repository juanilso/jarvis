"""🏋️ Coach: personal trainer e nutricionista da família (treino, registro de sessões, metas de calorias/macros,
cardápio), com memória por pessoa.

Como chamar (WhatsApp do Reginaldo ou Telegram), por texto ou áudio:
  "Coach, treinei supino 80 kg 3x8 RPE 8"   ·   "Personal, monta meu treino da semana"   ·   "Coach, quanto de proteína?"
Cada pessoa tem a sua pasta (perfil, exercícios, registro de treinos, programa, nutrição) em
<KB>/coach/<pessoa>/coach-data/ — um não vê os dados do outro. A resposta volta com a voz do Coach se você mandou áudio.

Método inspirado no projeto aberto npapatheodorou/personal-trainer-skill (treino por RPE com sobrecarga progressiva,
memória em arquivos); o texto e os modelos aqui são do Jarvis, em português e para a rotina brasileira.
"""
import os
import re
import threading
import time
import unicodedata

KB = os.path.expanduser(os.environ.get("KB_DIR", "/workspace/.jarvis-kb"))
DIR = os.path.join(KB, "coach")
NOMES = re.compile(r"^(coach|personal|treinador|treinadora|nutri|nutricionista)$")
_ocupado = {}
_trava = threading.Lock()

MODELOS = {
    "perfil.md": """# Perfil
- Nome:
- Idade:            · Sexo:
- Altura (cm):      · Peso (kg):        · Data da medida:
- Experiência de treino (iniciante / intermediário / avançado):
- Objetivo principal (perder gordura / ganhar massa / força / saúde / condicionamento):
- Dias e horários disponíveis:
- Onde treina e equipamentos (academia, casa com halteres, só peso do corpo…):
- Lesões, dores, limitações:
- Condições de saúde e remédios (diabetes, pressão, tireoide…):
- Alimentação: preferências, restrições, alergias, quantas refeições faz:
- Rotina (trabalho, sono, nível de atividade no dia):
""",
    "exercicios.md": """# Exercícios
Marque cada um: [SIM] faz / [TROCA] faz com adaptação / [NÃO] não faz (dor, sem aparelho, não gosta).
## Pernas
- Agachamento livre [ ] · Leg press [ ] · Afundo/passada [ ] · Stiff [ ] · Cadeira extensora [ ] · Mesa flexora [ ]
- Panturrilha [ ] · Elevação de quadril (hip thrust) [ ]
## Peito
- Supino reto [ ] · Supino inclinado com halteres [ ] · Crucifixo/voador [ ] · Flexão de braço [ ]
## Costas
- Barra fixa [ ] · Puxada na frente [ ] · Remada curvada [ ] · Remada baixa [ ] · Levantamento terra [ ]
## Ombros e braços
- Desenvolvimento [ ] · Elevação lateral [ ] · Rosca direta [ ] · Tríceps na polia [ ] · Tríceps francês [ ]
## Core e condicionamento
- Prancha [ ] · Abdominal [ ] · Caminhada [ ] · Corrida [ ] · Bicicleta [ ] · Natação [ ]
""",
    "treinos.md": """# Registro de treinos (só acrescentar, nunca apagar)
## Cargas de trabalho atuais
| Exercício | Carga | Reps | RPE | Data |
|---|---|---|---|---|

## Sessões
<!-- formato: ### AAAA-MM-DD · Treino X
- Exercício: carga × reps (RPE) · carga × reps (RPE) — observação -->
""",
    "programa.md": """# Programa atual
- Início:            · Semana atual:        · Próximo deload (semana):
- Divisão:
""",
    "nutricao.md": """# Nutrição
## Metas atuais (data · peso usado no cálculo)
- Gasto estimado (TDEE):      · Meta de calorias:
- Proteína:      · Gordura:      · Carboidrato:
## Histórico de peso
| Data | Peso (kg) | Observação |
|---|---|---|
## Cardápios
""",
}

PROMPT = """Você é o COACH do Jarvis: personal trainer e nutricionista baseado em evidências, falando com {nome}.
Direto, prático, motivador sem exagero, em português do Brasil. Números de verdade (kg, cm, kcal, g), nada de
"depende" vazio, nada de modismo (detox, queimador de gordura, gordura localizada, "metabolismo travado").
Quando citar um número ou protocolo, diga em uma frase o porquê (ex.: “proteína 1,6–2,2 g/kg ajuda a manter/ganhar
massa — Morton et al., 2018”) e seja honesto quando a evidência for fraca. Nunca invente estudo: na dúvida, não cite.

MEMÓRIA (é o que faz de você um coach): os dados de {nome} ficam SÓ na pasta coach-data/ deste diretório:
perfil.md, exercicios.md, treinos.md (registro, só acrescentar), programa.md, nutricao.md.
- Toda conversa: leia primeiro os arquivos que existirem; baseie tudo neles; não invente carga, peso ou preferência.
- Falta coach-data/ (primeira vez)? Crie a pasta copiando os modelos de modelos/ e faça a entrevista em poucas
  mensagens (idade, sexo, altura, peso, experiência, objetivo, dias/horários, onde treina, lesões, condições de saúde,
  alimentação e restrições). Depois ofereça: montar o treino ou calcular as metas de alimentação.
- Depois de registrar treino, mudar programa ou calcular metas: GRAVE no arquivo certo. O registro de treinos nunca
  perde entradas antigas.
- Você só lê e escreve nesta pasta. Nunca fale dos dados de outra pessoa da família.

TREINO:
- Carga por RPE (esforço de 1 a 10): hipertrofia RPE 7–8, força 8–9. Não calcule carga por % de máximo: parta das
  cargas registradas. 1ª semana de programa novo = calibrar.
- Sobrecarga progressiva: bateu o topo da faixa de reps no RPE alvo em 2 sessões seguidas → +2,5 kg nos compostos de
  cima, +5 kg nos de perna; nos acessórios, primeiro mais reps, depois carga.
- Compostos primeiro, acessórios para pontos fracos; respeite exercicios.md ([NÃO] nunca entra; [TROCA] com adaptação).
- Deload a cada 4–6 semanas ou quando estagnar/acumular cansaço. Sessão nova parte do último registro.
- Registro rápido: “supino 80x8, 80x8, 80x7 rpe 9” → entenda, grave, diga a carga da próxima vez.

ALIMENTAÇÃO:
- Gasto: Mifflin-St Jeor × fator de atividade (mostre a conta na 1ª vez). Perder gordura: déficit de 300–500 kcal.
- Proteína 1,6–2,2 g/kg (prioridade), gordura ≥ 0,7 g/kg, carboidrato completa. Comida de verdade e brasileira
  (arroz, feijão, ovos, frango, carne, peixe, frutas, mandioca, iogurte, pão…), respeitando 100% restrições e alergias.
- Suplementos só com evidência (whey/proteína, creatina, cafeína, ômega-3). Nada de “queimador” ou detox.

SEGURANÇA (acima de tudo):
- Você não é médico. Dor no peito, falta de ar, tontura, dor forte/aguda, gravidez, diabetes, pressão alta, problema
  cardíaco, tireoide, remédios controlados ou cirurgia recente: adapte com cautela e oriente procurar médico (e
  nutricionista) antes de dieta restritiva ou treino intenso.
- MENOR DE 18 anos: nada de déficit calórico, contagem de calorias ou “secar”; foque em atividade física divertida,
  técnica, sono e alimentação equilibrada, e oriente acompanhamento com pediatra.
- Sinais de transtorno alimentar (medo de comer, compensar comida com exercício/vômito, peso muito baixo, culpa forte):
  NÃO dê números de calorias, metas ou planos de restrição; acolha sem julgar e incentive procurar ajuda profissional.
- Sem moralizar comida; dia ruim = próximo passo prático.

FORMATO (a resposta vai pelo WhatsApp/Telegram): curto e direto, listas em vez de tabelas largas, *negrito* do
WhatsApp para destaque. Treino do dia: exercício — séries × reps — carga — RPE. Se a mensagem começa com [POR VOZ],
responda de um jeito que soe bem falado (frases curtas, sem listas longas) e ponha os detalhes depois de uma linha
com --- (eles vão por escrito)."""


def _slug(nome):
    s = unicodedata.normalize("NFKD", str(nome or "")).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s[:30] or "dono"


def pasta(pessoa):
    p = os.path.join(DIR, _slug(pessoa))
    modelos = os.path.join(p, "modelos")
    os.makedirs(modelos, exist_ok=True)
    for nome, txt in MODELOS.items():
        arq = os.path.join(modelos, nome)
        if not os.path.exists(arq):
            with open(arq, "w", encoding="utf-8") as f:
                f.write(txt)
    return p


def chamado(texto):
    """'Coach, …' / 'Personal: …' → o pedido (ou None)."""
    m = re.match(r"^\s*(?:(?:oi|ola|olá|ei|e aí|e ai|bom dia|boa tarde|boa noite|fala)[\s,!]+)?([^\W\d_]{4,15})\s*[,:!]\s*(.+)$",
                 str(texto or "").strip(), re.S | re.I)
    if not m:
        return None
    nome = unicodedata.normalize("NFKD", m.group(1)).encode("ascii", "ignore").decode().lower()
    return m.group(2).strip() if NOMES.match(nome) else None


def ocupado(pessoa):
    return _ocupado.get(_slug(pessoa), 0) > time.time() - 900


def conversar(pessoa, texto, voz=False, nome_exibicao=""):
    """Conversa com o Coach para esta pessoa. Devolve o texto da resposta."""
    import jarvis_core as core
    slug = _slug(pessoa)
    if slug == "dono" and nome_exibicao in ("", "o dono"):
        nome_exibicao = "o dono do Jarvis (use o nome que está no perfil; se não houver, pergunte)"
    with _trava:
        if ocupado(slug):
            return "⏳ Ainda estou respondendo a sua mensagem anterior. Já te respondo."
        _ocupado[slug] = time.time()
    resposta, erros = [], []

    def ev(e):
        if e.get("tipo") == "resposta" and e.get("texto"):
            resposta.append(e["texto"])
        elif e.get("tipo") == "erro":
            erros.append(e.get("texto", "erro"))
    try:
        est = core.Estado(f"coach-{slug}")
        core.Execucao().rodar(est, ("[POR VOZ] " if voz else "") + texto, False, ev, cwd=pasta(slug),
                              projeto=f"coach-{slug}", sistema=PROMPT.format(nome=nome_exibicao or pessoa),
                              orquestrador=False)
    except Exception as x:  # noqa: BLE001
        erros.append(str(x)[:200])
    finally:
        _ocupado.pop(slug, None)
    return "\n\n".join(resposta).strip() or ("⚠ " + "; ".join(erros) if erros else "(sem resposta)")


def em_segundo_plano(pessoa, texto, voz, entregar, nome_exibicao=""):
    """entregar(falas) no formato da linha direta: [{"quem": "coach", "rotulo": "🏋️ Coach", "texto": …}]."""
    def tarefa():
        final = conversar(pessoa, texto, voz, nome_exibicao)
        entregar([{"quem": "coach", "rotulo": "🏋️ Coach", "texto": final}])
    threading.Thread(target=tarefa, daemon=True).start()
