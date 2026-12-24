const S={pitch:700,agc:true,mgain:60,sql:-160};const DEC={afc:true};
const clamp = (v, a, b) => v < a ? a : v > b ? b : v;
function passband(mode, bw){
  if (mode === 'usb') return [300, 300 + bw];
  if (mode === 'lsb') return [-300 - bw, -300];
  return [-bw/2, bw/2];
}
class Demod {
  constructor(fs){
    this.fs = fs; this.NT = 255; this.hr = new Float32Array(this.NT); this.hi = new Float32Array(this.NT);
    this.br = new Float32Array(2*this.NT); this.bi = new Float32Array(2*this.NT); this.pos = 0;
    this.mode = 'lsb'; this.bw = 2700; this.shift = 0; this.shPh = 0; this.cwPh = 0;
    this.env = 1e-4; this.hang = 0; this.dc = 0; this.pI = 1; this.pQ = 0; this.lp = 0; this.power = -200; this.sqlOpen = true;
    this.design();
  }
  setRate(fs){ if (fs !== this.fs){ this.fs = fs; this.design(); } }
  set(mode, bw){ if (mode !== this.mode){ this.env = 1e-4; this.dc = 0; } this.mode = mode; this.bw = bw; this.design(); }
  design(){
    const [lo, hi] = passband(this.mode, this.bw), fc = (lo + hi)/2, half = (hi - lo)/2, N = this.NT, M = N - 1, wc = half / this.fs;
    const h = new Float64Array(N); let s = 0;
    for (let n = 0; n < N; n++){
      const m = n - M/2, sinc = m === 0 ? 2*wc : Math.sin(2*Math.PI*wc*m)/(Math.PI*m);
      h[n] = sinc * (0.42 - 0.5*Math.cos(2*Math.PI*n/M) + 0.08*Math.cos(4*Math.PI*n/M)); s += h[n];
    }
    for (let n = 0; n < N; n++){ const m = n - M/2, ph = -2*Math.PI*fc*m/this.fs; this.hr[n] = h[n]/s*Math.cos(ph); this.hi[n] = h[n]/s*Math.sin(ph); }
    const tau = this.mode === 'cw' ? 0.25 : this.mode === 'am' ? 0.3 : 0.5;
    this.att = 1 - Math.exp(-1/(0.002*this.fs)); this.dec = Math.exp(-1/(tau*this.fs)); this.hangN = Math.round((this.mode === 'am' ? 0 : 0.3)*this.fs);
  }
  process(iq){
    const n = iq.length >> 1, N = this.NT, hr = this.hr, hi = this.hi, br = this.br, bi = this.bi, out = new Float32Array(n);
    let pos = this.pos, pw = 0, sp = this.shPh, cp = this.cwPh;
    const dsh = -2*Math.PI*this.shift/this.fs, dcw = 2*Math.PI*S.pitch/this.fs, mode = this.mode;
    const agc = S.agc, mg = Math.pow(10, S.mgain/20), target = 0.25;
    for (let i = 0; i < n; i++){
      let xr = iq[2*i], xi = iq[2*i + 1];
      if (dsh !== 0){ const c = Math.cos(sp), s = Math.sin(sp), t = xr*c - xi*s; xi = xr*s + xi*c; xr = t; sp += dsh; }
      br[pos] = xr; br[pos + N] = xr; bi[pos] = xi; bi[pos + N] = xi;
      if (++pos === N) pos = 0;
      let yr = 0, yi = 0;
      for (let k = 0, j = pos; k < N; k++, j++){ const a = br[j], b = bi[j], c = hr[k], d = hi[k]; yr += a*c - b*d; yi += a*d + b*c; }
      pw += yr*yr + yi*yi;
      let a;
      if (mode === 'am'){
        const v = Math.sqrt(yr*yr + yi*yi); this.dc += (v - this.dc)*0.0008;
        a = agc ? (v - this.dc) / Math.max(this.dc, 1e-7) * 0.45 : (v - this.dc)*mg;
      } else if (mode === 'nfm'){
        const re = yr*this.pI + yi*this.pQ, im = yi*this.pI - yr*this.pQ; this.pI = yr; this.pQ = yi;
        this.lp += (Math.atan2(im, re) - this.lp)*0.6; a = this.lp*0.5;
      } else {
        if (mode === 'cw'){ a = yr*Math.cos(cp) - yi*Math.sin(cp); cp += dcw; } else a = yr;
        const av = Math.abs(a);
        if (av > this.env){ this.env += (av - this.env)*this.att; this.hang = this.hangN; }
        else if (this.hang > 0) this.hang--; else this.env *= this.dec;
        a *= agc ? Math.min(target / Math.max(this.env, 1e-7), 3e5) : mg;
      }
      out[i] = a;
    }
    this.pos = pos; this.shPh = sp % (2*Math.PI); this.cwPh = cp % (2*Math.PI);
    this.power = 10*Math.log10(pw / Math.max(1, n) + 1e-20);
    if (S.sql > -160){ const th = S.sql + (this.sqlOpen ? -2 : 2); this.sqlOpen = this.power > th; if (!this.sqlOpen) out.fill(0); }
    else this.sqlOpen = true;
    return out;
  }
}

