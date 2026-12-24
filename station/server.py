#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
IFSC SDR: servidor da estacao receptora.

Le o RTL-SDR pelo rtl_tcp (ou por um simulador), calcula a cascata uma vez
para todos e entrega a cada ouvinte o seu proprio canal IQ estreito
(16 kHz por padrao), sintonizado onde ele quiser dentro da janela da banda.
A demodulacao (AM, USB, LSB, CW, NFM) acontece no navegador de cada ouvinte.

Uso rapido:
    pip install -r requirements.txt
    python3 server.py --sim          # sem hardware, sinais simulados
    python3 server.py                # com rtl_tcp e o RTL-SDR de verdade

Autor: Ramon Mayor Martins (IFSC Campus Sao Jose), PU4MAY.
"""

import argparse
import asyncio
import datetime
import hmac
import json
import logging
import math
import os
import secrets
import shutil
import signal
import socket
import struct
import subprocess
import sys
import threading
import time

import numpy as np

try:
    from aiohttp import web, WSMsgType
except ImportError:  # pragma: no cover
    sys.exit("Falta o aiohttp. Rode: pip install -r requirements.txt")

try:  # scipy.fft trabalha em complex64 e e mais rapido; numpy.fft serve
    import scipy.fft as _fftmod

    def fft(x, axis=-1):
        return _fftmod.fft(x, axis=axis)

    def ifft(x, axis=-1):
        return _fftmod.ifft(x, axis=axis)
except ImportError:  # pragma: no cover
    def fft(x, axis=-1):
        return np.fft.fft(x, axis=axis).astype(np.complex64)

    def ifft(x, axis=-1):
        return np.fft.ifft(x, axis=axis).astype(np.complex64)

try:  # opcional: deixa a de-enfase do WFM vetorizada
    from scipy.signal import lfilter as _lfilter
except ImportError:  # pragma: no cover
    _lfilter = None

VERSION = "1.3.0"
log = logging.getLogger("ifsc-sdr")
HERE = os.path.dirname(os.path.abspath(__file__))

# --------------------------------------------------------------------------
# Configuracao
# --------------------------------------------------------------------------

DEFAULT_CONFIG = {
    "station": {
        "name": "IFSC SDR",
        "callsign": "PU4MAY",
        "location": "IFSC Câmpus São José, SC, Brasil",
        "locator": "GG52",
        "antenna": "edite em config.json",
        "receiver": "RTL-SDR Blog V4 (HF embutida)",
        "operator": "Laboratório de Comunicações Sem Fio, IFSC SJ",
        "note": "",
    },
    "http": {
        "host": "0.0.0.0",
        "port": 8073,
        "allowed_origins": ["*"],
        "max_clients": 20,
        "serve_page": True,
        "page": "../index.html",
    },
    "source": {
        "type": "rtl_tcp",
        "host": "127.0.0.1",
        "port": 1234,
        "spawn": True,
        "rtl_tcp_path": "rtl_tcp",
        "device_index": 0,
        "extra_args": [],
    },
    "sdr": {
        "sample_rate": 2048000,
        "gain": 29.7,
        "ppm": 0,
        "direct_sampling": 0,
        "bias_tee": False,
        "upconverter_hz": 0,
        "upconverter_inverted": False,
        "upconverter_max_hz": 30000000,
        "direct_sampling_max_hz": 28800000,
        "tuner_max_hz": 1766000000,
        "dc_block": True,
    },
    "dsp": {
        "channel_rate": 16000,
        "channel_fft": 512,
        "fft_size": 2048,
        "fps": 10,
        "iq_format": "int16",
        "db_min": -140.0,
        "db_max": -10.0,
        "wfm_audio_rate": 32000,
        "wfm_deemphasis_us": 75,
    },
    "control": {
        "band_change": "anyone",
        "band_cooldown_s": 15,
        "idle_return_s": 300,
        "admin_password": "",
    },
    "start_preset": "40m",
    "presets": [
        {"id": "mw", "name": "Ondas médias (AM)", "center": 1100000, "freq": 740000, "mode": "am"},
        {"id": "80m", "name": "80 m + 90/75 m", "center": 3700000, "freq": 3750000, "mode": "lsb"},
        {"id": "60m", "name": "60 m + 49 m", "center": 5500000, "freq": 6010000, "mode": "am"},
        {"id": "40m", "name": "40 m + 41 m", "center": 7150000, "freq": 7110000, "mode": "lsb"},
        {"id": "31m", "name": "31 m + 30 m + WWV", "center": 9650000, "freq": 9580000, "mode": "am"},
        {"id": "25m", "name": "25 m", "center": 11850000, "freq": 11780000, "mode": "am"},
        {"id": "20m", "name": "20 m + 22 m", "center": 14100000, "freq": 14200000, "mode": "usb"},
        {"id": "19m", "name": "19 m", "center": 15450000, "freq": 15400000, "mode": "am"},
        {"id": "17m", "name": "17 m + 16 m", "center": 17900000, "freq": 18140000, "mode": "usb"},
        {"id": "15m", "name": "15 m + 13 m", "center": 21400000, "freq": 21300000, "mode": "usb"},
        {"id": "10m", "name": "10 m", "center": 28500000, "freq": 28400000, "mode": "usb"},
        {"id": "fm88", "name": "FM 88-90", "center": 89000000, "freq": 89100000, "mode": "wfm"},
        {"id": "fm90", "name": "FM 90-92", "center": 91000000, "freq": 90700000, "mode": "wfm"},
        {"id": "fm92", "name": "FM 92-94", "center": 93000000, "freq": 93100000, "mode": "wfm"},
        {"id": "fm96", "name": "FM 96-98", "center": 97000000, "freq": 97700000, "mode": "wfm"},
        {"id": "fm98", "name": "FM 98-100", "center": 99000000, "freq": 98300000, "mode": "wfm"},
        {"id": "fm100", "name": "FM 100-102", "center": 101000000, "freq": 100900000, "mode": "wfm"},
        {"id": "fm102", "name": "FM 102-104", "center": 103000000, "freq": 103300000, "mode": "wfm"},
        {"id": "fm104", "name": "FM 104-106", "center": 105000000, "freq": 105500000, "mode": "wfm"},
        {"id": "air1", "name": "Aviação 118-120", "center": 119000000, "freq": 118700000, "mode": "am"},
        {"id": "air2", "name": "Aviação 120-122 (121,5)", "center": 121000000, "freq": 120100000, "mode": "am"},
        {"id": "air3", "name": "Aviação 126-128", "center": 127000000, "freq": 126900000, "mode": "am"},
        {"id": "sat137", "name": "Satélites 137 MHz", "center": 137500000, "freq": 137500000, "mode": "nfm"},
        {"id": "2m", "name": "2 m (144-146)", "center": 145000000, "freq": 145250000, "mode": "nfm"},
        {"id": "2mb", "name": "2 m (146-148)", "center": 147000000, "freq": 146700000, "mode": "nfm"},
        {"id": "mar", "name": "Marítimo VHF (canal 16)", "center": 156800000, "freq": 156800000, "mode": "nfm"},
        {"id": "ism", "name": "ISM 433 MHz", "center": 433920000, "freq": 433920000, "mode": "am"},
        {"id": "70sat", "name": "70 cm satélites (435-437)", "center": 436000000, "freq": 435500000, "mode": "nfm"},
        {"id": "70rep", "name": "70 cm (438-440)", "center": 439000000, "freq": 439100000, "mode": "nfm"},
    ],
    "bookmarks": [
        {"freq": 7074000, "name": "FT8 40 m", "mode": "usb"},
        {"freq": 7070500, "name": "PSK31 40 m", "mode": "usb"},
        {"freq": 10000000, "name": "WWV 10 MHz", "mode": "am"},
        {"freq": 14074000, "name": "FT8 20 m", "mode": "usb"},
        {"freq": 14070500, "name": "PSK31 20 m", "mode": "usb"},
        {"freq": 15000000, "name": "WWV 15 MHz", "mode": "am"},
        {"freq": 21074000, "name": "FT8 15 m", "mode": "usb"},
        {"freq": 28074000, "name": "FT8 10 m", "mode": "usb"},
        {"freq": 121500000, "name": "Emergência aeronáutica", "mode": "am"},
        {"freq": 145800000, "name": "ISS (voz e SSTV, quando ativa)", "mode": "nfm"},
        {"freq": 156800000, "name": "Canal 16 marítimo (chamada e socorro)", "mode": "nfm"},
        {"freq": 433920000, "name": "ISM 433,92 (sensores e controles)", "mode": "am"},
    ],
    "emissoras": [
        {"freq": 87700000, "name": "Rádio Princesa da Ilha (comunitária)", "mode": "wfm", "fonte": "streema"},
        {"freq": 90700000, "name": "Cidade FM Florianópolis", "mode": "wfm", "fonte": "streema"},
        {"freq": 91300000, "name": "Alpha FM Florianópolis", "mode": "wfm", "fonte": "streema"},
        {"freq": 92100000, "name": "Rádio Antena 1", "mode": "wfm", "fonte": "streema"},
        {"freq": 92500000, "name": "Mega Hits", "mode": "wfm", "fonte": "TuneIn"},
        {"freq": 93100000, "name": "Rádio Senado", "mode": "wfm", "fonte": "Senado Federal"},
        {"freq": 97700000, "name": "Massa FM Florianópolis", "mode": "wfm", "fonte": "streema"},
        {"freq": 98300000, "name": "Rádio Campeche (comunitária)", "mode": "wfm", "fonte": "streema"},
        {"freq": 100900000, "name": "Atlântida FM Florianópolis", "mode": "wfm", "fonte": "streema"},
        {"freq": 101700000, "name": "Jovem Pan FM Florianópolis", "mode": "wfm", "fonte": "streema"},
        {"freq": 103300000, "name": "Jovem Pan News Florianópolis", "mode": "wfm", "fonte": "streema"},
        {"freq": 105500000, "name": "Rádio Divino Oleiro", "mode": "wfm", "fonte": "streema"},
    ],
    "eibi": {"enabled": True, "url": "auto"},
}


def deep_merge(base, over):
    out = dict(base)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def load_config(path):
    cfg = DEFAULT_CONFIG
    if path and os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            user = json.load(f)
        user.pop("_comentarios", None)
        cfg = deep_merge(DEFAULT_CONFIG, user)
        log.info("configuracao: %s", path)
    else:
        log.warning("config.json nao encontrado (%s); usando o padrao", path)
    return cfg


# --------------------------------------------------------------------------
# Espectro para a cascata (um para todos os ouvintes)
# --------------------------------------------------------------------------

def blackman_harris(n):
    a0, a1, a2, a3 = 0.35875, 0.48829, 0.14128, 0.01168
    k = np.arange(n) * 2 * np.pi / (n - 1)
    return (a0 - a1 * np.cos(k) + a2 * np.cos(2 * k) - a3 * np.cos(3 * k)).astype(np.float32)


class Spectrum:
    """Media de potencia de varias FFTs com janela, emitida N vezes por segundo."""

    def __init__(self, fs, size, fps, db_min, db_max):
        self.size = int(size)
        self.win = blackman_harris(self.size)
        self.norm = float(self.win.sum()) ** 2
        self.frame_samples = fs / float(fps)
        self.db_min = float(db_min)
        self.db_step = (float(db_max) - float(db_min)) / 255.0
        self.reset()

    def reset(self):
        self.acc = np.zeros(self.size, np.float64)
        self.count = 0
        self.samples = 0

    def feed(self, x):
        m = len(x) // self.size
        if m:
            seg = x[: m * self.size].reshape(m, self.size) * self.win
            p = np.abs(fft(seg, axis=1)) ** 2
            self.acc += p.sum(axis=0)
            self.count += m
        self.samples += len(x)
        if self.samples >= self.frame_samples and self.count:
            p = np.fft.fftshift(self.acc / self.count) / self.norm
            db = 10.0 * np.log10(p + 1e-20)
            q = np.clip((db - self.db_min) / self.db_step, 0, 255).astype(np.uint8)
            self.reset()
            return q
        return None


# --------------------------------------------------------------------------
# Canalizador por FFT (overlap-save): uma FFT grande, uma IFFT pequena por ouvinte
# --------------------------------------------------------------------------

class Tuning:
    __slots__ = ("freq", "k0", "idx", "r", "base_r", "wide")

    def __init__(self, freq, k0, idx, r, base_r, wide):
        self.freq, self.k0, self.idx, self.r, self.base_r, self.wide = freq, k0, idx, r, base_r, wide


class Listener:
    def __init__(self, uid, sink):
        self.uid = uid
        self.sink = sink
        self.tun = None
        self.ph_r = 0.0
        self.seq = 0
        # estado do caminho WFM (demodulado na estacao)
        self.prev = np.complex64(0)
        self.hist = None
        self.dph = 0
        self.deem = 0.0


def kaiser_lowpass(ntaps, cutoff_norm, beta):
    """Passa-baixas por janela de Kaiser; cutoff_norm em ciclos/amostra (-6 dB)."""
    n = np.arange(ntaps) - (ntaps - 1) / 2.0
    h = 2 * cutoff_norm * np.sinc(2 * cutoff_norm * n) * np.kaiser(ntaps, beta)
    return h / h.sum()


class Engine:
    def __init__(self, cfg, on_fft):
        sdr, dsp = cfg["sdr"], cfg["dsp"]
        self.fs = int(sdr["sample_rate"])
        self.ch_rate = int(dsp["channel_rate"])
        if self.fs % self.ch_rate:
            raise ValueError("sample_rate (%d) precisa ser multiplo de channel_rate (%d)" % (self.fs, self.ch_rate))
        self.D = self.fs // self.ch_rate
        self.K = int(dsp.get("channel_fft", 512))
        if self.K % 8:
            raise ValueError("channel_fft precisa ser multiplo de 8")
        self.N = self.D * self.K
        self.ov = self.N // 8
        self.hop = self.N - self.ov
        self.discard = self.ov // self.D
        self.L = self.hop // self.D
        self.binw = self.fs / self.N
        self.iq8 = str(dsp.get("iq_format", "int16")).lower() == "int8"
        self.dc_block = bool(sdr.get("dc_block", True))
        self.inverted = False

        # canal estreito: passa ~0.45*ch_rate (-6 dB), rejeicao ~70 dB antes da borda
        P = self.ov + 1
        H = np.fft.fft(kaiser_lowpass(P, 0.45 * self.ch_rate / self.fs, 7.0), self.N)
        self.jj = np.concatenate([np.arange(0, self.K // 2), np.arange(-self.K // 2, 0)])
        self.Hsel = (H[self.jj % self.N] / self.D).astype(np.complex64)
        self.nco_n = np.arange(self.L, dtype=np.float64)

        # canal largo para WFM: N/8 bins (256 kHz a 2,048 MS/s), demodulado aqui e enviado como audio
        self.Kw = self.N // 8
        self.chw = self.fs * self.Kw / self.N
        self.discard_w = self.ov * self.Kw // self.N
        self.Lw = self.hop * self.Kw // self.N
        Hw = np.fft.fft(kaiser_lowpass(P, 0.43 * self.chw / self.fs, 7.0), self.N)
        self.jjw = np.concatenate([np.arange(0, self.Kw // 2), np.arange(-self.Kw // 2, 0)])
        self.Hsel_w = (Hw[self.jjw % self.N] * self.Kw / self.N).astype(np.complex64)
        self.adec = max(1, int(round(self.chw / float(dsp.get("wfm_audio_rate", 32000)))))
        self.arate = self.chw / self.adec
        # passa-baixas do audio: passa 15 kHz e corta antes do piloto de 19 kHz (evita que ele dobre)
        stop = min(17000.0, self.arate / 2 + 1000.0)
        trans = max(1500.0, stop - 14500.0)
        ntap = int(math.ceil((60 - 8) / (2.285 * 2 * math.pi * trans / self.chw))) | 1
        self.alpf = kaiser_lowpass(ntap, (14500.0 + trans / 2) / self.chw, 5.65)[::-1].astype(np.float32).copy()
        self.deem_a = math.exp(-1.0 / (self.arate * float(dsp.get("wfm_deemphasis_us", 75)) * 1e-6))

        self.spec = Spectrum(self.fs, dsp["fft_size"], dsp["fps"], dsp["db_min"], dsp["db_max"])
        self.on_fft = on_fft
        self.lock = threading.Lock()
        self.users = {}
        self.center = 0.0
        self.tail = np.zeros(self.ov, np.complex64)
        self.pending = []
        self.pending_n = 0
        self.block = 0
        self.skip = 0
        self.dc = 0j
        self.seq_fft = 0
        self.load = 0.0
        log.info("DSP: fs=%d, canal=%d Hz (D=%d), FFT do canalizador=%d, passo=%d, resolucao=%.2f Hz; "
                 "WFM: canal de %.0f kHz, audio %.0f Hz, filtro de %d coeficientes",
                 self.fs, self.ch_rate, self.D, self.N, self.hop, self.binw, self.chw / 1e3, self.arate, ntap)

    # ---- controle (chamado pela thread do asyncio) ----
    def set_center(self, center, inverted=False):
        with self.lock:
            self.center = float(center)
            self.inverted = bool(inverted)
            self.skip = int(0.08 * self.fs)
            self.spec.reset()
            for u in self.users.values():
                if u.tun is not None:
                    u.tun = self._make_tuning(u.tun.freq, u.tun.wide)

    def margin(self, wide=False):
        return (self.chw if wide else self.ch_rate) / 2.0

    def window(self, wide=False):
        half = self.fs / 2.0 - self.margin(wide)
        return self.center - half, self.center + half

    def clamp(self, f, wide=False):
        lo, hi = self.window(wide)
        return min(max(float(f), lo), hi)

    def _make_tuning(self, f, wide=False):
        off = f - self.center
        k0 = int(round(off / self.binw))
        r = off - k0 * self.binw
        if wide:
            return Tuning(f, k0, (k0 + self.jjw) % self.N, 0.0, None, True)
        idx = (k0 + self.jj) % self.N
        base_r = np.exp(-2j * np.pi * r * self.nco_n / self.ch_rate).astype(np.complex64)
        return Tuning(f, k0, idx, r, base_r, False)

    def tune(self, uid, f, sink, wide=False):
        with self.lock:
            u = self.users.get(uid)
            if u is None:
                u = Listener(uid, sink)
                self.users[uid] = u
            u.tun = self._make_tuning(f, wide)

    def remove(self, uid):
        with self.lock:
            self.users.pop(uid, None)

    # ---- dados (chamado pela thread da fonte) ----
    def feed(self, x):
        if self.skip > 0:
            if len(x) <= self.skip:
                self.skip -= len(x)
                return
            x = x[self.skip:]
            self.skip = 0
        if self.inverted:
            x = np.conj(x)
        self.pending.append(x)
        self.pending_n += len(x)
        if self.pending_n < self.hop:
            return
        buf = np.concatenate(self.pending) if len(self.pending) > 1 else self.pending[0]
        nb = len(buf) // self.hop
        t0 = time.perf_counter()
        for b in range(nb):
            self._process(buf[b * self.hop:(b + 1) * self.hop])
        rest = buf[nb * self.hop:]
        self.pending = [rest] if len(rest) else []
        self.pending_n = len(rest)
        dt = time.perf_counter() - t0
        self.load = 0.9 * self.load + 0.1 * (dt / (nb * self.hop / self.fs))

    def _process(self, xh):
        if self.dc_block:
            self.dc = 0.9 * self.dc + 0.1 * complex(xh.mean())
            xh = xh - np.complex64(self.dc)
        row = self.spec.feed(xh)
        if row is not None:
            self.seq_fft = (self.seq_fft + 1) & 0xFFFFFFFF
            hdr = struct.pack("<BBHIdff", 1, 0, len(row), self.seq_fft, self.center,
                              self.spec.db_min, self.spec.db_step)
            self.on_fft(hdr + row.tobytes())
        with self.lock:
            users = [(u, u.tun) for u in self.users.values() if u.tun is not None]
        if users:
            seg = np.concatenate((self.tail, xh))
            X = fft(seg)
            for u, t in users:
                if t.wide:
                    self._wfm(u, t, X)
                else:
                    self._channel(u, t, X)
        self.tail = np.array(xh[-self.ov:], dtype=np.complex64)
        self.block += 1

    def _block_phase(self, k0):
        ph = -2.0 * math.pi * ((k0 * self.hop * self.block) % self.N) / self.N
        return np.complex64(complex(math.cos(ph), math.sin(ph)))

    def _channel(self, u, t, X):
        y = ifft(X[t.idx] * self.Hsel)[self.discard:]
        ph = -2.0 * math.pi * ((t.k0 * self.hop * self.block) % self.N) / self.N + u.ph_r
        y = y * t.base_r * np.complex64(complex(math.cos(ph), math.sin(ph)))
        u.ph_r = (u.ph_r - 2.0 * math.pi * t.r * self.L / self.ch_rate) % (2.0 * math.pi)
        inter = np.empty(2 * self.L, np.float32)
        inter[0::2] = y.real
        inter[1::2] = y.imag
        peak = float(np.max(np.abs(inter))) if len(inter) else 0.0
        if self.iq8:
            scale = max(peak / 126.0, 1e-12)
            data = np.round(inter / scale).astype(np.int8).tobytes()
            fmt = 1
        else:
            scale = max(peak / 32000.0, 1e-12)
            data = np.round(inter / scale).astype(np.int16).tobytes()
            fmt = 0
        u.seq = (u.seq + 1) & 0xFFFFFFFF
        hdr = struct.pack("<BBHIdfI", 2, fmt, self.L, u.seq, t.freq, scale, 0)
        u.sink(hdr + data)

    def _wfm(self, u, t, X):
        y = ifft(X[t.idx] * self.Hsel_w)[self.discard_w:] * self._block_phase(t.k0)
        pw = float(np.mean(y.real ** 2 + y.imag ** 2))
        z = np.concatenate((np.array([u.prev], np.complex64), y.astype(np.complex64)))
        u.prev = z[-1]
        d = np.angle(z[1:] * np.conj(z[:-1])).astype(np.float32) * np.float32(self.chw / (2 * math.pi * 75000.0))
        nt = len(self.alpf)
        if u.hist is None or len(u.hist) != nt - 1:
            u.hist = np.zeros(nt - 1, np.float32)
            u.dph = 0
        buf = np.concatenate((u.hist, d))
        win = np.lib.stride_tricks.sliding_window_view(buf, nt)[u.dph::self.adec]
        a = (win @ self.alpf).astype(np.float32)
        u.dph = (u.dph + self.adec * len(a)) - len(d)
        u.hist = buf[-(nt - 1):]
        if _lfilter is not None:
            a, zf = _lfilter([1.0 - self.deem_a], [1.0, -self.deem_a], a, zi=[u.deem * self.deem_a])
            u.deem = float(a[-1]) if len(a) else u.deem
        else:
            k, s = self.deem_a, u.deem
            for i in range(len(a)):
                s = (1.0 - k) * a[i] + k * s
                a[i] = s
            u.deem = s
        a = np.asarray(a, np.float32)
        peak = float(np.max(np.abs(a))) if len(a) else 0.0
        scale = max(peak / 32000.0, 1e-12)
        data = np.round(a / scale).astype(np.int16).tobytes()
        u.seq = (u.seq + 1) & 0xFFFFFFFF
        hdr = struct.pack("<BBHIdff", 3, 0, len(a), u.seq, t.freq, scale, 10.0 * math.log10(pw + 1e-20))
        u.sink(hdr + data)


# --------------------------------------------------------------------------
# Fontes de amostras
# --------------------------------------------------------------------------

TUNERS = {0: "desconhecido", 1: "E4000", 2: "FC0012", 3: "FC0013", 4: "FC2580", 5: "R820T/R820T2", 6: "R828D"}


class SourceBase(threading.Thread):
    def __init__(self, cfg, sink, on_status, center):
        super().__init__(daemon=True)
        self.cfg = cfg
        self.sink = sink
        self.on_status = on_status
        self.center = float(center)
        self.stop_evt = threading.Event()
        sdr = cfg["sdr"]
        self.fs = int(sdr["sample_rate"])
        self.gain = sdr.get("gain", "auto")
        self.ppm = int(sdr.get("ppm", 0))
        self.ds = int(sdr.get("direct_sampling", 0))
        self.bias = bool(sdr.get("bias_tee", False))
        self.up = 0 if self.ds else int(sdr.get("upconverter_hz", 0) or 0)
        self.up_inv = bool(sdr.get("upconverter_inverted", False))
        # acima destes limites o dongle sintoniza direto (VHF/UHF): upconverter em bypass ou RTL-SDR V4
        self.up_max = float(sdr.get("upconverter_max_hz", 30e6))
        self.ds_max = float(sdr.get("direct_sampling_max_hz", 28.8e6))

    def uses_up(self, center):
        return bool(self.up) and center < self.up_max

    def ds_for(self, center):
        return self.ds if (self.ds and center < self.ds_max) else 0

    def inverted_for(self, center):
        return self.uses_up(center) and self.up_inv

    def tuner_freq(self, center):
        if not self.uses_up(center):
            return int(round(center))
        return int(round(self.up - center)) if self.up_inv else int(round(self.up + center))

    def status(self, ok, text):
        try:
            self.on_status(ok, text)
        except Exception:  # pragma: no cover
            pass

    def set_center(self, center):
        self.center = float(center)

    def set_gain(self, gain):
        self.gain = gain

    def stop(self):
        self.stop_evt.set()


def _die_with_parent():  # pragma: no cover
    """No Linux, o filho recebe SIGTERM se o servidor morrer (ate por SIGKILL)."""
    try:
        import ctypes
        ctypes.CDLL("libc.so.6", use_errno=True).prctl(1, signal.SIGTERM)  # PR_SET_PDEATHSIG
    except Exception:
        pass


class RtlTcpSource(SourceBase):
    CHUNK = 131072  # bytes (65536 amostras IQ, ~32 ms a 2,048 MS/s)

    def __init__(self, cfg, sink, on_status, center):
        super().__init__(cfg, sink, on_status, center)
        src = cfg["source"]
        self.host = src.get("host", "127.0.0.1")
        self.port = int(src.get("port", 1234))
        self.spawn = bool(src.get("spawn", True))
        self.path = src.get("rtl_tcp_path", "rtl_tcp")
        self.dev = str(src.get("device_index", 0))
        self.extra = list(src.get("extra_args", []))
        self.sock = None
        self.sock_lock = threading.Lock()
        self.proc = None

    def _ensure_proc(self):
        if not self.spawn:
            return True
        if self.proc is not None and self.proc.poll() is None:
            return True
        exe = shutil.which(self.path) or (self.path if os.path.exists(self.path) else None)
        if exe is None:
            self.status(False, "rtl_tcp não encontrado (%s). Instale o pacote rtl-sdr ou ajuste source.rtl_tcp_path" % self.path)
            return False
        args = [exe, "-a", self.host, "-p", str(self.port), "-s", str(self.fs), "-d", self.dev] + self.extra
        log.info("iniciando: %s", " ".join(args))
        try:
            self.proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                                         preexec_fn=_die_with_parent if sys.platform.startswith("linux") else None)
        except OSError as e:
            self.status(False, "falha ao iniciar rtl_tcp: %s" % e)
            return False
        threading.Thread(target=self._drain_stderr, args=(self.proc,), daemon=True).start()
        time.sleep(1.5)
        return True

    def _drain_stderr(self, proc):
        for line in iter(proc.stderr.readline, b""):
            log.debug("rtl_tcp: %s", line.decode(errors="replace").rstrip())

    def _cmd(self, cmd, value):
        with self.sock_lock:
            if self.sock is not None:
                try:
                    self.sock.sendall(struct.pack(">BI", cmd, int(value) & 0xFFFFFFFF))
                except OSError as e:
                    log.warning("rtl_tcp: falha ao enviar comando 0x%02x: %s", cmd, e)

    def _apply_gain(self):
        g = self.gain
        if g in (None, "auto", "AGC", "agc"):
            self._cmd(0x03, 0)
        else:
            self._cmd(0x03, 1)
            self._cmd(0x04, int(round(float(g) * 10)))

    def _apply_all(self):
        self._cmd(0x02, self.fs)
        if self.ppm:
            self._cmd(0x05, self.ppm)
        self.ds_now = self.ds_for(self.center)
        if self.ds_now:
            self._cmd(0x09, self.ds_now)
        self._cmd(0x08, 0)
        self._apply_gain()
        if self.bias:
            self._cmd(0x0E, 1)
        self._cmd(0x01, self.tuner_freq(self.center))

    def set_center(self, center):
        super().set_center(center)
        ds = self.ds_for(center)
        if ds != getattr(self, "ds_now", 0):
            self._cmd(0x09, ds)
            self.ds_now = ds
        self._cmd(0x01, self.tuner_freq(center))

    def set_gain(self, gain):
        super().set_gain(gain)
        self._apply_gain()

    def stop(self):
        super().stop()
        with self.sock_lock:
            if self.sock is not None:
                try:
                    self.sock.close()
                except OSError:
                    pass
        if self.proc is not None and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(3)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
            log.info("rtl_tcp encerrado")

    def run(self):
        buf = bytearray(self.CHUNK)
        mv = memoryview(buf)
        while not self.stop_evt.is_set():
            if not self._ensure_proc():
                self.stop_evt.wait(10)
                continue
            try:
                s = socket.create_connection((self.host, self.port), timeout=3)
            except OSError as e:
                self.status(False, "rtl_tcp indisponível em %s:%d (%s)" % (self.host, self.port, e))
                self.stop_evt.wait(2)
                continue
            try:
                s.settimeout(5)
                hdr = b""
                while len(hdr) < 12:
                    part = s.recv(12 - len(hdr))
                    if not part:
                        raise IOError("conexão fechada antes do cabeçalho")
                    hdr += part
                if hdr[:4] != b"RTL0":
                    raise IOError("cabeçalho inesperado: %r" % hdr[:4])
                tuner, ngains = struct.unpack(">II", hdr[4:12])
                with self.sock_lock:
                    self.sock = s
                self._apply_all()
                self.status(True, "rtl_tcp ok, sintonizador %s, RF %.3f MHz" % (
                    TUNERS.get(tuner, str(tuner)), self.tuner_freq(self.center) / 1e6))
                while not self.stop_evt.is_set():
                    pos = 0
                    while pos < self.CHUNK:
                        n = s.recv_into(mv[pos:])
                        if n == 0:
                            raise IOError("rtl_tcp fechou a conexão")
                        pos += n
                    a = np.frombuffer(buf, dtype=np.uint8).astype(np.float32)
                    a -= 127.4
                    a *= 1.0 / 128.0
                    self.sink(a.view(np.complex64))
            except Exception as e:
                if not self.stop_evt.is_set():
                    self.status(False, "rtl_tcp: %s" % e)
                    log.warning("rtl_tcp: %s", e)
            finally:
                with self.sock_lock:
                    self.sock = None
                try:
                    s.close()
                except OSError:
                    pass
            self.stop_evt.wait(1)


# ---- simulador: sinais de HF sinteticos, para testar sem hardware ----

MORSE = {
    "A": ".-", "B": "-...", "C": "-.-.", "D": "-..", "E": ".", "F": "..-.", "G": "--.", "H": "....",
    "I": "..", "J": ".---", "K": "-.-", "L": ".-..", "M": "--", "N": "-.", "O": "---", "P": ".--.",
    "Q": "--.-", "R": ".-.", "S": "...", "T": "-", "U": "..-", "V": "...-", "W": ".--", "X": "-..-",
    "Y": "-.--", "Z": "--..", "0": "-----", "1": ".----", "2": "..---", "3": "...--", "4": "....-",
    "5": ".....", "6": "-....", "7": "--...", "8": "---..", "9": "----.", "/": "-..-.",
}



# Varicode do PSK31 (G3PLX), indice = codigo ASCII 0..127
VARICODE = [
    "1010101011", "1011011011", "1011101101", "1101110111", "1011101011", "1101011111", "1011101111", "1011111101",
    "1011111111", "11101111", "11101", "1101101111", "1011011101", "11111", "1101110101", "1110101011",
    "1011110111", "1011110101", "1110101101", "1110101111", "1101011011", "1101101011", "1101101101", "1101010111",
    "1101111011", "1101111101", "1110110111", "1101010101", "1101011101", "1110111011", "1011111011", "1101111111",
    "1", "111111111", "101011111", "111110101", "111011011", "1011010101", "1010111011", "101111111",
    "11111011", "11110111", "101101111", "111011111", "1110101", "110101", "1010111", "110101111",
    "10110111", "10111101", "11101101", "11111111", "101110111", "101011011", "101101011", "110101101",
    "110101011", "110110111", "11110101", "110111101", "111101101", "1010101", "111010111", "1010101111",
    "1010111101", "1111101", "11101011", "10101101", "10110101", "1110111", "11011011", "11111101",
    "101010101", "1111111", "111111101", "101111101", "11010111", "10111011", "11011101", "10101011",
    "11010101", "111011101", "10101111", "1101111", "1101101", "101010111", "110110101", "101011101",
    "101110101", "101111011", "1010101101", "111110111", "111101111", "111111011", "1010111111", "101101101",
    "1011011111", "1011", "1011111", "101111", "101101", "11", "111101", "1011011",
    "101011", "1101", "111101011", "10111111", "11011", "111011", "1111", "111",
    "111111", "110111111", "10101", "10111", "101", "110111", "1111011", "1101011",
    "11011111", "1011101", "111010101", "1010110111", "110111011", "1010110101", "1011010111", "1110110101",
]
# ITA2 (Baudot) com figuras no padrao TTY norte-americano usado no RTTY amador; 27 = FIGS, 31 = LTRS
ITA2_LTRS = "\x00E\nA SIU\rDRJNFCKTZLWHYPQOBG\x00MXV\x00"
ITA2_FIGS = "\x003\n- '87\r$4',!:(5\")2#6019?&\x00./;\x00"


def psk31_bits(text):
    bits = "0" * 40
    for ch in text:
        code = VARICODE[ord(ch)] if ord(ch) < 128 else VARICODE[ord("?")]
        bits += code + "00"
    return bits + "0" * 40


def ita2_codes(text):
    out, figs = [31, 31], False
    for ch in text.upper():
        if ch == " ":
            out.append(4)
            figs = False  # o receptor volta para letras depois do espaco (USOS)
            continue
        if ch in ITA2_LTRS and ch not in "\x00":
            if figs:
                out.append(31)
                figs = False
            out.append(ITA2_LTRS.index(ch))
        elif ch in ITA2_FIGS:
            if not figs:
                out.append(27)
                figs = True
            out.append(ITA2_FIGS.index(ch))
    return out + [8, 2, 31, 31]


def morse_intervals(text, wpm):
    dot = 1.2 / wpm
    t, on = 0.0, []
    for word in text.upper().split():
        for ch in word:
            for sym in MORSE.get(ch, ""):
                d = dot if sym == "." else 3 * dot
                on.append((t, t + d))
                t += d + dot
            t += 2 * dot
        t += 4 * dot
    t += 10 * dot
    return np.array([a for a, _ in on]), np.array([b for _, b in on]), t


def bessel_j(k, x):
    s = 0.0
    k = abs(k)
    for m in range(40):
        s += (-1) ** m / (math.factorial(m) * math.factorial(m + k)) * (x / 2.0) ** (2 * m + k)
    return s


def ramp_gate(t, start, end, edge=0.005):
    return np.clip(np.minimum((t - start) / edge, (end - t) / edge), 0.0, 1.0)


class SimStation:
    def __init__(self, kind, f, amp, **p):
        self.kind, self.f, self.amp, self.p = kind, float(f), float(amp), p
        self.fade_T = p.get("fade", 9.0 + (hash((kind, int(f))) % 11))
        self.fade_ph = (int(f) % 997) / 997.0 * 2 * math.pi
        if kind == "am":
            notes = p.get("notes", (262, 330, 392, 523))
            self.offs = [0.0] + [s * n for n in notes for s in (1, -1)]
        elif kind == "cw":
            self.offs = [0.0]
            self.k_on, self.k_off, self.k_T = morse_intervals(p.get("text", "CQ DE PU4MAY"), p.get("wpm", 18))
        elif kind in ("usb", "lsb"):
            sgn = 1 if kind == "usb" else -1
            self.tones = p.get("tones", (450, 800, 1250, 1900))
            self.offs = [sgn * t for t in self.tones]
        elif kind == "nfm":
            self.fm, self.beta = 1000.0, 2.5
            self.ks = list(range(-6, 7))
            self.offs = [k * self.fm for k in self.ks]
            self.jk = [bessel_j(k, self.beta) * (-1 if (k < 0 and k % 2) else 1) for k in self.ks]
        elif kind == "wwv":
            self.offs = [0.0, 1000.0, -1000.0, 600.0, -600.0]
        elif kind == "psk":
            self.offs = [0.0]
            bits = np.array([int(b) for b in psk31_bits(p.get("text", "CQ CQ DE PU4MAY PU4MAY PSE K "))])
            sign = np.empty(len(bits))
            sg = 1.0
            for i, b in enumerate(bits):
                prev = sg
                if b == 0:
                    sg = -sg
                sign[i] = prev
            self.p_bits, self.p_prev, self.p_T = bits, sign, 1.0 / 31.25
        elif kind == "rtty":
            self.offs = [85.0, -85.0]  # marca na frequencia de RF mais alta
            seq = []
            for code in ita2_codes(p.get("text", "RYRYRY CQ CQ DE PU4MAY PU4MAY K")):
                seq += [0] + [(code >> i) & 1 for i in range(5)] + [1, 1]  # partida, 5 bits, 1,5 parada (2 meios)
            bit = 1.0 / 45.45
            dur = [bit] * len(seq)
            for i in range(7, len(dur), 8):
                dur[i] = bit * 0.5
            starts = np.concatenate(([0.0], np.cumsum(dur)[:-1]))
            self.r_starts, self.r_bits, self.r_T = starts, np.array(seq), float(np.sum(dur)) + 1.5
        elif kind == "wfm":
            self.offs = []

    def fade(self, t):
        return 0.55 + 0.45 * np.sin(2 * np.pi * t / self.fade_T + self.fade_ph)

    def amps(self, t):
        A = self.amp * self.fade(t)
        k = self.kind
        if k == "am":
            notes = len(self.offs) // 2
            per = self.p.get("note_s", 0.35)
            cols = [A]
            idx = np.floor(t / per).astype(np.int64) % notes
            pos = t - np.floor(t / per) * per
            gate = ramp_gate(pos, 0.0, per, 0.01)
            for i in range(notes):
                g = A * 0.3 * gate * (idx == i)
                cols += [g, g]
            return np.stack(cols, axis=1)
        if k == "cw":
            tm = np.mod(t, self.k_T)
            j = np.searchsorted(self.k_on, tm, side="right") - 1
            j = np.clip(j, 0, len(self.k_on) - 1)
            g = ramp_gate(tm, self.k_on[j], self.k_off[j], 0.005)
            return (A * g)[:, None]
        if k in ("usb", "lsb"):
            talk = ramp_gate(np.mod(t, 12.0), 0.0, 8.0, 0.05)
            syl = np.maximum(0.0, np.sin(np.pi * 4.3 * t)) ** 0.6 * (0.6 + 0.4 * np.sin(2 * np.pi * 0.7 * t))
            cols = []
            for i, _ in enumerate(self.tones):
                w = 0.5 + 0.5 * np.sin(2 * np.pi * (1.3 + 0.4 * i) * t + i)
                cols.append(A * 0.5 * talk * syl * w)
            return np.stack(cols, axis=1)
        if k == "nfm":
            on = ramp_gate(np.mod(t, 12.0), 0.0, 6.0, 0.02)
            return np.stack([A * on * jk for jk in self.jk], axis=1)
        if k == "psk":
            on = ramp_gate(np.mod(t, 20.0), 0.0, 14.0, 0.05)
            tm = np.mod(t, len(self.p_bits) * self.p_T)
            i = np.minimum((tm / self.p_T).astype(np.int64), len(self.p_bits) - 1)
            frac = tm / self.p_T - i
            v = np.where(self.p_bits[i] == 0, self.p_prev[i] * np.cos(np.pi * frac), self.p_prev[i])
            return (A * on * v)[:, None]
        if k == "rtty":
            tm = np.mod(t, self.r_T)
            j = np.clip(np.searchsorted(self.r_starts, tm, side="right") - 1, 0, len(self.r_bits) - 1)
            b = np.where(tm > self.r_starts[-1] + 0.03, 1, self.r_bits[j])
            return np.stack([A * (b == 1), A * (b == 0)], axis=1)
        if k == "wwv":
            frac = np.mod(t, 1.0)
            tick = ramp_gate(frac, 0.0, 0.005, 0.001)
            tone = 1.0 - ramp_gate(frac, 0.0, 0.04, 0.002)
            c = np.full_like(t, 1.0)
            return np.stack([A * c, A * 0.5 * tick, A * 0.5 * tick, A * 0.2 * tone, A * 0.2 * tone], axis=1)
        return np.zeros((len(t), len(self.offs)))


def sim_stations():
    S = SimStation
    return [
        S("am", 570e3, 0.05, notes=(262, 330, 392, 523)), S("am", 740e3, 0.08, notes=(294, 370, 440, 587)),
        S("am", 920e3, 0.04, notes=(220, 277, 330)), S("am", 1170e3, 0.06, notes=(349, 440, 523)),
        S("am", 1400e3, 0.02, notes=(392, 494, 587)),
        S("am", 3330e3, 0.01), S("cw", 3560e3, 0.004, text="CQ CQ DE PU4MAY PU4MAY K", wpm=16),
        S("lsb", 3750e3, 0.006), S("am", 3940e3, 0.008),
        S("am", 4885e3, 0.01, notes=(330, 415, 494)), S("am", 5940e3, 0.02),
        S("am", 6010e3, 0.015, notes=(440, 554, 659)), S("am", 6180e3, 0.03, notes=(392, 494, 587, 784)),
        S("cw", 7030e3, 0.006, text="VVV DE PU4MAY IFSC SDR TESTE", wpm=18), S("lsb", 7110e3, 0.01),
        S("lsb", 7160e3, 0.004, tones=(380, 720, 1400, 2100)), S("am", 7205e3, 0.02), S("am", 7300e3, 0.03),
        S("am", 7350e3, 0.015, notes=(294, 349, 440)),
        S("am", 9505e3, 0.02), S("am", 9580e3, 0.03, notes=(262, 330, 392)), S("am", 9650e3, 0.015),
        S("am", 9735e3, 0.02, notes=(370, 466, 554)), S("wwv", 10000e3, 0.01),
        S("cw", 10110e3, 0.003, text="IFSC SDR 30M", wpm=22),
        S("am", 11700e3, 0.015), S("am", 11780e3, 0.03, notes=(330, 392, 494, 659)), S("am", 11900e3, 0.02),
        S("am", 12000e3, 0.01),
        S("am", 13700e3, 0.02), S("cw", 14020e3, 0.005, text="CQ TEST PU4MAY", wpm=24),
        S("usb", 14200e3, 0.01), S("usb", 14250e3, 0.005, tones=(500, 900, 1500, 2300)),
        S("wwv", 15000e3, 0.008), S("am", 15400e3, 0.02), S("am", 15550e3, 0.01),
        S("am", 17700e3, 0.015), S("cw", 18100e3, 0.003, text="DE PU4MAY", wpm=15), S("usb", 18140e3, 0.004),
        S("cw", 21050e3, 0.004, text="CQ 15M DE PU4MAY", wpm=20), S("usb", 21300e3, 0.006),
        S("am", 21600e3, 0.01),
        S("cw", 28050e3, 0.003, text="PU4MAY BEACON", wpm=12), S("usb", 28400e3, 0.005),
        S("nfm", 29600e3, 0.01),
        S("psk", 7071e3, 0.004, text="CQ CQ DE PU4MAY PU4MAY IFSC SDR PSK31 TESTE PSE K "),
        S("rtty", 7045e3, 0.005, text="RYRYRY CQ CQ DE PU4MAY PU4MAY IFSC SDR RTTY 73 K"),
        S("psk", 14071e3, 0.005, text="CQ CQ CQ DE PU4MAY PU4MAY SAO JOSE SC PSE K "),
        S("rtty", 14085e3, 0.006, text="RYRYRY CQ TEST DE PU4MAY PU4MAY 599 001 K"),
        S("am", 118700e3, 0.02, notes=(440, 554)), S("am", 120100e3, 0.015, notes=(392, 494)),
        S("am", 126900e3, 0.01, notes=(330, 415)),
        S("nfm", 145250e3, 0.02), S("nfm", 146700e3, 0.015), S("nfm", 156800e3, 0.02), S("nfm", 156300e3, 0.01),
        S("cw", 433920e3, 0.03, text="EEEEE TTTTT EEEEE", wpm=60), S("nfm", 439100e3, 0.015),
        S("nfm", 435500e3, 0.006),
    ]


# FM comercial simulada (MHz, amplitude, notas da melodia)
SIM_WFM = [(87.7, .02, (262, 330, 392)), (90.7, .06, (294, 370, 440)), (91.3, .05, (330, 415, 494)),
           (92.1, .04, (349, 440, 523)), (92.5, .03, (392, 494, 587)), (93.1, .05, (440, 554, 659)),
           (97.7, .06, (262, 392, 523)), (98.3, .02, (294, 440, 587)), (100.9, .06, (330, 494, 659)),
           (101.7, .07, (349, 523, 698)), (103.3, .05, (392, 587, 784)), (105.5, .04, (440, 659, 880))]


class WfmSim:
    """Emissora de FM comercial simulada: melodia de notas, desvio de 50 kHz."""

    def __init__(self, f, amp, notes):
        self.f, self.amp, self.notes = float(f), float(amp), notes
        self.th = 0.0
        self.phi = 0.0

    def gen(self, n0, n, fs, center):
        t = (n0 + np.arange(n)) / fs
        k = (np.floor(t / 0.3).astype(np.int64)) % len(self.notes)
        fn = np.asarray(self.notes, np.float64)[k]
        th = self.th + np.cumsum(2 * np.pi * fn / fs)
        self.th = float(th[-1] % (2 * np.pi))
        m = 0.7 * np.sin(th) + 0.3 * np.sin(2 * th)
        dphi = 2 * np.pi * ((self.f - center) + 50e3 * m) / fs
        ph = self.phi + np.cumsum(dphi)
        self.phi = float(ph[-1] % (2 * np.pi))
        return (self.amp * np.exp(1j * ph)).astype(np.complex64)


class SimSource(SourceBase):
    """Gera IQ de banda larga em tempo real, quantizado em 8 bits como um RTL-SDR."""

    Q = 2048   # amostras por sub-bloco (envoltoria constante dentro dele)
    S = 28     # sub-blocos por bloco

    def __init__(self, cfg, sink, on_status, center):
        super().__init__(cfg, sink, on_status, center)
        self.stations = sim_stations()
        self.wfm_all = [WfmSim(f * 1e6, a, nt) for f, a, nt in SIM_WFM]
        self.lock = threading.Lock()
        self.noise = 0.0025
        self._rebuild()

    def _rebuild(self):
        lim = self.fs / 2.0 * 0.97
        F, owners = [], []
        for st in self.stations:
            d = st.f - self.center
            if abs(d) + 3000 < lim and st.offs:
                for i, o in enumerate(st.offs):
                    F.append(d + o)
                owners.append(st)
        F = np.array(F, dtype=np.float64)
        q = np.arange(self.Q)
        R = np.exp(2j * np.pi * np.outer(F, q) / self.fs).astype(np.complex64) if len(F) else None
        wfm = [w for w in self.wfm_all if abs(w.f - self.center) + 100e3 < lim]
        with self.lock:
            self.F, self.R, self.owners, self.phase, self.wfm = F, R, owners, np.zeros(len(F)), wfm

    def set_center(self, center):
        super().set_center(center)
        self._rebuild()

    def run(self):
        self.status(True, "simulador ativo (sinais sintéticos de HF)")
        blk = self.Q * self.S
        dt = blk / self.fs
        t_next = time.perf_counter()
        n0 = 0
        rng = np.random.default_rng(1)
        while not self.stop_evt.is_set():
            t_sub = (n0 + np.arange(self.S) * self.Q) / self.fs
            with self.lock:
                F, R, owners, phase = self.F, self.R, self.owners, self.phase
                x = (rng.standard_normal(2 * blk, dtype=np.float32) * self.noise).view(np.complex64)
                if R is not None:
                    A = np.concatenate([st.amps(t_sub) for st in owners], axis=1)
                    ph = phase[None, :] + 2 * np.pi * np.outer(np.arange(self.S) * self.Q, F) / self.fs
                    M = (A * np.exp(1j * ph)).astype(np.complex64)
                    x += (M @ R).reshape(-1)
                    self.phase = np.mod(phase + 2 * np.pi * F * blk / self.fs, 2 * np.pi)
                for w in self.wfm:
                    x += w.gen(n0, blk, self.fs, self.center)
            v = x.view(np.float32)
            np.clip(np.round(v * 128.0 + 127.4), 0, 255, out=v)
            v -= 127.4
            v *= 1.0 / 128.0
            self.sink(x)
            n0 += blk
            t_next += dt
            wait = t_next - time.perf_counter()
            if wait > 0:
                time.sleep(wait)
            elif wait < -1.0:
                t_next = time.perf_counter()


def make_source(cfg, sink, on_status, center):
    kind = cfg["source"].get("type", "rtl_tcp")
    if kind == "sim":
        return SimSource(cfg, sink, on_status, center)
    if kind == "rtl_tcp":
        return RtlTcpSource(cfg, sink, on_status, center)
    raise ValueError("source.type desconhecido: %s (use rtl_tcp ou sim)" % kind)


# --------------------------------------------------------------------------
# Servidor web: pagina, status e WebSocket
# --------------------------------------------------------------------------


# --------------------------------------------------------------------------
# Grade de emissoras de ondas curtas (EiBi, eibispace.de): baixada pela estacao
# --------------------------------------------------------------------------

def eibi_season(d=None):
    """Temporada EiBi atual: A (verao do norte, ultimo domingo de marco a ultimo de outubro) ou B."""
    d = d or datetime.datetime.now(datetime.timezone.utc).date()

    def last_sunday(y, m):
        nxt = datetime.date(y + (m == 12), m % 12 + 1, 1)
        last = nxt - datetime.timedelta(days=1)
        return last - datetime.timedelta(days=(last.weekday() + 1) % 7)

    a, b = last_sunday(d.year, 3), last_sunday(d.year, 10)
    if a <= d < b:
        return "a%02d" % (d.year % 100)
    if d >= b:
        return "b%02d" % (d.year % 100)
    return "b%02d" % ((d.year - 1) % 100)


def previous_season(code):
    letter, yy = code[0], int(code[1:])
    return ("b%02d" % ((yy - 1) % 100)) if letter == "a" else ("a%02d" % yy)


def parse_eibi(text):
    rows = []
    for line in text.splitlines()[1:]:
        p = line.split(";")
        if len(p) < 7:
            continue
        try:
            khz = float(p[0])
            t0, t1 = p[1].split("-")
            rows.append([khz, int(t0), int(t1), p[2].strip(), p[3].strip(), p[4].strip(), p[5].strip(),
                         p[6].strip(), p[7].strip() if len(p) > 7 else ""])
        except (ValueError, IndexError):
            continue
    rows.sort(key=lambda r: r[0])
    return rows


class EibiSchedule(threading.Thread):
    def __init__(self, cfg):
        super().__init__(daemon=True)
        self.enabled = bool(cfg.get("enabled", True))
        self.url = cfg.get("url", "auto")
        self.cache = os.path.join(HERE, "cache")
        self.rows, self.keys, self.season = [], [], ""

    def label(self):
        return ("EiBi " + self.season.upper()) if self.rows else ""

    def query(self, lo_hz, hi_hz, limit=800):
        if not self.rows:
            return []
        import bisect
        i = bisect.bisect_left(self.keys, lo_hz / 1e3)
        j = bisect.bisect_right(self.keys, hi_hz / 1e3)
        return self.rows[i:min(j, i + limit)]

    def _load(self, text, season):
        rows = parse_eibi(text)
        if rows:
            self.rows, self.keys, self.season = rows, [r[0] for r in rows], season
            log.info("EiBi %s: %d entradas", season.upper(), len(rows))
        return bool(rows)

    def _fetch(self, season):
        import urllib.request
        url = self.url if self.url != "auto" else "http://www.eibispace.de/dx/sked-%s.csv" % season
        req = urllib.request.Request(url, headers={"User-Agent": "IFSC-SDR/" + VERSION})
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.read().decode("latin-1")

    def run(self):
        if not self.enabled:
            return
        os.makedirs(self.cache, exist_ok=True)
        while True:
            cur = eibi_season()
            done = False
            for season in ([cur, previous_season(cur)] if self.url == "auto" else [cur]):
                path = os.path.join(self.cache, "sked-%s.csv" % season)
                fresh = os.path.exists(path) and time.time() - os.path.getmtime(path) < 7 * 86400
                if fresh:
                    with open(path, encoding="utf-8") as f:
                        done = self._load(f.read(), season)
                if not done:
                    try:
                        text = self._fetch(season)
                        if self._load(text, season):
                            with open(path, "w", encoding="utf-8") as f:
                                f.write(text)
                            done = True
                    except Exception as e:
                        log.info("EiBi %s indisponivel (%s)", season.upper(), e)
                        if os.path.exists(path):
                            with open(path, encoding="utf-8") as f:
                                done = self._load(f.read(), season)
                if done:
                    break
            time.sleep(86400 if done else 6 * 3600)


class Client:
    def __init__(self, ws, cid, ip):
        self.ws = ws
        self.id = cid
        self.ip = ip
        self.q = asyncio.Queue(maxsize=160)
        self.admin = False
        self.freq = None
        self.mode = ""
        self.drops = 0
        self.t0 = time.time()

    def push(self, item):
        try:
            self.q.put_nowait(item)
        except asyncio.QueueFull:
            try:
                self.q.get_nowait()
                self.drops += 1
            except asyncio.QueueEmpty:
                pass
            try:
                self.q.put_nowait(item)
            except asyncio.QueueFull:
                pass


class Station:
    def __init__(self, cfg):
        self.cfg = cfg
        self.loop = None
        self.clients = {}
        self.engine = Engine(cfg, on_fft=self._fft_from_thread)
        self.presets = {p["id"]: p for p in cfg.get("presets", [])}
        start = self.presets.get(cfg.get("start_preset")) or (cfg["presets"][0] if cfg.get("presets") else
                                                               {"id": "", "center": 7150000, "freq": 7100000, "mode": "lsb"})
        self.preset_id = start.get("id", "")
        self.start_id = self.preset_id
        self.center = float(start["center"])
        self.source = make_source(cfg, self.engine.feed, self._status_from_thread, self.center)
        self.engine.set_center(self.center, self.source.inverted_for(self.center))
        self.rf_max = float(cfg["sdr"].get("tuner_max_hz", 1766e6))
        self.eibi = EibiSchedule(cfg.get("eibi", {}))
        self.src_ok, self.src_text = False, "iniciando"
        self.last_change = 0.0
        self.started = time.time()
        self.users_dirty = True
        ctl = cfg["control"]
        self.policy = ctl.get("band_change", "anyone")
        self.cooldown = float(ctl.get("band_cooldown_s", 15))
        self.idle_return = float(ctl.get("idle_return_s", 300) or 0)
        self.idle_since = time.time()
        self.admin_pw = str(ctl.get("admin_password", "") or "")

    # ---- pontes thread -> asyncio ----
    def _fft_from_thread(self, pkt):
        if self.loop is not None:
            self.loop.call_soon_threadsafe(self._broadcast, ("b", pkt))

    def _status_from_thread(self, ok, text):
        if self.loop is not None:
            self.loop.call_soon_threadsafe(self._set_status, ok, text)

    def _set_status(self, ok, text):
        if (ok, text) != (self.src_ok, self.src_text):
            (log.info if ok else log.warning)("fonte: %s", text)
        self.src_ok, self.src_text = ok, text
        self._broadcast(("s", json.dumps({"t": "src", "ok": ok, "text": text})))

    def _broadcast(self, item):
        for c in list(self.clients.values()):
            c.push(item)

    def _send(self, c, obj):
        c.push(("s", json.dumps(obj)))

    # ---- logica ----
    def _hello(self, c):
        cfg, e = self.cfg, self.engine
        return {
            "t": "hello", "v": VERSION, "id": c.id, "station": cfg["station"],
            "fs": e.fs, "center": self.center, "ch_rate": e.ch_rate, "fft_size": e.spec.size,
            "fps": cfg["dsp"]["fps"], "presets": cfg.get("presets", []), "bookmarks": cfg.get("bookmarks", []),
            "preset": self.preset_id, "band_change": self.policy, "cooldown": self.cooldown,
            "upconverter_hz": 0 if self.source.ds else self.source.up, "direct_sampling": self.source.ds,
            "upconverter_max_hz": self.source.up_max, "direct_sampling_max_hz": self.source.ds_max,
            "wfm_rate": e.arate, "wfm_ch": e.chw, "rf_max": self.rf_max, "emissoras": cfg.get("emissoras", []),
            "eibi": self.eibi.label(),
            "src": {"ok": self.src_ok, "text": self.src_text, "type": cfg["source"].get("type")},
            "listeners": len(self.clients), "max": cfg["http"]["max_clients"],
            "admin_enabled": bool(self.admin_pw), "gain": self.source.gain,
        }

    def _tune(self, c, f, notify=False):
        wide = c.mode == "wfm"
        f2 = self.engine.clamp(f, wide)
        c.freq = f2
        self.engine.tune(c.id, f2, lambda pkt, c=c: self.loop.call_soon_threadsafe(c.push, ("b", pkt)), wide)
        if notify or abs(f2 - f) > 0.5:
            self._send(c, {"t": "tuned", "f": f2})
        self.users_dirty = True

    def _default_freq(self):
        p = self.presets.get(self.preset_id)
        if p and "freq" in p:
            return float(p["freq"])
        return self.center

    def _change_center(self, c, newc, pid=None):
        now = time.time()
        others = len(self.clients) > 1
        if not c.admin:
            if self.policy == "admin":
                return self._send(c, {"t": "msg", "lvl": "w", "text": "nesta estação só o administrador troca a banda"})
            if self.policy == "alone" and others:
                return self._send(c, {"t": "msg", "lvl": "w",
                                      "text": "a banda só pode ser trocada quando você é o único ouvinte"})
            if self.policy == "nobody":
                return self._send(c, {"t": "msg", "lvl": "w", "text": "a banda desta estação é fixa"})
            wait = self.cooldown - (now - self.last_change)
            if others and wait > 0:
                return self._send(c, {"t": "msg", "lvl": "w",
                                      "text": "outra pessoa trocou a banda há pouco; aguarde %d s" % math.ceil(wait)})
        newc = self._apply_center(newc, pid, c.id)
        log.info("banda trocada por %s: centro %.3f MHz (%s)", c.id, newc / 1e6, self.preset_id or "manual")

    def _apply_center(self, newc, pid, by):
        fs = self.engine.fs
        newc = min(max(float(newc), fs / 2.0), self.rf_max - fs / 2.0)
        self.center = newc
        self.preset_id = pid or ""
        self.last_change = time.time()
        self.engine.set_center(newc, self.source.inverted_for(newc))
        self.source.set_center(newc)
        target = self._default_freq()
        for cl in list(self.clients.values()):
            lo, hi = self.engine.window(cl.mode == "wfm")
            if cl.freq is None or not (lo <= cl.freq <= hi):
                self._tune(cl, target, notify=True)
        self._broadcast(("s", json.dumps({"t": "center", "center": newc, "preset": self.preset_id, "by": by})))
        return newc

    async def idle_task(self):
        """Sem ouvintes por control.idle_return_s segundos, volta para a faixa inicial (start_preset)."""
        while True:
            await asyncio.sleep(min(10.0, max(1.0, self.idle_return / 4.0)))
            if self.idle_return <= 0 or self.clients or self.idle_since is None:
                continue
            p = self.presets.get(self.start_id)
            if not p or (self.preset_id == p["id"] and abs(self.center - float(p["center"])) < 1):
                continue
            if time.time() - self.idle_since >= self.idle_return:
                log.info("sem ouvintes ha %d s: voltando para a faixa inicial (%s)", self.idle_return, p["id"])
                self._apply_center(float(p["center"]), p["id"], "idle")

    async def _on_msg(self, c, text):
        try:
            m = json.loads(text)
        except ValueError:
            return
        if not isinstance(m, dict):
            return
        t = m.get("t")
        try:
            if t == "tune":
                if isinstance(m.get("m"), str):
                    c.mode = m["m"][:4]
                self._tune(c, float(m["f"]))
            elif t == "preset":
                p = self.presets.get(str(m.get("id")))
                if p is None:
                    return self._send(c, {"t": "msg", "lvl": "w", "text": "banda desconhecida"})
                before = self.center
                self._change_center(c, p["center"], p["id"])
                if self.center != before or abs(self.center - float(p["center"])) < 1:
                    self._tune(c, float(m.get("f", p.get("freq", p["center"]))), notify=True)
            elif t == "center":
                before = self.center
                self._change_center(c, float(m["f"]))
                if self.center != before and "tune" in m:
                    self._tune(c, float(m["tune"]), notify=True)
            elif t == "admin":
                ok = bool(self.admin_pw) and hmac.compare_digest(str(m.get("pw", "")), self.admin_pw)
                c.admin = ok
                self._send(c, {"t": "admin", "ok": ok})
                log.info("admin %s para %s (%s)", "aceito" if ok else "recusado", c.id, c.ip)
            elif t == "gain":
                if not c.admin:
                    return self._send(c, {"t": "msg", "lvl": "w", "text": "só o administrador muda o ganho"})
                v = m.get("v", "auto")
                v = "auto" if v in ("auto", None, "") else float(v)
                self.source.set_gain(v)
                self._broadcast(("s", json.dumps({"t": "gain", "v": v})))
            elif t == "ping":
                self._send(c, {"t": "pong", "c": m.get("c")})
            elif t == "sked":
                lo, hi = float(m.get("lo", 0)), float(m.get("hi", 0))
                self._send(c, {"t": "sked", "src": self.eibi.label(), "lo": lo, "hi": hi, "rows": self.eibi.query(lo, hi)})
        except (KeyError, TypeError, ValueError) as e:
            self._send(c, {"t": "msg", "lvl": "w", "text": "comando inválido: %s" % e})

    def _origin_ok(self, origin):
        allowed = self.cfg["http"].get("allowed_origins", ["*"])
        return (not allowed) or ("*" in allowed) or (not origin) or (origin in allowed)

    async def ws_handler(self, request):
        if not self._origin_ok(request.headers.get("Origin", "")):
            return web.Response(status=403, text="origem não permitida")
        ws = web.WebSocketResponse(heartbeat=25, max_msg_size=16384, compress=False)
        await ws.prepare(request)
        if len(self.clients) >= int(self.cfg["http"]["max_clients"]):
            await ws.send_str(json.dumps({"t": "full", "max": self.cfg["http"]["max_clients"]}))
            await ws.close()
            return ws
        cid = secrets.token_hex(3)
        ip = (request.headers.get("CF-Connecting-IP") or
              request.headers.get("X-Forwarded-For", "").split(",")[0].strip() or request.remote or "?")
        c = Client(ws, cid, ip)
        self.clients[cid] = c
        self.idle_since = None
        sender = asyncio.create_task(self._sender(c))
        log.info("ouvinte %s conectou (%s); total %d", cid, ip, len(self.clients))
        self._send(c, self._hello(c))
        self._tune(c, self._default_freq(), notify=True)
        try:
            async for msg in ws:
                if msg.type == WSMsgType.TEXT:
                    await self._on_msg(c, msg.data)
                elif msg.type == WSMsgType.ERROR:
                    break
        finally:
            self.clients.pop(cid, None)
            if not self.clients:
                self.idle_since = time.time()
            self.engine.remove(cid)
            sender.cancel()
            self.users_dirty = True
            log.info("ouvinte %s saiu apos %d s (quadros descartados: %d); total %d",
                     cid, time.time() - c.t0, c.drops, len(self.clients))
        return ws

    async def _sender(self, c):
        try:
            while True:
                kind, data = await c.q.get()
                if kind == "b":
                    await c.ws.send_bytes(data)
                else:
                    await c.ws.send_str(data)
        except asyncio.CancelledError:
            pass
        except Exception as e:
            log.debug("envio para %s interrompido: %s", c.id, e)

    async def users_task(self):
        while True:
            await asyncio.sleep(2.0)
            if self.users_dirty:
                self.users_dirty = False
                lst = [[cl.id, cl.freq, cl.mode] for cl in self.clients.values() if cl.freq is not None]
                self._broadcast(("s", json.dumps({"t": "users", "n": len(self.clients), "u": lst})))

    def status_dict(self):
        return {
            "name": self.cfg["station"].get("name"), "version": VERSION, "online": True,
            "listeners": len(self.clients), "max": self.cfg["http"]["max_clients"],
            "center": self.center, "preset": self.preset_id, "source_ok": self.src_ok,
            "source": self.src_text, "uptime_s": int(time.time() - self.started),
            "dsp_load": round(self.engine.load, 3),
        }

    async def status_handler(self, request):
        return web.json_response(self.status_dict(), headers={"Access-Control-Allow-Origin": "*",
                                                               "Cache-Control": "no-store"})

    async def sked_handler(self, request):
        try:
            lo, hi = float(request.query.get("lo", 0)), float(request.query.get("hi", 0))
        except ValueError:
            lo = hi = 0.0
        return web.json_response({"src": self.eibi.label(), "rows": self.eibi.query(lo, hi)},
                                 headers={"Access-Control-Allow-Origin": "*", "Cache-Control": "max-age=600"})

    async def page_handler(self, request):
        h = self.cfg["http"]
        page = h.get("page", "../index.html")
        if not os.path.isabs(page):
            page = os.path.normpath(os.path.join(HERE, page))
        if h.get("serve_page", True) and os.path.isfile(page):
            return web.FileResponse(page, headers={"Cache-Control": "no-cache"})
        return web.Response(text="IFSC SDR: estação no ar. Abra a página pública e informe este endereço.\n",
                            content_type="text/plain")


async def amain(cfg):
    st = Station(cfg)
    st.loop = asyncio.get_running_loop()
    app = web.Application()
    app.router.add_get("/", st.page_handler)
    app.router.add_get("/index.html", st.page_handler)
    app.router.add_get("/ws", st.ws_handler)
    app.router.add_get("/status.json", st.status_handler)
    app.router.add_get("/sked.json", st.sked_handler)
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    h = cfg["http"]
    site = web.TCPSite(runner, h["host"], int(h["port"]))
    await site.start()
    st.source.start()
    st.eibi.start()
    asyncio.create_task(st.users_task())
    asyncio.create_task(st.idle_task())
    log.info("IFSC SDR %s no ar: http://%s:%d  (WebSocket em /ws, status em /status.json)",
             VERSION, "localhost" if h["host"] in ("0.0.0.0", "::") else h["host"], int(h["port"]))
    stop = asyncio.Event()
    for sig in (signal.SIGTERM, signal.SIGHUP):  # kill e systemctl stop: sair limpo, fechando o rtl_tcp
        try:
            st.loop.add_signal_handler(sig, stop.set)
        except (NotImplementedError, AttributeError, ValueError):
            pass
    try:
        await stop.wait()
        log.info("sinal recebido, encerrando")
    finally:
        st.source.stop()
        await runner.cleanup()


def main():
    ap = argparse.ArgumentParser(description="IFSC SDR: servidor da estacao receptora")
    ap.add_argument("-c", "--config", default=os.path.join(HERE, "config.json"), help="arquivo de configuracao")
    ap.add_argument("--sim", action="store_true", help="usar o simulador em vez do RTL-SDR")
    ap.add_argument("--host", help="endereco de escuta (padrao do config: 0.0.0.0)")
    ap.add_argument("--port", type=int, help="porta HTTP/WebSocket (padrao 8073)")
    ap.add_argument("-v", "--verbose", action="store_true", help="mostrar mensagens de depuracao")
    args = ap.parse_args()
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
    cfg = load_config(args.config)
    if args.sim:
        cfg["source"]["type"] = "sim"
    if args.host:
        cfg["http"]["host"] = args.host
    if args.port:
        cfg["http"]["port"] = args.port
    try:
        asyncio.run(amain(cfg))
    except KeyboardInterrupt:
        log.info("encerrado")


if __name__ == "__main__":
    main()
