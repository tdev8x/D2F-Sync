import collections, contextlib, datetime, hmac, http.cookies, http.server, mimetypes, os, secrets, socket, threading, time, uuid
from pathlib import Path
from urllib.parse import urlparse, parse_qs, urlsplit
from common import *
import db, timing, monitor
import shutil
from zoneinfo import ZoneInfo

DECRYPT_TOOLS = ('D2F-Decrypt.exe', 'D2F-Decrypt-linux-amd64.tar.gz', 'D2F-Decrypt-linux-arm64.tar.gz')

def decrypt_tools():
    files = {}
    for name in DECRYPT_TOOLS:
        path = Path('/downloads') / name
        if not path.is_symlink() and path.is_file() and path.stat().st_size:
            files[name] = path
    return files

def rpc(action, data=None):
    try:
        with socket.socket(socket.AF_UNIX) as s:
            s.settimeout(120);s.connect('/rpc/worker.sock')
            s.sendall(dump(dict(action=action,data=data or {})).encode()+b'\n')
            f=s.makefile('rb');raw=f.readline(16*1024**2)
            res=json.loads(raw)
    except (OSError,ValueError):raise Problem('Worker không sẵn sàng hoặc quá thời gian.',503)
    if 'error' in res:raise Problem(res['error'],res.get('status',422))
    return res['ok']