const MORSE = {A:'.-',B:'-...',C:'-.-.',D:'-..',E:'.',F:'..-.',G:'--.',H:'....',I:'..',J:'.---',K:'-.-',L:'.-..',M:'--',N:'-.',O:'---',P:'.--.',Q:'--.-',R:'.-.',S:'...',T:'-',U:'..-',V:'...-',W:'.--',X:'-..-',Y:'-.--',Z:'--..',0:'-----',1:'.----',2:'..---',3:'...--',4:'....-',5:'.....',6:'-....',7:'--...',8:'---..',9:'----.','/':'-..-.'};
function morseTiming(text, wpm){
  const dot = 1.2 / wpm, on = []; let t = 0;
  for (const w of text.toUpperCase().split(/\s+/)){ for (const ch of w){ for (const s of (MORSE[ch] || '')){ const d = s === '.' ? dot : 3*dot; on.push([t, t + d]); t += d + dot; } t += 2*dot; } t += 4*dot; }
  return {on, T: t + 10*dot};
}
const VARICODE = [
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
  "11011111", "1011101", "111010101", "1010110111", "110111011", "1010110101", "1011010111", "1110110101"
];
const VARI_DEC = new Map(VARICODE.map((c, i) => [c, i]));
// ITA2 (Baudot) com figuras no padrão TTY usado no RTTY amador; 27 = FIGS, 31 = LTRS
const ITA2_LTRS = "\x00E\nA SIU\rDRJNFCKTZLWHYPQOBG\x00MXV\x00", ITA2_FIGS = "\x003\n- '87\r$4',!:(5\")2#6019?&\x00./;\x00";
const MORSE_DEC = (() => {
  const m = {}; for (const k in MORSE) m[MORSE[k]] = k;
  Object.assign(m, {'.-.-.-':'.', '--..--':',', '..--..':'?', '-...-':'=', '.-.-.':'+', '-....-':'-', '...-.-':'<SK>', '.-...':'<AS>',
    '-.--.':'(', '-.--.-':')', '.----.':"'", '---...':':', '-.-.-.':';', '.--.-.':'@', '........':'<ERR>'});
  return m;
})();
function psk31Bits(text){ let b = '0'.repeat(40); for (const ch of text){ const c = ch.charCodeAt(0); b += VARICODE[c < 128 ? c : 63] + '00'; } return b + '0'.repeat(40); }
function ita2Codes(text){
  const out = [31, 31]; let figs = false;
  for (const ch of text.toUpperCase()){
    if (ch === ' '){ out.push(4); figs = false; continue; }
    let i = ITA2_LTRS.indexOf(ch);
    if (i > 0 && i !== 27 && i !== 31){ if (figs){ out.push(31); figs = false; } out.push(i); continue; }
    i = ITA2_FIGS.indexOf(ch);
    if (i > 0 && i !== 27 && i !== 31){ if (!figs){ out.push(27); figs = true; } out.push(i); }
  }
  return out.concat([8, 2, 31, 31]);
}

