"""Approved synthetic direct-model test; loopback only. No production data."""
import argparse, concurrent.futures, getpass, json, math, time, urllib.request
p=argparse.ArgumentParser(); p.add_argument('--model',required=True); p.add_argument('--concurrency',type=int,choices=[1,2,3,4],default=1); p.add_argument('--requests',type=int,default=10); a=p.parse_args()
if not 1<=a.requests<=20: p.error('requests must be 1..20')
key=getpass.getpass('Approved test API key (blank if no auth): ')
body=json.dumps({'model':a.model,'messages':[{'role':'user','content':'합성 서버 상태 점검 방법 한 문장'}],'max_tokens':64,'temperature':0,'stream':False}).encode()
def call(_):
    t=time.perf_counter(); h={'Content-Type':'application/json'}
    if key: h['Authorization']='Bearer '+key
    try:
        with urllib.request.urlopen(urllib.request.Request('http://127.0.0.1:18000/v1/chat/completions',data=body,headers=h),timeout=60) as r:
            d=json.load(r); ok=bool(d.get('choices'))
    except Exception as e: return (False,time.perf_counter()-t,type(e).__name__)
    return (ok,time.perf_counter()-t,'ok' if ok else 'no choices')
# one warmup (not counted); fail fast
warm=call(0)
if not warm[0]: raise SystemExit('warmup failed: '+warm[2])
with concurrent.futures.ThreadPoolExecutor(max_workers=a.concurrency) as pool:
    results=list(pool.map(call,range(a.requests)))
lat=sorted(r[1] for r in results if r[0]); failures=len(results)-len(lat)
def pct(q): return round(lat[max(0,math.ceil(q*len(lat))-1)],3) if lat else None
print(json.dumps({'concurrency':a.concurrency,'requests':a.requests,'failures':failures,'p50_s':pct(.5),'p95_s':pct(.95),'errors':[r[2] for r in results if not r[0]]},ensure_ascii=False))
