#!/usr/bin/env python3
import argparse,json,subprocess,zipfile
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('factorio');p.add_argument('--runtime',required=True);p.add_argument('--zip');p.add_argument('--space-age',action='store_true');a=p.parse_args()
root=Path(__file__).resolve().parents[1]; rt=Path(a.runtime).resolve();rt.mkdir(parents=True,exist_ok=True);mods=rt/'mods';mods.mkdir(exist_ok=True)
for f in mods.glob('fv_embodied_agent_*.zip'): f.unlink()
if a.zip:
 import shutil
 shutil.copy2(a.zip,mods/Path(a.zip).name)
else:
 info=json.loads((root/'fv_embodied_agent/info.json').read_text());info['factorio_version']='2.1'
 with zipfile.ZipFile(mods/f"fv_embodied_agent_{info['version']}.zip",'w',zipfile.ZIP_DEFLATED) as z:
  for f in sorted((root/'fv_embodied_agent').rglob('*')):
   if f.is_file(): z.writestr(str(f.relative_to(root)),json.dumps(info) if f.name=='info.json' else f.read_bytes())
(mods/'mod-list.json').write_text(json.dumps({'mods':[{'name':n,'enabled':v} for n,v in [('base',True),('fv_embodied_agent',True),('elevated-rails',a.space_age),('quality',a.space_age),('recycler',a.space_age),('space-age',a.space_age)]]}))
scenario=rt/'scenarios/regression';scenario.mkdir(parents=True,exist_ok=True);(scenario/'control.lua').write_text((root/'tests/control.lua').read_text())
binary=Path(a.factorio).resolve();config=rt/'config.ini';config.write_text(f'[path]\nread-data={binary.parents[2]/"data"}\nwrite-data={rt}\n')
cmd=[str(binary),'--config',str(config),'--mod-directory',str(mods),'--test-scenario','regression']
r=subprocess.run(cmd,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=90)
(rt/'test.log').write_text(r.stdout)
print('\n'.join(l for l in r.stdout.splitlines() if any(s in l for s in ['PASS:','FAIL','Error','stack traceback','control.lua:','Goodbye'])))
if r.returncode: raise SystemExit(r.returncode)
# A dedicated server is needed to produce an actual save; test mode skips saving.
import time, signal
settings=rt/'server-settings.json'
server_config=json.loads((binary.parents[2]/'data/server-settings.example.json').read_text())
server_config.update({'name':'FV isolated regression','visibility':{'public':False,'lan':False},'require_user_verification':False,'auto_pause':False,'autosave_interval':0})
settings.write_text(json.dumps(server_config))
save=rt/'saves/fv-three-agents.zip'
save.parent.mkdir(exist_ok=True)
if save.exists(): save.unlink()
with (rt/'server-test.log').open('w') as out:
 server=subprocess.Popen([str(binary),'--config',str(config),'--mod-directory',str(mods),'--start-server-load-scenario','regression','--server-settings',str(settings),'--bind','127.0.0.1','--port','0'],stdout=out,stderr=subprocess.STDOUT,stdin=subprocess.PIPE)
 try:
  deadline=time.monotonic()+30
  while time.monotonic()<deadline and server.poll() is None:
   if save.exists(): break
   time.sleep(0.1)
 finally:
  if server.poll() is None: server.send_signal(signal.SIGINT)
  server.wait(timeout=10)
if not save.exists():
 print((rt/'server-test.log').read_text()[-4000:]);raise SystemExit('Server did not save')
cmd=[str(binary),'--config',str(config),'--mod-directory',str(mods),'--test-save',str(save),'--test-arg','reload']
r=subprocess.run(cmd,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=90)
(rt/'reload-test.log').write_text(r.stdout)
print('\n'.join(l for l in r.stdout.splitlines() if any(s in l for s in ['PASS:','FAIL','Error','Goodbye'])))
raise SystemExit(r.returncode)