def tick():
    now=int(time.time()//60)
    with db.tx() as c:
        for entry in c.execute("SELECT k,v FROM meta WHERE k LIKE 'maintenance:%'").fetchall():
            conf=json.loads(entry['v']);interval=conf['interval_hours'];due=conf['next']
            if interval and due<=now:
                jid=entry['k'].split(':',1)[1]
                job=c.execute('SELECT body FROM jobs WHERE id=?',(jid,)).fetchone()
                if job and not c.execute("SELECT 1 FROM runs WHERE job=? AND kind='maintenance' AND state IN ('queued','running','cancel_requested')",(jid,)).fetchone():
                    db.queue(c,'maintenance',{'job':json.loads(job['body']),'policy':conf},'maintenance:'+jid+':'+str(due),jid)
                conf['next']=now+interval*60
                c.execute('UPDATE meta SET v=? WHERE k=?',(dump(conf),entry['k']))
        for j in c.execute('SELECT * FROM jobs WHERE enabled=1').fetchall():
            body=json.loads(j['body'])
            try:last=int(j['last'] or now-1)
            except ValueError:last=now-1
            if now>last:
                due=timing.latest(body,last,now)
                if due is not None:
                    run=db.queue(c,'backup',{'job':body},'schedule:'+j['id']+':'+str(due),j['id'])
                    c.execute('INSERT OR IGNORE INTO scheduled_runs VALUES(?,?,?)',(j['id'],due*60,run))
                c.execute('UPDATE jobs SET last=? WHERE id=?',(str(now),j['id']))
        r=c.execute("SELECT * FROM runs WHERE state IN ('queued','running','cancel_requested') ORDER BY CASE WHEN state='queued' THEN 1 ELSE 0 END,created LIMIT 1").fetchone()
    if not r:return
    payload=dict(json.loads(r['payload']),kind=r['kind'],id=r['id'],host=db.rows("SELECT v FROM meta WHERE k='host'")[0]['v'])
    if r['state']=='cancel_requested':rpc('cancel',{'id':r['id']})
    if r['state']=='queued':
        with db.tx() as c:
            if c.execute("UPDATE runs SET state='running' WHERE id=? AND state='queued'",(r['id'],)).rowcount!=1:return
            db.reserve(c,r,payload)
            if r['kind']=='maintenance':
                payload['copies']=[dict(v) for v in c.execute('SELECT DISTINCT target,path FROM run_copies JOIN runs ON runs.id=run_copies.run WHERE runs.job=?',(r['job'],))]
                latest=c.execute('SELECT v FROM meta WHERE k=?',('maintenance:'+r['job'],)).fetchone()
                if latest:
                    fresh=json.loads(latest[0])
                    for field in ('partial_hours','quarantine_days'):
                        old=payload['policy'][field]
                        payload['policy'][field]=max(old,fresh[field]) if old and fresh[field] else 0
    row=rpc('status',{'id':r['id']})
    if row is None:
        if r['state']=='cancel_requested':row={'status':'cancelled','message':'Đã hủy trước khi chạy.'}
        elif r['state']=='queued':row=rpc('start',payload)
        else:row={'status':'interrupted','message':'Worker không còn biên nhận. Kiểm tra kho trước khi thử lại.'}
    with db.tx() as c:
        cur=c.execute('SELECT state,detail FROM runs WHERE id=?',(r['id'],)).fetchone()
        state='cancel_requested' if cur['state']=='cancel_requested' and row['status']=='running' else row['status']
        if cur['state']!=state or cur['detail']!=dump(row):db.record(c,r['id'],state,row)
        if state in ('running','cancel_requested'):
            c.execute('UPDATE attempts SET acknowledged=COALESCE(acknowledged,?) WHERE run=?',(time.time(),r['id']))
            c.execute('UPDATE resources_locked SET heartbeat=? WHERE run=?',(time.time(),r['id']))
        else:
            c.execute('UPDATE attempts SET finished=? WHERE run=?',(time.time(),r['id']))
            if state!='recovery_required':c.execute('DELETE FROM resources_locked WHERE run=?',(r['id'],))
            result=row.get('result') or {}
            if row.get('local'):
                c.execute('INSERT OR REPLACE INTO run_copies VALUES(?,?,?,?,?)',(r['id'],'local',row['local'],'sha256',row.get('time')))
            if result.get('cloud') and state=='succeeded':
                c.execute('INSERT OR REPLACE INTO run_copies VALUES(?,?,?,?,?)',(r['id'],result['remote'],result['cloud'],'download',row.get('time')))
def schedule():
    while True:
        try:tick()
        except Exception as e:
            if not isinstance(e,Problem):print('Scheduler:',type(e).__name__,flush=True)
        time.sleep(1)

failed=collections.deque(maxlen=1024);authlock=threading.Lock()
stream_slots=threading.BoundedSemaphore(12)
def sanitize_job(d):
    j={k:d[k] for k in ('name','sources','folder','remote','cloud','transfers','limit','time')}
    j.update(schedule=d.get('schedule','daily'),weekdays=d.get('weekdays',[0]),cron=d.get('cron',''))
    j['retention']=d.get('retention',{})
    j['filesystem']=d.get('filesystem',{})
    j['archive_key']=d.get('archive_key','')
    j['archive_public']=d.get('archive_public','')
    j['timezone']=timing.timezone(d).key
    timing.matcher(j)
    return j
def runinfo(r):
    return {**{k:r[k] for k in ('id','kind','job','state','created')},'detail':json.loads(r['detail'])}

def activity_week(user, timezone):
    try:
        zone=ZoneInfo(timezone)
    except (KeyError,ValueError):
        raise Problem('Múi giờ không hợp lệ.')
    today=datetime.datetime.now(zone).date()
    dates=[today+datetime.timedelta(days=i) for i in range(-6,2)]
    midnight=[datetime.datetime.combine(d,datetime.time.min,zone).timestamp() for d in dates]
    bucket='CASE '+' '.join(f'WHEN r.created < ? THEN {i}' for i in range(6))+' ELSE 6 END'
    rows=db.rows(f"""SELECT {bucket} AS day, COUNT(CASE WHEN r.state='succeeded' THEN 1 END) AS ok,
                COUNT(CASE WHEN r.state IN ('failed','partial','recovery_required','interrupted') THEN 1 END) AS bad
                FROM runs r WHERE r.kind='backup' AND r.created>=? AND r.created<?
                AND (?='admin' OR EXISTS (SELECT 1 FROM grants g WHERE g.user=? AND g.job=r.job)) GROUP BY day""",
                *midnight[1:7],midnight[0],midnight[7],user['role'],user['user'])
    days=[{'label':d.strftime('%d/%m'),'ok':0,'bad':0} for d in dates[:7]]
    for row in rows:
        days[row['day']].update(ok=row['ok'],bad=row['bad'])
    return days

class API(http.server.BaseHTTPRequestHandler):
    server_version='RcloneBackupV2'
    def log_message(self,*a):pass
    def download_tool(self, name):
        path = decrypt_tools().get(name)
        need(path, 'Bản tải này chưa có trên máy chủ.', 404)
        with path.open('rb') as stream:
            self.send_response(200)
            self.send_header('Content-Type', 'application/octet-stream')
            self.send_header('Content-Disposition', f'attachment; filename="{name}"')
            self.send_header('Content-Length', str(os.fstat(stream.fileno()).st_size))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.end_headers()
            shutil.copyfileobj(stream, self.wfile)
    def events_stream(self,run,after,sid,job):
        need(stream_slots.acquire(False),'Đã đạt giới hạn kết nối sự kiện.',429)
        try:
            self.connection.settimeout(10)
            self.send_response(200)
            self.send_header('Content-Type','text/event-stream')
            self.send_header('Cache-Control','no-store')
            self.send_header('X-Accel-Buffering','no')
            self.end_headers()
            self.wfile.write(b'retry: 2500\n\n')
            until=time.monotonic()+60
            while time.monotonic()<until:
                access=db.rows("""SELECT 1 FROM sessions s JOIN users u ON u.name=s.user
                    WHERE s.id=? AND s.expires>? AND (u.role='admin' OR EXISTS
                    (SELECT 1 FROM grants WHERE user=u.name AND job=?))""",sid,time.time(),job)
                if not access:break
                events=db.rows('SELECT seq,body FROM events WHERE run=? AND seq>? ORDER BY seq LIMIT 200',run,after)
                for event in events:
                    after=event['seq']
                    self.wfile.write(f"id: {after}\ndata: {event['body']}\n\n".encode())
                self.wfile.write(b': heartbeat\n\n')
                self.wfile.flush()
                if len(events)==200:continue
                state=db.rows('SELECT state FROM runs WHERE id=?',run)[0]['state']
                if state not in ('queued','running','cancel_requested') and not events:break
                time.sleep(1)
        finally:stream_slots.release()
    def send(self,status,data,ctype='application/json; charset=utf-8'):
        b=(data if isinstance(data,bytes) else dump(data).encode())
        self.send_response(status);self.send_header('Content-Type',ctype);self.send_header('Content-Length',str(len(b)))
        self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Content-Security-Policy',"default-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        if getattr(self,'cookie_out',None):self.send_header('Set-Cookie',self.cookie_out)
        self.end_headers();self.wfile.write(b)
    def handle_request(self):
        self.cookie_out=None
        try:
            p=urlsplit(self.path);path=p.path;verb=self.command
            if verb=='GET' and path in ['/','/ui.js','/sources.js','/views.js','/run-log.js','/archives.js','/style.css','/huong-dan.html','/logod2f.svg']:
                name='index.html' if path=='/' else path[1:]
                return self.send(200,(Path(__file__).parent/'public'/name).read_bytes(),mimetypes.guess_type(name)[0]+'; charset=utf-8')
            if path=='/health/live':return self.send(200,{'ok':True})
            if verb=='GET' and path=='/d2f_decrypt.py':
                return self.send(200,Path(__file__).with_name('d2f_decrypt.py').read_bytes(),'application/octet-stream')
            if path=='/health/ready':db.rows('SELECT 1');return self.send(200,rpc('health'))
            need(path.startswith('/api/v2/'),'Không tìm thấy.',404);route=path[8:].strip('/');parts=route.split('/')
            d={}
            if verb!='GET':
                need(self.headers.get_content_type()=='application/json','Yêu cầu JSON.',415)
                origin=self.headers.get('Origin');need(not origin or urlparse(origin).netloc==self.headers.get('Host'),'Origin không hợp lệ.',403)
                n=int(self.headers.get('Content-Length','0'));need(0<n<=1024**2,'Kích thước yêu cầu không hợp lệ.',413)
                d=json.loads(self.rfile.read(n));need(isinstance(d,dict),'Nội dung JSON không hợp lệ.')
            cookies=http.cookies.SimpleCookie(self.headers.get('Cookie',''))
            sid=digest(cookies['sid'].value.encode()) if 'sid' in cookies else ''
            q=db.rows('SELECT s.*,u.role FROM sessions s JOIN users u ON u.name=s.user WHERE s.id=? AND s.expires>?',sid,time.time())
            u=q[0] if q else None
            if route=='auth/me' and verb=='GET':
                return self.send(200,{'setup':not bool(db.rows('SELECT name FROM users LIMIT 1')),'user':u and u['user'],'role':u and u['role'],'csrf':u and u['csrf']})
            if route in ('auth/login','auth/setup') and verb=='POST':
                with authlock:
                    now=time.time()
                    while failed and failed[0]<now-60:failed.popleft()
                    need(len(failed)<12,'Thử lại sau một phút.',429);failed.append(now)
                    name=d['name'];pw=d['password']
                    with db.tx() as c:
                        if route=='auth/setup':
                            tk=db.ROOT/'setup-token'
                            need(not c.execute('SELECT name FROM users').fetchone() and tk.is_file() and time.time()-tk.stat().st_mtime<86400 and hmac.compare_digest(tk.read_text(),str(d.get('token',''))),'Mã thiết lập sai, hết hạn hoặc đã dùng.',403)
                            db.newuser(c,name,pw)
                        else:
                            usr=c.execute('SELECT * FROM users WHERE name=?',(name,)).fetchone()
                            need(usr and db.verify(usr,pw),'Sai tài khoản hoặc mật khẩu.',401)
                        token=secrets.token_urlsafe(32);csrf=secrets.token_urlsafe(24)
                        c.execute('DELETE FROM sessions WHERE expires<?',(now,))
                        c.execute('INSERT INTO sessions VALUES(?,?,?,?)',(digest(token.encode()),name,csrf,now+8*3600));db.audit(c,name,route)
                    if route=='auth/setup':tk.unlink(missing_ok=True)
                    failed.pop()
                    self.cookie_out='sid='+token+'; HttpOnly; SameSite=Strict; Path=/; Max-Age=28800'+('; Secure' if os.environ.get('COOKIE_SECURE')=='true' else '')
                return self.send(200,{'csrf':csrf})
            need(u,'Đăng nhập để tiếp tục.',401)
            if verb=='GET' and parts[0]=='downloads':
                if len(parts)==1:
                    return self.send(200,{name:path.stat().st_size for name,path in decrypt_tools().items()})
                return self.download_tool(route[len('downloads/'):])
            if verb!='GET':need(hmac.compare_digest(self.headers.get('X-CSRF-Token',''),u['csrf']),'Sai mã CSRF.',403)
            def admin():need(u['role']=='admin','Cần quyền quản trị.',403)
            def operator():need(u['role'] in ('admin','operator'),'Cần quyền vận hành.',403)
            def allowed(job):
                return u['role']=='admin' or bool(job and db.rows('SELECT 1 FROM grants WHERE user=? AND job=?',u['user'],job))
            def reconfirm():
                admin();usr=db.rows('SELECT * FROM users WHERE name=?',u['user'])[0];need(db.verify(usr,d.get('password')),'Cần xác thực lại.',403)
            if verb!='GET':
                with db.tx() as c:db.audit(c,u['user'],verb+' '+route[:180])
            result=None;status=200
            if route=='auth/logout' and verb=='POST':
                with db.tx() as c:c.execute('DELETE FROM sessions WHERE id=?',(sid,))
                self.cookie_out='sid=; HttpOnly; Path=/; Max-Age=0';result=True
            elif route=='auth/change-password' and verb=='POST':
                with db.tx() as c:
                    usr=c.execute('SELECT * FROM users WHERE name=?',(u['user'],)).fetchone()
                    need(db.verify(usr,d.get('old')),'Sai mật khẩu.',403);db.password(d['new'])
                    salt=secrets.token_hex(32)
                    c.execute('UPDATE users SET hash=?,salt=?,legacy=0 WHERE name=?',(db.pw_hash(d['new'],salt),salt,u['user']))
                    c.execute('DELETE FROM sessions WHERE user=?',(u['user'],));result=True
            elif route=='users' and verb in ('POST','GET'):
                admin()
                if verb=='POST':
                    with db.tx() as c:db.newuser(c,d['name'],d['password'],d['role'])
                result=db.rows('SELECT name,role FROM users ORDER BY name')
            elif len(parts)==2 and parts[0]=='users' and verb=='PATCH':
                admin();name=ident(parts[1]);need(d.get('role') in ('admin','operator','viewer'),'Vai trò không hợp lệ.')
                need(name!=u['user'],'Không tự thay đổi vai trò hiện tại.')
                with db.tx() as c:
                    need(c.execute('UPDATE users SET role=? WHERE name=?',(d['role'],name)).rowcount,'Không tìm thấy tài khoản.')
                    c.execute('DELETE FROM grants WHERE user=?',(name,))
                    for j in set(d.get('jobs',[])):
                        need(c.execute('SELECT id FROM jobs WHERE id=?',(ident(j),)).fetchone(),'Tác vụ không tồn tại.')
                        c.execute('INSERT INTO grants VALUES(?,?)',(name,j))
                    c.execute('DELETE FROM sessions WHERE user=?',(name,))
                result=True
            elif route=='auth/sessions' and verb=='GET':
                result=db.rows('SELECT id,expires FROM sessions WHERE user=? ORDER BY expires DESC',u['user'])
            elif len(parts)==3 and parts[:2]==['auth','sessions'] and verb=='DELETE':
                with db.tx() as c:c.execute('DELETE FROM sessions WHERE user=? AND id=?',(u['user'],parts[2]))
                result=True
            elif route=='alerts' and verb=='GET':admin();result=db.rows('SELECT * FROM alerts ORDER BY updated DESC LIMIT 100')
            elif route=='audit' and verb=='GET':admin();result=db.rows('SELECT * FROM audit ORDER BY seq DESC LIMIT 200')
            elif route=='notifications/test' and verb=='POST':
                admin();result={'sent_channels':monitor.send('Rclone Backup V2 · kiểm tra thông báo')}
            elif route=='system/version' and verb=='GET':result={'version':'2-dev','host':db.rows("SELECT v FROM meta WHERE k='host'")[0]['v']}
            elif route=='dashboard/activity' and verb=='GET':
                result=activity_week(u,parse_qs(p.query).get('tz',['UTC'])[0])
            elif route=='system/health' and verb=='GET':
                admin();result=rpc('diagnostics');result['sqlite_schema']=db.rows('PRAGMA user_version')[0]['user_version']
            elif route=='system/backup-sqlite' and verb=='POST':
                reconfirm()
                filename='recovery-'+uuid.uuid4().hex+'.sqlite'
                db.consistent_backup(db.ROOT/filename)
                result={'file':filename,'integrity_check':'ok'}
            elif route=='schedule/preview' and verb=='POST':
                admin();result=timing.upcoming(d)
            elif route in ('catalog/containers','providers','remotes') and verb=='GET':
                admin();result=rpc({'catalog/containers':'catalog','providers':'types','remotes':'remotes'}[route])
            elif route=='remotes/gateway' and verb=='GET':admin();result=rpc('gateway')
            elif route=='paths/browse' and verb=='POST':admin();result=rpc('browse',d)
            elif route=='catalog/sources' and verb=='GET':admin();result=rpc('sources')
            elif route=='stop-permissions' and verb=='GET':
                admin();result=rpc('permissions')
            elif len(parts)==3 and parts[0]=='stop-permissions' and parts[2] in ('grant','revoke') and verb=='POST':
                reconfirm()
                result=rpc('set-permission',{'id':parts[1],'allow':parts[2]=='grant'})
            elif route=='paths/size' and verb=='POST':admin();result=rpc('size',d)
            elif route=='paths/mkdir' and verb=='POST':admin();result=rpc('mkdir',d)
            elif route=='catalog/databases' and verb=='GET':admin();result=rpc('databases')
            elif route=='database-profiles' and verb=='POST':reconfirm();result=rpc('database-profile',dict(d,password=d.get('db_password','')))
            elif route=='catalog/restore-profiles' and verb=='GET':admin();result=rpc('restore-profiles')
            elif route=='keys' and verb=='GET':admin();result=rpc('keys-list')
            elif route=='keys/7z' and verb=='GET':admin();result=rpc('seven-list')
            elif route=='keys/7z' and verb=='POST':
                admin()
                result={'key_id':rpc('seven-create',{'passphrase':d.get('passphrase')})}
            elif route=='keys' and verb=='POST':admin();result={'key_id':rpc('keys-new')}
            elif route=='keys/identities' and verb=='GET':admin();result=rpc('keys-identities')
            elif route=='keys/identity' and verb=='POST':admin();result=rpc('keys-identity',dict(d,name=ident(d['name'])))
            elif route=='keys/passphrase' and verb=='POST':admin();result=rpc('keys-passphrase',dict(passphrase=d['passphrase']))
            elif route=='keys/signing' and verb=='GET':
                admin();result=dict(rpc('trust-local'),host_id=db.rows("SELECT v FROM meta WHERE k='host'")[0]['v'])
            elif route=='keys/trust' and verb=='POST':reconfirm();result=rpc('trust-add',d)
            elif route=='keys/rotate' and verb=='POST':
                reconfirm();result=rpc('keys-rotate');result['note']='Khóa cũ vẫn dùng để giải mã bản cũ; chỉ tác vụ mới sẽ dùng khóa mới.'
            elif route=='keys/retire' and verb=='POST':
                reconfirm();kid=ident(d['key_id'])
                using=db.rows("SELECT id FROM jobs WHERE body LIKE ?",'%"archive_key":"'+kid+'"%')
                need(not using,'Không thể ngừng khóa còn đang dùng bởi tác vụ: '+', '.join(r['id'] for r in using))
                result=rpc('keys-retire',d)
            elif route=='remotes' and verb=='POST':admin();result=rpc('configure',d)
            elif route=='remotes/probe-inline' and verb=='POST':admin();result=rpc('probe-inline',d)
            elif len(parts)==3 and parts[0]=='remotes' and parts[2]=='probe' and verb=='POST':admin();result=rpc('probe',dict(d,name=parts[1]))
            elif len(parts)==3 and parts[0]=='jobs' and parts[2] in ('maintenance','verify'):
                admin();jid=ident(parts[1]);key='maintenance:'+jid
                jobs=db.rows('SELECT body FROM jobs WHERE id=?',jid);need(jobs,'Không có tác vụ.',404)
                rows=db.rows('SELECT v FROM meta WHERE k=?',key)
                conf=json.loads(rows[0]['v']) if rows else dict(interval_hours=0,partial_hours=0,quarantine_days=0,next=0)
                if parts[2]=='maintenance' and verb=='GET':result=conf
                elif parts[2]=='maintenance' and verb=='POST':
                    reconfirm()
                    conf={k:d.get(k,0) for k in ('interval_hours','partial_hours','quarantine_days')}
                    for k,v in conf.items():need(type(v) is int and 0<=v<=(3650 if k=='quarantine_days' else 8760),'Giá trị bảo trì không hợp lệ.')
                    conf['next']=int(time.time()//60)
                    with db.tx() as c:c.execute('INSERT OR REPLACE INTO meta VALUES(?,?)',(key,dump(conf)))
                    result=conf
                elif parts[2]=='verify' and verb=='POST':
                    with db.tx() as c:rid=db.queue(c,'maintenance',{'job':json.loads(jobs[0]['body']),'policy':dict(conf,partial_hours=0,quarantine_days=0)},uuid.uuid4().hex,jid)
                    status=202;result={'id':rid}
                else:raise Problem('Không hỗ trợ.',405)
            elif route=='jobs' and verb=='GET':result=[dict(json.loads(j['body']),version=j['version'],enabled=bool(j['enabled'])) for j in db.rows('SELECT * FROM jobs') if allowed(j['id'])]
            elif (route=='jobs' and verb=='POST') or (len(parts)==2 and parts[0]=='jobs' and verb=='PATCH'):
                admin();j=sanitize_job(d);jid=uuid.uuid4().hex if verb=='POST' else ident(parts[1]);j['id']=jid
                if j['retention'].get('local') or j['retention'].get('cloud'):
                    need(d.get('password'),'Bật chính sách giữ bản cần nhập "Mật khẩu quản trị khi bật xóa" trong mục tự động giữ bản.',403);reconfirm()
                rpc('validate',j);enabled=bool(d.get('enabled') and (j['time'] or j['schedule']=='cron'))
                j['enabled_at']=time.time();j['rpo_hours']=int(d.get('rpo_hours',48))
                need(1<=j['rpo_hours']<=8760,'RPO phải từ 1 đến 8760 giờ.')
                last=str(int(time.time()//60))
                with db.tx() as c:
                    if verb=='POST':c.execute('INSERT INTO jobs(id,body,enabled,last) VALUES(?,?,?,?)',(jid,dump(j),enabled,last))
                    else:need(c.execute('UPDATE jobs SET body=?,enabled=?,last=?,version=version+1 WHERE id=? AND version=?',(dump(j),enabled,last,jid,d['version'])).rowcount,'Tác vụ đã thay đổi.',409)
                result={'id':jid}
            elif len(parts)==2 and parts[0]=='jobs' and verb=='DELETE':
                admin()
                with db.tx() as c:c.execute('DELETE FROM jobs WHERE id=?',(parts[1],));result=True
            elif len(parts)==3 and parts[0]=='jobs' and parts[2]=='runs' and verb=='POST':
                operator();q=db.rows('SELECT body FROM jobs WHERE id=?',parts[1]);need(q,'Không có tác vụ.',404)
                need(allowed(parts[1]),'Không được cấp tác vụ này.',403)
                key=self.headers.get('Idempotency-Key') or uuid.uuid4().hex
                with db.tx() as c:rid=db.queue(c,'backup',{'job':json.loads(q[0]['body'])},u['user']+':'+ident(key),parts[1])
                status=202;result={'id':rid}
            elif route=='runs' and verb=='GET':result=[runinfo(r) for r in db.rows('SELECT * FROM runs ORDER BY created DESC LIMIT 150') if allowed(r['job'])]
            elif len(parts)>=2 and parts[0]=='runs':
                q=db.rows('SELECT * FROM runs WHERE id=?',parts[1]);need(q,'Không có phiên.',404);r=q[0]
                need(allowed(r['job']),'Không được cấp tác vụ này.',403)
                if len(parts)==2 and verb=='GET':result=runinfo(r)
                elif parts[2:]==['events'] and verb=='GET':
                    after=int(self.headers.get('Last-Event-ID') or parse_qs(p.query).get('after',[0])[0])
                    if 'text/event-stream' in self.headers.get('Accept',''):
                        return self.events_stream(r['id'],after,sid,r['job'])
                    result=db.rows('SELECT * FROM events WHERE run=? AND seq>? ORDER BY seq LIMIT 200',r['id'],after)
                elif parts[2:]==['cancel'] and verb=='POST':
                    operator()
                    with db.tx() as c:c.execute("UPDATE runs SET state=CASE WHEN state='queued' THEN 'cancelled' ELSE 'cancel_requested' END WHERE id=? AND state IN ('running','queued')",(parts[1],))
                    result=True
                elif parts[2:]==['retry'] and verb=='POST':
                    operator();need(r['kind']=='backup' and r['state'] in ('partial','failed','interrupted','cancelled'),'Không thể thử lại.')
                    payload=json.loads(r['payload'])
                    if json.loads(r['detail']).get('local'):payload.setdefault('source_run',r['id'])
                    with db.tx() as c:rid=db.queue(c,'backup',payload,uuid.uuid4().hex,r['job'])
                    status=202;result={'id':rid}
                elif parts[2:]==['reconcile'] and verb=='POST':
                    reconfirm();need(r['state']=='recovery_required' and d.get('acknowledged') is True,'Cần xác nhận đã đối soát.')
                    with db.tx() as c:
                        db.record(c,r['id'],'interrupted',{'message':'Quản trị viên đã đối soát tài nguyên.'})
                        c.execute('DELETE FROM resources_locked WHERE run=?',(r['id'],))
                    result=True
                elif parts[2:]==['copies'] and verb=='GET':result=db.rows('SELECT * FROM run_copies WHERE run=?',r['id'])
                else:raise Problem('Không tìm thấy.',404)
            elif route=='repositories/scan' and verb=='POST':admin();result=rpc('scan',d)
            elif route=='copies/pin' and verb=='POST':admin();result=rpc('pin',d)
            elif route=='retention/quarantine' and verb=='GET':admin();result=rpc('quarantine-list')
            elif route=='retention/quarantine/return' and verb=='POST':
                reconfirm();result=rpc('quarantine-return',d)
            elif route=='retention/preview' and verb=='POST':
                admin();jobs=db.rows('SELECT body FROM jobs WHERE id=?',d['job_id']);need(jobs,'Không tìm thấy tác vụ.')
                rd={**d,'job':json.loads(jobs[0]['body']),'host':db.rows("SELECT v FROM meta WHERE k='host'")[0]['v']}
                evaluation=rpc('retention-preview',rd);pid=secrets.token_hex(20)
                with db.tx() as c:c.execute('INSERT INTO plans VALUES(?,?,?,?)',('ret-'+pid,u['user'],time.time()+600,dump(dict(rd,digest=evaluation['digest']))))
                result=dict(evaluation,plan_id=pid)
            elif route=='retention/apply' and verb=='POST':
                reconfirm()
                with db.tx() as c:
                    pid='ret-'+d['plan_id'];row=c.execute('SELECT body FROM plans WHERE id=? AND user=? AND expires>?',(pid,u['user'],time.time())).fetchone()
                    need(row,'Kế hoạch hết hạn.',409);rd=json.loads(row[0]);need(rd['digest']==d['digest'],'Sai kế hoạch.',409);c.execute('DELETE FROM plans WHERE id=?',(pid,))
                result=rpc('retention-apply',rd)
            elif route=='restores/preview' and verb=='POST':
                admin();plan=rpc('preview',d);pid=secrets.token_hex(20)
                with db.tx() as c:c.execute('INSERT INTO plans VALUES(?,?,?,?)',(pid,u['user'],time.time()+600,dump(plan)))
                result=dict(plan,plan_id=pid)
            elif route=='restores/apply' and verb=='POST':
                admin()
                header=self.headers.get('Idempotency-Key')
                request='restore:'+u['user']+':'+ident(header) if header else uuid.uuid4().hex
                with db.tx() as c:
                    previous=c.execute('SELECT id,payload FROM runs WHERE request=?',(request,)).fetchone()
                    if previous:
                        saved=json.loads(previous['payload'])
                        need(saved['plan_id']==d['plan_id'] and saved['plan']['hash']==d['hash'],'Khóa đã dùng với kế hoạch khác.',409)
                        return self.send(202,{'id':previous['id']})
                    pl=c.execute('SELECT * FROM plans WHERE id=? AND user=? AND expires>?',(d['plan_id'],u['user'],time.time())).fetchone();need(pl,'Kế hoạch hết hạn hoặc đã dùng.',409)
                    plan=json.loads(pl['body']);need(plan['hash']==d['hash'],'Kế hoạch không khớp.',409)
                    need(not plan.get('coverage',{}).get('omitted_count') or d.get('accept_omissions') is True,'Cần xác nhận bản sao có mục loại trừ.')
                    plan['accept_omissions']=d.get('accept_omissions') is True
                    if plan.get('mode','new')!='new' or plan.get('database') or plan.get('volume_index'):reconfirm()
                    rid=db.queue(c,'restore',{'plan':plan,'plan_id':pl['id']},request);c.execute('DELETE FROM plans WHERE id=?',(pl['id'],))
                status=202;result={'id':rid}
            elif route in ('config/export','config/import/preview','config/import/apply') and verb=='POST':
                reconfirm();result=rpc('export' if route=='config/export' else 'import',dict(password=d['passphrase'],bundle=d.get('bundle'),apply=route.endswith('/apply')))
            else:raise Problem('Không tìm thấy.',404)
            self.send(status,result)
        except Exception as e:
            if isinstance(e,(BrokenPipeError,ConnectionResetError)):return
            self.send(getattr(e,'status',400),{'error':str(e) if isinstance(e,Problem) else 'Dữ liệu không hợp lệ hoặc lỗi '+type(e).__name__})
    do_GET=do_POST=do_PATCH=do_DELETE=handle_request
if __name__=='__main__':
    db.init()
    threading.Thread(target=schedule,daemon=True).start()
    threading.Thread(target=monitor.loop,daemon=True).start()
    http.server.ThreadingHTTPServer(('0.0.0.0',8788),API).serve_forever()