class CwDec {
  constructor(fs, emit){ this.fs = fs; this.emit = emit; this.blk = Math.round(fs*0.004); this.dt = this.blk/fs*1000; this.reset(); }
  reset(){ this.ph = 0; this.ar = 0; this.ai = 0; this.k = 0; this.sig = 1e-6; this.noise = 1e-6; this.on = false; this.tm = 0; this.code = ''; this.dot = 60; this.dash = 180; this.word = true; this.level = 0; }
  process(a, f0){
    const w = 2*Math.PI*f0/this.fs; let ph = this.ph, ar = this.ar, ai = this.ai, k = this.k;
    for (let i = 0; i < a.length; i++){
      ar += a[i]*Math.cos(ph); ai -= a[i]*Math.sin(ph); ph += w;
      if (++k === this.blk){ this.step(Math.sqrt(ar*ar + ai*ai)/this.blk); ar = 0; ai = 0; k = 0; }
    }
    this.ph = ph % (2*Math.PI); this.ar = ar; this.ai = ai; this.k = k;
  }
  step(m){
    if (m > this.sig) this.sig += (m - this.sig)*0.25; else this.sig += (m - this.sig)*0.004;
    if (m < this.noise) this.noise += (m - this.noise)*0.25; else this.noise += (m - this.noise)*0.0015;
    const span = this.sig - this.noise, ok = this.sig > this.noise*2.5, th = this.noise + span*(this.on ? 0.4 : 0.6), on = ok && m > th;
    this.level = span > 0 ? clamp((m - this.noise)/span, 0, 1) : 0;
    if (on === this.on){ this.tm += this.dt; if (!on) this.idle(); return; }
    if (this.on) this.mark(this.tm);
    this.on = on; this.tm = this.dt;
  }
  mark(d){
    if (d < 12) return;
    if (d < (this.dot + this.dash)/2){ this.code += '.'; this.dot = this.dot*0.8 + d*0.2; }
    else { this.code += '-'; this.dash = this.dash*0.8 + d*0.2; }
    if (this.dash < this.dot*2.2) this.dash = this.dot*2.2;
    if (this.dash > this.dot*4.5) this.dot = this.dash/4.5;
    this.dot = clamp(this.dot, 15, 300); this.word = false;
    if (this.code.length > 8) this.code = '';
  }
  idle(){
    if (this.code && this.tm >= this.dot*2.2){ this.emit(MORSE_DEC[this.code] || '*'); this.code = ''; }
    if (!this.code && !this.word && this.tm >= this.dot*5.5){ this.emit(' '); this.word = true; }
  }
  wpm(){ return 1200/this.dot; }
}

class RttyDec {
  constructor(fs, emit){ this.fs = fs; this.emit = emit; this.reset(); }
  reset(){ this.pm = 0; this.ps = 0; this.f = new Float64Array(8); this.st = 0; this.cnt = 0; this.acc = new Float64Array(8); this.done = new Uint8Array(8); this.bits = 0; this.prev = 1; this.figs = false; this.qd = 0; this.live = false; }
  process(a, f0, shift, baud, sgn){
    const fs = this.fs, wm = 2*Math.PI*(f0 + sgn*shift/2)/fs, ws = 2*Math.PI*(f0 - sgn*shift/2)/fs, al = 1 - Math.exp(-2*Math.PI*baud*1.2/fs), bit = fs/baud, f = this.f;
    let pm = this.pm, ps = this.ps;
    for (let i = 0; i < a.length; i++){
      const x = a[i];
      f[0] += (x*Math.cos(pm) - f[0])*al; f[1] += (-x*Math.sin(pm) - f[1])*al; f[2] += (f[0] - f[2])*al; f[3] += (f[1] - f[3])*al;
      f[4] += (x*Math.cos(ps) - f[4])*al; f[5] += (-x*Math.sin(ps) - f[5])*al; f[6] += (f[4] - f[6])*al; f[7] += (f[5] - f[7])*al;
      pm += wm; ps += ws;
      const M = f[2]*f[2] + f[3]*f[3], Sp = f[6]*f[6] + f[7]*f[7], tot = M + Sp, d = (M - Sp)/(tot + 1e-20);
      // FSK limpo deixa |d| perto de 1; ruido fica em torno de 0,5
      this.qd += (Math.abs(d) - this.qd)*0.0015; this.live = this.qd > 0.72;
      this.uart(d, bit);
    }
    this.pm = pm % (2*Math.PI); this.ps = ps % (2*Math.PI);
  }
  uart(d, bit){
    if (this.st === 0){
      if (this.prev > 0 && d < -0.2 && this.live){ this.st = 1; this.cnt = 0; this.bits = 0; this.acc.fill(0); this.done.fill(0); }
      if (d > 0.2) this.prev = 1; else if (d < -0.2) this.prev = -1;
      return;
    }
    const pos = ++this.cnt/bit, k = Math.floor(pos), fr = pos - k;
    if (k > 6){ this.st = 0; return; }
    if (fr >= 0.25 && fr < 0.75) this.acc[k] += d;
    else if (fr >= 0.75 && !this.done[k]){
      this.done[k] = 1; const v = this.acc[k] > 0 ? 1 : 0;
      if (k === 0 && v){ this.st = 0; return; }
      if (k >= 1 && k <= 5 && v) this.bits |= 1 << (k - 1);
      if (k === 6){ this.st = 0; this.prev = 1; if (v) this.char(this.bits); }
    }
  }
  char(code){
    if (code === 31){ this.figs = false; return; }
    if (code === 27){ this.figs = true; return; }
    const ch = (this.figs ? ITA2_FIGS : ITA2_LTRS)[code];
    if (code === 4) this.figs = false;
    if (ch === '\r' || ch === '\x00') return;
    this.emit(ch);
  }
}

