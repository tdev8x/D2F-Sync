import http.cookiejar, json, os, secrets, subprocess, time, urllib.request, urllib.error
from pathlib import Path
pw=secrets.token_urlsafe(24)
class Client:
    def __init__(self,host):
        self.base='http://'+host+':8788/api/v2/'
        self.session=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        self.csrf=''
    def call(self,route,data=None,expected=200):
        b=None if data is None else json.dumps(data).encode()
        req=urllib.request.Request(self.base+route,b,{'Content-Type':'application/json','X-CSRF-Token':self.csrf})
        try:r=self.session.open(req,timeout=180)
        except urllib.error.HTTPError as e:r=e
        raw=r.read();assert r.status==expected,(route,r.status,raw[:400]);return json.loads(raw)
    def run(self,rid):
        for _ in range(300):
            r=self.call('runs/'+rid)
            if r['state'] not in ('running','queued'):
                assert r['state']=='succeeded',r
                return r['detail']['result']
            time.sleep(.3)
        raise AssertionError('timeout')
def command(*args):
    return subprocess.check_output(args,env=dict(os.environ,PGPASSWORD='fixture-temp',MYSQL_PWD='fixture-temp'),stderr=subprocess.DEVNULL,text=True).strip()
def pg(db,q):return command('psql','-XAt','-v','ON_ERROR_STOP=1','-h','pg','-U','postgres','-d',db,'-c',q)
def maria(q):return command('mariadb','--skip-ssl','-N','-h','maria','-u','root','-e',q)
for _ in range(90):
    try:pg('postgres','SELECT 1');maria('SELECT 1');command('redis-cli','-h','redis','PING');break
    except subprocess.CalledProcessError:time.sleep(1)
else:raise AssertionError('DB startup')
pg('postgres',"CREATE TABLE proof(v text); INSERT INTO proof VALUES('restored')")
maria("CREATE TABLE sample.proof(v varchar(32)); INSERT INTO sample.proof VALUES('restored')")
command('redis-cli','-h','redis','SET','proof','restored')
a,b=Client('web'),Client('web2')
for client,root in [(a,'/test-web'),(b,'/second-admin')]:
    for _ in range(30):
        if (Path(root)/'setup-token').exists():break
        time.sleep(.2)
    client.csrf=client.call('auth/setup',dict(name='admin',password=pw,token=(Path(root)/'setup-token').read_text()))['csrf']
for code,kind,host,user,name in [('p','postgres','pg','postgres','postgres'),('m','mariadb','maria','root','sample'),('r','redis','redis','','')]:
    d=dict(engine=kind,host=host,user=user,database=name,db_password='fixture-temp' if code!='r' else '',password=pw,tls=False)
    a.call('database-profiles',dict(d,name=code,role='source'))
    b.call('database-profiles',dict(d,name=code+'target',role='restore',confirm_isolated=True,probe_table='proof',probe_key='proof'))
a.call('remotes',dict(name='disk',type='local',values={}))
key=a.call('keys',{})['key_id']
job=dict(name='encrypted-db',sources=[dict(kind='database',ref=k,consistency='dump') for k in 'pmr'],folder='daily',remote='disk',cloud='disaster',limit=0,transfers=2,time='',archive_key=key)
jid=a.call('jobs',job)['id']
capture_start=time.monotonic()
res=a.run(a.call('jobs/'+jid+'/runs',{},202)['id'])
artifact_bytes=sum(p.stat().st_size for p in (Path('/test-backups')/res['local']).glob('*.tar.gz.enc'))
print('METRIC backup',json.dumps({'archive_bytes':artifact_bytes,'elapsed_seconds':round(time.monotonic()-capture_start,2)}),flush=True)
raw=(Path('/test-backups')/res['local']/'manifest.json').read_text();assert 'encrypted_manifest' in raw and 'database' not in raw
assert not list((Path('/test-backups')/res['local']).glob('*.tar.gz'))
bundle=a.call('config/export',dict(password=pw,passphrase='fixture recovery password'))
b.call('config/import/apply',dict(password=pw,passphrase='fixture recovery password',bundle=bundle))
assert key in b.call('keys')
trust=a.call('keys/signing');b.call('keys/trust',dict(trust,password=pw))
found=b.call('repositories/scan',dict(remote='disk',folder='disaster'));assert len(found)==1,found
ref=dict(remote='disk',folder=found[0]['folder'])
for code in 'pmr':
    started=time.monotonic()
    pl=b.call('restores/preview',dict(ref=ref,target='restored-'+code,db_source=code,db_profile=code+'target'))
    rid=b.call('restores/apply',dict(plan_id=pl['plan_id'],hash=pl['hash'],password=pw),202)['id']
    db=b.run(rid)['database']
    if code=='p':assert pg(db['database'],'SELECT v FROM proof')=='restored'
    if code=='m':assert maria('SELECT v FROM '+db['database']+'.proof')=='restored'
    if code=='r':assert db['db0_keys']==1 and db['health']=='loaded'
    print('PASS recovered through product API',db['engine'],flush=True)
    print('METRIC restore',json.dumps({'engine':db['engine'],'elapsed_seconds':round(time.monotonic()-started,2)}),flush=True)
print('PASS encrypted archive + encrypted manifest + exported keys + empty second SQLite/vault + remote-only scan + signed recovery')
