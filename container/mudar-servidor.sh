#!/usr/bin/env bash
# Mudança de VPS sem perder memória: leva conversas, memória dos clientes e dos agentes, chaves, cofre, WhatsApp,
# leitor de pagamentos, projetos e o próprio código, num pacote protegido por senha, e confere tudo na chegada.
#
# Na VPS ANTIGA:
#   ./mudar-servidor.sh conferir                    só olha: o que vai, tamanho e o que NÃO vai (não para nada)
#   ./mudar-servidor.sh copiar root@IP-DA-NOVA      copia direto para a nova (não ocupa disco aqui)
#   ./mudar-servidor.sh copiar                      copia para uma pasta aqui mesmo (~/jarvis-mudanca-…)
#   ./mudar-servidor.sh voltar                      desistiu: religa a antiga
# Na VPS NOVA (dentro da pasta jarvis-mudanca-…):
#   ./mudar-servidor.sh restaurar                   instala e confere (não liga nada)
# Na VPS NOVA (dentro de ~/jarvis/container):
#   ./mudar-servidor.sh ligar                       liga o Jarvis, com o robô do WhatsApp pausado
#   ./mudar-servidor.sh whatsapp                    liga os números um por um e, no fim, o leitor de pagamentos
# Em qualquer uma: ./mudar-servidor.sh acompanhar   mostra o andamento (se o terminal cair, a cópia continua)
#
# Regra que protege o seu dinheiro: as duas NUNCA ficam ligadas juntas (responderia e renovaria em dobro, e o Telegram
# derruba a sessão do leitor de pagamentos). Por isso a antiga fica travada depois da mudança de verdade, e a nova só
# liga com um pacote feito com a antiga já parada.
set -Eeuo pipefail
umask 077
export LC_ALL=C.UTF-8   # acentos contam como uma letra

AQUI="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
IMG=jarvis-dev:latest
TRAVA="ESTE-JARVIS-MUDOU-DE-SERVIDOR--para-religar-aqui-use-mudar-servidor-voltar.yml"
LOG="$HOME/jarvis-mudanca.log"
TMP=""; SENHA=""; COMECOU=0; INCOMPLETO=0; DESTINO_SSH=""; PORTA_SSH=22; PACOTE=""; PARADOS=""; SSHO=()

