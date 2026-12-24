#!/usr/bin/env python3
"""Coleta dados brutos de uma estacao ifsc-sdr pelo protocolo WebSocket publico.
Uso: python3 capture_station.py [--url wss://.../ws] [--sec 8] [--out captura.npz] [--centers 89,91,...] [--iq 100.5,100.9]
ATENCAO: troca a banda da estacao para todos os ouvintes. O centro original e restaurado no fim.
Salva a cascata (uint8, com db_min e db_step), o IQ de 16 kHz e os instantes UTC."""
import argparse, asyncio, json, struct, time
import numpy as np, aiohttp
C=[89,91,93,95,97,99,101,103,105,107,119,121,123,125,127,129,131,133,135,137.5,145,147,156.8,433.92,436,439]
async def main(a):
    out={"utc_start":time.time()}; cur={"rows":[],"iq":[]}; hello=asyncio.get_running_loop().create_future()
    async with aiohttp.ClientSession() as s, s.ws_connect(a.url,max_msg_size=0) as ws:
        async def reader():
            async for m in ws:
                if m.type==aiohttp.WSMsgType.TEXT:
                    j=json.loads(m.data)
                    if j["t"]=="hello" and not hello.done(): hello.set_result(j)
                    elif j["t"]=="msg": print("estacao:",j["text"])
                elif m.type==aiohttp.WSMsgType.BINARY:
                    b=m.data
                    if b[0]==1: _,_,n,q,f,lo,st=struct.unpack("<BBHIdff",b[:24]); cur["rows"].append((time.time(),q,f,lo,st,np.frombuffer(b,np.uint8,n,24)))
                    elif b[0]==2: _,fm,n,q,f,sc,_=struct.unpack("<BBHIdfI",b[:24]); d=np.frombuffer(b,np.int8 if fm else np.int16,2*n,24)*np.float32(sc); cur["iq"].append((q,f,d[::2]+1j*d[1::2]))
        rt=asyncio.create_task(reader()); h=await asyncio.wait_for(hello,20)
        print("ouvintes:",h["listeners"],"centro:",h["center"]/1e6,"MHz")
        if h["listeners"]>1 and not a.force: rt.cancel(); raise SystemExit("ha outros ouvintes; use --force se quiser trocar a banda mesmo assim")
        try:
            for c in a.centers:
                f=c*1e6; await ws.send_json({"t":"center","f":f}); await asyncio.sleep(2.5); cur["rows"].clear(); await asyncio.sleep(a.sec)
                r=[x for x in cur["rows"] if abs(x[2]-f)<1]; k="wf_%g"%c
                if not r: print(c,"sem quadros"); continue
                out[k]=np.stack([x[5] for x in r]); out[k+"_t"]=np.array([x[0] for x in r]); out[k+"_seq"]=np.array([x[1] for x in r]); out[k+"_db"]=np.array(r[0][3:5])
                p=10*np.log10((10**((r[0][3]+out[k]*r[0][4])/10)).mean(0)); fl=np.percentile(p[24:2024],20); print("%8.3f MHz  quadros %3d  piso %.1f  pico %.1f  ocup. %.1f%%"%(c,len(r),fl,p[24:2024].max(),100*(p[24:2024]>fl+6).mean()))
            for c in a.iq:
                f=c*1e6; await ws.send_json({"t":"center","f":f+3e5}); await ws.send_json({"t":"tune","f":f,"m":"nfm"}); await asyncio.sleep(2.5); cur["iq"].clear(); await asyncio.sleep(a.sec)
                r=[x for x in cur["iq"] if abs(x[1]-f)<1]
                if r: out["iq_%g"%c]=np.concatenate([x[2] for x in r]).astype(np.complex64); print("IQ %g MHz: %d blocos, %d perdidos"%(c,len(r),r[-1][0]-r[0][0]+1-len(r)))
        finally:
            await ws.send_json({"t":"center","f":h["center"]}); await asyncio.sleep(1); rt.cancel()
    np.savez_compressed(a.out,**out); print("salvo:",a.out)
p=argparse.ArgumentParser(); fl=lambda s:[float(x) for x in s.split(",") if x]
p.add_argument("--url",default="wss://projetosdr.taildd9081.ts.net/ws"); p.add_argument("--sec",type=float,default=8); p.add_argument("--out",default="captura.npz"); p.add_argument("--centers",type=fl,default=C); p.add_argument("--iq",type=fl,default=[]); p.add_argument("--force",action="store_true")
asyncio.run(main(p.parse_args()))
