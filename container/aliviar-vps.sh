#!/usr/bin/env bash
# A VPS trava, cai ou nem o SSH responde? Este comando mostra o motivo e acerta a máquina para o Jarvis caber nela.
#
#   ./aliviar-vps.sh ver       só mostra: memória, swap, disco, processador e o que derrubou da última vez
#   ./aliviar-vps.sh           acerta (swap, limites por serviço, freio de emergência) e liga o Jarvis uma parte por vez
#
# Travou de novo antes de conseguir entrar? No console do site da hospedagem, logo depois de ligar a VPS:
#   systemctl disable --now docker docker.socket
# Isso só deixa o Jarvis desligado (nada é apagado). O SSH volta e aí é só rodar este comando.
set -Eeuo pipefail
export LC_ALL=C.UTF-8
cd "$(dirname "${BASH_SOURCE[0]}")"
SWAPF="${JARVIS_SWAPFILE:-/swapfile-jarvis}"
LIB="${DOCKER_DADOS:-/var/lib/docker}"

diz()   { echo "$*"; }
ok()    { echo "✔ $*"; }
aviso() { echo "⚠ $*"; }
erro()  { echo "❌ $*" >&2; exit 1; }
mem()   { awk -v k="$1:" '$1==k{printf "%d", $2/1024}' /proc/meminfo; }   # em MB
livre_mb() { df -PBM "$1" | awk 'NR==2{print $4+0}'; }
gb()    { awk -v m="$1" 'BEGIN{printf (m>=1024 ? "%.1f GB" : "%d MB"), (m>=1024 ? m/1024 : m)}'; }

ver() {
  local r s d n
  r="$(mem MemTotal)"; s="$(mem SwapTotal)"; d="$(livre_mb /)"; n="$(nproc)"
  echo "== A máquina"
  echo "Memória: $(gb "$r") (livre agora: $(gb "$(mem MemAvailable)")) · Swap: $(gb "$s") · Processador: $n núcleo(s) · Disco livre: $(gb "$d")"
  echo "Carga (1, 5 e 15 min): $(cut -d' ' -f1-3 /proc/loadavg)   (acima de $n = processador na fila)"
  if command -v vmstat >/dev/null 2>&1; then
    vmstat 1 3 | awk 'NR==2{for(i=1;i<=NF;i++) c[$i]=i} END{printf "Processador: ocioso %s%% · esperando o disco %s%% · tomado pela hospedagem %s%%\n", $c["id"], $c["wa"], $c["st"]}'
  fi
  echo; echo "== O que mais usa memória agora"
  ps -eo rss,pcpu,comm --sort=-rss | awk 'NR>1 && NR<=8{printf "  %6d MB  %5s%% cpu  %s\n", $1/1024, $2, $3}'
  if docker info >/dev/null 2>&1; then
    echo; echo "== Por serviço do Jarvis"
    timeout 40 docker stats --no-stream --format '  {{.Name}}	{{.MemUsage}}	{{.CPUPerc}}' 2>/dev/null | sort || true
  fi
  if command -v journalctl >/dev/null 2>&1; then
    local m; m="$( { journalctl -k -b -1 --no-pager; journalctl -k -b 0 --no-pager; } 2>/dev/null | grep -iE 'out of memory|oom-kill|oom_reaper|hung_task|blocked for more than|no space left' | sed -E 's/^([A-Za-z]+ +[0-9]+ [0-9:]+) [^ ]+ kernel: (\[[^]]*\] )?/\1 /' | cut -c1-170 | tail -6 || true)"
    echo; echo "== Registro da máquina (desta vez e da anterior)"
    if [ -n "$m" ]; then sed 's/^/  /' <<< "$m"; else echo "  nada sobre falta de memória ou de disco (travamento total às vezes não deixa registro)"; fi
  fi
  echo; echo "== Conclusão"
  local motivo=0
  if [ "$r" -lt 3500 ]; then aviso "Memória pequena para o Jarvis: $(gb "$r"). O mínimo é 4 GB com swap; o confortável é 8 GB."; motivo=1; fi
  if [ "$s" -lt 1000 ] && [ "$r" -lt 15000 ]; then aviso "Sem swap (memória reserva no disco). Sem ela, quando a memória enche a VPS inteira congela, até o SSH."; motivo=1; fi
  if [ "$d" -lt 5000 ]; then aviso "Disco quase cheio: $(gb "$d") livres."; sobras; motivo=1; fi
  [ "$motivo" = 1 ] || diz "Memória, swap e disco parecem suficientes. Se travou, o motivo está na lista acima (carga ou um processo específico)."
}

