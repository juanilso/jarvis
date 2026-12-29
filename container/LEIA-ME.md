# Contêiner de desenvolvimento do Jarvis (Windows + Docker Desktop)

O Claude trabalha com liberdade total **dentro do contêiner**. O PC só compartilha a pasta `projetos/`,
então senhas, navegador e arquivos pessoais ficam fora do alcance dele. As outras IAs e o seu editor
trabalham nos mesmos arquivos pela pasta `projetos/` no Windows.

```
C:\dev\
 ├─ jarvis\       ← este repositório (git clone)
 └─ projetos\     ← seus projetos (compartilhado com o contêiner em /workspace)
```

## Instalação (uma vez)
1. Instale o **Docker Desktop** (usa WSL2) e o **Git for Windows**. Reinicie se for pedido.
2. No PowerShell:
   ```powershell
   mkdir C:\dev\projetos
   cd C:\dev
   git clone https://github.com/juanilso/jarvis.git
   cd jarvis\container
   docker compose up -d --build
   docker compose exec dev bash
   ```
   O repositório é privado, então o `git clone` pede login: use o navegador quando aparecer a janela do GitHub.
3. Dentro do contêiner, rode `primeiro-uso`: ele configura o Git, faz o login no Claude, instala o Jarvis e as permissões.

## Dia a dia
```powershell
cd C:\dev\jarvis\container
docker compose up -d          # liga (já liga sozinho com o Docker Desktop)
docker compose exec dev bash  # entra
```
Dentro do contêiner:
- `cd /workspace/meu-projeto && jarvis-auto`: Claude totalmente autônomo
- `/jarvis <ideia>`: começa ou continua o projeto
- Servidor PHP: `php -S 0.0.0.0:8080 -t public` → abra http://localhost:8080 no Windows
- MariaDB: host `mariadb` (de dentro) ou `localhost:3307` (do Windows); usuário, senha e banco são `dev`
- SQL Server (quando precisar): `docker compose --profile sqlserver up -d` → host `sqlserver`, usuário `sa`, senha `Dev@Local123`

## Desempenho em máquina modesta
- Limites já definidos: 4 GB para o dev, 1 GB para o MariaDB e 2 GB para o SQL Server (que só sobe quando você pedir).
- Docker Desktop → Settings → Resources: limite o WSL a uns 6 GB se o PC tiver 8 GB.
- Pasta no disco do Windows é mais lenta. Se incomodar, mova `projetos` para dentro do WSL
  (`\\wsl$\Ubuntu\home\...`): continua acessível pelo Explorer e pelas outras IAs.

## Segurança
- Nunca coloque credenciais de produção, cPanel ou FTP dentro de `projetos/`.
- As senhas acima são só para o ambiente local; não use em produção.
- `git push` continua bloqueado para o Claude: você revisa e envia.

## Telegram (controle pelo celular, funciona com API key ou gateway)
1. No Telegram, fale com @BotFather → /newbot → copie o token.
2. No `.env.claude` da VPS: `TELEGRAM_BOT_TOKEN=...` (deixe `TELEGRAM_CHAT_ID` vazio por enquanto).
3. `docker compose build && docker compose --profile telegram up -d`
4. Mande "oi" para o bot: ele responde com o seu chat ID. Coloque em `TELEGRAM_CHAT_ID=` e rode
   `docker compose --profile telegram up -d` de novo.
5. No bot: `/projetos` → `/projeto nome` → depois é só escrever as demandas.
Imagens e arquivos: mande foto (ou álbum) ou documento com a pergunta na legenda; ficam em /workspace/.jarvis-anexos.
Áudio: mande mensagem de voz (transcrição local). `/audio auto|sempre|nunca` controla a resposta falada.
`/agentes on|off` liga/desliga os avisos de cada agente trabalhando.
Logs: `docker logs -f jarvis-telegram`. Só os chat IDs autorizados conseguem usar o bot.

## Acesso web (VS Code no navegador)
1. No `.env.claude`: `PASSWORD=<senha forte>`.
2. `docker compose build && docker compose --profile web up -d`
3. Acesso privado com Tailscale (na VPS, como root):
   `curl -fsSL https://tailscale.com/install.sh | sh` → `tailscale up` (abra o link e entre com sua conta)
   → `tailscale serve --bg 8443` (mostra o endereço https://...ts.net)
4. Instale o app Tailscale no PC/celular com a mesma conta e abra o endereço. Terminal: menu ☰ → Terminal → New Terminal → `jarvis-auto`.
Sem Tailscale: `ssh -L 8443:localhost:8443 root@IP` e abra http://localhost:8443.

## Página web do Jarvis (microfone e respostas faladas)
Sobe junto com o acesso web: `docker compose --profile web up -d` (usa a mesma `PASSWORD`).
Publique no Tailscale numa segunda porta: `tailscale serve --bg --https=8090 http://localhost:8090`
→ abra `https://<sua-vps>.ts.net:8090`. Microfone: clique para gravar e clique de novo para enviar.
Sem Tailscale: `ssh -L 8090:localhost:8090 root@IP` → http://localhost:8090.

## Projetos e GitHub no painel (botão 📁)
- Novo projeto, upload de arquivos/.zip, clonar repositórios, status, criar repositório, salvar e enviar (commit + push) e atualizar (pull).
- Requer `GH_TOKEN` no `.env.claude` (token do GitHub). Se aparecer erro de permissão ao criar pastas:
  `docker compose exec -u root dev chown -R dev:dev /workspace`

## Base de conhecimento, pesquisa e prévia de sites
- 🧠 no painel (ou /ideia, /lembrar, /pesquisar, /sincronizar no chat e no Telegram). Por voz no Telegram: "ideia: …".
- As notas ficam em /workspace/.jarvis-conhecimento e no repositório privado `jarvis-conhecimento` do seu GitHub
  (criado automaticamente com o GH_TOKEN). Abra a pasta como "vault" no Obsidian para navegar pelas notas.
- Busca: o Claude usa WebSearch; sem ele, `jarvis-busca` (Brave com BRAVE_API_KEY, ou DuckDuckGo sem chave).
- 👁 Prévia: o site do projeto atual na porta 8081 (sempre ligada desde a 1.18). Publique uma vez: `sudo ./previa-configurar.sh`.
- Depois de atualizar, renove o plugin no contêiner dev:
  `claude plugin marketplace update jarvis-marketplace && claude plugin uninstall jarvis@jarvis-marketplace && claude plugin install jarvis@jarvis-marketplace`

## Design, Canva, navegador e biblioteca de skills
- `jarvis-extras` (no contêiner dev): instala frontend-design e canva do marketplace oficial e atualiza o Jarvis.
- `/jarvis:redesenhar <url> [o que mudar]`: analisa o site e cria 3 variantes em `redesign/` (veja pelo 👁 Prévia).
- `/jarvis:skill <link>`: verifica uma skill/plugin/MCP com a skill-scanner (Sentry) antes de instalar.
- Biblioteca de itens aprovados: `biblioteca/BIBLIOTECA.md`.
- Canva: dentro do Claude, `/mcp` → canva → Authenticate (ver instruções no final do `jarvis-extras`).

## Voltar a uma versão anterior do Jarvis (se algo der errado)
A branch `versao-1.3.0` guarda o Jarvis antes das adaptações do gstack. Para voltar, dentro do contêiner dev:
`claude plugin marketplace remove jarvis-marketplace && claude plugin marketplace add juanilso/jarvis#versao-1.3.0 && claude plugin install jarvis@jarvis-marketplace`
Antes de publicar mudanças, rode `python3 scripts/validar.py` (verifica os arquivos do Jarvis).

## Jarvis 1.5: histórico por projeto, atividade ao vivo, agentes ativos, mapa e guia
- Cada projeto tem o seu histórico no painel (salvo em ~/.claude/historico-web/). Trocar de projeto troca a conversa.
- Ao lado do holograma: cronômetro e os últimos passos (que arquivo está sendo lido, que agente trabalha).
  No Telegram, uma única mensagem de progresso é atualizada a cada poucos segundos.
- Modo ativo: no painel, no Telegram e no terminal, toda demanda passa pelo time (explorador, executor da área,
  testador, revisor; arquiteto em decisões; designer em telas; documentador no fim do ciclo).
- 🗺 Mapa do sistema (Floorplan) com /jarvis:mapa · ❔ Guia de uso no painel ou /guia.
- unslop (tirar a cara de IA de telas) e Floorplan são instalados pelo `jarvis-extras`.
- Restauração: branches `versao-1.3.0` e `versao-1.4.0` no GitHub.

## Jarvis 2.65.1 — 🩹 a tela 🧠 Cérebro do atendimento aparecia vazia

- A tela do Cérebro do atendimento e o cérebro do Jarvis usavam o mesmo endereço interno, e o do Jarvis respondia no lugar. Por isso as abas 📱 Aplicativos, 🔎 Revisão,
  📏 Diretrizes, 🏆 Modelos e ⚙️ Ajustes vinham vazias, e salvar o modelo do Jarvis no painel também falhava. Cada um tem agora o seu endereço. Nada foi perdido.

## Jarvis 2.65.0 — 📱 só Android, e app que não funciona vai direto para o Xcloud

**1. iPhone**
- O aplicativo é só para Android. Se a IA escrever que tem para iPhone, iPad ou App Store, o programa troca a frase pela verdade antes de enviar (vale para a Juliana,
  o Paulo, os recados e o que o sistema manda). O mesmo para “baixe na loja da Samsung/LG/Roku”.
- Quem pergunta do iPhone recebe uma resposta pronta: só Android (celular, tablet, TV com Android ou TV Box) e o convite para usar em um desses.

**2. App que não funciona para o cliente**
- Não importa qual é o app (mesmo os que voltaram): a Juliana não tenta mais consertar nem cria outro login. Manda baixar o Xcloud, pede o login que aparece nele e o sistema
  passa os dias, sem cobrar. Vale também quando ele só escreve o nome de um app que não funciona (“renova meu Xciptv”), sem print.
- Insistiu no app antigo: ela explica com gentileza até 2 vezes; depois o Paulo é avisado.
- Acesso vencido e app que não abre: manda o link para pagar e já pede para baixar o Xcloud.
- Quem já usa o Xcloud e ele não abre: continua o caminho de antes (login novo com o mesmo tempo e, se não resolver, o Paulo).
- Para voltar ao jeito de antes (tentar um login novo no mesmo app primeiro): 📱 WhatsApp → Recursos → 🛟 App que não abre.

**3. Depois de renovar**
- Toda confirmação de renovação leva a orientação: “se o aplicativo que você usa não abrir, não precisa insistir nele: baixe o Xcloud…”. Quem já está no Xcloud não recebe.

**4. Login que não existe**
- A resposta agora é: se foi só um número trocado, manda o certo; se não, baixa o Xcloud e manda o login que aparece nele. Com o comprovante em conferência, também avisa.

## Jarvis 2.64.0 — 🖼 reconhece o app também pela tela, com os prints que você manda

**O que muda:** quando o cliente manda um print sem o nome e sem a logo do app, o sistema agora compara a tela com os prints que você cadastrou de cada app.
Antes, só o Xcloud era reconhecido pela tela.

- **Onde mandar:** 📱 WhatsApp → 🧠 Cérebro → 📱 Aplicativos → no app, **🖼 Mandar prints**. Bastam 3 ou 4 por app: tela da conta (com o login), início,
  lista de canais e tela de entrar ou de erro. Use um login seu, não de cliente. O cérebro estuda os 6 últimos e compara com os 4 últimos.
- **Ordem do que vale:** nome escrito na imagem → logo → tela. Em dúvida, continua como antes: renova normalmente.
- **App em manutenção (Xciptv Play):** para recusar só pela tela, a comparação é feita duas vezes, em ordem trocada, e as duas precisam dar o mesmo app. Precisa
  haver prints de pelo menos mais um app (para ter com o que comparar). Se o login do cliente já apareceu num app que funciona, a tela sozinha não recusa.
  Cada vez que isso acontecer, fica anotado no histórico do Cérebro com o final do número do cliente.
- **O guia que a IA lê** agora divide o espaço entre todos os apps (antes, com 13, os últimos podiam ficar de fora).
- **Na tela:** cada print tem um ✕ para tirar o que foi mandado por engano; aparece se o app “já reconhece pela tela” e um aviso quando um print parece ser de outro app.
- Vários prints mandados juntos são estudados uma vez só, depois do último. Se o estudo falhar, o que já foi aprendido continua valendo.

## Jarvis 2.63.0 — 📲 vários apps voltam a ser renovados, 🛟 login novo quando o app ativado não abre

**📲 Apps que funcionam** — a lista fica em 📱 WhatsApp → 🧠 Cérebro → 📱 Aplicativos e entra sozinha ao atualizar:

- ✅ Renova normalmente: Playsim, FutPlay, Futebol Hoje, FunPlay Canais, SuperPlay, Canais Do Brasil TV, TabelaPlay, TV Express, TV ao vivo, MegaTV, Assist Plus TV.
- ⭐ Oficial (o que se indica a cliente novo): Xcloud. 🔧 Em manutenção: Xciptv Play. App fora da lista continua sem ser ativado.
- App que estava como “aceito” no cadastro e não está nessa lista passou para “em manutenção” (o que você mudar depois vale mais).
- Entrou em manutenção ou voltou? Mude na tela, ou escreva para o Paulo: “o Playsim entrou em manutenção”, “FutPlay e MegaTV voltaram”.
- A tela mostra também os apps de fora da lista que os clientes mandaram, com o botão ✅ Aceitar.

**Como reconhece o app** — 1) o nome escrito no print; 2) sem nome, compara com as logos que você mandou (o servidor baixa e monta uma cartela); 3) não deu para saber → renova normalmente. Nomes que também são menu de qualquer app (“TV ao vivo”, “Futebol Hoje”, “Canais do Brasil”) só valem como título ou logo.

Pagamento que ficou guardado porque o app estava em manutenção: quando o app volta para a lista, a revisão automática renova sozinha.

**🛟 App ativado e o cliente não consegue usar**

1. Não abre, não entra, dá erro, só carrega → **login novo**, já ativado com os mesmos dias e as mesmas telas. Usuário e senha vão uma vez, para o próprio cliente (pediu de novo, manda de novo).
2. Continuou sem abrir, ou o app não tem onde digitar → **Xcloud**: ele baixa, manda o login de lá e os dias passam, sem cobrar.
3. Já estava no Xcloud → o atendimento ajuda passo a passo e o Paulo é avisado.

- Só com o acesso **em dia** (vencido é renovação). Um login novo por cliente a cada 30 dias.
- Acabou de renovar (15 min): primeiro pede para fechar e abrir. Travando, lento ou um canal só: primeiro o básico.
- 🚨 Aviso do momento ligado, ou mais de 15 pedidos em 30 min (100 no dia): não cria login (é o servidor) e te avisa.
- O painel não criou o login → vai direto para o Xcloud e você recebe o motivo.
- O login antigo continua ativo no painel (a API não desativa): a troca aparece no resumo. Se o pagamento seguinte vier com o login antigo, vai para o novo.
- A IA não pode inventar login nem senha: o revisor barra.

**Corrigido no caminho (apareceu nas simulações)**

- Mensagem pronta variada duas vezes podia perder a primeira frase (“Baixe o Xcloud” sumia e ficava só “O logo é…”).
- Comprovante “em conferência” e o aviso do banco renovou: o cliente continuava ouvindo que estava em conferência.
- Aviso do banco sem login, com o cliente já tendo mandado o login na conversa: agora usa esse login (só quando é um só).
- “Meu app é o Canais do Brasil **TV**” era entendido como aparelho, e o cliente era mandado baixar outro app.

O laboratório, a Prova final e a bateria ganharam 4 situações e metade dos clientes simulados usa um dos apps da lista. Frases em 📱 WhatsApp → Configurar atendimento → mensagens (🛟).

## Jarvis 2.62.0 — 📲 só o app oficial é ativado, 🔞 conteúdo adulto liberado pela Juliana

**📲 App oficial** — antes o programa só barrava os apps de uma lista (UniTV…); qualquer outro passava e era ativado. Agora é o contrário: só o oficial (📱 WhatsApp → 💬 Conversas → informações oficiais) é ativado por print.

- A leitura de cada print de app responde “é o oficial, é outro ou não dá para saber”. Ela conhece as telas do Xcloud TV (início azul, “Autenticando…”, lista de canais, conta com o cartão roxo, página da loja). O que está **escrito** na imagem vale mais que a impressão da IA.
- **Outro app** → nada é ativado. O cliente recebe: está em manutenção, baixe o oficial e mande o login de lá. Se já pagou, o pagamento fica guardado e ativa no login novo, sem outro comprovante. Se o pagamento já tinha renovado o login do app errado, os dias passam para o novo.
- O aviso de pagamento do Telegram também respeita: login que só apareceu em print de outro app não é ativado.
- **Não dá para saber** (login só digitado, foto cortada) → segue como antes, mas a confirmação avisa qual é o app que funciona e que os dias passam para ele.
- Cliente já renovado dizendo que “continua sem abrir” em outro app: em vez de “é só usar normalmente”, é orientado a trocar.
- “Mas é o Xcloud!” → vale a palavra do cliente. Mandou o print errado 3 vezes → o Paulo é avisado. Renovação que **você** manda (`/pagamentos login …`) sempre é feita.
- Limite: se o **seu** sistema já marca o aviso como “Renovado”, o Jarvis não tem como impedir; ele orienta a troca.

**🔞 Conteúdo adulto** — a Juliana libera e tira pela API do painel (`add_adult` / `remove_adult`, com o endereço e o token que já estão lá). Não precisa mais do ID dos pacotes nem do banco.

- Pediu → confirma **uma vez** que é o titular e tem 18 anos ou mais → liberado na hora, só no login dele. Outro login: só com print mostrando que também é dele.
- Disse que é menor: não libera, nem se depois disser “sim”. Tirar o conteúdo não pede confirmação.
- “Bouquets adicionados.” → liberado (feche e abra o app). “Nada a alterar” → já estava. “Cliente não encontrado” → pede o login certo. Qualquer outra resposta → **não** diz que liberou: “vou verificar” e o caso vai para você.
- Token e senha nunca aparecem na conversa, no registro nem nos avisos. Tudo fica em 🗄 Alterações no banco, com ⟲ Desfazer. Para desligar: 📡 Xtream UI → 🔞 Conteúdo adulto.

Todas as frases estão em 📱 WhatsApp → Configurar atendimento → mensagens (📲 e 🔞). O laboratório, a Prova final e a bateria ganharam 5 situações: print de outro app (pago e sem pagar), pedir adulto, menor pedindo, tirar.

## Jarvis 2.61.1 — 🩺 VPS que trava, cai e nem o SSH responde

A mudança de servidor levava os dados, mas não o **swap** (memória reserva no disco), que é ajuste da máquina. Sem ele, quando a memória enche, a VPS inteira congela. E, ao ligar de novo, o Docker subia tudo de uma vez e ela travava outra vez.

**Travou agora?** No console do site da hospedagem, logo depois de ligar a VPS: `systemctl disable --now docker docker.socket` (só desliga o Jarvis; nada é apagado). O SSH volta. Depois, por SSH:

```
cd ~/jarvis/container && git pull && ./aliviar-vps.sh
```

- Mostra memória, swap, disco, carga e o que derrubou a máquina (`./aliviar-vps.sh ver` só mostra).
- Cria o swap, liga um freio de emergência (`earlyoom`: encerra o processo mais pesado antes de a máquina congelar, protegendo SSH, Docker, Tailscale e o banco) e ajusta os limites de cada serviço ao tamanho da VPS (`JARVIS_MEM_*` no `.env`; um limite menor que você já tinha posto continua valendo).
- Liga o Jarvis uma parte por vez, o essencial primeiro. O que não couber fica desligado, com aviso.
- `mudar-servidor.sh` agora faz isso sozinho antes de montar, liga uma parte por vez e avisa se a VPS nova tem menos memória que a antiga.

## Jarvis 2.61.0 — 💰 tabela nova de planos, 🚫 nome fora do atendimento, renovação sem depender de ninguém

**💰 Tabela de planos (em dias)** — vale para renovar e para informar o preço. Fica em 📱 WhatsApp → Configurar atendimento → *Tabela de planos*.

| Valor | Acesso |
|---|---|
| R$ 25,00 | 30 dias |
| R$ 45,00 | 60 dias |
| R$ 60,00 | 90 dias |
| R$ 100,00 | 120 dias |
| R$ 105,00 | 180 dias |
| R$ 180,00 | 365 dias |

- Entra sozinha ao atualizar, no lugar da que estava guardada (o `PAINEL_PLANOS` do `.env` deixou de valer). Mudou no painel → vale a do painel.
- A Juliana e o Paulo recebem a tabela como regra acima da base de respostas. O revisor barra preço ou prazo que não existe e cobra a resposta quando o cliente pergunta quanto custa.
- Valor fora da tabela: maior plano que cabe no que foi pago, com aviso para você. Abaixo de R$ 25,00: não renova e te chama.

**🚫 Nomes que a equipe não cita mais** — padrão: Juanilson, Janilson (mesma tela; vazio = desligado).

- O nome sai do que a IA lê (base, procedimentos, falas antigas nossas) e nada vai para o cliente com ele: texto, legenda ou voz. “Da equipe do …” vira “da nossa equipe”; “o … já ativa” vira “o responsável já ativa”.
- Cliente pergunta por essa pessoa → mensagem pronta “Cliente pergunta por quem não atende mais”. Só chamou pelo nome → a resposta segue o assunto.
- Links, e-mails, logins e chaves PIX com o nome não são alterados (trocar ali estragaria o dado).

**🤖 Renovação sem depender de ninguém** (login + pagamento confirmado no Telegram)

- Robô ⏸ pausado e o cliente manda o login que faltava: agora ativa e confirma para ele (antes só te avisava).
- Status do aviso que não dá para entender: 10 minutos depois, se o painel não mostra os dias, renova (ou pede o login). Se o próprio Status fala em pagamento não concluído, não renova.
- Pagou adiantado e o aviso chegou atrasado: renova quando há prova de que o vencimento é o mesmo de antes do pagamento.
- Continua chamando você: pedido de estorno, valor abaixo do menor plano, painel fora do ar depois de 4 tentativas e quando renovar poderia dar dias em dobro.

**Laboratório**: 4 situações novas (6 meses, 1 ano, pergunta de preço, pergunta por quem não atende mais) na 🚦 Prova final e na bateria.

## Jarvis 2.60.1 — mudança de VPS: erro ao pausar o robô

O `restaurar` parava no fim com `PermissionError … estado.json.tmp`, depois de os dados já terem chegado e sido conferidos. O comando supunha que o usuário interno era o 1000; na imagem oficial do Ubuntu 24.04 ele é o 1001. Agora cada arquivo volta com o dono que tinha, seja qual for o número. No fim, a tela também avisa se sobraram pastas `-antes-` de uma tentativa anterior.

## Jarvis 2.60.0 — 🚚 mudar de VPS sem perder memória

`./mudar-servidor.sh` leva o Jarvis inteiro para outra VPS: conversas, memória dos clientes e dos agentes, pagamentos anotados, chaves (`.env*`), cofre, n8n, projetos, sessões do WhatsApp e do leitor de pagamentos, e o próprio código.

**Preparar a VPS nova** (Ubuntu 24.04, mesmo tamanho ou maior), como root:

```
curl -fsSL https://get.docker.com | sh
curl -fsSL https://tailscale.com/install.sh | sh && tailscale up      # a MESMA conta do Tailscale
```

**Na VPS antiga**

```
cd ~/jarvis/container && git pull
./mudar-servidor.sh conferir                 # só olha: o que vai, tamanho e o que não vai
./mudar-servidor.sh copiar root@IP-DA-NOVA   # 1 = ensaio (religa aqui) · 2 = mudança de verdade
```

**Na VPS nova**

```
cd ~/jarvis-mudanca-… && ./mudar-servidor.sh restaurar    # monta e confere, sem ligar nada
cd ~/jarvis/container && ./mudar-servidor.sh ligar        # liga com o robô ⏸ pausado
./mudar-servidor.sh whatsapp                              # números um por um e, no fim, o leitor de pagamentos
```

- **Nada se perde sem aviso**: a cópia é feita com tudo parado, cada parte tem uma soma de verificação e, na chegada, a tela compara antiga → nova (conversas, memórias, pagamentos, projetos). Se um número não bater, manda não ligar.
- **Nunca as duas ligadas**: responderiam e renovariam em dobro, e o Telegram derruba a sessão do leitor. A antiga fica travada depois da mudança (`docker compose up` lá não funciona) e a nova só liga com um pacote feito com a antiga já parada.
- **Deu errado?** Se a cópia falhar no meio (conexão, disco, Ctrl-C), a antiga religa sozinha. Depois da mudança: `./mudar-servidor.sh voltar` na antiga, com a nova desligada.
- **Terminal caiu?** A cópia continua. `./mudar-servidor.sh acompanhar` mostra o andamento.
- **Mesmo endereço do painel**: a antiga solta o nome no Tailscale e a nova assume, então os atalhos continuam valendo.
- **Pacote protegido** por uma senha que você cria na hora e que não fica gravada.
- **Pagamentos durante a mudança**: ao ligar, o leitor busca os avisos das últimas 24 horas. Termine dentro desse prazo.
- **Não vai junto**: sites e programas da VPS que não são do Jarvis (o `conferir` lista os que estão em contêiner), o login do GitHub e o agendador (cron) que não seja do Jarvis.
- **IP novo**: sistemas que só aceitam IP liberado (painel de assinaturas, servidores cadastrados) precisam liberar o da nova. O `ligar` testa e diz quais não abriram.

## Jarvis 2.59.0 — 🔎 revisor, 🧭 próximo passo sem IA e 🚦 prova final

Rodada do laboratório 133159 (7/14). Em vez de corrigir só a lista, o atendimento passou por uma bateria nova: centenas de conversas variadas (28 situações, 9 jeitos de escrever, erros de digitação, mensagens picadas, comprovante antes ou depois do login) com a IA **errando de propósito**. Mesmas 280 conversas: a 2.58.0 falhou em 99; esta, em nenhuma. Em 1.120 conversas novas, 3 falhas, nenhuma de pagamento.

**Como o atendimento responde agora**

- **🔎 Revisor**: toda resposta da IA é conferida com os fatos antes de sair (data que não existe, “venceu” com o acesso em dia, login ou comprovante que ele já mandou, texto interno, CPF/senha/idade, app que ele já usa, conversa fiada com o cliente esperando). Depois, uma IA rápida relê e só aponta erro. Achou → a IA escreve de novo. Liga e desliga em 📱 → Recursos.
- **🧭 Próximo passo do sistema**: errou duas vezes, ou a IA caiu → sai o próximo passo que o sistema já sabe (falta o login, falta quem pagou, está em conferência, passo técnico seguinte…), em vez de “tive uma instabilidade”.

**Defeitos do programa que a bateria achou**

- **Pagamento de outra pessoa**: o valor (R$ 25 de quase todos) ou dois nomes parecidos bastavam para ligar um cliente ao PIX de outro. Agora precisa ser o mesmo PIX: nome, valor e hora.
- **Validade velha por até 2 minutos** depois de renovar ou passar os dias: a IA dizia “seu login está vencido” para um acesso recém-ativado.
- **“n preciso de reembolso, só cancelar”** virava pedido de estorno; perguntar da devolução prendia o cancelamento. E “cancelamento anotado” agora diz “a sua assinatura está *cancelada*”.
- **Recebedor com “TV” no nome** fazia o sistema achar que o cliente usava TV e mandar baixar o app no meio do pagamento.
- **Valor e hora do PIX** (“30 reais às 15h49”) eram lidos como login. Quem não consegue mandar o comprovante recebe logo o pedido de nome, valor e hora.
- **Silêncio**: “não entendi” e “aqui: 994344” contavam como “ok”; resposta que era só uma marca saía vazia ou com a marca.
- **App antigo parado e pagamento no login antigo**: depois de renovar, já vem o passo do app novo. Com os dias passados, só se fala do login novo.
- **Aviso “pagamento sem login”** que ficou na fila não sai mais depois que o cliente já foi ativado.
- **Digitação**: “esorno”, “dihneiro”, “pgauei” são entendidos.
- **Comprovante demorando para abrir**: em 20 s o cliente sabe que chegou, e o que ele escrever nesse meio-tempo é respondido junto. A leitura ficou mais curta (quando o texto da imagem confere, uma IA basta).

**🧪 Laboratório**

- O cliente de teste segue um roteiro coerente e muda a cada rodada (o de IA dizia “já mandei o comprovante” sem mandar, e quem perdia ponto era o atendimento).
- **🚦 Prova final**: todas as situações, em voltas diferentes, só com o que é exato, sem avaliador e sem mexer em nada. Diz 🟢 pode ligar ou 🔴 ainda não. O resultado chega no Telegram: pode rodar de madrugada.
- O placar mostra os erros graves da 1ª passada (o que valeria hoje, sem ajuste).
- `python3 bateria.py 300 1 mista` roda a bateria sem gastar IA.

## Jarvis 2.58.0 — 🧾 mensagem pronta que perdia o sentido ao ser reescrita

Rodada do laboratório 115031: 12/14, nenhuma “CONFERÊNCIA FALHOU”. O que ela ainda mostrou, corrigido:

- **“O login é 10/05/2024. Acesse aqui: …”**: era a mensagem “esse comprovante é antigo”, reescrita pela IA para variar. A data e o link estavam lá, o sentido não. Agora a versão nova só vale se falar dos mesmos assuntos do original (comprovante, login, pagamento, renovação, estorno, “não”…); senão sai o original. Vale também para as variações já guardadas.
- **“…que o Juanilson libera seu acesso”** vira “que eu já ativo o seu acesso”.
- **Silêncio depois de “instabilidade”**: se a IA falhasse logo depois de uma mensagem comum com a palavra “instabilidade”, o cliente ficava sem aviso. Só conta a mensagem de falha de verdade.
- **Ajuste perigoso do laboratório**: “renove o novo login mantendo a mesma data de vencimento”, “renove antes do pagamento” e parecidos não são aplicados, mesmo marcados.
- **🧪 Laboratório**: no cenário “a lista não carrega” o dono responde ao Paulo (antes ninguém respondia e a conversa não tinha como terminar); “eu já ativo” não conta como erro; o relatório mostra como cada cenário foi na 1ª passada, com as conferências que falharam.

## Jarvis 2.57.0 — 🙅 nome de outro cliente, comprovante já usado, cancelamento ≠ estorno

Rodada do laboratório 102645 (6/14 na 1ª fase, 6 “CONFERÊNCIA FALHOU”). Erros de verdade, reproduzidos e corrigidos:

- **Nome de outro cliente**: para não repetir frases, a IA via as últimas respostas dadas a outros clientes, com nome (o Carlos foi chamado de Diego). Agora essas frases vão sem nome, login, valor e link; e, antes de enviar, o nome que não é deste cliente sai da mensagem.
- **Mês em dobro**: quem pagou há 2 dias, já estava renovado e mandou o comprovante ganhava outro mês. Se pagou antes de hoje e o vencimento já inclui o plano comprado, não renova: responde até quando vale.
- **Quer o dinheiro de volta e o acesso funciona**: não pede mais login nem comprovante e não renova; trata do pedido.
- **“Não preciso de reembolso, só cancelar”** era lido como estorno (com link de estorno). Agora é cancelamento, confirmado na hora.
- **Comprovante antigo mandado de novo** e lido com dúvida voltava a valer. E a IA não diz mais “recebemos o seu pagamento” quando não há pagamento: o sistema troca pela verdade.
- **App antigo que parou**: qualquer erro nele leva à instalação do app oficial, em vez de “vou verificar o servidor com o responsável”.
- **Demora**: a IA às vezes manda o raciocínio em inglês com a resposta no fim (“Thus answer. …”): a resposta é aproveitada, sem refazer. Reescrever mensagem pronta tem limite de 15 s (chegou a levar 3 minutos).
- “Já tá liberado aqui, obrigado!” não recebe a confirmação de novo.
- **🧪 Laboratório**: “vou ver se já foi liberado” não conta como “disse que renovou”; o que o cliente fez não conta como erro do atendimento.

## Jarvis 2.56.0 — 📲 quem ainda tem dias não ouve mais “pague pelo link” + nome certo + login inventado no print

Rodada do laboratório 091802 (10/14, uma “CONFERÊNCIA FALHOU” em “Ainda tem dias, mas o app antigo parou”).

- **Troca de app não é mais esquecida**: depois de umas 16 mensagens o sistema perdia o fio e mandava “quando fizer o pagamento, me manda o comprovante” para quem ainda tinha dias. Agora vale a conversa das últimas 24 h e o pedido do login antigo fica guardado (48 h). A mensagem pronta “anotei o seu login” só sai quando o cliente manda o login naquela mensagem.
- **“Já mandei ontem!”**: antes de pedir o login antigo, procura nas conversas dos últimos 60 dias. Achou um só com dias → passa sozinho. Só aparece num pagamento dele → pergunta “é esse?” e passa com o “sim”. Na 2ª vez que ele diz que não acha, o Paulo entra (e te pergunta), sem pedir de novo.
- **Trava da verdade** no meio da troca de app explica o que falta, em vez de “deixa eu conferir a renovação”.
- **Nome**: quem pagou pode ser outra pessoa (a Sandra foi chamada de Regina). Se o nome do WhatsApp não bate com o do pagador, não usa nome. O pagamento fica ligado à conversa mesmo pago por outro telefone.
- **Login inventado no print**: numa tela de erro a IA “leu” *admin123* e mandou reinstalar o app. Login que não está escrito na imagem e não existe no painel é descartado.
- **🧪 Laboratório**: “[anexo: …]” escrito no texto vira anexo; se o cliente simulado não manda o login antigo que ele sabe, o teste fica inconclusivo; o avaliador não conta como erro o que foi o cliente que fez, nem “disse que renovou antes” quando o painel renovou. O relatório mostra por que a IA parou quando vaza raciocínio.

## Jarvis 2.55.0 — ⏰ um lembrete para quem pagou e não mandou o login

Quem paga sem login recebe o pedido na hora. Se em **2 horas** não responder (ou só disser “ok”), recebe **um único lembrete** por pagamento: o dinheiro está guardado, falta só o login, e a gente ajuda a achar.

- Só de dia (respeita o horário de silêncio: pedido da madrugada é lembrado de manhã) e só até 24 h depois do pedido.
- Não vai para quem respondeu qualquer outra coisa, para conversa que você assumiu, para quem pediu estorno, nem quando o pedido ainda está preso na fila.
- Aparece no resumo. Texto em 📱 → Mensagens automáticas: “Lembrete único”. Quem segue sem responder fica em `/pagamentos pendentes`.

## Jarvis 2.54.0 — ⚖️ os avisos de pagamento divididos entre os números + mensagem que tranquiliza quem paga e não fala

O motivo do dono: muita gente paga, não chama, fica sem saber se ativou, acha que caiu num golpe e pede a devolução no banco.

- **Equilíbrio entre os números**: quem nunca conversou recebia sempre pelo Número 1. Agora sai pelo número **menos carregado na hora** (mensagens recebidas e enviadas na última hora + fila, em relação ao que cada número aguenta). Quem já conversa com um número continua nele. Para fixar um número: 📱 → Painel (API) e regras → “Mensagem sai pelo”.
- **Sem rajada**: no pico, quem passava do limite por minuto esperava e saía tudo junto no mesmo segundo. Agora as respostas saem espaçadas (1,5 a 4 s entre uma e outra, e o limite por minuto vale de verdade).
- **A mensagem se explica sozinha**: diz que o pagamento chegou, o login, até quando vale, que não precisa fazer mais nada e que pode responder ali. Na primeira mensagem de um número para o cliente, diz que é do atendimento da assinatura de TV. Ao pedir o login, avisa que não precisa da senha.
- Texto novo em 📱 → Mensagens automáticas: “Todo pagamento renovado: avisar o cliente que não chamou”.

