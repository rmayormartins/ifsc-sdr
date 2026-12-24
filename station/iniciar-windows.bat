@echo off
rem IFSC SDR: inicia a estacao no Windows.
rem Requisitos: Python 3 no PATH, rtl_tcp.exe no PATH (ou em source.rtl_tcp_path do config.json)
rem e o driver WinUSB instalado no dongle pelo Zadig.
cd /d "%~dp0"
if not exist config.json copy config.example.json config.json
python -m pip install -r requirements.txt
:loop
python server.py -c config.json
echo O servidor parou. Reiniciando em 5 s (Ctrl+C para sair)...
timeout /t 5 >nul
goto loop
