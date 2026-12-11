import contextlib, http.client, json, os, socket, socketserver, threading, time
from pathlib import Path
from common import *
STATE=Path('/control-state/paused.json')
SOCK='/control/controller.sock'
lock=threading.RLock()
class Docker(http.client.HTTPConnection):
    def connect(self):
        self.sock=socket.socket(socket.AF_UNIX);self.sock.settimeout(55);self.sock.connect('/var/run/docker.sock')
def docker(method,path,body=None):
    h=Docker('docker')
    try:
        h.request(method,path,body=dump(body) if body is not None else None,headers={'Content-Type':'application/json'});r=h.getresponse();raw=r.read()
        need(r.status in (200,201,204,304),'Docker từ chối thao tác '+str(r.status))
        return json.loads(raw) if raw else None
    finally:h.close()
def inspect_container(cid):
    need(isinstance(cid,str) and re.fullmatch('[0-9a-f]{64}',cid),'Container ID không hợp lệ.')
    return docker('GET','/containers/'+cid+'/json')

def internal(labels):
    project=os.environ.get('INTERNAL_PROJECT')
    return labels.get('backup.internal')=='true' or bool(project and labels.get('com.docker.compose.project')==project)

def read_policy():
    path=STATE.parent/'web-permissions.json'
    overrides=json.loads(path.read_text()) if path.exists() else {}
    path=STATE.parent/'approved.json'
    approved=None
    if path.exists():
        approved=json.loads(path.read_text())
        need(isinstance(approved,list),'Danh sách ID được duyệt không hợp lệ.')
    need(isinstance(overrides,dict) and all(type(v) is bool for v in overrides.values()),'Tệp quyền WebUI không hợp lệ.')
    return overrides,approved

def permission(cid,labels,overrides,approved):
    blocked=approved is not None and cid not in approved
    labeled=labels.get('backup.v2.allow-stop')=='true'
    return dict(allowed=not blocked and overrides.get(cid,labeled),blocked=blocked,
                source='web' if cid in overrides else 'label' if labeled else 'default')

def permitted_targets(ids):
    overrides,approved=read_policy()
    targets={}
    for cid in ids:
        item=inspect_container(cid)
        labels=item['Config'].get('Labels') or {}
        need(not internal(labels) and permission(cid,labels,overrides,approved)['allowed'],
             'Container '+item['Name'].lstrip('/')+' chưa được cấp quyền dừng. Kiểm tra Quản trị → Quyền dừng container.')
        targets[cid]=item
    return targets

def list_permissions():
    overrides,approved=read_policy()
    items=[]
    for item in docker('GET','/containers/json?all=1'):
        labels=item.get('Labels') or {}
        if internal(labels):continue
        cid=item['Id']
        items.append(dict(id=cid,name=item['Names'][0].lstrip('/'),**permission(cid,labels,overrides,approved)))
    return sorted(items,key=lambda item:item['name'])

def set_permission(cid,allow):
    need(type(allow) is bool,'Giá trị quyền không hợp lệ.')
    item=inspect_container(cid)
    labels=item['Config'].get('Labels') or {}
    need(not internal(labels),'Container nội bộ của D2F-Sync.')
    overrides,approved=read_policy()
    need(not allow or approved is None or cid in approved,'ID nằm ngoài danh sách được duyệt trên máy chủ.')
    overrides[cid]=allow
    atom(STATE.parent/'web-permissions.json',dump(overrides))
    return permission(cid,labels,overrides,approved)
def release():
    if not STATE.exists():return
    rec=json.loads(STATE.read_text());pending=[]
    for cid in reversed(rec['restart']):
        try:
            c=inspect_container(cid)
            if not c['State']['Running']:docker('POST','/containers/'+cid+'/start')
        except Exception:pending.append(cid)
    if pending:
        rec['restart']=list(reversed(pending));atom(STATE,dump(rec));raise Problem('Cần kiểm tra chạy lại dịch vụ.',503)
    STATE.unlink()
