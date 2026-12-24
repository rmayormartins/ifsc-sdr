# IFSC SDR

obs pra mim? A linha do DEFAULT_SERVER precisa continuar com wss://projetosdr.taildd9081.ts.net/ws.

Receptor de rádio pela web, das ondas médias e curtas (HF) ao VHF e UHF. Um RTL-SDR Blog V3 fica ligado num computador do IFSC Câmpus São José e qualquer pessoa abre a página, vê a cascata da banda e sintoniza a frequência que quiser, em AM, USB, LSB, CW, NFM ou WFM (FM comercial). Várias pessoas escutam frequências diferentes ao mesmo tempo, e a página traz um decodificador de CW (Morse), RTTY e PSK31 e a lista das emissoras da janela.

Página: `https://rmayormartins.github.io/ifsc-sdr/` (depois de publicar, veja abaixo).

Sem a estação no ar, a página abre em modo **DEMO** (sinais simulados no navegador). Quem tiver um RTL-SDR pode usar o modo **MEU RTL-SDR**, que lê o dongle pelo WebUSB do Chrome e faz todo o processamento localmente.

## Como funciona

```
antena ──> RTL-SDR Blog V3 ──────────> rtl_tcp ──> station/server.py ═══ WebSocket (wss) ═══> navegador de cada ouvinte
           (HF por amostragem direta, 2,048 MS/s)     │                                           │
                                                    ├─ FFT 2048 média: cascata (uma para todos) ├─ cascata e espectro
                                                    └─ canalizador overlap-save:                ├─ filtro complexo de 255 taps
                                                       1 FFT de 65536 por bloco                 ├─ AM / USB / LSB / CW / NFM
                                                       + 1 IFFT de 512 por ouvinte              ├─ AGC, squelch, gravação WAV
                                                       = canal IQ de 16 kHz de cada um          ├─ decodificador CW, RTTY, PSK31
                                                    └─ WFM: IFFT de 8192 (256 kHz),             └─ AudioWorklet
                                                       discriminador, de-ênfase 75 µs
                                                       = áudio mono de 32 kHz
```

* O RTL-SDR enxerga uma **janela de 2,048 MHz** por vez (por exemplo 6,126 a 8,174 MHz). A janela é a mesma para todos os ouvintes.
* Dentro da janela, cada ouvinte recebe o **seu próprio canal IQ de 16 kHz**, centrado onde ele clicou. A demodulação acontece no navegador, então mudar de modo ou de filtro é instantâneo e não pesa no servidor.
* O **WFM** (FM comercial) ocupa 200 kHz e não cabe nesse canal. Para quem escolhe WFM, a estação recorta um canal de 256 kHz, demodula, aplica a de-ênfase de 75 µs e manda áudio mono de 32 kHz.
* O V3, usado na estação do IFSC, recebe a HF por amostragem direta (de uns 500 kHz a 28,8 MHz) e sintoniza direto acima disso, em VHF e UHF. O projeto também funciona com o V4, que cobre das ondas médias ao UHF (até cerca de 1,7 GHz) sem trocar nada: abaixo de 28,8 MHz o próprio driver liga o upconverter interno e a entrada de HF.
* **Trocar de banda** muda a janela para todo mundo. Por padrão qualquer ouvinte pode trocar, com uma espera de 15 s entre trocas quando há mais gente ouvindo (configurável).
* O GitHub Pages só hospeda a página (arquivos estáticos). Quem conversa com o rádio é o `server.py`, rodando no computador da estação.

Por que não dá para fazer só com o WebUSB: o WebUSB deixa o Chrome ler um RTL-SDR ligado **no mesmo computador** do navegador. Para que outras pessoas escutem o rádio do câmpus pela internet, o computador da estação precisa de um programa servidor que distribua o sinal. É isso que o `server.py` faz.

## Estrutura

```
index.html                    página única (GitHub Pages); gerada a partir de src/
station/server.py             servidor da estação (Python, numpy, aiohttp)
station/config.example.json   modelo de configuração (copie para config.json)
station/requirements.txt
station/ifsc-sdr.service      serviço systemd para Linux
station/iniciar-windows.bat   inicialização no Windows
src/index.template.html       fonte da página
src/webrtlsdr.js              driver RTL2832U/R820T por WebUSB (Jacobo Tarrío, Apache 2.0)
src/build.py                  junta os dois e gera ../index.html
```

Edite `src/index.template.html` e rode `python3 src/build.py`; ou edite o `index.html` direto, se preferir (o driver é só um bloco `<script>` no fim).

