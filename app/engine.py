import control, dbtools, dbrestore, restore_target, archive_crypto, compose_recovery, platform, subprocess
import base64
import archive_io
import file_policy
import seven_archive
import source_paths
import maintenance
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey,Ed25519PublicKey
import collections, datetime, json, os, shutil, stat, tarfile, tempfile, time, uuid
from pathlib import Path
from common import *
from remotes import config, target

MAX_BYTES=int(os.environ.get('RESTORE_MAX_BYTES',100*1024**3))
MAX_FILES=int(os.environ.get('RESTORE_MAX_FILES',200000))
UTC=lambda:datetime.datetime.now(datetime.timezone.utc).isoformat()
def catalog():
    try:
        c=json.loads(Path('/catalog/list.json').read_text())
        need(time.time()-c['time']<45,'Danh mục Docker đã cũ.')
        return c['items']
    except FileNotFoundError:raise Problem('Chưa có danh mục Docker.')
def srcs(job):
    rows=[]
    def add(root,s,desc):
        p=child(root,s)
        need(p.exists() and (p.is_dir() or p.is_file()),'Nguồn không đọc được.')
        rows.append((p,desc))
    for s in job['sources']:
        k=s['kind'];ref=s['ref']
        if k=='database':
            need(ref in dbtools.profiles(),'Thiếu profile database.');rows.append((None,s))
        elif k=='compose':
            desc=compose_recovery.definition(child('/sources',rel(ref,False)))
            rows.append((None,dict(s,services=desc)))
        elif k=='directory':add('/sources',rel(ref),s)
        elif k=='project':
            root,sub=source_paths.project(ref)
            add(root,sub,s)
        elif k=='volume':add('/volumes',source_paths.volume(ref)+'/_data',s)
        elif k in ('container','container_name'):
            c=next((c for c in catalog() if c['id' if k=='container' else 'name']==ref),None)
            need(c and c['mounts'],'Container không còn tồn tại hoặc không có mount.')
            for m in c['mounts']:
                meta=dict(s,container=c['name'],service=c.get('service',''),image=c['image'],image_digest=c.get('image_digest',''),mount=m['Destination'])
                if m['Type']=='volume':add('/volumes',source_paths.volume(m['Name'])+'/_data',dict(meta,volume=m['Name']))
                elif m['Type']=='bind':
                    root,sub=source_paths.bind(m['Source'])
                    add(root,sub,meta)
                else:raise Problem('Loại mount chưa được hỗ trợ.')
        else:raise Problem('Loại nguồn chưa hỗ trợ.')
    need(rows,'Chọn ít nhất một nguồn.')
    return rows

