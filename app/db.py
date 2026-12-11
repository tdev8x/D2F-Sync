import base64, contextlib, datetime, hmac, os, secrets, sqlite3, time, uuid
from pathlib import Path
from common import *
ROOT=Path(os.environ.get('V2_DATA','/data'))
ROOT.mkdir(exist_ok=True,parents=True)
DB=ROOT/'v2.sqlite'
def conn():
    c=sqlite3.connect(DB,timeout=12,isolation_level=None);c.row_factory=sqlite3.Row
    c.execute('PRAGMA foreign_keys=ON');return c
@contextlib.contextmanager
def tx():
    c=conn()
    try:c.execute('BEGIN IMMEDIATE');yield c;c.commit()
    except BaseException:c.rollback();raise
    finally:c.close()
def rows(sql,*args):
    with contextlib.closing(conn()) as c:return [dict(r) for r in c.execute(sql,args)]
def init():
    with contextlib.closing(conn()) as c:
        c.execute('PRAGMA journal_mode=WAL')
        c.executescript("""
CREATE TABLE IF NOT EXISTS users(name TEXT PRIMARY KEY,role TEXT NOT NULL,salt TEXT NOT NULL,hash TEXT NOT NULL,legacy INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS sessions(id TEXT PRIMARY KEY,user TEXT REFERENCES users(name),csrf TEXT NOT NULL,expires INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY,v TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,body TEXT NOT NULL,version INTEGER NOT NULL DEFAULT 1,enabled INTEGER NOT NULL,last TEXT);
CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY,kind TEXT NOT NULL,job TEXT,request TEXT UNIQUE NOT NULL,payload TEXT NOT NULL,state TEXT NOT NULL,detail TEXT NOT NULL DEFAULT '{}',created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY,run TEXT,at REAL NOT NULL,body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS plans(id TEXT PRIMARY KEY,user TEXT NOT NULL,expires REAL NOT NULL,body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS audit(seq INTEGER PRIMARY KEY,user TEXT,at REAL,action TEXT,object TEXT);
CREATE TABLE IF NOT EXISTS grants(user TEXT REFERENCES users(name),job TEXT,PRIMARY KEY(user,job));
CREATE TABLE IF NOT EXISTS alerts(k TEXT PRIMARY KEY,status TEXT NOT NULL,text TEXT NOT NULL,updated REAL NOT NULL,sent INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS queued ON runs(state,created);
""")
        migrate_schema(c)
        c.execute("INSERT OR IGNORE INTO meta VALUES('host',?)",(uuid.uuid4().hex,))
    if not rows('SELECT name FROM users') and not (ROOT/'setup-token').exists():atom(ROOT/'setup-token',secrets.token_urlsafe(28))

def consistent_backup(path):
    path=Path(path)
    need(not path.exists(),'Đích SQLite đã tồn tại.')
    with contextlib.closing(conn()) as src,contextlib.closing(sqlite3.connect(path)) as dst:
        src.backup(dst)
        need(dst.execute('PRAGMA integrity_check').fetchone()[0]=='ok','Bản sao SQLite bị lỗi.')

