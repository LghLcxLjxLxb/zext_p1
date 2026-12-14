#!/usr/bin/env python3
"""Build paired actual BOLT outputs and measure the zero-extension prototype."""
import argparse,hashlib,json,os,random,re,statistics,subprocess,tempfile,time
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('--tools-dir',type=Path);p.add_argument('--binary',type=Path,required=True);p.add_argument('--profile',type=Path);p.add_argument('--cpu',type=int,default=2);p.add_argument('--rounds',type=int,default=12);p.add_argument('--repetitions',type=int,default=1000000000);p.add_argument('--kernel-only',action='store_true');p.add_argument('--alignment',type=int,choices=(16,32,64,128));a=p.parse_args()
if a.cpu not in os.sched_getaffinity(0) or a.rounds<4 or a.rounds%2 or a.repetitions<1:p.error('invalid arguments')
R=Path(__file__).resolve().parents[2];H=Path(__file__).resolve().parent;out=Path(tempfile.mkdtemp(prefix='bolt-',dir=H));print('ARTIFACT_DIR='+str(out),flush=True)
binary=a.binary.resolve();tools_dir=a.tools_dir.resolve() if a.tools_dir else R/'build-bolt/bin';bolt=tools_dir/'llvm-bolt';commands=[]
for tool in ('llvm-bolt','llvm-objdump'):
 if not (tools_dir/tool).is_file():p.error('missing tool: '+str(tools_dir/tool))
def checked(cmd,name):
 commands.append(list(map(str,cmd)));x=subprocess.run(list(map(str,cmd)),capture_output=True,timeout=180);(out/name).write_bytes(x.stdout+x.stderr)
 if x.returncode:raise RuntimeError('command failed: '+str(cmd)+' exit '+str(x.returncode))
 return x.stdout
profile=a.profile.resolve() if a.profile else out/'train.fdata'
if not a.profile:
 checked([bolt,binary,'--instrument','--instrumentation-file='+str(profile),'-o',out/'instrumented'],'instrument.log')
 expected=checked([binary,'1000'],'original-train.log');assert checked([out/'instrumented','1000'],'instrumented-run.log')==expected
common=[bolt,binary,'--relocs','--no-threads','--data='+str(profile),'--indirect-call-promotion=none']
if a.kernel_only:common+=['--funcs=kernel']
if a.alignment:common+=['--align-functions='+str(a.alignment),'--align-functions-max-bytes='+str(a.alignment)]
for v in ('off','on'):
 checked([*common,'--eliminate-redundant-zext='+str(v=='on').lower(),'-o',out/v],v+'.log')
 symbols='kernel' if a.kernel_only else 'duk__json_dec_object'
 checked([tools_dir/'llvm-objdump','-d','--disassemble-symbols='+symbols,out/v],v+'.disasm')
log=(out/'on.log').read_text();removed=int(re.search(r'redundant-zext: removed (\d+)',log)[1]);assert removed>0
for n in (1,3,1000):
 expected=checked([binary,str(n)],'original-check-'+str(n)+'.log')
 for v in ('off','on'):assert checked([out/v,str(n)],v+'-check-'+str(n)+'.log')==expected
# Correct reference at exact measured work count, before timing.
expected=checked([binary,str(a.repetitions)],'original-measured-count.log')
os.sched_setaffinity(0,{a.cpu})
def run(v):
 start=time.perf_counter();x=subprocess.run([str(out/v),str(a.repetitions)],capture_output=True,check=True,timeout=180);return time.perf_counter()-start,x.stdout
for v in ('off','on'):
 for _ in range(2):assert run(v)[1]==expected
manifest={'tools_dir':str(tools_dir),'bolt':str(bolt),'input':str(binary),'input_sha256':hashlib.sha256(binary.read_bytes()).hexdigest(),'profile':str(profile),'profile_sha256':hashlib.sha256(profile.read_bytes()).hexdigest(),'bolt_sha256':hashlib.sha256(bolt.read_bytes()).hexdigest(),'commands':commands,'removed_static':removed,'alignment':a.alignment,'scope':'actual BOLT off/on; synthetic input' if a.kernel_only else 'actual BOLT off/on; real Duktape implementation with generated JSON component input','binary_sha256':{v:hashlib.sha256((out/v).read_bytes()).hexdigest() for v in ('off','on')}}
(out/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
orders=[['off','on'],['on','off']]*(a.rounds//2);random.Random(20261210).shuffle(orders);rows=[]
for i,order in enumerate(orders,1):
 row={'round':i,'order':order}
 for v in order:
  row[v],value=run(v);assert value==expected
 row['off_over_on']=row['off']/row['on'];rows.append(row);print(json.dumps(row),flush=True)
 result={'manifest':str(out/'manifest.json'),'cpu':a.cpu,'repetitions':a.repetitions,'rounds':rows,'median_off_over_on':statistics.median(x['off_over_on'] for x in rows),'wins':sum(x['off_over_on']>1 for x in rows)}
 (out/'summary.json').write_text(json.dumps(result,indent=2)+'\n')
print('SUMMARY_FILE='+str(out/'summary.json'));print('MEDIAN_OFF_OVER_ON='+str(result['median_off_over_on']))