def publish(job,rid,host,notify,check_cancel,reuse=False,report_coverage=lambda coverage:None):
    try:
        root=child('/backups',job['folder'],True)
    except PermissionError:
        raise Problem('Không ghi được vào BACKUP_ROOT. Worker chạy root nhưng thiếu CAP_DAC_OVERRIDE nên thư mục đích phải thuộc root. Chạy lại "sudo bash install.sh" hoặc: sudo chown root:root BACKUP_ROOT RESTORE_ROOT.')
    tail=f"rclone-backup/v2/{ident(host)}/jobs/{ident(job['id'])}/runs/{ident(rid)}"
    parent=child(root,tail.rsplit('/',1)[0],True);run=child(parent,rid)
    policy=file_policy.normalize(job.get('filesystem',{}))
    if not reuse:
        need(not run.exists(),'Phiên đã có dữ liệu.')
        tmp=child(parent,'.partial-'+rid)
        folder='/'.join(x for x in [job['folder'],tail.rsplit('/',1)[0],tmp.name] if x)
        local_receipt=maintenance.pending(host,job['id'],rid,folder)
        tmp.mkdir()
        scratch=[]
        try:
            sources=[];arts=[];seen={};start=UTC();kid=job.get('archive_key','');recipient=archive_crypto.recipient_bytes(job['archive_public']) if job.get('archive_public') else None
            if recipient is not None:kid=''
            if kid:archive_crypto.rawkey(kid)
            enc=bool(kid) or recipient is not None
            is_seven=bool(kid) and kid.startswith('z7-')
            inputs=srcs(job)
            check_cancel()
            free=shutil.disk_usage(tmp).free
            need(free>=16*1024**2,'Kho cục bộ còn dưới 16 MiB. Tạm hoãn sao lưu.')
            if any(s.get('consistency')=='stop' for _,s in inputs):
                need(not any(s['kind']=='database' for _,s in inputs),'Tách tác vụ dump khỏi nhóm cần dừng.')
                budget=16*1024**2
                for p in {p for p,_ in inputs if p is not None}:
                    for path in ([p] if p.is_file() else p.rglob('*')):
                        check_cancel()
                        st=path.lstat()
                        if stat.S_ISREG(st.st_mode):budget+=st.st_size+512
                need(free>=budget,'Không đủ dung lượng ước tính. Dịch vụ chưa bị dừng.')
            stop_ids=[s['ref'] for s in job['sources'] if s.get('consistency')=='stop']
            with control.paused(stop_ids,rid) as check_hold:
                for i,(p,source) in enumerate(inputs):
                    check_cancel();check_hold()
                    export_dir=None
                    if source['kind']=='compose':
                        export_dir=Path(tempfile.mkdtemp(prefix='compose-',dir=None if enc else tmp))
                        scratch.append(export_dir)
                        atom(export_dir/'deployment.json',dump(source['services']))
                        p=export_dir
                    if source['kind']=='database':
                        notify('dump','Đang xuất '+source['ref'])
                        export_dir=Path(tempfile.mkdtemp(prefix='.db-',dir=None if enc else tmp))
                        scratch.append(export_dir)
                        engine_name=dbtools.export(source['ref'],export_dir)
                        p=export_dir;source=dict(source,engine=engine_name,consistency='dump')
                    if str(p) not in seen:
                        notify('pack',f'Đóng gói {i+1}/{len(inputs)}')
                        a='data-'+str(i+1)
                        name=a+('.7z' if is_seven else '.tar.gz.enc' if enc else '.tar.gz')
                        file=tmp/name
                        def capture_check():
                            check_cancel();check_hold()
                        writer=seven_archive.writer(file,kid) if is_seven else archive_crypto.archive_writer(file,kid,recipient)
                        with writer as sink:
                            with tarfile.open(fileobj=sink,mode='w|gz',dereference=False) as tar:
                                try:stats=archive_io.capture(tar,p,capture_check,file_policy.for_source(policy,source))
                                except file_policy.EntryProblem as exc:raise exc.attach(source,i+1,len(inputs))
                        seen[str(p)]=a
                        stored=filehash(file)
                        arts.append(dict(id=a,path=name,bytes=file.stat().st_size,unpacked_bytes=stats['bytes'],file_count=stats['files'],sample=stats['sample'],sample_truncated=stats['truncated'],omissions=stats['omissions'],sha256=sink.plain.hexdigest() if enc else stored,stored_sha256=stored,key_id=kid,recipient=base64.b64encode(recipient).decode() if recipient is not None else '',format='7z' if is_seven else 'tar.gz'))
                    sources.append(dict(source,artifact_id=seen[str(p)],leaf=p.name if p.is_file() else ''))
                    if export_dir:shutil.rmtree(export_dir)
            m=dict(format_version=2,host_id=host,job_id=job['id'],job_name=job.get('name',''),local_folder=job.get('folder',''),cloud_folder=job.get('cloud',''),run_id=rid,started_at=start,captured_at=UTC(),sources=sources,artifacts=arts)
            m.update(app_version='2-dev',rclone_version=subprocess.check_output(['rclone','version'],text=True).splitlines()[0],source_arch=platform.machine(),encryption=({'local':'x25519+aes-256-gcm','recipient':base64.b64encode(recipient).decode()} if recipient is not None else ({'local':'aes-256-gcm','key_id':kid} if kid else {'local':'none'})),timestamp_utc=UTC(),metadata_policy='regular files and directories',filesystem_policy=policy)
            if is_seven:
                m['encryption']['local']='7z-aes256'
                for art in arts:
                    check_cancel()
                    notify('verify7z',art['path'])
                    with seven_archive.reader(tmp/art['path'],art,check_cancel):
                        pass
            raw=archive_crypto.wrap_manifest(m,kid,recipient)
            need(len(raw.encode())<=1048576,'Manifest vượt 1 MiB. Chia nhỏ tác vụ.')
            h=digest(raw.encode());atom(tmp/'manifest.json',raw);atom(tmp/'manifest.sha256',h+'\n')
            signer=Ed25519PrivateKey.from_private_bytes(secret_file('/keys/manifest.ed25519'))
            public=signer.public_key().public_bytes_raw()
            atom('/keys/manifest.pub',base64.b64encode(public))
            proof=dict(run_id=rid,sha256=h,signature=base64.b64encode(signer.sign(raw.encode())).decode(),key_id=digest(public))
            atom(tmp/'COMPLETE',dump(dict(proof,method='sha256-local')))
            check_cancel();tmp.rename(run)
            atom(run.parent.parent/'latest.json',dump(dict(run_id=rid,sha256=h,job_id=job['id'],job_name=job.get('name',''),local_folder=job.get('folder',''),cloud_folder=job.get('cloud',''))))
        finally:
            for export_dir in scratch:
                if export_dir.exists():shutil.rmtree(export_dir)
            if tmp.exists():shutil.rmtree(tmp)
            local_receipt.unlink(missing_ok=True)
    loc='/'.join(x for x in [job['folder'],tail] if x)
    notify('local',loc)
    if reuse:m,_=load_manifest(run)
    coverage=file_policy.coverage(m)
    report_coverage(coverage)
    n=job.get('remote')
    if not n:return {'local':loc,'coverage':coverage}
    cloud='/'.join(x for x in [job.get('cloud',''),tail] if x)
    with config(n) as (typ,rc):
        dst=target(n,typ,cloud)
        if not reuse:m,_=load_manifest(run)
        files=[a['path'] for a in m['artifacts']]+['manifest.json','manifest.sha256']
        cloud_receipt=maintenance.pending(host,job['id'],rid,cloud,n,files)
        for art in m['artifacts']:
            check_cancel();name=art['path'];p=child(run,name)
            need(filehash(p)==art.get('stored_sha256',art['sha256']),'Bản cục bộ không còn khớp.')
            notify('upload',name)
            opts=['--immutable','--transfers',str(job['transfers'])]
            if job['limit']:opts+=['--bwlimit',str(job['limit'])+'M']
            rc('copyto',str(p),dst+'/'+name,*opts)
        check_cancel();notify('verify','Đang đọc lại nội dung')
        rc('check',str(run),dst,'--download','--one-way','--exclude','/manifest*','--exclude','/COMPLETE')
        for name in ['manifest.json','manifest.sha256']:
            check_cancel();p=run/name;rc('copyto',str(p),dst+'/'+name,'--immutable')
            need(rc('cat',dst+'/'+name,'--count','1048577')==p.read_bytes(),'Metadata cloud không khớp.')
        check_cancel()
        proof=dump(dict(json.loads((run/'COMPLETE').read_bytes()),method='download')).encode()
        with tempfile.NamedTemporaryFile() as f:
            f.write(proof);f.flush()
            rc('copyto',f.name,dst+'/COMPLETE','--immutable')
        need(rc('cat',dst+'/COMPLETE','--count','4097')==proof,'Không xác minh được dấu hoàn tất.')
        cloud_receipt.unlink(missing_ok=True)
        try:rc('rcat',dst.rsplit('/runs/',1)[0]+'/latest.json',inp=dump(dict(run_id=rid,sha256=filehash(run/'manifest.json'),job_id=job['id'],job_name=job.get('name',''),local_folder=job.get('folder',''),cloud_folder=job.get('cloud',''))).encode())
        except Problem:pass
    return {'local':loc,'remote':n,'cloud':cloud,'coverage':coverage}

