const C=require('./client.js');const FS=16000;let sd=+process.argv[3]||7;
function rnd(){sd|=0;sd=sd+0x6D2B79F5|0;let t=Math.imul(sd^sd>>>15,1|sd);t=t+Math.imul(t^t>>>7,61|t)^t;return((t^t>>>14)>>>0)/4294967296}
function gs(){return Math.sqrt(-2*Math.log(1-rnd()))}
function lev(a,b){let p=[...Array(b.length+1).keys()];for(let i=1;i<=a.length;i++){const q=[i];for(let j=1;j<=b.length;j++)q[j]=Math.min(p[j]+1,q[j-1]+1,p[j-1]+(a[i-1]!==b[j-1]));p=q}return p[b.length]}
const TXT="CQ DE PU4MAY THE QUICK BROWN FOX JUMPS OVER 13 LAZY DOGS";
function env(mode){ // returns function s(n) complex baseband amplitude, freq in audio domain
 const lead=1.0;
 if(mode==='cw'){const m=C.morseTiming(TXT,18);const N=Math.ceil((lead+m.T+0.5)*FS),a=new Float32Array(N);for(const[x,y]of m.on)for(let i=Math.floor((lead+x)*FS);i<(lead+y)*FS;i++){const t=i/FS-lead;a[i]=Math.max(0,Math.min(1,(t-x)/.005,(y-t)/.005))}return{N,a}}
 if(mode==='psk'){const b=C.psk31Bits(TXT),sp=512,N=Math.ceil((lead+.5)*FS)+b.length*sp,a=new Float32Array(N);let sg=1,o=lead*FS;for(const c of b){for(let i=0;i<sp;i++)a[o+i]=c==='1'?sg:sg*Math.cos(Math.PI*i/sp);if(c==='0')sg=-sg;o+=sp}return{N,a}}
 const seg=[];let t=lead;for(const c of C.ita2Codes(TXT)){const f=[0];for(let i=0;i<5;i++)f.push(c>>i&1);f.push(1);f.forEach((v,j)=>{seg.push([t,v]);t+=(j===6?1.5:1)/45.45})}
 const N=Math.ceil((t+.5)*FS),a=new Float32Array(N).fill(1),fr=new Float32Array(N).fill(1);let k=0;for(let i=0;i<N;i++){while(k+1<seg.length&&seg[k+1][0]<=i/FS)k++;fr[i]=(i/FS<seg[0][0]||i/FS>=t)?1:seg[k][1]}return{N,a,fr}}
function trial(mode,snr,E){const dm=new C.Demod(FS);const f0=mode==='cw'?700:1000;dm.set(mode==='cw'?'cw':'usb',mode==='cw'?500:2700);
 let out='';const em=c=>out+=c;const D=mode==='cw'?new C.CwDec(FS,em):mode==='psk'?new C.PskDec(FS,em):new C.RttyDec(FS,em);
 const A=0.01,Pn=A*A/Math.pow(10,snr/10)*FS/2500,sg=Math.sqrt(Pn/2);let ph=rnd()*6.28;const fo=mode==='cw'?0:1000+(mode==='psk'?(rnd()*6-3):0);
 for(let o=0;o<E.N;o+=1024){const n=Math.min(1024,E.N-o),iq=new Float32Array(2*n);for(let i=0;i<n;i++){const f=fo+(E.fr?(E.fr[o+i]?85:-85):0);ph+=2*Math.PI*f/FS;const g=gs()*sg,u=rnd()*2*Math.PI;iq[2*i]=A*E.a[o+i]*Math.cos(ph)+g*Math.cos(u);iq[2*i+1]=A*E.a[o+i]*Math.sin(ph)+g*Math.sin(u)}ph%=2*Math.PI;
  const a=dm.process(iq);if(mode==='rtty')D.process(a,f0,170,45.45,1);else D.process(a,f0)}
 return out.replace(/\s+/g,' ').trim()}
const mode=process.argv[2],E=env(mode),R=[],G={cw:[-10,-8,-6,-4,-2,0,2,4,6,8,10],psk:[-14,-13,-12,-11,-10,-9,-8,-7,-6,-4,-2,0],rtty:[-10,-9,-8,-7,-6,-5,-4,-3,-2,0,2]}[mode];
for(const s of [...G,40]){let e=0,l=[],ok=0,ex;const T=s===40?5:40;for(let i=0;i<T;i++){const o=trial(mode,s,E),d=lev(TXT,o);e+=d;l.push(d/TXT.length);if(!d)ok++;ex=o}R.push([s,e/T/TXT.length,ok/T,l,ex]);console.error(mode,s,(e/T/TXT.length).toFixed(4),ok/T,ex)}
require('fs').writeFileSync('dec_'+mode+'.json',JSON.stringify({dur:E.N/FS,R}));