## Testar em um minuto, sem hardware

```bash
cd station
pip install -r requirements.txt
python3 server.py --sim
```

Abra `http://localhost:8073`. O simulador gera sinais de HF (AM com notas musicais, SSB, CW em Morse, WWV, NFM em 29,6 MHz) com quantização de 8 bits, como um RTL-SDR de verdade.

## Montar a estação (Linux)

Os passos abaixo são para o V4. Com o V3, o driver comum já serve; no `config.json`, use `"direct_sampling": 2` e `"gain": "auto"`, como na estação do IFSC.

1. **Hardware**: antena ligada no SMA do RTL-SDR Blog V4, V4 na USB do computador. Para HF, um fio longo ou dipolo; para VHF/UHF, uma antena de faixa larga (discone ou a telescópica que vem com o V4). Se as ondas médias ou o FM saturarem, um filtro rejeita-OM ou rejeita-FM na antena ajuda.
2. **Driver do V4** (o pacote `rtl-sdr` das distribuições é antigo e não liga a HF do V4; use o da RTL-SDR Blog):
   ```bash
   sudo apt purge ^librtlsdr
   sudo apt install libusb-1.0-0-dev git cmake build-essential pkg-config python3-numpy python3-aiohttp python3-scipy
   git clone https://github.com/rtlsdrblog/rtl-sdr-blog
   cd rtl-sdr-blog && mkdir build && cd build
   cmake .. -DINSTALL_UDEV_RULES=ON
   make && sudo make install && sudo cp ../rtl-sdr.rules /etc/udev/rules.d/ && sudo ldconfig
   echo 'blacklist dvb_usb_rtl28xxu' | sudo tee /etc/modprobe.d/blacklist-rtl.conf
   ```
   Tire e recoloque o dongle. `rtl_test -t` deve mostrar **RTL-SDR Blog V4 Detected**. Se mais tarde você instalar GQRX, SDR++ ou gr-osmosdr pelo apt, eles podem trazer de volta a librtlsdr antiga: confira com `ldd "$(which rtl_tcp)" | grep rtlsdr` (tem que apontar para `/usr/local/lib`).
3. **Configuração**:
   ```bash
   sudo mkdir -p /opt/ifsc-sdr && sudo cp -r . /opt/ifsc-sdr && cd /opt/ifsc-sdr/station
   sudo cp config.example.json config.json && sudo nano config.json
   ```
   O exemplo já vem para o V4 (`upconverter_hz: 0`, `direct_sampling: 0`, ganho manual de 29,7 dB). Ajuste o ganho olhando a cascata, preencha os dados da estação e troque `control.admin_password`. Use ganho manual: o AGC do sintonizador não funciona bem no V4.
4. **Primeiro teste**: `python3 server.py`. O log deve mostrar `rtl_tcp ok, sintonizador R828D` e a frequência da janela. Abra `http://IP-da-máquina:8073` de outro computador da rede.
5. **Serviço permanente**: ajuste o usuário e os caminhos em `ifsc-sdr.service` e
   ```bash
   sudo cp ifsc-sdr.service /etc/systemd/system/
   sudo systemctl daemon-reload && sudo systemctl enable --now ifsc-sdr
   journalctl -u ifsc-sdr -f
   ```

O `server.py` inicia e reinicia o `rtl_tcp` sozinho (`source.spawn: true`), escutando só em 127.0.0.1. Se o dongle for desconectado, ele tenta de novo a cada poucos segundos.

**Outros receptores**
* Dongle comum com **upconverter externo** (Ham It Up, Nooelec): `"upconverter_hz": 125000000`. Abaixo de `sdr.upconverter_max_hz` (30 MHz) a estação soma o LO; acima sintoniza direto, o que no Ham It Up exige a chave em bypass. Com LO acima do sinal (espectro invertido): `"upconverter_inverted": true`.
* RTL-SDR Blog **V3** (o da estação do IFSC): `"direct_sampling": 2` (ramo Q). A amostragem direta é ligada abaixo de 28,8 MHz e desligada acima.

## Montar a estação (Windows)

1. Instale o driver **WinUSB** no V4 com o Zadig.
2. Baixe o pacote de Windows nos releases do `rtlsdrblog/rtl-sdr-blog` no GitHub e use o `rtl_tcp.exe` da pasta x64 (ele já sabe lidar com o V4). Coloque a pasta no PATH ou informe o caminho em `source.rtl_tcp_path`.
3. Instale o Python 3 e dê dois cliques em `station/iniciar-windows.bat`. Ele cria o `config.json` na primeira vez, instala as dependências e reinicia o servidor se ele cair.
4. Desligue a suspensão do computador.

