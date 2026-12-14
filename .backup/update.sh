#!/bin/bash
# Atualiza a estacao: copia ~/Downloads/server.py (e index.html, se houver) e reinicia o servico.
set -e
D="$HOME/Downloads"; P="$HOME/ifsc-sdr"
[ -f "$D/server.py" ]  && cp -v "$D/server.py"  "$P/station/server.py"
[ -f "$D/index.html" ] && cp -v "$D/index.html" "$P/index.html"
sudo systemctl restart ifsc-sdr
sleep 2; systemctl --no-pager status ifsc-sdr | head -5