def parse_manifest(raw,proof):
    need(len(raw)<=1048576,'Manifest quá lớn.')
    m=archive_crypto.unwrap(json.loads(raw));v=m.get('format_version')
    if v==2:
        need(proof and len(proof)<=4096,'Không có COMPLETE hợp lệ.')
        c=json.loads(proof)
        need(c['run_id']==m['run_id'] and c['sha256']==digest(raw),'Dấu hoàn tất không khớp.')
        trusted=Path('/profiles')/('trusted-'+ident(m['host_id'])+'.pub')
        installed=Path('/vault/trust')/m['host_id']
        if not trusted.is_file() and installed.is_file():trusted=installed
        m['_trusted']=False
        local_key=Path('/keys/manifest.pub')
        if not trusted.is_file() and local_key.is_file() and c.get('key_id')==digest(base64.b64decode(local_key.read_bytes())):
            trusted=local_key
        if trusted.is_file():
            try:Ed25519PublicKey.from_public_bytes(base64.b64decode(trusted.read_bytes())).verify(base64.b64decode(c['signature']),raw)
            except Exception:raise Problem('Chữ ký manifest không khớp khóa tin cậy.')
            m['_trusted']=True
    else:
        need(v is None and isinstance(m.get('inputs'),list),'Định dạng manifest chưa hỗ trợ.')
        uniq={}
        for it in m['inputs']:
            a=dict(id=it['file'],path=it['file'],bytes=it['bytes'],sha256=it['sha256'])
            need(a['path'] not in uniq or uniq[a['path']]==a,'Manifest V1 mâu thuẫn.')
            uniq[a['path']]=a
        m=dict(format_version=1,run_id=m['id'],artifacts=list(uniq.values()),sources=m['inputs'])
    arts=m['artifacts'];need(isinstance(arts,list) and 0<len(arts)<=512,'Danh sách archive không hợp lệ.')
    seen=set()
    for a in arts:
        p=rel(a['path'],False)
        suffix='.tar.gz.enc' if (a.get('key_id') or a.get('recipient')) else '.tar.gz'
        if a.get('format')=='7z':
            need(v==2 and ident(a.get('key_id')).startswith('z7-') and not a.get('recipient')
                 and re.fullmatch('[a-fA-F0-9]{64}',a.get('stored_sha256','')),'Thông tin 7-Zip không hợp lệ.')
            suffix='.7z'
        need(p.endswith(suffix) and p not in seen and re.fullmatch('[a-fA-F0-9]{64}',a['sha256']) and type(a['bytes'])==int and a['bytes']>=0,'Archive không hợp lệ.')
        seen.add(p)
    file_policy.coverage(m)
    return m,digest(raw)