class PskDec {
  constructor(fs, emit){
    this.fs = fs; this.emit = emit; this.dec = 16; this.N = Math.round(fs/this.dec/31.25);
    this.h = new Float64Array(this.N); for (let j = 0; j < this.N; j++) this.h[j] = 0.5 - 0.5*Math.cos(2*Math.PI*(j + 0.5)/this.N);
    this.reset();
  }
  reset(){ this.ph = 0; this.ar = 0; this.ai = 0; this.k = 0; this.n = 0; this.pos = 0; this.rr = new Float64Array(this.N); this.ri = new Float64Array(this.N); this.E = new Float64Array(this.N); this.best = 0; this.pr = 0; this.pi = 0; this.bits = ''; this.q = 0; this.df = 0; }
  process(a, f0){
    let ph = this.ph, ar = this.ar, ai = this.ai, k = this.k; const w = 2*Math.PI*(f0 + this.df)/this.fs;
    for (let i = 0; i < a.length; i++){
      ar += a[i]*Math.cos(ph); ai -= a[i]*Math.sin(ph); ph += w;
      if (++k === this.dec){ this.sample(ar/this.dec, ai/this.dec); ar = 0; ai = 0; k = 0; }
    }
    this.ph = ph % (2*Math.PI); this.ar = ar; this.ai = ai; this.k = k;
  }
  sample(zr, zi){
    const N = this.N; this.rr[this.pos] = zr; this.ri[this.pos] = zi; this.pos = (this.pos + 1) % N;
    let yr = 0, yi = 0; for (let j = 0; j < N; j++){ const ix = (this.pos + j) % N; yr += this.rr[ix]*this.h[j]; yi += this.ri[ix]*this.h[j]; }
    const p = this.n % N; this.E[p] = this.E[p]*0.97 + (yr*yr + yi*yi)*0.03; this.n++;
    if (p === this.best){
      this.symbol(yr, yi);
      const up = (this.best + 1) % N, dn = (this.best + N - 1) % N;
      if (this.E[up] > this.E[this.best]*1.02 && this.E[up] >= this.E[dn]) this.best = up;
      else if (this.E[dn] > this.E[this.best]*1.02) this.best = dn;
    }
  }
  symbol(yr, yi){
    const re = yr*this.pr + yi*this.pi, im = yi*this.pr - yr*this.pi;
    if (re !== 0 || im !== 0){
      const ang = Math.atan2(im, re); let e = ang; if (e > Math.PI/2) e -= Math.PI; else if (e < -Math.PI/2) e += Math.PI;
      this.q = this.q*0.92 + 0.08*Math.cos(2*ang);
      if (DEC.afc && this.q > 0.2) this.df = clamp(this.df + clamp(e/(2*Math.PI*0.032), -20, 20)*0.08, -80, 80);
      if (this.q > 0.45) this.pushBit(re > 0 ? 1 : 0);
    }
    this.pr = yr; this.pi = yi;
  }
  pushBit(b){
    this.bits += b;
    if (this.bits.endsWith('00')){ const c = this.bits.slice(0, -2); this.bits = ''; if (c){ const ch = VARI_DEC.get(c); if (ch != null && ch !== 13 && ch !== 0) this.emit(String.fromCharCode(ch)); } }
    if (this.bits.length > 14) this.bits = '';
  }
}

module.exports={S,DEC,Demod,CwDec,RttyDec,PskDec,morseTiming,psk31Bits,ita2Codes};