diz()   { echo "$*"; }
ok()    { echo "✔ $*"; }
aviso() { echo "⚠ $*"; }
erro()  { echo "❌ $*" >&2; exit 1; }
sim()   { local r; read -rp "$1 [s/N] " r; [[ "$r" =~ ^[sSyY] ]]; }
coluna() { local t="$1"; while [ ${#t} -lt "$2" ]; do t="$t "; done; printf '%s' "$t"; }
tamanho() { numfmt --to=iec --suffix=B "${1:-0}" 2>/dev/null || echo "$1 bytes"; }
ler()   { grep -E "^$1=" "$2" 2>/dev/null | tail -1 | cut -d= -f2- || true; }

religar() { docker compose --profile '*' start "$@" >/dev/null 2>&1 || docker compose --profile '*' up -d --no-build "$@" >/dev/null 2>&1; }
limpar_tmp() { [ -n "$TMP" ] && rm -rf "$TMP"; TMP=""; }
sair() {   # se algo falhar no meio da cópia, a VPS antiga volta a funcionar sozinha
  local cod=$?
  trap - EXIT
  trap '' INT TERM HUP PIPE   # um segundo Ctrl-C não pode deixar o Jarvis desligado
  set +e
  if [ -n "$PARADOS" ]; then
    echo; echo "→ Religando o Jarvis desta VPS…"
    # shellcheck disable=SC2086
    if religar $PARADOS; then echo "✔ Tudo ligado de novo aqui."
    else echo "❌ Não consegui religar sozinho. Rode: docker compose --profile '*' up -d --no-build $PARADOS"; fi
  fi
  if [ "$INCOMPLETO" = 1 ] && [[ "$PACOTE" == */jarvis-mudanca-* ]]; then   # pacote pela metade não serve: só ocupa disco
    if [ -n "$DESTINO_SSH" ]; then remoto "rm -rf '$PACOTE'" 2>/dev/null; else rm -rf "$PACOTE"; fi
  fi
  [ ${#SSHO[@]} -gt 0 ] && ssh "${SSHO[@]}" -O exit "$DESTINO_SSH" >/dev/null 2>&1
  limpar_tmp
  [ "$cod" -ne 0 ] && [ "$COMECOU" = 1 ] && echo "❌ Parou antes do fim (código $cod)."
  exit "$cod"
}
trap sair EXIT
trap 'exit 130' INT TERM

precisa() {
  local c
  for c in docker openssl python3 gzip sha256sum tar; do command -v "$c" >/dev/null 2>&1 || erro "Falta o programa '$c' nesta VPS. Instale: apt-get install -y $c"; done
  docker info >/dev/null 2>&1 || erro "O Docker não respondeu. Rode como root (ou com o usuário que usa o Docker)."
  local v; v="$(docker compose version --short 2>/dev/null | tr -d v || true)"
  [ -n "$v" ] || erro "Falta o Docker Compose (docker compose)."
  [ "$(printf '%s\n2.24.0\n' "$v" | sort -V | head -1)" = "2.24.0" ] || erro "Docker Compose $v é antigo: atualize o Docker (precisa do 2.24 ou mais novo)."
}

continua_se_cair() {   # daqui em diante não há mais perguntas: pode fechar o terminal ou o celular
  trap '' HUP; COMECOU=1
  : > "$LOG"
  exec > >(trap '' INT TERM HUP; exec tee -a "$LOG") 2>&1 < /dev/null
  diz "(Se o terminal cair, continua sozinho. Para ver o andamento: ./mudar-servidor.sh acompanhar)"
}

no_contentor() {   # no_contentor <origem> <comando sh>   (origem = volume ou pasta, só leitura, sem rede)
  docker run --rm --network none --user 0 --entrypoint sh -v "$1":/de:ro "$IMG" -c "$2"
}
medir() { no_contentor "$1" 'find /de -type f -printf "%s\n" | awk "{n++; s+=\$1} END {printf \"%d %.0f\n\", n, s}"'; }

projeto() {
  local p; p="$(docker inspect jarvis-dev -f '{{index .Config.Labels "com.docker.compose.project"}}' 2>/dev/null || true)"
  echo "${p:-jarvis}"
}
volumes() {   # nome-no-docker <tab> nome-no-compose
  docker volume ls -q --filter "label=com.docker.compose.project=$1" | while read -r v; do
    printf '%s\t%s\n' "$v" "$(docker volume inspect "$v" -f '{{index .Labels "com.docker.compose.volume"}}')"
  done
}
servicos_ligados() { docker ps --filter "label=com.docker.compose.project=$1" --format '{{.Label "com.docker.compose.service"}}' | sort -u; }
pasta_projetos() {   # de onde o /workspace vem (respeita o PROJETOS_DIR do .env)
  docker compose --profile '*' config --format json 2>/dev/null | python3 -c '
import json, sys
for v in json.load(sys.stdin)["services"]["dev"]["volumes"]:
    if v.get("target") == "/workspace":
        print(v["source"])'
}

contar_memoria() {   # contar_memoria <volume claude-config> <pasta dos projetos>  →  nome <tab> quantidade
  docker run --rm -i --network none --user 0 --entrypoint python3 -v "$1":/c:ro -v "$2":/w:ro "$IMG" - <<'PY'
import glob, json, os
def arqs(*m):
    return sum(len(glob.glob(p, recursive=True, include_hidden=True)) for p in m)
def itens(*m):
    n = 0
    for p in m:
        for a in glob.glob(p):
            try:
                d = json.load(open(a, encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if isinstance(d, dict) and len(d) <= 6:  # {"lista": [...], "versao": 1}: conta o que está dentro
                dentro = [len(v) for v in d.values() if isinstance(v, (list, dict))]
                n += sum(dentro) if dentro else len(d)
            else:
                n += len(d) if isinstance(d, (list, dict)) else 0
    return n
A = "/c/atendimento*"
for nome, n in [
    ("Conversas de clientes", arqs(A + "/caixa/*.jsonl")),
    ("Históricos que a Juliana lê", arqs(A + "/conversas/*.json")),
    ("Memórias de clientes", arqs(A + "/memorias/*.json")),
    ("Pagamentos anotados", itens(A + "/pagamentos.json")),
    ("Lições e cérebro do atendimento", itens(A + "/licoes.json") + arqs(A + "/cerebro/**/*.*")),
    ("Históricos do painel", arqs("/c/historico-web/**/*.*")),
    ("Notas e memória dos agentes", arqs("/w/.jarvis-conhecimento/**/*.md", "/w/.jarvis-kb/**/*.*")),
    ("Projetos", sum(1 for d in os.scandir("/w") if d.is_dir() and not d.name.startswith("."))),
]:
    print(f"{nome}\t{n}")
PY
}

nome_tailscale() {
  command -v tailscale >/dev/null 2>&1 || return 0
  tailscale status --json 2>/dev/null | python3 -c 'import json,sys;print((json.load(sys.stdin).get("Self") or {}).get("DNSName","").rstrip("."))' 2>/dev/null || true
}
portas_tailscale() {   # serve|funnel <tab> porta <tab> caminho <tab> destino
  command -v tailscale >/dev/null 2>&1 || return 0
  tailscale serve status --json 2>/dev/null | python3 -c '
import json, sys
try:
    d = json.load(sys.stdin) or {}
except ValueError:
    d = {}
fun = d.get("AllowFunnel") or {}
for hp, w in sorted((d.get("Web") or {}).items()):
    for cam, h in sorted((w.get("Handlers") or {}).items()):
        if h.get("Proxy"):
            print("\t".join(["funnel" if fun.get(hp) else "serve", hp.rsplit(":", 1)[-1], cam, h["Proxy"]]))' 2>/dev/null || true
}

# ------------------------------------------------------------------ VPS antiga

na_antiga() {
  cd "$AQUI"
  [ -f docker-compose.yml ] || erro "Rode dentro da pasta container do Jarvis (cd ~/jarvis/container)."
  if [ "$(ler COMPOSE_FILE .env)" = "$TRAVA" ]; then
    erro "Este Jarvis já mudou de servidor e está travado aqui. Se quer religar aqui: ./mudar-servidor.sh voltar"
  fi
  docker image inspect "$IMG" >/dev/null 2>&1 || erro "Não achei a imagem do Jarvis. Rode antes: docker compose build"
  PROJ="$(projeto)"; PASTA_PROJ="$(pasta_projetos)"; RAIZ="$(dirname "$AQUI")"
  [ -n "$PASTA_PROJ" ] && [ -d "$PASTA_PROJ" ] || erro "Não achei a pasta dos projetos (PROJETOS_DIR no .env)."
  volumes "$PROJ" > "$TMP/volumes"
  [ -s "$TMP/volumes" ] || erro "Não achei os dados do Jarvis nesta VPS (nenhum volume do projeto “$PROJ”)."
  VOL_CFG="$(awk -F'\t' '$2=="claude-config"{print $1}' "$TMP/volumes")"
  [ -n "$VOL_CFG" ] || erro "Não achei o volume da memória (claude-config)."
}

medir_tudo() {   # parte <tab> tipo <tab> origem <tab> arquivos <tab> bytes
  : > "$TMP/partes"
  local v n r
  r="$(medir "$RAIZ")";       printf 'codigo\tcodigo\t%s\t%s\t%s\n'     "$RAIZ" ${r% *} ${r#* } >> "$TMP/partes"
  r="$(medir "$PASTA_PROJ")"; printf 'projetos\tprojetos\t%s\t%s\t%s\n' "$PASTA_PROJ" ${r% *} ${r#* } >> "$TMP/partes"
  while IFS=$'\t' read -r v n; do
    r="$(medir "$v")"; printf 'vol-%s\tvolume\t%s\t%s\t%s\n' "$n" "$v" ${r% *} ${r#* } >> "$TMP/partes"
  done < "$TMP/volumes"
  TOTAL="$(awk -F'\t' '{s+=$5} END {printf "%.0f", s}' "$TMP/partes")"
}

mostrar_inventario() {
  echo; echo "O que vai junto ($(tamanho "$TOTAL")):"
  while IFS=$'\t' read -r p _t _o n b; do printf '  %-26s %8s arquivos  %s\n' "${p#vol-}" "$n" "$(tamanho "$b")"; done < "$TMP/partes"
  echo; echo "Memória de hoje:"
  while IFS=$'\t' read -r a b; do echo "  $(coluna "$a" 34) $b"; done < "$TMP/resumo"
  echo; echo "Ligados agora: $(tr '\n' ' ' < "$TMP/servicos")"
  local outros; outros="$(docker ps --format '{{.Names}}	{{.Label "com.docker.compose.project"}}' | awk -F'\t' -v p="$PROJ" '$2!=p{print $1}' | tr '\n' ' ')"
  [ -n "$outros" ] && aviso "Estes NÃO são do Jarvis e NÃO vão junto: $outros"
  local so; so="$(docker ps -a --filter "label=com.docker.compose.project=$PROJ" --filter status=exited --format '{{.Label "com.docker.compose.service"}}' | sort -u | tr '\n' ' ')"
  [ -n "$so" ] && diz "Desligados hoje (os dados vão, mas continuam desligados na nova): $so"
  return 0
}

cmd_conferir() {
  precisa; TMP="$(mktemp -d)"; na_antiga
  diz "→ Medindo (não para nada)…"
  servicos_ligados "$PROJ" > "$TMP/servicos"
  medir_tudo; contar_memoria "$VOL_CFG" "$PASTA_PROJ" > "$TMP/resumo"
  mostrar_inventario
  echo; diz "Espaço livre aqui: $(tamanho "$(livre "$HOME")"). A VPS nova precisa de uns $(tamanho $((TOTAL * 12 / 10 + 20000000000))) livres."
  diz "Processador daqui: $(uname -m). Memória daqui: $(awk '/MemTotal/{printf "%.0f GB", $2/1048576}' /proc/meminfo)."
}

livre() { df -PB1 "$1" | awk 'NR==2{print $4}'; }
remoto() { ssh "${SSHO[@]}" -n "$DESTINO_SSH" "$@"; }
saida() { if [ -n "$DESTINO_SSH" ]; then ssh "${SSHO[@]}" "$DESTINO_SSH" "umask 077; cat > '$PACOTE/$1'"; else cat > "$PACOTE/$1"; fi; }
soma_la() { if [ -n "$DESTINO_SSH" ]; then remoto "sha256sum '$PACOTE/$1'"; else sha256sum "$PACOTE/$1"; fi | cut -c1-64; }
compactar() { if command -v pigz >/dev/null 2>&1; then pigz -1; else gzip -1; fi; }
fechar() { openssl enc -aes-256-cbc -pbkdf2 -iter 300000 -salt -pass file:<(printf '%s' "$SENHA"); }
abrir()  { openssl enc -d -aes-256-cbc -pbkdf2 -iter 300000 -pass file:<(printf '%s' "$SENHA"); }

guardar() {   # guardar <arquivo> <comando que produz os dados…>: fecha com a senha, grava e relê para conferir
  local arq="$1" t p1 p2 bom; shift
  for t in 1 2 3; do
    rm -f "$TMP/f1" "$TMP/f2"; mkfifo "$TMP/f1" "$TMP/f2"; bom=1
    sha256sum < "$TMP/f1" | cut -c1-64 > "$TMP/claro" & p1=$!
    sha256sum < "$TMP/f2" | cut -c1-64 > "$TMP/fechado" & p2=$!
    "$@" | tee "$TMP/f1" | fechar | tee "$TMP/f2" | saida "$arq" || bom=0
    wait "$p1" "$p2" || bom=0
    [ "$bom" = 1 ] && [ "$(soma_la "$arq")" = "$(cat "$TMP/fechado")" ] && { printf '%s  %s\n' "$(cat "$TMP/fechado")" "$arq" >> "$TMP/CONFERIR.sha256"; return 0; }
    aviso "Falhou ao gravar $arq (tentativa $t de 3)."; sleep 5
  done
  erro "Não consegui gravar $arq. Veja o espaço livre e a conexão."
}
empacotar() {   # tar feito dentro do contêiner: lê tudo, com dono e permissões, sem depender do usuário daqui
  no_contentor "$1" 'tar -C /de --numeric-owner --xattrs --acls -S --warning=no-file-ignored --warning=no-file-changed -cf - .; r=$?; [ $r -le 1 ]' | compactar
}

pedir_senha_nova() {
  local b
  echo; diz "Crie uma senha para proteger o pacote (12 ou mais caracteres). Ela não fica gravada em lugar nenhum:"
  diz "sem ela o pacote não abre. Guarde no seu gerenciador de senhas."
  while :; do
    read -rsp "Senha: " SENHA; echo
    [ ${#SENHA} -ge 12 ] || { aviso "Muito curta: use 12 ou mais."; continue; }
    read -rsp "De novo: " b; echo
    [ "$SENHA" = "$b" ] && break
    aviso "As duas não são iguais."
  done
}

cmd_copiar() {
  local modo r nome_ts="" soltar=0
  while [ $# -gt 0 ]; do case "$1" in -p) PORTA_SSH="$2"; shift 2;; *@*) DESTINO_SSH="$1"; shift;; *) erro "Não entendi “$1”. Exemplo: ./mudar-servidor.sh copiar root@203.0.113.10";; esac; done
  [[ "$PORTA_SSH" =~ ^[0-9]+$ ]] || erro "Porta inválida: $PORTA_SSH"
  precisa; TMP="$(mktemp -d)"; na_antiga
  servicos_ligados "$PROJ" > "$TMP/servicos"
  diz "→ Medindo os dados…"; medir_tudo
  diz "  $(tamanho "$TOTAL") no total."

  local nome; nome="jarvis-mudanca-$(date +%Y%m%d-%H%M)"
  if [ -n "$DESTINO_SSH" ]; then
    SSHO=(-p "$PORTA_SSH" -o ControlMaster=auto -o "ControlPath=$TMP/ssh-%C" -o ControlPersist=12h -o StrictHostKeyChecking=accept-new -o ServerAliveInterval=20 -o ConnectTimeout=20)
    diz "→ Entrando na VPS nova (digite a senha DELA se pedir)…"
    r="$(ssh "${SSHO[@]}" "$DESTINO_SSH" 'echo "$HOME|$(uname -m)|$(df -PB1 "$HOME" | awk "NR==2{print \$4}")|$(cat /proc/sys/kernel/random/boot_id)"' < /dev/null)" || erro "Não consegui entrar em $DESTINO_SSH."
    IFS='|' read -r casa_la arq_la livre_la id_la <<< "$r"
    [ "$id_la" != "$(cat /proc/sys/kernel/random/boot_id)" ] || erro "$DESTINO_SSH é esta mesma VPS."
    [ "$arq_la" = "$(uname -m)" ] || aviso "O processador é diferente (aqui $(uname -m), lá $arq_la). Costuma funcionar, mas prefira uma VPS $(uname -m)."
    [ "$livre_la" -gt $((TOTAL * 2 + 15000000000)) ] || { aviso "A nova tem só $(tamanho "$livre_la") livres; o pacote mais os dados pedem uns $(tamanho $((TOTAL * 2 + 15000000000)))."; sim "Continuar assim mesmo?" || exit 1; }
    PACOTE="$casa_la/$nome"
  else
    [ "$(livre "$HOME")" -gt $((TOTAL + 1000000000)) ] || erro "Pouco espaço aqui ($(tamanho "$(livre "$HOME")") livres para $(tamanho "$TOTAL")). Copie direto para a nova: ./mudar-servidor.sh copiar root@IP"
    PACOTE="$HOME/$nome"
  fi

  echo; diz "Qual cópia você quer?"
  diz "  1) Ensaio: copia e LIGA aqui de novo no fim. Serve para testar a VPS nova sem pressa."
  diz "  2) Mudança de verdade: no fim a VPS antiga fica DESLIGADA e travada."
  while :; do read -rp "Digite 1 ou 2: " r; case "$r" in 1) modo=ensaio; break;; 2) modo=final; break;; esac; done
  nome_ts="$(nome_tailscale)"
  if [ "$modo" = final ] && [ -n "$nome_ts" ]; then
    echo; diz "O endereço do painel hoje é https://$nome_ts:8090"
    sim "Passar esse mesmo endereço para a VPS nova? (esta aqui vira ${nome_ts%%.*}-antiga)" && soltar=1
  fi
  pedir_senha_nova
  echo; aviso "Durante a cópia o Jarvis fica DESLIGADO aqui (painel, Telegram, WhatsApp e pagamentos)."
  sim "Começar agora?" || { diz "Nada foi feito."; exit 0; }

  continua_se_cair
  INCOMPLETO=1
  if [ -n "$DESTINO_SSH" ]; then remoto "umask 077; mkdir -p '$PACOTE'"; else mkdir -p "$PACOTE"; fi
  # versões exatas dos programas, para a nova não misturar mudança de servidor com atualização
  docker ps --filter "label=com.docker.compose.project=$PROJ" --format '{{.Names}}' | while read -r c; do
    i="$(docker inspect "$c" -f '{{.Config.Image}}')"; d="$(docker image inspect "$(docker inspect "$c" -f '{{.Image}}')" -f '{{range .RepoDigests}}{{println .}}{{end}}' 2>/dev/null | head -1)"
    case "$i" in jarvis-*) continue ;; esac   # as nossas são montadas na nova, nunca baixadas
    [ -n "$d" ] && printf '%s\t%s\n' "$i" "$d"
  done | sort -u > "$TMP/imagens" || true
  portas_tailscale > "$TMP/tailscale"
  diz "→ Desligando o Jarvis aqui…"
  PARADOS="$(tr '\n' ' ' < "$TMP/servicos")"
  docker compose --profile '*' stop -t 60 >/dev/null 2>&1
  [ -z "$(servicos_ligados "$PROJ")" ] || erro "Alguns serviços não pararam."
  medir_tudo; contar_memoria "$VOL_CFG" "$PASTA_PROJ" > "$TMP/resumo"
  : > "$TMP/CONFERIR.sha256"; : > "$TMP/partes2"
  local i=0 tot; tot="$(wc -l < "$TMP/partes")"
  while IFS=$'\t' read -r p t o n b <&3; do
    i=$((i + 1)); diz "→ [$i/$tot] ${p#vol-} ($(tamanho "$b"))"
    guardar "$p.jm" empacotar "$o"
    printf '%s\t%s\t%s\t%s\t%s\t%s\n' "$p" "$t" "$o" "$n" "$b" "$(cat "$TMP/claro")" >> "$TMP/partes2"
  done 3< "$TMP/partes"
  mkdir "$TMP/indice"
  mv "$TMP/partes2" "$TMP/indice/partes"; cp "$TMP/servicos" "$TMP/imagens" "$TMP/tailscale" "$TMP/resumo" "$TMP/indice/"
  { echo "FORMATO=1"; echo "MODO=$modo"; echo "PROJETO=$PROJ"; echo "MAQUINA=$(docker info -f '{{.ID}}')"; echo "ARQUITETURA=$(uname -m)"
    echo "MEMORIA=$(awk '/MemTotal/{printf "%d", $2/1024}' /proc/meminfo)"
    echo "NOME_TS=$nome_ts"; echo "PASTA=$(basename "$RAIZ")"; echo "TOTAL=$TOTAL"; echo "QUANDO=$(date '+%d/%m/%Y %H:%M')"
    echo "VIGIA_TGWEB=$(crontab -l 2>/dev/null | grep -c 'telegramweb-configurar.sh vigiar' || true)"; } > "$TMP/indice/info"
  guardar indice.jm tar -C "$TMP/indice" -cf - .
  saida mudar-servidor.sh < "$AQUI/mudar-servidor.sh"
  saida CONFERIR.sha256 < "$TMP/CONFERIR.sha256"
  if [ -n "$DESTINO_SSH" ]; then remoto "chmod 700 '$PACOTE/mudar-servidor.sh'"; else chmod 700 "$PACOTE/mudar-servidor.sh"; fi

  INCOMPLETO=0
  if [ "$modo" = final ]; then
    cp "$TMP/servicos" .mudanca-antiga
    [ -s .env ] && [ -n "$(tail -c1 .env)" ] && echo >> .env
    printf '%s\n' "COMPOSE_FILE=$TRAVA" >> .env
    PARADOS=""   # a partir daqui não religa mais aqui
    if [ "$soltar" = 1 ]; then
      if tailscale set --hostname="${nome_ts%%.*}-antiga" >/dev/null 2>&1; then echo "${nome_ts%%.*}" > .mudanca-nome; ok "Endereço ${nome_ts%%.*} liberado para a VPS nova."
      else aviso "Não consegui liberar o endereço. Rode: sudo tailscale set --hostname=${nome_ts%%.*}-antiga"; fi
    fi
  fi
  echo; ok "Cópia pronta e conferida: $PACOTE ($modo)"
  if [ "$modo" = final ]; then
    ok "Esta VPS ficou DESLIGADA e travada. Os dados continuam aqui, como reserva: não cancele ainda."
  fi
  echo; echo "Agora, na VPS NOVA:"
  [ -n "$DESTINO_SSH" ] || echo "   (antes, leve a pasta para lá:  scp -r $PACOTE root@IP-DA-NOVA:~/ )"
  echo "   cd ~/$nome && ./mudar-servidor.sh restaurar"
}

cmd_voltar() {
  cd "$AQUI"; precisa
  [ "$(ler COMPOSE_FILE .env)" = "$TRAVA" ] || erro "Este Jarvis não está travado: não há o que voltar."
  aviso "Só religue aqui se o Jarvis da VPS NOVA estiver desligado (na nova: cd ~/jarvis/container && docker compose --profile '*' stop)."
  diz "O que chegou na nova depois da mudança (conversas, pagamentos) não volta para cá."
  local r; read -rp "Digite NOVA DESLIGADA para continuar: " r
  [ "$r" = "NOVA DESLIGADA" ] || { diz "Nada foi feito."; exit 0; }
  grep -vxF "COMPOSE_FILE=$TRAVA" .env > .env.volta || true; mv .env.volta .env
  # shellcheck disable=SC2046
  religar $(tr '\n' ' ' < .mudanca-antiga) || erro "Não consegui ligar. Rode: docker compose --profile '*' up -d --no-build $(tr '\n' ' ' < .mudanca-antiga)"
  rm -f .mudanca-antiga
  if [ -s .mudanca-nome ]; then diz "Para ter o endereço antigo de volta, tire o nome da nova e rode: sudo tailscale set --hostname=$(cat .mudanca-nome)"; rm -f .mudanca-nome; fi
  ok "Jarvis ligado de novo nesta VPS."
}

# ------------------------------------------------------------------ VPS nova

abrir_parte() {   # abrir_parte <arquivo> <soma esperada> <comando que recebe os dados…>
  local arq="$1" soma="$2" p1 bom=1; shift 2
  rm -f "$TMP/f1"; mkfifo "$TMP/f1"
  sha256sum < "$TMP/f1" | cut -c1-64 > "$TMP/claro" & p1=$!
  abrir < "$PACOTE/$arq" | tee "$TMP/f1" | "$@" || bom=0
  wait "$p1" || bom=0
  [ "$bom" = 1 ] && { [ -z "$soma" ] || [ "$(cat "$TMP/claro")" = "$soma" ]; }
}
extrair_em() { gzip -dc | docker run --rm -i --network none --user 0 --entrypoint tar -v "$1":/para "$IMG" -C /para --numeric-owner --xattrs --acls -xpf -; }
extrair_aqui() { gzip -dc | tar -C "$1" --numeric-owner -xpf -; }

pausar_robos() {   # como root, mas devolvendo cada arquivo ao dono dele (na imagem real o dev é o 1001, não o 1000)
  docker run --rm -i --network none --user 0 --entrypoint python3 -v "$1":/c "$IMG" - <<'PY'
import glob, json, os
for a in glob.glob("/c/atendimento*/estado.json"):
    try:
        e = json.load(open(a, encoding="utf-8"))
    except (OSError, ValueError):
        continue
    if not isinstance(e, dict):
        continue
    e["ligado"] = False
    antes = os.stat(a)
    with open(a + ".tmp", "w", encoding="utf-8") as f:
        json.dump(e, f, ensure_ascii=False)
    os.chown(a + ".tmp", antes.st_uid, antes.st_gid)
    os.chmod(a + ".tmp", antes.st_mode & 0o777)
    os.replace(a + ".tmp", a)
PY
}

cmd_restaurar() {
  PACOTE="$(cd "${1:-$AQUI}" && pwd)"
  [ -f "$PACOTE/indice.jm" ] || erro "Rode dentro da pasta jarvis-mudanca-… que veio da VPS antiga."
  precisa; TMP="$(mktemp -d)"
  diz "→ Conferindo se o pacote chegou inteiro…"
  (cd "$PACOTE" && sha256sum --quiet -c CONFERIR.sha256) || erro "O pacote chegou incompleto. Copie de novo."
  mkdir "$TMP/indice"
  local t bom=0
  for t in 1 2 3; do
    read -rsp "Senha do pacote: " SENHA; echo
    if abrir_parte indice.jm "" tar -C "$TMP/indice" -xf - 2>/dev/null && [ "$(ler FORMATO "$TMP/indice/info")" = 1 ]; then bom=1; break; fi
    aviso "Senha errada."
  done
  [ "$bom" = 1 ] || erro "Não consegui abrir o pacote."
  local info="$TMP/indice/info" modo proj total dest existe
  modo="$(ler MODO "$info")"; proj="$(ler PROJETO "$info")"; total="$(ler TOTAL "$info")"
  [ "$(ler MAQUINA "$info")" != "$(docker info -f '{{.ID}}')" ] || erro "Esta é a VPS ANTIGA (de onde a cópia saiu). Rode isto na nova."
  ok "Pacote de $(ler QUANDO "$info") ($modo), $(tamanho "$total")."
  [ "$(ler ARQUITETURA "$info")" = "$(uname -m)" ] || aviso "Processador diferente do antigo ($(ler ARQUITETURA "$info") → $(uname -m))."
  local m_la m_aqui; m_la="$(ler MEMORIA "$info")"; m_aqui="$(awk '/MemTotal/{printf "%d", $2/1024}' /proc/meminfo)"
  if [ "$m_aqui" -lt 3500 ] || { [ -n "$m_la" ] && [ "$m_aqui" -lt $((m_la * 85 / 100)) ]; }; then
    aviso "Esta VPS tem menos memória que a antiga (${m_la:-?} MB → $m_aqui MB). Pode não aguentar tudo ligado."; sim "Continuar assim mesmo?" || exit 1
  fi
  [ "$(livre "$HOME")" -gt $((total + 12000000000)) ] || { aviso "Só $(tamanho "$(livre "$HOME")") livres aqui."; sim "Continuar assim mesmo?" || exit 1; }
  dest="${JARVIS_DESTINO:-$HOME/$(ler PASTA "$info")}"
  existe="$(docker volume ls -q --filter "label=com.docker.compose.project=$proj")"
  [ -z "$(servicos_ligados "$proj")" ] || erro "Há um Jarvis LIGADO nesta VPS. Restaurar por cima apagaria os dados dele, então não vou continuar."
  if [ -n "$existe" ]; then
    aviso "Já existe um Jarvis nesta VPS (de um ensaio?). Para continuar, os dados DELE serão apagados e trocados pelos do pacote."
    local r; read -rp "Digite TROCAR para continuar: " r; [ "$r" = TROCAR ] || { diz "Nada foi feito."; exit 0; }
  fi
  echo; diz "Vou instalar em $dest. A primeira vez demora (baixa e monta os programas)."
  continua_se_cair

  if [ "$(ler MODO "$dest/container/.mudanca/info")" = ensaio ]; then   # sobra do ensaio: já autorizou trocar
    local velhos; velhos="$(cd "$dest/container" && pasta_projetos || true)"
    docker ps -aq --filter "label=com.docker.compose.project=$proj" | xargs -r docker rm -f >/dev/null
    rm -rf "$dest" ${velhos:+"$velhos"}
  fi
  if [ -n "$existe" ]; then
    docker ps -aq --filter "label=com.docker.compose.project=$proj" | xargs -r docker rm -f >/dev/null
    echo "$existe" | xargs -r docker volume rm >/dev/null
  fi
  local p tipo orig n b soma alvo r agora; agora="$(date +%Y%m%d-%H%M%S)"
  [ -e "$dest" ] && mv "$dest" "$dest-antes-$agora"
  mkdir -p "$dest"
  diz "→ Código e chaves…"
  soma="$(awk -F'\t' '$1=="codigo"{print $6}' "$TMP/indice/partes")"
  abrir_parte codigo.jm "$soma" extrair_aqui "$dest" || erro "O código não abriu direito."
  cd "$dest/container"
  # swap, limites e freio de emergência ANTES de montar: sem swap, uma VPS pequena congela (nem o SSH responde)
  if [ "$(id -u)" = 0 ] && [ -x ./aliviar-vps.sh ]; then ./aliviar-vps.sh preparar || true; fi
  diz "→ Montando o Jarvis (é a parte mais demorada)…"
  docker compose build dev || erro "A montagem falhou. Rode de novo: ./mudar-servidor.sh restaurar"
  if grep -qx cofre "$TMP/indice/servicos"; then docker compose --profile cofre build cofre || erro "A montagem do cofre falhou."; fi
  diz "→ Baixando os outros programas na mesma versão da antiga…"
  while IFS=$'\t' read -r p r <&3; do
    if docker pull -q "$r" >/dev/null 2>&1 && docker tag "$r" "$p"; then ok "$p"
    else aviso "$p: a versão exata não está mais disponível; vou usar a mais nova."; docker pull -q "$p" >/dev/null 2>&1 || true; fi
  done 3< "$TMP/indice/imagens"

  local proj_novo falhas=0; proj_novo="$(pasta_projetos)"
  if [ -n "$(ls -A "$proj_novo" 2>/dev/null)" ]; then mv "$proj_novo" "$proj_novo-antes-$agora"; fi
  mkdir -p "$proj_novo"
  local vol_cfg=""
  while IFS=$'\t' read -r p tipo orig n b soma <&3; do
    case "$tipo" in
      volume)
        docker volume create --label "com.docker.compose.project=$proj" --label "com.docker.compose.volume=${p#vol-}" "$orig" >/dev/null
        [ "$p" = vol-claude-config ] && vol_cfg="$orig"; alvo="$orig" ;;
      projetos) alvo="$proj_novo" ;;
      *) continue ;;
    esac
    abrir_parte "$p.jm" "$soma" extrair_em "$alvo" || erro "${p#vol-} não abriu direito."
    r="$(medir "$alvo")"
    if [ "$r" = "$n $b" ]; then ok "${p#vol-}: $n arquivos, igual ao original"
    else aviso "${p#vol-}: esperava $n arquivos ($b bytes), chegaram ${r% *} (${r#* } bytes)"; falhas=$((falhas + 1)); fi
  done 3< "$TMP/indice/partes"

  contar_memoria "$vol_cfg" "$proj_novo" > "$TMP/resumo-novo"
  echo; echo "Memória:                              antiga → nova"
  while IFS=$'\t' read -r p n <&3; do
    r="$(awk -F'\t' -v k="$p" '$1==k{print $2}' "$TMP/resumo-novo")"
    [ "$r" = "$n" ] || falhas=$((falhas + 1))
    echo "  $([ "$r" = "$n" ] && echo ✔ || echo ❌) $(coluna "$p" 34) $n → $r"
  done 3< "$TMP/indice/resumo"
  # o robô começa pausado em todos os números: você confere e liga no painel
  pausar_robos "$vol_cfg" || erro "Os dados chegaram inteiros, mas não consegui deixar o robô pausado. NÃO ligue ainda: me mande a tela."
  rm -rf .mudanca; mkdir .mudanca; cp "$TMP/indice/"* .mudanca/
  [ "$falhas" = 0 ] || erro "$falhas conferência(s) não bateram. NÃO ligue ainda: me mande a tela."
  echo; ok "Tudo conferido: nada se perdeu."
  local sobra; sobra="$(ls -d "$dest"-antes-* "$proj_novo"-antes-* 2>/dev/null | tr '\n' ' ' || true)"
  [ -n "$sobra" ] && diz "Sobrou de uma tentativa anterior (pode apagar para liberar espaço): $sobra"
  if [ "$modo" = final ]; then echo; echo "Agora:  cd $dest/container && ./mudar-servidor.sh ligar"
  else echo; diz "Isto foi um ENSAIO: não ligue aqui, a antiga está funcionando. Quando quiser mudar de verdade, na ANTIGA rode de novo"
    diz "./mudar-servidor.sh copiar root@IP-DAQUI e escolha 2. Vai ser bem mais rápido: os programas já estão aqui."; fi
}

pronto_para_ligar() {
  cd "$AQUI"
  [ -f .mudanca/info ] || erro "Rode primeiro o restaurar, na pasta jarvis-mudanca-…"
  [ "$(ler MODO .mudanca/info)" = final ] || erro "O pacote restaurado aqui é de ENSAIO: a VPS antiga continua ligada. Faça a cópia definitiva (opção 2) antes de ligar."
  precisa
}

acertar_tailscale() {
  local antigo novo tipo porta cam destino
  antigo="$(ler NOME_TS .mudanca/info)"
  [ -n "$antigo" ] || return 0
  if ! command -v tailscale >/dev/null 2>&1 || [ -z "$(nome_tailscale)" ]; then
    aviso "Falta o Tailscale nesta VPS. Instale e entre com a MESMA conta, depois rode ./mudar-servidor.sh ligar de novo:"
    echo "     curl -fsSL https://tailscale.com/install.sh | sh && sudo tailscale up"; return 1
  fi
  novo="$(nome_tailscale)"
  if [ "$novo" != "$antigo" ]; then
    tailscale set --hostname="${antigo%%.*}" >/dev/null 2>&1 || sudo tailscale set --hostname="${antigo%%.*}" || true
    for _ in 1 2 3 4 5 6; do novo="$(nome_tailscale)"; [ "$novo" = "$antigo" ] && break; sleep 3; done
  fi
  if [ "$novo" = "$antigo" ]; then ok "Endereço de sempre: https://$novo:8090"
  else
    aviso "O endereço mudou: $antigo → $novo (o nome antigo ainda está com a outra VPS). Troquei nas configurações do servidor."
    find . -maxdepth 1 -name '.env*' ! -name '*.exemplo' -type f -exec sed -i "s|${antigo//./\\.}|$novo|g" {} +
    diz "  Confira também em Instagram → endereço público, se você usa."
  fi
  while IFS=$'\t' read -r tipo porta cam destino <&3; do
    local a=("$tipo" --bg "--https=$porta"); [ "$cam" = / ] || a+=("--set-path=$cam")
    tailscale "${a[@]}" "$destino" >/dev/null 2>&1 < /dev/null || sudo tailscale "${a[@]}" "$destino" >/dev/null 2>&1 < /dev/null || aviso "Não publiquei a porta $porta. Rode: sudo tailscale ${a[*]} $destino"
  done 3< .mudanca/tailscale
  ok "Endereços publicados no Tailscale."
}

cmd_ligar() {
  pronto_para_ligar
  acertar_tailscale || exit 1
  local base; base="$(grep -vE '^(whatsapp[0-9]*|leitor)$' .mudanca/servicos | tr '\n' ' ')"
  diz "→ Ligando: $base"
  if [ "$(id -u)" = 0 ] && [ -x ./aliviar-vps.sh ]; then ./aliviar-vps.sh preparar || true; fi
  local s_b
  for s_b in mariadb dev $(grep -vE '^(whatsapp[0-9]*|leitor|mariadb|dev)$' .mudanca/servicos); do   # uma parte por vez: tudo junto dá um pico que trava VPS pequena
    grep -qx "$s_b" .mudanca/servicos || continue
    docker compose --profile '*' up -d --no-build --no-deps "$s_b" > "$LOG" 2>&1 || { tail -n 8 "$LOG"; erro "$s_b não ligou. Me mande a tela."; }
    sleep 8
  done
  if [ "$(ler VIGIA_TGWEB .mudanca/info)" != 0 ] && command -v crontab >/dev/null 2>&1; then
    ( crontab -l 2>/dev/null | grep -v 'telegramweb-configurar.sh vigiar' || true; echo "* * * * * $AQUI/telegramweb-configurar.sh vigiar >/dev/null 2>&1" ) | crontab - || true
  fi
  if grep -qx jarvisweb .mudanca/servicos; then
    local i cod=000
    for i in $(seq 1 60); do cod="$(curl -s -o /dev/null -m 5 -w '%{http_code}' http://127.0.0.1:8090/ || true)"; [ "$cod" != 000 ] && break; sleep 2; done
    [ "$cod" != 000 ] && ok "Painel no ar." || aviso "O painel ainda não respondeu. Veja: docker logs --tail 50 jarvis-voz-web"
    diz "→ Testando as ligações com os seus sistemas a partir do IP novo (só consulta)…"
    docker compose exec -T jarvisweb python3 - <<'PY' || aviso "Não consegui rodar o teste."
import socket, sys
sys.path.insert(0, "/opt/jarvis-bots")
try:
    import painel_api
    if painel_api.configurado():
        r = painel_api.testar()
        print(("  " if r.get("ok") else "  ⚠ Painel de assinaturas: ") + str(r.get("msg", "")).splitlines()[0])
        if not r.get("ok"):
            print("     Se ele só aceita IPs liberados, libere o IP desta VPS nova.")
except Exception as e:  # noqa: BLE001
    print("  ⚠ painel de assinaturas:", type(e).__name__)
try:
    import servidores
    for s in servidores.listar():
        host, porta = s.get("host"), int(s.get("porta") or 22)
        if not host:
            continue
        try:
            socket.create_connection((host, porta), timeout=8).close()
            print(f"  ✔ servidor {s.get('nome')}")
        except OSError:
            print(f"  ⚠ servidor {s.get('nome')}: não abriu. Libere o IP desta VPS nova no firewall dele.")
except Exception as e:  # noqa: BLE001
    print("  ⚠ servidores:", type(e).__name__)
PY
  fi
  echo; ok "Jarvis ligado, com o robô do WhatsApp ⏸ PAUSADO."
  diz "Abra o painel, confira as conversas e a memória. Depois:  ./mudar-servidor.sh whatsapp"
}

situacao_numero() {
  docker compose exec -T -e N="$1" jarvisweb python3 - <<'PY' 2>/dev/null || echo ERRO
import json, os, urllib.error, urllib.request
n = os.environ["N"]
url = (os.environ.get("WAHA_URL", "http://whatsapp:3000") if n == "1" else os.environ.get(f"WAHA{n}_URL", f"http://whatsapp{n}:3000")).rstrip("/")
req = urllib.request.Request(f"{url}/api/sessions/{os.environ.get('WAHA_SESSAO', 'default')}", headers={"X-Api-Key": os.environ.get("WAHA_API_KEY", "")})
try:
    print(json.load(urllib.request.urlopen(req, timeout=10)).get("status", "?"))
except urllib.error.HTTPError as e:
    print("SEM_SESSAO" if e.code == 404 else "ERRO")
except Exception:  # noqa: BLE001
    print("ERRO")
PY
}

cmd_whatsapp() {
  pronto_para_ligar
  [ -n "$(docker ps -q --filter name='^jarvis-voz-web$')" ] || erro "Ligue primeiro o painel: ./mudar-servidor.sh ligar"
  local s n st i avisou
  while read -r s <&3; do
    n="${s#whatsapp}"; n="${n:-1}"
    diz "→ Número $n: ligando…"; docker compose --profile '*' up -d --no-build "$s" >/dev/null 2>&1 || { aviso "Não subiu. Veja: docker logs --tail 50 jarvis-$s"; continue; }
    avisou=0
    for i in $(seq 1 200); do
      st="$(situacao_numero "$n" | tail -1)"
      [ "$st" = WORKING ] && { ok "Número $n conectado."; break; }
      if [ "$avisou" = 0 ] && { [ "$st" = SCAN_QR_CODE ] || [ "$st" = SEM_SESSAO ] || [ "$i" -ge 15 ]; }; then
        avisou=1; diz "  Conecte no painel: 📱 WhatsApp → número $n → leia o QR code com o celular. Fico esperando (Enter = pular este)."
      fi
      if [ -t 0 ]; then read -rst 3 _ && { aviso "Número $n pulado."; break; }; else sleep 3; fi
      [ "$i" = 200 ] && aviso "Número $n não conectou a tempo. Conecte pelo painel quando puder."
    done
  done 3< <(grep -E '^whatsapp[0-9]*$' .mudanca/servicos || true)
  if grep -qx leitor .mudanca/servicos; then
    docker compose --profile '*' up -d --no-build leitor >/dev/null 2>&1 && ok "Leitor de pagamentos ligado: ele busca sozinho os avisos das últimas 24 horas." || aviso "O leitor de pagamentos não subiu. Veja: docker logs --tail 50 jarvis-leitor-pagamentos"
  fi
  echo; ok "Mudança concluída. O robô continua ⏸ pausado até você clicar em ▶️ no painel."
  diz "Deixe a VPS antiga guardada (desligada) por uns dias antes de cancelar."
  diz "Quando estiver tudo certo, apague o pacote daqui:  rm -r ~/jarvis-mudanca-*/"
}

case "${1:-}" in
  conferir)   cmd_conferir ;;
  copiar)     shift; cmd_copiar "$@" ;;
  voltar)     cmd_voltar ;;
  restaurar)  shift; cmd_restaurar "$@" ;;
  ligar)      cmd_ligar ;;
  whatsapp)   cmd_whatsapp ;;
  acompanhar) [ -f "$LOG" ] || erro "Nada em andamento."; trap - EXIT; exec tail -n 60 -f "$LOG" ;;
  *) sed -n '2,17p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//' ;;
esac
