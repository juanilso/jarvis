#!/usr/bin/env bash
# 🌐 Liga o Telegram Web num navegador que roda NO SERVIDOR, para você usar pelo painel (📨 Telegram → 🌐 Telegram Web)
# de qualquer aparelho, com o celular desligado. Rode na VPS, dentro da pasta container/:   ./telegramweb-configurar.sh
# Pode rodar de novo (mantém a senha e a sessão do Telegram). Para desligar: ./telegramweb-configurar.sh desligar
# Diagnóstico (não mostra a senha):  ./telegramweb-configurar.sh status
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

if [ "${1:-}" = "desligar" ]; then
  docker compose --profile telegramweb stop telegramweb || true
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

echo "→ Baixando e ligando o navegador (a primeira vez demora alguns minutos)…"
docker compose --profile telegramweb pull telegramweb >/dev/null
docker compose --profile telegramweb up -d telegramweb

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
