#!/bin/bash
# Inicia o servidor IFSC SDR. Uso: ./run.sh  (RTL-SDR real)  |  ./run.sh --sim  (simulador)
DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$DIR/station"
exec "$DIR/venv/bin/python" server.py "$@"
