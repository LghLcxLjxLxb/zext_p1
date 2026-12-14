#!/usr/bin/env python3
"""Create a same-layout NOP control from BOLT's OFF output and measure 3 arms."""
import argparse, hashlib, json, os, random, re, statistics, struct, subprocess, tempfile, time
from pathlib import Path

P = argparse.ArgumentParser()
P.add_argument('--off', type=Path, required=True)
P.add_argument('--on', type=Path, required=True)
P.add_argument('--cpu', type=int, default=2)
P.add_argument('--rounds', type=int, default=24)
P.add_argument('--repetitions', type=int, default=1_000_000_000)
A = P.parse_args()
if A.cpu not in os.sched_getaffinity(0) or A.rounds < 6 or A.rounds % 6:
    P.error('CPU must be available and rounds must be a positive multiple of six')
ROOT = Path(__file__).resolve().parent
OUT = Path(tempfile.mkdtemp(prefix='layout-control-', dir=ROOT / "results"))
print('ARTIFACT_DIR='+str(OUT), flush=True)
OFF, ON = A.off.resolve(), A.on.resolve()
OBJDUMP = os.environ.get('LLVM_OBJDUMP', 'llvm-objdump')

def run(cmd, log=None):
    p = subprocess.run(list(map(str, cmd)), capture_output=True, timeout=180)
    if log:
        (OUT/log).write_bytes(p.stdout+p.stderr)
    p.check_returncode()
    return p.stdout

def disasm(path, name):
    return run([OBJDUMP, '-d', '--disassemble-symbols=kernel', path], name).decode()

off_text, on_text = disasm(OFF, 'off.disasm'), disasm(ON, 'on.disasm')
pattern = re.compile(r'^\s*([0-9a-f]+):\s+((?:[0-9a-f]{2} )+)\s+movl\s+(%[a-z0-9]+),\s*(%[a-z0-9]+)\s*$', re.M)
sites = []
for m in pattern.finditer(off_text):
    if m.group(3) == m.group(4):
        sites.append({'address': int(m.group(1),16), 'bytes': bytes.fromhex(m.group(2)), 'asm': m.group(0).strip()})
if len(sites) != 8 or any(len(x['bytes']) not in (2,3) for x in sites):
    raise RuntimeError('expected eight 2/3-byte self MOVs; found '+repr([(hex(s['address']),s['asm']) for s in sites]))

# ELF64 PT_LOAD map translates each VMA to its file byte offset.
blob = bytearray(OFF.read_bytes())
if blob[:6] != b'\x7fELF\x02\x01':
    raise RuntimeError('expected little-endian ELF64')
phoff = struct.unpack_from('<Q', blob, 32)[0]
phentsize, phnum = struct.unpack_from('<HH', blob, 54)
loads = []
for i in range(phnum):
    off = phoff + i*phentsize
    p_type, _, p_offset, p_vaddr, _, p_filesz, _, _ = struct.unpack_from('<IIQQQQQQ', blob, off)
    if p_type == 1:
        loads.append((p_vaddr, p_vaddr+p_filesz, p_offset))
for site in sites:
    size=len(site['bytes'])
    maps = [fo+(site['address']-va) for va,end,fo in loads if va <= site['address'] and site['address']+size <= end]
    if len(maps) != 1:
        raise RuntimeError('ambiguous/unmapped target '+hex(site['address']))
    pos = maps[0]
    if bytes(blob[pos:pos+size]) != site['bytes']:
        raise RuntimeError('input bytes disagree at '+hex(site['address']))
    # Canonical NOPs for the observed instruction sizes; keep following PCs fixed.
    blob[pos:pos+size] = {2:b'\x66\x90',3:b'\x0f\x1f\x00'}[size]
PAD = OUT/'pad'
PAD.write_bytes(blob); PAD.chmod(OFF.stat().st_mode & 0o777)
pad_text = disasm(PAD, 'pad.disasm')

def instruction_map(text):
    out=[]
    for line in text.splitlines():
        m=re.match(r'^\s*([0-9a-f]+):\s+((?:[0-9a-f]{2} )+)',line)
        if m: out.append((int(m.group(1),16),len(bytes.fromhex(m.group(2)))))
    return out
if instruction_map(off_text) != instruction_map(pad_text):
    raise RuntimeError('OFF and PAD instruction address/size maps differ')
if instruction_map(off_text) == instruction_map(on_text):
    raise RuntimeError('expected compact ON to have a different instruction map')

for n in (1,3,1000,A.repetitions):
    results=[run([exe,str(n)]) for exe in (OFF,PAD,ON)]
    if len(set(results)) != 1:
        raise RuntimeError('output mismatch at repetitions='+str(n))
    (OUT/f'check-{n}.txt').write_bytes(results[0])

os.sched_setaffinity(0,{A.cpu})
arms={'off':OFF,'pad':PAD,'on':ON}
for arm,path in arms.items():
    for _ in range(2): run([path,str(A.repetitions)])
orders=[list(x) for x in [('off','pad','on'),('off','on','pad'),('pad','off','on'),('pad','on','off'),('on','off','pad'),('on','pad','off')]]*(A.rounds//6)
random.Random(20261211).shuffle(orders)
rows=[]
for i,order in enumerate(orders,1):
    row={'round':i,'order':order}
    for arm in order:
        start=time.perf_counter(); value=run([arms[arm],str(A.repetitions)])
        row[arm]=time.perf_counter()-start
        if value != (OUT/f'check-{A.repetitions}.txt').read_bytes(): raise RuntimeError('timed output changed')
    row['off_over_pad']=row['off']/row['pad']
    row['off_over_on']=row['off']/row['on']
    row['pad_over_on']=row['pad']/row['on']
    rows.append(row)
    print(json.dumps(row),flush=True)
summary={'cpu':A.cpu,'repetitions':A.repetitions,'rounds':rows,
         'median_ratios':{key:statistics.median(r[key] for r in rows) for key in ('off_over_pad','off_over_on','pad_over_on')},
         'wins':{key:sum(r[key]>1 for r in rows) for key in ('off_over_pad','off_over_on','pad_over_on')},
         'nop_sites':[{'address':hex(x['address']),'original_bytes':x['bytes'].hex(),'asm':x['asm']} for x in sites],
         'instruction_address_size_maps':{'off_equals_pad':True,'on_equals_off':instruction_map(on_text)==instruction_map(off_text)},
         'sha256':{x.name:hashlib.sha256(x.read_bytes()).hexdigest() for x in (OFF,ON,PAD)},
         'scope':'PAD is made by patching only eight 2/3-byte MOV encodings in BOLT OFF into equal-size NOPs; all instruction PCs/sizes match OFF. This isolates same-layout MOV-vs-NOP behavior, not a pure layout effect.'}
(OUT/'summary.json').write_text(json.dumps(summary,indent=2)+'\n')
print('SUMMARY_FILE='+str(OUT/'summary.json'))
print('MEDIAN_RATIOS='+json.dumps(summary['median_ratios']))
