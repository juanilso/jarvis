#!/usr/bin/env bash
# 🌐 Liga o Telegram Web num navegador que roda NO SERVIDOR, para você usar pelo painel (📨 Telegram → 🌐 Telegram Web)
# de qualquer aparelho, com o celular desligado. Rode na VPS, dentro da pasta container/:   ./telegramweb-configurar.sh
# Pode rodar de novo (mantém a senha e a sessão do Telegram). Para desligar: ./telegramweb-configurar.sh desligar
# Diagnóstico (não mostra a senha):  ./telegramweb-configurar.sh status · reiniciar: ./telegramweb-configurar.sh reiniciar
#
# Segurança: o navegador só escuta em 127.0.0.1 e sai para você pelo Tailscale (como o cofre), com usuário e senha
# próprios (.env.telegramweb, que só este contêiner lê). Fica numa rede Docker só dele: os agentes não o alcançam.
set -euo pipefail
cd "$(dirname "$0")"
ENV=.env.telegramweb
PORTA_TS=8443

if [ "${1:-}" = "status" ]; then   # diagnóstico: mande a saída inteira para o Jarvis
  echo "== contêiner =="; docker ps -a --filter name=jarvis-telegram-web --format '{{.Names}}  {{.Status}}' || true
  echo "== últimas linhas do log =="; docker logs --tail 40 jarvis-telegram-web 2>&1 | sed -E 's/(PASSWORD=)[^ ]+/\1***/' || true
  echo "== resposta local (127.0.0.1:3101) =="
  curl -s -o /dev/null -w 'sem senha: HTTP %{http_code}\n' http://127.0.0.1:3101/ || echo "não respondeu"
  U="$(grep -E '^CUSTOM_USER=' "$ENV" 2>/dev/null | cut -d= -f2-)"; S="$(grep -E '^PASSWORD=' "$ENV" 2>/dev/null | cut -d= -f2-)"
  curl -s -D - -o /dev/null -u "$U:$S" http://127.0.0.1:3101/ 2>/dev/null | grep -iE '^(HTTP|x-frame-options|content-security-policy)' || echo "com senha: não respondeu"
  echo "== tailscale serve =="; tailscale serve status 2>&1 | head -20 || sudo tailscale serve status 2>&1 | head -20 || true
  echo "== memória livre =="; free -m | head -2
  exit 0
fi

VARS_LEVES=(  # deixa o vídeo leve para VPS sem placa de vídeo (dá para mudar no .env.telegramweb)
  "SELKIES_FRAMERATE=15,5-30"          # 15 quadros/s (o padrão é 60)
  "SELKIES_MANUAL_WIDTH=1280"          # tela fixa 1280x720 (o padrão é o tamanho da tela de quem abre, ex. 1920x1080)
  "SELKIES_MANUAL_HEIGHT=720"
  "SELKIES_ENCODER=h264enc,jpeg"       # h264 em 1º (o mais barato sem placa de vídeo)
  "SELKIES_VIDEO_BITRATE=2500,500-8000"
  "SELKIES_AUDIO_ENABLED=false"        # Telegram sem som no navegador do servidor
  "SELKIES_MICROPHONE_ENABLED=false"
  "NO_GAMEPAD=true"
)
garantir_leve() {
  for kv in "${VARS_LEVES[@]}"; do
    k="${kv%%=*}"; grep -qE "^${k}=" "$ENV" || printf '%s\n' "$kv" >> "$ENV"
  done
}

pasta_painel() {  # a pasta de configuração do painel vista do servidor (volume claude-config)
  docker inspect jarvis-voz-web -f '{{range .Mounts}}{{if eq .Destination "/home/dev/.claude"}}{{.Source}}{{end}}{{end}}' 2>/dev/null
}

reiniciar() {
  docker restart jarvis-telegram-web >/dev/null 2>&1 || docker compose --profile telegramweb up -d telegramweb >/dev/null 2>&1
  local D; D="$(pasta_painel)/telegramweb"
  if [ -n "$(pasta_painel)" ]; then
    mkdir -p "$D"; printf '{"ultimo_reinicio": %s, "motivo": "%s"}\n' "$(date +%s)" "$1" > "$D/ultimo.json"
    chown -R 1000:1000 "$D" 2>/dev/null || true
  fi
}

definir() {  # troca (ou acrescenta) uma variável no .env.telegramweb
  local k="$1" v="$2"
  if grep -qE "^${k}=" "$ENV"; then sed -i "s|^${k}=.*|${k}=${v}|" "$ENV"; else printf '%s=%s\n' "$k" "$v" >> "$ENV"; fi
}

if [ "${1:-}" = "minimo" ] || [ "${1:-}" = "leve" ]; then   # minimo = o mais leve possível · leve = o padrão da 2.20.1
  [ -f "$ENV" ] || { echo "Rode ./telegramweb-configurar.sh primeiro."; exit 1; }
  if [ "$1" = "minimo" ]; then
    definir SELKIES_FRAMERATE "8,5-30"; definir SELKIES_MANUAL_WIDTH 1024; definir SELKIES_MANUAL_HEIGHT 640
    definir SELKIES_ENCODER "jpeg,h264enc"; definir SELKIES_VIDEO_BITRATE "1200,500-8000"
    MSG="modo mínimo: 8 quadros/s, 1024x640 e só as partes da tela que mudam (jpeg)"
  else
    definir SELKIES_FRAMERATE "15,5-30"; definir SELKIES_MANUAL_WIDTH 1280; definir SELKIES_MANUAL_HEIGHT 720
    definir SELKIES_ENCODER "h264enc,jpeg"; definir SELKIES_VIDEO_BITRATE "2500,500-8000"
    MSG="modo leve: 15 quadros/s, 1280x720 (h264)"
  fi
  docker compose --profile telegramweb up -d --force-recreate telegramweb >/dev/null
  echo "✔ Telegram Web recriado no $MSG. A sessão do Telegram continua conectada."; exit 0