## Colocar na internet (endereço wss://)

A página no GitHub Pages é HTTPS, e o navegador recusa conexões `ws://` sem criptografia a partir dela. A estação precisa então de um endereço **`wss://`**. Três caminhos, do mais rápido ao mais institucional:

**A. Teste rápido, sem conta (Cloudflare Quick Tunnel)**
```bash
cloudflared tunnel --url http://localhost:8073
```
Ele imprime algo como `https://palavras-aleatorias.trycloudflare.com`. A página fica acessível em `https://rmayormartins.github.io/ifsc-sdr/?estacao=wss://palavras-aleatorias.trycloudflare.com/ws`, ou abrindo o próprio endereço do túnel. O endereço muda toda vez que o túnel reinicia, então serve para testes. Se a rede bloquear UDP, acrescente `--protocol http2`.

**B. Endereço fixo sem domínio próprio (Tailscale Funnel)**
Instale o Tailscale na máquina da estação, faça `tailscale up`, ative HTTPS e Funnel no painel do Tailscale (página DNS) e rode:
```bash
tailscale funnel --bg 8073
```
A estação fica em `https://nome-da-maquina.seu-tailnet.ts.net`, e o endereço não muda.

**C. Institucional (DTIC do IFSC)**
Peça um nome (por exemplo `sdr.sj.ifsc.edu.br`) apontando para a máquina, com a porta 443 liberada, e coloque um proxy reverso com TLS na frente. Com o Caddy, o arquivo de configuração inteiro é:
```
sdr.sj.ifsc.edu.br {
    reverse_proxy localhost:8073
}
```
O Caddy obtém o certificado sozinho e repassa o WebSocket.

Com o endereço fixo, edite a linha `const DEFAULT_SERVER = '';` no `index.html` (por exemplo `'wss://sdr.sj.ifsc.edu.br/ws'`) e publique. Quem abrir a página já cai na estação.

## Publicar a página

Crie o repositório `ifsc-sdr`, envie os arquivos e, em **Settings, Pages**, escolha *Deploy from a branch*, `main`, pasta `/ (root)`. A página só precisa do `index.html`; a pasta `station/` vai junto como documentação, e o `config.json` com a senha fica fora do git pelo `.gitignore`.

O endereço da página guarda frequência e modo: `.../ifsc-sdr/#f=9580&m=am` abre direto em 9580 kHz AM (trocando de banda se for preciso).

## Lista de emissoras

Em BANDAS, a página mostra as emissoras conhecidas dentro da janela, com um ponto verde nas que estão no ar pela grade. Três fontes:

* **EiBi** (`eibispace.de`): grade gratuita de ondas curtas, refeita a cada temporada (A, de março a outubro, e B, de outubro a março). A estação baixa sozinha o `sked-<temporada>.csv`, guarda em `station/cache/` e renova uma vez por semana. Nos modos DEMO e MEU RTL-SDR, baixe o CSV em eibispace.de e use "carregar CSV do EiBi"; ele fica salvo no navegador.
* **Lista local** (`emissoras` no `config.json`): o exemplo traz FM da Grande Florianópolis tirados de agregadores (streema, TuneIn) e do site do Senado. **Confira no Mosaico da Anatel** antes de publicar; acrescente ondas médias e o que mais quiser.
* **Marcadores** (`bookmarks`): FT8, PSK31, WWV, emergência aeronáutica (121,5 MHz), ISS (145,8 MHz), canal 16 marítimo, ISM 433,92 MHz.

## Decodificador

Roda no navegador sobre o áudio demodulado (16 kHz), então funciona igual nas três fontes.

* **CW (Morse)**: detector de tom no tom escolhido, limiar adaptativo e estimativa automática da velocidade.
* **RTTY**: 45,45, 50 ou 75 baud, shift de 170, 425 ou 850 Hz, código ITA2 (Baudot) com volta para letras depois do espaço. A marca é a frequência de RF mais alta; o decodificador considera se a escuta é em USB ou LSB, e há a opção "inverter".
* **PSK31**: matched filter de um símbolo, sincronismo pela energia, detecção diferencial, varicode e correção automática de frequência.

No simulador (`--sim`) há PSK31 em 7,071 e 14,071 MHz e RTTY em 7,045 e 14,085 MHz para testar (sintonize 7,070 USB e clique em 1000 Hz; 7,0435 USB e clique em 1500 Hz).