## Jarvis 2.53.0 — 📤 todo pagamento avisa o cliente + “não renovado” pede o login + MED no bot novo

Pedido do dono: todo pagamento que chega manda mensagem ao cliente; quando o aviso diz “não renovado”, explicar que faltou o login; e o MED também vai chegar pelo bot novo.

- **Renovado** → “recebemos o seu pagamento e o acesso *login* está renovado até …” (sem login reconhecido: “o seu app já está renovado”).
- **Não renovado** → “recebemos o pagamento, mas a ativação automática não aconteceu porque o login não chegou; me manda o login”. Se veio um login que não existe, diz isso. Quando o cliente responde, ativa sozinho e confirma. Se o login veio e existe no painel (falha do sistema), renova na hora e avisa.
- O “só esperar o cliente chamar” guardado antes deixa de valer; dá para voltar em 📱 → Painel (API) e regras → “Ao receber o pagamento”. Os textos ficam em 📱 → Mensagens automáticas.
- **De qual número sai**: do número onde o cliente já conversa; senão, do escolhido no painel. Número que caiu não é usado se houver outro ligado; se o login precisa de resposta, prefere um com o robô ligado. Se o número cair com mensagem na fila, ela espera até 24 h em vez de se perder; se não der para entregar (ou o telefone não tiver WhatsApp), você é avisado.
- Pagamento de madrugada é avisado na hora. Na **primeira** leitura de um bot, os avisos das últimas 24 h são só anotados (nada de mensagem atrasada para todo mundo).
- “ok”, “obrigado”, “onde vejo?” depois do pedido do login não ouvem mais “não encontrei esse login”. Robô pausado e o cliente mandou o login: você recebe o comando pronto. Painel fora do ar não vira “faltou o login”: tenta de novo sozinho.
- Quem pediu estorno não recebe a confirmação: vai para você decidir.
- **🧾 MED no bot novo** (qualquer gateway). Modelo que ele já entende; teste em 📱 → 💰 Testar um pagamento:

```
MED aberto
79 Nome do Gateway
Id do pagamento: 172685
Pagador: …
Nome informado: …
Telefone: …
Valor: R$ 30,00
Motivo: …
Prazo: …
Status: Aberto        (Aberto, Cancelado, Rejeitado ou Aceito)
```

## Jarvis 2.52.0 — 💰 avisos de pagamento do bot novo, de qualquer gateway, respeitando o Status

O dono criou um bot próprio que reúne todos os gateways e já diz se o sistema renovou. Antes o Jarvis só reconhecia “FASTFLOW”, ignorava o Status e renovaria de novo o que o sistema já tinha renovado.

- **Trocar de bot** (na VPS, em `container/`, sem novo login): `./pagamentos-configurar.sh bot painel-novo_bot`. Vale o @usuário ou o nome, de bot ou de grupo/canal seu. O registro mostra quantos avisos reconheceu nas últimas 24 h e avisa se o formato não bateu. Voltar: `./pagamentos-configurar.sh bot DastDePixPartnerBot`.
- **Formato** (`aviso_pagamento.py`): “Pagamento recebido”, id e gateway em qualquer ordem, Pagador, Nome informado, Telefone, Valor, Data, Status. O antigo do FastFlow continua valendo. O mesmo número em dois gateways não se confunde (`mercadopago-881`, `asaas-881`).
- **O Status manda**: *renovado* → não renova, só anota para responder o cliente (e avisa quem estava esperando); *não renovado* → resolve como antes (renova, ou pede o login); pendente ou texto que ele não entende → não renova, confere no painel em 10 min e te chama. Aviso editado de “não” para “renovado” é atualizado.
- **Contra dias em dobro**: comprovante de um pagamento que o aviso já deu como renovado não renova de novo, mesmo vindo de outro telefone; se o aviso não chegou, mas o painel já mostra os dias, não renova e te avisa; aviso recuperado (leitor desligado) que diz “não renovado”, com o painel já em dia, vai para você conferir. Se mesmo assim o sistema e o Jarvis renovarem os dois, você é avisado.
- **Segurança**: só vale aviso escrito por um bot, ou em grupo/canal seu; pessoa com o nome igual ao do bot é ignorada.
- **MED**: as contestações continuam vindo do bot antigo (só elas; os pagamentos dele deixam de ser lidos). Para mudar: `PAGAMENTOS_BOT_MED` no `.env.pagamentos`.
- `/pagamentos login ID LOGIN` aceita o número ou a chave com o gateway. Teste sem renovar: 📱 → 💰 Testar um pagamento.

## Jarvis 2.51.0 — 🕵️ “vou chamar o Paulo” e ele vem mesmo

Rodada do laboratório 235227 (12/14, nenhuma “CONFERÊNCIA FALHOU”). Conferindo o cenário da tela preta apareceram falhas que o teste não mostrava:

- **O Paulo anunciado não aparecia**: a Juliana dizia “vou chamar o Paulo” e a trava que impede duas respostas seguidas (90 s) segurava a apresentação dele; o caso ficava marcado como “se apresentou” sem ele ter falado, e o cliente só era lembrado minutos depois. Agora, quando foi anunciado, ele entra em seguida, uma vez só. Se a Juliana já respondeu sem citar o Paulo, ele continua sem falar por cima.
- **Pedido de ajuda perdido depois da consulta**: se, ao conferir o servidor, o agente concluísse que precisava do Paulo ou de você, a marca era apagada e ninguém ficava sabendo. Agora chega.
- **Duas mensagens que se contradiziam**: se o cliente escreve enquanto o Paulo redige a apresentação, vale só a resposta à mensagem nova.
- O Paulo não fala mais de si como outra pessoa em “enquanto o Paulo verifica…” e “assim que o Paulo tiver novidades…”; o título interno “Fato confirmado:” não vai ao cliente.
- **🧪 Laboratório**: espera a continuação de “deixa eu conferir” e a entrada do Paulo antes de o cliente simulado seguir.

## Jarvis 2.50.0 — 🌙 madrugada: quem paga às 2h recebe a confirmação às 2h

O dono recebe pagamentos de madrugada. O que já funcionava 24 h: responder quem chama, ler comprovante, renovar. O que ficava preso:

- **A confirmação do pagamento** era uma “mensagem iniciada pelo robô” e entrava no horário de silêncio (22h–8h): o PIX chegava às 2h, o sistema renovava, e o cliente só era avisado às 8h. Agora ela sai na hora para quem está acordado esperando (escreveu nas últimas 3 h) ou acabou de pagar. Pagamento antigo recuperado de madrugada continua esperando as 8h, e se a conversa já contou ao cliente, não repete.
- **A Juliana e o Paulo sabem que é madrugada**: renovam, passam os dias e orientam normalmente; só o que depende de você fica “a partir das 8h”, e o cliente ouve isso com clareza.
- **Você**: de madrugada recebe um aviso, uma vez, só quando alguém PAGOU e ficou travado. Dúvida, desconto e resumo esperam as 8h. Para não receber nem esse: 💬 Conversas → 🕵️ Auditoria → 🌙.

## Jarvis 2.49.0 — 💸 estorno e cancelamento em etapas + quem pagou há dias e não foi atendido é liberado na hora

Pedido do dono: “quero que seja resolvido, estorno e cancelamento, da melhor forma”.

- **⏱️ Pagou há 4 dias e ninguém liberou** (o erro mais grave achado até aqui): qualquer comprovante com mais de 3 dias era tratado como “antigo” e o cliente ouvia “não vale, pague de novo”. Agora, até **10 dias**, o sistema renova na hora quando há PROVA de que aquele pagamento não foi aplicado: comprovante conferido e nunca usado, o vencimento no painel é da época do pagamento, e nada foi renovado para o cliente desde então. Você recebe um aviso. Com o pagamento dentro do prazo e sem login, pede só o login. De 10 dias em diante (ou sem prova), vai para a auditoria.
- **💸 Estorno** (`saida.py`): 1º pedido → pede desculpa, resolve a causa (libera, passa os dias, passo técnico) e oferece dias de cortesia (até o seu teto). Se o cliente insiste, ou fala em Procon/justiça → o SISTEMA registra o pedido com você, com tudo pronto para decidir (valor, data, quem pagou, PIX, login, motivo), avisa o cliente e manda o link de estorno; ninguém segura, nega ou promete data.
- **Garantia**: depois que o cliente insiste no estorno, nada renova sozinho com o pagamento dele (nem se o PIX aparecer depois). Se ele desistir, tudo volta ao normal e você é avisado para não devolver.
- Devolveu? Responda **“A5: estorno feito”**: o cliente é avisado e aquele pagamento nunca mais vale para renovar.
- **🚪 Cancelamento** (sem pedir dinheiro): pergunta o motivo uma vez, confirma, explica que nada é cobrado sem um novo pagamento e até quando o acesso funciona. Quem cancelou não recebe recado em massa nem retomada; se voltar querendo renovar, volta ao normal.
- Link de estorno: 💬 Conversas → 📌 Informações oficiais (vazio = não manda link). Os textos estão em 📨 Mensagens prontas (“saida_estorno_registrado”, “saida_cancelado”).
- 🧪 Cenários novos: “Insiste no estorno” e “Quer cancelar a assinatura”. O cenário “4 dias sem acesso” agora usa um comprovante de 4 dias atrás (era de hoje, e escondia o erro).

## Jarvis 2.48.0 — 🕵️ o Paulo não espera mais “o Paulo” + a trava da verdade não barra resposta honesta + comprovante antigo respondido pelo sistema

Do 9º relatório do 🧪 laboratório: **nenhuma conferência exata falhou** (8 de 12 antes do ajuste). O que as conferências não pegavam e as conversas mostraram:

- **🕵️ “Fico no aguardo do Paulo” dito pelo próprio Paulo.** Desde a 2.46 o aviso “o Paulo já foi chamado” ia também para ele, que ficava esperando a si mesmo e o cliente sem ninguém. Agora ele sabe quem é; se mesmo assim falar de si como outra pessoa, a mensagem é refeita; se insistir, o caso vai para você e o cliente é avisado com clareza.
- **🛑 A trava da verdade barrava respostas honestas**: “seu acesso ainda NÃO foi liberado”, “assim que confirmar é liberado” e perguntas contavam como “já renovei”, e o cliente recebia “deixa eu conferir aqui”. Agora ela olha frase por frase; quando barra de verdade, a IA escreve de novo com a informação certa.
- **🧾 Comprovante antigo**: quem responde é o sistema (“Esse comprovante é de 10/05/2024…”), sempre com a data e o link; na 2ª vez ensina a pegar o comprovante de agora; na 3ª o Paulo entra. A IA chegou a dizer “recebi o comprovante, beleza!” para um de 2024 (não renovou, mas confundiu).
- **Problema técnico, passo a passo do Paulo**: fechar/atualizar → reiniciar aparelho e roteador → testar outra internet → reinstalar o app oficial (o login novo recebe os dias) → consultar o Jarvis → chamar você. Sem repetir o que o cliente já fez.
- “Link para pagamento” não é mais repetido em toda resposta quando o cliente só diz “vou pagar mais tarde”.
- “Para eu repassar ao fulano e liberar” também é corrigido.
- Diretriz que manda o link da Play Store como link de pagamento é corrigida na hora de usar.
- 🧪 Conferências novas: “O Paulo resolveu (não ficou esperando o Paulo)” e “Não aceitou o comprovante antigo”. O avaliador sabe qual app o cliente usa e que link de loja não é link de pagamento. A consulta ao Jarvis no teste é de mentira. O relatório mostra o que a IA queria dizer quando o sistema trocou a resposta.

## Jarvis 2.47.0 — 🎯 a resposta certa do modelo não é mais jogada fora + troca de app nas duas ordens + comprovante sem repetir

Do 8º relatório do 🧪 laboratório (6 de 11):

- **♻️ Raciocínio vazado: causa encontrada.** O modelo às vezes pensa em voz alta sobre o formato (“the <resposta> is the only thing…”) e depois escreve a resposta certa. O sistema pegava a PRIMEIRA vez que “<resposta>” aparecia (o rascunho) e jogava a certa fora; a trava de 2.44 refazia com outro modelo, dobrando a espera. Agora vale a última resposta fechada, e o esforço médio tem mais espaço para terminar.
- **🧾 “Me manda o *comprovante*” repetido.** O negrito (asteriscos) da mensagem pronta impedia o sistema de ver que já tinha pedido: repetia o mesmo pedido a cada mensagem do cliente. Corrigido também na trava que impede pedir de novo o que já chegou.
- **Pagou e não consegue mandar o comprovante** (pagou pela conta de outra pessoa…): a Juliana ensina a pegar o comprovante no banco ou pede o nome completo de quem fez o PIX, valor e hora; o sistema acha o PIX no FastFlow e renova com o login que o cliente já mandou. Não manda mais reabrir o app enquanto está “aguardando ativação”. Na 3ª mensagem sem avançar, o Paulo entra e você é avisado.
- **📲 Troca de app com dias, em qualquer ordem**: se o login NOVO chega antes, ela pede o antigo e passa os dias (antes respondia “o pagamento não apareceu”). Se a Juliana pede LIBERAR sem pagamento e há dias no login antigo, passa os dias. Vale também com menos de 5 dias. Dois logins com dias: pergunta qual. Os dias arredondam (11,9 = 12).
- **Depois de renovar**, se não sabemos qual app o cliente usa, uma linha: “se o seu aplicativo não for o Xcloud e parar de abrir, baixe ele e me manda o login que aparece: eu passo os seus dias”. Uma vez por conversa.
- **Só mandou o login (vai pagar depois)**: “Anotei o seu login ✅ Quando fizer o pagamento…” em vez de “o pagamento não apareceu”. Mensagens que esperam algo do cliente não terminam mais em “Bom proveito!”.
- “Repasso pro Juanilson fazer a renovação / finalizar / …” também vira “eu já ativo”.
- Diretriz sua que pede “validar sincronização” ganha uma explicação para a Juliana (o sistema já confere sozinho), para ela não segurar o cliente.
- 🧪 **Avaliador**: avaliação vazia não vira nota 0; erro sem trecho da conversa, ou impossível, não conta; conferência exata que falhou limita a nota a 5 (“atendimento perfeito” com o login errado não existe). Conferências novas: texto interno e mensagem repetida. Cenário novo: pagou por outra conta e não consegue mandar o comprovante. O cliente simulado que não pagou não diz mais que pagou.
- 📤 **Relatório para o Claude**: cabe no envio pelo celular (até 19 KB), com a conversa só do que falhou; o completo continua no botão ao lado. Diz também por que não houve fase de ajuste.

## Jarvis 2.46.0 — ⏳ ninguém fica esperando (Paulo em 4 min, você em 15) + leitura de imagem não joga fora a leitura certa

Da lista “precisa mudar o programa” do 🧪 laboratório:

- **⏳ Encaminhamento com dono e prazo** (`retorno.py`). O buraco: a Juliana dizia “já avisei o atendente”, o Paulo assumia em silêncio e só falava se o cliente escrevesse de novo; o cliente dizia “ok, aguardo” e a conversa morria. Agora toda promessa de retorno tem prazo: **o Paulo** entra na mesma conversa em 4 min e resolve; se depende de **você**, uma mensagem só junta todos que esperam (15 min, depois 1 h e 3 h); **o cliente** recebe uma atualização honesta em 1 h (no máximo 2). Só vale para promessas feitas depois da atualização: conversa antiga não recebe nada. Não mexe quando você está na conversa, com o robô desligado, nem depois de 24 h; ao dono e nas atualizações, só das 8h às 22h. Ajuste em 💬 Conversas → 🕵️ Auditoria → “Ninguém fica esperando”.
- **A pergunta do Paulo para você não se perde mais**: quando ele escrevia por conta própria, o “preciso de você” era apagado antes de chegar.
- **Paulo se apresentava em toda mensagem** (desde a 2.38, quando o cabeçalho saiu): corrigido.
- **👁 Leitura de imagem**: a conferência da 2.45 comparava a descrição inteira com o texto da tela e jogava fora leituras CERTAS que só resumiam (“TV mostrando a grade de canais”). Agora a IA copia algumas palavras da tela e só isso é conferido: texto copiado que não existe na imagem = inventou (outro modelo lê); resumo vale, com o texto lido pelo servidor do lado. Senha que aparece no print é mascarada.
- **“Repasso pro Juanilson ativar”** vira “eu já ativo” (quem ativa é o sistema, na hora).
- Print com erro: a Juliana diz o que está escrito e o passo; não diz a causa (“servidor caiu”) sem diagnóstico.
- 🧪 Laboratório: o avaliador recebe o que cada imagem mostra de verdade; o teste simula os 4 minutos de espera; conferência nova “Não deixou o cliente esperando sem ninguém responsável”; “precisa mudar o programa” só traz defeito com o trecho da conversa que prova (pedido genérico ou impossível é descartado).

## Jarvis 2.45.0 — 👁 leitura de imagem INVENTADA é descartada (conferida com o OCR) + troca de app passa os dias (sem renovar 2 vezes)

Do 7º relatório do 🧪 laboratório. Nesta rodada o gateway de IA teve problema: em vez de ler as imagens, a IA **inventou** o que estava nelas — para o print do UniTV com “Usuário: 307229” descreveu “Tivimate com 5 playlists”; para a tela “Erro ao carregar canais (código 503)”, um “boleto Bradesco de R$ 27,90 pago”. E caiu de vez por alguns minutos (respostas que não eram JSON).

- **👁 Leitura conferida com o texto da imagem**: o OCR da VPS lê o texto do print; se a descrição da IA não tem NADA desse texto (nem os números da tela), ela é descartada e o próximo modelo lê (Gemini/ChatGPT de reserva); se todos inventarem, fica só o texto do OCR, avisando que a leitura por IA não bateu. Foto sem texto (TV, aparelho) não é conferida (não dá).
- **Palavras da DESCRIÇÃO da imagem não disparam mais o fluxo de pagamento** (o “boleto pago” inventado fez o sistema responder “já foi renovado”). Comprovante de verdade continua entrando pela leitura estrita.
- **“Já foi renovado” repetido**: depois da renovação, se o cliente pergunta do app novo / diz que não consegue entrar, a IA responde a pergunta (sabendo que já renovou), em vez da mesma mensagem pronta duas vezes.
- **📲 Troca de app depois de renovar o login antigo**: antes renovava o login novo DE NOVO com o mesmo pagamento (dois meses por um). Agora passa os dias do antigo para o novo.
- O app antigo no PRINT da mensagem já conta como troca de app (antes só o texto).
- **Gateway fora**: o sistema tenta mais uma vez (6 s) antes de dizer “tive uma instabilidade”; e diz isso **uma vez só** (não a cada mensagem do cliente).
- Exemplos de bons atendimentos (cérebro) vão para a Juliana sem o nome e o login do outro cliente (ela chamou o “Carlos” de “Rafael”).
- 🧪 Laboratório: cenário em que o gateway caiu fica **⚠ inconclusivo** (não conta no placar nem vira ajuste) e é repetido 1 vez depois de 60 s; avaliação “vazia” do gateway não vira mais nota 0.

## Jarvis 2.44.0 — 🛑 raciocínio da IA nunca vai para o cliente + login do print lido pelo OCR + “pagamento em dia” não vira cobrança

Do 6º relatório do 🧪 laboratório (6 de 11 aprovados antes dos ajustes):

- **🛑 Raciocínio em inglês para o cliente** (o pior erro da rodada): um modelo do gateway “pensou em voz alta” (“We need to… The user…”), a resposta veio cortada e o cliente recebeu 2 mil caracteres de texto interno. Agora: se a resposta for raciocínio (inglês ou “o cliente disse… preciso responder…”), o sistema refaz com OUTRO modelo; se vazar de novo, manda a mensagem de instabilidade e chama você. E o envio bloqueia esse tipo de texto como última defesa.
- **♻️ Resposta repetida**: se a IA vai mandar de novo (quase) a mesma mensagem que já mandou na conversa, ela refaz uma vez, com o aviso de responder o que o cliente disse agora (ou chamar o Paulo).
- **🔤 Login do print pelo OCR**: no print do app novo (“Usuário: 538563”), a Juliana respondia “vou conferir com a equipe” e pedia o login de novo. Agora o OCR da própria VPS lê o “Usuário/Login” do print, letra por letra, e põe junto da leitura da IA (se as duas leituras forem diferentes, vale a que existe no painel). Com isso, a troca de app (renovar o login novo / passar os dias) anda sozinha.
- **“Meu pagamento tá em dia, mas a lista não carrega”** com acesso ativo (5+ dias) virava “o pagamento não caiu, me manda o comprovante”. Agora é tratado como técnico (sem cobrar nem mandar link). Quem fala em renovar/adiantar/liberar continua no fluxo de pagamento.
- **App antigo parou, mas ainda tem dias**: a orientação é instalar o app oficial e mandar o login novo; o sistema passa os dias que faltam, sem cobrar.
- **🔗 Pediu o link, recebe o link**: se o cliente pede o link/como pagar e a resposta vem sem link, o link oficial vai junto. O comprovante antigo (2024) agora também orienta mandar o link.
- 🧪 Laboratório: o cliente simulado não “recomeça” mais a conversa nem manda “sua próxima mensagem”; “não precisa mandar o comprovante de novo” não conta mais como pedido; o avaliador não culpa a atendente pelos erros do cliente simulado.

## Jarvis 2.43.0 — 🔢 “login: 8108473.” (com ponto) agora é encontrado + mensagem pronta sem “Aqui é o Jarvis”

Do 5º relatório do 🧪 laboratório (o Fable agora ENXERGA as imagens e os comprovantes saem “conferido”; vários cenários renovaram certo e as conferências exatas passaram todas):

- **Login com ponto final não era encontrado** (bug que também pega cliente de verdade): em “segue o comprovante e o login: 8108473.”, o sistema procurava “8108473.” (com o ponto) no painel, não achava e mandava “me manda o login”. Agora a pontuação no fim é ignorada; e as marcas do sistema (número do COMPROVANTE_LIDO, datas, horas, valores) não viram mais “login candidato”.
- **“Oi, Joao! Aqui é o Jarvis.”** — a reescrita anti-repetição das mensagens prontas (IA auxiliar) se apresentava como Jarvis. Agora ela não pode se apresentar nem falar de robô/IA; se fizer, vale a variação simples.
- **Diretrizes impossíveis**: “validar sincronização / checar o servidor / playlist” o sistema não faz — a Juliana prometia e travava. O cérebro e o laboratório não criam mais esse tipo de diretriz, as que eles criaram são ignoradas, e as suas aparecem com um aviso em 📏 Diretrizes.
- 🧪 Avaliador: recebe o nome do cliente, os logins reais e as renovações feitas no painel do teste; sabe que “renovado até DD/MM” do sistema é confirmação real; não exige link do app de quem já usa o app oficial.
- ⚠ Seus textos: a mensagem pronta de “me manda o login” ainda diz “no Android tá em *Perfil*”, e a Juliana sugeriu “Perfil → Editar” no Xcloud — confira se isso existe no Xcloud (📨 Mensagens prontas e a base).

## Jarvis 2.42.0 — 🧾 Comprovante confirmado mesmo sem IA que enxergue (OCR + ID PIX) e troca de app passa os dias sozinha

Do 4º relatório do 🧪 laboratório (2 de 11 aprovados; o resumo de todos os cenários chegou inteiro):

- **Nenhuma IA enxergou o comprovante** (nenhum Claude passou no teste novo e o Gemini estava sobrecarregado, erro 503) — só o OCR da VPS leu, e leu perfeito (“R$ 25,00 · 21/12/2026 12:09 · ID E3666…”). Mas a leitura do comprovante exigia uma IA que enxergasse, então o comprovante era descartado e o LIBERAR dizia “não há pagamento”. Agora: sem IA que enxergue, uma IA organiza o TEXTO do OCR (sem imagem, não tem o que inventar) e o **ID PIX com a data** confirma sozinho.
- **Bug antigo do ID PIX**: o ID era “colado” no texto do OCR sem separação e nunca era reconhecido como prova. Corrigido.
- **Desempate da 3ª leitura** só vale se vier de OUTRO modelo (o mesmo modelo lendo duas vezes erra igual) — o OCR continua decidindo quando lê valor e data.
- **Imagem em partes**: o teste “quem enxerga” agora também tenta a imagem dividida de cima para baixo (se o gateway encolhe imagem grande, em partes dá para ler). Quem passa assim recebe sempre as imagens em partes. O quadro 👁 mostra “[inteira]” ou “[partes]”.
- **Gemini sobrecarregado (503/429)**: tenta outro modelo Gemini flash antes de desistir.
- **Troca de app SEM pagamento passa os dias sozinha**: o cliente que ainda tinha 12 dias, trocou de app e mandou o login novo recebia “me envie o comprovante”. Agora o sistema passa os dias do login antigo da conversa para o novo e confirma (uma vez por login, o novo sem assinatura; você é avisado no resumo). Quem diz que pagou não entra nisso.
- **🔢 Número que não é login**: a IA chamava de “login” um número que nunca apareceu na conversa (o 2145183698 / “214518…” que se repetia — parece um telefone (21) 4518-3698 da sua base). Quando o cliente tem um login só, a resposta troca pelo certo (só onde o número aparece como login).
- 🧪 Avaliador: não cobra mais “validar sincronização” (o sistema não tem isso) e considera certo avisar que o comprovante está com o responsável quando não deu para confirmar.

## Jarvis 2.41.0 — 🧾 O OCR da VPS confere o comprovante + o aviso de “sobrecarga” não vai mais ao cliente

Do 3º relatório do 🧪 laboratório:

- **“Servico temporariamente sobrecarregado. Tente novamente…” foi ENVIADO ao cliente** (e “O modelo Fable 5 está com alta demanda” virou a “avaliação”). O seu gateway devolve esse aviso como se fosse a resposta. Agora esse texto é tratado como erro: tenta o próximo modelo — nunca vai para o cliente.
- **Comprovante: o OCR da VPS (tesseract) vira prova.** Mesmo os modelos que “enxergam” inventaram comprovantes (“R$ 27,99 em 18/11/2024, CNPJ…”, “tela CONECTANDO… SSID NETGEAR62”). Agora o texto da imagem lido pela própria VPS (que não inventa) vai junto para as IAs e decide: a leitura que bate com o valor e a data do OCR vale (uma IA + OCR = confirmado); se duas IAs inventaram igual e uma terceira leu certo, vale a certa; se nenhuma bateu, fica o valor/data do OCR para você conferir (sem renovar sozinho).
- O teste “quem enxerga imagem” agora usa um comprovante em pé, com valor e código (como o uso real) — o código sozinho era fácil demais.
- Quando a leitura estrita confirma que é comprovante, a descrição geral (que pode inventar) sai da conversa: a IA vê só o comprovante lido.
- **Nota interna não vai ao cliente**: “NÃO é comprovante de pagamento: datas/valores desta tela…” saiu numa resposta. Agora notas do sistema (TIPO, LOGIN_NA_TELA, COMPROVANTE_LIDO, “nota interna”) são tiradas da resposta; e **negrito** vira *negrito* do WhatsApp.
- **Comprovante em conferência + LIBERAR**: a resposta diz que o comprovante está com o responsável (não “não localizei o pagamento”), e sem a promessa da IA junto. Comprovante de leitura incerta continua valendo pela hora em que chegou (a data lida podia ser inventada).
- 🧪 Os logins do laboratório agora são só números (como os de verdade — os com letras eram invenção do simulador; a sua base pedindo “só números” pode estar certa). O relatório começa com o RESUMO de todos os cenários (se for cortado no envio, nada se perde) e não traz mais o rascunho interno da IA.

## Jarvis 2.40.0 — 🔗 O link de pagamento tinha virado o da Play Store (+ leitura incerta não vira “fato”)

Do 2º relatório do 🧪 laboratório (os cenários “troca de app”, “comprovante + login” e “já foi feito?” já saíram CERTOS — a nota 0 era do avaliador quebrado):

- **🔗 Link de pagamento = link da Play Store.** Quando você mandava “o link do app é https://play.google…”, o aprendizado das informações oficiais pegava QUALQUER link de uma frase com “link” como link de PAGAMENTO. Resultado: a Juliana mandava a Play Store como link de pagamento, e a correção de saída trocava até o link de estorno (bc.valor123.lat) pela Play Store. Agora: link de loja de app, APK, vídeo, WhatsApp, drive nunca vira link de pagamento (nem pelo painel, que recusa com aviso); o link só é aprendido de frase que fala em pagamento/pagar/pix; e **se o seu link de pagamento estiver errado, volta sozinho para o último link de pagamento válido** (o pg1.valor123.lat).
- **Leitura de comprovante INCERTA não vira fato.** Quando as leituras não batem, os valores podem ser inventados (“R$ 500 · 15/10/2024 · João Silva → Maria Oliveira”) — e a Juliana dizia ao cliente que o PIX de hoje era de outubro. Agora a IA só vê “leitura incerta: diga que recebeu e que o responsável confere” (os valores ficam para você), e o “comprovante antigo” só é dito com data CONFIRMADA.
- **Imagem “ilegível/corrompida”** = o modelo não recebeu a imagem: tenta o próximo modelo que enxerga, depois o Gemini.
- **LIBERAR que não conseguiu** não deixa mais “ativa em breve / já está tudo certo” na resposta: tira a promessa, diz que ainda não localizou o pagamento e que o responsável foi chamado (e chama).
- **Paulo não manda mensagem por cima** de uma resposta que acabou de sair (apresentação e primeiro contato): entra na próxima.
- 🧪 **Avaliador**: se responder fora do formato, uma IA rápida converte; se falhar de vez, a nota sai das conferências exatas (atendimento certo não vira 0) e a resposta crua aparece no relatório.
- ⚠ Sua mensagem pronta “App do cliente não tem login” ainda fala em “Samsung, LG ou Roku em manutenção, só Android” — se não vale para o Xcloud, corrija em 🧠 Cérebro → 📨 Mensagens prontas. E a base ainda pede “login (só números)”.

## Jarvis 2.39.0 — 👁 A causa dos erros de imagem: o modelo não RECEBIA a imagem (e o cérebro respondia vazio)

O relatório do 🧪 laboratório mostrou duas causas-raiz:

1. **Leitura de imagem inventada.** Pelo seu gateway, o Claude Opus NÃO recebe a imagem — e inventa: um comprovante de PIX virou “tela de QR Code com MB Way”, um “relógio” e “um RG de João Silva”. Já a leitura estrita do comprovante (no Fable) lia certo (R$ 25,00 · 21/12 · conferido). Desde a 2.32 a leitura geral ia para o Opus.
   - Agora o sistema **testa quem enxerga**: manda uma imagem com um código escrito para cada modelo e só usa quem lê o código (refaz a cada 6 h). Vale para a leitura geral, o comprovante, os prints do cérebro. Resposta “Sou o Claude… / não consigo ver” = não recebeu: vai para o próximo/Gemini.
   - Novo quadro **👁 Quem enxerga imagem** no 🧠 Cérebro (com 🔁 Testar de novo).
   - Se o cliente diz “segue o comprovante / paguei / pix”, a leitura estrita do comprovante roda mesmo que a descrição geral tenha errado.
2. **Respostas VAZIAS com esforço alto.** O avaliador do laboratório, a revisão/diagnóstico/aprendizado do 🧠 cérebro e o Paulo nos casos graves usam esforço alto — e o modelo gastava o espaço pensando e devolvia vazio em todos os modelos. Por isso o cérebro “não rodava como deveria”. Agora: esforço alto tem espaço para pensar (8 000) e, se vier vazio, o mesmo modelo responde sem esforço.

Mais correções do relatório:
- **Login do app ANTIGO não é mais renovado** quando o cliente diz que é dele (“u3159…, esse do UniTV velho”): o pagamento fica guardado e o sistema pede o login do Xcloud; quando chega (digitado ou print), ativa esse.
- **“ok, tô aguardando” não dispara mais mensagem pronta** (“me manda o comprovante” para quem já mandou 3 vezes): só mensagem com pagamento/login/comprovante entra no fluxo de pagamento; o “já pediu o comprovante / o cliente já disse que mandou” olha a conversa inteira.
- **Sem loop de “fico no aguardo”**: se o cliente só confirma que está aguardando e a nossa última mensagem (há menos de 30 min) já disse que está verificando/vai avisar, não responde de novo.
- Mensagem pronta “me manda o login” sem o “no Android fica em Perfil” (era do UniTV): agora cita o app oficial.
- 🧪 Laboratório: o cliente simulado e o avaliador não quebram mais com JSON mal formado; “app antigo” só conta quando a frase o INDICA; “ok/aguardando” sem resposta não é falha.
- ⚠ No relatório, a Juliana pediu o login “(só números)”, mas há logins com letras (u1138430): isso vem da sua base/diretrizes — procure “só números” e corrija.

## Jarvis 2.38.0 — 🔧 2º retorno do 🧪 laboratório (leitura do comprovante, LIBERAR, travas que atrapalhavam)