def load_manifest(folder):
    f=child(folder,'manifest.json');need(f.is_file() and f.stat().st_size<=1048576,'Manifest không tồn tại hoặc quá lớn.')
    proof=child(folder,'COMPLETE')
    need(not proof.exists() or proof.stat().st_size<=4096,'COMPLETE quá lớn.')
    manifest,h=parse_manifest(f.read_bytes(),proof.read_bytes() if proof.exists() else None)
    if manifest['format_version']==2:
        sidecar=child(folder,'manifest.sha256')
        need(sidecar.is_file() and sidecar.stat().st_size<=80 and sidecar.read_bytes().strip()==h.encode(),'Mã băm manifest cục bộ không khớp.')
    return manifest,h

def fetch_info(ref):
    sub=rel(ref['folder'],False);n=ref.get('remote')
    if not n:return load_manifest(child('/backups',sub))
    with config(n) as (typ,rc):
        dst=target(n,typ,sub)
        raw=rc('cat',dst+'/manifest.json','--count','1048577')
        proof=rc('cat',dst+'/COMPLETE','--count','4097') if json.loads(raw).get('format_version')==2 else None
        manifest,h=parse_manifest(raw,proof)
        if manifest['format_version']==2:
            sidecar=rc('cat',dst+'/manifest.sha256','--count','81')
            need(sidecar.strip()==h.encode(),'Mã băm manifest cloud không khớp.')
        return manifest,h

def scan(ref):
    sub=rel(ref.get('folder',''));n=ref.get('remote');out=[]
    if n:
        with config(n) as (typ,rc):
            dst=target(n,typ,sub)
            paths=rc('lsf',dst,'--recursive','--files-only','--include','manifest.json').decode().splitlines()
    else:
        root=child('/backups',sub);paths=(str(x.relative_to(root)) for x in root.rglob('manifest.json'))
    for p in paths:
        if p.split('/')[-1]!='manifest.json' or any(x.startswith('.') for x in p.split('/')):continue
        folder='/'.join(x for x in [sub,str(Path(p).parent) if '/' in p else ''] if x)
        if not folder:continue
        need(len(out)<1000,'Hơn 1000 phiên. Hãy chọn thư mục hẹp hơn.')
        try:
            m,h=fetch_info(dict(folder=folder,remote=n))
            arts=m['artifacts']
            encryption=m.get('encryption',{}).get('local','none')
            out.append(dict(folder=folder,remote=n,id=m['run_id'],version=m['format_version'],
                            files=len(arts),manifest_hash=h,job_name=m.get('job_name',''),
                            captured_at=m.get('captured_at') or m.get('timestamp_utc'),
                            host_id=m.get('host_id',''),bytes=sum(a['bytes'] for a in arts),
                            omitted_count=file_policy.coverage(m)['omitted_count'],encryption=encryption,formats=sorted({a.get('format','tar.gz') for a in arts})))
        except (ValueError,KeyError,TypeError,AttributeError,Problem):
            out.append(dict(folder=folder,remote=n,invalid=True))
    return out

