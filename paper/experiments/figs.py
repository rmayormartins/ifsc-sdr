import json,numpy as np,matplotlib as mpl; mpl.use("Agg"); import matplotlib.pyplot as plt
from station_data import *
mpl.rcParams.update({"font.family":"serif","font.serif":["STIXGeneral","DejaVu Serif"],"mathtext.fontset":"stix","font.size":8,"axes.spines.top":False,"axes.spines.right":False,"axes.linewidth":.6,"axes.grid":True,"grid.color":"#e4e4e0","grid.linewidth":.5,"axes.axisbelow":True,"legend.frameon":False,"pdf.fonttype":42,"xtick.major.width":.5,"ytick.major.width":.5,"lines.linewidth":1.4,"savefig.bbox":"tight","savefig.pad_inches":.02})
C=["#2a78d6","#eb6834","#1baf7a"]; O="../fig/"; W=3.45
d=json.load(open("chan.json"))
f,g=map(np.array,d["resp"]); m=f<=16000
fig,a=plt.subplots(figsize=(W,2.1)); a.plot(f[m]/1e3,g[m],color=C[0],marker="o",ms=2.5); a.axvline(8,color="#777",lw=.8,ls="--"); a.text(8.2,-20,"channel edge\n($f_c/2$ = 8 kHz)",color="#444"); a.set(xlabel="Tone offset from tuned frequency (kHz)",ylabel="Gain (dB)",ylim=(-140,8),xlim=(0,16)); fig.savefig(O+"resp.pdf")
fig,a=plt.subplots(figsize=(W,2.2))
n=[1,2,4,8]; v=[np.mean(LOAD[k]) for k in n]; p=np.polyfit(n,v,1); x=np.array([1,20])
a.plot(x,np.polyval(p,x),color=C[0],lw=1,ls=":",label="Linear fit to station data"); a.plot(n,v,"o",color=C[0],ms=4.5,label="IFSC station (live)")
N=[int(k) for k in d["shared"]]; V=list(d["shared"].values()); q=np.polyfit(N,V,1); a.plot(N,V,"s-",color=C[1],ms=3.5,label="Xeon virtual machine")
a.set(xlabel="Simultaneous narrowband listeners $U$",ylabel="DSP load $\\rho$ (CPU s / signal s)",ylim=(0,1),xlim=(0,20.5),xticks=[1,4,8,12,16,20]); a.legend(loc="upper left"); fig.savefig(O+"load.pdf")
print("station fit",p,"load20",np.polyval(p,20),"at rho=1",(1-p[1])/p[0],"vm fit",q, "wfm", np.mean(LOAD_WFM1),v)
F=np.array(FM); pk=[i for i in range(len(F)) if F[i,1]>-59.2+6 and all(F[i,1]>=F[j,1] for j in (i-1,i+1) if 0<=j<len(F))]
fig,a=plt.subplots(figsize=(7.1,1.95)); base=-65; a.bar(F[:,0],F[:,1]-base,bottom=base,width=.13,color="#b9b8b2"); a.bar(F[pk,0],F[pk,1]-base,bottom=base,width=.13,color=C[0]); nf=np.median(F[:,1]); 
a.axhline(-53.2,color="#777",lw=.8,ls="--"); a.text(108.3,-53.2,"detection\nthreshold",va="center",color="#444")
for i in [j for j in sorted(pk,key=lambda i:-F[i,1])[:7] if F[j,0]!=101.3]: a.text(F[i,0],F[i,1]+1,f"{F[i,0]:.1f}",ha="center",fontsize=7,color="#222")
a.set(xlabel="Channel centre frequency (MHz)",ylabel="Channel power (dBFS)",ylim=(base,-8),xlim=(87.9,108.1),xticks=range(88,109,2)); a.grid(axis="x",visible=False); fig.savefig(O+"fm.pdf")
print("peaks",len(pk),[tuple(F[i]) for i in pk],"noise",np.percentile(F[:,1],[10,20,25,50]))
fig,a=plt.subplots(figsize=(W,2.35))
for k,l,c,mk in (("psk","PSK31",C[0],"o"),("rtty","RTTY 45.45 Bd",C[1],"s"),("cw","CW 18 WPM",C[2],"^")):
    R=json.load(open(f"dec_{k}.json"))["R"]; s=np.array([r[0] for r in R if r[0]<40]); e=np.array([r[1] for r in R if r[0]<40]); ci=np.array([1.96*np.std(r[3],ddof=1)/np.sqrt(len(r[3])) for r in R if r[0]<40])
    ok=e>0; a.errorbar(s[ok],np.minimum(e[ok],1),yerr=np.array([np.minimum(ci[ok],e[ok]*.9),ci[ok]]),color=c,marker=mk,ms=3.5,lw=1.4,elinewidth=.7,label=l); print(k,[(int(x),round(y,4),round(z,4)) for x,y,z in zip(s,e,ci)],R[-1][:3])
a.axhline(.1,color="#777",lw=.8,ls="--"); a.set_yscale("log"); a.set(ylim=(8e-3,1.3),xlim=(-14.5,10.5),xlabel="SNR in 2.5 kHz (dB)",ylabel="Character error rate"); a.legend(loc="lower left"); fig.savefig(O+"cer.pdf")
fig,a=plt.subplots(figsize=(W,2.0)); fr=np.arange(65)*.25
for (k,s),c,mk in zip(WFM_PSD.items(),C,("-","--")):
    y=np.array(list(map(float,s.split()))); a.plot(fr[:64],(y-y.max())[:64],color=c,ls=mk,label=f"{k} MHz")
a.set(xlabel="Audio frequency (kHz)",ylabel="Relative PSD (dB)",xlim=(0,16),ylim=(-60,3)); a.legend(loc="lower left"); fig.savefig(O+"wfm.pdf")
c=np.array(CONS); dd=c[:,1]-c[:,2]; print("cons",dd.mean(),dd.min(),dd.max(),dd.std(ddof=1)); print({k:d[k] for k in("wfm","wfm_fr","fft1","direct1","spur")})