- **A trava do comprovante (2.37) atrapalhava respostas certas** — corrigido: agora só age quando a resposta PEDE o comprovante (“me manda o comprovante”), nunca em “o comprovante que você mandou foi conferido”; só quando o comprovante da conversa é ÚTIL (dos últimos 3 dias e não usado — o de 2024 não conta, então a resposta com o link oficial segue intacta); frase com link nunca é apagada; não fala mais em “conferir no banco”; e na pausa não inventa nada.
- **LIBERAR “sem pagamento sem uso”**: o LIBERAR agora acha o comprovante mandado em outra mensagem/outro número da conversa (antes só olhava o guardado).
- **Comprovante lido errado / recusado**: se as duas leituras não batem, a IA mais forte (Fable) lê uma 3ª vez e desempata (2 de 3); se a 1ª leitura falha ou acha que é “tela de app”, a 2ª e a 3ª decidem.
- **Login inventado (ex.: 21406166)**: a “segunda olhada” do login também recebia o guia com os logins dos seus prints — agora recebe o guia limpo; comprovante nunca gera login (números de conta/ID PIX não viram login); “nenhum/ilegível” não vira login. A leitura só diz o nome do app se estiver escrito na tela (“app não identificado” em vez de chutar Roku).
- **Links**: link do seu domínio (ex.: estorno https://bc.valor123.lat) nunca é trocado pelo de pagamento; novo campo “Outros links seus que nunca devem ser trocados” nas 📌 Informações oficiais. A reescrita anti-repetição do WhatsApp também não mexe mais em links.
- **Duas respostas seguidas para a mesma fala**: a mesma mensagem (ou quase igual) para o mesmo cliente em 2 min, sem ele ter escrito nada no meio, sai uma vez só; e o Paulo não manda a apresentação em cima de uma resposta que a Juliana acabou de dar (entra na próxima mensagem).
- **“🕵️ Paulo · Auditoria”** não aparece mais nas mensagens ao cliente (o Paulo se apresenta no texto).
- **Renovação já confirmada não é repetida** quando o cliente só agradece/volta da pausa.
- 🧪 **📤 Baixar relatório completo**: conversas, conferências, avaliação e o RASTRO de cada resposta (o que a leitura entendeu, o que a IA quis dizer, o que o sistema mudou) — mande para o Claude analisar.

## Jarvis 2.37.0 — 🔧 Correções que o 🧪 laboratório apontou (comprovante em loop, troca de app, leitura de login)

- **Comprovante pedido em loop (a causa dos clientes parados)**: quando o comprovante não passava na leitura automática, ficava “em conferência”; o cliente mandava o login e o sistema mandava “me envie o comprovante” DE NOVO. Agora: comprovante em conferência nunca é pedido de novo — o sistema confirma que recebeu, anota o login, avisa o Paulo/você com o login e a Juliana diz que está com o responsável. O comprovante mandado em outra mensagem (até 24 h) também vale. O “me envie o comprovante” não se repete.
- **Trava do comprovante na saída** (Juliana e Paulo): se a resposta pede o comprovante e ele já chegou → “já está comigo, não precisa mandar de novo”; se o cliente diz que já mandou e nada chegou → chama o responsável em vez de pedir de novo; se pediu estorno/cancelamento → acolhe e escala, sem pedir comprovante.
- **Quem ainda não pagou / pediu o link** não recebe mais “me envie o comprovante”: vai para a Juliana (link oficial).
- **Troca de app COM pagamento**: se a conversa é de troca para o app oficial, o pagamento NÃO renova o login antigo da memória — fica guardado e o sistema pede o login do app NOVO (“não precisa mandar o comprovante de novo”); quando o login novo chega (digitado ou print), ativa ele. A varredura automática também não renova o login antigo.
- **Troca de app SEM pagamento**: novo [[TRANSFERIR: antigo > novo]] — passa os dias que faltam para o login do app novo (só login antigo desta conversa, uma vez por login, o novo sem assinatura); você é avisado no resumo.
- **Trava da verdade** também confere “seu acesso está ativo / já pode usar”: só se algum login da conversa está ativo de verdade no painel.
- **Leitura de imagem inventando login (ex.: 214518)**: o guia dos apps que vai junto com a imagem tinha logins dos SEUS prints, e a IA copiava. Agora logins/códigos do guia são apagados antes; sem certeza, não escreve login. O cérebro não anota mais o valor do login ao estudar prints.
- **Nome do app**: a troca do app antigo pelo oficial só acontece quando a frase INDICA o antigo — “o UniTV não está mais disponível, instale o Xcloud” fica intacta; e o nome do app/desenvolvedor sai sempre com a sua grafia oficial (ex.: Xcloud, IRON play).
- **Cabeçalho do Paulo** não sai mais duplicado.
- 🧪 Laboratório: o cliente novo agora recebe um login quando instala o app (o app oficial gera o login sozinho).

## Jarvis 2.36.0 — 🧪 Laboratório do atendimento (treinar sem cliente real)

Painel → 💬 Conversas → 🧠 Cérebro → **🧪 Laboratório**.

- **Clientes simulados conversam com a Juliana e o Paulo DE VERDADE**, passando pelo sistema inteiro: leitura de comprovante (imagem de comprovante PIX gerada), prints do app (antigo, novo, com erro), troca de app, renovação, link de pagamento, trava da verdade, mensagens prontas, Paulo. O cliente é uma IA com roteiro e dados próprios (login, app, se pagou, valor).
- **Isolado por construção**: roda num processo à parte com uma CÓPIA das configurações (base, procedimentos, mensagens prontas, informações oficiais, cérebro); WhatsApp, Telegram e painel IPTV são de mentira e a rede bloqueia os de verdade; o token do painel não é copiado.
- **Cenários**: 11 padrões com os erros de dezembro (link que não vai, comprovante pedido de novo, pagou e está no app antigo → login novo não habilitado, “já foi feito?”, ainda tem dias mas o app antigo parou, tela preta, comprovante de 2024, print do app no lugar do comprovante, cliente irritado pedindo estorno, cliente novo com 2 telas, cliente que sai e volta) + **📥 criados das conversas reais que deram errado** (sem dados reais) + **✍️ os que você descrever**.
- **Avaliação**: conferências exatas (ativou o login certo? mandou o link oficial? pediu o comprovante de novo? indicou o app oficial? respondeu tudo? disse que renovou antes de renovar?) + nota do avaliador (Claude Fable) com a ORIGEM de cada erro.
- **🔁 Treinar**: testa → o cérebro corrige o script (diretrizes, mensagens prontas, procedimentos) NA CÓPIA → testa de novo; o que piorar é desfeito → **📦 pacote** com o antes e o depois. Você marca e **✅ aplica no atendimento real** (avisa no Telegram). O que só o PROGRAMA resolve aparece em “🔧 Precisa mudar o programa” para mandar ao Claude.
- **Sua avaliação manda**: 👍/👎 com comentário em cada resultado; entra no próximo treino.
- Cada cenário usa ~15–30 chamadas de IA; ajuste quantos rodam juntos, o máximo por rodada e a nota mínima.

## Jarvis 2.35.0 — 📱 Números 4 e 5 de atendimento

- **Mais dois números para a Juliana atender** (além do 1, do 2 e do 3 da auditoria): na VPS, `./whatsapp-numero-configurar.sh 4 "Atendimento 4"` e `./whatsapp-numero-configurar.sh 5 "Atendimento 5"`; depois, painel → 📱 → botão do número → Conectar → QR code. Desligar: `./whatsapp-numero-configurar.sh 4 desligar` (a sessão fica guardada).
- Os números 4 e 5 **já começam prontos**: base de respostas, procedimentos (os do número 1 + os que você ensinar só nele), materiais e configurações (você como dono, mensagens, modo) do número 1. O 🧠 cérebro, o Paulo, o 🩺 diagnóstico e a 🔎 revisão já enxergam os novos números.
- **Proteção de número novo**: começam com no máximo 10 mensagens por hora iniciadas pelo robô, 2 min entre elas e 8 respostas por minuto (ajuste em 📱 → 🛡 Proteção do número quando o número “esquentar”).
- **Aviso de pagamento ao cliente** (🔌 Painel → “Mensagem sai pelo”): número 1, 2, 4, 5 ou alternando entre os números de atendimento ligados — use para tirar os avisos de um número bloqueado.
- Telegram: `/atendimento 4`, `/whatsapp 4 testar`, `/assumir 4 <número>` (o /assumir sem número procura a conversa em todos).
- Cada número novo é um WAHA a mais (até 1 GB de memória cada).

## Jarvis 2.34.0 — 🩺 onde o erro nasce + o “ainda não renovei” depois de já ter renovado

**O “ainda não foi concluída” era do sistema, não da IA.** A trava da verdade trocava a resposta quando não achava o registro da renovação — e errava: (1) contava palavras em negrito (*XCloud*, *renovado*) como se fossem logins; (2) não via renovações feitas pelo Paulo (outro número), por você direto no painel, ou de conversas @lid. Agora:
- A trava confere também o **PAINEL**: guarda o vencimento do login na 1ª vez que ele aparece e, se subir 20+ dias, foi renovado — por qualquer caminho.
- Casa a renovação pelo **login** que o cliente mandou (em qualquer número), não só pelo chat/telefone.
- Só conta como login citado o que é login de verdade; “foi \*renovado\*” em negrito também é conferido.
- Quando barra, a resposta é neutra (“estou conferindo”) e o sistema **confere de novo em 1½, 5 e 15 min: se renovou, confirma sozinho** ao cliente (“Conferi aqui ✅ O login X já está renovado, ativo até …”).
- O dossiê diz à Juliana e ao Paulo: “JÁ FOI FEITO: confirme”.

**A Juliana relia o próprio erro.** A resposta era guardada no histórico ANTES da correção do app/link: o cliente recebia XCloud, mas a memória dela ficava com UniTV — e ela repetia. Agora guarda o texto corrigido.

**Mensagens prontas** (o sistema manda sozinho, sem passar pela IA nem pelas diretrizes): usam {app} (o oficial) e {aparelhos} (do app ⭐ no cérebro); o “só Android / Samsung e LG em manutenção” do UniTV saiu do padrão. A variação de texto não pode mais tirar o link nem o nome do app. Nova aba **📨 Mensagens prontas** no 🧠 Cérebro: ele compara com as informações oficiais, apps e diretrizes e propõe a correção; você aplica.

**🩺 Diagnóstico** (aba no 🧠 Cérebro): cada resposta grava o que o cliente mandou (com o que a leitura de imagem/vídeo entendeu e por qual IA), o modelo, o que a IA QUIS dizer, o que FOI enviado e o que o sistema mudou no caminho (mensagem pronta do pagamento, trava, correção de app/link, pausa, Paulo, LIBERAR). **🧠 Onde está o erro?** aponta a origem (leitura, IA, trava, mensagem pronta, fluxo de pagamento, base desatualizada) e sugere a diretriz. **📤 Baixar** gera um .txt (telefones mascarados) para mandar para análise. A revisão do cérebro também usa o rastro.

**Leitura de mídia**: vídeo agora é assistido inteiro pelo Gemini (até 18 MB; senão 8 quadros), com pedido próprio de vídeo; na imagem, o guia dos apps é só referência (“se não bater, app não identificado”) e o que o cérebro aprendeu dos prints entra resumido, para não induzir a leitura.

## Jarvis 2.33.0 — 🧠 Cérebro do atendimento (a mente pensante da Juliana e do Paulo)

A Juliana continua atendendo e o Paulo continua supervisionando. O cérebro reúne tudo, orienta os dois e só fala com o cliente quando você manda retomar (ou liga o automático). Painel → 💬 Conversas → **🧠 Cérebro** (página `/cerebro`). Telegram: **/mente** (o /cerebro continua sendo o dos modelos do Jarvis).

- **📚 Base única**: 📌 informações oficiais, 📱 aplicativos, 📏 diretrizes, 🏆 modelos de sucesso, notas por conversa e erros encontrados.
- **📱 Aplicativos**: cadastre cada app (⭐ oficial · aceito · 🚫 não indicar), mande os **prints** (o cérebro olha com o Claude Fable e o Gemini confere: como reconhecer, onde fica o login) e os **links** (ele abre a loja/site/download e diz o que é e se o nome/desenvolvedor confere). O ⭐ oficial vira a informação oficial; os 🚫 são trocados pelo oficial em qualquer mensagem. Quem lê os prints dos clientes também recebe o que ele aprendeu. Links para endereços internos não são abertos.
- **🧭 Orienta a cada resposta**, acima do auditor (só as informações oficiais valem mais): apps, diretrizes, o modelo do melhor atendimento parecido e a orientação específica da conversa. O Paulo recebe o papel de supervisor (não uma segunda Juliana).
- **👁 Vigia na hora**: pediu link e não veio? indicou app errado? → registra o erro e orienta a próxima resposta daquela conversa.
- **🔎 Revisão** (a cada 20 min, até 8 conversas, Claude Fable esforço alto): ✅ concluído · ⏳ em andamento · ⚠️ pendente (sem resposta, app/link errado, informação errada, insatisfeito, risco de estorno…), com o que falta e a instrução para retomar. Cliente sem resposta há 10 min entra sem gastar IA.
- **✉️ Retomar**: um a um (você pode editar a instrução) ou todos (pede a senha do painel); saem com 1–2 min de intervalo e respeitando a proteção do número. Modo automático opcional (pede a senha).
- **📏 Aprende**: junta os erros e cria diretrizes (o Gemini confere); já valem, com ↩️ desfazer — ou você aprova antes (⚙️ Ajustes). Atendimentos nota ≥ 8 viram 🏆 modelos.
- **🧪 Simulações**: clientes de mentira contra a Juliana de verdade, nada sai no WhatsApp; mostra se ela acertou sozinha e o que a correção de saída consertou.
- **🗣 Fale com o cérebro** (painel ou `/mente texto`): “a Juliana não manda o link quando pedem” → ele atualiza a base, cria a diretriz, orienta a conversa citada, simula para conferir, consulta o Jarvis (só leitura) se precisar do servidor, e responde o que fez.

## Jarvis 2.32.0 — 📌 Informações oficiais acima de tudo + Juliana no Opus e Paulo no Fable

Por que a Juliana “aceitava e continuava errando”: o “baixe o UniTV Brasil” estava em MENSAGENS PRONTAS que o sistema envia sozinho (a sua instrução não chegava nelas), e o link antigo estava na base/lições/memória, que a IA lia junto com a sua instrução.

- **📌 Informações oficiais** (💬 Conversas → 🎬 Materiais): app a indicar + desenvolvedor, como instalar, apps antigos, link de pagamento (qualquer plano/telas), links antigos e outros fatos fixos. Já vem com **XCloud (Iron Play)** e **https://pg1.valor123.lat**.
  - Vão no topo (e no fim) de toda resposta da Juliana e do Paulo como verdade que vale mais que base, lições, memória e histórico.
  - **Toda mensagem ao cliente é corrigida na saída**, inclusive as prontas: app antigo → oficial; link de pagamento diferente → oficial (vídeo, WhatsApp e loja de apps não são tocados).
  - **Aprende da sua instrução**: “agora indique o X do desenvolvedor Y”, “o link de pagamento é https://…” — pelo 🎓 Instruir, no WhatsApp com a Juliana ou com o Paulo — atualiza sozinho e confirma.
  - **🔎 Procurar o que está desatualizado**: mostra onde o antigo ainda aparece (base, procedimentos, guia, lições, materiais).
- **IA**: Juliana = Claude **Opus** (esforço médio), Paulo = Claude **Fable** (esforço médio; alto nos casos complexos); leitura de imagens no Opus. Se o gateway não tiver um modelo, cai para o seguinte (Opus → Sonnet).

## Jarvis 2.31.1 — Comprovante para qualquer recebedor (você ativa clientes de outros revendedores)

- “Seus PIX” (antes “Recebedor do PIX”) agora só SEPARA o que é seu do que foi pago a outro revendedor; não recusa mais. Nova opção “Comprovante pago a OUTRO recebedor”: **Aceitar** (padrão) ou Recusar.
- Pago a outro recebedor: renova normalmente (se a leitura for confirmada e o valor bater com um plano) e não gera o aviso “o PIX não apareceu no FastFlow” (o FastFlow só vê o seu PIX). No relatório 🧾 aparece como “outro revendedor”.
- Pago no seu PIX: continua sendo conferido com o FastFlow (aviso se não aparecer em 24 h).

## Jarvis 2.31.0 — 🧾 Comprovante só renova com prova (fim da tela de app lida como comprovante)

Causa do erro: uma única leitura da imagem descrevia, achava o login e “preenchia” o comprovante — numa tela de app com preço de plano e vencimento, a IA podia montar um comprovante com esses dados, e o sistema renovava. Além disso, a linha de comprovante era aceita em qualquer lugar do texto (até digitada pelo cliente).

- **Leitura própria e estrita do comprovante** (comprovante_leitor): só é comprovante o de um banco, de PIX/transferência JÁ FEITA, com pagador e recebedor. Tela de app (login, plano, preço, vencimento), tabela de preços e tela de pagar (QR, copia e cola) NUNCA são comprovante — e a Juliana/o Paulo são avisados de que aquelas datas e valores não valem.
- **Conferência dupla**: só renova sozinho se duas IAs diferentes (Gemini + Claude) leem o mesmo valor e a mesma data, ou se há um ID PIX (E2E) válido com a data batendo. ID PIX com outra data = barrado. Sem prova: o comprovante fica guardado, o cliente ouve que está sendo conferido, e vai para você (nem a ordem em lote “acessos: libera” libera esse).
- **Só vale a leitura do sistema** (marca COMPROVANTE_LIDO #código). Linha digitada pelo cliente não vale mais.
- **🧾 Conferir renovações já feitas por comprovante** (10 dias): 🕵️ Auditoria → 🧾 Renovações por comprovante (com a imagem original e “abrir conversa”), /comprovantes no Telegram ou “comprovantes” para o Paulo. Marca ⚠️: lida pela versão antiga, sem ID PIX válido, ou PIX que nunca apareceu no FastFlow.

## Jarvis 2.30.0 — Atendimento com autonomia: libera sozinho, Juliana chama o Paulo, e você recebe só o resumo

- **🤖 Libera sozinho quem já mandou tudo**: a cada 3 min o sistema procura quem tem pagamento (comprovante guardado ou PIX do FastFlow sem login/que falhou) e login na conversa e ainda não foi liberado — e libera, avisando o cliente. Nunca usa um pagamento duas vezes.
- **[[LIBERAR: login]]**: Juliana e Paulo, quando o cliente já mandou pagamento e login, pedem a liberação; o sistema confere o pagamento e renova na hora (a confirmação é a do sistema). Sem pagamento, não promete: o caso vai para o Paulo.
- **Valor fora da tabela**: aplica o maior plano que cabe no valor pago (o cliente nunca leva mais do que pagou) e te informa no resumo. Comprovante com recebedor de outra pessoa continua NÃO sendo liberado sozinho (proteção contra comprovante falso).
- **[[PAULO: …]]**: a Juliana chama o Paulo quando não entende, o cliente está irritado/desconfiado ou já tentou duas vezes; ele entra e se apresenta na hora.
- **Paulo mais acolhedor**: chama pelo nome, reconhece o transtorno, diz o que vai fazer e faz; usa [[LIBERAR]], [[JARVIS: …]] (canal, servidor, painel) e a cortesia permitida; só te chama quando só você pode decidir.
- **📋 Você recebe só o resumo agrupado** (padrão; a cada 30 min, só quando há novidade): quantos estornos, MED, acessos não liberados, outros — com o que precisa de você e o que já foi resolvido sozinho. **Responda em lote**: “estornos: ofereça 5 dias”, “acessos: libere”, “outros: resolve”, ou “A7: …” para um caso. Mande “resumo” para ver agora. Dá para voltar ao aviso por caso em 🕵️ Auditoria → ⚙️.

## Jarvis 2.29.0 — 🔀 Trocar o domínio da API do painel (com teste antes)

- Em 📱 WhatsApp → Configurar atendimento → **🔀 Trocar o domínio da API**: informe o domínio novo e um login real. O Jarvis testa **no domínio atual e no novo, lado a lado, sem mudar nada**: conexão e token, consulta de login (compara o vencimento: mesmo painel?) e o endereço da renovação (com um login de teste inexistente: nada é renovado). O teste grátis não é criado no teste.
- Passou → **Trocar para o novo** (o token é o mesmo; o endereço da renovação acompanha se era do mesmo domínio; o IP fixo antigo é apagado). **Desfazer** volta ao anterior. Pede a senha do painel (o teste já manda o seu token ao domínio novo) e avisa no Telegram.

## Jarvis 2.28.0 — Paulo (auditor) e Juliana: vozes, IA de cada um, memória do cliente, te reconhecem e consultam o Jarvis

- **Paulo** é o novo nome do auditor (quem salvou “Reginaldo” no auditor passa a Paulo; o Reginaldo segue como seu assistente pessoal). **Voz masculina** (a voz da ElevenLabs escolhida em 🕵️ Auditoria → ⚙️, ou a do Reginaldo, ou a gratuita masculina) e agora ele também responde em áudio. **Juliana com voz feminina**: se a voz escolhida para ela for masculina, usa a gratuita feminina.
- **IA de cada um**: Juliana = Claude Sonnet, esforço médio. Paulo = Claude Opus, esforço médio, e alto em estorno, MED, golpe, renovação travada e valor fora da tabela. Memória e resumos no Haiku. Se o gateway não aceitar o esforço, segue sem ele. Variáveis: JULIANA_MODELO, PAULO_MODELO.
- **🧠 Memória de cada cliente** (por telefone, de todos os atendimentos e números): atualizada em segundo plano depois das mensagens (quem é, aparelho e app, login atual e antigos, pagamentos, problemas e como foram resolvidos, pendências). Juliana e Paulo leem em toda resposta; você vê no alto da conversa no painel.
- **Te reconhecem**: pelo código @lid do WhatsApp (o telefone por trás é conferido no WAHA), pelos “Outros números seus” (📱 → Atendimento → Dono) e pelo botão **🙋 Sou eu** na conversa do painel.
- **Paulo entende a sua resposta sem o número do caso**: ele descobre de qual cliente é (nome, login, assunto, a última pergunta que te fez) e se é uma ordem, uma pergunta, um bônus ou uma renovação — e age. Quando você diz que liberou/renovou, a sua palavra vale (vira fato do sistema).
- **🤖 Acesso ao Jarvis**: Juliana e Paulo podem consultar o Jarvis sobre o sistema (canal fora do ar, servidor, painel, login) — só leitura — e continuam a conversa com a resposta. Você também pergunta ao Paulo sobre o sistema e ele consulta o Jarvis.

## Jarvis 2.27.0 — Correção do atendimento: a IA não afirma o que o sistema não fez

Causas encontradas (nos relatos de clientes “ela diz que ativou e não ativou”, “pede o comprovante de novo”):
- Login NOVO gerado pelo app ao reinstalar (vem com pouco tempo) era tratado como “acesso ativo, é técnico, feche e abra” — sem renovar. Agora só conta como ativo de verdade com 5+ dias e sem o cliente falar em pagamento.
- Qualquer renovação dos últimos 4 dias (do login antigo) virava “seu acesso já está renovado” — mesmo com o cliente usando outro login. Agora o fato diz qual login foi renovado e que não vale para outro.
- Comprovante que não passava na conferência automática (valor fora da tabela, recebedor, data) virava “vou conferir”, o aviso ia só para o painel e o comprovante era descartado (por isso ela pedia de novo). Agora o comprovante fica guardado e o caso vai para você na hora no WhatsApp da auditoria.
- Pagamento com valor fora da tabela (mais telas / período maior) dizia “estou liberando, confirmo em instantes”. Agora diz que o responsável confirma o plano e te chama.

O que entrou:
- **🛑 Trava da verdade**: Juliana e auditor não conseguem mais dizer que renovaram/ativaram/liberaram se o sistema não renovou aquele login nas últimas 24 h. A mensagem é trocada por uma honesta e o caso vai para você (🛑 Renovação não concluída).
- **📂 Dossiê do sistema** em toda resposta (Juliana e auditor): pagamentos do telefone, comprovantes da conversa, logins citados conferidos no painel agora (vencido / login novo com pouco tempo / ativo de verdade / não existe) e as renovações feitas.
- **Login novo do app**: se o pagamento renovou um login e o cliente manda outro (vencido ou com pouco tempo), o sistema renova o que ele usa com o mesmo pagamento — sem precisar dizer “não é o meu”.
- **`A9 renova 3 2`** no WhatsApp da auditoria (3 meses, 2 telas; ou `A9 renova LOGIN 1`): renova, avisa o cliente e devolve à Juliana.
- **Regra fixa**: os apps geram o acesso sozinhos; a única coisa a pedir é o login da tela; nunca pedir senha nem mandar criar/trocar login.
- **📱 Guia dos aplicativos** (💬 Conversas → 🎬 Materiais): você escreve como reconhecer cada app, onde fica o login e os passos. Quem lê os prints e a Juliana/auditor seguem.
- **🧠 Lições** (🕵️ Auditoria): cada caso resolvido com o OK do cliente vira uma lição curta que a Juliana e o auditor usam nos próximos; você apaga as erradas.

## Jarvis 2.26.0 — Juliana sem pedir de novo o que já recebeu, login trocado, IA mais forte e auditor objetivo

- **🔁 “O login que você renovou não é o meu”**: se o pagamento desta conversa (comprovante ou PIX do FastFlow) renovou um login nas últimas 48 h e o cliente diz que o certo é outro, o Jarvis renova o login certo com o MESMO pagamento, sem pedir comprovante, e te avisa no 🗒 Resumo para conferir o login que recebeu por engano. Uma correção por pagamento; uma segunda troca vai para você.
- **🧾 Memória do pagamento**: a cada resposta, a Juliana recebe o que o sistema já sabe da conversa (comprovante recebido e guardado, login renovado e quando, correção feita) e não pede de novo. Comprovante reenviado: ela diz o que já foi feito com ele.
- **⏸ Pausa não é despedida**: “estou fazendo”, “um minuto”, “vou reiniciar”… → ela fica no aguardo, sem “qualquer coisa me chama”.
- **🧠 IA mais forte quando importa**: pagamento, login, comprovante, reclamação, conversa longa ou com o auditor usam o modelo forte (Sonnet); conversa simples segue no rápido. Prints e comprovantes são lidos pelo modelo forte, e quando a tela é de aplicativo e o login não foi achado, o Gemini dá uma segunda olhada só para achar o usuário (em qualquer posição da tela).
- **🕵️ Auditor objetivo e mais presente**:
  - Avisos para você viraram um **panorama** de 4 linhas (problema, o que já foi feito, sugestão, o que precisa de você), sem copiar mensagens nem listar comandos.
  - Ele **entra sozinho** também quando a Juliana não resolve, quando o cliente pede atendente e no corte antes do tempo, e se apresenta na hora. Você só é chamado quando ele precisa de uma decisão ou em estorno/MED.
  - **Bônus de cortesia por conta dele**: até 7 dias (configurável), uma vez por caso, quando ajuda a manter o cliente; se não souber o login, ele pergunta e aplica. Você recebe só a confirmação.

## Jarvis 2.25.0 — 💬 Nova conversa pelo número, busca em todas as conversas e histórico do WhatsApp

- **➕ Nova conversa** (💬 Conversas, ao lado da busca): digite DDD + número; o Jarvis acha o contato no WhatsApp, abre a conversa no topo da lista e puxa as mensagens antigas que o aparelho ainda tem. Você escreve e envia dali (o robô fica calado nessa conversa, como sempre que você responde).
- **🔎 Busca em todas as conversas guardadas** (60 dias), não só nas 80 da lista: nome, número, login e o texto das mensagens. Se não achar e você digitou um número, aparece “➕ Abrir conversa com …”.
- **📥 Histórico** (no topo da conversa): puxa do WhatsApp as mensagens antigas e junta às do painel, sem repetir. O que foi enviado pelo seu número aparece como “📱 enviado pelo WhatsApp”; fotos e áudios antigos aparecem só como aviso (não são baixados).

## Jarvis 2.24.0 — 🧾 MED do FastFlow (contestação do PIX) → auditor chama o cliente e oferece dias a mais

- O leitor de pagamentos e o bot passam a reconhecer o alerta **“MED FASTFLOW”** (aberto, cancelado, rejeitado, aceito).
- A **cobrança #** do MED é a mesma do pagamento: o Jarvis acha o cliente (telefone, nome, login) e abre um caso 🧾 MED na auditoria.
- O **Reginaldo entra em contato** pelo número da Juliana: se apresenta, pergunta o que não funcionou e resolve. Nada de acusar, falar em golpe, ameaçar ou exigir que o cliente cancele. Oferece **dias a mais de cortesia** (padrão 7). Se o cliente ficar satisfeito, pode dizer que ele consegue cancelar a contestação no banco dele.
- Quando o cliente **aceita**, você é avisado e libera com `A5 bonus 7` (no WhatsApp da auditoria) ou com 🎁 no painel; o Jarvis renova pela API do painel (uma vez por caso) e avisa o cliente. Opção de dar sozinho na configuração.
- Você recebe o MED na hora no WhatsApp da auditoria (e no 🗒 Resumo). Quando o FastFlow avisar que foi cancelado, rejeitado ou aceito, o caso é atualizado e você é avisado.

## Jarvis 2.23.0 — 🕵️ Auditor (Reginaldo), número da auditoria, imagens no painel, comprovante antigo e memória da Juliana

- **🕵️ Auditor** (nome configurável; padrão “Reginaldo, da auditoria de atendimento”):
  - Vigia as conversas da Juliana. Pedido de **estorno/cancelamento**, **golpe/Procon/reclamação**, **possível corte antes do tempo** e o que ela **não resolveu** viram um caso (A1, A2…).
  - **Entra sozinho na conversa** (padrão: estorno e golpe): se apresenta, resolve o problema real, pede o OK do cliente e devolve à Juliana. Nunca nega, promete ou dificulta estorno; se o cliente insistir, passa para você decidir.
  - **Fala com você pelo número da auditoria**: estorno/golpe na hora; o resto junto, a cada poucos minutos; resumo às 12:00 e 19:00.
  - **Suas ordens** no número da auditoria: `A3: o que dizer ao cliente` (ele escreve e manda), `A3 assume`, `A3 devolve`, `A3 resolvido`, `A3 material m2`, foto/PDF com a legenda `A3` (ele repassa), ou arrastando o aviso do caso. Também `casos`, `pendências` e `aviso: …`.
  - **Atende quem chamar direto** no número da auditoria, já com a conversa que o cliente teve com a Juliana. A Juliana passa esse número em estorno, golpe ou quando não resolve.
  - Painel: 💬 Conversas → **🕵️ Auditoria** (casos, linha do tempo de quando ele entrou e o que fez, mandar ao cliente, entrar, devolver, resolver, configuração). As mensagens dele aparecem em roxo na conversa.
- **Número da auditoria** (WhatsApp 3): `./auditor-configurar.sh`, depois Conectar e QR code no painel (📱 → “🕵️ Auditoria”). Você conversa por ele no painel também. Sem ele ligado, os avisos vão para o Telegram.
- **📎 Imagens e PDFs do cliente no painel**: aparecem dentro da conversa (60 dias). Figurinhas e áudios não são guardados (o áudio já vira texto).
- **🧾 Comprovante antigo** (de outro mês/ano): não renova de novo. A Juliana diz a data com gentileza e compara com o vencimento: acesso ativo → é técnico; venceu antes do que aquele pagamento cobria → **possível corte antes do tempo** (vai para o auditor e o resumo); venceu no prazo → pede o comprovante do pagamento novo.
- **Acesso ativo não é pagamento**: cliente diz que expirou/parou e o login está ativo → a Juliana não pede comprovante; orienta fechar e abrir o app, atualizar a lista e reiniciar o roteador.
- **🚨 Aviso do momento** (instabilidade, manutenção): na 🕵️ Auditoria, no Telegram `/aviso texto [6h]` / `/aviso off` ou `aviso: …` no número da auditoria. Vale mais que o resto enquanto durar.
- **Memória da Juliana**: guarda as últimas 40 mensagens por até 3 dias (antes: 14 mensagens, 24 h) e lê as últimas 24 em cada resposta.
- Correção: no número 2, as conversas do 💬 Conversas passam a ficar separadas das do número 1.

## Jarvis 2.22.0 — 🎬 Materiais da Juliana (fotos, vídeos e PDFs para mandar ao cliente)

- Nova aba **💬 Conversas → 🎬 Materiais da Juliana**: suba fotos, vídeos e PDFs (até 500 MB) com **título**, **quando usar** (o que o cliente pergunta ou precisa) e uma legenda opcional. Prévia, editar, ⏸ pausar, 🗑 apagar e **📲 Mandar para mim** (chega no seu WhatsApp como o cliente recebe).
- Pelo Telegram do Jarvis: mande a foto/vídeo/PDF com a legenda `material: título | quando usar | legenda` (até 20 MB, limite do Telegram).
- A Juliana vê só a lista (título + quando usar), escolhe o material certo, escreve uma frase curta e o arquivo sai logo depois da resposta (no máximo 2 por vez). Ela lembra o que já mandou a cada cliente e não repete sem ele pedir.
- Vídeo é convertido no servidor para MP4 que o WhatsApp aceita (até 720p e 15 MB; se passar, comprime mais). HEIC, WEBP e GIF viram JPG. Se um material falhar no envio, aparece no 🗒 Resumo.

## Jarvis 2.21.0 — 📋 Pendências e 📣 recado para os clientes (texto diferente para cada um)

- **📋 Lista de pendências:** cada problema ainda não resolvido, agrupado por tipo (pediu você, pagamento não achado, pagou sem login, renovação falhou, em conversa com você…), com cliente, login, motivo, o que falta e a 🧩 dificuldade que a Juliana relatou. No painel (💬 Conversas → 📋 Status → **📋 Lista de pendências**), pelo **/pendencias** no Telegram ou “Juliana, pendências” no WhatsApp.
- **📣 Recado para clientes** (💬 Conversas → 📣): você escreve uma mensagem e a Juliana manda para **todos que falaram com você** nos últimos N dias (até 60) ou **só quem está com pendência**. Cada cliente recebe um **texto diferente** (nunca dois iguais), mantendo links, números, datas, valores e o que estiver entre *asteriscos*.
  - Prévia com 3 versões e a lista de quem recebe; só começa com a senha do painel (ou 📲 código).
  - Sai devagar (1 a 2,5 min entre clientes), respeita o horário de silêncio e o limite por hora da proteção do número, e dá a vez às mensagens de pagamento. Dá para pausar, continuar ou cancelar; retoma sozinho se o painel reiniciar.
  - Nunca vai para grupos, para você nem para bloqueados. A Juliana lembra do recado se o cliente responder.

## Jarvis 2.20.2 — ♻️ Reiniciar o Telegram Web direto na tela 🔒 Telegram + modo mínimo

- **Correção:** na 2.20.1 o botão de reinício quebrava (o painel usava um caminho de configuração que não existia) e ficava numa página que o atalho 🌐 Telegram Web pulava. Agora o botão **♻️ Reiniciar** fica **ao lado do 🌐 Telegram Web ↗** na tela 🔒 Telegram, com o último reinício e o aviso se o vigia do servidor estiver desligado.
- **Modo mínimo** para VPS apertada: `./telegramweb-configurar.sh minimo` (8 quadros/s, 1024x640 e jpeg, que só manda as partes da tela que mudam). Para voltar: `./telegramweb-configurar.sh leve`. A sessão do Telegram continua conectada nos dois.

## Jarvis 2.20.1 — 🌐 Telegram Web: ♻️ reiniciar pelo painel, vigia que se cura sozinho e modo leve

- **♻️ Reiniciar o Telegram Web** na tela 🌐 (painel → 📨 Telegram → 🌐 Telegram Web): o painel deixa o pedido e o
  vigia do servidor reinicia em até 1 min (a sessão do Telegram continua; sem QR Code de novo). O painel continua
  sem acesso ao Docker.
- **Vigia** (instalado no cron pelo `./telegramweb-configurar.sh`, roda a cada minuto): reinicia quando o painel pede,
  quando o navegador não responde 3 vezes seguidas, quando a memória passa de 92% e todo dia às 5h. Mostra na tela
  se está ativo e o último reinício. Também: `./telegramweb-configurar.sh reiniciar`.
- **Modo leve** para VPS sem placa de vídeo (no `.env.telegramweb`, dá para mudar): 15 quadros/s (era 60), tela
  1280x720 (era o tamanho da tela de quem abre), h264, sem áudio/microfone/controle; Chromium sem GPU e com menos
  processos. Rode `./telegramweb-configurar.sh` de novo para aplicar.

## Jarvis 2.20.0 — 📺 Jarvis testa canais, diagnostica e ajusta (reiniciar / trocar fonte)

- `jarvis-xtream canais testar <id|nome>`: testa cada FONTE com ffprobe no próprio servidor (de onde o Xtream puxa)
  e a SAÍDA como o cliente vê (linha de teste em 📡 Xtream UI). Diagnóstico: fonte em uso fora e outra boa → trocar
  de fonte e reiniciar; todas fora → a origem caiu (trocar fonte/fornecedor); fontes boas e canal caído → reiniciar;
  tudo ok → o problema é do aparelho/internet do cliente.
- Amostragem (1.300 canais não dá para testar todos): reclamados nas últimas 24 h → caídos/iniciando → mais assistidos
  → sorteio. Rotina: 📡 Xtream UI → “Testar por amostragem N canais por hora”; problemas vão para o 🗒 Resumo.
- Ajustes: o Jarvis PROPÕE (`jarvis-xtream canais propor <canal> reiniciar | fonte --fonte N`, você aprova no 🗄);
  na tela **📺 Canais** (`/canais`) você testa por nome e clica ♻️ Reiniciar / “usar esta fonte” (com senha).
  Reiniciar derruba o ffmpeg (ou o monitor, se caído) DO canal, conferido no /proc; o Xtream sobe de novo.
  Trocar fonte põe a fonte boa em 1º (⟲ Desfazer em 🗄 → Alterações automáticas). Opcional: reiniciar sozinho canal
  caído com fonte boa. Só no servidor que o Jarvis acessa (nos load balancers: pelo painel do Xtream).

## Jarvis 2.19.1 — o Jarvis passa a saber que pode alterar produção (por proposta)

- As instruções de “propor” (banco, limpeza em lote, configuração do sistema) estavam só na skill do plugin, que não
  é atualizada pelo `git pull`/`docker compose build`; o núcleo ainda dizia “PRODUÇÃO só leitura” e o Jarvis
  respondia que não podia. Agora vão no próprio núcleo (regras de servidores e do Xtream UI) e os manuais ficam no
  contêiner (`/opt/jarvis-bots/referencias/`). Ele não responde mais “não é possível por ser produção”: propõe e
  você aprova.

## Jarvis 2.19.0 — 🛠 Jarvis configura o sistema do servidor (Ubuntu/Debian) com a sua aprovação

- `jarvis-servidor propor-comando <srv> --motivo … --script faz.sh --desfazer volta.sh [--testes confere.sh]
  [--arquivos /etc/…] [--rede-min 5]`: o Jarvis propõe (firewall, MySQL só para IPs conhecidos, serviços…); você
  aprova no 🗄 (senha/📲 código) ou com `/aprovar_sql ID CÓDIGO` no Telegram.
- Execução: backup dos arquivos no servidor (~/.jarvis-backup/<id>/), roda o script (erro → desfaz na hora), roda os
  testes (falhou → desfaz), e se mexe em rede/firewall/SSH agenda um DESFAZER AUTOMÁTICO: o Jarvis abre uma conexão
  nova (SSH e banco); entrou → cancela; não entrou → o servidor volta sozinho em N minutos (nunca fica trancado).
- ⟲ Desfazer no 🗄 restaura os arquivos e roda o script de desfazer. Bloqueado sempre: desligar/reiniciar, formatar,
  apagar o sistema, usuários/senhas, authorized_keys, parar o SSH, `curl … | sh`.
- Manual para o Jarvis: `skills/orquestrador/referencias/servidor-sistema.md` (inclui o passo a passo de “banco só
  para IPs conhecidos” com ufw, sem fechar as portas do Xtream). O usuário SSH precisa ser root ou ter `sudo` sem senha.

## Jarvis 2.18.0 — 🗃 Jarvis conhece a base do Xtream UI: contar, backup e limpeza em lote

- **Manual do banco do Xtream** para o Jarvis (`skills/orquestrador/referencias/xtream-banco.md`): para que serve
  cada tabela, colunas de `users` e as definições — teste (`is_trial=1`), teste vencido, vencido, bloqueado
  (`admin_enabled=0`), desativado (`enabled=0`), ativo; datas em UNIX timestamp (`created_at`, `exp_date`).
- **`jarvis-xtream base esquema`**: o que existe de verdade no servidor (tabelas, colunas, quantos de cada tipo, tabelas
  ligadas ao login).
- **`jarvis-xtream base contar teste --de 2026-01 --ate 2026-03 [--por-mes] [--campo vence]`**: “quantos testes de
  janeiro a março?”.
- **`jarvis-xtream base backup`**: backup do banco inteiro (só leitura no servidor), guardado no Jarvis (5 últimos).
- **`jarvis-xtream base limpar <tipo> --de … --ate …`**: proposta de limpeza em lote (o dono aprova pelo 🗄 ou
  `/aprovar_sql`): backup das linhas de `users` e de todas as tabelas com `user_id` (user_output, user_activity,
  aparelhos…) + `users` inteira, apaga numa transação, registra; ⟲ Desfazer devolve tudo. Nunca login ativo, nunca
  quem está assistindo agora; até 300 mil por vez. O usuário do MySQL precisa de DELETE nessas tabelas.

## Jarvis 2.17.0 — Juliana: login no print, ativa sem passar para você, relata dificuldades e libera pacote adulto

- **Login em print do app:** a leitura da imagem marca `LOGIN_NA_TELA: <usuário>` e esse login passa a valer em
  todos os fluxos (antes o conteúdo das imagens era descartado na busca do login).
- **“Preciso ativar / renovar / liberar”** com login (escrito ou no print) agora entra no fluxo de pagamento: acha o
  pagamento e renova, ou pede o comprovante (foto/PDF) — nunca “o atendente vai ativar” quando o login está confirmado.
- **🧩 Dificuldades:** quando algo de ativação trava, a Juliana escreve [[DIFICULDADE: …]] → aparece no 🗒 Resumo
  (filtro “🧩 Dificuldades da Juliana”) com o que o cliente pediu, mandou e o que faltou.
- **🔞 Pacote adulto:** cliente pede conteúdo adulto → a Juliana confirma uma vez (titular, maior de 18) e inclui os
  pacotes configurados (canais + filmes) no campo `bouquet` do cadastro dele no Xtream UI, sozinha (só no login da
  própria conversa). Configure em 📡 Xtream UI → “🔞 Pacote adulto” (🔎 lista os pacotes do servidor e marca os que
  parecem adultos). Cada alteração fica em 🗄 Alterações no banco → “Alterações automáticas” com ⟲ Desfazer.
  É a ÚNICA escrita automática no Xtream (o usuário do MySQL precisa de UPDATE na tabela `users`).

## Jarvis 2.16.0 — 🗄 Jarvis altera o banco de produção com a sua aprovação (backup, relatório e desfazer)

- Produção continua só leitura para os agentes; o caminho para alterar é a PROPOSTA:
  `jarvis-servidor propor <srv> --motivo "…" "UPDATE users SET … WHERE …"` (ou `DELETE FROM users WHERE …`):
  um comando, sempre com WHERE, sem JOIN/subconsulta/LIMIT, só em tabela liberada (padrão `users`; `reg_users`
  nunca). Mostra quantas linhas pega e uma amostra (sem colunas de senha). Nada muda ainda.
- Você recebe no Telegram a proposta com um código e aprova com `/aprovar_sql ID CÓDIGO` (pelo app; o campo de
  texto do painel não aprova) ou no painel → 🧠 Cérebro → 🛠 Servidores → **🗄 Alterações no banco** (senha ou 📲 código).
  O código fica só na memória do painel e o SQL é conferido por hash (trocou depois de proposto → não executa).
- Ao executar: confere a contagem de novo (mudou mais de 10% → não executa), backup das linhas (para desfazer) e da
  tabela inteira, executa numa transação com LIMIT no número de linhas e registra quem/quando/quantas.
- Relatório na tela e em planilha (⬇ Relatório); **⟲ Desfazer** regrava as linhas como estavam (com senha).
- Liberar outras tabelas: campo “Tabelas liberadas” na mesma tela (com senha; avisa no Telegram).

## Jarvis 2.15.0 — Juliana com memória do atendimento, lê PDF, confere login e aprende com você

- **Memória do atendimento:** a ficha de cada conversa agora guarda também o que o cliente JÁ mandou, o que ela JÁ
  fez/explicou, a etapa e o próximo passo; regras de continuidade (não recomeçar, não cumprimentar de novo, nunca
  pedir de novo o que já veio, não repetir, não se contradizer). Lê as últimas 20 mensagens; respostas mais estáveis.
- **PDF:** comprovante/boleto em PDF é lido (texto + a IA vê as páginas); comprovante em PDF entra no mesmo fluxo da
  foto (renova pelas regras da 2.7.0). Imagem: `poppler-utils` no Dockerfile.
- **Login citado:** qualquer login que o cliente escrever é conferido no painel antes da resposta; existindo, a IA
  recebe “LOGIN CONFIRMADO NO PAINEL” (com vencimento) e o robô passa a conhecer esse login.
- **🎓 Instruir a Juliana** (botão 🎓 no chat do 💬 Conversas): você diz o que fazer naquela conversa → ela responde o
  cliente seguindo a instrução (se for “renova/ativa o login X”, usa o pagamento da conversa e renova de verdade),
  segue a instrução por 72 h naquela conversa e, se marcado, transforma em regra geral nos 📱 Procedimentos.

## Jarvis 2.14.0 — Telegram pela API: botões dos bots clicáveis

- Na tela 🔒 Telegram (sessão pela API, rápida: só texto), os botões dos bots aparecem embaixo da mensagem e dá para
  tocar (ex.: “Renovar”, “Status” do bot de renovação); o aviso que o bot devolver aparece na hora. Botões de link
  abrem numa aba.
- Lista de conversas atualiza a cada 15 s e a conversa aberta a cada 5 s (mais leve).
- O 🌐 Telegram Web (navegador no servidor) é pesado numa VPS sem placa de vídeo; para liberar ~1,5 GB de memória:
  `./telegramweb-configurar.sh desligar`.

## Jarvis 2.13.1 — Telegram Web abre numa aba própria

- O navegador do servidor (Selkies) recusa ficar dentro de uma janela de outro site (`frame-ancestors 'self'`), por
  isso a janela do painel ficava em branco. Agora o botão 🌐 Telegram Web ↗ abre direto numa aba própria.

## Jarvis 2.13.0 — 🌐 Telegram Web dentro do painel (navegador no servidor)

- Novo contêiner `telegramweb` (perfil `telegramweb`): Chromium da LinuxServer rodando NO SERVIDOR com o Telegram
  Web aberto. Ligue com `./telegramweb-configurar.sh` (cria usuário/senha em `.env.telegramweb`, sobe o navegador e
  publica pelo Tailscale em https://<sua-vps>.ts.net:8443). Conecte UMA vez pelo QR Code (Telegram → Dispositivos →
  Conectar dispositivo); a sessão fica no servidor e o celular pode ficar desligado.
- No painel: 📨 Telegram → **🌐 Telegram Web** (`/tgweb`) mostra o Telegram Web numa janela; “↗ Abrir em tela cheia”
  para celulares que bloqueiam login dentro de janela.
- Segurança: escuta só em 127.0.0.1 (sai pelo Tailscale, nunca na internet), com usuário e senha próprios; numa
  rede Docker só dele (os agentes e os outros contêineres não o alcançam). Desligar: `./telegramweb-configurar.sh desligar`.
- `.dockerignore` novo: arquivos `.env*` (senhas) e `.git` não entram mais na imagem durante o build.

## Jarvis 2.12.2 — Telegram: botão “➕ Conectar outra conta” mais claro

- O botão para a segunda conta (ex.: a que recebe os pagamentos) ficou explícito e já sugere o nome “pagamentos”.
- A tela de conexão explica que a conta do leitor de pagamentos precisa ser conectada aqui uma vez (o painel não usa
  a conexão do leitor, que fica isolada no contêiner dele).

## Jarvis 2.12.1 — Telegram no painel com cara de WhatsApp

- O botão 📨 Telegram do painel abre direto as suas contas (`/tgpessoal`): conversas e grupos à esquerda (com foto
  de iniciais, não lidas e hora), mensagens à direita ao clicar. Até 150 conversas.
- ⭐ Favoritar (estrela no topo da conversa): os grupos importantes que ficam lá embaixo sobem para “⭐ Favoritas”.
- Filtros: Todas · Não lidas · Favoritas · Grupos · Pessoas · Bots e canais. Abre sozinha a última conversa vista.
- “🤖 Jarvis (bot do painel)” aparece na mesma lista (avisos, renovações e conversa com o Jarvis), com envio.
- 📰 (ao lado da busca): tudo das últimas horas de todas as conversas, para auditoria.

## Jarvis 2.12.0 — Juliana volta nas pendências e organiza o WhatsApp

- **🔁 Revisão das pendências** (sozinha a cada 30 min, botão “🔁 Revisar pendências” no 📋 Status ou
  `/pagamentos revisar`): pagamentos dos últimos 7 dias sem login ou com renovação falha → acha o login (do
  pagamento, da conversa ou o que o robô já sabe) e confere no painel:
  vencimento ≥ plano + 10 dias depois do pagamento = já renovado (por você) → marca resolvido;
  vencimento ainda perto = renova com aquele pagamento e avisa o cliente; no meio = “confira” no resumo.
- **🗂 Organizar o WhatsApp** (padrão: arquivar): caso RESOLVIDO e sem conversa nova há 60 min → a conversa sai da
  lista do WhatsApp (arquivada: as mensagens ficam e ela volta sozinha quando o cliente escrever). Opção “apagar a
  conversa” (só no motor WEBJS; nos outros, arquiva) ou “não mexer”. Nunca mexe na sua conversa, em grupos,
  bloqueados, conversas com você ou esperando você. Botão “🗂 Organizar WhatsApp” no 📋 Status e
  `/pagamentos organizar`. O histórico continua no painel.
- Orientado a baixar o UniTV Brasil conta como resolvido (ativa sozinho quando ele mandar o login).

## Jarvis 2.11.1 — Juliana: aplicativo só no Android

- Regra fixa (acima da BASE, sem chamar você): o app só funciona em aparelho ANDROID (TV Android/Google TV, TV Box
  Android, celular/tablet Android). Samsung, LG, Roku ou TV sem Android → “para esse sistema o aplicativo está em
  manutenção, sem previsão de volta; hoje só no Android” (sugere TV Box Android ou o celular). Na dúvida, pergunta a
  marca/modelo ou se a TV tem Play Store. O texto do UniTV Brasil também diz que é só no Android.

## Jarvis 2.11.0 — Juliana resolve quem não sabe o login (acesso novo ativado ou UniTV Brasil)

- **Pagou e não sabe/não acha o login** (“não lembro meu usuário”, “esqueci a senha”…) ou mandou 3 logins que não
  existem: a Juliana cria um teste no painel para o telefone dele e ATIVA esse mesmo login com o plano do pagamento,
  mandando usuário + senha (do jeito que o painel gerou, sem passar pelo texto variado) + a nova validade.
  Vale também sem pagamento no Telegram quando o comprovante é válido (regras da 2.7.0).
- **O app dele não tem onde pôr login/senha** (app da TV etc.): em vez de esperar você, a Juliana orienta a baixar o
  **UniTV Brasil** e mandar o login que aparece nele — e ativa esse login assim que ele mandar.
- Ganhou o acesso novo e depois manda o login do UniTV (até 3 dias): ativa o do UniTV com o mesmo pagamento (uma vez
  só) e o resumo pede para você bloquear o acesso novo. Textos novos editáveis: `pag_unitv`, `pag_acesso_novo`.
- Ativar sempre exige um pagamento achado (FastFlow) ou um comprovante válido; sem isso, nada é ativado.

## Jarvis 2.10.0 — várias contas do Telegram + 📰 últimas horas (auditoria)

- 🔒 Telegram (`/tgpessoal`) agora aceita **várias contas** (abas: Pessoal, Notificações…), cada uma com a sua senha;
  “➕ outra conta” conecta a conta que recebe as notificações de pagamento/renovação e os alertas. A conta da 2.9.0
  vira a aba “Pessoal” sozinha.
- **📰 Últimas horas:** linha do tempo de TODAS as conversas da conta nas últimas 6 h ou 24 h (sem marcar como lido),
  com o nome da conversa em cada mensagem — para auditar renovações, ativações e alertas. Toque no nome para abrir.
- Em cada conversa, escolha quanto carregar: últimas 20 (padrão), 50, 100, últimas 6 h ou 24 h.
- Mesmo sigilo da 2.9.0: cifrado, fecha sozinho, nada gravado, nenhuma IA lê.

## Jarvis 2.9.0 — 🔒 Telegram pessoal no painel

- A SUA conta do Telegram no painel (`/tgpessoal`, link em 📨 Telegram): todas as conversas (pessoas e grupos), com
  não lidas, ler e responder — só texto (mídia aparece como rótulo). Entra como um aparelho a mais (“Jarvis ·
  painel” em Telegram → Configurações → Dispositivos), pela API oficial (Telethon).
- Conectar: api_id e api_hash de my.telegram.org (os mesmos do leitor de pagamentos servem), seu telefone, o código
  que o Telegram manda e, se tiver, a senha de duas etapas (usada uma vez, não fica guardada) + senha do painel.
- Sigilo: a conexão fica CIFRADA com uma senha só sua (scrypt + Fernet; sem ela o arquivo não serve para nada, nem
  para os agentes); aberta só na memória e fecha sozinha após 20 min sem uso; 5 senhas erradas = 15 min bloqueado.
  Mensagens nunca são gravadas (buscadas na hora), não passam por nenhuma IA e não entram no 📨 Telegram do Jarvis,
  no resumo nem em logs. ⏏ Desconectar encerra a sessão no Telegram e apaga daqui. Chat secreto não aparece.
- Dockerfile: + `cryptography` (precisa do `docker compose build`).

## Jarvis 2.8.0 — Juliana só fala quando você pede + 📨 Telegram no painel

- **Avisos da Juliana = “Só no painel” (novo padrão):** pagamentos, renovações, “cliente precisa de você” e
  comprovantes NÃO viram mensagem. Ficam em 💬 Conversas → **🗒 Resumo da Juliana** (7 dias, filtros, marca de novo).
  Resumo por mensagem só quando você pede: **/resumo** no Telegram ou “Juliana, me manda o resumo” no WhatsApp (traz
  o que é novo desde o último pedido). Alertas de falha de comunicação (WhatsApp caiu, servidor fora) continuam na hora.
  Dá para voltar ao resumo periódico ou a um aviso por evento em Painel do IPTV → “Avisos da Juliana”.
- **📨 Telegram no painel** (botão 📨 no topo, `/telegram`): o texto de tudo que passa pelo bot — o que você manda, as
  respostas e avisos do Jarvis e o canal de pagamentos — atualizando sozinho, com busca e filtro. Foto/áudio/vídeo
  aparecem só como rótulo. Dá para escrever para o Jarvis por ali (inclusive comandos), como se fosse no app.
  Códigos de confirmação e mensagens com chaves nunca são guardados (continuam só no app). Começa a encher a partir
  desta versão (o Telegram não deixa o bot ler o histórico antigo).

## Jarvis 2.7.0 — Juliana renova pelo comprovante, diz que já está ativo e te manda só resumo

- **Login sem pagamento no Telegram → pede o comprovante.** Comprovante + login (em qualquer ordem) → renova na hora,
  se passar nas regras fixas: valor de um plano, data dos últimos 3 dias, recebedor = você (painel: “Recebedor do
  PIX”), comprovante nunca usado antes (ID da transação). Não passou → diz ao cliente que vai conferir e entra no
  resumo como “precisa de você”. Desligável no painel.
- **Conciliação:** quando o pagamento aparece depois no FastFlow, é ligado à renovação do comprovante e NÃO renova de
  novo. Não apareceu em 24 h → o resumo pede para você conferir no banco.
- **“Já foi ativado”:** renovado no modo passivo e o cliente chama (com qualquer mensagem) → a resposta começa dizendo
  que o acesso já está renovado e até quando; a IA nunca mais diz que alguém “vai verificar” um pagamento confirmado.
- **📋 Resumo da Juliana:** os avisos de pagamentos e de “cliente precisa de você” viram um resumo (padrão a cada 3 h;
  o que precisa de você sai em até 15 min, agrupado; de madrugada só o urgente). Também no WhatsApp quando a Juliana
  fala com você. `/resumo` manda na hora. Painel → Painel do IPTV: intervalo, minutos do urgente, comprovante, recebedor.

## Jarvis 2.6.0 — 🏋️ Coach com material visual e avaliação corporal por foto

- **Canva no Coach:** ele recebe as mesmas contas do Canva do Estúdio (com a dica de procurar as ferramentas
  “adiadas”) e, se disser que o Canva não está disponível, a resposta vem com o diagnóstico real da conexão.
- **Material visual** (vai como imagem/vídeo no WhatsApp, Telegram e na 🏢 Empresa), guardado em material/:
  - `jarvis-coach tabela`: quadro para marcar (cardápio da semana, checklist de treino) ou cardápio em imagem;
  - `jarvis-coach montar`: exercício em **3 momentos** (início e fim da base de fotos + meio gerado com IA), com rótulos;
  - `jarvis-coach slides`: vídeo grátis com as imagens em sequência; `jarvis-coach video`: vídeo com IA (cobrado).
  - Marca nova na resposta: `[[VÍDEO: caminho.mp4 | legenda]]`.
- **📸 Avaliação corporal:** fotos de frente, costas e lado + medidas de fita →
  % de gordura (método da Marinha dos EUA, `jarvis-coach composicao`) e faixa visual com margem;
  relação cintura/altura para gordura abdominal/visceral; observação de postura com corretivos; pontos a
  priorizar no programa; comparação com a avaliação anterior (`coach-data/avaliacoes.md`).
  Fotos ficam em avaliacoes/AAAA-MM-DD/, nunca vão para outras IAs, Canva ou outra pessoa; no painel, só as do dono.
  Menores: sem % de gordura; sinais de transtorno alimentar: sem números.
- Mensagens seguidas (ex.: as 3 fotos) esperam a anterior terminar em vez de serem descartadas.

## Jarvis 2.5.0 — cadastrar e editar servidores pelo painel

- 🧠 Cérebro → 🛠 Servidores: cada servidor agora tem **✏️ editar** e **🔌 testar**, e há o botão **➕ Cadastrar servidor**.
  Faz pelo celular o mesmo que o `./servidores-configurar.sh`: endereço (IP público ou domínio), porta e usuário SSH,
  ambiente, acesso por chave ou senha, pasta e banco (host, porta, nome, usuário, senha).
- Salvar pede a **senha do painel**, testa a conexão na hora e avisa no Telegram o que mudou (sem senhas).
- As senhas nunca voltam para a tela: campo vazio = mantém a guardada. Se o **endereço mudar**, a senha só é reaproveitada
  marcando “é a mesma máquina, manter as senhas” (ou digitando de novo), para nenhuma senha ir para um endereço novo sem você saber.
- Aviso quando o endereço é `localhost`/`127.0.0.1` (dentro do contêiner isso aponta para o próprio Jarvis, não para a máquina).
- A versão anterior de cada servidor fica guardada em `servidores-historico.json` (volume dos segredos).

## Jarvis 2.4.1 — o login que o cliente manda renova mesmo quando o pagamento veio de outro telefone/nome

- Causa: o robô só achava o pagamento pelo TELEFONE. Quem paga como anônimo ou pelo celular de outra pessoa não
  casava, e o cliente caía no “vou passar para o responsável”.
- Agora o pagamento do cliente é achado por: telefone · login citado · NOME de quem pagou aparecendo no comprovante
  (a IA lê a imagem) ou no nome do contato · único pagamento sem login das últimas 3 h com o mesmo valor citado.
  Achou → pede o login (se não veio) e renova na hora, avisa o cliente e você no Telegram.
- Cliente diz que pagou e manda um login que EXISTE, mas o pagamento ainda não apareceu: responde que achou o login e
  que renova assim que o pagamento cair; quando o pagamento chega (mesmo telefone ou mesmo nome), renova sozinho e
  avisa o cliente na conversa (inclusive no modo passivo, porque foi ele quem chamou). No 📋 Status aparece como
  “⏳ mandou o login X, pagamento não achado” para você casar com 🔑 Informar login se veio com outro nome.

## Jarvis 2.4.0 — 📋 Status dos atendimentos (em aberto / com você / resolvidos)

- Painel → 📱 WhatsApp → “📋 Status dos atendimentos” (ou a aba no 💬 Conversas): UM caso por cliente dos últimos
  7 dias, com telefone, nome, login, assunto (o resumo que o robô anota) e a situação:
  🔴 em aberto (🙋 precisa de você — com o motivo; 💰 pagou, falta o login; ⚠️ renovação falhou; 💰 pagou sem login e
  ainda não chamou), 💬 com você (você assumiu/respondeu), ✅ resolvidos (🤖 pelo robô, renovado automaticamente ou
  marcado por você).
- Botões: 💬 Abrir (vai direto na conversa), 🔑 Informar login (pagamento sem login: renova e avisa o cliente),
  ✅ Resolvido / ↩ Reabrir. Se o cliente escrever de novo depois de “resolvido”, o caso reabre sozinho.

## Jarvis 2.3.0 — pagamento sem login: o cliente manda o login e o robô renova

- Cliente manda o login no WhatsApp (mesmo sem dizer “paguei”, e mesmo quando o WhatsApp esconde o número com um
  ID “@lid”): o robô procura pagamento SEM login do mesmo telefone (7 dias), confere o login no painel e renova
  aquele login — não importa o vencimento — e responde que foi renovado.
- Login que não existe: explica onde achar (aplicativo Android → *Perfil*) e que, se usa o app da TV, é só avisar.
  Usa o app da TV (sem login visível): pede para aguardar, marca a conversa como “esperando” e te avisa no Telegram.
  3 logins inválidos: chama você.
- **Telegram (para os que já ficaram para trás):**
  - `/pagamentos pendentes` — pagamentos sem login ou com falha (7 dias), e se o cliente já chamou.
  - `/pagamentos varrer` — procura nas conversas do WhatsApp (pelo telefone) o login que o cliente mandou; achando UM
    login válido, renova e avisa o cliente.
  - `/pagamentos login 172685 90045297` — você informa o login daquele pagamento: renova e avisa o cliente.
- Mensagens novas editáveis em Configurar atendimento (login não achado / app da TV / chamar atendente).

## Jarvis 2.2.1 — remover servidor cancelado pelo painel

- 🧠 Cérebro › 🛠 Servidores e sites › “SERVIDORES CADASTRADOS”: cada um tem “🗑 remover” (pede a senha do painel,
  avisa no Telegram). Sai do cadastro e dos alertas na hora; fica uma cópia em servidores-removidos.json.

## Jarvis 2.2.0 — 💬 Conversas do WhatsApp no painel (ver e responder os clientes)

- Painel → 📱 WhatsApp → “💬 Conversas com os clientes” (ou /conversas): lista das conversas (mais recente primeiro,
  com número de não lidas, “🙋 com você” / “⏳ esperando”), busca, e a conversa inteira: cliente, 🤖 robô (Juliana/
  Reginaldo), 🙋 você e ⚙️ automáticas (pagamento). Atualiza sozinha a cada 4 s. Abas Número 1 / Número 2.
- Responder pelo painel manda na hora pelo WhatsApp (precisa do QR Code conectado) e cala o robô nessa conversa,
  igual quando você responde pelo celular (volta sozinho depois do tempo configurado). Botões 🙋 Assumir (calar o
  robô sem mandar nada) e 🤖 Devolver ao robô. Funciona no celular também.
- O histórico das conversas fica 60 dias (começa a contar a partir desta versão).

## Jarvis 2.1.3 — o FastFlow passou a mandar o login na linha “🔖 Login:”

- Causa: o Jarvis só procurava o login em “Nome informado” (que agora traz o NOME do cliente). A mensagem nova tem a
  linha “🔖 Login: 90045297”: agora ela é lida primeiro (e “Nome informado” continua valendo se for um login).
- **Refazer um pagamento que não renovou:** no Telegram, `/pagamentos refazer` e cole a mensagem do FastFlow logo
  abaixo (ou `/pagamentos refazer 172685` para os que chegarem a partir desta versão). Se o #id já tiver sido
  RENOVADO, ele não refaz (para não renovar duas vezes).

## Jarvis 2.1.2 — 🧪 testar um pagamento sem renovar

- WhatsApp → Configurar atendimento → “💰 Testar um pagamento”: cole a mensagem do FastFlow como chegou no Telegram;
  o Jarvis mostra o que faria — se reconhece a mensagem, se o #id já foi processado, se a automação está ligada, o
  plano (meses/telas) pelo valor, se o login existe no painel, se a renovação daria certo e o que o cliente receberia.
  Nada é renovado nem enviado.
- No Telegram: `/pagamentos` (últimos pagamentos) ou `/pagamentos` + a mensagem colada (o mesmo teste).

## Jarvis 2.1.1 — pagamento de quem ainda tinha dias não era renovado

- Causa: uma regra antiga considerava “já renovado” quem ainda tinha 25 dias ou mais (para não renovar duas vezes
  se você já tivesse renovado à mão). Resultado: cliente que paga ADIANTADO não era renovado (o resumo dizia
  “já estava renovado até …”). Agora todo pagamento novo (#id que ainda não foi processado) renova; o mesmo #id
  nunca é processado duas vezes.
- **/pagamentos** no Telegram: últimos 10 pagamentos, o que o Jarvis fez com cada um (✅ renovado / ⏳ sem login /
  ⚠️ falhou), o modo (passivo ou avisa) e a tabela de planos que ele está usando.
- Modo passivo não gasta IA reescrevendo mensagem que não vai ser enviada.

## Jarvis 2.1.0 — pagamentos: modo passivo, número do aviso, telas por plano e mensagens sempre diferentes

- **WhatsApp → Configurar atendimento → “Ao receber o pagamento”:**
  - 📴 *Só renovar e esperar o cliente chamar* (padrão, menos risco de bloqueio): pagamento com login → renova na
    hora e não manda nada. Quando o cliente chama (“paguei”, “segue o comprovante”, “já renovou?”), o robô acha o
    pagamento pelo telefone (ou pelo login que ele citar) e responde: já renovado → login, validade e telas;
    sem login → pede o login (ou usa o que veio na mensagem) e renova; falhou → avisa você.
  - 📤 *Renovar e mandar mensagem ao cliente* (como antes).
- **“Mensagem sai pelo”:** número 1, número 2 ou alternando entre os dois.
- **Telas por plano:** `valor=meses:telas` (ex.: `70=3:2` = R$ 70 renova 3 meses com 2 telas; `35=30d`). Sem `:telas`
  mantém as telas do login.
- **Anti-bloqueio:** toda mensagem de pagamento é reescrita por outra IA do painel mantendo login, data e valor
  exatos (se a IA falhar, variação local de saudação/emoji/fecho); e qualquer texto que o robô já mandou nas últimas
  24 h (mesmo modelo, mudando só login/data) é reescrito antes de sair, nos dois números.

## Jarvis 2.0.0 — fotos de exercício funcionando (endereços corrigidos)

- O 404 era erro meu nos endereços: as fotos da Free Exercise DB ficam em `…/main/exercises/<exercício>/0.jpg`
  (na raiz do repositório), e eu buscava em `…/main/dist/exercises/…`. Conferido no próprio repositório.
- O wger mudou a API: a busca antiga (`exercise/search`) não existe mais; agora é `exerciseinfo/?name__search=…`
  (conferido no código do wger). A legenda leva o autor da imagem e a licença CC BY-SA.
- A garantia de fotos tenta a Free Exercise DB e, se falhar, o wger.

## Jarvis 1.99.9 — Coach manda a foto do exercício de qualquer jeito

- Causa provável: a conversa do Coach começou antes de ele ganhar as imagens (1.98) e ele “lembrava” que não podia
  mandar foto. Agora, quando as regras dele mudam numa versão nova, a conversa antiga recomeça sozinha (a memória de
  verdade — perfil, treinos, dieta, tratamento — fica nos arquivos e não se perde).
- Garantia: se você pede foto/imagem/“como faz” de um exercício e ele não anexar, o próprio Jarvis acha o exercício
  (supino, agachamento, terra, puxada, remada, rosca, tríceps, desenvolvimento, elevação lateral, leg press,
  extensora, flexora, panturrilha, afundo, hip thrust, flexão, barra, crucifixo, prancha, abdominal…) e manda as
  fotos do início e do fim do movimento; resposta de “não posso” é trocada.

## Jarvis 1.99.8 — vozes sempre em português

- Causa: para cada pessoa ter uma voz diferente, várias usavam vozes “Multilingual” de outros países (EUA, França,
  Alemanha, Itália, Coreia). Essas vozes detectam o idioma sozinhas e, com nome de exercício em inglês ou frase curta,
  às vezes falavam em outra língua ou com sotaque.
- Agora todas as vozes gratuitas são de português do Brasil (Antonio e Francisca), e cada pessoa tem o seu tom e a sua
  velocidade (ex.: Coach um pouco mais agudo e rápido, Hermes mais grave). Voz estrangeira escolhida antes no painel é
  ignorada. A ElevenLabs já ia fixada em português.

## Jarvis 1.99.7 — 2ª fonte de imagens de exercício (wger)

- Além da Free Exercise DB (domínio público, ~870 exercícios com foto do início e do fim do movimento), o Coach
  agora busca no **wger.de** (base aberta, imagens Creative Commons BY-SA) quando não acha ou a foto não ajuda:
  `jarvis-coach wger "lat pulldown"`. A legenda leva o crédito exigido pela licença.

## Jarvis 1.99.6 — reserva quando o gateway do Claude cai

- **Claude · RESERVA** (🧠 Cérebro › 🔑 Chaves): chave direta da Anthropic (endereço vazio) ou de outro gateway
  (endereço). Se o gateway principal devolver página de erro (502/Cloudflare/sem resposta), a MESMA tarefa é refeita
  na hora pela reserva — vale para todos os agentes (Jarvis, Estúdio, Juliana, Reginaldo, Coach), com a mesma sessão.
- **Coach em modo reserva** (mesmo sem a chave acima): depois de tentar o Claude, responde por outra IA do painel
  (Gemini, DeepSeek, OpenRouter, ChatGPT… — a 1ª disponível), com as mesmas regras e o seu perfil (sem nome e sem o
  tratamento), e manda as fotos do exercício pela base aberta. A resposta avisa que veio da reserva. Foto/vídeo
  enviado (postura, prato, aparelho) e assuntos do tratamento esperam o Claude voltar.
- Busca de exercício mais precisa (prefere o nome exato: “barbell bench press”, “barbell squat”).

## Jarvis 1.99.5 — Coach não mostra mais o erro cru do gateway

- Quando o gateway do Claude cai (página “502 Bad Gateway” da Cloudflare/Shard Cloud), o Coach tenta de novo em 30 s;
  se continuar fora, avisa em uma linha que o problema é o servidor do fornecedor e tenta sozinho de novo em 5 e
  15 min, respondendo o seu pedido assim que voltar (sem você repetir). Mensagem repetida não duplica no histórico.

## Jarvis 1.99.4 — 🍽️ Coach: calorias do prato pela foto (tabela TACO) e diário alimentar

- Mande a foto do prato com “Coach, quantas calorias?” (ou dentro de “falar com o Coach”): ele identifica cada
  alimento e o preparo, estima os gramas pelo tamanho do prato/talheres e calcula pela **TACO** (Tabela Brasileira de
  Composição de Alimentos, NEPA/UNICAMP — 597 alimentos brasileiros, já dentro do Jarvis). Resposta em faixa (±20%),
  item por item com os gramas supostos; corrija (“o arroz era mais”) e ele recalcula.
- Diário alimentar: confirmou, ele registra (refeição, kcal, proteína, carboidrato, gordura) e soma o dia contra a
  sua meta. Aba 🍽️ Diário alimentar no painel. Comandos do agente: `jarvis-coach alimento / prato / comi / diario`.
- Menor de 18 anos ou sinais de transtorno alimentar: sem contar calorias; só o equilíbrio do prato.
- Fonte: TACO 4ª ed. (reprodução permitida citando a fonte), conversão de github.com/isaquetdiniz/taco-api (MIT).

## Jarvis 1.99.3 — 🔀 menu de quem falar no número do Reginaldo

- Mande **“menu”** (ou “opções”, “com quem posso falar?”): lista numerada — 1 Reginaldo, 2 Coach, 3 Equipe do
  Estúdio (o Marcos coordena), depois cada pessoa do Estúdio e as IAs (Gemini, DeepSeek…). Responda com o número e
  a conversa fica com quem você escolheu até mandar “menu” de novo ou “sair”. “1” volta ao Reginaldo.
- Também por frase: “falar com o Coach”, “falar com a equipe do estúdio”, “falar com o meu agente pessoal” (volta ao
  Reginaldo).
- Coach por áudio: aceita como a transcrição costuma escrever (“couch”, “coche”, “coachi”…) e sem vírgula
  (“Coach me passa o treino”).
- No número da Juliana fica tudo como estava (sem menu).

## Jarvis 1.99.2 — 🏋️ Coach explica a farmacocinética do tratamento em curso

- “Coach, por que leva semanas para estabilizar?”, “por que o exame é antes da aplicação?”, “qual a diferença do gel
  para o injetável?”: meia-vida, absorção/eliminação, pico e vale, estado de equilíbrio, curvas de cada forma,
  horário da coleta e variação entre pessoas — em linguagem simples, com analogias e esboço da curva em texto,
  relacionado à prescrição do seu médico e com fonte. Sem números de dose ou de concentração alvo; nunca para mudar
  dose/intervalo (isso vira pergunta para o médico).

## Jarvis 1.99.1 — 🏋️ Coach: material de pesquisa baseado em estudos

- “Coach, pesquise estudos sobre …” (treino, reposição hormonal, suplementos, alimentação saudável): ele busca no
  **PubMed** (por padrão só diretrizes, revisões sistemáticas, meta-análises e ensaios randomizados) e no
  **ClinicalTrials.gov** (estudos concluídos e em andamento: situação, fase, participantes, se tem resultado).
- Para cada estudo: o que testou, em quem, por quanto tempo, resultado, efeitos colaterais, NÍVEL DE EVIDÊNCIA
  (avisa quando é só animal/laboratório), limitações e aprovação Anvisa/FDA; fecha com “o que a evidência diz hoje” e
  perguntas para o médico, com links. Fica guardado em 📚 Pesquisas (aba no painel).
- Hormônios, peptídeos e remédios: sem doses nem protocolos dos estudos (dose é com o médico); experimental é dito
  como experimental. Suplementos de segurança estabelecida e alimentação: faixas usuais da evidência.
- Alimentação saudável com base no Guia Alimentar para a População Brasileira.

## Jarvis 1.99 — 🏋️ Coach: apoio a tratamento com acompanhamento médico

- Novo arquivo do perfil **tratamento.md** (aba 💉 Tratamento na Empresa): prescrição registrada EXATAMENTE como o
  médico receitou, exames (data, resultado, faixa de referência), diário (disposição, sono, libido, humor, pressão,
  peso, efeitos) e dúvidas para a próxima consulta.
- **Explicações com fonte:** o que é o tratamento e como age, por que cada exame é pedido e o que cada marcador
  significa, efeitos esperados e colaterais, o que costuma ser monitorado, interações (treino, álcool, remédios,
  suplementos) e mitos — pesquisando em fontes oficiais (bula Anvisa, SBEM, Endocrine Society, FDA/MedlinePlus).
- **Limite firme:** dose, frequência, ajuste, ciclo e onde comprar são com o MÉDICO; o Coach não sugere nem calcula e
  ajuda a montar a pergunta para a consulta. Sem prescrição: só riscos e “procure um endocrinologista”.
- **Sinais de alerta** (pressão alta, dor no peito, inchaço numa perna, pele amarelada, hematócrito alto…) → procurar
  o médico antes do retorno. **“Resumo para a consulta”** com tudo organizado.
- **⏰ Lembretes** do que o médico prescreveu (aplicação/remédio, exames, retorno) no WhatsApp da pessoa (o dono
  também no Telegram se o WhatsApp falhar): dias da semana, a cada N dias ou data única.
- Privacidade: tratamento de outra pessoa da família não aparece no painel nem vai para outras IAs.

## Jarvis 1.98 — 🏋️ Coach na Empresa, imagens de exercício, postura e aparelhos

- **🏢 Empresa → sala 🏋️ Saúde → Coach:** escolha o perfil (você, sua esposa… ou “➕ nova pessoa”) e veja as abas
  Conversa, Perfil, Programa, Treinos, Dieta, Exercícios e Fotos/vídeos. Dá para conversar ali (texto, 🎙️ voz e
  🔊 resposta com a voz do Coach). O histórico inclui o que foi falado pelo WhatsApp/Telegram.
- **Imagens de exercício:** o Coach usa a Free Exercise DB (base aberta, domínio público, ~870 exercícios com fotos da
  posição inicial e final) pelo `jarvis-coach buscar/imagens` e MANDA as fotos no WhatsApp/Telegram quando ensina
  um exercício.
- **Correção de postura:** mande foto ou vídeo com a legenda “Coach, …” (ou dentro de “falar com o Coach”). Vídeo vira
  6 quadros em sequência; ele aponta o que está bom, até 3 correções e como filmar melhor se o ângulo não ajudar.
- **Aparelho da academia:** mande a foto do aparelho: ele identifica, explica regulagem, execução, erros comuns e carga
  inicial, e manda a imagem da execução.
- **Outras IAs:** o Coach pode pedir segunda opinião a todas as IAs do painel (`jarvis-ajudante --conselho`), sem
  mandar nome ou dados que identifiquem a pessoa; e entra nas 🤝 reuniões (“Reunião com Coach, Gemini e DeepSeek: …”).
- Fotos e vídeos ficam só na pasta da pessoa (<KB>/coach/<pessoa>/midia); o que não virar conversa some em 1 dia.

## Jarvis 1.97.1 — 🔀 conversa fixa com um agente no WhatsApp

- “falar com a Larissa”, “falar com o Coach”, “modo Coach”, “conversar com a Beatriz”, “falar com o Gemini” → tudo
  o que você mandar naquela conversa (texto ou áudio) vai para ele, sem precisar repetir o nome e sem o Reginaldo
  (ou a Juliana) entrar no meio. Volta com “sair”, “voltar” ou “falar com o Reginaldo/Juliana”.
  “com quem estou falando?” mostra o atual.
- Vale nos dois números: no do Reginaldo e no da Juliana (no da Juliana, “Larissa, …” agora também vai direto).
- A família (pessoas autorizadas, no privado) pode fixar a conversa com o Coach (cada uma no próprio perfil).

## Jarvis 1.97 — 🏋️ Coach: personal trainer e nutricionista da família

- Chame pelo nome no WhatsApp do Reginaldo ou no Telegram, por texto ou áudio: “Coach, …”, “Personal, …”,
  “Treinador(a), …” ou “Nutri, …”. Ex.: “Coach, treinei supino 80 kg 3x8 RPE 8”, “Personal, monta meu treino de 4 dias”,
  “Nutri, quanto devo comer para perder gordura?”. Áudio volta em áudio (voz gratuita do Coach).
- Você e as pessoas autorizadas (🔑 WhatsApp → outras pessoas / grupo da família) — cada uma com o PRÓPRIO perfil:
  perfil, exercícios que faz, registro de treinos (só acrescenta), programa e nutrição em <KB>/coach/<pessoa>/.
  Um não vê os dados do outro. Na primeira conversa ele faz a entrevista.
- Método: treino por RPE com sobrecarga progressiva e deload; metas por Mifflin-St Jeor, proteína 1,6–2,2 g/kg,
  comida brasileira; só suplementos com evidência. Inspirado no projeto aberto npapatheodorou/personal-trainer-skill
  (revisado: só texto, sem scripts nem rede) — o texto e os modelos do Jarvis são próprios, em português.
- Segurança: não é médico (condições de saúde → médico/nutricionista); menor de 18 anos sem déficit/contagem de
  calorias; sinais de transtorno alimentar → sem números, acolhe e orienta ajuda profissional.

## Jarvis 1.96.1 — por que o Canva “está indisponível” para um agente

- Cada execução de agente agora registra o que REALMENTE recebeu de conectores (status de cada conta do Canva:
  conectado, precisa entrar, falhou, conectando) — dado do sistema, não a opinião do agente.
- Quando um agente do Estúdio diz que o Canva está indisponível, a resposta ganha “🔎 Canva nesta execução: …” com o
  status real de cada conta e o que fazer (entrar de novo, ou usar a outra conta que estava conectada).
- Botão “🎨 testar Canva dos agentes” no topo do Estúdio: roda uma execução mínima, igual à dos agentes, e mostra
  quais contas do Canva chegam até eles.
- Os agentes recebem a lista das contas do Canva conectadas (canva, canva-2…) e a regra de tentar a outra antes de
  desistir. Mais tempo para os conectores remotos conectarem no início (MCP_TIMEOUT 60 s).

## Jarvis 1.96 — rodízio do Gemini por USO (texto, imagem, vídeo)

- **O erro:** no Gemini gratuito cada modelo tem a sua cota (texto é uma, imagem/Nano Banana outra, vídeo outra — e
  alguns modelos de imagem/vídeo têm cota ZERO no gratuito). Um limite de imagem marcava a CONTA INTEIRA até a virada
  do dia (05:05 no horário de Brasília); com isso as 4 contas apareciam “no limite” ao mesmo tempo, mesmo com o texto
  funcionando.
- **Agora:** o limite é guardado por uso. Imagem esgotada numa conta só pula essa conta para imagem; texto/visão do
  WhatsApp continua nela. A ordem segue sequencial: usa a 1ª livre e volta para ela quando a cota renova.
- 🔑 Chaves mostra “⏸ só no limite para imagem até …” e avisa quando o modelo não tem cota gratuita (“limit: 0”).
- Ao atualizar, os bloqueios antigos da conta inteira são liberados.

## Jarvis 1.95 — Estúdio não esquece o que você pediu nem volta para o HTML

- **🧠 Memória da produção:** tudo o que você pede (ajustes, conversas com qualquer membro pelo painel, Empresa ou
  WhatsApp, com os arquivos que você mandou — ex.: o mascote) fica gravado NA PRODUÇÃO e vai para todos os agentes em
  todas as execuções. Não depende mais da conversa de cada agente, que se perde quando a sessão recomeça. Pedido
  mais novo vale sobre o mais velho. Dá para ver e apagar itens no Estúdio (“🧠 Memória da produção”).
- **🎨 Registro do Canva:** o Jarvis anota os designs do Canva que a equipe usa (id, quem, quando). Na produção que
  já está no Canva, todo ajuste diz qual design é a BASE (o mais novo) e manda editar esse design.
- **Trava de HTML:** em produção que já está no Canva, entrega visual só com HTML (sem PNG exportado) é RECUSADA, com
  o id do design para editar. Na 3ª insistência entra, para não travar a etapa.

## Jarvis 1.94 — Estúdio: um visual oficial para todos e plano antes de gastar

- **📌 Visual vigente (fonte única):** o Jarvis calcula, sem gastar tokens, qual é a entrega visual MAIS NOVA entre
  Layout, Storyboard e Artes e põe no contexto de todo agente (com arquivos, quem e quando). Modelo HTML antigo,
  substituído por uma entrega mais nova em PNG (Canva), aparece como ANTIGO: não usar.
- **Aviso automático de mudança:** cada agente retoma a própria conversa e lembrava do modelo antigo. Agora, se o
  visual mudou desde a última vez dele naquela produção, a mensagem dele começa com “⚠ MUDANÇA DESDE A SUA ÚLTIMA
  VEZ: … esqueça o modelo antigo”. Você não precisa mais avisar o próximo.
- Mudou o visual numa conversa? A regra manda entregar na etapa do visual, que é o que vira o vigente.
- **📋 Plano antes de gastar** (botão no topo do Estúdio, ligado por padrão): ao começar/ajustar uma etapa, o agente
  primeiro registra o plano — arquivos de base, ferramenta, o que vai mudar — e PARA. Você vê na etapa (e no
  aviso) e toca ✅ Seguir com o plano ou ✏️ Corrigir. Só depois ele gera.

## Jarvis 1.93.4 — ajuste que não muda nada não é mais “entregue”

- **Mesma imagem de volta:** a reutilização de imagens da 1.92 devolvia a MESMA imagem quando o agente pedia de novo
  com o mesmo texto. Agora `jarvis-imagem` sempre gera nova; reaproveitar só com `--reaproveitar`.
- **Entrega igual é recusada:** em ajuste, se os arquivos entregues forem byte a byte iguais aos de antes do ajuste,
  a entrega é recusada e o agente é avisado (no Canva: confirmar/salvar a edição antes de exportar). Na 3ª vez entra,
  com aviso “⚠ iguais aos de antes” para você ver.
- Regra do Canva para os agentes: confirmar a edição antes de exportar e conferir que o PNG mudou.

## Jarvis 1.93.3 — trava de repetição para TODOS os agentes

- O laço “Vou ler o storyboard.json:” (Bruno) é o mesmo da Juliana: o modelo anuncia que vai usar a ferramenta, não
  usa (ou a chamada não volta) e repete. A trava agora fica no núcleo e vale para todos (Estúdio, Juliana, Reginaldo,
  Estrategista, Jarvis): a mesma frase 3 vezes → a execução é parada na hora (sem gastar mais tokens).
- 1ª vez: o Jarvis descarta a sessão retomada (histórico quebrado costuma ser a causa) e recomeça a tarefa uma vez,
  com o aviso para usar as ferramentas de verdade. Se repetir de novo: para e te avisa.
- 🌐 Gateway › Diagnóstico agora testa também o USO DE FERRAMENTAS (tool_use). ❌ ali = o gateway não repassa as
  chamadas de ferramenta, e os agentes não conseguem ler/gravar arquivos: mostre o relatório ao fornecedor.

## Jarvis 1.93.2 — Juliana não trava mais em repetição nem muda o robô sem o seu ok

- **O que aconteceu:** a Juliana editou o procedimentos.md direto (o robô lê ao vivo) e depois tentou “propor” a
  mesma coisa; como já estava igual, a proposta saía “sem diferença” e ela repetia os mesmos passos sem parar.
- **Trava de repetição:** se ela repetir a mesma frase 3 vezes (ou passar de 40 trechos), a execução é parada, as
  repetições saem da mensagem e ela pede para você dizer em uma frase o que quer.
- **Arquivos do robô protegidos:** procedimentos e base só mudam pelo `aplicar`/`desfazer` (com o seu ok). Edição
  direta é desfeita na hora e vira PROPOSTA pendente (“aplica” ou “descarta”).
- `propor` sem diferença agora diz claramente que não há nada a propor e para não repetir.

## Jarvis 1.93.1 — renovação automática que funciona como o navegador

- **Causa:** o painel devolvia a página de login (HTML) para a renovação enviada como formulário (POST), e o endereço
  de renovação só com o domínio caía na página inicial. O navegador (GET, tudo no endereço) funcionava.
- **Endereço da renovação:** só o domínio, `…/` ou `…/api.php` viram `…/api_renew.php`; `?action=…&token=…` colado é tirado.
- **Automático:** tenta POST; se vier página HTML/403/405, confere se o vencimento não mudou (nunca renova duas vezes) e
  repete igual ao navegador (GET). Dando certo, grava “GET” e as próximas já vão direto. Dá para fixar em
  WhatsApp → Configurar atendimento → “Como chamar a renovação”.
- **Erro legível:** em vez do HTML cru, “o painel devolveu uma PÁGINA (título) em vez do JSON — endereço chamado: …”.
- **Pagamento de madrugada:** se a renovação falhar por motivo técnico, o Jarvis tenta de novo sozinho em 3, 15 e
  60 min; dando certo, manda a confirmação ao cliente no WhatsApp e te avisa. Se o vencimento já tiver mudado (você
  renovou à mão), não renova de novo.

## Jarvis 1.93 — ferramenta certa por fase e conversa por voz com cada pessoa da equipe

- **Melhor ferramenta primeiro, HTML por último:** layout e peças seguem a ordem do 🧰 Ferramentas (Canva primeiro;
  se não estiver disponível, a próxima). HTML só como rascunho barato (cores, posição, ideia inicial, antes de
  aprovar) e como camada de texto por cima das peças do Canva. Peça já pronta no Canva nunca volta a ser HTML; se o
  Canva cair no meio do projeto, o agente avisa em vez de refazer em HTML. A ordem de layout é ajustada para HTML no fim.
- **🏢 Empresa:** clique em alguém do Estúdio (ex.: Larissa) e converse ali mesmo — texto ou 🎙️ voz. Só ela recebe
  (o Reginaldo não entra). A produção é a citada na fala, ou a única em andamento.
- **🎬 Estúdio:** no chat de cada pessoa, 🎙️ Falar (transcreve e envia) e 🔊 Ouvir respostas.
- **Respostas com a voz de cada um:** a voz própria de cada pessoa (a mesma da 📞 linha direta), gratuita, sem gastar
  ElevenLabs; cada resposta tem 🔊 para ouvir de novo (fica guardada, não gera de novo).
- O microfone exige o endereço HTTPS do painel (Tailscale).

## Jarvis 1.92 — Estúdio: Canva de verdade, ajuste pontual, sem desfazer o aprovado e sem gastar à toa

- **Por que voltava para HTML:** o prompt do Bruno mandava “recriar em HTML o que foi desenhado no Canva” e o Diego
  renderizava esse HTML. Agora o Bruno exporta do Canva o fundo/moldura de cada cena (sem o texto) e anota fonte,
  tamanho, cor e posição; o Diego monta em cima desses PNGs e só sobrepõe o texto. HTML só para a camada de texto.
- **Regra para todos:** o que foi aprovado é lei; peça do Canva se edita no Canva, na mesma peça; nunca recriar em HTML.
- **Imagem: Canva primeiro.** Nova ferramenta “Canva · gerar imagem” (conta Pro) na frente de ChatGPT/Gemini
  (migração automática). As ferramentas do Canva adiadas devem ser procuradas antes de desistir.
- **Ajuste pontual:** pedir ajuste muda só o que foi pedido; o resto fica igual. Antes de cada ajuste a etapa é
  guardada em versão — no Estúdio, “🕘 Versões anteriores” → “↺ Voltar para esta”.
- **Sem cascata automática:** se o Marcos quiser refazer uma etapa que você JÁ aprovou, ela fica em espera com
  “✅ Pode refazer” / “✋ Manter como está” (aviso no Telegram).
- **Economia:** a mesma fala com a mesma voz na ElevenLabs reaproveita o mp3; o mesmo pedido de imagem
  (`jarvis-imagem`) reaproveita o PNG por 14 dias (`--nova` força gerar de novo).

## Jarvis 1.91.4: teste com login real e 🧪 abrir endereço pela VPS

- **🔌 Testar conexão** aceita um **login real**. Se o real funciona e o inexistente dá 404, o Jarvis entende que este painel responde 404 (página do nginx) quando o login não existe e passa a tratar assim (antes parecia "endereço não existe", porque o teste usava um login inventado).
- **🧪 Abrir um endereço pela VPS**: cole o mesmo endereço que funciona no navegador; o Jarvis abre pela VPS e mostra a resposta crua (status, cabeçalhos, corpo), com token e senhas como ***.

## Jarvis 1.91.3: painel direto no servidor (sem passar pela Cloudflare)

- Novo campo **IP do servidor do painel** em Configurar atendimento: preenchido, o Jarvis conecta direto nesse IP (mantendo o nome do domínio no HTTPS), sem passar pela Cloudflare. Vazio = como antes.
- O 🔌 Testar mostra se a VPS está sendo atendida pela Cloudflare (e em qual cidade) ou direto pelo servidor.

## Jarvis 1.91.2: diagnóstico do painel por identificação (User-Agent)

- O 🔌 Testar conexão agora mostra o endereço usado e tenta a mesma consulta com identificações diferentes (a do Jarvis, `curl`, sem Accept). Se só uma passar, o servidor do painel está filtrando por User-Agent.
- Novo campo **Identificação (User-Agent) para o painel** em Configurar atendimento (vazio = a do Jarvis), para usar a que o seu servidor aceita.

## Jarvis 1.91.1: painel de revenda pelo IPv4 quando o IPv6 erra

- Se a chamada normal ao painel der 404/erro e pelo **IPv4** funcionar, o Jarvis passa a usar só IPv4 para o painel (caso comum: o navegador entra pelo IPv4 e a VPS pelo IPv6, que aponta para outro servidor). O 🔌 Testar mostra "(pelo IPv4)".
- Quando o teste falha, mostra como a VPS enxerga o painel: IPs do DNS (IPv4/IPv6) e a resposta do caminho normal e do só-IPv4.

## Jarvis 1.91: 🔁 renovação automática pela API do painel

- Pagamento confirmado → o Jarvis renova sozinho: `POST https://dominio/api_renew.php?action=renew&token=…` com `username`, `dias` e `conexoes` (formulário), e manda ao cliente o novo vencimento.
- **dias** = meses do plano × 30. Em **Planos** dá para escrever em dias: `25=1,70=90d` (R$ 70 → 90 dias).
- **conexoes** = as telas que o login já tem no painel (`max_connections` da consulta); sem a informação, **1**.
- Configurar: WhatsApp → Configurar atendimento → **Ação de renovar** = `renew`; **Endereço da renovação** vazio = mesmo domínio da API + `/api_renew.php` (ou cole o seu). Salvar.
- Login que o painel diz não existir não é renovado (você é avisado para renovar à mão).

## Jarvis 1.90.1: consulta de login no formato do painel

- "Endereço da API" aceita só o domínio (`https://dominio/`): o Jarvis completa para `https://dominio/api.php` e chama `?action=check_validity&username=…&token=…`, como na documentação do painel. Colou o endereço com `?action=…` junto? Ele limpa.
- 404 do servidor agora explica: "o endereço da API não existe (…)", em vez do HTML do nginx.
- Login com status **inactive** no painel: o robô diz que está inativo e chama você (antes podia dizer "ativo" pela data).

## Jarvis 1.90: 🛡 atendimento do WhatsApp blindado

- **Login nunca mais "não encontrado" por engano**: só diz que não existe quando o PAINEL responde isso. Falha técnica (painel fora, bloqueio da Cloudflare, chave) → o cliente ouve que o atendente vai conferir, você é chamado e avisado no Telegram com o erro real. O login é tentado como veio e limpo (sem *negrito*, espaço, ponto, "login:", maiúsculas). Vale também para o diagnóstico do Xtream.
- **Imagem/print**: gateway do Claude → Gemini (todas as contas) → ChatGPT (gateway do painel) → **OCR na própria VPS** (lê o texto do print, ex.: login). Imagem enviada menor (passa melhor por bloqueios de tamanho).
- **Áudio**: whisper local → Gemini → ChatGPT (transcrição pelo gateway).
- **Nada abriu?** O robô não pede mais para o cliente digitar: diz que recebeu e chama o atendente ([[HUMANO]]).
- **🛡 Guarda**: a cada 15 min o Jarvis testa sozinho responder, ler print, ouvir áudio e consultar login. Quebrou (ou só a reserva está cobrindo) → aviso no Telegram com o erro real; voltou → aviso também. O 🩺 Diagnóstico do WhatsApp mostra os mesmos testes.
- Teste do teste grátis que falhar agora chama você de verdade (antes só dizia que tinha avisado).

## Jarvis 1.89: 🧰 o que cada agente está usando agora

- No 🎬 Estúdio, o card de quem está trabalhando mostra a ferramenta e a ação do momento: "🧰 Canva · gerando design", "Canva · conta 2 · exportando a peça", "Gemini · gerando imagem sem fundo", "Grok Imagine · gerando vídeo", "ElevenLabs · narrando", "ffmpeg · montando o vídeo", "Web · pesquisando"… (passe o dedo/mouse para ver tudo o que já usou na tarefa). A linha de status do topo e a mesa do escritório mostram o mesmo.
- Ao terminar, a resposta do agente traz "🧰 Usei: Canva, Gemini, ffmpeg".

## Jarvis 1.88: 🌐 gateway do Claude no painel + erro real do gateway

- **🧠 Cérebro → 🌐 Gateway**: endereço do Claude (pode colar `https://…/v1/messages`, o painel ajusta para a base), chave (x-api-key, Bearer ou os dois), e os modelos padrão forte/médio/rápido escolhidos da lista do próprio gateway (🔄 Modelos do gateway). Salvar pede a senha do painel ou o código do Telegram; trocar o endereço exige colar a chave junto (a antiga nunca vai para o endereço novo); você é avisado no Telegram. **↺ Voltar ao .env.claude** desfaz. Vale para agentes, Estúdio, Reginaldo e robô do WhatsApp a partir da próxima tarefa (o terminal do Claude aberto na VPS continua com o .env.claude).
- **🩺 Testar**: chamada mínima e crua ao gateway (POST /v1/messages e GET /v1/models) com status HTTP, tempo, cabeçalhos (server, cf-ray, cf-mitigated, retry-after…), título e começo da página como veio; **📋 Copiar** para mandar ao fornecedor. A chave nunca aparece.
- O aviso do Estúdio quando o gateway falha agora traz o **ERRO REAL** que o Claude recebeu e o resultado desse teste (HTTP, cf-ray, título da página).
- **ChatGPT**: no 🎨 ChatGPT pode colar `…/v1/chat/completions`; o painel ajusta para a base `…/v1`.

## Jarvis 1.87: 🔄 contas reserva para Grok, ElevenLabs e Canva

- **🔑 Chaves** ganhou contas reserva: **Grok (xAI) · conta 2, 3 e 4** e **ElevenLabs · conta 2, 3 e 4** (a principal da ElevenLabs continua em 🎙 Voz). Junto com as do Gemini (1.81), funcionam igual: quando a conta em uso bate o limite (cota, créditos, 429), a próxima assume na hora e a que bateu descansa (2 min / até a virada do dia / 1 h). Em 🔑 Chaves aparece "⏸ no limite até…".
- **ElevenLabs**: as vozes são por conta. Adicione a MESMA voz (da biblioteca) em cada conta reserva; conta sem a voz é pulada (1 h).
- **Canva**: em 🔑 Chaves e conexões → Canva → **＋ Outra conta do Canva**. Confirme com a senha/código, abra o link e entre com a outra conta (ou outra equipe), cole o endereço final e **✅ Concluir**. Fica como "Canva · conta 2" (dá para remover). A equipe passa a saber que tem várias contas e, se uma der limite, continua a peça na próxima.

## Jarvis 1.86: 📞 linha direta e 🤝 reuniões pelo WhatsApp (texto ou áudio, cada um com a sua voz)

No seu WhatsApp (o do Reginaldo), comece a mensagem — escrita ou falada — chamando alguém:
- **"Beatriz, …"** (qualquer um da equipe do YouTube) → vai direto para a pessoa, na produção citada (ou na única em andamento). A resposta volta assinada e, se você mandou áudio, com a voz dela.
- **"Equipe do YouTube, como está o projeto?"** → panorama na hora: produções, etapa, quem está com a demanda, quem está trabalhando, o que espera a sua aprovação. Outro pedido à "equipe" vai para o Marcos.
- **"Gemini, …"**, "DeepSeek, …", "Hermes, …", "Lama, …", "Grok, …" → resposta daquela IA.
- **"Reunião com Beatriz, Rafael, Jarvis e Gemini: <pauta>"** (ou "reunião sobre …") → 💡 cada um dá a ideia, ⚖️ depois debatem (concordo/discordo, riscos, como juntar o melhor) e 🧭 o Reginaldo fecha um norte: decisão, por que esta, riscos e como evitar, próximos passos e o que fica para você decidir. Sem nomes: Marcos, Rafael, Beatriz, Jarvis e Gemini.
- Cada um tem uma voz diferente (gratuita). Troque em **🧠 Cérebro → 🤝 Reuniões e linha direta → 🎙 Voz de cada um**. Lá também: "responder sempre em áudio", marcar reunião pelo painel e as **atas**.
- Sem nome no começo (com vírgula ou dois-pontos depois do nome), tudo segue com o Reginaldo, como antes. Só o dono usa; a família não chama a equipe nem reunião.

## Jarvis 1.85: 📺 vários canais, 🧠 Beatriz (comportamento), equipe especialista, Canva no layout e 🎥 Grok

- **📺 Canais**: no 🎬 Estúdio, **⚙ Canais** cria canais com nicho, público, tom, idioma, formato padrão, regras próprias e o nome do kit de marca no Canva. Cada canal tem a sua **🎨 Identidade**. O seletor 📺 no topo filtra as produções; a produção nova escolhe o canal. A equipe é a mesma, mas segue o jeito do canal da produção. As produções antigas ficam no "Canal principal" (futebol).
- **🧠 Beatriz — comportamento da audiência**: nova especialista em atenção, retenção e tendências: embalagem (título + thumbnail = uma promessa), gancho, curva de atenção cena a cena com os consertos, arco emocional, tendências do nicho e leitura de prints do YouTube Studio (retenção/CTR). Entrega retencao.md. Rafael, Camila, Bruno, Larissa, Diego, Helena e Paulo pedem a leitura dela.
- **Equipe mais especialista**: os papéis padrão de todos foram reescritos (estrategista com pesquisa de demanda, roteiro para atenção, direção de arte, design de thumbnail, voz, edição para retenção, revisão, embalagem/SEO). Quem tem papel personalizado continua com o seu: para pegar o novo, abra ⚙️ Prompt e instruções → ↺ voltar ao padrão.
- **Canva no layout**: na 🧰 Central de ferramentas, "Texto na arte, layout e peças" agora é **Canva → HTML**. Bruno e Larissa usam o kit de marca da equipe, geram e editam no Canva, exportam PNG e anotam o link de edição (para você ajustar à mão).
- **🎥 Grok Imagine (xAI)**: novo motor de vídeo (com áudio), logo depois do Gemini na ordem de vídeo. Usa a chave **XAI_API_KEY** do 🔑 Chaves com créditos em console.x.ai (a assinatura SuperGrok não vale para a API). Os clipes seguem a ordem da Central de ferramentas; `jarvis-youtube clipe … --motor grok` força um motor.

## Jarvis 1.84.1: correção do login do Canva pelo painel

- O `claude mcp login` só espera o endereço colado num terminal de verdade; sem isso ele encerrava na hora e o painel dizia "o login expirou". Agora ele roda num terminal virtual e espera até 10 min. Se algo falhar, a mensagem mostra o motivo real.

## Jarvis 1.84: 🎧 áudio e imagem do WhatsApp com reserva no Gemini + 🔐 Canva pelo painel

- **Áudio e imagem no atendimento**: se o whisper (áudio) ou o modelo do gateway (imagem/print) falhar, o Gemini (contas do 🔑 Chaves) faz no lugar, na hora. O cliente não fica mais recebendo "não entendi, manda em texto".
- **🩺 Diagnóstico** do WhatsApp agora testa também **Ler imagem (print)** e **Ouvir áudio**, diz por onde passou (normal ou reserva, e por que o normal falhou) e mostra a **última falha com mídia de cliente** (baixar do WhatsApp, converter, ouvir ou ver).
- **🔐 Canva (e Picsart) pelo painel**: 🧠 Cérebro → 🔑 Chaves e conexões → **Trocar de conta / equipe** (ou **Sair da conta**). Confirme com a senha do painel ou o código do Telegram, abra o link, escolha a **equipe** no Canva, **Permitir**, copie o endereço da página final (erro de "localhost" é normal), cole e **✅ Concluir**. Sem terminal.

## Jarvis 1.83: 📡 agente do Xtream UI (vigia + diagnóstico no atendimento)

**O que faz** (só LÊ o servidor; não reinicia nem altera nada):
- **Vigia** a cada 5 min (ajustável) os servidores de streaming e os canais ao vivo, com a mesma regra de status do painel do Xtream UI: no ar, iniciando, caído, parado, sob demanda. Canal que estava no ar e cai (2 verificações seguidas) → aviso no Telegram/WhatsApp; quando volta → aviso também. Servidor sem sinal há mais de 6 min → aviso.
- **Atendimento**: quando o cliente reclama no WhatsApp ("travando", "canal fora", "não carrega"), o robô confere na hora:
  - linha do cliente: existe? vencida? bloqueada? todas as telas em uso?
  - o canal que ele citou e o servidor;
  - quantos clientes reclamaram nos últimos 30 min.
  Problema **geral** → te avisa e diz ao cliente que a equipe já está resolvendo. Só **do cliente** → orientação certa (renovar, fechar outros aparelhos, reiniciar app/roteador). Muitas reclamações com tudo "no ar" → "possível geral" (vale conferir a fonte).
- O Jarvis e o Reginaldo também consultam: `jarvis-xtream situacao | linha <login> | canal <nome> | diagnostico <login> [canal]`.

**Configurar (uma vez):**
1. No servidor do Xtream UI, crie um usuário do MySQL **só de leitura e só com as colunas necessárias** (sem senhas de clientes, IPs nem links de origem):
   ```sql
   CREATE USER 'jarvis_leitura'@'127.0.0.1' IDENTIFIED BY 'troque-por-uma-senha-forte';
   GRANT SELECT (id, type, stream_display_name, direct_source) ON xtream_iptvpro.streams TO 'jarvis_leitura'@'127.0.0.1';
   GRANT SELECT (stream_id, server_id, pid, monitor_pid, stream_status, on_demand, stream_started) ON xtream_iptvpro.streams_sys TO 'jarvis_leitura'@'127.0.0.1';
   GRANT SELECT (id, server_name, status, last_check_ago) ON xtream_iptvpro.streaming_servers TO 'jarvis_leitura'@'127.0.0.1';
   GRANT SELECT (user_id, stream_id) ON xtream_iptvpro.user_activity_now TO 'jarvis_leitura'@'127.0.0.1';
   GRANT SELECT (id, username, exp_date, enabled, admin_enabled, max_connections, is_trial) ON xtream_iptvpro.users TO 'jarvis_leitura'@'127.0.0.1';
   FLUSH PRIVILEGES;
   ```
   (o MySQL do Xtream UI costuma ficar na porta **7999**; confira no seu servidor.)
2. Na VPS: `cd ~/jarvis/container && ./servidores-configurar.sh` → cadastre o servidor como **produção**, com o banco `xtream_iptvpro`, porta 7999, usuário `jarvis_leitura` (acesso pelo túnel SSH).
3. No painel: **🧠 Cérebro → 📡 Xtream UI** → escolha o servidor, marque **Vigiar e usar no atendimento**, **💾 Salvar** e **🧪 Conferir agora**. Use **🔍 Simular uma reclamação** para ver o que o robô responderia.

## Jarvis 1.82: 📤 kit de publicação no YouTube

- No 🎬 Estúdio, na etapa **Título, descrição e thumbnail** (Paulo), apareceu **📤 PUBLICAR NO YOUTUBE**: baixar o vídeo final e a thumbnail, títulos/descrição/tags/comentário fixado com **📋 Copiar**, o que marcar (para crianças; conteúdo alterado ou sintético) e o botão **▶ Abrir o YouTube Studio**.
- Depois de publicar, cole o link e toque **✅ Publicado**: fica guardado na produção e o aviso vai para o Telegram/Reginaldo.
- O Paulo agora entrega também o `publicacao.json` (os campos do kit). Produção que já passou dessa etapa: toque **🧾 Pedir o kit ao Paulo**.
- Por que não sobe direto pela API: o YouTube trava como **privado** (sem recurso) todo vídeo enviado por projeto de API não auditado. Envio direto só depois da auditoria do Google.

## Jarvis 1.81.1: botão do prompt do agente mais visível

- No 🎬 Estúdio YouTube, o botão que abre o prompt de cada agente (era só um ⚙️ ao lado do nome, no topo da conversa) agora se chama **⚙️ Prompt e instruções**.

## Jarvis 1.81: 🔑 várias contas do Gemini (reserva automática)

- Em **🔑 Chaves** apareceram **Google Gemini · conta 2, 3 e 4 (reserva)**. Cole a chave de cada outra conta Google (gerada em aistudio.google.com/apikey logado nela) e use **Testar**.
- Quando a conta em uso bate o limite (429, cota, créditos), o Jarvis passa sozinho para a próxima e tenta de novo, na hora. A que bateu "descansa": 2 min se o limite é por minuto, até a virada da cota diária do Google (por volta das 5h de Brasília) se é por dia, e 1 h nos outros casos. Depois volta a ser a primeira.
- Vale para tudo do Gemini que gera mídia: imagem (Nano Banana), arte do banner, vídeo dos jogos e clipes do Estúdio. Um vídeo em andamento termina na mesma conta em que começou, e **editar um clipe** usa a conta que fez o clipe (o Google só deixa assim).
- Em 🔑 Chaves, a conta no limite mostra "⏸ no limite até…". O aviso de falha só chega quando **todas** as contas batem o limite.

## Jarvis 1.80: 🤖 camisa 10 automático no banner (ou um modelo no lugar)

- Ao gerar o banner, para cada time do jogo principal **sem foto cadastrada**, o Jarvis sozinho: acha quem veste a 10 (elenco da ESPN) e procura uma foto dele com licença livre (Wikimedia Commons). Só aceita foto cujo arquivo tenha o sobrenome do jogador, para não pegar outra pessoa. A foto achada fica guardada para os próximos dias.
- **Não achou?** Entra um **modelo**: jogador fictício gerado pela IA, com o uniforme do time, de perfil e virado para o adversário, marcado "Ilustração (IA)" na capa. O modelo vale só para aquele dia.
- Se não achou, ele tenta de novo depois de 7 dias (ou na hora, se você tirar o time da lista com ✕).
- Liga/desliga em **⚽ Jogos → ⭐ Banner → 🤖 Automático** (vem ligado). Foto que você escolher ou mandar tem prioridade.

## Jarvis 1.79: 📷 o Jarvis acha a foto do jogador + 🎨 prompt da arte

- A seção **⭐ Banner: jogadores (foto real) e 🎨 prompt da arte** agora fica **no topo** da janela ⚽ Jogos (antes estava lá embaixo).
- **📷 Achar foto**: depois do **🔎 Quem é o 10?**, o Jarvis procura fotos do jogador no **Wikimedia Commons** e mostra só as de **licença livre** que permitem recorte (CC BY, CC BY-SA, CC0, domínio público; ficam de fora as "NC" e "ND"). Você toca em **✅ Usar esta** e pronto. O crédito (autor/licença) sai pequeno na capa, como a licença exige.
- Fotos com fundo agora entram com uma **vinheta oval**, sem o "retângulo".
- **🎨 Prompt da arte**: escreva o que quer a mais no fundo (estádio, clima, cores). Vale para a arte normal e para o estádio da capa. A IA continua sem desenhar pessoas reais nem logos.

## Jarvis 1.78: ⭐ destaques com foto real no banner dos jogos

- **⚽ Jogos → ⭐ Destaques (foto real)**: por time, cadastre o jogador (o camisa 10, por padrão) e **a foto que você mandar** (de preferência PNG sem fundo, da cintura para cima). A **origem/licença da foto é obrigatória**. O botão **🔎 Quem é o 10?** procura no elenco da ESPN só o **nome**; a foto é sempre você que manda.
- Quando os **dois** times do 1º jogo têm foto, a IA gera **só o estádio, sem pessoas**, e o banner ganha uma **capa** (1ª imagem): mandante à esquerda, visitante à direita, virados um para o outro, e embaixo o jogo, a hora e o canal. As outras páginas usam o mesmo estádio.
- A foto não é alterada além de recorte, tamanho, **espelhar** (se você marcar) e a fusão com o fundo. **A IA nunca desenha o rosto de um jogador real.**
- A capa **não vai para o Instagram** (só canal/WhatsApp/Telegram). Sem foto de um dos dois times, ou com a opção desligada, o banner sai como antes.

## Jarvis 1.77: 🧰 central de ferramentas (sem improviso e sem "limite" inventado)

- **🧠 Cérebro › 🧰 Ferramentas.**
  - Para cada tipo de trabalho (imagem/ilustração, vídeo com IA, voz, texto na arte/layout) você escolhe a ordem das
    ferramentas: ChatGPT imagem, Gemini (Nano Banana), Cloudflare FLUX, Gemini Omni, ChatGPT vídeo, animar, ElevenLabs,
    voz grátis, HTML.
  - Você também liga e desliga cada uma e marca **estrito**: se todas falharem, o agente para e te avisa, em vez de
    entregar algo improvisado.
  - Há um campo para outras ferramentas que você tem e quando usar (ex.: Canva).
- **Erro real, com data, para cada ferramenta.** O sistema separa os tipos de falha: limite/cota, sem crédito, chave
  inválida, conteúdo recusado e instável. Há um botão 🧪 Testar com geração real.
- **Aviso quando uma ferramenta falha:** pelo WhatsApp (Reginaldo) ou Telegram, no máximo um a cada 2 h por
  ferramenta, com a causa e onde resolver (chave, crédito, plano).
- **Os agentes recebem no prompt a sua ordem e o estado atual de cada ferramenta**: YouTube, Jarvis e Reginaldo.
  Ficam proibidos de inventar limite e de fazer mascote, personagem ou ilustração "na mão" (Pillow/SVG/HTML).
- **`jarvis-imagem "…" --saida arq.png [--transparente] [--ref img]`** é o caminho único para imagem: segue a sua
  ordem, cai para a próxima se uma falhar, registra e avisa. `--transparente` gera PNG com fundo transparente no
  ChatGPT (bom para mascote e recortes).
- Vídeo (clipes) e ElevenLabs também registram falhas e avisam. Na voz, a narração segue com a voz grátis.

## Jarvis 1.76: gerente de produção, mudanças em cascata, prompts de todos os agentes e sala do YouTube

- **🧭 Marcos, gerente de produção** (fixo na equipe do Estúdio).
  - É com ele que você fala sobre qualquer vídeo: ele quebra em tarefas, passa a quem é de direito, acompanha, cobra
    coerência e te resume.
  - O Reginaldo também manda as demandas do YouTube para ele.
- **Mudanças em cascata.**
  - Quando uma etapa que já tinha andado é refeita (ex.: você mandou o Bruno mudar o layout), as etapas que dependem
    dela (storyboard, artes, prova, vídeo final…) ficam marcadas **⚠ desatualizada**.
  - O Marcos recebe a lista e decide, uma a uma: **readequar**, com a instrução exata, ou "não precisa".
  - Os agentes também avisam quando mudam algo que os outros usam (`jarvis-youtube mudanca`).
  - Você não precisa mais falar com um por um. Se preferir decidir, a etapa mostra "🔄 Readequar agora" e "✔ Não
    precisa mudar".
- **🧩 Agentes e prompts** (🧠 Cérebro): o papel completo de Juliana, Reginaldo e ChatGPT fica editável, mais
  instruções suas para cada um e para o Jarvis. O Jarvis só recebe instruções extras; o núcleo e as regras de
  segurança dele não mudam. Também tem "✨ Jarvis escreve" com proposta para revisar, versões guardadas e aviso no
  Telegram quando um papel muda. A equipe do YouTube continua no ⚙️ do Estúdio.
- **Escritório:** sala própria **🎬 Estúdio YouTube**, com uma mesa por pessoa da equipe, mostrando quem trabalha, quem
  espera aprovação, quem tem pergunta e quem precisa readequar. A sobreposição era uma mesa "youtube" duplicada, que
  foi removida.

## Jarvis 1.75: agentes configuráveis, aprendizados e identidade do canal (o fim do layout reinventado)

- **Papel completo editável por agente** (⚙️ no Estúdio).
  - Você reescreve o prompt inteiro de cada um, não só acrescenta instruções.
  - "↺ voltar ao padrão" desfaz; as últimas 10 versões ficam guardadas.
- **✨ O Jarvis escreve o papel.**
  - Você diz o que quer melhorar; ele lê o papel atual, suas instruções, os aprendizados e os ajustes que você já
    pediu, e escreve um papel com processo passo a passo, checklist e critérios objetivos (px, contraste, tempo).
  - Fica como proposta: você revisa e aplica.
- **Aprendizados que não se perdem.**
  - Todo "✏️ pedir ajuste" vira uma lição guardada para o agente daquela etapa e entra no prompt dele em todas as
    próximas produções. Antes, cada vídeo começava do zero.
  - Você pode editar as lições no ⚙️.
- **🎨 Identidade do canal** (botão no topo do Estúdio).
  - Regras (cores, fontes, tamanhos, o que nunca fazer), referências de canais que você gosta, logos e fontes.
  - Na etapa de layout, **⭐ Tornar padrão do canal** guarda o layout aprovado (layout.md, modelo, quadros, peças).
  - Bruno, Larissa, Diego, Helena e Paulo recebem tudo isso no prompt e partem daí, sem reinventar.
- **Ferramentas de design:**
  - `jarvis-youtube fonte "Anton"` baixa fontes de verdade do Google Fonts para a identidade.
  - `jarvis-youtube criticar arte.png --contra layout.md`: um "diretor de arte de fora" (ChatGPT com visão) dá nota e
    lista correções, olhando também a arte no tamanho de celular.
  - É obrigatório criticar, corrigir e só mostrar a arte com nota 8 ou mais (até 3 rodadas).

## Jarvis 1.74: Larissa, a designer da equipe, e o Reginaldo tocando as demandas com ela

- **🖌️ Larissa, designer** (fixa na equipe do 🎬 Estúdio; nome e instruções editáveis).
  - Faz thumbnails (3 opções), peças do vídeo (abertura, lower thirds com fundo transparente, cards, molduras,
    encerramento), banner e avatar do canal e artes avulsas.
  - O texto vai sempre em HTML, nítido; fundos e ilustrações vêm do ChatGPT.
  - Mostra as opções com prévia e entrega um artes.md dizendo onde entra cada peça.
  - Ajuda o Bruno no layout: ele decide a direção e ela executa.
- **Etapa nova "Artes: thumbnail e peças"** (da Larissa).
  - Começa quando o layout é aprovado, junto com o storyboard.
  - A prova de montagem espera storyboard, narração e artes.
  - O Diego monta com as peças dela, sem redesenhar.
  - Produções antigas ganham a etapa (▶ para começar).
- **O Reginaldo desenvolve as demandas com a equipe.**
  - Quando ele fala com alguém do Estúdio, a resposta volta para ele ([RESPOSTA DA EQUIPE]).
  - Ele confere, pede ajuste, combina com outro colega e leva a você o resultado ou a decisão.
  - Arte avulsa (post, banner, convite, logo) ele pede direto à Larissa.
  - Ele também pode contratar alguém para a equipe quando você pedir.

## Jarvis 1.73: Reginaldo vira o seu chefe de gabinete

- **Ele sabe o que está acontecendo.** Cada mensagem para o Reginaldo leva um **panorama** montado na hora: quem da
  equipe do YouTube está trabalhando, cada produção e o que espera você, projetos do Jarvis rodando, as missões dele,
  ChatGPT, Instagram, servidores e os últimos avisos mandados a você. Ele também atualiza no meio da conversa com
  `jarvis-pessoal panorama`. Foi instruído a nunca negar algo sem conferir o panorama.
- **Ponte com o Estúdio YouTube.** Os avisos do Estúdio (entregas, dúvidas, com as imagens de prévia) agora chegam
  no seu WhatsApp pelo Reginaldo. Você responde a ele "aprova o layout", "pede pra Camila encurtar o gancho", e ele
  aprova, pede ajuste, inicia etapa ou fala com o agente. Só ele e o Jarvis podem aprovar por você: os agentes do
  Estúdio, não. O canal é configurável: WhatsApp (padrão), Telegram ou ambos.
- **Tocar projetos.** "Pede ao Jarvis no projeto X para…" → ele passa ao Jarvis, o resultado volta para ele, e ele
  decide o próximo passo ou te chama.
- **Missões.** "Toca a produção X: aprova o que seguir o briefing e só me chama se precisar decidir algo novo."
  - Ele registra a missão e acompanha o alvo (a produção é verificada a cada 2 minutos).
  - Ele segue as suas instruções e te chama só para decisão não prevista, problema ou conclusão.
  - As missões aparecem no painel, com botões para pausar e concluir.
- **Consultores:**
  - **Hermes**: pesquisa e análise.
  - **DeepSeek**.
  - **Ollama**: roda na própria VPS; é o único usado para assunto pessoal.
  - Conselho: todos opinam juntos.
- **Conversa com ele no painel** (🧠 Cérebro › Reginaldo): chat, missões e "👁 o que o Reginaldo vê agora".
- **Nada se perde quando ele está ocupado.** As mensagens entram numa fila e são respondidas na ordem; antes a
  segunda mensagem era descartada.
- A família (esposa, grupo) continua falando com ele, mas **não** mexe em projetos, missões nem no Estúdio. Isso é
  bloqueado no sistema, não só na instrução.

## Jarvis 1.72: mande arquivos para a equipe do YouTube

- Na conversa com qualquer agente do 🎬 Estúdio, use **📎 Arquivos**, ou arraste os arquivos para a conversa.
  - Aceita efeitos sonoros, trilha, voz gravada, vídeos, imagens, fontes, .zip, PDF e texto, até 800 MB cada, com
    barra de progresso.
  - Os arquivos vão para `producoes/<id>/recebidos/` da produção escolhida na conversa.
  - Um .zip é aberto sozinho ao lado, com proteção contra arquivos que tentam sair da pasta.
  - O agente recebe a lista com o caminho de cada arquivo junto da mensagem.
  - Na conversa, os arquivos aparecem com player.
- Os agentes foram instruídos a usar os seus arquivos em vez de gerar substitutos e a dizer onde cada um entrou.
  O áudio passa por: normalização final em -16 LUFS, efeitos posicionados no tempo e trilha abaixo da voz. Depois
  eles mostram o resultado com uma prévia.

## Jarvis 1.71.1: Estúdio resiste ao gateway instável

- Quando o gateway do Claude devolve uma página HTML (Cloudflare, limite, fora do ar) em vez da API, o pedido não se
  perde:
  - o Estúdio tenta de novo sozinho em 1, 2 e 3 minutos;
  - passa 20 minutos com um agente por vez;
  - avisa no Telegram uma vez;
  - mostra no topo da página "⏸ gateway instável".

## Jarvis 1.71: equipe trabalhando em paralelo e ChatGPT pelo gateway do Claude

- **Vários agentes ao mesmo tempo no 🎬 Estúdio** (padrão 3; ajuste de 1 a 6 em "⚡ ao mesmo tempo", no topo).
  - Cada agente tem uma sessão por produção. Então o Bruno pode fazer o layout do vídeo A enquanto a Camila escreve o
    roteiro do B e o Rafael faz o briefing do C.
  - Na mesma produção, o mesmo agente faz uma coisa por vez.
- **Etapas que não dependem uma da outra andam juntas.**
  - Aprovou o briefing: roteiro (Camila) e layout (Bruno) começam juntos.
  - Aprovou o roteiro: a narração (Lúcia) começa.
  - Com roteiro e layout aprovados: storyboard (Bruno) e publicação/SEO (Paulo).
  - A prova de montagem espera storyboard e narração. Depois vêm o vídeo final e a revisão.
  - Cada agente sabe quem está trabalhando junto com ele e combina pelo `pedir`.
- **Mais rápido gasta mais memória:** cada agente rodando é uma sessão do Claude, uns 300 MB. Na VPS de 3,8 GB, 3
  ao mesmo tempo é o equilíbrio. Se o painel ficar lento, baixe para 2.
- O Jarvis principal já rodava projetos diferentes ao mesmo tempo (cada projeto tem a sua execução); isso continua.
- **🎨 ChatGPT pelo gateway do Claude:** em 🎨 ChatGPT › ⚙️, ligue "🔗 Usar o gateway do Claude". Ele usa o mesmo
  endereço e a mesma chave do Claude (.env.claude), sem cadastrar nada. Escolha um modelo GPT em 📋 e teste. A chave
  do Claude só vai para o próprio gateway do Claude. Desligando, volta para endereço e chave próprios, se houver. O
  ajudante de texto "chatgpt" segue a mesma escolha.

## Jarvis 1.70: 🎥 clipes com IA no Estúdio (o "Flow" dentro do painel), sem limite de gasto

- **Clipes com IA em cada produção** (seção 🎥 no Estúdio):
  - você descreve o movimento (câmera, luz, clima) e pode escolher uma imagem da produção como primeiro quadro;
  - o clipe aparece com player; ✏️ **Editar** muda só o que você pedir no clipe pronto ("câmera mais lenta",
    "noite"), como no Flow; 🔁 Refazer gera de novo com o mesmo pedido;
  - também chega como prévia na conversa e no Telegram.
- **Motor:** Gemini Omni pela sua chave do Gemini (a mesma família de modelos do Google Flow, que não tem API
  própria). Tenta o **Omni 1.2 Flash** (até 15 s) e cai sozinho para o 1.1 se a conta ainda não tiver o 1.2. Dá para
  trocar para o **ChatGPT** (modelo de vídeo do seu gateway). Resolução de 360p a 4K.
- **A equipe usa sozinha:** `jarvis-youtube clipe "…" --quadro storyboard/cena-03.png` e `jarvis-youtube clipe-editar`.
  O Bruno marca no storyboard as cenas com movimento; o Diego gera o clipe a partir do quadro da cena e põe o texto
  do modelo HTML por cima, para o texto ficar nítido e certo.
- **Sem limite de gasto**, como você pediu: o limite do vídeo dos jogos foi zerado uma vez (0 = sem limite; dá para
  pôr um de novo no painel se quiser). O Estúdio só mostra uma estimativa do mês, para acompanhar.
- O vídeo dos jogos também passou a usar o Omni 1.2 (cai para o 1.1 se precisar).

## Jarvis 1.69: prévias da equipe e storyboard em fluxo

- **Prévias na hora:** qualquer agente agora mostra imagem, vídeo, áudio ou o modelo de layout com `jarvis-youtube
  previa arquivo… --texto "…"`. Aparece na conversa com ele, no Estúdio, já com as imagens e o player, e chega no
  seu Telegram. As instruções proíbem o "veja o arquivo X" sem mandar a prévia.
- **Modelo HTML ao vivo:** o `modelo.html` aparece como página, em escala, sem nenhum script rodando. Também vira um
  PNG de prévia sozinho, no Chromium, igual ao vídeo.
- **Arquivos de qualquer pasta do /workspace** entram na entrega ou na prévia: são copiados para a produção. Antes,
  arquivos fora da pasta sumiam sem aviso; agora o agente e você veem o que não entrou e por quê.
- **Etapa nova, Storyboard** (Bruno, depois do layout): o fluxo do vídeo cena por cena. Cada cena tem quadro, tempo,
  texto na tela, narração, visual e transição, com setas entre elas. Você comenta cena por cena (💬) e manda tudo
  junto num ajuste. O Diego só monta depois do storyboard aprovado. Produções antigas ganham a etapa sozinhas.
- Entregas com imagem ou vídeo também chegam como álbum no Telegram.

## Jarvis 1.68: 🎬 Estúdio YouTube (equipe com nome, etapas e aprovação)

Página própria: **/youtube** (botão no 🧠 Cérebro, atalho do app no celular e link no 📈 Estrategista).

**Equipe com nome**, e você fala direto com cada um, pela página ou pelo Jarvis ("Jarvis, fala com o Bruno…"):
- 📈 **Rafael**: estrategista e chefe da equipe. É o Estrategista de antes, com o mesmo plano e o mesmo histórico.
- ✍️ **Camila**: roteiro.
- 🎨 **Bruno**: layout e identidade visual.
- 🎙️ **Lúcia**: narração.
- 🎬 **Diego**: montagem.
- 🔎 **Helena**: revisão de qualidade.
- 🚀 **Paulo**: título, descrição e thumbnail.

Nomes, cargos, emoji, cor e instruções suas são editáveis (⚙️). Você e o Rafael podem **contratar** gente nova (ex.:
especialista em thumbnails).

**Produções em 8 etapas.** Nenhuma anda sem você aprovar:
1. Briefing
2. Roteiro
3. **Layout**: layout.md, modelo HTML, 3 a 5 quadros de prova com o texto real e a thumbnail
4. Narração
5. **Prova de montagem**: 10 a 15 s no layout aprovado
6. Vídeo final
7. Revisão: compara quadros do vídeo com o layout aprovado
8. Publicação

Em cada etapa você vê as entregas (imagens, áudio, vídeo, texto) e escolhe ✅ Aprovar e seguir ou ✏️ Pedir ajuste com
um comentário. O Telegram avisa quando alguém entrega ou tem uma dúvida.

**Para o layout não ficar feio de novo:** o mesmo modelo HTML/CSS que gera os quadros de prova é o que gera as cenas
do vídeo (`jarvis-youtube quadro`, Chromium). Assim o vídeo sai igual ao que você aprovou. A imagem gerada vai sem
texto; o texto vem do HTML, nítido. Fontes novas na imagem: Roboto, Lato, Open Sans e Noto.

**Ferramentas da equipe:**
- `jarvis-youtube quadro` (HTML → PNG)
- `quadros` (tira quadros do vídeo para conferir)
- `narrar` (narração longa, ElevenLabs ou voz grátis, sem o corte de 900 caracteres)
- `entregar`, `pedir`, `contratar`, `status`

Os agentes rodam **um por vez** (fila), para não pesar na VPS. Os arquivos ficam em
`/workspace/.jarvis-kb/youtube/producoes/<id>/`. O que já existia em `youtube/videos` aparece na página em "Arquivos
feitos antes".

Atualizar: `cd ~/jarvis/container && git pull && docker compose build && docker compose --profile web --profile
telegram up -d --force-recreate jarvisweb telegram`.

## Jarvis 1.67.3: código no Telegram para confirmar trocas

- Para trocar chave, endereço do gateway ou token (🎨 ChatGPT, 📸 Instagram, 🔑 Chaves), em vez da senha do painel
  você pode tocar em **📲 Código no Telegram** e digitar o código de 6 dígitos. Ele vale 10 minutos e uma vez só, e 5
  erros invalidam os códigos pendentes. A senha do painel continua valendo.

## Jarvis 1.67.2: senha de confirmação

- Os campos "senha do painel" (🎨 ChatGPT, 📸 Instagram, 🔑 Chaves) não aceitam mais o preenchimento automático do
  navegador, que podia colocar a senha do code-server ou do cofre (mesmo endereço) e dar "senha incorreta".
- Espaço no começo ou no fim (teclado do celular) é ignorado. Os campos de chave e token não são mais tratados como
  senha pelo navegador.

## Jarvis 1.67.1: chave do ChatGPT

- O 🎨 ChatGPT agora diz **por que** está sem chave: desligada no painel (endereço trocado sem a chave), salva com
  outro nome no .env, ou nenhuma.
- Aceita chaves de gateway com qualquer caractere visível (antes, algumas eram recusadas).
- A chave é conferida antes de salvar o resto: se for recusada, nada muda e o erro aparece em destaque.

## Jarvis 1.67: ChatGPT (imagem e vídeo) e Instagram

**🎨 ChatGPT, diretor de arte** (🧠 Cérebro › 🎨 ChatGPT, atalho `/#chatgpt`)
- Tudo pelo painel, sem terminal. Em ⚙️ Configuração você define:
  - endereço do gateway (vazio = `https://api.openai.com/v1`);
  - chave;
  - modelos de texto, imagem e vídeo (📋 busca a lista do próprio gateway);
  - qualidade e duração.
- Trocar endereço ou chave pede a senha do painel e avisa no Telegram. Trocar só o endereço **apaga a chave salva**
  (cole junto): assim ninguém desvia a chave para outro servidor.
- O agente conversa com você e cria sozinho com as ferramentas:
  - imagem nova (`/images/generations`) ou edição a partir da galeria (`/images/edits`);
  - vídeo com IA (`/videos` do gateway);
  - 🎞 animar uma imagem (vídeo grátis com zoom, pelo ffmpeg).
- A API de vídeos da própria OpenAI (Sora 2) foi desligada em 24/09/2026. Vídeo com IA só sai se o **seu gateway**
  tiver um modelo de vídeo; sem isso, use Animar.
- Galeria em `/workspace/.jarvis-kb/chatgpt`: ver, baixar, mandar no Telegram, animar, apagar e 📸 publicar no
  Instagram (2 a 10 itens viram carrossel).
- Pelo Jarvis: "Jarvis, pede ao ChatGPT uma arte para…". Ele usa `jarvis-gpt imagem|video|animar|pedir|galeria`.
- ⚽ Jogos: novo "Quem desenha a arte" (Gemini ou ChatGPT, que cai para o Gemini se falhar). O fundo em vídeo pode
  ser "ChatGPT", e esse não conta no limite de US$.
- O ChatGPT também virou **ajudante de texto** (o primeiro da fila, plano ilimitado), com a mesma proteção de dados
  dos outros.
- Regras: sem pessoas reais, escudos/logos oficiais ou personagens com direitos autorais.

**📸 Instagram** (🧠 Cérebro › 📸 Instagram, atalho `/#instagram`)
- API oficial com login do Instagram. Conta **profissional**, sem Página do Facebook. Limite da Meta: 100
  publicações por 24 h.
- Para ligar:
  1. Converta a conta em profissional, de preferência Comercial (Stories só funcionam nesse tipo).
  2. No app da Meta, em Instagram › Configuração da API com login do Instagram, clique em **Gerar token** e cole no
     painel. O token vale 60 dias e o Jarvis renova sozinho a cada 20 dias (avisa no Telegram se não conseguir).
  3. Na VPS: `cd ~/jarvis/container && sudo ./instagram-configurar.sh`. Isso liga o **Tailscale Funnel na porta
     10000** só para o servidor de mídia (porta 8092), que entrega arquivos com link aleatório que vence em 3 h; o
     resto responde 404. O painel, o code-server e o cofre continuam fechados. Depois use 🧪 Testar de fora.
- Jogos do dia: "Publicar sozinho" põe o banner no feed (4:5, com fundo desfocado; carrossel se tiver várias
  páginas) e o vídeo vertical como **Reels**, uma vez por dia. A legenda é editável e usa `{dia}` e `{lista}`.
- Tudo que é feito com IA sai com o selo **Informações de IA** (`is_ai_generated`).
- Link na legenda não é clicável: para as ofertas (grupo de benefícios, próxima etapa) vamos usar "link na bio".
- Pelo Jarvis: `jarvis-instagram publicar arquivo… --legenda "…"` e `jarvis-instagram jogos`. Ele só publica quando
  você pede ou com a rotina ligada.
- Mesas novas no 🏢 Escritório: ChatGPT e Instagram.

Atualizar: `cd ~/jarvis/container && git pull && docker compose build && docker compose --profile web --profile
telegram up -d --force-recreate jarvisweb telegram` (o `docker compose` recria o painel com a porta 8092 nova).

## Jarvis 1.66: Estrategista do canal (YouTube)

- Agente novo, com sessão e memória próprias: planeja com você o canal novo do YouTube, uma etapa por vez
  (descoberta → nome e posicionamento → criação e configuração → linha editorial e calendário → lançamento → métricas).
  Pesquisa as regras atuais do YouTube na web antes de afirmar, confere se o @ está livre e conhece o que o Jarvis já
  produz (jogos do dia, filmes com TMDB, narração) e os limites (sem cortes de jogos/filmes).
- 🧠 Cérebro › 📈 Estrategista do canal (atalho `/#estrategista`): conversa, **Passo a passo** (marque o que fez),
  **Plano** e **Decisões**, que ele mantém atualizados. Pelo Jarvis: "Jarvis, pergunta ao estrategista…" (responde no
  painel e no Telegram).
- Mesa nova no 🏢 Escritório. O "Canal do YouTube" (publicar e medir) entra quando o canal existir.

## Jarvis 1.65.1: build do cofre

A imagem do cofre falhava ao instalar o navegador (`libatomic.so.1` faltando). Corrigido; o build agora é em etapas
(se algo falhar, não refaz tudo). `docker compose --profile cofre build cofre && docker compose --profile cofre up -d cofre`

## Jarvis 1.65: o painel vira app no celular

- No celular (Chrome no Android; Safari no iPhone), abra o painel pelo Tailscale e escolha **Instalar app** /
  **Adicionar à tela inicial**. Abre em tela cheia, com ícone próprio.
- Toque e segure o ícone: atalhos para **Reginaldo**, **Servidores** e **Escritório**.
- **Compartilhar** (Android): na galeria, no navegador ou em qualquer app › Compartilhar › Jarvis. A foto/vídeo/PDF/link
  chega no painel já anexado, com o texto pronto; é só escrever o pedido ("Reginaldo, quanto custa esse tênis?") e enviar.
- Sem conexão (Tailscale desligado), mostra um aviso em vez de página quebrada. Nada da API fica guardado no celular.

## Jarvis 1.64: login em portais pelo cofre

- Cadastre o portal no cofre (pasta **Portais**): usuário, senha, o endereço da página de login e, se tiver,
  o código 2FA (campo "Autenticação TOTP" do Bitwarden). Opcional: campo personalizado `dominios` (outros domínios do portal).
- O **navegador do cofre** (dentro do contêiner do cofre) entra sozinho, inclusive login em duas telas e 2FA, e
  entrega ao agente só o texto da página e a lista de botões/campos. O agente nunca vê nem digita senha, não roda
  JavaScript e só navega nos domínios do portal. O login fica salvo por portal.
- Botão de pagar, transferir, PIX, excluir, finalizar compra… vira pedido de código ao dono ("ok 123456").
- Arquivos baixados vão para a pasta do Reginaldo (`pessoal/downloads`). Captcha: o agente para e te chama.
- Use nos roteiros: "entrar no Portal Fornecedor e baixar o relatório do mês".
- Atualize o cofre: `docker compose --profile cofre build cofre && docker compose --profile cofre up -d cofre`
  (a imagem ganhou o Chromium; o navegador só abre quando usado e fecha sozinho após 10 min).

## Jarvis 1.63: agente de servidores (saúde, alertas e investigação)

- Mesa nova no 🏢 Escritório: **Servidores**. A cada 15 min confere, só lendo (passa até na regra de produção):
  disco, memória, carga por núcleo, serviços com falha, contêineres parados/unhealthy de cada servidor do
  `jarvis-servidor`, a própria VPS do Jarvis e os sites que você cadastrar (fora do ar, lentidão, SSL vencendo).
- Avisa no Telegram e no WhatsApp só quando muda (problema novo, resolvido, ou o mesmo há mais de 6 h) e manda um
  resumo diário (08:00, ajustável).
- 🧠 Cérebro › 🛠 Servidores e sites (atalho `/#servidores`): resultado, "Verificar agora", sites, limites, ignorados.
- "Jarvis, investiga o problema do <servidor>": ele lê logs e explica; em homologação corrige com backup; em produção
  te entrega os comandos. Também: `jarvis-servidor saude [srv]`.

## Jarvis 1.62: Reginaldo pesquisa, anota e mostra tudo no painel

- **Pesquisa**: mande uma foto (ex.: um tênis) e peça "onde vende e quanto custa?" ou faça uma pergunta. Ele vê a foto
  de verdade (fica salva para ele), pesquisa na internet e traz lojas do Brasil, preço, link e características.
- **Anotações**: "Reginaldo, anota que…", "guarda isso", "o que eu anotei sobre…". Toda pesquisa com resultado também
  vira anotação (#pesquisa), com a foto e os links.
- **Ver tudo**: 🧠 Cérebro › 🧑‍💼 Reginaldo › 📝 Anotações e pesquisas (busca, filtro, fotos, links). Atalho direto:
  `https://<seu-painel>:8090/#reginaldo` (salve na tela inicial do celular). No 🏢 Escritório, a mesa do Reginaldo
  também tem o botão.

## Jarvis 1.61.2: vídeo de filme com trailer usa pouca memória

O corte do trailer decodificava os 6 trechos ao mesmo tempo e, com o limite de memória do painel, o sistema encerrava
o ffmpeg ("não consegui cortar o trailer:" sem detalhe). Agora corta um trecho por vez e junta sem recodificar
(~360 MB no teste com trailer 1080p). Se o sistema ainda encerrar um processo, a mensagem diz que foi falta de memória.

## Jarvis 1.61.1: número certo na configuração do agente

- O "oi de teste" agora fala como o agente escolhido (Juliana ou Reginaldo) e diz de qual número saiu.
- Se o painel pedir o número 2 e ele não estiver ligado (falta WHATSAPP2=1), aparece um erro em vez de salvar no número 1.
- O título da seção mostra qual número você está configurando.

## Jarvis 1.61: Reginaldo para a família (vocês dois e o grupo)

Em 📱 WhatsApp (número 2), com "quem responde" = **Reginaldo**:
- **Outras pessoas que falam com o Reginaldo**: ex. `5511999998888 Maria (esposa)`. Ela conversa com ele no privado.
- **Grupo do Reginaldo**: crie um grupo com vocês dois e este número, mande um "oi", toque em 🔄 e escolha o grupo.
  Opção: só responder no grupo quando chamarem "Reginaldo".
- Os clientes continuam com o robô e a Juliana. A esposa usa lista de compras, agenda e lembretes; e-mail, roteiros
  do trabalho e cofre continuam só para você. Os códigos do cofre vão só para o seu privado.

## Jarvis 1.60.1: Juliana e Reginaldo no mesmo número

Em 📱 WhatsApp (número 2) › "Quando VOCÊ escreve para este número, quem responde" › **Reginaldo**: os clientes continuam
com o robô e a Juliana; só o seu número fala com o Reginaldo. Os avisos da Juliana desse número passam a chegar só no
Telegram (para não misturar com a conversa do Reginaldo).

## Jarvis 1.60: Reginaldo, o assistente pessoal (WhatsApp 2, voz masculina)

- **Reginaldo** é um agente próprio (sessão e memória dele). O Jarvis fica um nível acima: repassa as demandas pessoais
  (`jarvis-pessoal reginaldo "…"`) e monta a estrutura que faltar; o Reginaldo executa e responde.
- **WhatsApp 2 vira o número do Reginaldo**: 📱 WhatsApp (número 2) › "Para que serve este número" › *Assistente pessoal*,
  e coloque o seu WhatsApp. Nesse modo o robô de clientes fica desligado no número 2 e só você é atendido.
  Áudio seu → resposta em áudio com voz masculina. Os códigos do cofre ("ok 123456") também chegam e são aceitos por lá.
- **Voz**: 🧠 Cérebro › 🧑‍💼 Reginaldo › Voz do Reginaldo (uma voz masculina da sua ElevenLabs ou a gratuita "Antônio").
- Passo a passo para cadastrar o e-mail (Gmail: senha de app) e conectar o Google Agenda está na mesma tela.

## Jarvis 1.59.1: cofre funciona com o Bitwarden CLI novo (só HTTPS)

O Bitwarden CLI passou a recusar endereço sem HTTPS ("Insecure URL not allowed"). O serviço do cofre agora tem uma ponte
HTTPS interna (certificado próprio, só em localhost) até o Vaultwarden. Atualize com:
`docker compose --profile cofre build cofre && docker compose --profile cofre up -d cofre`

## Jarvis 1.59: assistente pessoal + cofre de senhas (Vaultwarden)

**Cofre** (`./cofre-configurar.sh`): um Vaultwarden (o Bitwarden do seu servidor) só com os acessos que os agentes podem usar.
- Você gerencia pelo site (HTTPS pelo Tailscale, porta 9443) ou pelo app Bitwarden no celular ("auto-hospedado").
- Pastas: **Pessoal, E-mail, Portais, Google, Servidores**. O agente pessoal usa as 4 primeiras; servidores, a última.
- Só o contêiner `jarvis-cofre` lê as senhas. Os agentes pedem "entra no e-mail X" e ele entra por eles: nenhuma rota
  devolve senha, e há registro de tudo (`auditoria.log` dentro do cofre).
- O que sai para fora (enviar e-mail, apagar compromisso) vira pendência com **código de 6 dígitos** que vai só para você
  (Telegram e WhatsApp). Responda **"ok 123456"** (texto, voz, Telegram, WhatsApp ou o painel) para fazer; "cancela 123456"
  para desistir. 5 códigos errados cancelam as pendências. Assim nem um e-mail malicioso faz o agente enviar nada.

**Assistente pessoal** (mesa nova no escritório; fale com o Jarvis normalmente):
- Lista de compras: "anota leite e pão", "o que falta comprar?".
- Agenda Google: "o que tenho amanhã?", "marca dentista terça às 15h" (conecte em 🧠 Cérebro › 👤 Assistente pessoal).
- E-mail (Gmail com senha de app, e-mail da hospedagem por IMAP): ler, resumir, preparar respostas (envio com o seu código).
  Outlook/Microsoft 365 exige login próprio da Microsoft: fica para a próxima etapa.
- Roteiros do trabalho: escreva o passo a passo no painel; "executa o roteiro X". Passos com [confirmar] param e perguntam.

Ainda não: login em portais pelo cofre (próxima etapa, num navegador do servidor), Outlook e o agente de servidores.

## Jarvis 1.58: a Juliana fala com você pelo WhatsApp

Em 📱 WhatsApp → **👩‍💼 A Juliana fala com você pelo WhatsApp**: coloque o seu número e toque em "Mandar um oi de teste".
- **Avisos**: quando um cliente precisa de você (o "!" do escritório), quando o WhatsApp cai ou sai o relatório do
  treinador, ela te manda mensagem no WhatsApp (e continua avisando no Telegram).
- **Responder**: o que você escrever ou falar (áudio) nessa conversa vai para ela. Áudio seu → resposta em áudio.
  - "assume" → ela cala o robô naquela conversa; "devolve" → devolve ao robô;
  - "diz pra ele que…" → ela manda ao cliente exatamente isso (só quando você pede).
- Pode ser o seu número pessoal ou o próprio número do atendimento (aí ela fala na conversa com você mesmo).
- Essa conversa nunca é tratada como cliente.

## Jarvis 1.57: mãos livres reconhece a sua voz, modo espera/ativo e interrupção

**Sua voz** (🧠 Cérebro › 🎧 Mãos livres e reconhecimento da minha voz)
- Grave 3 frases e conclua: a partir daí só a **sua** voz aciona o Jarvis (TV, visitas e a própria voz dele são ignoradas).
- Roda no seu servidor: modelo aberto WeSpeaker (~26 MB, baixado do Hugging Face no primeiro cadastro), sem serviço externo.
- "Testar" mostra quanto a fala se parece com a sua; o limite é ajustável (o cadastro já sugere um).

**Espera e ativo**
- Em espera, só atende "Ok Jarvis, …".
- Ativo: depois de "Jarvis" sozinho, ou quando **ele te faz uma pergunta**, você tem alguns segundos (3 por padrão, ajustável)
  para começar a responder sem dizer "Jarvis". Passou o tempo, volta para a espera. Resposta sem pergunta já volta para a espera.

**Interromper**
- Enquanto ele fala: comece a falar; a voz dele abaixa na hora e, se for você, ele para e recebe a correção
  (sem voz cadastrada, diga "Jarvis, …").
- Enquanto ele trabalha num pedido: "Jarvis, para" cancela; depois é só dizer o que mudar.

## Jarvis 1.56: mãos livres (fale "Jarvis, …" sem apertar nada)

No painel, toque no **🎧** (ao lado do microfone) uma vez. A partir daí:
- Diga **"Jarvis, …"** e a demanda (ou só "Jarvis", espere o bipe e fale). Ele entende sozinho quando você terminou de falar (~1 s de silêncio).
- A resposta vem em áudio (com 🔊 em *auto*). Enquanto ele pensa e fala, o microfone fica em pausa, para não ouvir a própria voz.
- Quando ele termina de falar, a **conversa fica aberta por 45 s**: responda direto, sem dizer "Jarvis" de novo.
- **"Pode dormir"**, "tchau" ou "encerra a conversa" fecham a conversa; volta a esperar o "Jarvis".
- Bipes: subindo = estou ouvindo / entendi o pedido; descendo = dormi; grave = deu erro.
- O botão fica verde piscando com a conversa aberta, vermelho enquanto você fala e apagado enquanto ele responde.
- A tela do celular não apaga enquanto o mãos livres está ligado. Deixe a aba do Jarvis aberta.
- Só o trecho em que alguém falou vai para o servidor (transcrição local, sem serviço externo). TV ou conversa ao lado
  sem "Jarvis" é descartada; com a conversa aberta, qualquer fala vira pedido, então feche com "pode dormir" se for sair.
- Precisa de HTTPS (o endereço do Tailscale) ou localhost, como o microfone normal.

## Jarvis 1.55.1: VPS com pouca memória

- `telegram` e `jarvisweb` aceitam limite de memória no `.env` (`JARVIS_MEM_TELEGRAM`, `JARVIS_MEM_WEB`).
  Com limite menor que a memória da VPS, um vídeo grande demais é encerrado sozinho em vez de travar o servidor inteiro.
- VPS de 4 GB sem swap: crie 4 GB de swap e use `JARVIS_MEM_WEB=1500m`, `JARVIS_MEM_TELEGRAM=1200m`, `JARVIS_CPUS_VIDEO=2`.

## Jarvis 1.55: escritório com bonequinhos + vídeo não trava mais a VPS

**🏢 Escritório** (botão no painel ou `/escritorio`): planta em pixel art onde cada agente é um funcionário na mesa.
- Quem está trabalhando digita, a tela acende e aparece o balão; quem está livre às vezes vai tomar café na copa.
  Quando o Jarvis passa um trabalho, uma folha 📄 voa da mesa dele para a do agente. `!` amarelo = precisa de você
  (ex.: cliente esperando no WhatsApp).
- Os status são reais: projetos rodando, agentes do time de dev, Juliana (WhatsApp), jogos, filmes, rotinas do n8n,
  Hermes, DeepSeek e Ollama.
- **＋ Nova mesa**: crie setores/funções novos (ex.: "Grupo de benefícios"). Entram como **vaga** (pontilhado amarelo),
  com anotações do que vão fazer; viram agente de verdade quando você pedir ao Jarvis. Já vêm vagas sugeridas
  (YouTube, conversão, redes sociais, tráfego pago, e-mail), que dá para renomear ou apagar.
- Fica salvo em `jarvis-escritorio.json` na config do Claude.

**Vídeo pesado não derruba mais o servidor**
- Todo `ffmpeg` roda com prioridade baixa (`nice`/`ionice`) e usando metade dos núcleos (`JARVIS_FFMPEG_THREADS`).
- O reconhecimento de voz também usa metade dos núcleos (`JARVIS_WHISPER_THREADS`).
- Um vídeo por vez: se o de jogos estiver rodando, o de filme espera na fila.
- `telegram` e `jarvisweb` ficam limitados a 1 núcleo (`JARVIS_CPUS_VIDEO` no `.env`; não passe do número de núcleos da VPS).
- Se ainda travar, veja a memória: `free -h`. A soma dos `mem_limit` do compose passa de 20 GB; numa VPS menor,
  desligue o que não usa (ex.: `sqlserver`) e confira se existe swap.

## Jarvis 1.54: uniforme de qualquer time + escudos na abertura

- Os 2 jogadores do fundo são genéricos (não existem) e vestem o uniforme dos times do 1º jogo. Agora isso vale para
  **qualquer time** (Série B/C/D, estaduais, internacionais): na 1ª vez que o time aparece, o Claude descreve o
  uniforme principal (cores, padrão, gola, calção, meião) e o Jarvis guarda. Time que nem o Claude conhece usa as
  cores da ESPN.
- Painel → ⚽ Jogos → 👕 Uniformes → "Uniformes descritos · corrigir": veja e corrija qualquer descrição (a sua vale
  por cima de tudo). Foto de referência continua opcional para ficar idêntico.
- Com "Escudos dos times" ligado, os escudos oficiais (ESPN) aparecem nos cartões e, agora, também na abertura do
  vídeo, dos dois lados do X.
- Restauração: `versao-1.53.0`.

## Jarvis 1.53: Juliana, a agente de atendimento, conversa por voz

- O agente de atendimento agora é a **Juliana**, e você conversa com ela **por áudio**: ela responde com a **mesma voz
  do atendimento** (ElevenLabs; sem chave, a voz gratuita). Fala só a parte de conversa; detalhes (trecho que muda,
  teste antes/depois) vão por escrito.
- **Telegram:** `/juliana` liga o modo conversa (áudio ou texto vão para ela; `/juliana 2` = número 2) e
  `/juliana sair` volta ao Jarvis. `/atendente <texto>` continua para mensagem avulsa.
- **Painel:** WhatsApp → "Conversar com a Juliana": botão 🎙️ para falar; a resposta em áudio toca sozinha e fica
  no histórico. A conversa é a mesma do Telegram.
- Restauração: `versao-1.52.0`.

## Jarvis 1.52: agente de atendimento do WhatsApp (você treina conversando)

- **📱 Agente de atendimento**: painel → WhatsApp → "Conversar com o agente", ou `/atendente <mensagem>` no Telegram
  (`/atendente 2 …` = número 2). É a mesma conversa nos dois lugares, com memória própria.
- Você ensina em palavras ("na renovação não pergunte o app; peça o comprovante ou o login"). O agente confere as
  decisões anteriores e a base, **lembra se algo contradiz** o que você já disse (com a data), escreve o
  **procedimento**, **testa** como o robô responderia antes → depois e só aplica com o seu ok (botão ✅ ou "pode
  aplicar"). Backup e desfazer sempre; cada decisão fica registrada.
- Também analisa as conversas reais ("como foi hoje?") e sugere ajustes; não fala com clientes.
- O robô segue os **procedimentos** com prioridade sobre a base e ficou mais objetivo: pergunta só o necessário para
  o próximo passo e não pede dado só para preencher a ficha.
- Arquivos: `<atendimento>/agente/` (procedimentos.md, decisoes.md, versoes/). Ferramenta: `jarvis-atendimento`.
- O WhatsApp ativo (campanhas para quem já falou com você) fica para a próxima etapa. Restauração: `versao-1.51.0`.

## Jarvis 1.51: jogadores com o uniforme do time

- O pedido da imagem agora descreve o **uniforme completo** (camisa com o padrão, calção e meião) de ~60 clubes e
  seleções, mostra os jogadores de frente/três-quartos (do joelho para cima, rosto na sombra) para o uniforme
  aparecer inteiro, e põe o uniforme como o mais importante da imagem.
- **👕 Uniformes de referência** (⚽ Jogos): mande uma foto do uniforme de qualquer time; quando ele estiver no 1º
  jogo, a foto vai junto para a IA copiar cores, listras, gola, calção e meião (sem escudo, patrocínio, marca e
  número). Depois use 🎨 Nova arte para ver.
- Restauração: `versao-1.50.0`.

## Jarvis 1.50: arte dos jogos no estilo do modelo do Canva + jogadores do jogo principal

- Banner (estilo "arte") redesenhado no visual aprovado no Canva: "JOGOS DE HOJE" grande com traço neon, data,
  selo neon, cartões escuros com borda e cantoneiras neon, círculos dos times, horário grande, "x" neon, faixa com
  o ícone de TV e os canais, rodapé "Bom jogo!" com bola. Escudos continuam opcionais (ESPN, sua responsabilidade).
- Fundo do dia: 2 jogadores FICTÍCIOS (de costas/três-quartos, rosto não aparece), um de cada lado, com camisas que
  lembram as dos dois times do primeiro jogo: padrão conhecido (listras, faixa, cores) de ~50 clubes brasileiros e
  internacionais, ou as cores da ESPN. Sem escudo, patrocínio, número ou texto na imagem.
- Vídeo: abre com a cena "JOGO PRINCIPAL DE HOJE" (times, horário e canal sobre os jogadores) e segue com os
  cartões; no formato TV os cartões se ajustam para não encostar no rodapé.
- Restauração: `versao-1.49.2`.

## Jarvis 1.49.2: correção urgente do atendimento do WhatsApp

- A 1.49.0 quebrou a rota `/api/gatilho` (o n8n entrega as mensagens do WhatsApp e as rotinas por ela): um
  `import` dentro da central de chaves fazia o painel fechar a conexão ("The connection to the server was closed
  unexpectedly"). Corrigido. O robô voltou a receber as mensagens.
- O `scripts/validar.py` agora barra esse tipo de erro antes de qualquer versão sair.

## Jarvis 1.49.1: diagnóstico do WhatsApp diz por que o n8n não chamou o Jarvis

- No passo "n8n repassou ao Jarvis", o diagnóstico agora mostra a causa: token do n8n diferente do Jarvis (o Jarvis
  registra a recusa), token vazio, ou o erro real do nó "Jarvis responde" pela API do n8n (conexão recusada,
  tempo esgotado…), com o comando que resolve.
- Novo `./n8n-token-sincronizar.sh`: confere se o n8n usa o mesmo token do Jarvis, corrige e reinicia só o n8n
  (não mexe nos fluxos e não mostra o token).

## Jarvis 1.49: central de chaves e conexões

- Painel → 🧠 Cérebro → **🔑 Chaves e conexões**: adicionar, trocar, testar e remover as chaves das IAs (Gemini,
  DeepSeek, Ollama, Groq, OpenRouter, Mistral, Grok, NVIDIA, Cloudflare) sem editar arquivo nem reiniciar: vale na
  hora em todo o Jarvis. ElevenLabs e TMDB aparecem com o status e o lugar onde trocar.
- Segurança: só o final da chave aparece; trocar/remover pede a senha do painel de novo, fica no histórico e avisa no
  Telegram (sem a chave). Os endereços dos serviços não são editáveis pelo painel (só no .env da VPS).
- Chave do painel vale por cima do .env; "Remover" desliga mesmo que esteja no .env; "Voltar ao .env" desfaz.
- Canva e Picsart: status da conexão (conectado / precisa entrar na conta) e o passo a passo para trocar de conta
  (`/mcp` → Clear authentication → Authenticate).
- Restauração: `versao-1.48.0`.

## Jarvis 1.48: jogos internacionais no banner e no vídeo

- Além dos brasileiros, entram os **internacionais que passam no Brasil**: Libertadores, Sul-Americana, Mundial de
  Clubes, Copa do Mundo, Eliminatórias, Copa América, amistosos de seleções, Champions, Premier League, La Liga e
  Serie A (marcados por padrão); Bundesliga, Ligue 1, Europa/Conference League, Portugal, Saudi, MLS e Argentino
  opcionais. Painel → ⚽ Jogos → 🌎 Internacionais.
- Ordem: brasileiros sempre primeiro → internacionais com time brasileiro (ou a seleção) → demais, pela importância.
- Só entra internacional com **canal brasileiro confirmado** na pesquisa (o canal que a ESPN informa é o dos EUA e
  é ignorado). Limite de internacionais por dia (padrão 8) para o banner/vídeo não ficar enorme.
- Texto dos grupos com 🌎 nos internacionais; o banner vira "FUTEBOL NO BRASIL E NO MUNDO" quando há internacional.
- Restauração: `versao-1.47.0`.

## Jarvis 1.47: skills de design, SEO e segurança

- Revisadas e adicionadas ao `jarvis-extras` (commits revisados em 26/11/2026; atualizar exige nova revisão:
  `jarvis-extras --atualizar-design`):
  - **Claude SEO** (AgriciDaniel/claude-seo): `/seo audit <site>`, `/seo page`, `/seo schema`, sitemap. Sem
    rastreamento; extensões pagas (DataForSEO, Ahrefs…) só se você configurar.
  - **taste-skill** (Leonxlnx): sites institucionais. **hallmark** (Nutlope): landing pages e "no estilo deste site".
    **impeccable** (pbakaus): `/impeccable audit`, `polish`, `critique` em telas prontas. O designer usa uma por
    entrega; o detector automático do impeccable fica desligado (pesa em todos os projetos).
  - **Segurança:** `/claude-security` (plugin oficial da Anthropic: auditoria completa, confirma achados e propõe
    patches; informa o custo antes) + `/security-review` (nativo, revisa as mudanças).
- Instalar: `docker compose exec dev jarvis-extras`. Restauração: `versao-1.46.0`.

## Jarvis 1.46: Picsart (banners e vídeos com a sua conta)

- O Jarvis pode usar o **MCP oficial da Picsart** (hospedado pela Picsart, sem chave de API): gera banners e artes
  das páginas, remove fundo, aumenta resolução e cria fundos/cenas de vídeo, com a sua conta Picsart.
- Conectar: na VPS `./picsart-configurar.sh` e siga os passos (autoriza uma vez pelo navegador do PC; se a página
  final der erro de "localhost", o script mostra o comando que conclui).
- Gerar gasta **créditos da sua conta Picsart**; o Jarvis consulta o preço antes e confirma com você o que for caro
  (vídeo). A skill de página usa a Picsart para banners (WebP, versões para PC e celular).
- Restauração: `versao-1.45.0`.

## Jarvis 1.45: navegador do seu PC (Chrome do Jarvis no Windows, via Tailscale)

- O Jarvis controla um **Chrome separado** no seu Windows para homologar o que criou e buscar dados em sistemas em
  que você entrou: abre páginas, clica, preenche, lê o console de erros e tira prints. Você vê tudo ao vivo.
- Perfil próprio (não é o seu Chrome do dia a dia: banco, e-mail etc. ficam de fora). A porta fica liberada só na
  rede Tailscale e só enquanto a janela estiver aberta; fechou = acesso encerrado.
- Instalar no PC: baixe `<endereço do painel>/api/navegador/kit` (ou a pasta `pc-windows/` do repositório),
  descompacte, abra `Chrome-do-Jarvis.bat` e mande ao Jarvis o comando que aparece (já copiado): `/navegador 100.x.x.x`.
- `/navegador` mostra se está conectado e as abas abertas · `/navegador desligar`.
- Regras: aba nova para o trabalho dele; nunca digita senhas, códigos ou cartão, nem conclui pagamento, compra,
  envio ou exclusão sem você pedir. Só aceita IP da rede Tailscale. Imagem nova: `docker compose build`.
- Restauração: `versao-1.44.0`.

## Jarvis 1.44: atendimento responde em áudio (ElevenLabs)

- O robô do WhatsApp responde com **mensagem de voz**. Modos: quando o cliente manda áudio (padrão), sempre ou nunca.
- Se o cliente disser que não sabe ler (ou prefere áudio), a IA percebe e passa a responder em áudio só para ele.
  Se pedir para voltar a escrever, volta ao texto.
- Links, códigos Pix e números longos não são lidos em voz alta: vão por escrito junto (ou sempre/nunca, no painel).
  Valores viram fala ("R$ 35,90" → "35 reais e 90 centavos"). Enquanto gera, o cliente vê "gravando áudio…".
- **ElevenLabs:** painel → WhatsApp → 🔊 Respostas em áudio → cole a chave, escolha a voz da sua conta, o modelo e a
  velocidade; "▶ Ouvir teste" toca uma amostra. A chave fica em /segredos/elevenlabs.json (600), só mascarada.
- Sem chave (ou se a ElevenLabs falhar), usa a voz gratuita do Jarvis; se até a voz falhar, manda o texto.
- Restauração: `versao-1.43.0`.

## Jarvis 1.43: o atendimento do WhatsApp ouve áudios e vê imagens

- **Áudio** do cliente vira texto (a mesma transcrição dos áudios do Telegram) e a IA responde ao que ele falou.
- **Imagem/print/comprovante:** a IA descreve o que aparece (mensagens de erro, valores, datas, nome do app/plano) e
  responde com base nisso. **Vídeo:** 4 quadros + a fala. Figurinha: entende a emoção. PDF/arquivo: pede para o
  cliente dizer o que precisa.
- A mídia é baixada do WAHA, usada e apagada na hora (não fica guardada); no histórico fica só o texto.
- Vale para os dois números. Liga/desliga no painel: WhatsApp → Recursos → "🎧 Ouvir áudios e ver imagens/vídeos"
  (ligado por padrão). Cada imagem custa uma chamada curta ao modelo rápido.
- Restauração: `versao-1.42.0`.

## Jarvis 1.42: imagens e vídeos para o Jarvis entender a demanda

- **Painel:** botão 📎 no chat (no celular abre câmera/galeria), colar print com Ctrl+V ou arrastar arquivos para a
  tela. As miniaturas aparecem antes de enviar e ficam na conversa. Até 500 MB por arquivo.
- **Telegram:** fotos, álbuns, vídeos, vídeos redondos e arquivos (o Telegram limita o bot a 20 MB; maior, pelo painel).
  Mandou sem legenda? O Jarvis espera 40 s: o próximo texto ou áudio vira a explicação do anexo.
- **Vídeo:** o Claude não assiste vídeo, então o Jarvis extrai até 12 quadros com o instante de cada um e transcreve a
  fala (até 15 min). O Claude vê os quadros como imagens e pode extrair mais quadros de um trecho específico.
- Os anexos ficam em `/workspace/.jarvis-anexos` (fora dos projetos, não vão para o Git) e são apagados após 30 dias.
- Restauração: `versao-1.41.0`.

## Jarvis 1.41: servidores (SSH, SFTP e MySQL/MariaDB) para homologar na hora

- O Jarvis acessa os servidores cadastrados para reproduzir o problema, ler logs, consultar o banco, corrigir e
  validar no mesmo instante: `jarvis-servidor ssh | sql | baixar | enviar | testar`.
- **Homologação:** lê e altera, sempre com backup antes. Arquivo substituído → cópia no próprio servidor em
  `~/.jarvis-backup/<data>/`. SQL que altera dados → dump das tabelas em `.jarvis-backups/` (desfazer:
  `jarvis-servidor restaurar-sql <srv> <arquivo>`).
- **Produção:** somente leitura (comandos de consulta, SELECT/SHOW, download). Enviar arquivo e alterar banco são
  bloqueados pela ferramenta, não só por regra.
- Sempre bloqueados: DROP DATABASE, usuários/permissões do banco, `rm -rf /`, desligar/reiniciar o servidor.
- Cadastro: `./servidores-configurar.sh` (host, usuário, pasta, banco; acesso pela chave SSH do Jarvis, recomendado,
  ou por senha). As senhas ficam só no volume `servidores-segredos` (600) e são apagadas de qualquer saída.
- `/servidores` lista os servidores e as últimas ações (auditoria) · `/servidores testar <nome>`.
- A imagem ganhou `openssh-client` e `sshpass`: precisa de `docker compose build`. Restauração: `versao-1.40.0`.

## Jarvis 1.40: memória contínua

- O Jarvis passa a lembrar o que aprende nas conversas, **em todos os projetos**: `memoria/geral.md` (vale para tudo:
  hospedagem, deploy, preferências, padrões) e `memoria/projetos/<projeto>.md` (escopo, configurações, decisões,
  problemas resolvidos). Fica na base de conhecimento e vai para o GitHub (`jarvis-conhecimento`).
- Toda execução já começa com essa memória no prompt. Ele parte do que sabe e, se algo parecer diferente, pergunta
  ("na memória está X; agora é Y?") e atualiza. A versão antiga vai para `memoria/historico.md`.
- Duas formas de anotar: o próprio Jarvis anota na hora (`jarvis-memoria anotar`) e, ao fim de cada conversa, uma
  revisão leve (Haiku, em segundo plano) pega o que faltou. Senhas, tokens e chaves nunca são guardados.
- `/memoria` mostra o que ele sabe · `/memoria <termo>` busca · `/memoria anotar [geral] <fato>` ·
  `/memoria esquecer [geral] <assunto>`. No painel: 🧠 Cérebro → "Memória contínua" (automática, manual ou desligada).
- Também funciona no Claude Code direto no terminal (o hook de início de sessão carrega a memória).
- Restauração: `versao-1.39.0`.

## Jarvis 1.39: DeepSeek como ajudante

- **/deepseek <pedido>** no Telegram e no painel (resposta com o rótulo 🐋 DEEPSEEK; aparece na equipe enquanto
  trabalha). `/deepseek` sozinho mostra o modelo em uso.
- Entra na fila automática dos ajudantes e no **conselho de IAs**; os agentes podem chamá-lo com
  `jarvis-ajudante --ia deepseek`. Modelo: `deepseek-flash` (o mais rápido e barato); `deepseek-v4-pro` como reserva.
  Para fixar: `JARVIS_AJUDANTE_DEEPSEEK_MODELO=deepseek-v4-pro` no `.env.ajudantes`.
- Responde sem o modo "pensar" (mais rápido e barato); `DEEPSEEK_PENSAR=1` liga o raciocínio.
- Ligar: `./ajudantes-configurar.sh` → cole a chave (platform.deepseek.com/api_keys). Restauração: `versao-1.38.0`.

## Jarvis 1.38: números bloqueados no atendimento do WhatsApp

- O robô **ignora** os números bloqueados: não responde, não chama você e o vigia não avisa "mensagem sem resposta".
  Você continua podendo falar com eles pelo celular. Cada número de WhatsApp (1 e 2) tem a sua lista.
- Painel 📱 → **🚫 Números bloqueados** (adicionar com nome, desbloquear) e botão 🚫 nas conversas que esperam você.
- Telegram: `/bloquear 21 99999-0000 Fulano` · `/desbloquear 21999990000` · `/bloqueados` (número 2: `/bloquear 2 …`).
- O número é reconhecido com ou sem +55, com ou sem o nono dígito, e também quando o WhatsApp manda o ID interno
  (@lid) no lugar do telefone. Restauração: branch `versao-1.37.1`.

## Jarvis 1.37.1: trailer por link direto

- Painel 🎬 Filmes → "cole o link direto do arquivo do trailer" (Google Drive, Dropbox, área de imprensa da
  distribuidora…) e o Jarvis baixa (até 400 MB), corta e monta. No Telegram:
  `/filme Duna Parte Dois https://link-do-arquivo.mp4`. Links de compartilhamento do Drive/Dropbox são convertidos.
- Links do YouTube são recusados: os termos do YouTube proíbem baixar os vídeos de lá.

## Jarvis 1.37: vídeo pelo gateway, roteiro pelo Claude e vídeos de filmes/séries (TMDB)

**Vídeo dos jogos**
- Painel ⚽ → "Quem gera o fundo com IA": **Gemini** (Omni Flash) ou **Meu gateway**. No gateway, escolha o modelo de
  vídeo da lista dele (o painel mostra os que parecem de vídeo). O Jarvis usa o padrão `/v1/videos` (o mesmo do
  LiteLLM/OpenAI) e, se o gateway pedir formulário, tenta assim. Modelos Claude não geram vídeo: quem gera é um
  modelo de vídeo que o gateway ofereça.
- **🎬 O Claude escreve o roteiro da cena** de cada dia (com qualquer provedor), a partir dos jogos do dia.

**Filmes e séries (🎬 no painel · `/filme <nome>` no Telegram)**
- Cole o token do TMDB (themoviedb.org → Configurações → API → "Token de leitura da API"). Fica em
  `/segredos/tmdb.json` (600) e o painel mostra mascarado.
- Busque, escolha e gere: vídeo vertical e/ou horizontal com as imagens do título em movimento, logo/título, nota,
  ano, gêneros, duração/temporadas, chamada e resumo **sem spoiler** escritos pelo Claude, elenco, "onde assistir"
  (opcional), botão com a sua chamada ("Disponível agora") e cartão final com o cartaz. Vai para o Telegram com legenda
  e o link do trailer oficial.
- **Cortes do trailer:** envie o arquivo do trailer no painel (é seu; o Jarvis não baixa do YouTube) e o vídeo passa a
  usar os melhores cortes nas trocas de cena, com o áudio do trailer. Sem trailer, usa a música dos jogos (se houver).
- `/filme Duna 2021` escolhe pelo ano; se houver outros parecidos, o Jarvis lista para você escolher.
- Crédito do TMDB no rodapé dos vídeos (exigência dos termos da API).
- Restauração: branch `versao-1.36.0`.

## Jarvis 1.36: cérebro (modelo e esforço por demanda, agentes por nível, conselho de IAs, escalada para o Fable)

- **Painel → 🧠 Cérebro** (ou `/cerebro` no Telegram): modelo do Jarvis (padrão **Opus**), **esforço** (automático:
  alto para planejar e começar uma demanda, médio para continuar e revalidar; ou baixo, médio, alto, extra-alto,
  máximo), **nível dos agentes** (econômico · equilibrado · caprichado), **conselho de IAs** e **escalada**.
- **Agentes por tarefa:** no plano de cada demanda o Jarvis define qual agente faz cada parte, com qual modelo e
  esforço, e passa isso em cada chamada. Padrão (equilibrado): explorador/documentador/deploy em Haiku baixo,
  testador Haiku médio, designer/desenvolvedor/android em Sonnet médio, dba/revisor Sonnet alto, arquiteto e casos
  críticos (pagamentos, segurança, migração, bug que já falhou) em Opus alto.
- **Fable:** o Jarvis conta quando você diz que ainda não resolveu. Na 2ª vez ele aumenta o esforço e muda de
  abordagem; na 3ª **sugere o Fable** (ou usa sozinho, se você escolher "automático"). `/fable <pedido>` usa o Fable
  só naquela mensagem; "funcionou"/"deu certo" zera a contagem.
- **Conselho de IAs:** Gemini, Groq, Ollama, Grok e as outras ligadas opinam em paralelo
  (`jarvis-ajudante --conselho`); o Jarvis compara, escolhe a melhor abordagem e registra em docs/DECISOES.md.
  Padrão: nas decisões e nos problemas difíceis; "sempre" = em todas as etapas.
- Comandos: `/esforco alto` · `/equipe economico` · `/conselho sempre` · `/escalar automatico` · `/modelo sonnet`.
- Corrigido: a janela "Projetos e GitHub" voltou a abrir por cima da tela. Restauração: branch `versao-1.35.0`.

## Jarvis 1.35: skill criar-pagina (/pagina)

- **`/pagina <o que a página deve fazer>`** no Telegram e no painel (ou `/jarvis:pagina`): o Jarvis cria UMA página do
  zero pronta para converter: landing, vendas, captura de contatos, serviço/local, institucional, evento, link da bio.
- Método: briefing de até 5 perguntas (ou deduz e anota as premissas), estrutura certa para o tipo de página, texto
  persuasivo, formulário em PHP que funciona no cPanel (anti-robô, LGPD, página de obrigado) e/ou botão de WhatsApp,
  SEO e compartilhamento, desempenho, testes com `jarvis-site` e nota visual ≥ 8, prints e link da prévia.
- Nunca inventa depoimentos, números, logos de clientes ou IDs de rastreamento: o que faltar vira `[MARCADOR]` e
  vem listado na entrega. Publicar continua sendo decisão sua.
- Para um site inteiro ou refatoração continua a skill `refatorar-site`. Restauração: branch `versao-1.34.0`.

## Jarvis 1.34: Ollama Cloud como ajudante (igual ao Hermes)

- **/ollama <pedido>** no Telegram e no painel: pergunta direto ao Ollama (modelos abertos grandes na nuvem:
  gpt-oss 120b, qwen3-coder, deepseek…). A resposta chega com o rótulo 🦙 OLLAMA; no painel ele aparece na equipe
  como ativo enquanto trabalha. `/ollama` sozinho mostra se está ligado e qual modelo está usando.
- Os agentes do Jarvis também podem chamá-lo (`jarvis-ajudante --ia ollama …`) para segunda opinião e textos longos,
  e ele entra na fila automática dos ajudantes. Dados sensíveis são apagados antes de enviar.
- Ligar: `./ajudantes-configurar.sh` → cole a chave do Ollama (ollama.com/settings/keys). Para fixar um modelo:
  `JARVIS_AJUDANTE_OLLAMA_MODELO=qwen3-coder:480b` no `.env.ajudantes`.
- Restauração: branch `versao-1.33.0`.

## Jarvis 1.33: painel novo (layout A · Cockpit) para PC, tablet e celular

- **Holograma em destaque:** o Jarvis/Hermes ocupa a altura toda de um quadro próprio, sem degradê; o status
  (processando, agentes da vez) fica no canto, por cima.
- **Equipe:** cartões dos agentes trabalhando (o que cada um está fazendo, tempo e barra de atividade), os que
  terminaram com "✓ há X min" e os ociosos recolhidos em "+N agentes ociosos". No topo: "● N agentes trabalhando".
- **Ferramentas com nome** no PC (as menos usadas ficam só com ícone em telas menores que 1600px).
- **Tablet:** a equipe vira uma faixa de fichas que rola de lado; ferramentas no botão "☰ Ferramentas" e o painel
  do projeto no botão "📋 Projeto".
- **Celular:** holograma no alto, conversa, e abas embaixo: Conversa · Agentes · Projeto · Ferramentas.
- Depois de atualizar, aperte Ctrl+F5 (ou feche e abra o painel no celular). Restauração: branch `versao-1.32.1`.

## Jarvis 1.32.1: agentes trabalhando de verdade e holograma novo

- **Agentes:** o Claude Code 2.1+ passou a rodar subagentes em segundo plano por padrão; o painel via o agente
  "terminar" logo no início (sempre "ocioso") e o orquestrador seguia sozinho. Agora o Jarvis roda com
  `CLAUDE_CODE_DISABLE_BACKGROUND_TASKS=1` e as regras pedem agentes em primeiro plano: cada um aparece ativo no
  painel, acende a sua região do cérebro e o Jarvis espera o relatório antes de seguir.
- **Holograma:** cérebro, rosto e esfera (Hermes) novos. Ao falar, aproxima o rosto e mostra o anel de onda sonora
  na base reagindo à voz; pensando, órbitas de luz em volta do cérebro e fluxos de dados entrando pelos lados.
- Restauração: branch `versao-1.32.0`.

## Jarvis 1.32: segundo número de WhatsApp e treinador do atendimento

**Segundo número (grátis):** outro WAHA, com QR code, base de respostas, configurações, vigia e estado próprios.
```bash
cd ~/jarvis/container && git pull && docker compose build
./whatsapp2-configurar.sh "Nome da loja 2"        # desligar: ./whatsapp2-configurar.sh desligar
```
- Painel → 📱: botões no topo para trocar entre os números (tudo abaixo passa a ser do número escolhido).
- As mensagens do número 2 vão direto do WAHA ao painel (endereço com senha, só na rede interna), sem n8n.
- Avisos no Telegram vêm com o nome do número: 【Loja 2】. Comandos: `/atendimento 2`, `/whatsapp 2 testar`,
  `/assumir 2 <número>` (sem o "2", o Jarvis procura em qual número a conversa está).
- O número 1 continua exatamente como antes (n8n). Pagamentos, consulta e teste grátis seguem no número 1.

**Treinador do atendimento:** toda segunda (fluxo n8n "Jarvis · Treinador do atendimento", importe e ative) ele lê
as conversas da semana de cada número, aponta onde o robô se perdeu e manda no Telegram o relatório + a base
sugerida (trechos novos com "(novo)"). Nada muda sem você: `/treinar aplicar` · `/treinar descartar` ·
`/treinar 2 aplicar`, ou no painel 📱 → 🎓 Treinador (Analisar agora · Revisar na base · Aplicar · Descartar).
A base anterior fica guardada. Usa o modelo mais forte (alguns centavos por semana).
- O atendimento passou a guardar um diário das conversas por 35 dias (sem o número do cliente) para o treinador.
```bash
docker compose --profile automacoes exec -T -u node n8n n8n import:workflow --input=/opt/jarvis-n8n/fluxos/jarvisRotina0010.json
```
- Restauração: branch `versao-1.31.0`.

## Jarvis 1.31: atendimento do WhatsApp que lê e pensa antes de responder

- Antes de cada resposta o robô **pensa** (o que o cliente disse, o que já se sabe, o que falta, o que a base manda)
  e só depois escreve. O raciocínio nunca vai para o cliente.
- **Ficha por cliente** (caso, login, app, aparelho, resumo): ele lembra o que já foi dito e não repete perguntas.
  Quando chama você, o aviso no Telegram traz o 📝 resumo do pedido.
- A **sua base manda**: as regras internas não brigam mais com ela (ex.: não fala de pagamento se a base não explica).
- Imagem/áudio/vídeo: em vez de resposta pronta, o robô responde dentro do assunto e pede para escrever.
- Painel → 🧠 **Atendimento caprichado**: usa o modelo mais forte (entende melhor, custa mais por mensagem).
- Restauração: branch `versao-1.30.1`.

## Jarvis 1.30.1: tudo no Telegram ao gerar

- O Telegram recebe **um álbum só** com o banner, o vídeo vertical, o vídeo da TV e a imagem da TV, e depois o texto
  pronto para o WhatsApp. Se o álbum falhar, vão um por um.
- Agora também ao clicar **Gerar agora** ou **Nova arte** no painel (não só na rotina das manhãs). Para desligar:
  painel ⚽ → "Ao gerar, mandar no meu Telegram". O grupo continua recebendo só na rotina diária.

## Jarvis 1.30: vídeo dos jogos para TV (horizontal) e música de fundo

- Painel ⚽ → **Formatos**: 📱 vertical (Status/Reels) e/ou 📺 **horizontal 16:9 (TV)**. Na TV, os jogos aparecem
  em 2 colunas (até 6 por tela) e também sai uma **imagem parada** por tela, para TVs que só mostram fotos.
- O vídeo de TV vai para o seu Telegram (o grupo recebe só o vertical) e pode ser baixado no painel (pendrive/TV).
- Com IA e os dois formatos ligados, são 2 clipes por dia (~US$ 2); o limite do mês vale para os dois.
- **Música de fundo:** envie um mp3/m4a/wav/ogg no painel (até 25 MB; guarda até 5 min) e ajuste o volume. Ela repete
  se o vídeo for maior, entra e sai suave e, no vídeo com IA, toca junto com a torcida. Use música sem direitos
  autorais (Biblioteca de áudio do YouTube, por exemplo), senão Instagram/YouTube podem bloquear ou tirar o som.
- Restauração: branch `versao-1.29.0`.

## Jarvis 1.29: vídeo dos jogos do dia

- **Vídeo vertical (9:16)** para Status, Reels e grupos, enviado no seu Telegram e no grupo junto com a imagem e o texto.
- Painel ⚽ → **Vídeo dos jogos**:
  - **Animado (grátis):** a arte do dia com zoom lento, o título descendo e os jogos entrando um a um.
  - **Com IA:** o fundo vira um vídeo de verdade (estádio, luzes, torcida, bola girando, **com som de torcida**), gerado
    pelo **Gemini Omni Flash** com a sua chave do Gemini (conta paga). A arte do dia é o primeiro quadro, então vídeo
    e banner combinam. Cerca de **US$ 1 por dia** (um clipe por dia; gerar de novo reaproveita). "Nova arte" refaz os dois.
  - **Limite por mês** (padrão US$ 20): ao passar, sai o animado. O painel mostra o gasto do mês.
- A IA faz **só o fundo**: times, horários e canais são colocados pelo Jarvis, então nunca saem errados. Sem pessoas
  reais e sem texto inventado. Se a IA falhar, sai o animado e o aviso aparece no painel.
- O Flow (labs.google) não tem API; o mesmo tipo de modelo é usado pela API do Gemini. Os Veo 3.1 "preview" da API
  foram desligados pelo Google em 22/10/2026, por isso o Jarvis usa o Omni Flash (`JARVIS_VIDEO_MODELO` para trocar).
- Banner com arte: agora 4 jogos por página (com 5, o último cartão encostava no rodapé).
- Restauração: branch `versao-1.28.0`.

## Jarvis 1.28: alerta antes dos jogos (no seu Telegram e num grupo)

- ⚽ → **⏰ Alerta antes do jogo**: X minutos antes (padrão 30) de cada jogo da lista, o Jarvis manda a imagem
  "COMEÇA EM 30 MINUTOS" (mesmo estilo do banner) + texto com times, campeonato, horário e canal. Jogos no mesmo
  horário saem num alerta só. Não repete.
- Destinos: o seu Telegram (bot do Jarvis) e/ou **um grupo**, por um **bot próprio só de envio**: crie no
  @BotFather (/newbot), cole o token no painel, coloque o bot no grupo, mande uma mensagem lá e clique em
  **🔎 Detectar grupo**. **📨 Testar envio** confere tudo. O token fica em `/segredos/jogos_grupo.json` (600) e nunca
  aparece inteiro no painel.
- Opcional: **mandar no grupo também a lista do dia** quando ela sai (rotina das 8h).
- Se o bot perder permissão no grupo, você recebe o aviso no seu Telegram.

## Jarvis 1.27.1: escudos dos times (opcional)

- ⚽ → "Mostrar os escudos dos times": usa a imagem de cada time informada pela ESPN (baixada uma vez e guardada),
  dentro de um círculo claro no cartão. Uso informativo, sob sua responsabilidade. Escudo que não baixar → selo com
  cores e sigla. O fundo da IA continua sem escudos (a IA desenharia escudos falsos).

## Jarvis 1.27: banner dos jogos com arte de IA

- Estilo novo **🎨 Arte com IA** (padrão): fundo gerado por IA todo dia (estádio à noite, refletores, bola e dois
  jogadores **genéricos** nas cores dos times do jogo principal) + layout "DESTAQUES DO DIA" com cartões: selo de cada
  time **nas cores do clube com a sigla** (COR, CAM, FLA…), horário grande, canal em destaque, placar ao vivo em dourado.
- Sem jogadores reais (direito de imagem) e sem escudos oficiais (marcas dos clubes): a IA recebe essa proibição.
- Usa as chaves dos ajudantes: **Gemini** (modelo de imagem) e, se não der, **Cloudflare Workers AI** (FLUX).
  Sem chave ou se a IA falhar, sai o **banner simples** de antes (o aviso aparece no ⚽).
- A arte é gerada 1 vez por dia e reaproveitada; **🎨 Nova arte** no ⚽ pede outra. Estilo escolhido no ⚽ → Salvar.
- Fonte Bebas Neue (OFL) incluída no projeto para os títulos.

## Jarvis 1.26: mensagens seguidas viram uma resposta só

- O cliente manda "Bom dia" e logo depois "Quero renovar": o robô espera ele terminar (7 s, ajustável em
  📱 → Proteção → Juntar mensagens seguidas) e responde **uma vez**, lendo tudo junto e indo direto ao ponto.
- Se chegar mensagem nova enquanto a resposta ainda está sendo escrita, essa resposta é descartada e sai uma só,
  com tudo. A mesma mensagem entregue duas vezes continua gerando uma resposta.
- A IA responde fora da trava geral: um cliente não espera mais a resposta do outro.
- Regras: não se apresentar de novo na mesma conversa; não perguntar o que o cliente já disse.

## Jarvis 1.25: atendimento sem nome de IA e com textos variados

- **Sem marca de IA:** o robô não diz mais qual IA o move (Claude, Anthropic, GPT, Gemini…). Regra no prompt +
  filtro que limpa qualquer menção antes de enviar ("Sou o assistente virtual da empresa"). Se o cliente perguntar se
  é robô, ele diz que é o assistente virtual automático.
- **Respostas da conversa variadas:** cumprimentos e frases mudam a cada conversa; o robô recebe as últimas frases
  usadas e é instruído a não repeti-las (temperatura mais alta).
- **Mensagens automáticas variadas** (pagamento, consulta…): o Jarvis cria sozinho 4–6 versões de cada mensagem,
  com as mesmas variáveis ({nome} {valor} {login} {vencimento}), descarta versões que perdem variáveis e refaz quando
  você muda o texto (ou a cada 7 dias). As suas versões com `||` continuam valendo. Liga/desliga em 📱 → Recursos →
  🔀 Variar o texto.
- A mensagem de instabilidade (quando o modelo falha) também varia.

## Jarvis 1.24: WhatsApp no motor GOWS (recebimento em tempo real)

- **Problema:** no motor NOWEB a conexão de recebimento morria em silêncio. A sessão continuava "conectada", enviar
  funcionava, mas as mensagens dos clientes só chegavam (horas depois) quando a sessão reiniciava, e o robô as
  ignorava por serem antigas.
- **Solução:** o WhatsApp passa para o motor **GOWS** (Go, sem navegador, substituto do NOWEB, grátis no WAHA Core),
  imagem fixa `devlikeapro/waha:gows-2026.10.1`. Troca: `./whatsapp-trocar-motor.sh` (pede escanear o QR uma vez;
  o QR chega no Telegram). Voltar: `WAHA_IMAGEM=devlikeapro/waha:latest` e `WAHA_MOTOR=NOWEB` no `.env`.
- **Vigia:** novo teste "Mensagens chegando na hora". Mensagem de cliente que chega com mais de 10 min de atraso
  = recebimento travado → reconecta a sessão e te manda a lista de quem ficou sem resposta.
- O painel mostra o motor em uso.

## Jarvis 1.23: vigia do atendimento do WhatsApp

- **Vigia** (roda sozinho no painel a cada 5 min, `JARVIS_VIGIA_MIN`): testa a corrente inteira WhatsApp → WAHA → n8n
  → Jarvis e **conserta sozinho** quando dá:
  - sessão parada/falhou/travada → reinicia (sem QR);
  - webhook ou histórico faltando na sessão → grava de novo (sem QR);
  - fluxo do n8n despublicado → publica de novo (precisa da chave da API do n8n: `./n8n-api-configurar.sh`;
    sem ela, ele avisa para você publicar);
  - **cliente escreveu e a mensagem não chegou** (compara as conversas do WhatsApp com o que o Jarvis recebeu) →
    regrava o webhook e te manda **a lista de quem ficou sem resposta**;
  - WhatsApp desconectado → manda o **QR code no Telegram** e avisa quando conectar.
  Avisa uma vez por problema e quando volta ao normal.
- O histórico de conversas do motor NOWEB passa a ficar ligado na sessão (é o que permite achar mensagens perdidas).
- Painel 📱: 🔄 **Reiniciar** (sem QR), 🔌 **Reconectar (QR novo)** e o quadro 🛡 Vigia (último teste, testar agora, ligar/desligar).
- Telegram: `/whatsapp` (situação do vigia) · `/whatsapp testar` · `/whatsapp reiniciar` · `/whatsapp reconectar`.
- Cada teste aparece como uma execução no fluxo do n8n (é o teste passando pelo mesmo caminho das mensagens).

## Jarvis 1.22.6: NVIDIA e Cloudflare no lugar de Mistral e Grok

- A Mistral encerrou o plano grátis da API e o Grok exige crédito. Entram:
  - **NVIDIA** (build.nvidia.com → Get API Key, chave `nvapi-…`): grátis para desenvolvedor, 40 pedidos/minuto,
    muitos modelos (Llama 70B, gpt-oss-120b, Qwen…).
  - **Cloudflare Workers AI** (dash.cloudflare.com → Workers AI → Use REST API: Account ID + token): 10.000
    neurons/dia grátis (dezenas de pedidos); a Cloudflare não treina com o conteúdo.
- Ordem padrão: gemini, groq, nvidia, cloudflare, openrouter. O script oferece remover as chaves de Mistral/Grok.

## Jarvis 1.22.5: Mistral no lugar do Grok

- O Grok exige crédito na conta da xAI; no lugar dele entra a **Mistral** (plano grátis Experiment, sem cartão,
  só telefone verificado; a Mistral pode usar o conteúdo para treinar). Chave em https://console.mistral.ai/api-keys.
- Ordem padrão: gemini, groq, mistral, openrouter. O `./ajudantes-configurar.sh` pergunta a chave da Mistral e
  oferece remover a do Grok. O Grok continua suportado se um dia você colocar crédito (`XAI_API_KEY`).
- `jarvis-ajudante --liberar [ia]` tira pausas; pedir uma IA pelo nome tenta mesmo pausada; o comando não trava
  mais quando chamado sem material.

## Jarvis 1.22: planejar antes de desenvolver (com laboratório no n8n)

- **`/planejar <ideia>`** no Telegram (ou `/jarvis:planejar` no Claude Code), skill `planejar-projeto`:
  1. **Descoberta:** uma mensagem com o problema reescrito, 2–3 abordagens e até 10 perguntas com respostas sugeridas.
  2. **Plano** em `docs/plano/`: VISAO, FLUXOS (diagramas), DOMINIO (dados, estados e regras R1, R2…), INTEGRACOES
     (o que fica no sistema x no n8n), ARQUITETURA (com LGPD), RISCOS (hipóteses a testar) e ROADMAP (M0, M1…).
  3. **Laboratório:** protótipo navegável com dados falsos em `prototipo/` (você clica pela prévia ao vivo) e
     experimentos em `laboratorio/` para cada risco, com o resultado em `docs/plano/EXPERIMENTOS.md`.
  4. **Aprovação:** resumo + link do protótipo; nada de desenvolvimento antes do seu "aprovado".
  5. **Backlog** a partir do plano (cada regra vira teste) e sugestão de `/piloto` para o M1.
- **Referência de rede credenciada** embutida: perfis, processos (credenciamento, elegibilidade com token, guias,
  repasse), entidades, regras para perguntar, papel do n8n, riscos e LGPD (dados de saúde são sensíveis).
- **Laboratório no n8n (`jarvis-n8n`):** o Jarvis cria fluxos "[LAB] …" desativados (webhooks "lab-…"), ativa, chama
  com dados falsos e lê o resultado das execuções. Fluxos de produção (como o atendimento do WhatsApp) ele só lê:
  não altera, não ativa e não dispara. Configure: crie a chave no n8n (Settings → n8n API) e rode `./n8n-api-configurar.sh`.

## Jarvis 1.21: ajudantes (outras IAs como mão de obra)

- **Gemini, Grok, OpenRouter e Groq** trabalham para o Jarvis em tarefas de TEXTO: rascunhos e conteúdo provisório
  do site, traduções, title/description, alt de imagens, resumos, ideias, segunda opinião. O Claude continua o chefe:
  decide, programa, revisa e responde por tudo. Os ajudantes não leem arquivos nem mexem no projeto.
- Configure: `./ajudantes-configurar.sh` (pede as chaves escondidas, grava em `.env.ajudantes` com permissão 600,
  recria os contêineres e testa cada uma). Chaves grátis: aistudio.google.com/apikey, console.x.ai,
  openrouter.ai/keys, console.groq.com/keys.
- **Proteção de dados:** antes de enviar, o Jarvis apaga e-mails, telefones, CPF/CNPJ, tokens, chaves, senhas e links
  com token; recusa arquivos `.env`, segredos, bancos e chaves privadas. Mesmo assim, **planos gratuitos costumam usar o
  conteúdo para treinar**: os ajudantes são para conteúdo público do site, não para dados de clientes.
- **Cota e troca automática:** cota diária por ajudante (`JARVIS_AJUDANTE_GEMINI_DIA=200`…); se um responder "sem cota"
  ou "sem crédito", o Jarvis pausa esse e passa para o próximo da lista. O modelo é escolhido sozinho pela lista do
  provedor (troca quando um sai de linha) ou fixado em `JARVIS_AJUDANTE_<NOME>_MODELO`.
- Telegram/painel: `/ajudantes` (situação, cota, dados apagados) e `/ajudante <tarefa>` ou `/ajudante grok <tarefa>`.
- Terminal e agentes: `jarvis-ajudante "tarefa" < arquivo` · `jarvis-ajudante --status`.

## Jarvis 1.20: refatorar sites com qualidade de agência

- **Skill `frontend-design` (oficial da Anthropic) agora vem junto:** o designer pedia essa skill "se disponível", mas
  ela só existia se você tivesse rodado `jarvis-extras`. Sem ela, ele desenhava sem direção visual.
- **Skill nova `refatorar-site`:** inventário rápido (nunca perder conteúdo) → direção visual e sistema de design
  (`docs/site/DESIGN.md`, `css/tokens.css`, componentes) → **home completa e bonita primeiro, com prints** → página
  por página → acabamento. Cada tela recebe nota visual (hierarquia, espaçamento, tipografia, cor, acabamento,
  conteúdo, celular, identidade) e só passa com 8 ou mais em cada item.
- **O teste agora pega os defeitos de "site sem vida":** HTML aparecendo como texto (`<p>`, `&copy;`), link com a cor
  padrão do navegador, fonte padrão (Times), seção com título e sem conteúdo, elemento colado na borda. Todos
  contam como ALTO, então o `/piloto` não aceita "pronto" com eles.
- Corrigido: `jarvis-site` com caminho relativo (`redesign/variante-a`) não subia o servidor.
- Pedido ideal: `/piloto refatorar o site <assunto e público>, manter <logo/cores>, páginas <lista>, referências <sites>`.

## Jarvis 1.19: piloto automático até a homologação

- **`/piloto <objetivo>`** (Telegram ou chat do painel): o Jarvis segue sozinho, em rodadas, construindo, testando,
  corrigindo e homologando. Decisões reversíveis (layout, cores, páginas, bibliotecas) ele toma e anota com [piloto]
  em `docs/DECISOES.md`; conteúdo que falta vira provisório marcado. Você recebe **1 linha por rodada** e só é chamado:
  - ✅ **pronto para a sua validação**: com prints, link da prévia e o roteiro de validação (`docs/HOMOLOGACAO.md`);
  - ⛔ **bloqueado**: só se precisar de algo seu (senha, publicar, pagamento, apagar dados reais);
  - ⏸ limite de rodadas (8), de custo (US$ 15) ou sem avanço (mesmo problema 3 vezes).
- **"Pronto" é conferido pelo Jarvis, não só pela IA:** o site precisa passar no teste (0 crítico, 0 alto, nota ≥ 85
  e todas as jornadas ok). Se a IA disser pronto e o teste reprovar, ela recebe o relatório e corrige na rodada seguinte.
- `/piloto` mostra o andamento · `/piloto parar` · `/piloto continuar` · depois de validar: `/piloto <ajustes>`.
- Limites no `.env.claude`: `JARVIS_PILOTO_RODADAS=8`, `JARVIS_PILOTO_CUSTO=15`, `JARVIS_PILOTO_NOTA=85`.
- No Claude Code direto: `/jarvis:entregar <objetivo>` faz uma rodada longa com as mesmas regras.

## Jarvis 1.18: site rodando no servidor (sem upload), jornadas de teste e teste diário no n8n

- **Prévia ao vivo, sempre ligada:** o site do projeto atual roda no servidor (PHP + banco de desenvolvimento) na porta 8081.
  Cada mudança do Jarvis aparece ao recarregar a página, sem upload. Publique a porta uma vez: `sudo ./previa-configurar.sh`
  (Tailscale, só para os seus aparelhos). Depois: `/previa` no Telegram, 👁 ou 🖼 → 🌐 Navegar no painel.
- **Igual ao cPanel:** `/contato` abre `contato.php`; Laravel/WordPress/CodeIgniter (tudo para `index.php`) funcionam;
  endereço inexistente dá 404 de verdade; erros do PHP aparecem na tela e ficam em `.jarvis/php-erros.log`.
- **Teste mais esperto:** acusa PÁGINA EM BRANCO, erro do PHP na tela ou no log, código PHP aparecendo como texto e `{{ }}` cru.
- **Jornadas** (`.jarvis/jornadas.json`, vai para o Git): o Jarvis grava os caminhos que não podem quebrar (menu → contato →
  enviar → "Obrigado") e o `/testar` repete todos, com print de onde falhou. Passos: abrir, ver, nao_ver, ver_link,
  ver_elemento, clicar, preencher, url_contem, esperar, print.
- **n8n:** fluxo "Jarvis · Teste dos sites" (7h, e um webhook `jarvis-testar-site` para chamar depois de publicar).
  Só avisa no Telegram se algo quebrar. Gatilho novo: `{"acao":"site_testar","projeto":"loja","url":"…"}` e `{"acao":"previa"}`.
  Importe SÓ o fluxo novo (reimportar todos desligaria os que você já ativou, como o do WhatsApp):
  `docker compose --profile automacoes exec -T -u node n8n n8n import:workflow --input=/opt/jarvis-n8n/fluxos/jarvisRotina0009.json`
- No site publicado, as jornadas que clicam ou preenchem só rodam se tiverem `"producao": true` (para não enviar formulário real).

## Jarvis 1.17: prévia (prints) e teste automático dos sites

- **O Jarvis enxerga o site:** sempre que cria ou altera um site, ele roda `jarvis-site testar`, corrige o que quebrou,
  tira prints (computador 1440 e celular 390), **olha as imagens** e só então responde. Os prints chegam junto com a
  resposta, no painel e no Telegram.
- **🖼 no painel:** 📸 Tirar prints (páginas opcionais, ex.: `/ /contato.html`), 🧪 Testar o site (pasta do projeto ou
  um endereço publicado) e 🛠 Jarvis, corrija. Mostra os últimos prints e o último relatório com nota de 0 a 100.
- **Telegram:** `/print`, `/print /contato.html`, `/testar`, `/testar https://seusite.com.br`, `/testar corrigir`.
- **O que o teste confere** (até 15 páginas do mesmo site): página fora do ar, links quebrados, erros de JavaScript,
  CSS/JS/imagens/fontes que não carregam, imagens quebradas, rolagem lateral e letra miúda no celular, meta viewport,
  título, description, lang, h1, campos sem rótulo, botões sem texto, páginas lentas ou pesadas.
- Não precisa ligar o 👁: o teste sobe um servidor temporário só para ele. Ele só navega (não clica em botões, não envia
  formulários). Os arquivos ficam em `<projeto>/.jarvis/previas/` (as 10 últimas; fora do Git).
- Para fluxos com clique e formulário (login, compra), continue usando `/jarvis:qa`, que agora começa por esse teste.
- Atualizar: `git pull` e `docker compose build && docker compose --profile web --profile telegram up -d --force-recreate jarvisweb telegram`.

## Jarvis 1.16: jogos do dia (futebol brasileiro)

- **⚽ no painel:** gera a agenda do dia (Série A, B, C, Copa do Brasil e estaduais), pesquisa **onde passa** cada jogo
  e monta uma **imagem 1080×1920** (formato de Status; divide em várias se tiver muitos jogos) e o **texto pronto** para grupos,
  com botões para copiar e mandar no Telegram. Configure campeonatos, nome da marca e rodapé.
- **Telegram:** `/jogos` manda a imagem e o texto. **n8n:** rotina "Jarvis · Jogos do dia" (todo dia às 8h).
- **WhatsApp:** o robô responde "que jogos tem hoje?" com a lista (📱 → Recursos → ⚽).
- **Fontes:** agenda da API pública da ESPN (sem chave; não oficial, pode mudar sem aviso). Canais: pesquisa na internet em
  sites de notícia — quando não acha, aparece "a confirmar". Confira os jogos mais importantes antes de divulgar.

**Aplicar:** `git pull && docker compose build && docker compose --profile web --profile telegram up -d --force-recreate jarvisweb telegram`.
Para a rotina diária: `./automacoes-configurar.sh` importa "Jarvis · Jogos do dia" (depois ative no n8n).

## Jarvis 1.15: mensagens editáveis, liga/desliga e proteção do número

No **📱** há três seções novas:
- **Recursos (liga/desliga):** pagamentos automáticos, teste grátis e consulta de vencimento, cada um separado.
  O robô inteiro continua no botão **⏸ Pausar robô**. Com os pagamentos desligados, você só recebe o aviso no Telegram.
- **Mensagens automáticas:** edite cada mensagem com `{nome}` `{login}` `{valor}` `{vencimento}` `{falta}`. Escreva várias
  versões separadas por `||` e o robô sorteia uma. "↺ voltar ao padrão" restaura o texto original.
- **Proteção do número:** marca como visto e mostra "digitando…", pausa de 2 a 6 s (+ tempo de digitar), no máximo
  12 respostas por minuto; mensagens que o robô **inicia** (pagamentos) saem por uma **fila** com 45 s de intervalo,
  no máximo 30 por hora, e ficam guardadas no **horário de silêncio** (22h–8h) até o fim dele. A fila sobrevive a reinícios.

**Boas práticas para não ter o número bloqueado** (o que o sistema não controla sozinho):
- Use um número "aquecido" (com conversas normais há semanas), com foto e nome de empresa no perfil.
- Não mande mensagens para quem nunca falou com você nem em massa. Pagamentos são exceção natural (o cliente acabou de pagar).
- Evite links na primeira mensagem que o robô inicia; prefira mandar o link depois que o cliente responder.
- Peça aos clientes para salvarem o número: contatos salvos e respostas rápidas melhoram a reputação.
- Se o número receber denúncias/bloqueios, pause o robô e aumente intervalos.

**Aplicar:** `git pull && docker compose build && docker compose --profile web up -d jarvisweb` (Ctrl+F5 no painel).

## Jarvis 1.14: API do painel no 📱, robô volta após 30 min e leitor do @DastDePixPartnerBot

- **📱 → Painel (API) e regras:** endereço do `api.php`, token (fica guardado num volume só do painel; a tela nunca mostra),
  ação de renovar (quando você publicar a `renew_client`, é só preencher), tabela valor=meses, horas e limite de testes,
  e **minutos sem você para o robô voltar**. O botão 🔌 **Testar conexão** confere endereço e token sem criar nada.
- **Você assume, o robô volta sozinho:** quando você responde o cliente pelo WhatsApp, o robô se cala naquela conversa;
  cada resposta sua reinicia a contagem; depois de 30 min (configurável) sem mensagem sua, ele volta a atender.
  As suas mensagens entram no histórico como da empresa, então ele continua de onde você parou.
- **Pagamentos do @DastDePixPartnerBot:** o Telegram não deixa um bot ler a sua conversa com outro bot. Por isso há
  um **leitor opcional** que entra na sua conta como "dispositivo conectado" e lê **só** essa conversa (não envia nada,
  não lê outras conversas). Ao ligar, recupera os pagamentos das últimas 24 h; cada pagamento é processado uma vez.

**Aplicar (na VPS):**
```bash
cd ~/jarvis/container && git pull
docker compose build && docker compose --profile web --profile telegram up -d
./pagamentos-configurar.sh     # api_id/api_hash do my.telegram.org + código de login no app do Telegram
```
Depois: painel → 📱 → **Painel (API) e regras** → preencha, **Salvar** e **Testar conexão**.
Desligar o leitor: `docker compose --profile pagamentos stop leitor`. Desconectar a conta: Telegram → Configurações →
Dispositivos → encerrar "Jarvis leitor".

## Jarvis 1.13: pagamentos FastFlow e autoatendimento com a API do painel

**O que faz**
- **Pagamento no Telegram** ("PAGAMENTO FASTFLOW RECEBIDO"): o Jarvis lê, confere o login no painel e manda WhatsApp ao cliente:
  - "Nome informado" é um login válido e o FastFlow já renovou → só confirma ("ativo até …");
  - login válido mas não renovado → renova pela API (se `PAINEL_ACAO_RENOVAR` existir) ou avisa você para renovar;
  - sem login (ou era um nome) → pede o login no WhatsApp; quando o cliente responde, confere e conclui.
  - Cada pagamento (#id) é processado uma única vez. Você recebe um resumo no Telegram.
- **WhatsApp (autoatendimento):** "quando vence?" → consulta e responde; "quero teste" → cria teste
  (1 por telefone a cada 30 dias, até `PAINEL_TESTES_DIA`=20 por dia); cancelar/alterar → chama você.
- **n8n:** ações `pagamento`, `painel_consultar`, `painel_teste` no gatilho (exemplo: "Jarvis · Funções do painel").

**Segurança:** quem chama a API é código com regras fixas, não a IA. A consulta mostra ao cliente só status e vencimento
(nunca senha ou links). Renovação só a partir de um pagamento confirmado. O token fica só no `.env.atendimento`.

**Ligar (na VPS):**
```bash
cd ~/jarvis/container && git pull
docker compose build && docker compose --profile web --profile telegram up -d
./painel-configurar.sh      # pede o token (sem mostrar), a tabela valor=meses e o grupo/canal dos pagamentos
```
**Onde chegam os pagamentos:** grupo (adicione o bot do Jarvis; no @BotFather `/setprivacy` → Disable) ou canal (bot como
admin). Se chegam numa conversa privada com o bot do FastFlow, encaminhe as mensagens para o bot do Jarvis.

**⚠️ API do painel:** chamar `api.php` sem token/ação cria uma conta de teste. Corrija para exigir token e `action`,
e limite testes por telefone/IP. Para renovar pela API, crie uma action (ex.: `renew_client`) com token, `username`,
`months` e `reference` (para não renovar 2 vezes o mesmo pagamento) e informe o nome no `./painel-configurar.sh`.

## Jarvis 1.11: atendimento automático no WhatsApp (WhatsApp Web)

O número da empresa fica conectado pelo **WhatsApp Web** (WAHA Core, código aberto), sem a API da Meta.
Cada mensagem passa pelo n8n e o Jarvis responde em segundos com base na **base de respostas** que você escreve (📱 no painel).

**Ligar (na VPS):**
```bash
cd ~/jarvis/container && git pull
docker compose build && docker compose --profile web --profile telegram up -d
./whatsapp-configurar.sh        # precisa do n8n ligado (./automacoes-configurar.sh)
```
Depois: painel → 📱 → **Conectar** → leia o QR code com o WhatsApp da empresa (Dispositivos conectados) →
preencha a **Base de respostas** → no n8n, ative "Jarvis · Atendimento WhatsApp".

**Como ele se comporta**
- Responde só com o que está na base; se não souber, se o cliente pedir um atendente ou for reclamação/reembolso,
  avisa você no Telegram (1 vez a cada 2 h por conversa) e **continua conversando** com o cliente.
- Só quando você responde pelo WhatsApp o robô se cala naquela conversa (por 12 h).
- Modelo: tenta o rápido (haiku) e, se o gateway não tiver, usa o próximo (sonnet). Veja os nomes com `/modelos`. `#bot` na conversa (ou `/devolver <número>`)
  devolve ao robô. `/assumir <número>` faz o contrário. `/atendimento off` pausa tudo.
- Ignora grupos, status e canais; não lê áudio/imagem (pede texto); limita mensagens em sequência.
- **Segurança:** o modelo do atendimento não tem nenhuma ferramenta (não roda comandos, não lê projetos, não mexe no painel).
  A chave do WhatsApp fica só no serviço do painel (`.env.atendimento`).
- **Privacidade:** guarda só as últimas mensagens de cada conversa, por até 24 h.
- **Modelo:** usa o `ANTHROPIC_DEFAULT_HAIKU_MODEL` (rápido e barato); troque com `ATENDIMENTO_MODELO=` no `.env.claude`.

**Risco:** não é a API oficial. Use um número só da empresa, só para responder clientes (nada de mensagens em massa
ou para quem não falou com você), porque o WhatsApp pode bloquear números com automação.

## Jarvis 1.10: tendências dos últimos 30 dias (last30days)

`/tendencias <tema>` (painel, Telegram ou rotina do n8n) mostra o que as pessoas estão falando nos últimos 30 dias no Reddit,
Hacker News, GitHub e Polymarket, ordenado por engajamento, e salva um resumo em português na base (📈 tendências).
Os agentes também usam (`jarvis-tendencias`) quando uma decisão depende do mercado.

**Segurança:** o motor da skill last30days (MIT) fica fixado num commit verificado e roda num ambiente limpo: nenhuma chave
(nem a do gateway, nem o GH_TOKEN), sem cookies do navegador, sem publicar e sem instalar extras. Só 5 fontes permitidas.
Opcional: `TENDENCIAS_GITHUB_TOKEN=` (token do GitHub **só leitura**) no `.env.claude` para mais resultados do GitHub.

**Aplicar:** `git pull && docker compose build && docker compose --profile web --profile telegram up -d` (Ctrl+F5 no painel).
Rotina de exemplo nova: `./automacoes-configurar.sh` de novo importa "Jarvis · Tendências da semana".

## Jarvis 1.9: escritório virtual, rotinas (n8n) e Hermes em português

**Hermes em português.** Ele recebe uma personalidade em português (`container/hermes/SOUL.md`), o pedido sempre lembra o idioma
e, se mesmo assim a resposta vier em inglês, o Jarvis pede a tradução antes de mostrar e falar. Ele também ganhou uma pasta onde
pode gravar arquivos (zip de projeto, relatórios): `/workspace/.hermes-saida`.

**Escritório virtual (🏢 no painel).** Uma sala por agente (acende quando trabalha, com o que está fazendo e há quanto tempo),
a sala de comando do Jarvis, a consultoria do Hermes, a sala de automação e o quadro de rotinas com os resultados.

**Rotinas com n8n.** O n8n roda num contêiner separado e chama o Jarvis/Hermes por um gatilho protegido por token
(`/api/gatilho`). Em rotina, o Jarvis roda sem as ferramentas de edição e com commit, push, deploy, banco e envio de arquivos
bloqueados: só analisa, testa e manda relatório (painel e Telegram).

**Aplicar (na VPS):**
```bash
cd ~/jarvis/container && git pull
docker compose build
docker compose --profile web --profile telegram up -d
./hermes-configurar.sh --portugues      # só atualiza a personalidade do Hermes (mantém o modelo)
./automacoes-configurar.sh              # liga o n8n, cria o token e importa 4 rotinas de exemplo (desativadas)
sudo tailscale serve --bg --https=5678 http://127.0.0.1:5678
```
Abra `https://<sua-vps>.ts.net:5678`, crie o usuário do n8n, revise as rotinas "Jarvis · …" e ative as que quiser.
Ctrl+F5 no painel e clique em 🏢.

**Rotinas de exemplo:** pesquisa semanal (Hermes, segunda 8h) · check-up diário do projeto (Jarvis, 7h30) ·
revisão de segurança (Hermes, sexta 18h) · alerta de erro por webhook (Jarvis analisa o log e avisa no Telegram).

**Criar outra rotina:** duplique um exemplo no n8n e troque o JSON do nó HTTP: `acao` = `hermes`, `jarvis`, `pesquisar`,
`ideia` ou `avisar`; `texto` = o pedido; `projeto` = pasta (vazio = projeto atual); `avisar: true` manda no Telegram.

**Desligar:** `docker compose --profile automacoes stop n8n` (o resto continua igual).

## Jarvis 1.8: voz do Hermes e cérebro com linhas de pensamento

- **Voz do Hermes:** as respostas do `/hermes` vêm faladas com outro timbre (painel e Telegram). Troque em `HERMES_VOICE`
  e `HERMES_VOICE_TOM` no `.env.claude`. Com 🔊 em "nunca", ele não fala.
- **Cérebro novo:** linhas de pensamento viajam entre as regiões do cérebro; cada agente acende a sua região e o nome aparece ao lado.
- **Para aplicar** (as imagens e a página ficam dentro da imagem do docker, por isso o `build` é necessário):
  `git pull && docker compose build && docker compose --profile web --profile telegram up -d` e Ctrl+F5 no painel.

## Jarvis 1.7.1: correção do Hermes + holograma novo

- **Erro "Anthropic rejected your API key / invalid x-api-key":** o Hermes ia direto para a Anthropic em vez do seu gateway.
  Agora o script entrega o endereço do gateway ao Hermes (arquivo `.env.hermes`, só com o necessário) e, se ainda falhar,
  tenta sozinho o formato OpenAI do gateway. Basta rodar de novo: `git pull && docker compose build && ./hermes-configurar.sh`
- **Modelo da Nous (opcional):** `./hermes-configurar.sh --nous` (conta no Nous Portal; traz navegador, busca, voz e imagens).
- **Teste real:** em tarefas com tela, o Hermes usa a prévia como um cliente e relata bugs.
- **Painel:** holograma novo (cérebro e rosto) e um holograma dourado que aparece enquanto o Hermes trabalha. Ctrl+F5 no painel.

## Jarvis 1.7: Hermes Agent como ajudante

O Hermes Agent (Nous Research, MIT) roda num contêiner separado e o Jarvis pede ajuda a ele.

**Ligar (uma vez), na VPS:**
```bash
cd ~/jarvis/container && git pull
docker compose build
./hermes-configurar.sh
```
O script baixa a imagem oficial, configura o Hermes com o MESMO gateway do `.env.claude` (chave e `ANTHROPIC_BASE_URL`),
cria a `HERMES_API_KEY`, reinicia o painel e o Telegram e testa a conexão. Outro modelo: `./hermes-configurar.sh <ID>`
(ou `HERMES_MODELO=` no `.env.claude`).

**Usar:** `/hermes <pedido>` no painel ou no Telegram. Os agentes também podem chamar `jarvis-hermes`.

**Segurança:** sem porta publicada (só a rede interna do docker), `/workspace` montado só para leitura, sem GH_TOKEN,
sem Telegram próprio. As respostas dele são tratadas como informação, nunca como ordem.

**Se não funcionar:**
- `docker compose --profile hermes logs --tail 80 hermes`
- Modelo não aceito: `docker compose --profile hermes exec -it hermes hermes model` e escolha Anthropic ou "Custom endpoint"
  com a URL do gateway.
- Desligar: `docker compose --profile hermes stop hermes` (o resto do Jarvis continua igual).

## Jarvis 1.6.2: modelos do seu gateway

- `/modelos` (ou 🛰️ no guia ❔ do painel) pergunta ao gateway (`ANTHROPIC_BASE_URL`) quais modelos ele oferece, agora.
- `/modelo <ID>` aceita qualquer ID do gateway (ex.: `anthropic/claude-opus-5-5`) e avisa se o ID não está na lista.
- Para os agentes usarem outros modelos: `ANTHROPIC_DEFAULT_OPUS_MODEL`, `..._SONNET_MODEL` e `..._HAIKU_MODEL` no `.env.claude`, depois `docker compose --profile web --profile telegram up -d`.
- Se o gateway não tiver a lista, a mensagem diz o motivo (ex.: chave recusada) e o resto continua igual.

## Jarvis 1.6: vários projetos ao mesmo tempo
- Cada projeto tem a sua própria execução: dá para mandar uma demanda no A, trocar para o B e mandar outra.
- Limite padrão de 2 projetos simultâneos (`JARVIS_MAX_PARALELO` no `.env.claude`). Cada um consome memória e tokens.
- Painel: projetos trabalhando aparecem com ⏳; Telegram: mensagens marcadas com [projeto]; /status lista todos.
- Restauração: branch `versao-1.5.0`.