fi

if [ "${1:-}" = "reiniciar" ]; then
  reiniciar "pedido no terminal"; echo "✔ Telegram Web reiniciado (a sessão do Telegram continua conectada)."; exit 0
fi

if [ "${1:-}" = "vigiar" ]; then   # roda a cada minuto pelo cron: pedido do painel, travado, memória cheia, diário
  docker ps --format '{{.Names}}' | grep -qx jarvis-telegram-web || exit 0   # desligado: não liga sozinho
  P="$(pasta_painel)"; [ -n "$P" ] || exit 0
  D="$P/telegramweb"; mkdir -p "$D"; chown 1000:1000 "$D" 2>/dev/null || true
  date +%s > "$D/vigia"; chown 1000:1000 "$D/vigia" 2>/dev/null || true
  if [ -f "$D/reiniciar" ]; then rm -f "$D/reiniciar"; reiniciar "pedido no painel"; exit 0; fi
  COD="$(curl -s -o /dev/null -m 10 -w '%{http_code}' http://127.0.0.1:3101/ || echo 000)"
  if [ "$COD" != "401" ] && [ "$COD" != "200" ]; then
    N=$(( $(cat "$D/falhas" 2>/dev/null || echo 0) + 1 )); echo "$N" > "$D/falhas"
    if [ "$N" -ge 3 ]; then rm -f "$D/falhas"; reiniciar "não respondia (travado)"; fi
    exit 0
  fi
  rm -f "$D/falhas"
  MEM="$(docker stats --no-stream --format '{{.MemPerc}}' jarvis-telegram-web 2>/dev/null | tr -d '%' | cut -d. -f1)"
  if [ -n "$MEM" ] && [ "$MEM" -ge 92 ]; then reiniciar "memória quase cheia (${MEM}%)"; exit 0; fi
  if [ "$(date +%H:%M)" = "05:00" ]; then reiniciar "reinício diário das 5h"; fi
  exit 0
fi

instalar_vigia() {
  local LINHA="* * * * * $(pwd)/telegramweb-configurar.sh vigiar >/dev/null 2>&1"
  ( crontab -l 2>/dev/null | grep -v 'telegramweb-configurar.sh vigiar'; echo "$LINHA" ) | crontab - 2>/dev/null \
    && echo "✔ Vigia instalado (a cada minuto: reinício pedido no painel, travado, memória cheia e todo dia às 5h)." \
    || echo "⚠ Não consegui instalar o vigia no cron (rode como o usuário que usa o docker)."
}

if [ "${1:-}" = "desligar" ]; then
  docker compose --profile telegramweb stop telegramweb || true
  ( crontab -l 2>/dev/null | grep -v 'telegramweb-configurar.sh vigiar' ) | crontab - 2>/dev/null || true
  command -v tailscale >/dev/null 2>&1 && tailscale serve --https=$PORTA_TS off >/dev/null 2>&1 || true
  echo "✔ Telegram Web desligado (a sessão continua guardada; para apagar: docker volume rm container_telegramweb-config)."
  exit 0
fi

if [ ! -f "$ENV" ]; then
  SENHA="$(openssl rand -base64 18 2>/dev/null | tr -d '/+=' | cut -c1-20 || head -c 15 /dev/urandom | od -An -tx1 | tr -d ' \n')"
  umask 077
  printf 'CUSTOM_USER=jarvis\nPASSWORD=%s\n' "$SENHA" > "$ENV"
  echo "✔ Criei o login do navegador em $ENV (usuário: jarvis · senha: $SENHA)"
  echo "  Guarde no seu cofre/gerenciador de senhas. Para trocar: edite $ENV e rode este script de novo."
fi
chmod 600 "$ENV"
garantir_leve

echo "→ Baixando e ligando o navegador (a primeira vez demora alguns minutos)…"
docker compose --profile telegramweb pull telegramweb >/dev/null
docker compose --profile telegramweb up -d telegramweb   # recria se os ajustes do .env mudaram
instalar_vigia

URL=""
if command -v tailscale >/dev/null 2>&1; then
  NOME="$(tailscale status --json 2>/dev/null | python3 -c 'import json,sys;print(json.load(sys.stdin)["Self"]["DNSName"].rstrip("."))' 2>/dev/null || true)"
  if [ -n "$NOME" ]; then
    tailscale serve --bg --https=$PORTA_TS http://127.0.0.1:3101 >/dev/null 2>&1 || sudo tailscale serve --bg --https=$PORTA_TS http://127.0.0.1:3101 >/dev/null 2>&1 || true
    URL="https://$NOME:$PORTA_TS"
  fi
fi

cat <<TXT

=== Pronto ===
1) No painel: 📨 Telegram → 🌐 Telegram Web  (ou direto: ${URL:-https://<sua-vps>.ts.net:$PORTA_TS})
   Entre com o usuário "jarvis" e a senha do $ENV.
2) Vai aparecer o QR Code do Telegram. No celular: Telegram → Configurações → Dispositivos →
   "Conectar dispositivo" e aponte para o QR Code. Só desta vez.
3) Pronto: a sessão fica guardada no servidor. Pode desligar o celular; abra pelo painel de qualquer aparelho.
   Ela aparece em Dispositivos como "Telegram Web" (dá para encerrar por lá a qualquer momento).
TXT
