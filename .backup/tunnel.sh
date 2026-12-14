#!/bin/bash
# Tunel HTTPS (Cloudflare quick tunnel) para a pagina do GitHub alcancar a estacao via wss://.
# O endereco muda a cada inicio; o atual fica em ~/ifsc-sdr/tunnel-url.txt
DIR="$(cd "$(dirname "$0")" && pwd)"
OUT="$DIR/tunnel-url.txt"
echo "(aguardando tunel...)" > "$OUT"
"$DIR/bin/cloudflared" tunnel --no-autoupdate --url http://localhost:8073 2>&1 | while IFS= read -r line; do
  echo "$line"
  u=$(grep -oE "https://[a-z0-9-]+\.trycloudflare\.com" <<<"$line")
  if [ -n "$u" ]; then
    h=${u#https://}
    printf 'Servidor: wss://%s/ws\nLink para compartilhar: https://rmayormartins.github.io/ifsc-sdr/?estacao=wss://%s/ws\nAcesso direto: %s\n' "$h" "$h" "$u" > "$OUT"
  fi
done
