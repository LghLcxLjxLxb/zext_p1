#!/usr/bin/env python3
"""Interleave PMU runs and assert the same-layout control is byte-exact."""
import argparse, hashlib, itertools, json, os, random, re, subprocess, tempfile
from pathlib import Path

p=argparse.ArgumentParser();p.add_argument('--layout-dir',type=Path,required=True);p.add_argument('--off',type=Path,required=True);p.add_argument('--on',type=Path,required=True);p.add_argument('--cpu',type=int,default=2);p.add_argument('--repetitions',type=int,default=1_000_000_000);p.add_argument('--repeats-per-order',type=int,default=4);a=p.parse_args()
if a.cpu not in os.sched_getaffinity(0):p.error('CPU is not available')
d=a.layout_dir.resolve();arms={'off':a.off.resolve(),'pad':d/'pad','on':a.on.resolve()}
out=Path(tempfile.mkdtemp(prefix='pmu-interleaved-',dir=d));print('ARTIFACT_DIR='+str(out),flush=True)
off_bytes=arms['off'].read_bytes();pad_bytes=arms['pad'].read_bytes();delta=[i for i,(x,y) in enumerate(zip(off_bytes,pad_bytes)) if x!=y]
assert len(off_bytes)==len(pad_bytes) and len(delta)==20, f'unexpected OFF/PAD byte delta: {len(delta)}'
for v,path in arms.items():
    x=subprocess.run([path,str(a.repetitions)],capture_output=True,check=True,timeout=180)
    (out/(v+'.stdout')).write_bytes(x.stdout)
assert len({(out/(v+'.stdout')).read_bytes() for v in arms})==1

# All six orders are used, so every arm appears equally often in each slot.
orders=list(itertools.permutations(('off','pad','on')))*a.repeats_per_order;random.Random(20261212).shuffle(orders);rows=[]
for i,order in enumerate(orders,1):
    row={'block':i,'order':list(order)}
    for arm in order:
        log=out/f'block-{i}-{arm}.perf'
        cmd=['perf','stat','-x,','--no-big-num','-e','cycles,instructions,branches,branch-misses','-o',str(log),'--','taskset','-c',str(a.cpu),str(arms[arm]),str(a.repetitions)]
        x=subprocess.run(cmd,capture_output=True,timeout=180)
        (out/f'block-{i}-{arm}.stdout').write_bytes(x.stdout)
        (out/f'block-{i}-{arm}.stderr').write_bytes(x.stderr)
        if x.returncode:raise RuntimeError(f'perf failed block {i} arm {arm}: {x.stderr.decode(errors="replace")}')
        assert x.stdout==(out/(arm+'.stdout')).read_bytes()
        text=log.read_text();measures={}
        for line in text.splitlines():
            fields=line.split(',')
            if len(fields)>2 and fields[0].strip().isdigit() and fields[2].strip() in ('cycles','instructions','branches','branch-misses'):
                measures[fields[2].strip()]=int(fields[0].strip())
        if set(measures)!={'cycles','instructions','branches','branch-misses'}:
            raise RuntimeError('counter parse/incomplete: '+text)
        row[arm]=measures
    rows.append(row);print(json.dumps(row),flush=True)

result={'cpu':a.cpu,'repetitions':a.repetitions,'repeats_per_order':a.repeats_per_order,'orders':[list(x) for x in orders],'blocks':rows,'median_by_arm':{arm:{ev:sorted(r[arm][ev] for r in rows)[len(rows)//2] for ev in ('cycles','instructions','branches','branch-misses')} for arm in arms},'paired_cycle_ratios':{'off_over_pad':sorted(r['off']['cycles']/r['pad']['cycles'] for r in rows)[len(rows)//2],'pad_over_on':sorted(r['pad']['cycles']/r['on']['cycles'] for r in rows)[len(rows)//2],'off_over_on':sorted(r['off']['cycles']/r['on']['cycles'] for r in rows)[len(rows)//2]},'sha256':{arm:hashlib.sha256(path.read_bytes()).hexdigest() for arm,path in arms.items()},'same_layout_validation':{'off_pad_file_size_equal':len(off_bytes)==len(pad_bytes),'changed_byte_count':len(delta),'changed_file_offsets':[hex(x) for x in delta],'all_program_outputs_equal':True},'limitations':'Counters are whole-process, not kernel-only. OFF/PAD fixes PCs and instruction sizes; PAD/ON jointly changes instruction count and layout.'}
(out/'summary.json').write_text(json.dumps(result,indent=2)+'\n');print('SUMMARY_FILE='+str(out/'summary.json'))
