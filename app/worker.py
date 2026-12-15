import os, socketserver, threading, time
from pathlib import Path
from common import *
import engine, remotes, retention, restore_target, processes, quarantine
import source_paths
import file_policy

sock='/rpc/worker.sock'
states=Path('/vault/runs');states.mkdir(exist_ok=True)
gate=threading.Lock()
cancel=threading.Event()
current=None
def reconcile_worker():
    for p in states.glob('*.json'):
        row=json.loads(p.read_text())
        if row.get('status')=='running':
            stage=row.get('stage')
            state='recovery_required' if stage in ('database','volume','switch') else 'partial' if row.get('local') else 'interrupted'
            row.update(status=state,message='Worker đã khởi động lại ở bước '+str(stage));atom(p,dump(row))

def validate(j):
    file_policy.normalize(j.get('filesystem',{}))
    if j.get('archive_public'):engine.archive_crypto.recipient_bytes(j['archive_public']);need(not j.get('archive_key'),'Chỉ chọn một kiểu mã hóa (khóa archive hoặc khóa công khai).')
    if j.get('archive_key'):engine.archive_crypto.rawkey(j['archive_key'])
    need(isinstance(j.get('name'),str) and 0<len(j['name'])<=80,'Tên tác vụ không hợp lệ.')
    need(isinstance(j.get('sources'),list) and 0<len(j['sources'])<=64,'Cần chọn nguồn.')
    for s in j['sources']:
        need(s['kind'] in ('directory','volume','container','container_name','database','compose','project') and s.get('consistency','live') in ('live','prepared','stop','dump'),'Chế độ chưa hỗ trợ.')
        if s.get('consistency')=='stop':
            need(s['kind']=='container' and Path('/control/controller.sock').is_socket(),'Stop cần controller và container ID.')
        if s['kind']=='volume':source_paths.volume(s['ref'])
        elif s['kind'] in ('directory','compose','project'):rel(s['ref'])
        else:ident(s['ref'])
    rel(j['folder']);rel(j.get('cloud',''));n=j.get('remote','')
    if n:need(n in remotes.read(),'Không tìm thấy remote.')
    need(type(j['transfers'])==int and 1<=j['transfers']<=32 and type(j['limit'])==int and 0<=j['limit']<=1000000,'Giới hạn truyền không hợp lệ.')
    need(not j.get('time') or re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d',j['time']),'Giờ chạy không hợp lệ.')
    engine.srcs(j)
    stops=[s['ref'] for s in j['sources'] if s.get('consistency')=='stop']
    if stops:engine.control.req('check-stop',{'ids':stops})
    pol=j.get('retention',{})
    need(isinstance(pol,dict) and all(type(pol.get(k,False))==bool for k in ('local','cloud')),'Chính sách không hợp lệ.')
    need(all(type(pol.get(k,1))==int and 0<=pol.get(k,1)<=500 for k in ('keep_last','keep_weekly','keep_monthly','min_verified','max_delete')),'Giá trị chính sách không hợp lệ.')
    return True
def execute(d,p,row):
    global current
    def update(**fields):
        row.update(fields);row['time']=time.time();atom(p,dump(row))
    def notify(stage,msg):
        update(stage=stage,message=msg,**({'local':msg} if stage=='local' else {}))
    def chk():need(not cancel.is_set(),'Đã hủy theo yêu cầu.')
    try:
        processes.thread.cancel=cancel
        if d['kind']=='backup':
            validate(d['job'])
            result=engine.publish(d['job'],d.get('source_run') or d['id'],ident(d['host']),notify,chk,bool(d.get('source_run')),lambda coverage:update(coverage=coverage))
            policy=d['job'].get('retention',{})
            for which in ('local','cloud'):
                if policy.get(which) and result.get('coverage',{}).get('omitted_count'):
                    result['retention_'+which]='Tạm khóa xóa: bản mới có mục bị loại trừ.'
                elif policy.get(which):
                    try:
                        chk();rd=dict(policy,job=d['job'],host=d['host'],cloud=which=='cloud')
                        preview=retention.plan(rd)
                        if preview['allowed'] and preview['candidates']:
                            result['retention_'+which]=retention.apply(dict(rd,digest=preview['digest']))
                        else:result['retention_'+which]='Không xóa'
                    except Exception:result['retention_'+which]='Tạm khóa xóa. Kiểm tra lại kho và chính sách.'
        elif d['kind']=='maintenance':
            result=engine.maintenance.run(d,notify,chk)
            if result['errors']:
                update(status='failed',result=result,message='Xác minh kho phát hiện bản lỗi.')
                return
        else:
            result=engine.restore(d['plan'],d['id'],notify,chk)
            if not d['plan'].get('database') and not result.get('coverage',{}).get('omitted_count'):
                retention.verified_restore(d['plan']['ref'],d['plan']['hash'])
        omitted=result.get('coverage',{}).get('omitted_count',0)
        update(status='succeeded',result=result,message=f'Hoàn tất có cảnh báo: {omitted} mục bị loại trừ.' if omitted else 'Hoàn tất')
    except Exception as e:
        update(status='recovery_required' if 'RECOVERY_REQUIRED' in str(e) else 'cancelled' if cancel.is_set() else 'partial' if row.get('local') else 'failed',message=str(e) if isinstance(e,Problem) else 'Lỗi xử lý '+type(e).__name__,**({'error':e.detail} if isinstance(e,file_policy.EntryProblem) else {}))
    finally:processes.thread.cancel=None;current=None;gate.release()
def call(action,d):
    global current
    if action=='health':return {'ready':True}
    if action=='diagnostics':
        import shutil
        paths=('/backups','/restore','/tmp')
        catalog_file=Path('/catalog/list.json')
        age=round(time.time()-catalog_file.stat().st_mtime) if catalog_file.exists() else None
        return {'catalog_age_seconds':age,'catalog_ready':age is not None and age<45,
                'controller':Path('/control/controller.sock').is_socket(),'active_run':current,
                'free_bytes':{p:shutil.disk_usage(p).free for p in paths},
                'clients':{p:bool(shutil.which(p)) for p in ('rclone','pg_restore','mariadb','redis-server')}}
    if action in ('start','status','cancel'):
        rid=ident(d['id']);p=states/(rid+'.json')
        if action=='cancel':
            if current==rid:cancel.set()
            return True
        if p.exists():return json.loads(p.read_text())
        if action=='status':return None
        need(gate.acquire(False),'Worker đang bận.',409)
        cancel.clear();current=rid;row=dict(status='running',stage='start',time=time.time(),message='Chuẩn bị')
        try:atom(p,dump(row));threading.Thread(target=execute,args=(d,p,row),daemon=True).start()
        except BaseException:current=None;gate.release();raise
        return row
    if action=='catalog':return engine.catalog()
    if action in ('permissions','set-permission'):
        connected=Path(engine.control.SOCK).is_socket()
        if action=='permissions':
            return {'connected':connected,'items':engine.control.req(action,{}) if connected else []}
        need(connected,'Chưa bật Controller.')
        return engine.control.req(action,d)
    if action=='sources':
        try:items,error=engine.catalog(),''
        except Problem as exc:items,error=[],str(exc)
        return source_paths.inventory(items,error,engine.dbtools.info())
    if action=='databases':return engine.dbtools.info()
    if action=='restore-profiles':return engine.dbrestore.choices()
    if action=='remotes':return remotes.public()
    if action=='types':return {k:v[0].split() for k,v in remotes.ALLOW.items()}
    if action=='gateway':return remotes.gateway_status()
    with gate:
        if action=='size':
            need(d['kind'] in ('container','project','directory','volume'),'Không thể đo nguồn này.')
            items=engine.srcs({'sources':[{'kind':d['kind'],'ref':d['ref']}]})
            return source_paths.measure(items,d.get('filesystem',{}))
        if action=='mkdir':
            folder=rel(d['folder'],False)
            need(all(not s.startswith('.') and s!='rclone-backup' for s in folder.split('/')),'Không tạo trong thư mục ẩn hoặc kho nội bộ.')
            need(d['kind'] in ('backups','cloud'),'Chỉ tạo thư mục ở nơi lưu.')
            if d['kind']=='cloud':
                n=d['remote']
                with remotes.config(n) as (typ,rc):rc('mkdir',remotes.target(n,typ,folder),timeout=60)
            else:child('/backups',folder,True)
            return folder
        if action=='validate':return validate(d)
        if action=='database-profile':return engine.dbtools.save_profile(d)
        if action=='keys-list':return sorted(engine.archive_crypto.keys())
        if action=='seven-list':return sorted(engine.archive_crypto.seven_passwords())
        if action=='seven-create':return engine.archive_crypto.create_seven(d['passphrase'])
        if action=='keys-new':return engine.archive_crypto.create()
        if action=='keys-passphrase':return engine.archive_crypto.create_from_passphrase(d['passphrase'])
        if action=='keys-identities':return engine.archive_crypto.public_list()
        if action=='keys-identity':return engine.archive_crypto.create_identity(d['name'])
        if action=='keys-rotate':return engine.archive_crypto.rotate_keys()
        if action=='keys-retire':return engine.archive_crypto.retire_key(d['key_id'])
        if action=='trust-local':
            p=Path('/keys/manifest.pub')
            need(p.exists(),'Hãy tạo bản sao đầu tiên để cấp khóa ký.')
            key=p.read_text().strip()
            return {'public_key':key,'fingerprint':digest(engine.base64.b64decode(key))}
        if action=='trust-add':
            host=ident(d['host_id'])
            raw=engine.base64.b64decode(d['public_key'],validate=True)
            need(len(raw)==32 and digest(raw)==d['fingerprint'],'Fingerprint không khớp.')
            path=child('/vault','trust',True)/host
            need(not path.exists() or path.read_text()==d['public_key'],'Đã ghim khóa khác cho máy này.',409)
            atom(path,d['public_key']);return {'host_id':host,'fingerprint':digest(raw)}
        if action=='configure':remotes.configure(d);return True
        if action=='probe':return remotes.probe(d)
        if action=='probe-inline':return remotes.probe_values(d)
        if action=='browse':
            folder=rel(d.get('folder',''));kind=d['kind']
            if kind=='cloud':
                n=d['remote']
                with remotes.config(n) as (typ,rc):return rc('lsf',remotes.target(n,typ,folder),'--dirs-only','--max-depth','1').decode().rstrip('\n').splitlines()
            need(kind in ('sources','backups','projects','volumes'),'Loại đường dẫn không hợp lệ.')
            if kind=='volumes' and not folder:return source_paths.volumes()
            if kind=='volumes':source_paths.volume(folder.split('/')[0])
            path=child(*source_paths.project(folder)) if kind=='projects' else child('/'+kind,folder)
            need(path.is_dir(),'Thư mục không còn tồn tại.')
            return sorted(p.name for p in path.iterdir() if not p.name.startswith('.') and not p.is_symlink() and p.is_dir())
        if action=='scan':return engine.scan(d)
        if action=='retention-preview':return retention.plan(d)
        if action=='quarantine-list':return quarantine.records()
        if action=='quarantine-return':return quarantine.put_back(d['receipt'])
        if action=='retention-apply':return retention.apply(d)
        if action=='pin':return retention.pinned(d['ref'],d['value'])
        if action=='preview':
            target=ident(d['target']);mode=d.get('mode','new');before=restore_target.snapshot(child('/restore',target))
            need((mode=='new' and before is None) or (mode in ('merge','replace') and before),'Đích không phù hợp với chế độ.')
            m,h=engine.fetch_info(d['ref'])
            plan=dict(target=target,mode=mode,before=before,ref=d['ref'],hash=h,run_id=m['run_id'],artifacts=[{k:a[k] for k in ['path','bytes','sha256']} for a in m['artifacts']])
            if d.get('db_profile'):
                need(mode=='new' and m.get('_trusted'),'Nạp database cần thư mục mới và chữ ký tin cậy.')
                sources=[s for s in m['sources'] if s.get('kind')=='database' and s['ref']==d.get('db_source')]
                need(len(sources)==1,'Chọn đúng tên profile database nguồn.')
                plan['database']=engine.dbrestore.preview(d['db_profile'],sources[0])
            plan['database_sources']=[s['ref'] for s in m.get('sources',[]) if s.get('kind')=='database']
            plan['files']=[dict(artifact=a['id'],entries=a.get('sample',[]),partial=a.get('sample_truncated','sample' not in a)) for a in m['artifacts']]
            plan['trusted_signature']=bool(m.get('_trusted'))
            plan['coverage']=file_policy.coverage(m)
            if before:
                conflicts=[]
                for index,artifact in enumerate(plan['files'],1):
                    parent=child('/restore',target)/('data-'+str(index))
                    for entry in artifact['entries']:
                        name=entry['path']
                        if name!='.' and child(parent,rel(name,False)).exists():
                            conflicts.append({'artifact':artifact['artifact'],'path':name})
                plan['sample_conflicts']=conflicts
            if d.get('volume_artifact'):
                need(mode=='new' and not plan.get('database') and m.get('_trusted') and Path('/control/controller.sock').is_socket(),'Tạo volume cần controller, bản tin cậy và đích mới.')
                ix=next((i for i,a in enumerate(m['artifacts'],1) if a['id']==d['volume_artifact']),None)
                need(ix,'Artifact không tồn tại.');plan['volume_index']=ix
            return plan
        if action=='export':return remotes.pack(d['password'])
        if action=='import':
            payload=remotes.pack(d['password'],d['bundle'])
            modern=payload.get('bundle_version')==2
            cfg=payload['remotes'] if modern else payload
            keys=payload['archive_keys'] if modern else {}
            need(isinstance(cfg,dict),'Gói sai định dạng.')
            for n,c in cfg.items():
                ident(n);need(c['type'] in remotes.ALLOW and set(c)<=set(remotes.ALLOW[c['type']][0].split())|{'type','shell_type','disable_hashcheck'},'Gói chứa tùy chọn bị cấm.')
                need(all(isinstance(v,str) and len(v)<8192 and not any(ord(x)<32 for x in v) for v in c.values()),'Cấu hình lỗi.')
                if c['type']=='sftp':need(c.get('shell_type')=='none' and c.get('disable_hashcheck')=='true','SFTP không hợp lệ.')
                if c['type']=='crypt':
                    base,sep,sub=c['remote'].partition(':');need(sep and base in cfg and cfg[base]['type']!='crypt','Crypt không hợp lệ.');rel(sub)
            if d.get('apply'):
                old=remotes.read();need(all(n not in old or old[n]==v for n,v in cfg.items()),'Không ghi đè remote hiện có.')
                engine.archive_crypto.install(keys)
                engine.archive_crypto.install_identities(payload.get('archive_identities',{}))
                engine.archive_crypto.install_seven(payload.get('seven_passwords',{}))
                remotes.write({**old,**cfg})
            return list(cfg)
    raise Problem('Thao tác không hợp lệ.',404)

class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        try:
            b=self.rfile.readline(1048577);need(len(b)<=1048576,'Yêu cầu quá lớn.')
            q=json.loads(b);answer={'ok':call(q['action'],q['data'])}
        except Exception as e:answer={'error':str(e) if isinstance(e,Problem) else 'Worker không thể xử lý: '+type(e).__name__,'status':getattr(e,'status',422)}
        self.wfile.write(dump(answer).encode()+b'\n')
class Service(socketserver.ThreadingUnixStreamServer):daemon_threads=True
if __name__=='__main__':
    import fcntl
    owner=open('/vault/.worker-owner','ab')
    fcntl.flock(owner,fcntl.LOCK_EX|fcntl.LOCK_NB)
    reconcile_worker()
    Path(sock).unlink(missing_ok=True)
    with Service(sock,Handler) as server:
        os.chmod(sock,0o600);server.serve_forever()