sobras() {   # o que a mudança de servidor deixou para trás
  local x
  x="$(ls -d "$HOME"/jarvis-mudanca-*/ "$HOME"/*-antes-2* 2>/dev/null || true)"
  [ -n "$x" ] || return 0
  echo "  Sobras da mudança que ocupam espaço (apague só depois que tudo estiver funcionando):"
  # shellcheck disable=SC2086
  du -sh $x 2>/dev/null | sed 's/^/    /'
}

criar_swap() {
  local r s d alvo; r="$(mem MemTotal)"; s="$(mem SwapTotal)"; d="$(livre_mb /)"
  alvo=4096; [ "$r" -gt 15000 ] && alvo=2048
  if [ "$s" -ge $((alvo * 3 / 4)) ]; then ok "Swap: $(gb "$s")"; return 0; fi
  alvo=$((alvo - s))
  if [ "$d" -lt $((alvo + 3000)) ]; then alvo=$(( (d - 3000) / 1024 * 1024 )); fi
  if [ "$alvo" -lt 1000 ]; then aviso "Sem espaço no disco para criar o swap ($(gb "$d") livres)."; sobras; return 0; fi
  if [ -e "$SWAPF" ]; then swapoff "$SWAPF" 2>/dev/null || true; rm -f "$SWAPF"; fi
  diz "→ Criando $(gb "$alvo") de swap…"
  ( umask 077; fallocate -l "${alvo}M" "$SWAPF" 2>/dev/null || dd if=/dev/zero of="$SWAPF" bs=1M count="$alvo" status=none )
  chmod 600 "$SWAPF"
  if mkswap "$SWAPF" >/dev/null 2>&1 && { swapon "$SWAPF" 2>/dev/null || { dd if=/dev/zero of="$SWAPF" bs=1M count="$alvo" status=none && mkswap "$SWAPF" >/dev/null && swapon "$SWAPF" 2>/dev/null; }; }; then
    grep -qE "^${SWAPF}[[:space:]]" /etc/fstab || echo "$SWAPF none swap sw 0 0" >> /etc/fstab
    printf 'vm.swappiness=20\nvm.vfs_cache_pressure=80\n' > /etc/sysctl.d/90-jarvis.conf; sysctl -q -p /etc/sysctl.d/90-jarvis.conf 2>/dev/null || true
    ok "Swap criado e fica valendo depois de reiniciar."
  else rm -f "$SWAPF"; aviso "Esta VPS não aceita swap (a hospedagem bloqueia). Nesse caso só mais memória resolve."; fi
}

freio() {   # earlyoom: encerra o processo mais pesado ANTES de a máquina congelar (SSH, Docker e Tailscale ficam protegidos)
  if ! command -v earlyoom >/dev/null 2>&1; then
    command -v apt-get >/dev/null 2>&1 || return 0
    diz "→ Instalando o freio de emergência (earlyoom)…"
    { DEBIAN_FRONTEND=noninteractive apt-get install -y -qq earlyoom || { apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq earlyoom; }; } >/dev/null 2>&1 || { aviso "Não consegui instalar o earlyoom (sem ele funciona, só sem esse freio)."; return 0; }
  fi
  cat > /etc/default/earlyoom <<'F'
# Jarvis (aliviar-vps.sh): age com menos de 6% de memória E menos da metade do swap livres
EARLYOOM_ARGS="-r 3600 -m 6 -s 50 --avoid '^(sshd|systemd|systemd-.*|dockerd|containerd|containerd-shim.*|tailscaled|init|mariadbd|mysqld)$'"
F
  systemctl enable --now earlyoom >/dev/null 2>&1 && systemctl restart earlyoom >/dev/null 2>&1 && ok "Freio de emergência ligado." || aviso "O earlyoom não ligou."
}

em_mb() { case "$1" in *[gG]) echo $(( ${1%[gG]} * 1024 ));; *[mM]) echo "${1%[mM]}";; *) echo 999999;; esac; }
limite() {   # limite NOME valor: só diminui; se você já tinha posto um menor, fica o seu
  local atual; atual="$(grep -E "^$1=" .env 2>/dev/null | tail -1 | cut -d= -f2- || true)"
  if [ -n "$atual" ] && [[ "$atual" =~ ^[0-9]+[gGmM]$ ]] && [ "$(em_mb "$atual")" -le "$(em_mb "$2")" ]; then return 0; fi
  touch .env; { grep -vE "^$1=" .env || true; } > .env.novo; [ -s .env.novo ] && [ -n "$(tail -c1 .env.novo)" ] && echo >> .env.novo
  echo "$1=$2" >> .env.novo; chmod --reference=.env .env.novo; mv .env.novo .env
}
limites() {
  local r; r="$(mem MemTotal)"
  if [ "$r" -ge 15000 ]; then ok "Limites por serviço: os normais (memória de sobra)."; return 0; fi
  if [ "$r" -ge 7000 ]; then
    limite JARVIS_MEM_DEV 2g; limite JARVIS_MEM_WEB 2200m; limite JARVIS_MEM_TELEGRAM 1500m; limite JARVIS_MEM_WHATSAPP 600m; limite JARVIS_MEM_N8N 700m
    limite JARVIS_MEM_BANCO 700m; limite JARVIS_MEM_EDITOR 1g; limite JARVIS_MEM_TGWEB 1200m; limite JARVIS_MEM_HERMES 1g
  else
    limite JARVIS_MEM_DEV 1200m; limite JARVIS_MEM_WEB 1500m; limite JARVIS_MEM_TELEGRAM 1000m; limite JARVIS_MEM_WHATSAPP 450m; limite JARVIS_MEM_N8N 500m
    limite JARVIS_MEM_BANCO 450m; limite JARVIS_MEM_EDITOR 600m; limite JARVIS_MEM_TGWEB 900m; limite JARVIS_MEM_HERMES 700m
  fi
  ok "Limites por serviço ajustados para $(gb "$r") de memória."
}

