#!/usr/bin/env bash
# Liga mais um número de WhatsApp de ATENDIMENTO (a Juliana atende nele), com QR code próprio.
# Rode na VPS, dentro de container/, depois que o número 1 já estiver funcionando:
#   ./whatsapp-numero-configurar.sh 4 "Atendimento 4"   → liga o número 4 (o nome aparece no painel)
#   ./whatsapp-numero-configurar.sh 5 "Atendimento 5"   → liga o número 5
#   ./whatsapp-numero-configurar.sh 4 desligar          → desliga (a sessão do WhatsApp fica guardada)
# Também serve para o 2 (igual ao ./whatsapp2-configurar.sh). O 3 é o da auditoria: ./auditor-configurar.sh
# Os números 4 e 5 começam com a base de respostas, procedimentos, materiais e configurações do número 1,
# com a proteção de número NOVO (no máximo 10 mensagens por hora iniciadas pelo robô; ajuste no painel).
set -euo pipefail
cd "$(dirname "$0")"
N="${1:-}"
case "$N" in 2|4|5) ;; *) echo "Use: ./whatsapp-numero-configurar.sh 4 \"Nome\"   (números: 2, 4 ou 5)"; exit 1 ;; esac
ENV=.env.atendimento
[ -f .env.whatsapp ] && [ -f "$ENV" ] || { echo "Ligue primeiro o número 1: ./whatsapp-configurar.sh"; exit 1; }

gravar() {  # gravar CHAVE valor  (troca ou acrescenta no .env.atendimento)
  local tmp; tmp="$(mktemp)"
  { grep -vE "^$1=" "$ENV" || true; printf '%s=%s\n' "$1" "$2"; } > "$tmp"
  cat "$tmp" > "$ENV"; rm -f "$tmp"; chmod 600 "$ENV"
}

if [ "${2:-}" = "desligar" ]; then
  gravar "WHATSAPP$N" 0
  docker compose --profile "whatsapp$N" stop "whatsapp$N" || true
  docker compose --profile web up -d --force-recreate jarvisweb >/dev/null
  echo "⏹ Número $N desligado. Para ligar de novo: ./whatsapp-numero-configurar.sh $N"
  exit 0
fi

NOME="${2:-Atendimento $N}"
gravar "WHATSAPP$N" 1
gravar "WHATSAPP${N}_NOME" "$NOME"
echo "→ Baixando e ligando o WhatsApp do número $N (WAHA)…"
docker compose --profile "whatsapp$N" pull "whatsapp$N"
docker compose --profile "whatsapp$N" up -d "whatsapp$N"
echo "→ Reiniciando o painel (para enxergar o número $N)…"
docker compose --profile web up -d --force-recreate jarvisweb >/dev/null

echo
echo "✅ Pronto. Agora:"
echo "  1. No painel do Jarvis, abra 📱 e clique no botão “📱 $NOME” no topo."
echo "  2. Clique em 'Conectar' e leia o QR code com o WhatsApp desse número"
echo "     (no celular: Configurações → Dispositivos conectados → Conectar dispositivo)."
echo "  3. Mande uma mensagem de outro celular para testar."
echo "  No Telegram: /atendimento $N · /whatsapp $N testar · /assumir $N <número>"
