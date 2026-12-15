import hashlib, http.cookiejar, json, os, secrets, threading, time, urllib.error, urllib.request
from pathlib import Path

base='http://web:8788/api/v2/'
client=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
csrf=''
def api(url,data=None,status=200,method=None,headers=None):
    req=urllib.request.Request(base+url,None if data is None else json.dumps(data).encode(),{'Content-Type':'application/json','X-CSRF-Token':csrf,**(headers or {})},method=method)
    try:r=client.open(req,timeout=120)
    except urllib.error.HTTPError as e:r=e
    raw=r.read();assert r.status==status,(url,r.status,status,raw[:500])
    return json.loads(raw)
def waitrun(rid):
    for i in range(720):
        r=api('runs/'+rid)
        if r['state'] not in ['queued','running','cancel_requested']:return r
        time.sleep(.25)
    raise AssertionError('timeout')
def eqstate(r,s):assert r['state']==s,r
for i in range(60):
    try:
        if api('auth/me')['setup']:break
    except OSError:pass
    time.sleep(.3)
api('jobs',status=401)
pw=secrets.token_urlsafe(20)
csrf=api('auth/setup',{'token':Path('/test-web/setup-token').read_text(),'name':'testadmin','password':pw})['csrf']
api('users',{'name':'reader','role':'viewer','password':pw},status=403,headers={'X-CSRF-Token':'wrong'})
api('users',{'name':'reader','role':'viewer','password':pw})
assert api('system/health')['clients']['rclone']
assert len(api('schedule/preview',dict(time='12:05',timezone='Asia/Ho_Chi_Minh')))==3
snap=api('system/backup-sqlite',{'password':pw})
import sqlite3
with sqlite3.connect('file:/test-web/'+snap['file']+'?mode=ro&immutable=1',uri=True) as snapshot:
    assert snapshot.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
api('paths/browse',{'folder':'../','kind':'sources'},status=422)
demo=Path('/test-project/content')
demo.mkdir()
(demo/'hello.txt').write_text('hello')
Path('/test-project/link').symlink_to('/vault')
assert api('paths/browse',dict(kind='projects',folder='demo'))==['content']
for folder in ('other','demo/link','demo/../vault','/etc'):
    api('paths/browse',dict(kind='projects',folder=folder),422)
measurement=api('paths/size',dict(kind='project',ref='demo/content'))
assert {k:measurement[k] for k in ('bytes','partial','unsupported')}==dict(bytes=5,partial=False,unsupported=False)
assert measurement['omissions']['count']==measurement['rejected']['count']==0
assert api('paths/size',dict(kind='project',ref='demo'))['unsupported']
for kind in ('projects','sources','volumes'):
    api('paths/mkdir',dict(kind=kind,folder='no-write'),422)
for folder in ('../etc','.remote-test','test/rclone-backup/run'):
    api('paths/mkdir',dict(kind='backups',folder=folder),422)
assert api('paths/mkdir',dict(kind='backups',folder='a/b'))=='a/b'
assert Path('/test-backups/a/b').is_dir()
p=Path('/fixture/example');p.mkdir();(p/'xin-chào.txt').write_text('Rclone V2 — kiểm thử\n')
v=Path('/test-volumes/sample/_data');v.mkdir(parents=True);(v/'vol.txt').write_text('Volume data')
cid='a'*64
def catalog_tick():
    snapshot=Path('/catalog/fixture.tmp')
    snapshot.write_text(json.dumps({'time':time.time(),'items':[
        {'id':cid,'name':'fixture','service':'app','image':'demo','state':'running','mounts':[{'Type':'volume','Name':'sample','Destination':'/data'}]},
        {'id':'b'*64,'name':'db','image':'postgres:18','state':'running','mounts':[{'Type':'bind','Source':'/opt/demo/content','Destination':'/data'}]},
        {'id':'c'*64,'name':'blocked','image':'test','state':'running','mounts':[{'Type':'bind','Source':'/var/run/docker.sock','Destination':'/socket'}]}]}))
    snapshot.replace('/catalog/list.json')
def refresh_catalog():
    while True:
        time.sleep(5)
        catalog_tick()
