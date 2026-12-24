# Experimentos do artigo ifsc-sdr (JCIS)
- `python3 e_chan.py`: canalizador, WFM e carga (Figs. 2 e 5, Tabela III). Usa `ifsc_server.py` = `station/server.py` 1.3.0. Os tempos mudam conforme a máquina.
- `node dec.js cw 11`, `node dec.js psk 12`, `node dec.js rtty 13`: taxa de erro dos decodificadores (Fig. 3). `client.js` traz as classes extraídas da página 1.5.0.
- `station_data.py`: medidas na estação em 24/12/2026 (Figs. 5 a 7, Tabela IV). São os resumos; os dados brutos não foram guardados.
- `python3 figs.py`: refaz as figuras (a Fig. 4 é captura de tela).
- `python3 capture_station.py`: nova coleta, salvando os dados brutos em .npz. Troca a banda da estação e restaura no fim.

Dependências: numpy, scipy, matplotlib, aiohttp, Node.js.