## Configuração

| chave | padrão | o que faz |
|---|---|---|
| `sdr.sample_rate` | 2048000 | largura da janela; precisa ser múltiplo de `dsp.channel_rate` |
| `sdr.gain` | 29.7 | ganho em dB (no V4, prefira manual) ou `"auto"` |
| `sdr.upconverter_hz` | 0 | LO de um upconverter externo (0 no V4) |
| `sdr.direct_sampling` | 0 | 2 = ramo Q (RTL-SDR V3) |
| `sdr.ppm` | 0 | correção do cristal |
| `sdr.upconverter_max_hz` | 30000000 | acima disso o dongle sintoniza direto (VHF/UHF) |
| `sdr.direct_sampling_max_hz` | 28800000 | acima disso a amostragem direta é desligada |
| `sdr.tuner_max_hz` | 1766000000 | limite superior do sintonizador |
| `dsp.wfm_audio_rate`, `dsp.wfm_deemphasis_us` | 32000, 75 | áudio do WFM; de-ênfase de 75 µs (Américas) |
| `dsp.channel_rate` | 16000 | taxa do canal IQ de cada ouvinte |
| `dsp.fft_size`, `dsp.fps` | 2048, 10 | resolução e quadros por segundo da cascata |
| `dsp.iq_format` | `"int16"` | `"int8"` corta o tráfego de IQ pela metade |
| `control.band_change` | `"anyone"` | `anyone`, `alone`, `admin` ou `nobody` |
| `control.band_cooldown_s` | 15 | espera entre trocas de banda com mais de um ouvinte |
| `control.admin_password` | vazio | habilita o painel de administração (ganho do RTL-SDR) |
| `http.max_clients` | 20 | limite de ouvintes simultâneos |
| `http.allowed_origins` | `["*"]` | páginas que podem se conectar |
| `presets`, `bookmarks` | HF, VHF e UHF | bandas (agrupadas na página por HF, VHF e UHF) e marcadores |
| `emissoras` | FM da Grande Florianópolis | lista local da janela (confira no Mosaico) |
| `eibi.enabled`, `eibi.url` | `true`, `"auto"` | baixa a grade de ondas curtas da temporada |

## Consumo

* Rede: cerca de 0,65 Mbit/s por ouvinte (canal IQ de 16 kHz em 16 bits mais a cascata). No WFM, parecido (áudio de 32 kHz em 16 bits). Vinte ouvintes pedem uns 13 Mbit/s de subida. Com `iq_format: "int8"`, cerca de 0,4 Mbit/s por ouvinte.
* CPU: o canalizador processou 1 s de sinal com 21 ouvintes em 57 ms num núcleo (cerca de 6%). Um Raspberry Pi 4 deve dar conta de alguns ouvintes; um PC comum, de dezenas.

## Protocolo (para estudar ou fazer outro cliente)

WebSocket em `/ws`. Do ouvinte para o servidor, JSON:

| mensagem | efeito |
|---|---|
| `{"t":"tune","f":7110000,"m":"lsb"}` | centro do meu canal em Hz (o modo só aparece na lista de ouvintes) |
| `{"t":"preset","id":"31m","f":9580000}` | troca a banda (sujeito à política) e me sintoniza em `f` |
| `{"t":"center","f":12500000,"tune":12400000}` | janela centrada em qualquer frequência |
| `{"t":"admin","pw":"..."}`, `{"t":"gain","v":29.7}` | administração |
| `{"t":"ping","c":123}` | responde `pong` (para medir o atraso) |
| `{"t":"sked","lo":6126000,"hi":8174000}` | responde `sked` com as linhas do EiBi entre `lo` e `hi` (também em `GET /sked.json?lo=&hi=`) |

O modo enviado em `tune` (`"m":"wfm"`) decide o caminho: WFM recebe áudio, os outros recebem IQ.

Do servidor para o ouvinte, JSON: `hello` (tudo sobre a estação), `tuned`, `center`, `users`, `src`, `msg`, `full`, `admin`, `gain`, `pong`, `sked`. E três quadros binários, little-endian, com cabeçalho de 24 bytes:

* **tipo 1, cascata**: `u8 tipo, u8 0, u16 nbins, u32 seq, f64 centro_Hz, f32 db_min, f32 db_passo`, depois `nbins` bytes; dB = `db_min + valor * db_passo`.
* **tipo 2, canal IQ**: `u8 tipo, u8 formato (0 int16, 1 int8), u16 n, u32 seq, f64 freq_Hz, f32 escala, u32 0`, depois `2n` amostras I,Q intercaladas; amostra real = `valor * escala` (ponto flutuante em blocos: cada quadro usa toda a faixa do int16).
* **tipo 3, áudio WFM**: `u8 tipo, u8 0, u16 n, u32 seq, f64 freq_Hz, f32 escala, f32 potência_dBFS`, depois `n` amostras int16 mono na taxa `wfm_rate` do `hello`.

O canalizador é um banco de filtros por FFT (overlap-save): com D = 128 e K = 512, cada bloco junta 57344 amostras novas a 8192 de sobreposição, faz uma FFT de 65536 pontos e, para cada ouvinte, pega os 512 bins em volta da sua frequência, multiplica pela resposta de um passa-baixas Kaiser de 8193 coeficientes (-6 dB em 7,2 kHz), faz uma IFFT de 512 e descarta as 64 primeiras amostras. A fase de cada bloco é corrigida por `exp(-j 2 pi k0 m hop / N)` e o resto da sintonia (resolução de 31,25 Hz dos bins) vai para um NCO no próprio canal. O mesmo algoritmo roda em JavaScript num Web Worker no modo MEU RTL-SDR.

## O que foi testado (versão 1.1)

* WFM: na estação, no navegador (DEMO) e no Worker do WebUSB, a melodia simulada sai nas notas certas; nada acima de 15 kHz dobra para o áudio (-78 dB).
* VHF/UHF: contra o `rtl_tcp` falso, com upconverter externo configurado, 40 m sintoniza o dongle em 132,150 MHz, FM em 101,0 MHz e ISM em 433,92 MHz; com o padrão do V4, tudo vai direto (o driver do V4 cuida da HF).
* Bordas: as alças horizontais mudam a altura do espectro, da cascata, das cascatas pequenas, do texto do decodificador e da lista de emissoras; as verticais mudam a largura entre o canal e os indicadores e entre o espectro do decodificador e o texto.
* Decodificador, contra os sinais simulados: CW leu "VVV DE PU4MAY IFSC SDR TESTE" a ~20 WPM; RTTY leu a mensagem inteira em USB e em LSB; PSK31 leu o texto com alguns erros nas bordas da transmissão. Em ruído puro, CW e RTTY não escrevem nada e o PSK31 solta raros caracteres soltos.
* Mouse: barras de altura do espectro, da cascata e das cascatas pequenas; ajuste fino pelo controle, por arrasto e pela roda no quadro do canal; arrasto da passagem na cascata grande.

## O que foi testado (versão 1.0)

* Canalizador: um tom sai exatamente na frequência esperada (média de 1000,000 Hz), com a amplitude certa e espúrios abaixo de -100 dBc.
* Caminho `rtl_tcp`: conferido contra um `rtl_tcp` falso que registra os comandos (taxa, ppm, ganho, frequência de 132,150 MHz com o upconverter).
* Página no Chrome contra o simulador: AM, USB, LSB, CW, NFM e WWV demodulados com os tons corretos, troca de banda, dois ouvintes com espera entre trocas, buffer de áudio estável.
* Modo MEU RTL-SDR: o Worker foi testado com bytes sintéticos no formato do RTL2832U, mas **ainda não com um dongle de verdade**. A estação real também não foi testada com hardware: no primeiro uso, ajuste o ganho olhando a cascata.

## Artigo

A pasta `paper/` traz o manuscrito preparado para o Journal of Communication and Information Systems (JCIS), com o código LaTeX, as figuras, os scripts e os dados dos experimentos.

## Licença

Código sob a licença MIT (arquivo `LICENSE`). O driver WebUSB embutido no `index.html` ([webrtlsdr](https://github.com/jtarrio/webrtlsdr), de Jacobo Tarrío) continua sob a Apache 2.0.

## Créditos

Ramon Mayor Martins, IFSC Câmpus São José, Área de Telecomunicações (PU4MAY). Inspirado no [IFSCSDR](https://github.com/jpmsb/IFSCSDR), feito por alunos do IFSC SJ. Driver WebUSB: [webrtlsdr](https://github.com/jtarrio/webrtlsdr), de Jacobo Tarrío (Apache 2.0), embutido sem alterações. Faixas de radioamador do plano da IARU Região 2 e de radiodifusão da UIT, só para orientação visual; vale a regulamentação da Anatel.