catalog_tick()
threading.Thread(target=refresh_catalog,daemon=True).start()
Path('/fixture/compose.yaml').write_text('services:\n  app:\n    image: alpine:3.23\n    volumes: ["test:/data"]\n    environment: {API_KEY: ignored-fixture}\n')
api('remotes',{'name':'disk','type':'local','values':{}})
inventory=api('catalog/sources')
assert inventory['volumes'][0]['owners'][0]['name']=='fixture'
assert inventory['db_paths']==['/opt/demo/content']
assert inventory['containers'][0]['reason']
assert api('paths/size',dict(kind='container',ref='b'*64))['bytes']==5
api('paths/size',dict(kind='container',ref='c'*64),422)
assert api('paths/mkdir',dict(kind='cloud',remote='disk',folder='new'))=='new'
assert 'new/' in api('paths/browse',dict(kind='cloud',remote='disk',folder=''))
api('remotes',{'name':'filenSample','type':'filen','values':{'email':'sample@example.org','api_key':'not-a-real-key','password':pw}})
assert pw not in json.dumps(api('remotes'))
res=api('remotes/disk/probe',{'folder':'probe','write':True,'delete':True})
assert res['write']==res['read']==res['delete']=='đạt',res
job={'name':'daily','sources':[{'kind':'directory','ref':'example'},{'kind':'container','ref':cid},{'kind':'volume','ref':'sample'}],'folder':'here','remote':'disk','cloud':'there','transfers':2,'limit':0,'time':'','enabled':False}
# Filesystem policy through Web → Worker → signed archive → Restore.
import socket
special=Path('/fixture/special');special.mkdir();(special/'data.txt').write_text('keep me')
with socket.socket(socket.AF_UNIX) as sock:
    sock.bind(str(special/'runtime.sock'))
    (special/'link').symlink_to('/vault')
    fsjob={**job,'name':'filesystem-policy','sources':[{'kind':'directory','ref':'special'}],'remote':'','folder':'filesystem-test'}
    fsid=api('jobs',fsjob)['id']
    failed=waitrun(api('jobs/'+fsid+'/runs',{},202)['id']);eqstate(failed,'failed')
    assert failed['detail']['error']['entry_type']=='symlink' and failed['detail']['error']['path']=='link'
    assert not api('runs/'+failed['id']+'/copies')
    fsjob['filesystem']={'exclude':['link']}
    fsid=api('jobs',fsjob)['id']
    complete=waitrun(api('jobs/'+fsid+'/runs',{},202)['id']);eqstate(complete,'succeeded')
    assert complete['detail']['result']['coverage']['omitted_count']==2
    plan=api('restores/preview',dict(ref={'folder':complete['detail']['local']},target='filesystem-policy'))
    assert plan['coverage']['omitted_count']==2
    apply=dict(plan_id=plan['plan_id'],hash=plan['hash'])
    api('restores/apply',apply,422)
    restored=waitrun(api('restores/apply',dict(apply,accept_omissions=True),202)['id']);eqstate(restored,'succeeded')
    output=Path('/test-restore/filesystem-policy/data-1')
    assert (output/'data.txt').read_text()=='keep me' and not (output/'link').is_symlink() and not (output/'runtime.sock').exists()
print('PASS filesystem policy, structured error, signed omissions, restore confirmation')
jid=api('jobs',{**job,'sources':[*job['sources'],{'kind':'compose','ref':'compose.yaml'}]})['id']
hdr={'Idempotency-Key':'test-operation'}
rid=api('jobs/'+jid+'/runs',{},202,headers=hdr)['id']
assert rid==api('jobs/'+jid+'/runs',{},202,headers=hdr)['id']
r=waitrun(rid);eqstate(r,'succeeded')
assert api('runs/'+rid+'/events')
with client.open(urllib.request.Request(base+'runs/'+rid+'/events',headers={'Accept':'text/event-stream'}),timeout=20) as stream:
    events=stream.read()
    assert b'id: ' in events and b'data: ' in events and b': heartbeat' in events
