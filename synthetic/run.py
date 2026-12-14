#!/usr/bin/env python3
"""Rebuild and compare OFF/ON using frozen BOLT, input, and profile."""
import hashlib, json, os, random, statistics, subprocess, tempfile, time
from pathlib import Path

ROOT=Path(__file__).resolve().parent
container=(ROOT/'bin/llvm-bolt').is_file()
base=ROOT if container else ROOT.parent
if 'OUT_DIR' in os.environ or container:
    OUT=Path(os.environ.get('OUT_DIR','/results')).resolve()
else:
    OUT=Path(tempfile.mkdtemp(prefix='run-',dir=ROOT/'results'))
CPU=int(os.environ.get('CPU','2')); ROUNDS=int(os.environ.get('ROUNDS','20'))
N=int(os.environ.get('REPETITIONS','1000000000'))
if ROUNDS<4 or ROUNDS%2 or not 1<=N<=1000000000: raise SystemExit('ROUNDS must be even >=4; REPETITIONS in [1,1000000000]')
OUT.mkdir(parents=True,exist_ok=True)
if CPU not in os.sched_getaffinity(0): raise SystemExit(f'CPU {CPU} is outside this container cpuset {sorted(os.sched_getaffinity(0))}')
BOLT=base/'bin/llvm-bolt'; INPUT=ROOT/'workload/input'; PROFILE=ROOT/'workload/train.fdata'
def run(cmd,log=None):
    p=subprocess.run(list(map(str,cmd)),capture_output=True,timeout=300)
    if log: (OUT/log).write_bytes(p.stdout+p.stderr)
    if p.returncode: raise RuntimeError(f'{cmd}: exit {p.returncode}: {p.stderr.decode(errors="replace")}')
    return p.stdout,p.stderr

for v in ('off','on'):
    flag='true' if v=='on' else 'false'
    stdout,stderr=run([BOLT,INPUT,'--relocs','--no-threads','--data='+str(PROFILE),
      '--indirect-call-promotion=none','--funcs=kernel','--eliminate-redundant-zext='+flag,
      '-o',OUT/v],v+'.bolt.log')
    if v=='on' and b'redundant-zext: removed 8 proven' not in stdout+stderr:
        raise RuntimeError('ON did not report the expected eight removals')

# Validate reference equality at smoke and measured counts before timing.
reference={}
for n in sorted(set((1,3,1000,N))): reference[n]=run([INPUT,n])[0]
for v in ('off','on'):
    for n,expected in reference.items():
        actual=run([OUT/v,n])[0]
        if actual!=expected: raise RuntimeError(f'output mismatch: {v} repetitions={n}')

os.sched_setaffinity(0,{CPU})
def timed(v):
    start=time.perf_counter(); value=run([OUT/v,N])[0]
    if value!=reference[N]: raise RuntimeError('timed output changed')
    return time.perf_counter()-start
for v in ('off','on'):
    for _ in range(2): timed(v)
orders=[['off','on'],['on','off']]*(ROUNDS//2)
random.Random(20261211).shuffle(orders); rows=[]
for i,order in enumerate(orders,1):
    row={'round':i,'order':order}
    for v in order: row[v]=timed(v)
    row['off_over_on']=row['off']/row['on']; rows.append(row)
    print(json.dumps(row),flush=True)
manifest={'baseline':'93c2450c8d49f4f76b6851dbe1b48154b2706392',
 'bolt_sha256':hashlib.sha256(BOLT.read_bytes()).hexdigest(),
 'input_sha256':hashlib.sha256(INPUT.read_bytes()).hexdigest(),
 'profile_sha256':hashlib.sha256(PROFILE.read_bytes()).hexdigest(),
 'output_sha256':{v:hashlib.sha256((OUT/v).read_bytes()).hexdigest() for v in ('off','on')},
 'mode':'container' if container else 'native','cpu':CPU,'rounds':rows,'repetitions':N,
 'median_off_over_on':statistics.median(r['off_over_on'] for r in rows),
 'wins':sum(r['off_over_on']>1 for r in rows),
 'scope':'synthetic high-density assembly workload; shared host CPU/kernel'}
(OUT/'summary.json').write_text(json.dumps(manifest,indent=2)+'\n')
print('SUMMARY_FILE='+str(OUT/'summary.json'))
print('MEDIAN_OFF_OVER_ON='+str(manifest['median_off_over_on']))