def ctl(action,d):
    with lock:
        if action=='health':return {'ready':True}
        if action=='permissions':return list_permissions()
        if action=='set-permission':return set_permission(d['id'],d['allow'])
        if action=='check-stop':
            permitted_targets(d['ids'])
            return True
        rid=ident(d['id'])
        if action=='provision':
            need(re.fullmatch('[0-9a-f]{32}',rid),'ID phục hồi không hợp lệ.')
            target=ident(d['target']);index=int(d['index']);need(1<=index<=512,'Artifact không hợp lệ.')
            local=child('/verified-exports',target)
            need((local/'restored-manifest.json').is_file() and child(local,'data-'+str(index)).is_dir(),'Thiếu bản đã khôi phục.')
            controller=docker('GET','/containers/'+socket.gethostname()+'/json')
            exports=next((m for m in controller['Mounts'] if m['Destination']=='/verified-exports'),None)
            need(exports and not exports['RW'],'Thiếu mount chỉ đọc cho dữ liệu đã xác minh.')
            sub=target+'/data-'+str(index)
            if exports['Type']=='bind':
                source_mount={'Type':'bind','Source':str(Path(exports['Source'])/sub)}
            else:
                need(exports['Type']=='volume','Kiểu mount xuất dữ liệu chưa hỗ trợ.')
                source_mount={'Type':'volume','Source':exports['Name'],'VolumeOptions':{'NoCopy':True,'Subpath':sub}}
            volume=docker('POST','/volumes/create',{'Driver':'local','Labels':{'backup.v2.restored':rid}})['Name']
            need(re.fullmatch('[0-9a-f]{64}',volume),'Docker không cấp tên volume ngẫu nhiên.')
            image=controller['Image']
            spec={'Image':image,'Entrypoint':['python3','/app/volume_copy.py'],'Cmd':[],
                  'Labels':{'backup.internal':'true','backup.v2.restore-run':rid},
                  'HostConfig':{'ReadonlyRootfs':True,'NetworkMode':'none','CapDrop':['ALL'],'SecurityOpt':['no-new-privileges:true'],
                  'PidsLimit':24,'Mounts':[dict(source_mount,Target='/verified',ReadOnly=True),
                  {'Type':'volume','Source':volume,'Target':'/output','VolumeOptions':{'NoCopy':True}}]}}
            helper=docker('POST','/containers/create',spec)['Id']
            try:
                docker('POST','/containers/'+helper+'/start')
                while True:
                    state=docker('GET','/containers/'+helper+'/json')['State']
                    if not state['Running']:break
                    time.sleep(.5)
                need(state['ExitCode']==0,'Sao chép sang volume lỗi. Volume được giữ để kiểm tra.')
            finally:docker('DELETE','/containers/'+helper)
            return {'volume':volume,'source_artifact':index}
        if action=='pause':
            need(not STATE.exists(),'Controller đang giữ một phiên.',409)
            ids=set(d['ids']);need(0<len(ids)<=64,'Danh sách container không hợp lệ.')
            targets=permitted_targets(ids)
            def roots(c):return [Path(m['Source']) for m in c.get('Mounts',[]) if m.get('Source') and m.get('Type') in ('volume','bind')]
            paths={p for c in targets.values() for p in roots(c)}
            for c in docker('GET','/containers/json'):
                if c['Id'] in ids:continue
                for m in c.get('Mounts',[]):
                    if m.get('RW') and m.get('Source'):
                        p=Path(m['Source'])
                        need(not any(p==v or v in p.parents or p in v.parents for v in paths),'Một container đang ghi chung nguồn chưa nằm trong nhóm dừng.')
            rec=dict(id=rid,restart=[],deadline=time.time()+90);atom(STATE,dump(rec))
            try:
                for cid in d['ids']:
                    c=targets[cid]
                    if c['State']['Running']:
                        rec['restart'].append(cid);atom(STATE,dump(rec))
                        docker('POST','/containers/'+cid+'/stop?t=30')
                rec['deadline']=time.time()+90;atom(STATE,dump(rec));return True
            except Exception:release();raise
        need(STATE.exists(),'Phiên dừng không còn hiệu lực.')
        rec=json.loads(STATE.read_text());need(rec['id']==rid,'Sai phiên.',409)
        if action=='renew':
            need(rec['deadline']>time.time(),'Quá thời gian giữ phiên.')
            rec['deadline']=time.time()+90;atom(STATE,dump(rec));return True
        if action=='release':release();return True
        raise Problem('Không hỗ trợ.')
def watchdog():
    while True:
        try:
            with lock:
                if STATE.exists() and json.loads(STATE.read_text())['deadline']<time.time():release()
        except Exception:print('Controller recovery required',flush=True)
        time.sleep(5)
class H(socketserver.StreamRequestHandler):
    def handle(self):
        try:
            r=json.loads(self.rfile.readline(16384));out={'ok':ctl(r['action'],r['data'])}
        except Exception as e:out={'error':str(e) if isinstance(e,Problem) else 'Controller không khả dụng.'}
        self.wfile.write(dump(out).encode()+b'\n')
def req(act,d):
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(180);s.connect(SOCK);s.sendall(dump({'action':act,'data':d}).encode()+b'\n')
        r=json.loads(s.makefile('rb').readline(8*1024*1024));need('ok' in r,r.get('error','Lỗi controller.'));return r['ok']
@contextlib.contextmanager
def paused(ids,rid):
    if not ids:yield lambda:None;return
    d=dict(ids=ids,id=rid);req('pause',d);stop=threading.Event();failed=threading.Event()
    def beat():
        while not stop.wait(12):
            try:req('renew',d)
            except Exception:failed.set();return
    t=threading.Thread(target=beat,daemon=True);t.start()
    def check():need(not failed.is_set(),'Mất quyền giữ trạng thái nhất quán.')
    try:yield check;check();req('renew',d)
    finally:
        stop.set();t.join(timeout=3)
        try:req('release',d)
        except Exception:raise Problem('RECOVERY_REQUIRED: kiểm tra controller và dịch vụ đã dừng.')
if __name__=='__main__':
    threading.Thread(target=watchdog,daemon=True).start()
    Path(SOCK).unlink(missing_ok=True)
    with socketserver.UnixStreamServer(SOCK,H) as srv:os.chmod(SOCK,0o600);srv.serve_forever()