copies=api('repositories/scan',{'remote':'disk','folder':'there'})
assert len(copies)==1 and copies[0]['files']==3,copies
ref={'remote':'disk','folder':copies[0]['folder']}
plan=api('restores/preview',{'ref':ref,'target':'recovered'})
assert plan['trusted_signature'] and any(e['path']=='xin-chào.txt' for e in plan['files'][0]['entries'])
action={k:plan[k] for k in ['plan_id','hash']}
restore_headers={'Idempotency-Key':'restore-fixture'}
rr=api('restores/apply',action,202,headers=restore_headers)
assert api('restores/apply',action,202,headers=restore_headers)==rr
api('restores/apply',action,409)
eqstate(waitrun(rr['id']),'succeeded')
assert (Path('/test-restore/recovered/data-1/xin-chào.txt').read_bytes()==(p/'xin-chào.txt').read_bytes())
assert Path('/test-restore/recovered/data-2/vol.txt').read_text()=='Volume data'
spec=Path('/test-restore/recovered/compose.recovery.json').read_text()
assert 'ignored-fixture' not in spec and json.loads(spec)['services']['app']['volumes'][0]['source']=='./data-2'
assert len(api('runs/'+rid+'/copies'))==2
remote=Path('/test-backups/.remote-test/disk')/ref['folder']
with (remote/'data-1.tar.gz').open('r+b') as f:
    byte=f.read(1);f.seek(0);f.write(bytes([byte[0]^1]))
plan=api('restores/preview',{'ref':ref,'target':'corrupt'})
rr=api('restores/apply',{k:plan[k] for k in ['plan_id','hash']},202)
eqstate(waitrun(rr['id']),'failed');assert not Path('/test-restore/corrupt').exists()
(remote/'COMPLETE').unlink()
assert api('repositories/scan',{'remote':'disk','folder':'there'})[0]['invalid']
bundle=api('config/export',{'password':pw,'passphrase':'fixture recovery password'})
assert 'filenSample' not in bundle
api('config/import/preview',{'password':pw,'passphrase':'incorrect recovery key','bundle':bundle},422)
assert 'filenSample' in api('config/import/preview',{'password':pw,'passphrase':'fixture recovery password','bundle':bundle})
api('remotes',{'name':'enc','type':'crypt','values':{'remote':'disk:cipher','password':'fixture-crypt-only','password2':'salt-fixture-only'}})
j2=api('jobs',{**job,'name':'crypt-test','remote':'enc','sources':[{'kind':'directory','ref':'example'}]})['id']
res=waitrun(api('jobs/'+j2+'/runs',{},202)['id']);eqstate(res,'succeeded')
encrypted_ref={'remote':'enc','folder':res['detail']['result']['cloud']}
def extract(ref,target,mode='new'):
    pl=api('restores/preview',{'ref':ref,'target':target,'mode':mode})
    return waitrun(api('restores/apply',dict(plan_id=pl['plan_id'],hash=pl['hash'],password=pw),202)['id'])
eqstate(extract(encrypted_ref,'decrypted'),'succeeded')
assert not list(Path('/test-backups/.remote-test/disk/cipher').rglob('manifest.json'))
replaced=extract(encrypted_ref,'decrypted','replace');eqstate(replaced,'succeeded')
assert (Path('/test-restore')/replaced['detail']['result']['rollback']/'data-1/xin-chào.txt').is_file()
api('keys/7z',{'passphrase':'short'},422)
seven_password='Mật-khẩu-test-zip-2026'
seven_key=api('keys/7z',{'passphrase':seven_password})['key_id']
assert seven_key in api('keys/7z')
zip_job=api('jobs',{**job,'name':'Test 7-Zip','cloud':'Docker@demo/n8n','archive_key':seven_key})['id']
assert seven_password not in json.dumps(api('jobs'),ensure_ascii=False)
zip_run=waitrun(api('jobs/'+zip_job+'/runs',{},202)['id'])
eqstate(zip_run,'succeeded')
zip_info=api('repositories/scan',{'remote':'disk','folder':'Docker@demo/n8n'})[0]
assert zip_info['job_name']=='Test 7-Zip' and zip_info['encryption']=='7z-aes256'
assert zip_info['formats']==['7z'] and zip_info['bytes']>0 and zip_info['captured_at']
assert (Path('/test-backups')/zip_run['detail']['local']/'data-1.7z').is_file()
eqstate(extract(dict(remote='disk',folder=zip_info['folder']),'from-seven'),'succeeded')
assert Path('/test-restore/from-seven/data-1/xin-chào.txt').read_bytes()==(p/'xin-chào.txt').read_bytes()
print('PASS password 7z upload, friendly scan, remote restore')
j3=api('jobs',{**job,'name':'retention','remote':'disk','sources':[{'kind':'directory','ref':'example'}]})['id']
ok=[]
for i in range(3):
    rr=waitrun(api('jobs/'+j3+'/runs',{},202)['id']);eqstate(rr,'succeeded');ok.append(rr)