preparar() { criar_swap; freio; limites; }

segurar_partida() {   # com o Docker parado: tira o “liga sozinho” dos contêineres, senão todos voltam de uma vez e a VPS trava de novo
  local f
  for f in "$LIB"/containers/*/hostconfig.json; do
    [ -f "$f" ] && sed -i -E 's/"RestartPolicy":\{"Name":"(unless-stopped|always)"/"RestartPolicy":{"Name":"no"/' "$f"
  done
  return 0
}

aos_poucos() {
  local proj=jarvis querem s id disp total swl swt parou=""
  total="$(mem MemTotal)"
  querem="$(docker ps -a --filter "label=com.docker.compose.project=$proj" --format '{{.Label "com.docker.compose.service"}}' | sort -u)"
  [ -n "$querem" ] || erro "Não achei o Jarvis nesta VPS (nenhum contêiner). Se acabou de mudar de servidor: ./mudar-servidor.sh ligar"
  echo; diz "→ Ligando uma parte por vez (o essencial primeiro):"
  for s in mariadb dev jarvisweb telegram n8n whatsapp whatsapp2 whatsapp3 whatsapp4 whatsapp5 leitor vaultwarden cofre telegramweb web hermes sqlserver; do
    grep -qx "$s" <<< "$querem" || continue
    docker compose --profile '*' up -d --no-build --no-deps "$s" >/dev/null 2>&1 || { aviso "$s não ligou. Veja: docker compose --profile '*' logs --tail 30 $s"; continue; }
    sleep "${PAUSA:-20}"
    disp="$(mem MemAvailable)"; swt="$(mem SwapTotal)"; swl="$(mem SwapFree)"
    if [ "$disp" -lt $((total * 10 / 100)) ] && [ "$swl" -lt $((swt * 60 / 100 + 1)) ]; then
      docker compose --profile '*' stop -t 20 "$s" >/dev/null 2>&1 || true
      parou="$parou $s"; aviso "$s não coube: desliguei para a VPS não travar (sobraram $(gb "$disp"))."; continue
    fi
    id="$(docker compose --profile '*' ps -q "$s" 2>/dev/null | head -1)"; [ -n "$id" ] && docker update --restart unless-stopped "$id" >/dev/null 2>&1
    echo "  ✔ $(printf '%-12s' "$s") memória livre: $(gb "$disp")$( [ "$swt" -gt 0 ] && echo " · swap livre: $(gb "$swl")")"
  done
  echo
  if [ -n "$parou" ]; then aviso "Ficaram desligados por falta de memória:$parou. Para ter tudo ligado, esta VPS precisa de mais memória (8 GB ou mais)."
  else ok "Tudo ligado."; fi
}

case "${1:-}" in
  ver) ver ;;
  preparar) [ "$(id -u)" = 0 ] || erro "Rode como root."; preparar ;;   # usado pelo mudar-servidor.sh
  "")
    [ "$(id -u)" = 0 ] || erro "Rode como root (sudo ./aliviar-vps.sh)."
    ver
    echo; echo "== Acertando"
    if command -v systemctl >/dev/null 2>&1; then systemctl stop docker.socket docker >/dev/null 2>&1 || true; fi
    segurar_partida
    preparar
    if command -v systemctl >/dev/null 2>&1; then systemctl enable --now docker.socket docker >/dev/null 2>&1 || erro "O Docker não ligou. Veja: journalctl -u docker -n 30"; fi
    for _ in $(seq 1 30); do docker info >/dev/null 2>&1 && break; sleep 2; done
    aos_poucos
    echo; diz "Me mande esta tela inteira se algo ficou com ⚠."
    ;;
  *) sed -n '2,10p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//' ;;
esac