def migrate_schema(c):
    version=c.execute('PRAGMA user_version').fetchone()[0]
    need(version<=2,'SQLite mới hơn binary hiện tại.')
    statements=[
        'CREATE TABLE IF NOT EXISTS schema_migrations(version INTEGER PRIMARY KEY,checksum TEXT,applied REAL)',
        'CREATE TABLE IF NOT EXISTS attempts(run TEXT PRIMARY KEY REFERENCES runs, source_run TEXT, dispatched REAL, acknowledged REAL, finished REAL)',
        'CREATE TABLE IF NOT EXISTS resources_locked(resource TEXT PRIMARY KEY,run TEXT REFERENCES runs, generation TEXT NOT NULL, heartbeat REAL NOT NULL)',
        'CREATE TABLE IF NOT EXISTS run_copies(run TEXT, target TEXT, path TEXT, verification TEXT, verified REAL, PRIMARY KEY(run,target))',
        'CREATE TABLE IF NOT EXISTS scheduled_runs(job TEXT,scheduled_at_utc INTEGER,run TEXT,PRIMARY KEY(job,scheduled_at_utc))']
    checksum=digest(dump(statements).encode())
    if version==2:
        rec=c.execute('SELECT checksum FROM schema_migrations WHERE version=2').fetchone()
        need(rec and rec[0]==checksum,'Sai checksum migration SQLite.');return
    if version==1:consistent_backup(ROOT/('pre-schema2-'+uuid.uuid4().hex+'.sqlite'))
    c.execute('BEGIN IMMEDIATE')
    try:
        for s in statements:c.execute(s)
        c.execute('INSERT INTO schema_migrations VALUES(2,?,?)',(checksum,time.time()))
        c.execute('PRAGMA user_version=2');c.commit()
    except BaseException:c.rollback();raise

def reserve(c,r,payload):
    resources={'worker:single'}
    if r['kind']=='backup':
        j=payload['job'];resources.add('job:'+j['id'])
        resources.update('source:'+s['kind']+':'+s['ref'] for s in j['sources'])
        resources.add('repository:'+j['folder'])
    elif r['kind']=='maintenance':resources.add('job:'+payload['job']['id'])
    else:resources.add('restore:'+payload['plan']['target'])
    for res in sorted(resources):
        held=c.execute('SELECT run FROM resources_locked WHERE resource=?',(res,)).fetchone()
        need(not held or held['run']==r['id'],'Tài nguyên đang chờ phiên khác hoặc đối soát.',409)
        c.execute('INSERT OR REPLACE INTO resources_locked VALUES(?,?,?,?)',(res,r['id'],r['id'],time.time()))
    c.execute('INSERT OR IGNORE INTO attempts(run,source_run,dispatched) VALUES(?,?,?)',(r['id'],payload.get('source_run'),time.time()))
def pw_hash(p,s,legacy=False):
    return hashlib.scrypt(p.encode(),salt=s.encode(),n=16384 if legacy else 32768,r=8,p=1,maxmem=128*1024**2,dklen=64).hex()
def password(v):
    need(isinstance(v,str) and 12<=len(v)<=256,'Mật khẩu từ 12 đến 256 ký tự.')
def verify(user,pw):
    return isinstance(pw,str) and len(pw)<=256 and hmac.compare_digest(pw_hash(pw,user['salt'],user['legacy']),user['hash'])
def newuser(c,name,pw,role='admin'):
    ident(name);password(pw);need(role in ('admin','operator','viewer'),'Vai trò không hợp lệ.')
    salt=secrets.token_hex(32);c.execute('INSERT INTO users(name,role,salt,hash) VALUES(?,?,?,?)',(name,role,salt,pw_hash(pw,salt)))
def audit(c,user,action,obj=''):
    c.execute('INSERT INTO audit(user,at,action,object) VALUES(?,?,?,?)',(user,time.time(),action,obj))
def queue(c,kind,payload,key,job=None):
    old=c.execute('SELECT * FROM runs WHERE request=?',(key,)).fetchone()
    if old:
        need(json.loads(old['payload'])==payload,'Khóa yêu cầu đã dùng cho dữ liệu khác.',409)
        return old['id']
    rid=uuid.uuid4().hex
    c.execute('INSERT INTO runs(id,kind,job,request,payload,state,created) VALUES(?,?,?,?,?,?,?)',(rid,kind,job,key,dump(payload),'queued',time.time()))
    return rid
def record(c,rid,state,detail):
    body=dump(detail)
    c.execute('UPDATE runs SET state=?,detail=? WHERE id=?',(state,body,rid))
    c.execute('INSERT INTO events(run,at,body) VALUES(?,?,?)',(rid,time.time(),body))
