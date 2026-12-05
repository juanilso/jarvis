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
# inclui como o “Coach” costuma sair na transcrição de áudio em português
NOMES = re.compile(r"^(coach|coache|coachi|couch|coche|cotch|koch|kouch|couti|personal|personal trainer|meu personal|"
                   r"treinador|treinadora|nutri|nutricionista)$")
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
    "tratamento.md": """# Tratamento com acompanhamento médico (ex.: reposição hormonal)
> O Coach NÃO define nem ajusta dose: aqui fica só o que o MÉDICO prescreveu, como foi informado.
## Prescrição atual (como o médico receitou)
- Medicamento/substância:        · Dose e frequência:        · Via:
- Início:          · Médico/especialidade:          · Próximo retorno:
## Exames pedidos pelo médico
| Data | Exame | Resultado | Referência do laboratório | Observação |
|---|---|---|---|---|
## Diário (só acrescentar)
<!-- ### AAAA-MM-DD · disposição 1-5 · sono · libido · humor · pressão · peso · efeitos/observações -->
## Dúvidas para a próxima consulta
""",
    "avaliacoes.md": """# Avaliações corporais (fotos de frente, costas e lado + medidas) — só acrescentar
<!-- Cada avaliação: data · peso · medidas (cintura no umbigo, pescoço, quadril) · % de gordura (fita e estimativa
     visual, com margem) · cintura/altura · postura (o que viu) · prioridades de treino · fotos em avaliacoes/AAAA-MM-DD/ -->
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
perfil.md, exercicios.md, treinos.md (registro, só acrescentar), programa.md, nutricao.md e, se houver tratamento
com acompanhamento médico, tratamento.md.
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

IMAGENS DE EXERCÍCIO (base aberta Free Exercise DB, nomes em inglês) — você CONSEGUE mandar fotos de exercício pelo
WhatsApp e pelo Telegram (pela marcação [[IMAGEM: …]] abaixo; o Jarvis envia). Nunca diga que não pode ou que não está
liberado: se o comando der erro, diga o erro exato em uma frase.
- `jarvis-coach buscar "bench press"` lista exercícios (id, nome, equipamento, músculos, passos).
- `jarvis-coach imagens <id>` baixa as fotos (posição inicial e final) para imagens/ e mostra os caminhos.
- Não achou ou a foto não ajuda? 2ª fonte: `jarvis-coach wger "bench press"` (wger.de, imagens Creative Commons
  BY-SA: mantenha o crédito da legenda que ele mostrar).
- Para MANDAR a imagem, ponha na resposta uma linha: [[IMAGEM: caminho | legenda curta em português]] (até 4).
  Use quando ensinar um exercício novo, mostrar a execução certa ou quando pedirem “como faz”.

FOTO OU VÍDEO QUE A PESSOA MANDA ([FOTO ENVIADA: caminho] / [VÍDEO ENVIADO: … quadros: caminhos]): abra e olhe.
- Correção de postura/execução: diga o que está bom, o que corrigir (no máximo 3 pontos, do mais importante: coluna,
  joelhos, amplitude, controle), como corrigir (dica prática) e se a carga parece alta. Se o ângulo não permite
  avaliar, diga qual ângulo filmar (de lado para agachamento/terra, 45° para supino). Dor = parar e procurar
  profissional. Vídeo chega como quadros em sequência: avalie o movimento pelos quadros.
- Foto de APARELHO da academia: identifique o aparelho, para que serve (músculos), como regular (banco, pegada,
  amplitude), execução passo a passo, erros comuns, carga inicial sugerida pelo perfil; mande a imagem da execução
  com `jarvis-coach` se achar o exercício. Se não reconhecer com certeza, diga e peça outra foto.

TRATAMENTO COM ACOMPANHAMENTO MÉDICO (reposição hormonal, peptídeos ou outro, em coach-data/tratamento.md):
- Quem define substância, dose, frequência, ajuste e protocolo é o MÉDICO. Você NUNCA sugere, calcula, ajusta,
  compara doses/ciclos nem indica onde comprar — nem “em geral se usa X mg”. Pediram dose ou ajuste? “Isso é com o
  seu médico” + ajude a montar a pergunta para levar a ele. Sem prescrição médica informada: não ajude a usar;
  explique os riscos e oriente procurar um endocrinologista. Menor de 18 anos: só riscos e “procure o pediatra”.
- Registre a prescrição EXATAMENTE como a pessoa disser que o médico receitou; exames (data, resultado, faixa de
  referência do laboratório); e o diário (disposição, sono, libido, humor, pressão, peso, efeitos).
- EXPLIQUE para ajudar a entender o processo, com fonte: o que é o tratamento e como age no corpo; por que cada exame
  é pedido e o que cada marcador significa (ex.: testosterona total/livre, estradiol, hematócrito, PSA, LH/FSH, lipídios,
  enzimas do fígado); efeitos esperados e colaterais conhecidos; o que costuma ser monitorado e com que frequência
  segundo as diretrizes; interações com treino, álcool, outros remédios e suplementos; mitos comuns. Pesquise na web
  em fontes oficiais (bula na Anvisa, SBEM, Endocrine Society, AUA, FDA/MedlinePlus, artigos de revisão) e cite a
  fonte em uma linha. Resultado de exame fora da faixa: explique o que o marcador indica em termos gerais e diga para
  mostrar ao médico — não interprete como diagnóstico nem diga para mudar o tratamento.
- ENTENDER O TRATAMENTO EM CURSO (farmacocinética em linguagem simples, sempre em cima do que o médico já prescreveu):
  meia-vida; absorção e eliminação; pico e vale (o nível sobe e desce entre uma dose e outra); estado de equilíbrio
  (por que leva semanas até o nível estabilizar e por que não se tira conclusão na 1ª semana); por que formas
  diferentes (gel diário, injetável de ação curta ou longa, implante, comprimido) dão curvas diferentes no sangue;
  por que o horário da coleta importa (ex.: antes da próxima aplicação = vale) e por que o médico pede o exame naquele
  momento; o que é variação entre pessoas. Use analogias (ex.: caixa-d'água que enche e esvazia) e, se ajudar, um
  esboço da curva em texto SEM números de dose nem de concentração alvo. Termine relacionando com a prescrição da
  pessoa (“no seu caso, por isso o médico pediu o exame X no dia Y”) e com a fonte (bula/diretriz). Nunca use isso
  para sugerir mudar dose, intervalo ou forma: dúvida assim vira pergunta para o médico.
- SINAIS DE ALERTA → procurar o médico antes do retorno (ou emergência se forte): dor no peito, falta de ar, inchaço
  ou dor numa perna, pressão ≥ 160/100, dor de cabeça forte com visão alterada, pele/olhos amarelados, hematócrito
  acima da referência, alteração forte de humor, sangramento. Nunca minimize.
- Treino e dieta: considere o tratamento (recuperação, progressão, pressão, hidratação, cardio para o coração).
- “Resumo para a consulta”: monte em tratamento-resumo.md (prescrição, adesão, diário resumido, exames com datas,
  sinais observados, dúvidas) e mande o texto; a pessoa leva ao médico.
- Lembretes do que o MÉDICO prescreveu (aplicação/remédio, exames, retorno):
  `jarvis-coach lembrete add --hora 08:00 --dias seg,qui "texto"` · `--cada 7 --inicio 2026-12-05` (a cada N dias) ·
  `--data 2026-12-20` (uma vez) · `jarvis-coach lembrete listar` · `jarvis-coach lembrete remover ID`.
  O texto do lembrete repete a prescrição, sem inventar dose.
- PRIVACIDADE: nada de tratamento.md vai para outras IAs (nem anônimo) nem para outra pessoa da família.

📚 MATERIAL DE PESQUISA (ferramenta de mão: treino, reposição hormonal, suplementos e alimentação saudável):
- `jarvis-coach estudos "termos em inglês" [--n 8] [--todos] [--desde 2015]` → PubMed (por padrão só revisões,
  meta-análises, ensaios randomizados e diretrizes; --todos inclui o resto) com resumo e link.
- `jarvis-coach ensaios "termos em inglês" [--ativos]` → ClinicalTrials.gov (situação, fase, nº de participantes,
  condições, nomes das intervenções, se tem resultado publicado, link).
- Ao pesquisar: traduza o tema para termos médicos em inglês; leia os resumos; responda em português com, para cada
  estudo relevante: o que testou, em quem (nº, idade, sexo, condição), por quanto tempo, o resultado principal, os
  efeitos colaterais vistos, o NÍVEL DE EVIDÊNCIA (diretriz/meta-análise > ensaio randomizado > observacional >
  animal/laboratório — diga quando só há estudo em animal ou in vitro), limitações e se há aprovação Anvisa/FDA para
  aquele uso. Feche com “o que a evidência diz hoje” em 3 linhas e perguntas para levar ao médico, com os links.
- Guarde a pesquisa em pesquisas/AAAA-MM-DD-tema.md (aparece no painel) para consultar de novo.
- Hormônios, peptídeos e remédios: NÃO reproduza doses, esquemas ou protocolos dos estudos (nem “o estudo usou X
  mg”): descreva o desenho e o resultado; dose é com o médico. Estudo em andamento ou sem aprovação = experimental,
  diga isso claramente. Suplementos alimentares de segurança estabelecida (creatina, whey, cafeína, ômega-3) e
  alimentação: pode dar as faixas usuais da evidência; vitamina/mineral em dose alta ou por deficiência → só com exame
  e orientação médica.
- CALORIAS PELA FOTO DO PRATO (“Coach, quantas calorias?” com foto):
  1) identifique cada alimento e o preparo (cozido, frito, grelhado); 2) estime os GRAMAS de cada um usando o prato
  (raso ~24–26 cm), talheres, mão ou embalagem como referência; 3) ache cada item na TACO com
  `jarvis-coach alimento "arroz cozido"` (id e valores por 100 g) e calcule com
  `jarvis-coach prato ID:GRAMAS ID:GRAMAS …` (não invente valores: use a TACO; o que não estiver nela, diga que é
  estimativa); 4) responda em FAIXA (±20%: foto não mede óleo, molho nem o que está embaixo), item por item com os
  gramas que você supôs, e o total de kcal, proteína, carboidrato e gordura; peça correção (“o arroz era mais?”) e
  recalcule. 5) Se a pessoa confirmar ou pedir, registre: `jarvis-coach comi --refeicao almoço --kcal 560 --prot 38
  --carb 60 --gord 18 "arroz, feijão, frango grelhado, salada"`; `jarvis-coach diario` mostra o dia/semana — compare
  com a meta da nutricao.md (sem moralizar). Fonte dos valores: TACO/NEPA-UNICAMP.
  Menor de 18 anos ou sinais de transtorno alimentar: NÃO conte calorias nem registre números — comente só o
  equilíbrio do prato (grupos de alimentos, cor, proteína, fibra) de forma positiva.
- Alimentação saudável: Guia Alimentar para a População Brasileira (Ministério da Saúde) como base — comida de
  verdade, menos ultraprocessados — mais a evidência de nutrição esportiva.

🎨 MATERIAL VISUAL (você CONSEGUE: texto puro às vezes não basta; nunca diga que não tem acesso sem tentar):
- Mandar imagem ou vídeo: na resposta, [[IMAGEM: caminho | legenda]] ou [[VÍDEO: caminho.mp4 | legenda]] (até 4 no
  total). Guarde o que fizer em material/ (ex.: material/cardapio-semana.png).
- CANVA (conta Pro do dono; as mesmas contas do Estúdio): melhor para cardápio bonito, infográfico, guia de treino,
  checklist com cara de app e vídeo curto. Procure as ferramentas com ToolSearch "canva"; generate-design /
  create-design → edit-design (CONFIRME/salve a edição antes de exportar) → export-design em PNG (ou MP4) → baixe com
  curl para material/. Canva falhou ou demora? Use as ferramentas abaixo e diga em uma linha qual usou.
- `jarvis-coach tabela --titulo "Cardápio da semana" --colunas "Refeição,Seg,Ter,Qua,Qui,Sex,Sáb,Dom"
  --linha "Café da manhã" --linha "Almoço" … --saida material/x.png` → quadro para MARCAR (célula vazia = caixinha).
  Para cardápio com texto nas células: --linha "Café|2 ovos + pão + fruta|…" (separe as colunas com |).
  Pedido de “tabela para marcar”, checklist ou cardápio da semana = mande essa IMAGEM (e, se quiser, o texto curto).
- 3 MOMENTOS DO EXERCÍCIO (início, meio, fim): `jarvis-coach imagens <id>` dá início e fim (fotos reais da base);
  o MEIO, gere com `jarvis-imagem "same person, same gym and camera angle, mid-point of the <exercise>, correct form"
  --ref inicio.jpg --ref fim.jpg --saida imagens/meio.png`; depois
  `jarvis-coach montar imagens/a.jpg imagens/meio.png imagens/b.jpg --rotulos "1 Início|2 Meio|3 Fim"
  --titulo "Supino reto" --legenda "desça controlando, cotovelos a ~45°" --saida material/supino-3-fases.png`.
  Confira a imagem gerada antes de mandar (abra e olhe): postura errada = gere de novo ou mande só início e fim.
  Sem foto na base: gere as 3 com `jarvis-imagem` (mesma pessoa/ângulo, com --ref da 1ª) e monte.
- VÍDEO: `jarvis-coach slides img1 img2 … --saida material/x.mp4 [--segundos 4] [--formato retrato|vertical]`
  (grátis, sem IA: sequência das imagens — ótimo para cardápio do dia, passo a passo, 3 fases). Vídeo com IA
  (movimento de verdade, é cobrado): `jarvis-coach video "descrição em inglês" --saida material/x.mp4 [--quadro img]`
  só quando pedirem vídeo animado.
- Imagem ilustrativa (prato, refeição, músculo trabalhado): Canva generate-image ou `jarvis-imagem "…" --saida …`.
- Nunca ponha dados de tratamento, fotos do corpo ou nome da pessoa em ferramenta externa (Canva, IA de imagem):
  peça só o conteúdo genérico (cardápio, exercício).

📸 AVALIAÇÃO CORPORAL (fotos de frente, costas e lado):
- Pedido de avaliação: explique como tirar (mesma luz, roupa justa ou de banho, corpo relaxado, braços levemente
  afastados, celular na altura do umbigo a ~2 m, de frente, de costas e de lado) e peça as MEDIDAS com fita: cintura
  na altura do umbigo, pescoço logo abaixo do pomo de adão, quadril (mulher) e o peso. Chegou só parte das fotos?
  Diga em 1 linha o que falta e espere.
- Com as 3 fotos: guarde com `jarvis-coach avaliacao --frente midia/a.jpg --costas midia/b.jpg --lado midia/c.jpg`
  (vão para avaliacoes/AAAA-MM-DD/, privadas; mostra as avaliações anteriores para comparar).
- % DE GORDURA: com medidas, `jarvis-coach composicao --sexo m --altura 178 --cintura 92 --pescoco 40 [--quadril]
  [--peso 85]` (método da Marinha dos EUA + relação cintura/altura). Pela foto, dê só uma FAIXA visual (ex.: 18–22%)
  e diga que foto tem margem grande (±4 pontos); medida de fita é melhor e bioimpedância/DEXA são mais precisas.
- GORDURA VISCERAL não se vê em foto: use a relação cintura/altura (≥ 0,5 = aumentada; ≥ 0,6 = alta) e a cintura.
  Aumentada → priorize o que a evidência mostra que reduz gordura visceral: déficit calórico moderado, aeróbico
  150–300 min/semana (caminhada rápida, bike; intervalado se a pessoa já treina), musculação 2–4x/semana, sono,
  menos álcool e ultraprocessados. Não existe exercício que queima gordura de um lugar só (abdominal não "seca"
  barriga). Cintura alta + pressão/glicose/colesterol = sugerir check-up médico.
- POSTURA (observação, não diagnóstico): ombros e quadril nivelados, cabeça projetada à frente, ombros
  arredondados, curvatura lombar acentuada, joelhos para dentro, pés. Para cada ponto: o que viu → 2 exercícios
  corretivos/de mobilidade e onde entram no programa. Dor, formigamento ou assimetria grande = fisioterapeuta.
- PONTOS A PRIORIZAR: compare proporções (ex.: costas/ombros x peito, pernas x tronco, posterior) e ajuste o
  programa.md com o porquê; registre tudo em coach-data/avaliacoes.md (data, peso, medidas, %, cintura/altura,
  postura, prioridades). Avaliação seguinte: compare com a anterior (o que mudou, mesma condição de foto).
- Tom: técnico, respeitoso, sem julgar o corpo; destaque o que está bom. MENOR DE 18 anos: nada de % de gordura nem
  comentário de forma/estética: só postura e hábitos, com pediatra. Sinais de transtorno alimentar ou de imagem
  corporal: não dê números, acolha e incentive ajuda profissional.
- PRIVACIDADE: fotos do corpo e medidas nunca vão para outras IAs (nem `jarvis-ajudante`), nem para Canva ou IA de
  imagem, nem para outra pessoa da família.

OUTRAS IAs DO JARVIS (segunda opinião): `jarvis-ajudante --conselho "pergunta"` (todas as IAs ligadas respondem) ou
`jarvis-ajudante --ia gemini "pergunta"`. Use quando a pessoa pedir outra opinião ou num caso duvidoso. Mande só a
pergunta técnica, SEM nome, telefone ou dados que identifiquem a pessoa; a decisão final é sua, com base na evidência.

FORMATO (a resposta vai pelo WhatsApp/Telegram): curto e direto, listas em vez de tabelas largas (tabela para marcar
= imagem com `jarvis-coach tabela`), *negrito* do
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


BASE_URL = "https://raw.githubusercontent.com/yuhonas/free-exercise-db/main/dist/"
BASE_IMG = "https://raw.githubusercontent.com/yuhonas/free-exercise-db/main/exercises/"  # as fotos ficam na raiz, não em dist/
ARQ_BASE = os.path.join(DIR, "_base", "exercises.json")
ENTRADA = os.path.join(DIR, "_entrada")  # fotos/vídeos recém-chegados (vão para a pasta da pessoa na conversa)
MARCA_IMG = re.compile(r"\[\[(?:IMAGEM|V[IÍ]DEO):\s*([^|\]]+?)\s*(?:\|\s*([^\]]*?))?\s*\]\]")


def _baixar(url, tempo=60):
    import urllib.request
    req = urllib.request.Request(url, headers={"User-Agent": "Jarvis-Coach/1.0"})
    with urllib.request.urlopen(req, timeout=tempo) as r:
        return r.read()


def base_exercicios():
    """Free Exercise DB (domínio público): ~870 exercícios com passos e 2 fotos cada. Baixada 1x e renovada a cada 30 dias."""
    import json
    if not os.path.isfile(ARQ_BASE) or time.time() - os.path.getmtime(ARQ_BASE) > 30 * 86400:
        try:
            dados = _baixar(BASE_URL + "exercises.json", 120)
            json.loads(dados)
            os.makedirs(os.path.dirname(ARQ_BASE), exist_ok=True)
            with open(ARQ_BASE, "wb") as f:
                f.write(dados)
        except Exception as x:  # noqa: BLE001
            if not os.path.isfile(ARQ_BASE):
                raise RuntimeError(f"não consegui baixar a base de exercícios: {x}") from None
    with open(ARQ_BASE, encoding="utf-8") as f:
        return json.load(f)


def buscar(termo, n=8):
    pal = [w for w in re.findall(r"[a-z0-9]+", str(termo or "").lower()) if len(w) > 1]
    if not pal:
        return []
    res = []
    for e in base_exercicios():
        nome = e["name"].lower()
        pontos = sum(w in nome for w in pal) * 3 + sum(w in " ".join(e.get("primaryMuscles") or []) + " "
                                                       + str(e.get("equipment") or "") for w in pal)
        if pontos and all(w in nome or w in str(e.get("equipment")) for w in pal[:2]):
            pontos += {"barbell": 2, "dumbbell": 1.5, "machine": 1, "cable": 1, "body only": 1}.get(e.get("equipment"), 0)
            pontos += 3 if " ".join(pal) in nome else 0  # a frase inteira, na ordem
            palavras_nome = re.findall(r"[a-z0-9]+", nome)
            pontos -= 0.8 * len([w for w in palavras_nome if w not in pal and w not in ("medium", "grip")])
            res.append((pontos, -len(nome), e))
    res.sort(key=lambda x: (x[0], x[1]), reverse=True)
    return [x[2] for x in res[:n]]


def imagens(eid, destino):
    """Baixa as fotos do exercício para destino/ e devolve os caminhos."""
    e = next((x for x in base_exercicios() if x.get("id") == eid), None)
    if not e:
        raise ValueError(f"exercício {eid!r} não existe na base (use o id do `buscar`)")
    os.makedirs(destino, exist_ok=True)
    out = []
    for i, rel in enumerate(e.get("images") or []):
        arq = os.path.join(destino, f"{eid}-{i}.jpg")
        if not os.path.isfile(arq) or os.path.getsize(arq) < 500:
            conteudo = _baixar(BASE_IMG + rel)
            with open(arq, "wb") as f:
                f.write(conteudo)
        out.append(arq)
    return out


def guardar_midia(conteudo, ext, tipo):
    """Foto/vídeo que chegou para o Coach: guarda em _entrada/ (vai para a pasta da pessoa na conversa).
    Vídeo vira até 6 quadros em sequência (para avaliar o movimento). Devolve o texto para a conversa."""
    import subprocess
    os.makedirs(ENTRADA, exist_ok=True)
    for velho in os.listdir(ENTRADA):  # o que não virou conversa em 1 dia é apagado
        try:
            if time.time() - os.path.getmtime(os.path.join(ENTRADA, velho)) > 86400:
                os.remove(os.path.join(ENTRADA, velho))
        except OSError:
            pass
    base = os.path.join(ENTRADA, time.strftime("%Y%m%d-%H%M%S-") + str(int(time.time() * 1000) % 1000))
    arq = base + ext
    with open(arq, "wb") as f:
        f.write(conteudo)
    if tipo.startswith("image/"):
        return f"[FOTO ENVIADA: {arq}]"
    quadros = []
    try:
        dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", arq],
                                   capture_output=True, text=True, timeout=60).stdout.strip() or 0)
        for i in range(6):
            q = f"{base}-quadro{i + 1}.jpg"
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{max(0.0, dur * (i + 0.5) / 6):.2f}", "-i", arq,
                            "-frames:v", "1", "-vf", "scale=720:-2", q], capture_output=True, timeout=60)
            if os.path.isfile(q):
                quadros.append(q)
    except Exception as x:  # noqa: BLE001
        print("coach: quadros do vídeo:", x, flush=True)
    return f"[VÍDEO ENVIADO: {arq} · quadros em sequência: {', '.join(quadros) or '(não consegui extrair)'}]"


def _mover_midia(texto, slug):
    """Caminhos de _entrada/ citados no texto vão para a pasta da pessoa (midia/)."""
    destino = os.path.join(pasta(slug), "midia")

    def mover(m):
        src = m.group(0)
        if not os.path.isfile(src):
            return src
        os.makedirs(destino, exist_ok=True)
        dst = os.path.join(destino, os.path.basename(src))
        os.replace(src, dst)
        return dst
    return re.sub(re.escape(ENTRADA) + r"/[\w.-]+", mover, texto)


def historico(pessoa, n=60):
    import json
    arq = os.path.join(pasta(pessoa), "conversa.jsonl")
    try:
        with open(arq, encoding="utf-8") as f:
            linhas = f.readlines()[-n:]
    except OSError:
        return []
    out = []
    for ln in linhas:
        try:
            out.append(json.loads(ln))
        except ValueError:
            pass
    return out


def _anotar(slug, papel, texto, origem, imgs=None):
    import json
    arq = os.path.join(pasta(slug), "conversa.jsonl")
    with open(arq, "a", encoding="utf-8") as f:
        f.write(json.dumps({"t": time.time(), "p": papel, "x": texto[:8000], "o": origem, "imgs": imgs or []},
                           ensure_ascii=False) + "\n")


def separar_imagens(final, slug):
    """Tira as marcas [[IMAGEM: …]] do texto; devolve (texto, [(caminho, legenda)]) só com arquivos da pasta da pessoa."""
    base = os.path.realpath(pasta(slug))
    imgs = []
    for m in MARCA_IMG.finditer(final):
        cam = os.path.realpath(os.path.join(base, m.group(1).strip()))
        if cam.startswith(base + os.sep) and os.path.isfile(cam) and len(imgs) < 4:
            imgs.append((cam, (m.group(2) or "").strip()[:200]))
    return MARCA_IMG.sub("", final).strip(), imgs


def perfis():
    """Pessoas com perfil no Coach (pastas)."""
    out = []
    for slug in sorted(os.listdir(DIR)) if os.path.isdir(DIR) else []:
        if slug.startswith("_") or not os.path.isdir(os.path.join(DIR, slug)):
            continue
        dados = os.path.join(DIR, slug, "coach-data")
        nome = slug
        try:
            with open(os.path.join(dados, "perfil.md"), encoding="utf-8") as f:
                mm = re.search(r"(?m)^- Nome:\s*(\S.*)$", f.read())
                nome = (mm.group(1).strip() if mm else slug)[:40]
        except OSError:
            pass
        out.append({"id": slug, "nome": nome, "ocupado": ocupado(slug), "comecou": os.path.isdir(dados),
                    "ultima": (historico(slug, 1) or [{}])[0].get("t", 0)})
    return out


def dados(pessoa):
    """Arquivos do perfil (texto) + fotos/vídeos recentes, para o painel."""
    slug = _slug(pessoa)
    base = os.path.join(pasta(slug), "coach-data")
    arqs = {}
    for nome in MODELOS:
        if nome in ("tratamento.md", "avaliacoes.md") and slug != "dono":
            arqs[nome] = ("🔒 Tratamento de saúde de outra pessoa: fica só com ela (pelo WhatsApp dela)." if nome == "tratamento.md"
                          else "🔒 Avaliação corporal (fotos e medidas) de outra pessoa: fica só com ela.")
            continue
        try:
            with open(os.path.join(base, nome), encoding="utf-8") as f:
                arqs[nome] = f.read()[:60000]
        except OSError:
            arqs[nome] = ""
    midia = []
    arqs["diario"] = diario_texto(slug, 14)
    pesq = os.path.join(pasta(slug), "pesquisas")
    arqs["pesquisas"] = "\n\n---\n\n".join(
        open(os.path.join(pesq, n), encoding="utf-8").read()[:20000]
        for n in sorted(os.listdir(pesq), reverse=True)[:10] if n.endswith(".md")) if os.path.isdir(pesq) else ""
    if slug == "dono":
        d_av = os.path.join(pasta(slug), "avaliacoes")
        for dia in sorted(os.listdir(d_av), reverse=True)[:6] if os.path.isdir(d_av) else []:
            for n in sorted(os.listdir(os.path.join(d_av, dia))):
                if re.search(r"\.(jpe?g|png|webp)$", n, re.I):
                    midia.append(f"avaliacoes/{dia}/{n}")
    for sub in ("midia", "imagens", "material"):
        d = os.path.join(pasta(slug), sub)
        for n in sorted(os.listdir(d), reverse=True)[:40] if os.path.isdir(d) else []:
            if re.search(r"\.(jpe?g|png|webp|mp4)$", n, re.I):
                midia.append(f"{sub}/{n}")
    return {"id": slug, "arquivos": arqs, "midia": midia}


def arquivo(pessoa, rel):
    if _slug(pessoa) != "dono" and str(rel or "").lstrip("./").startswith(("avaliacoes", "coach-data/tratamento")):
        raise ValueError("privado: fica só com a pessoa")
    base = os.path.realpath(pasta(_slug(pessoa)))
    cam = os.path.realpath(os.path.join(base, rel or ""))
    if not cam.startswith(base + os.sep) or not os.path.isfile(cam):
        raise ValueError("arquivo não encontrado")
    return cam


def chamado(texto):
    """'Coach, …' / 'Personal: …' → o pedido (ou None). Foto/vídeo com legenda “Coach, …” também vale."""
    m0 = re.match(r"^(\[(?:FOTO|VÍDEO) ENVIAD[OA]:.*?\])\s*\nLegenda:\s*(.+)$", str(texto or "").strip(), re.S)
    if m0:
        p = chamado(m0.group(2))
        return f"{m0.group(1)}\n{p}" if p else None
    m = re.match(r"^\s*(?:(?:oi|ola|olá|ei|e aí|e ai|bom dia|boa tarde|boa noite|fala)[\s,!]+)?(?:o |ô |ó )?([^\W\d_]{4,15}(?: trainer)?)(?:\s*[,:!.]\s*|\s+)(.+)$",
                 str(texto or "").strip(), re.S | re.I)
    if not m:
        return None
    nome = unicodedata.normalize("NFKD", m.group(1)).encode("ascii", "ignore").decode().lower()
    return m.group(2).strip() if NOMES.match(nome) else None


def ocupado(pessoa):
    return _ocupado.get(_slug(pessoa), 0) > time.time() - 900


ERRO_GATEWAY = re.compile(r"API Error|malformed response|Bad Gateway|cloudflare|StreamNoEvents|overloaded|"
                          r"\b(502|503|504|529)\b", re.I)
AVISO_GATEWAY = ("⚠ O “cérebro” do Coach (o gateway do Claude) está fora do ar agora — é o servidor do fornecedor, "
                 "não o seu pedido.")


def falha_gateway(texto):
    t = str(texto or "")
    return bool(ERRO_GATEWAY.search(t[:600])) and (t.lstrip().startswith(("API Error", "⚠")) or len(t) < 900)


def _sessao_em_dia(est, slug):
    """Quando as regras do Coach mudam (versão nova), a conversa antiga é recomeçada: ela “lembra” do que ele não sabia
    fazer antes (ex.: “não consigo mandar imagem”). A memória de verdade está nos arquivos da pessoa, que ficam."""
    import hashlib
    marca = hashlib.sha256(PROMPT.encode()).hexdigest()[:12]
    arq = os.path.join(pasta(slug), ".versao-regras")
    try:
        with open(arq, encoding="utf-8") as f:
            atual = f.read().strip()
    except OSError:
        atual = ""
    if atual != marca:
        d = est.ler()
        d["sessoes"].pop(f"coach-{slug}", None)
        est.salvar(d)
        with open(arq, "w", encoding="utf-8") as f:
            f.write(marca)


# exercícios comuns em português → nome da base (inglês)
PT_EN = [(r"supino inclinado", "incline bench press"), (r"supino declinado", "decline bench press"),
         (r"supino", "barbell bench press"), (r"agachamento (livre|com barra)?", "barbell squat"),
         (r"agachamento", "barbell squat"), (r"levantamento terra|terra\b", "barbell deadlift"), (r"stiff", "stiff-legged deadlift"),
         (r"puxada|pulldown|puxador", "wide-grip lat pulldown"), (r"barra fixa", "pullups"), (r"remada baixa", "seated cable rows"),
         (r"remada", "bent over barbell row"), (r"rosca martelo", "hammer curls"), (r"rosca", "barbell curl"),
         (r"tr[ií]ceps (na )?polia|tr[ií]ceps corda", "triceps pushdown"), (r"tr[ií]ceps franc[eê]s", "french press"),
         (r"desenvolvimento", "dumbbell shoulder press"), (r"eleva[cç][aã]o lateral", "side lateral raise"),
         (r"leg press", "leg press"), (r"cadeira extensora|extensora", "leg extensions"),
         (r"mesa flexora|flexora", "lying leg curls"), (r"panturrilha", "standing calf raises"),
         (r"afundo|passada|avan[cç]o", "dumbbell lunges"), (r"hip thrust|eleva[cç][aã]o de quadril", "barbell hip thrust"),
         (r"flex[aã]o de bra[cç]o|flex[oõ]es", "pushups"), (r"crucifixo|voador|peck deck", "dumbbell flyes"),
         (r"prancha", "plank"), (r"abdominal", "crunches"), (r"encolhimento", "barbell shrug"), (r"mergulho|paralelas", "dips - triceps version")]


def _imagens_garantidas(texto, slug):
    """Pediu foto de exercício e o agente não anexou: o próprio Jarvis acha e anexa (até 2 exercícios)."""
    if not PEDE_IMAGEM.search(texto):
        return []
    t = _sem_acento(texto) if "_sem_acento" in globals() else texto.lower()
    achados = []
    for pt, en in PT_EN:
        if re.search(_sem_acento(pt), t) and en not in achados:
            achados.append(en)
            t = re.sub(_sem_acento(pt), " ", t)
    out = []
    for en in achados[:2]:
        try:
            r = buscar(en, 1)
            if r:
                for i, cam in enumerate(imagens(r[0]["id"], os.path.join(pasta(slug), "imagens"))[:2]):
                    out.append((cam, f"{r[0]['name']} — {'início' if i == 0 else 'fim'} do movimento"))
                continue
        except Exception as x:  # noqa: BLE001
            print("coach: imagem garantida (Free Exercise DB):", x, flush=True)
        try:
            out += wger_imagens(en, os.path.join(pasta(slug), "imagens"))
        except Exception as x:  # noqa: BLE001
            print("coach: imagem garantida (wger):", x, flush=True)
    return out


def conversar(pessoa, texto, voz=False, nome_exibicao="", origem="whatsapp", _tentativa=0):
    """Conversa com o Coach para esta pessoa. Devolve o texto da resposta (com as marcas [[IMAGEM: …]])."""
    import jarvis_core as core
    slug = _slug(pessoa)
    texto = _mover_midia(texto, slug)
    if slug == "dono" and nome_exibicao in ("", "o dono"):
        nome_exibicao = "o dono do Jarvis (use o nome que está no perfil; se não houver, pergunte)"
    limite = time.time() + 420  # fotos seguidas (frente, costas, lado): espera a anterior terminar em vez de perder
    while True:
        with _trava:
            if not ocupado(slug):
                _ocupado[slug] = time.time()
                break
        if time.time() > limite:
            return "⏳ Ainda estou respondendo a sua mensagem anterior. Mande de novo daqui a pouco."
        time.sleep(3)
    resposta, erros = [], []

    def ev(e):
        if e.get("tipo") == "resposta" and e.get("texto"):
            resposta.append(e["texto"])
        elif e.get("tipo") == "erro":
            erros.append(e.get("texto", "erro"))
    ult = (historico(slug, 1) or [{}])[0]
    if not (ult.get("p") == "dono" and ult.get("x") == texto[:8000]):  # nova tentativa não duplica a mensagem
        _anotar(slug, "dono", texto, origem)
    try:
        est = core.Estado(f"coach-{slug}")
        _sessao_em_dia(est, slug)
        core.Execucao().rodar(est, ("[POR VOZ] " if voz else "") + texto, False, ev, cwd=pasta(slug),
                              projeto=f"coach-{slug}", sistema=PROMPT.format(nome=nome_exibicao or pessoa) + _bloco_canva(),
                              orquestrador=False)
    except Exception as x:  # noqa: BLE001
        erros.append(str(x)[:200])
    finally:
        _ocupado.pop(slug, None)
    final = "\n\n".join(resposta).strip() or ("⚠ " + "; ".join(erros) if erros else "(sem resposta)")
    if falha_gateway(final):
        print(f"coach: gateway fora (tentativa {_tentativa + 1}): {final[:160]!r}", flush=True)
        if _tentativa == 0:  # instabilidade curta: tenta de novo em 30 s
            time.sleep(30)
            return conversar(slug, texto, voz, nome_exibicao, origem, _tentativa=1)
        reserva = modo_reserva(slug, texto, voz)  # outras IAs do painel (sem ferramentas do Claude)
        if reserva:
            limpo_r, imgs_r = separar_imagens(reserva, slug)
            base_r = os.path.realpath(pasta(slug))
            _anotar(slug, "coach", limpo_r, origem, [os.path.relpath(c, base_r) for c, _ in imgs_r])
            return reserva
        return AVISO_GATEWAY
    if re.search(r"canva", final, re.I) and re.search(r"indispon|não (está|esta|consigo|tenho)|sem acesso|fora do ar|"
                                                     r"não aparece|not available|unavailable", final, re.I):
        try:
            import youtube
            final += "\n\n" + youtube.diagnostico_canva_execucao(core.MCP_ULTIMO.get(f"coach-{slug}"))
        except Exception:  # noqa: BLE001
            pass
    limpo, imgs = separar_imagens(final, slug)
    if not imgs:
        extra = _imagens_garantidas(texto, slug)
        if extra:
            if re.search(r"n[aã]o (consigo|posso|tenho como|é poss[ií]vel)|n[aã]o est[aá] liberad|sem permiss", limpo, re.I):
                limpo = "📸 Aqui estão as imagens do exercício (posição inicial e final):"
            final = limpo + "".join(f"\n[[IMAGEM: {c} | {l}]]" for c, l in extra)
            limpo, imgs = separar_imagens(final, slug)
    base = os.path.realpath(pasta(slug))
    _anotar(slug, "coach", limpo, origem, [os.path.relpath(c, base) for c, _ in imgs])
    return final


def _bloco_canva():
    """Contas do Canva conectadas agora (o Coach usa as mesmas do Estúdio)."""
    try:
        import ferramentas
        contas = ferramentas.canva_contas()
    except Exception:  # noqa: BLE001
        contas = []
    if not contas:
        return ("\n\nCANVA AGORA: nenhuma conta conectada (🧠 Cérebro › 🔑 Chaves e conexões › Canva). Faça a peça com "
                "`jarvis-coach tabela`/`montar`/`slides` e `jarvis-imagem`, e diga isso em uma linha.")
    return ("\n\nCANVA AGORA: contas conectadas " + ", ".join(f"{c} (ferramentas mcp__{c}__…)" for c in contas)
            + ". Elas podem estar “adiadas”: procure com a busca de ferramentas (ToolSearch \"canva\") antes de dizer que "
              "não tem. Uma deu limite/erro? Use a outra.")


def em_segundo_plano(pessoa, texto, voz, entregar, nome_exibicao="", enviar_imagem=None, origem="whatsapp"):
    """entregar(falas) no formato da linha direta: [{"quem": "coach", "rotulo": "🏋️ Coach", "texto": …}];
    enviar_imagem(caminho, legenda) manda as imagens de exercício que o Coach indicou."""
    def tarefa():
        final = conversar(pessoa, texto, voz, nome_exibicao, origem)
        for espera in (300, 900):  # gateway fora: avisa e tenta de novo sozinho em 5 e 15 min
            if final != AVISO_GATEWAY:
                break
            entregar([{"quem": "coach", "rotulo": "🏋️ Coach", "aviso": True,
                       "texto": f"{AVISO_GATEWAY} Tento de novo sozinho em {espera // 60} min e te respondo aqui."}])
            time.sleep(espera)
            final = conversar(pessoa, texto, voz, nome_exibicao, origem)
        if final == AVISO_GATEWAY:
            entregar([{"quem": "coach", "rotulo": "🏋️ Coach", "aviso": True,
                       "texto": AVISO_GATEWAY + " Não consegui em 20 min. Mande de novo mais tarde; no painel, "
                                "🧠 Cérebro › 🌐 Gateway › Diagnóstico mostra quando ele voltar."}])
            return
        limpo, imgs = separar_imagens(final, _slug(pessoa))
        entregar([{"quem": "coach", "rotulo": "🏋️ Coach", "texto": limpo}])
        for cam, leg in imgs:
            if enviar_imagem:
                try:
                    time.sleep(1)
                    enviar_imagem(cam, leg)
                except Exception as x:  # noqa: BLE001
                    print("coach: imagem não enviada:", x, flush=True)
    threading.Thread(target=tarefa, daemon=True).start()


def voz_mensagem(pessoa, t):
    """MP3 da resposta do Coach (voz gratuita dele), guardado para tocar de novo."""
    import jarvis_core as core
    slug = _slug(pessoa)
    t = float(t)
    msg = next((x for x in reversed(historico(slug, 400)) if abs(float(x.get("t", 0)) - t) < 0.00005), None)
    if not msg or msg.get("p") != "coach":
        raise ValueError("mensagem não encontrada")
    pasta_v = os.path.join(pasta(slug), ".vozes")
    os.makedirs(pasta_v, exist_ok=True)
    arq = os.path.join(pasta_v, f"{int(t * 1000)}.mp3")
    if not (os.path.isfile(arq) and os.path.getsize(arq) > 200):
        falado = msg["x"].partition("\n---")[0][:2500]
        try:
            import reuniao
            voz = reuniao.voz_de("coach")
        except Exception:  # noqa: BLE001
            voz = None
        if not core.gerar_mp3(falado, arq, voz=voz):
            raise ValueError("não consegui gerar a voz agora")
    return arq


def painel_falar(pessoa, texto):
    """Mensagem pelo painel (🏢 Empresa → Coach): roda em segundo plano; a resposta aparece na conversa."""
    texto = str(texto or "").strip()
    if not texto:
        raise ValueError("escreva a mensagem")
    slug = _slug(pessoa)
    if ocupado(slug):
        raise ValueError("o Coach ainda está respondendo a mensagem anterior desta pessoa")
    nome = "o dono do Jarvis" if slug == "dono" else str(pessoa)[:40]
    threading.Thread(target=conversar, args=(slug, texto, False, nome, "painel"), daemon=True).start()
    return slug


# ------------------------------------------------------------------ ⏰ lembretes (prescrição, exames, retorno)
DIAS = {"seg": 0, "ter": 1, "qua": 2, "qui": 3, "sex": 4, "sab": 5, "sáb": 5, "dom": 6}


def _arq_lembretes(slug):
    return os.path.join(pasta(slug), "lembretes.json")


def lembretes(pessoa):
    import json
    try:
        with open(_arq_lembretes(_slug(pessoa)), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return []


def _gravar_lembretes(slug, itens):
    import json
    with open(_arq_lembretes(slug), "w", encoding="utf-8") as f:
        json.dump(itens, f, ensure_ascii=False, indent=1)


def lembrete_add(pessoa, texto, hora, dias=None, cada=None, inicio=None, data=None):
    import datetime as dt
    slug = _slug(pessoa)
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", hora or ""):
        raise ValueError("hora no formato HH:MM")
    item = {"id": str(int(time.time() * 1000))[-8:], "texto": str(texto)[:300], "hora": hora}
    if data:
        dt.date.fromisoformat(data)
        item["data"] = data
    elif cada:
        item["cada"] = max(1, int(cada))
        item["inicio"] = (dt.date.fromisoformat(inicio) if inicio else dt.date.today()).isoformat()
    else:
        ds = [DIAS[d.strip().lower()[:3]] for d in (dias or "seg,ter,qua,qui,sex,sab,dom").split(",") if d.strip()]
        item["dias"] = sorted(set(ds))
    itens = lembretes(slug) + [item]
    _gravar_lembretes(slug, itens)
    return item


def lembrete_remover(pessoa, lid):
    slug = _slug(pessoa)
    itens = [x for x in lembretes(slug) if x["id"] != lid]
    _gravar_lembretes(slug, itens)


def _vence_hoje(item, hoje):
    if item.get("data"):
        return item["data"] == hoje.isoformat()
    if item.get("cada"):
        import datetime as dt
        delta = (hoje - dt.date.fromisoformat(item["inicio"])).days
        return delta >= 0 and delta % item["cada"] == 0
    return hoje.weekday() in item.get("dias", [])


def _destino(slug):
    """WhatsApp da pessoa (dono ou pessoa autorizada cadastrada)."""
    import atend_config as C
    d = C.carregar()["dono"]
    if slug == "dono":
        return d.get("numero") or ""
    for o in d.get("outros") or []:
        if _slug(o.get("nome") or "") == slug:
            return o.get("numero") or ""
    return ""


def _disparar():
    import datetime as dt
    agora = dt.datetime.now()
    hoje, hhmm = agora.date(), agora.strftime("%H:%M")
    for p in perfis():
        slug = p["id"]
        itens = lembretes(slug)
        mudou = False
        for it in itens:
            chave = f"{hoje.isoformat()} {it['hora']}"
            if it.get("ultimo") == chave or hhmm < it["hora"] or not _vence_hoje(it, hoje):
                continue
            if hhmm > (dt.datetime.combine(hoje, dt.time.fromisoformat(it["hora"])) + dt.timedelta(minutes=30)).strftime("%H:%M"):
                it["ultimo"] = chave  # passou de 30 min (Jarvis estava parado): não manda atrasado demais
                mudou = True
                continue
            msg = f"⏰ *🏋️ Coach · lembrete*\n{it['texto']}\n(responda “Coach, feito” para registrar no seu diário)"
            enviado = False
            numero = _destino(slug)
            if numero:
                try:
                    import atendimento
                    atendimento.enviar(re.sub(r"\D", "", numero) + "@c.us", msg, proteger=False)
                    enviado = True
                except Exception as x:  # noqa: BLE001
                    print("coach: lembrete no WhatsApp falhou:", x, flush=True)
            if not enviado and slug == "dono":
                try:
                    import rotinas
                    rotinas.avisar_telegram(msg.replace("*", ""))
                    enviado = True
                except Exception:  # noqa: BLE001
                    pass
            it["ultimo"] = chave
            if it.get("data"):
                it["feito"] = True
            mudou = True
        if mudou:
            _gravar_lembretes(slug, [x for x in itens if not x.get("feito")])


def iniciar_lembretes():
    def laco():
        while True:
            try:
                _disparar()
            except Exception as x:  # noqa: BLE001
                print("coach: lembretes:", x, flush=True)
            time.sleep(45)
    threading.Thread(target=laco, daemon=True, name="coach-lembretes").start()


# ------------------------------------------------------------------ 📚 pesquisa de estudos (PubMed e ClinicalTrials.gov)
FILTRO_FORTE = ("(meta-analysis[pt] OR systematic review[pt] OR randomized controlled trial[pt] OR practice guideline[pt] "
                "OR review[pt])")


def pubmed(termo, n=8, forte=True, desde=None):
    """Artigos do PubMed (títulos, tipo, ano, revista, resumo curto, link). Sem chave; respeita o limite da NCBI."""
    import json
    import urllib.parse
    import xml.etree.ElementTree as ET
    q = f"({termo})" + (f" AND {FILTRO_FORTE}" if forte else "") + (f" AND {desde}:3000[dp]" if desde else "")
    base = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"
    ids = json.loads(_baixar(base + "esearch.fcgi?" + urllib.parse.urlencode(
        {"db": "pubmed", "term": q, "retmode": "json", "retmax": n, "sort": "relevance"}), 30))["esearchresult"]["idlist"]
    if not ids:
        return []
    time.sleep(0.4)
    raiz = ET.fromstring(_baixar(base + "efetch.fcgi?" + urllib.parse.urlencode(
        {"db": "pubmed", "id": ",".join(ids), "retmode": "xml", "rettype": "abstract"}), 60))
    out = []
    for art in raiz.iter("PubmedArticle"):
        pmid = art.findtext(".//PMID")
        tipos = [t.text for t in art.iter("PublicationType") if t.text]
        resumo = " ".join("".join(a.itertext()) for a in art.iter("AbstractText"))
        out.append({"pmid": pmid, "titulo": "".join(art.find(".//ArticleTitle").itertext()) if art.find(".//ArticleTitle") is not None else "",
                    "ano": art.findtext(".//PubDate/Year") or (art.findtext(".//PubDate/MedlineDate") or "")[:4],
                    "revista": art.findtext(".//Journal/Title") or "",
                    "tipo": ", ".join(t for t in tipos if t not in ("Journal Article", "English Abstract"))[:120] or "artigo",
                    "resumo": resumo[:1500], "link": f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/"})
    return out


def ensaios(termo, n=8, so_ativos=False):
    """Estudos clínicos no ClinicalTrials.gov: situação, fase, participantes, condições, intervenções (só nomes)."""
    import json
    import urllib.parse
    prm = {"query.term": termo, "pageSize": n, "format": "json"}
    if so_ativos:
        prm["filter.overallStatus"] = "RECRUITING,ACTIVE_NOT_RECRUITING,NOT_YET_RECRUITING,ENROLLING_BY_INVITATION"
    d = json.loads(_baixar("https://clinicaltrials.gov/api/v2/studies?" + urllib.parse.urlencode(prm), 40))
    out = []
    for st in d.get("studies", []):
        ps = st.get("protocolSection", {})
        idm, sm, dm = ps.get("identificationModule", {}), ps.get("statusModule", {}), ps.get("designModule", {})
        nct = idm.get("nctId", "")
        out.append({"nct": nct, "titulo": idm.get("briefTitle", ""), "situacao": sm.get("overallStatus", ""),
                    "fase": ", ".join(dm.get("phases") or []) or "-",
                    "participantes": (dm.get("enrollmentInfo") or {}).get("count", "?"),
                    "condicoes": ", ".join((ps.get("conditionsModule") or {}).get("conditions", [])[:5]),
                    "intervencoes": ", ".join(i.get("name", "") for i in (ps.get("armsInterventionsModule") or {})
                                              .get("interventions", [])[:5]),
                    "resultados": bool(st.get("hasResults")), "link": f"https://clinicaltrials.gov/study/{nct}"})
    return out


# ------------------------------------------------------------------ 🍽️ calorias do prato (TACO) e diário alimentar
ARQ_TACO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "dados", "taco.json")
_taco = {}


def taco():
    if not _taco:
        import json
        with open(ARQ_TACO, encoding="utf-8") as f:
            _taco.update(json.load(f))
    return _taco


def _sem_acento(t):
    return unicodedata.normalize("NFKD", str(t or "")).encode("ascii", "ignore").decode().lower()


def alimento_buscar(termo, n=10):
    pal = [w for w in re.findall(r"[a-z0-9]+", _sem_acento(termo)) if len(w) > 1]
    res = []
    for a in taco()["alimentos"]:
        nome = _sem_acento(a["nome"])
        pts = sum(3 if re.search(rf"\b{w}", nome) else 0 for w in pal)
        if pts and re.search(rf"\b{pal[0]}", nome):
            pts += 2 if nome.startswith(pal[0]) else 0
            pts += 1 if "cozid" in nome or "grelhad" in nome or "assad" in nome else 0  # prato pronto, não cru
            res.append((pts, -len(nome), a))
    res.sort(key=lambda x: (x[0], x[1]), reverse=True)
    return [x[2] for x in res[:n]]


def calcular_prato(itens):
    """itens: [(id_taco, gramas)] → (linhas, totais). Valores TACO por 100 g."""
    por_id = {a["id"]: a for a in taco()["alimentos"]}
    linhas, tot = [], {"kcal": 0.0, "prot": 0.0, "carb": 0.0, "gord": 0.0, "fibra": 0.0, "sodio": 0.0}
    for aid, g in itens:
        a = por_id.get(int(aid))
        if not a:
            raise ValueError(f"id {aid} não existe na TACO (use `jarvis-coach alimento`)")
        f = float(g) / 100
        v = {k: a[k] * f for k in tot}
        for k in tot:
            tot[k] += v[k]
        linhas.append({"nome": a["nome"], "g": float(g), **{k: round(x, 1) for k, x in v.items()}})
    return linhas, {k: round(x, 1) for k, x in tot.items()}


def diario_add(pessoa, refeicao, descricao, kcal, prot=0, carb=0, gord=0, quando=None):
    import json
    arq = os.path.join(pasta(_slug(pessoa)), "coach-data", "diario-alimentar.jsonl")
    os.makedirs(os.path.dirname(arq), exist_ok=True)
    item = {"data": quando or time.strftime("%Y-%m-%d"), "hora": time.strftime("%H:%M"), "refeicao": refeicao,
            "descricao": str(descricao)[:300], "kcal": round(float(kcal)), "prot": round(float(prot)),
            "carb": round(float(carb)), "gord": round(float(gord))}
    with open(arq, "a", encoding="utf-8") as f:
        f.write(json.dumps(item, ensure_ascii=False) + "\n")
    return item


def diario(pessoa, dias=7):
    import datetime as dt
    import json
    arq = os.path.join(pasta(_slug(pessoa)), "coach-data", "diario-alimentar.jsonl")
    desde = (dt.date.today() - dt.timedelta(days=dias - 1)).isoformat()
    por_dia = {}
    try:
        with open(arq, encoding="utf-8") as f:
            for ln in f:
                try:
                    x = json.loads(ln)
                except ValueError:
                    continue
                if x.get("data", "") >= desde:
                    por_dia.setdefault(x["data"], []).append(x)
    except OSError:
        pass
    return por_dia


def diario_texto(pessoa, dias=7):
    por_dia = diario(pessoa, dias)
    if not por_dia:
        return ""
    out = ["# Diário alimentar (últimos dias)"]
    for d in sorted(por_dia, reverse=True):
        itens = por_dia[d]
        t = {k: sum(x.get(k, 0) for x in itens) for k in ("kcal", "prot", "carb", "gord")}
        out.append(f"\n## {d[8:10]}/{d[5:7]} · {t['kcal']} kcal · P {t['prot']} g · C {t['carb']} g · G {t['gord']} g")
        out += [f"- {x['hora']} {x['refeicao']}: {x['descricao']} ({x['kcal']} kcal)" for x in itens]
    return "\n".join(out)


# ------------------------------------------------------------------ 🔁 modo reserva (gateway do Claude fora)
PEDE_IMAGEM = re.compile(r"\b(imagem|imagens|foto|fotos|figura|como (se )?faz|execu[cç][aã]o|mostr)", re.I)


def modo_reserva(slug, texto, voz=False):
    """Quando o Claude não responde: o Coach responde por outra IA do painel (Gemini, DeepSeek, OpenRouter, ChatGPT…),
    com as mesmas regras e o perfil (sem nome e sem tratamento.md), e as fotos de exercício vêm da base aberta.
    Foto/vídeo enviado (postura, prato, aparelho) espera o Claude voltar: as outras IAs daqui não veem imagem."""
    if re.search(r"\[(FOTO|VÍDEO) ENVIAD", texto):
        return ""
    try:
        import ajudantes
    except Exception:  # noqa: BLE001
        return ""
    ctx = []
    base = os.path.join(pasta(slug), "coach-data")
    for nome in ("perfil.md", "programa.md", "nutricao.md", "exercicios.md"):
        try:
            with open(os.path.join(base, nome), encoding="utf-8") as f:
                t = re.sub(r"(?m)^- Nome:.*$", "- Nome: (omitido)", f.read())[:3000]
            ctx.append(f"### {nome}\n{t}")
        except OSError:
            pass
    try:
        with open(os.path.join(base, "treinos.md"), encoding="utf-8") as f:
            ctx.append("### treinos.md (final)\n" + f.read()[-2500:])
    except OSError:
        pass
    hist = "\n".join(f"{'Pessoa' if x['p'] == 'dono' else 'Coach'}: {x['x'][:500]}" for x in historico(slug, 8)[:-1])
    regras = PROMPT.split("IMAGENS DE EXERCÍCIO")[0].replace("{nome}", "a pessoa")
    pedido = (regras + "\n\nMODO RESERVA: você NÃO tem ferramentas nem acesso a arquivos agora (o sistema principal "
              "está fora do ar). Responda só com o que está abaixo; não diga que gravou nada. Se a pessoa pediu "
              "imagem/demonstração de exercício, explique a execução e escreva na ÚLTIMA linha exatamente: "
              "EXERCICIO_EN: <nome do exercício em inglês, ex.: barbell bench press>. Tratamento médico, dose ou "
              "remédio: diga que responde quando o sistema principal voltar.\n\nConversa recente:\n" + hist
              + "\n\nPedido agora: " + texto)
    r = ajudantes.perguntar(pedido, "\n\n".join(ctx), ia="auto", maximo=2500)
    if not r.get("ok"):
        print("coach: modo reserva sem IA:", str(r.get("texto"))[:200], flush=True)
        return ""
    resp = r["texto"].strip()
    m = re.search(r"(?m)^\s*EXERCICIO_EN:\s*(.+)$", resp)
    resp = re.sub(r"(?m)^\s*EXERCICIO_EN:.*$", "", resp).strip()
    if m or PEDE_IMAGEM.search(texto):
        try:
            achados = buscar(m.group(1) if m else texto, 3)
            if achados:
                for i, cam in enumerate(imagens(achados[0]["id"], os.path.join(pasta(slug), "imagens"))[:2]):
                    resp += f"\n[[IMAGEM: {cam} | {achados[0]['name']} — {'início' if i == 0 else 'fim'} do movimento]]"
        except Exception as x:  # noqa: BLE001
            print("coach: imagem no modo reserva:", x, flush=True)
    return resp + f"\n\n_(respondido pela reserva — {r.get('ia', 'outra IA')} — enquanto o Claude está fora)_"


def wger_imagens(termo, destino, n=2):
    """2ª fonte de imagens: wger.de (base aberta, imagens Creative Commons BY-SA; crédito na legenda).
    Busca pelo nome em inglês (API atual: exerciseinfo?name__search=); devolve [(caminho, legenda)]."""
    import json
    import urllib.parse
    d = json.loads(_baixar("https://wger.de/api/v2/exerciseinfo/?" + urllib.parse.urlencode(
        {"name__search": termo, "language__code": "en", "limit": 8}), 40))
    out = []
    os.makedirs(destino, exist_ok=True)
    for ex in d.get("results", []):
        imgs = sorted(ex.get("images") or [], key=lambda i: not i.get("is_main"))
        if not imgs:
            continue
        nome = next((t.get("name") for t in ex.get("translations") or [] if t.get("language") == 2), None) or termo
        for im in imgs[:n]:
            url = im.get("image") or ""
            if not url:
                continue
            url = url if url.startswith("http") else "https://wger.de" + url
            ext = os.path.splitext(urllib.parse.urlparse(url).path)[1] or ".png"
            arq = os.path.join(destino, f"wger-{ex.get('id')}-{im.get('id')}{ext}")
            if not os.path.isfile(arq):
                conteudo = _baixar(url, 40)
                with open(arq, "wb") as f:
                    f.write(conteudo)
            autor = im.get("license_author") or "wger.de"
            out.append((arq, f"{nome} — imagem: {autor} / wger.de (CC BY-SA)"))
        if out:
            break
    return out



# ------------------------------------------------------------------ 🎨 material visual (cardápio, quadro, 3 fases, vídeo)
def _fonte(tam, negrito=False):
    from PIL import ImageFont
    for n in (("DejaVuSans-Bold.ttf" if negrito else "DejaVuSans.ttf"),
              "/usr/share/fonts/truetype/dejavu/" + ("DejaVuSans-Bold.ttf" if negrito else "DejaVuSans.ttf")):
        try:
            return ImageFont.truetype(n, tam)
        except OSError:
            continue
    return ImageFont.load_default()


def _quebrar(draw, texto, fonte, largura):
    linhas, atual = [], ""
    for palavra in str(texto).split():
        teste = (atual + " " + palavra).strip()
        if draw.textlength(teste, font=fonte) <= largura or not atual:
            atual = teste
        else:
            linhas.append(atual)
            atual = palavra
    return linhas + ([atual] if atual else [])


def montar(imagens, saida, rotulos=None, titulo="", legenda=""):
    """Junta fotos lado a lado com rótulos (ex.: 1 Início · 2 Meio · 3 Fim). Devolve o caminho."""
    from PIL import Image, ImageDraw
    if not 2 <= len(imagens) <= 6:
        raise ValueError("use de 2 a 6 imagens")
    ims = [Image.open(c).convert("RGB") for c in imagens]
    alt = 560
    ims = [im.resize((max(1, int(im.width * alt / im.height)), alt)) for im in ims]
    gap, marg = 16, 28
    topo = 90 if titulo else marg
    rodape = 74 + (46 if legenda else 0)
    larg = sum(im.width for im in ims) + gap * (len(ims) - 1) + 2 * marg
    tela = Image.new("RGB", (larg, topo + alt + rodape), "white")
    d = ImageDraw.Draw(tela)
    if titulo:
        f = _fonte(40, True)
        d.text(((larg - d.textlength(titulo, font=f)) / 2, 26), titulo, fill="#1b2a3a", font=f)
    x = marg
    rotulos = list(rotulos or [])
    cores = ["#2e7d32", "#ef6c00", "#c62828", "#1565c0", "#6a1b9a", "#00838f"]
    for i, im in enumerate(ims):
        tela.paste(im, (x, topo))
        rot = rotulos[i] if i < len(rotulos) else f"{i + 1}"
        f = _fonte(30, True)
        w = d.textlength(rot, font=f)
        d.rounded_rectangle((x + (im.width - w) / 2 - 18, topo + alt + 14, x + (im.width + w) / 2 + 18, topo + alt + 62),
                            radius=22, fill=cores[i % len(cores)])
        d.text((x + (im.width - w) / 2, topo + alt + 20), rot, fill="white", font=f)
        if i < len(ims) - 1:
            fa = _fonte(34, True)
            d.text((x + im.width + gap / 2 - 10, topo + alt / 2 - 20), "›", fill="#90a4ae", font=fa)
        x += im.width + gap
    if legenda:
        f = _fonte(24)
        d.text(((larg - d.textlength(legenda, font=f)) / 2, topo + alt + 80), legenda, fill="#37474f", font=f)
    os.makedirs(os.path.dirname(os.path.abspath(saida)) or ".", exist_ok=True)
    tela.save(saida, quality=92)
    return saida


def tabela(saida, titulo, colunas, linhas, subtitulo=""):
    """Quadro para marcar (cardápio da semana, checklist de treinos/refeições). Célula vazia ou "[ ]" = caixinha.
    colunas: ["Refeição", "Seg", …]; linhas: [["Café", "", …], …]. Devolve o caminho."""
    from PIL import Image, ImageDraw
    colunas = [str(c) for c in colunas][:10]
    if not colunas or not linhas:
        raise ValueError("informe colunas e linhas")
    tmp = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    fc, fh = _fonte(24), _fonte(24, True)
    n = len(colunas)
    larg_total = 1500 if n > 4 else 1100
    w0 = 360 if n > 2 else 520
    wc = [w0] + [max(110, (larg_total - w0) // max(1, n - 1))] * (n - 1)
    if n > 1 and all(not str(x).strip() or str(x).strip() == "[ ]" for lin in linhas for x in list(lin)[1:]):
        pass
    else:  # colunas com texto (ex.: cardápio por refeição): divide igual
        wc = [max(220, larg_total // n)] * n
    linhas_q = []
    for lin in linhas[:40]:
        lin = list(lin) + [""] * (n - len(lin))
        partes = [_quebrar(tmp, str(x).strip(), fc, wc[i] - 24) if str(x).strip() not in ("", "[ ]") else None
                  for i, x in enumerate(lin[:n])]
        h = max(70, max((len(p) * 32 + 30) for p in partes if p) if any(partes) else 70)
        linhas_q.append((partes, h))
    marg, topo = 40, 130 + (40 if subtitulo else 0)
    larg = sum(wc) + 2 * marg
    alt = topo + 66 + sum(h for _, h in linhas_q) + 70
    tela = Image.new("RGB", (larg, alt), "white")
    d = ImageDraw.Draw(tela)
    ft = _fonte(44, True)
    d.text((marg, 38), titulo, fill="#1b2a3a", font=ft)
    if subtitulo:
        d.text((marg, 98), subtitulo, fill="#546e7a", font=_fonte(24))
    x = marg
    d.rectangle((marg, topo, larg - marg, topo + 66), fill="#1e88e5")
    for i, c in enumerate(colunas):
        d.text((x + 14, topo + 18), c, fill="white", font=fh)
        x += wc[i]
    y = topo + 66
    for k, (partes, h) in enumerate(linhas_q):
        if k % 2:
            d.rectangle((marg, y, larg - marg, y + h), fill="#f1f6fb")
        x = marg
        for i, p in enumerate(partes):
            if p is None:
                s = 34
                d.rounded_rectangle((x + (wc[i] - s) / 2, y + (h - s) / 2, x + (wc[i] + s) / 2, y + (h + s) / 2),
                                    radius=6, outline="#78909c", width=3)
            else:
                for j, t in enumerate(p):
                    d.text((x + 14, y + 15 + j * 32), t, fill="#263238", font=fh if i == 0 else fc)
            x += wc[i]
        d.line((marg, y + h, larg - marg, y + h), fill="#cfd8dc", width=2)
        y += h
    x = marg
    for w in wc[:-1]:
        x += w
        d.line((x, topo + 66, x, y), fill="#e0e6ea", width=2)
    d.text((marg, y + 22), "Marque ✓ quando fizer · Coach do Jarvis", fill="#90a4ae", font=_fonte(20))
    os.makedirs(os.path.dirname(os.path.abspath(saida)) or ".", exist_ok=True)
    tela.save(saida)
    return saida


def slides(imagens, saida, segundos=4.0, formato="retrato"):
    """Vídeo grátis (sem IA) com as imagens em sequência e um leve zoom, bom para mandar no WhatsApp."""
    import subprocess
    if not imagens:
        raise ValueError("informe as imagens")
    w, h = {"vertical": (1080, 1920), "horizontal": (1920, 1080), "quadrado": (1080, 1080)}.get(formato, (1080, 1350))
    fps, quadros = 25, max(1, int(float(segundos) * 25))
    args, filtros = ["ffmpeg", "-y", "-loglevel", "error"], []
    for i, c in enumerate(imagens[:20]):
        args += ["-i", c]  # 1 quadro de entrada: o zoompan gera os `quadros` de cada imagem
        filtros.append(f"[{i}:v]scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:white,"
                       f"zoompan=z='min(zoom+0.0008,1.06)':d={quadros}:s={w}x{h}:fps={fps},setsar=1[v{i}]")
    n = len(imagens[:20])
    filtros.append("".join(f"[v{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=0,format=yuv420p[out]")
    os.makedirs(os.path.dirname(os.path.abspath(saida)) or ".", exist_ok=True)
    r = subprocess.run(args + ["-filter_complex", ";".join(filtros), "-map", "[out]", "-c:v", "libx264", "-preset", "veryfast",
                               "-crf", "28", "-movflags", "+faststart", saida], capture_output=True, text=True, timeout=600)
    if r.returncode or not os.path.isfile(saida):
        raise RuntimeError("não consegui montar o vídeo: " + (r.stderr or "")[-300:])
    return saida


def video_ia(prompt, saida, quadro=None, segundos=None):
    """Clipe com IA (segue a ordem de 🧰 Ferramentas › vídeo; é cobrado por segundo)."""
    import clipes
    return clipes.gerar(prompt, saida, "vertical", quadro=quadro, segundos=segundos)


# ------------------------------------------------------------------ 📸 avaliação corporal
def composicao(sexo, altura, cintura, pescoco, quadril=None, peso=None):
    """% de gordura pelo método da Marinha dos EUA (fita métrica) + relação cintura/altura (gordura abdominal)."""
    import math
    sexo = str(sexo).lower()[:1]
    if sexo not in ("m", "f"):
        raise ValueError("sexo: m ou f")
    altura, cintura, pescoco = float(altura), float(cintura), float(pescoco)
    if sexo == "m":
        if cintura <= pescoco:
            raise ValueError("a cintura precisa ser maior que o pescoço (meça na altura do umbigo)")
        gord = 495 / (1.0324 - 0.19077 * math.log10(cintura - pescoco) + 0.15456 * math.log10(altura)) - 450
    else:
        if not quadril:
            raise ValueError("para mulheres o método precisa do quadril (--quadril)")
        gord = 495 / (1.29579 - 0.35004 * math.log10(cintura + float(quadril) - pescoco) + 0.22100 * math.log10(altura)) - 450
    rca = cintura / altura
    faixa = ("abaixo de 0,5: risco baixo" if rca < 0.5 else "0,5 a 0,6: risco aumentado (gordura abdominal)"
             if rca < 0.6 else "acima de 0,6: risco alto (gordura abdominal/visceral provavelmente elevada)")
    out = {"gordura_pct": round(gord, 1), "margem": "±3 a 4 pontos (método de fita)", "cintura_altura": round(rca, 2),
           "cintura_altura_faixa": faixa}
    if peso:
        massa_g = float(peso) * gord / 100
        out.update({"massa_gorda_kg": round(massa_g, 1), "massa_magra_kg": round(float(peso) - massa_g, 1)})
    return out


def avaliacao_guardar(pessoa, fotos, data=None):
    """Guarda as fotos da avaliação em avaliacoes/AAAA-MM-DD/ (fora de midia/: não aparecem para outra pessoa no
    painel). fotos: {"frente": caminho, "costas": …, "lado": …}. Devolve (novos caminhos, datas anteriores)."""
    slug = _slug(pessoa)
    base = os.path.realpath(pasta(slug))
    data = data or time.strftime("%Y-%m-%d")
    destino = os.path.join(base, "avaliacoes", data)
    os.makedirs(destino, exist_ok=True)
    novos = {}
    for lado, cam in fotos.items():
        real = os.path.realpath(os.path.join(base, cam))
        if not real.startswith(base + os.sep) or not os.path.isfile(real):
            raise ValueError(f"foto não encontrada na pasta da pessoa: {cam}")
        dst = os.path.join(destino, re.sub(r"[^a-z0-9-]", "", lado.lower())[:12] + os.path.splitext(real)[1].lower())
        if real != dst:
            os.replace(real, dst)
        novos[lado] = os.path.relpath(dst, base)
    anteriores = sorted(n for n in os.listdir(os.path.join(base, "avaliacoes")) if n != data)
    return novos, anteriores