policy=dict(job_id=j3,cloud=False,keep_last=1,min_verified=1,keep_weekly=0,keep_monthly=0,max_delete=2)
assert not api('retention/preview',policy)['allowed']
eqstate(extract({'folder':ok[0]['detail']['local']},'verified'),'succeeded')
rp=api('retention/preview',policy)
assert rp['allowed'] and [x['name'] for x in rp['candidates']]==[ok[1]['id']],rp
ans=api('retention/apply',dict(password=pw,plan_id=rp['plan_id'],digest=rp['digest']))
assert ans['removed']==1 and not (Path('/test-backups')/ok[1]['detail']['local']).exists()
archived=Path('/test-backups')/ok[1]['detail']['local']
assert (archived.parent.parent/'.quarantine'/archived.name/'COMPLETE').is_file()
receipt=api('retention/quarantine')[0]['receipt']
for _ in range(2):
    api('retention/quarantine/return',dict(password=pw,receipt=receipt))
assert (archived/'COMPLETE').is_file() and not api('retention/quarantine')
first=ok[0]['detail']['result']
eqstate(extract({'remote':'disk','folder':first['cloud']},'verified-cloud'),'succeeded')
remote_plan=api('retention/preview',{**policy,'cloud':True})
assert remote_plan['allowed'] and len(remote_plan['candidates'])==1
api('retention/apply',dict(password=pw,plan_id=remote_plan['plan_id'],digest=remote_plan['digest']))
remote_record,=api('retention/quarantine')
assert remote_record['ref']['remote']=='disk'
ref=api('retention/quarantine/return',dict(password=pw,receipt=remote_record['receipt']))
eqstate(extract(ref,'returned-cloud'),'succeeded')
assert not api('retention/quarantine')
run=ok[1]['id']
local_plan=api('retention/preview',policy)
api('retention/apply',dict(password=pw,plan_id=local_plan['plan_id'],digest=local_plan['digest']))
for file in Path('/test-vault/retention').glob('delete-*.json'):
    receipt=json.loads(file.read_text())
    if receipt.get('quarantined'):
        receipt['quarantined_at']=receipt.get('quarantined_at',file.stat().st_mtime)-172800
        file.write_text(json.dumps(receipt))
partial_id='f'*32
partial=archived.parent/('.partial-'+partial_id)
partial.mkdir();(partial/'data-1.tar.gz').write_bytes(b'partial')
ref={'folder':partial.relative_to('/test-backups').as_posix(),'remote':''}
pending=Path('/test-vault/partial-receipts/fixture.json')
pending.write_text(json.dumps(dict(host=api('system/version')['host'],job=j3,run=partial_id,ref=ref,files=[],since=time.time()-7200)))
api('jobs/'+j3+'/maintenance',dict(interval_hours=24,partial_hours=1,quarantine_days=1,password=pw))
for _ in range(120):
    matching=[r for r in api('runs') if r['kind']=='maintenance' and r['job']==j3]
    if matching:break
    time.sleep(.25)
assert matching
checked=waitrun(matching[0]['id']);eqstate(checked,'succeeded')
summary=checked['detail']['result']
assert len(summary['verified'])>=4 and not partial.exists() and not pending.exists(),summary
assert not (archived.parent.parent/'.quarantine'/run).exists()
assert not api('retention/quarantine')
bad=waitrun(api('jobs/'+jid+'/verify',{},202)['id'])
eqstate(bad,'failed');assert bad['detail']['result']['errors']
print('PASS scheduled scrub local/cloud, TTL partial/quarantine, invalid remote publication detection')
print('PASS encrypted readback, isolated replacement/rollback copy, verified retention')
api('auth/logout',{})
csrf=api('auth/login',{'name':'reader','password':pw})['csrf']
api('runs');api('remotes',status=403);api('jobs/'+jid+'/runs',{},403)
api('catalog/sources',status=403)
api('keys/7z',status=403)
api('keys/7z',{'passphrase':seven_password},403)
api('stop-permissions',status=403)
api('stop-permissions/'+cid+'/grant',{'password':pw},403)
api('paths/size',dict(kind='volume',ref='sample'),403)
api('paths/mkdir',dict(kind='backups',folder='forbidden'),403)
print('PASS setup, sessions, roles, CSRF, local Rclone probe, encrypted remote recovery, queue, idempotency, Docker mount fixture, SHA-256, cloud readback, scan, restore, corrupt archive, incomplete publication')