def extract_archive(p,out,total,check_cancel):
    names=set();dirs=[]
    with tarfile.open(mode='r|gz',**({'fileobj':p} if hasattr(p,'read') else {'name':p})) as tar:
        for m in tar:
            check_cancel()
            s=m.name.removeprefix('./')
            kind=file_policy.archive_kind(m)
            file_policy.require_regular(kind,s)
            if s in ('.','') and kind=='directory':s='.'
            else:rel(s,False);file_policy.entry_name(s)
            need(s not in names and m.size>=0 and (kind!='directory' or m.size==0),'Archive chứa mục trùng hoặc kích thước không hợp lệ.')
            names.add(s);total[0]+=1;total[1]+=m.size
            need(total[0]<=MAX_FILES and total[1]<=MAX_BYTES and len(s.split('/'))<=64,'Vượt giới hạn giải nén.')
            if s=='.':dirs.append((out,m));continue
            dest=child(out,s);dest.parent.mkdir(parents=True,exist_ok=True)
            if m.isdir():dest.mkdir(exist_ok=True);dirs.append((dest,m))
            else:
                with dest.open('xb') as w:shutil.copyfileobj(tar.extractfile(m),w,1024*1024)
                archive_io.apply_attrs(dest,m)
    for dest,meta in reversed(dirs):archive_io.apply_attrs(dest,meta)

def restore(plan,rid,notify,check_cancel):
    ref=plan['ref'];m,h=fetch_info(ref);need(h==plan['hash'],'Manifest đã thay đổi. Xem trước lại.')
    coverage=file_policy.coverage(m)
    need(not coverage['omitted_count'] or plan.get('accept_omissions') is True,'Cần xác nhận bản sao có mục loại trừ.')
    dest=child('/restore',ident(plan['target']));need(restore_target.snapshot(dest)==plan.get('before'),'Đích đã thay đổi.',409)
    tmp=Path(tempfile.mkdtemp(dir='/restore',prefix='.partial-'));total=[0,0]
    try:
        for i,a in enumerate(m['artifacts']):
            if plan.get('database') and a['id']!=plan['database']['artifact_id']:continue
            check_cancel();notify('restore',a['path'])
            result=tmp/('data-'+str(i+1));result.mkdir()
            if ref.get('remote'):
                n=ref['remote']
                with config(n) as (typ,rc):
                    p=tmp/'.download'
                    need(a['bytes']<=shutil.disk_usage(tmp).free,'Thiếu dung lượng tải xuống.')
                    rc('copyto',target(n,typ,ref['folder'])+'/'+a['path'],str(p),'--max-transfer',str(max(1,a['bytes']+1)),'--cutoff-mode','CAUTIOUS')
            else:p=child(child('/backups',ref['folder']),a['path'])
            need(p.stat().st_size==a['bytes'] and filehash(p)==a.get('stored_sha256',a['sha256']),'Archive không khớp SHA-256.')
            reader=seven_archive.reader(p,a,check_cancel) if a.get('format')=='7z' else archive_crypto.readable(p,a)
            with reader as plain:extract_archive(plain,result,total,check_cancel)
            if ref.get('remote'):p.unlink()
        composition=compose_recovery.build(m,tmp) if m.get('_trusted') and not plan.get('database') else None
        atom(tmp/'restored-manifest.json',dump(m));check_cancel()
        notify('switch','Công bố bản khôi phục')
        extra=restore_target.commit(tmp,dest,plan)
        if composition:extra['compose']=composition
        if plan.get('volume_index'):
            notify('volume','Đang tạo Docker volume mới')
            extra['docker_target']=control.req('provision',dict(id=rid,target=dest.name,index=plan['volume_index']))
        if plan.get('database'):
            need(plan.get('mode')=='new' and m.get('_trusted'),'Nạp database cần thư mục mới và chữ ký tin cậy.')
            part=next(i for i,a in enumerate(m['artifacts'],1) if a['id']==plan['database']['artifact_id'])
            notify('database','Nạp vào đích cô lập')
            atom(dest/'database-recovery.json',dump(dict(run=rid,status='started',profile=plan['database']['profile'])))
            extra['database']=dbrestore.recover(plan['database'],dest/('data-'+str(part)),rid,check_cancel)
            atom(dest/'database-recovery.json',dump(dict(run=rid,status='verified',result=extra['database'])))
        return {'restored':dest.name,'files':total[0],'bytes':total[1],'coverage':coverage,**extra}
    finally:
        if tmp.exists():shutil.rmtree(tmp)
