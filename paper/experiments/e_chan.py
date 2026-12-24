import numpy as np, struct, time, json, copy, math
from scipy.signal import fftconvolve, upfirdn, lfilter
import ifsc_server as S
cfg=copy.deepcopy(S.DEFAULT_CONFIG); cfg["sdr"]["dc_block"]=False
def dec(p):
    t=p[0]
    if t==2:
        _,fmt,n,seq,f,sc,_z=struct.unpack("<BBHIdfI",p[:24]); a=np.frombuffer(p[24:],np.int8 if fmt else np.int16)*sc
        return a[0::2]+1j*a[1::2]
    _,_,n,seq,f,sc,pw=struct.unpack("<BBHIdff",p[:24]); return np.frombuffer(p[24:],np.int16)*sc
def run(x,f,wide=False,fmt="int16"):
    c=copy.deepcopy(cfg); c["dsp"]["iq_format"]=fmt
    e=S.Engine(c,lambda p:None); e.set_center(0.0); e.skip=0
    o=[]; e.tune("a",f,lambda p:o.append(dec(p)),wide)
    for i in range(0,len(x),65536): e.feed(x[i:i+65536])
    return np.concatenate(o),e
out={}
fs=2048000; rng=np.random.default_rng(1)
# (1) measured response: single tones (non-bin-centred tuning)
f0=312345.7; n=fs*1//2; t=np.arange(n)/fs
off=np.concatenate([np.arange(0,6000,500),np.arange(6000,8400,100),np.arange(8500,16001,500),[24000,32000,64000,128000]])
g=[]
for d in off:
    y,_=run(np.exp(2j*np.pi*(f0+d)*t).astype(np.complex64),f0); y=y[len(y)//3:]
    g.append(10*np.log10(np.mean(abs(y)**2)+1e-30))
out["resp"]=[off.tolist(),g]
# (2) equivalence with double-precision direct DDC
n=fs; x=(rng.normal(size=n)+1j*rng.normal(size=n))*0.05
for k in range(12): x=x+0.1*np.exp(2j*np.pi*rng.uniform(-1e6,1e6)*np.arange(n)/fs)
x=x+0.02*np.exp(2j*np.pi*(f0+1500)*np.arange(n)/fs)
x32=x.astype(np.complex64)
h=S.kaiser_lowpass(8193,0.45*16000/fs,7.0)
bb=fftconvolve(x.astype(complex)*np.exp(-2j*np.pi*f0*np.arange(n)/fs),h)[:n]
for fmt in("int16","int8"):
    y,e=run(x32,f0,fmt=fmt)
    best=None
    for o in range(-0,128*3):   # find sample alignment
        r=bb[o::128][:2000]; q=y[:len(r)]
        c=np.vdot(r[300:],q[300:])/np.vdot(r[300:],r[300:]); er=np.mean(abs(q[300:]-c*r[300:])**2)/np.mean(abs(c*r[300:])**2)
        if best is None or er<best[0]: best=(er,o,abs(c))
    r=bb[best[1]::128]; m=min(len(r),len(y)); r=r[300:m]; q=y[300:m]; c=np.vdot(r,q)/np.vdot(r,r)
    out["eq_"+fmt]=[10*np.log10(np.mean(abs(q-c*r)**2)/np.mean(abs(c*r)**2)),abs(c),best[1]]
# (3) spurious: strongest non-tone component
y,_=run((0.5*np.exp(2j*np.pi*(f0+1000)*np.arange(4*fs)/fs)).astype(np.complex64),f0)
y=y[4000:4000+32768]; w=S.blackman_harris(len(y)); Y=20*np.log10(abs(np.fft.fft(y*w))/w.sum()+1e-20); F=np.fft.fftfreq(len(y),1/16000); k=Y.argmax()
m=abs(F-F[k])>5; out["spur"]=[F[k],Y[k],Y[m].max()-Y[k]]
# (4) WFM audio: 1 kHz, 75 kHz deviation, 40 dB C/N ; + 8-bit; + stereo pilot
def fm(sig): return np.exp(2j*np.pi*75000*np.cumsum(sig)/fs)
T=np.arange(3*fs)/fs; de=lambda f:1/np.sqrt(1+(2*np.pi*f*75e-6)**2)
def sinad(a,f=1000):
    a=a[len(a)//4:]; tt=np.arange(len(a))/32000; B=np.c_[np.cos(2*np.pi*f*tt),np.sin(2*np.pi*f*tt),np.ones(len(a))]; c,*_=np.linalg.lstsq(B,a,rcond=None); r=a-B@c
    return 10*np.log10((c[0]**2+c[1]**2)/2/np.mean(r**2)),float(np.hypot(c[0],c[1]))
out["wfm"]={}
for cn in (None,40,30,20,15,12,10,8,6):
    s=fm(np.sin(2*np.pi*1000*T))*0.3
    if cn is not None:
        p=0.09/10**(cn/10)*fs/200000; s=s+np.sqrt(p/2)*(rng.normal(size=len(T))+1j*rng.normal(size=len(T)))
    a,_=run(s.astype(np.complex64),200000.0*0,True); out["wfm"][str(cn)]=sinad(a)
s=fm(0.45*2*np.sin(2*np.pi*1000*T)*0.5+0.1*np.sin(2*np.pi*19000*T)+0.45*np.sin(2*np.pi*1000*T)*np.sin(2*np.pi*38000*T))*0.3
a,_=run(s.astype(np.complex64),0.0,True); out["wfm_st"]=sinad(a)
fr=[100,1000,5000,10000,14000,15000]; rr=[]
for f in fr:
    a,_=run((fm(0.5*np.sin(2*np.pi*f*T))*0.3).astype(np.complex64),0.0,True); rr.append(20*np.log10(sinad(a,f)[1]/0.5)-20*np.log10(de(f)))
out["wfm_fr"]=[fr,rr]
# (5) load vs listeners
x=((rng.normal(size=fs)+1j*rng.normal(size=fs))*.1).astype(np.complex64); L={}
for N in (1,2,4,8,12,16,20):
    r=[]
    for rep in range(7):
        e=S.Engine(cfg,lambda p:None); e.set_center(0.); e.skip=0
        for i in range(N): e.tune(str(i),-9e5+i*9.1e4+3.3,lambda p:None,False)
        t0=time.perf_counter()
        for i in range(0,fs//e.hop*e.hop,e.hop): e.feed(x[i:i+e.hop])
        r.append((time.perf_counter()-t0)/(fs//e.hop*e.hop/fs))
    L[N]=float(np.median(r))
out["shared"]=L
# direct per-listener DDC: complex mixer + polyphase FIR (same 8193-tap prototype)
h32=h.astype(np.float32); r=[]
for rep in range(5):
    t0=time.perf_counter(); lo=np.exp(-2j*np.pi*0.1523*np.arange(fs,dtype=np.float32)).astype(np.complex64); z=upfirdn(h32,x*lo,1,128); r.append(time.perf_counter()-t0)
out["direct1"]=float(np.median(r))
# overlap-save, not shared
r=[]
for rep in range(7):
    t0=time.perf_counter()
    for i in range(35): S.fft(np.zeros(65536,np.complex64)+x[i*57344 if (i*57344+65536)<=fs else 0:][:65536])
    r.append((time.perf_counter()-t0)/(35*57344/fs))
out["fft1"]=float(np.median(r))
json.dump(out,open("chan.json","w"),default=float); print(json.dumps({k:v for k,v in out.items() if k!="resp"},default=float,indent=0)); print([(int(a),round(b,1)) for a,b in zip(*out["resp"])])
