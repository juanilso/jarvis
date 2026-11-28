#!/usr/bin/env bash
# Abre na internet SÓ o servidor de mídia do Instagram (porta 8092 do painel) pelo Tailscale Funnel, na porta 10000.
# Rode na VPS, dentro de container/:   sudo ./instagram-configurar.sh
#
# Por que precisa: a Meta baixa a imagem/vídeo de um endereço público na hora de publicar. Esse servidor só entrega
# arquivos com um link aleatório que vence em 3 horas; qualquer outro endereço responde 404. O painel (8090), o
# code-server e o cofre continuam só na sua rede do Tailscale.
set -euo pipefail
cd "$(dirname "$0")"
touch .env.claude
gravar() {  # gravar CHAVE VALOR ARQUIVO (substitui se já existir)
  local tmp; tmp="$(mktemp)"; { grep -vE "^$1=" "$3" 2>/dev/null || true; } > "$tmp"; printf '%s=%s\n' "$1" "$2" >> "$tmp"
  cat "$tmp" > "$3"; rm -f "$tmp"
}
if ! command -v tailscale >/dev/null 2>&1; then
  echo "Tailscale não encontrado. Sem ele, publique a porta 8092 com HTTPS por outro meio (ex.: Cloudflare Tunnel)"
  echo "e cole o endereço no painel (🧠 Cérebro › 📸 Instagram)."
  exit 1
fi
echo "→ Ligando o Funnel na porta 10000 → 127.0.0.1:8092 (só a mídia do Instagram)…"
if ! tailscale funnel --bg --https=10000 http://127.0.0.1:8092; then
  echo
  echo "⚠ O Funnel não ligou. Normalmente é porque ele ainda não foi permitido na sua rede do Tailscale:"
  echo "  abra o link que apareceu acima (ou https://login.tailscale.com/admin/acls), permita o Funnel para esta"
  echo "  máquina e rode este script de novo."
  exit 1
fi
NOME="$(tailscale status --json 2>/dev/null | python3 -c 'import json,sys; print(json.load(sys.stdin)["Self"]["DNSName"].rstrip("."))' 2>/dev/null || true)"
URL="https://$NOME:10000"
gravar JARVIS_PUBLICO_URL "$URL" .env.claude
echo "✔ Endereço público: $URL (gravado no .env.claude como JARVIS_PUBLICO_URL)"
echo "→ Reiniciando o painel para usar o endereço…"
docker compose --profile web up -d --force-recreate jarvisweb >/dev/null
echo "Pronto. No painel: 🧠 Cérebro › 📸 Instagram › 🧪 Testar de fora."
echo "Para desligar depois:  sudo tailscale funnel --https=10000 off"
