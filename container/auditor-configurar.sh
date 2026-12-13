#!/usr/bin/env bash
# Liga o número de WhatsApp da 🕵️ AUDITORIA (terceiro WAHA grátis, com QR code próprio).
# O auditor fala com VOCÊ por este número (pendências, estornos, ordens para o cliente) e atende os clientes que
# chamarem nele. Rode na VPS, dentro de container/, com o número 1 já funcionando (./whatsapp-configurar.sh):
#   ./auditor-configurar.sh                 → liga (nome no painel: “🕵️ Auditoria”)
#   ./auditor-configurar.sh "Nome"          → liga com outro nome no painel
#   ./auditor-configurar.sh desligar        → desliga (a sessão do WhatsApp fica guardada)
set -euo pipefail
cd "$(dirname "$0")"
ENV=.env.atendimento
[ -f .env.whatsapp ] && [ -f "$ENV" ] || { echo "Ligue primeiro o número 1: ./whatsapp-configurar.sh"; exit 1; }

gravar() {  # gravar CHAVE valor  (troca ou acrescenta no .env.atendimento)
  local tmp; tmp="$(mktemp)"
  { grep -vE "^$1=" "$ENV" || true; printf '%s=%s\n' "$1" "$2"; } > "$tmp"
  cat "$tmp" > "$ENV"; rm -f "$tmp"; chmod 600 "$ENV"
}

if [ "${1:-}" = "desligar" ]; then
  gravar WHATSAPP3 0
  docker compose --profile whatsapp3 stop whatsapp3 || true
  docker compose --profile web up -d --force-recreate jarvisweb >/dev/null
  echo "⏹ Número da auditoria desligado. Para ligar de novo: ./auditor-configurar.sh"
  exit 0
fi

NOME="${1:-🕵️ Auditoria}"
gravar WHATSAPP3 1
gravar WHATSAPP3_NOME "$NOME"
echo "→ Baixando e ligando o WhatsApp da auditoria (WAHA)…"
docker compose --profile whatsapp3 pull whatsapp3
docker compose --profile whatsapp3 up -d whatsapp3
echo "→ Reiniciando o painel (para enxergar o número da auditoria)…"
docker compose --profile web up -d --force-recreate jarvisweb >/dev/null

echo
echo "✅ Pronto. Agora:"
echo "  1. No painel, abra 📱 e clique no botão “$NOME” no topo."
echo "  2. Clique em 'Conectar' e leia o QR code com o WhatsApp do número da auditoria"
echo "     (no celular: Configurações → Dispositivos conectados → Conectar dispositivo)."
echo "  3. Em 'Dono', confira o SEU número (vazio = o mesmo do número 1): é para ele que o auditor manda os avisos."
echo "  4. Em 💬 Conversas → 🕵️ Auditoria: nome do auditor, quando ele entra nas conversas e o número que a"
echo "     Juliana passa ao cliente."
