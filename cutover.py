import argparse
import contextlib
import copy
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import uuid


def require(ok, message):
    if not ok:
        raise ValueError(message)


def docker(*args):
    proc=subprocess.run(['docker',*args],stdout=subprocess.PIPE,stderr=subprocess.PIPE,encoding='utf-8',errors='replace')
    if proc.returncode:
        raise RuntimeError('Docker từ chối thao tác '+args[0]+'. Xem trạng thái container trên máy chủ.')
    return proc.stdout.strip()


def save(path, obj):
    fd,tmp=tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as out:
            json.dump(obj,out,ensure_ascii=False)
            out.flush()
            os.fsync(out.fileno())
        os.replace(tmp,path)
        if os.name=='posix':
            directory=os.open(path.parent,os.O_RDONLY)
            try:os.fsync(directory)
            finally:os.close(directory)
    finally:
        Path(tmp).unlink(missing_ok=True)


@contextlib.contextmanager
def exclusive(path):
    with path.open('a+b') as f:
        if os.name=='nt':
            import msvcrt
            if not f.tell():f.write(b'0');f.flush()
            f.seek(0);msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
        else:
            import fcntl
            fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield


def inspect_service(project,service):
    ids=docker('ps','-aq','--filter','label=com.docker.compose.project='+project,
               '--filter','label=com.docker.compose.service='+service).split()
    result=[]
    for cid in ids:
        info=json.loads(docker('inspect',cid))[0]
        if info['Config']['Labels'].get('com.docker.compose.oneoff','false').lower()!='true':
            result.append(info)
    return result


def healthy(info):
    return info['State']['Running'] and info['State'].get('Health',{}).get('Status')=='healthy'


def escaped(obj):
    if isinstance(obj,str):return obj.replace('$','$$')
    if isinstance(obj,list):return [escaped(x) for x in obj]
    if isinstance(obj,dict):return {k:escaped(v) for k,v in obj.items()}
    return obj


def deploy(folder,record,spec):
    docker('compose','-p',record['project'],'--project-directory',record['workdir'],
           '-f',str(folder/spec),'up','-d','--no-build','--pull','never','--no-deps',
           '--force-recreate','--wait','--wait-timeout',str(record['timeout']),record['service'])
    live=inspect_service(record['project'],record['service'])
    require(len(live)==1 and healthy(live[0]) and live[0]['Image']==record['image'],
            'Healthcheck hoặc image sau khi chuyển không đạt.')
    return live[0]['Id']


def checkpoint(folder,r,state,**fields):
    r.update(fields,state=state)
    save(folder/'journal.json',r)


def rollback(folder,r):
    if r['state']=='rolled_back':return
    rows=inspect_service(r['project'],r['service'])
    for obj in rows:
        labels=obj['Config']['Labels']
        require(obj['Id']==r['original'] or labels.get('backup.v2.cutover-id')==r['operation'],
                'Dịch vụ đã được triển khai bên ngoài. Cần đối soát trước khi hoàn tác.')
    checkpoint(folder,r,'rolling_back')
    try:
        if len(rows)==1 and rows[0]['Id']==r['original'] and healthy(rows[0]):
            cid=rows[0]['Id']
        else:cid=deploy(folder,r,'before.json')
        checkpoint(folder,r,'rolled_back',container=cid)
    except BaseException:
        checkpoint(folder,r,'recovery_required')
        raise


def previous_spec(original,service,live,token):
    cfg=copy.deepcopy(original)
    svc=cfg['services'][service]
    svc['image']=live['Image']
    svc.pop('build',None)
    svc.setdefault('labels',{})['backup.v2.cutover-id']=token
    mounts=svc.setdefault('volumes',[])
    indexed={m['target']:m for m in mounts}
    for i,m in enumerate(live.get('Mounts',[])):
        if m['Type']!='volume':continue
        key='rbv2_prior_'+token+'_'+str(i)
        cfg.setdefault('volumes',{})[key]={'external':True,'name':m['Name']}
        if m['Destination'] in indexed:
            old=indexed[m['Destination']]
            require(old['type']=='volume','Kiểu mount đang chạy khác cấu hình.')
            old['source']=key
        else:
            mounts.append({'type':'volume','source':key,'target':m['Destination'],'read_only':not m['RW']})
    for p in svc.get('ports',[]):
        require(str(p.get('published','')).isdigit() and int(p['published'])>0,'Cần khai báo cổng host cố định.')
    return cfg


def replacement(cfg,args,folder):
    mounts=cfg['services'][args.service].get('volumes',[])
    seen=set()
    for kind,mappings in [('bind',args.bind),('volume',args.volume)]:
        for value in mappings:
            dest,sep,src=value.partition('=')
            require(sep and dest not in seen,'Ánh xạ mount trùng hoặc sai.')
            selected=next((m for m in mounts if m['target']==dest and m['type'] in ('volume','bind')),None)
            require(selected is not None,'Đích chưa được gắn vào service.')
            seen.add(dest)
            if kind=='volume':
                require(re.fullmatch('[0-9a-f]{64}',src),'Cần tên volume do controller tạo.')
                vol=json.loads(docker('volume','inspect',src))[0]
                require(re.fullmatch('[0-9a-f]{32}',(vol.get('Labels') or {}).get('backup.v2.restored','')),'Volume thiếu nhãn đã phục hồi.')
                require(not docker('ps','-q','--filter','volume='+src),'Volume đích đang được sử dụng.')
                key='rbv2_next_'+uuid.uuid4().hex
                cfg.setdefault('volumes',{})[key]={'external':True,'name':src}
                mapping={'source':key,'volume':{'nocopy':True}}
            else:
                require(args.restore and re.fullmatch(r'data-[1-9][0-9]*(/[^/\\:]+)?',src) and '..' not in src.split('/'),'Cần artifact trong thư mục phục hồi.')
                root=args.restore.resolve(strict=True)
                manifest=json.loads((root/'restored-manifest.json').read_text(encoding='utf-8'))
                require(manifest.get('_trusted') is True,'Cần bản xuất đã xác minh chữ ký.')
                source=root/src
                require(source.resolve(strict=True)==source and (source.is_dir() or source.is_file()),'Sai nguồn bind.')
                require(not folder.is_relative_to(source),'Thư mục giao dịch nằm trong nguồn.')
                data=folder/('data-'+str(len(seen)))
                if os.name=='posix':
                    subprocess.run(['cp','-a','--reflink=auto','--',str(source),str(data)],check=True)
                elif source.is_dir():shutil.copytree(source,data)
                else:shutil.copy2(source,data)
                mapping={'source':str(data),'bind':{'create_host_path':False}}
            ro=selected.get('read_only',False)
            selected.clear()
            selected.update(type=kind,target=dest,read_only=ro,**mapping)
    require(seen,'Chọn ít nhất một bind hoặc volume phục hồi.')


def switch(args,base):
    old=base/'current.json'
    if old.exists():
        previous=base/json.loads(old.read_text())['operation']
        require(json.loads((previous/'journal.json').read_text())['state']=='rolled_back',
                'Đã có giao dịch. Kiểm tra status và rollback trước khi chuyển lần nữa.')
    files=[p.resolve(strict=True) for p in args.file]
    directory=str(files[0].parent)
    common=['compose','--project-directory',directory,'-p',args.project]
    for p in files:common+=['-f',str(p)]
    rows=inspect_service(args.project,args.service)
    require(len(rows)==1 and healthy(rows[0]),'Cần đúng một container đang healthy.')
    live=rows[0]
    labels=live['Config']['Labels']
    require(labels.get('backup.v2.allow-cutover')=='true','Service cần nhãn backup.v2.allow-cutover=true.')
    spec=json.loads(docker(*common,'config','--format','json'))
    hashes=docker(*common,'config','--hash',args.service).split()
    actual=labels.get('com.docker.compose.config-hash')
    matches=actual in hashes
    if not matches and old.exists():
        last=json.loads((previous/'journal.json').read_text())
        matches=(last.get('container')==live['Id'] and last.get('declared_hash')==hashes[-1])
    require(matches,'Cấu hình Compose khác container đang chạy.')
    token=uuid.uuid4().hex
    folder=base/token
    folder.mkdir(mode=0o700)
    before=previous_spec(spec,args.service,live,token)
    after=copy.deepcopy(before)
    replacement(after,args,folder)
    save(folder/'before.json',escaped(before))
    save(folder/'after.json',escaped(after))
    r={'operation':token,'project':args.project,'service':args.service,'workdir':directory,
       'timeout':args.timeout,'image':live['Image'],'original':live['Id'],'declared_hash':hashes[-1]}
    for name in ('before.json','after.json'):
        docker('compose','--project-directory',directory,'-p',args.project,'-f',str(folder/name),'config','--quiet')
    checkpoint(folder,r,'switching')
    save(old,{'operation':token})
    try:
        cid=deploy(folder,r,'after.json')
        checkpoint(folder,r,'active',container=cid)
    except BaseException:
        rollback(folder,r)
        raise
    return r


def main():
    parser=argparse.ArgumentParser(description="Switch one opted-in Compose service to restored storage, preserving its previous data.")
    parser.add_argument('action',choices=['switch','rollback','status','recover'])
    parser.add_argument('--project',required=True)
    parser.add_argument('--service',required=True)
    parser.add_argument('--state-dir',type=Path,default=Path.home()/'.local/state/rclone-backup-v2')
    parser.add_argument('-f','--file',type=Path,action='append',default=[])
    parser.add_argument('--restore',type=Path)
    parser.add_argument('--bind',action='append',default=[],metavar='/TARGET=data-N')
    parser.add_argument('--volume',action='append',default=[],metavar='/TARGET=RESTORED_VOLUME')
    parser.add_argument('--timeout',type=int,default=90)
    args=parser.parse_args()
    require(all(re.fullmatch(r'[a-z0-9][a-z0-9_.-]{0,99}',x) for x in (args.project,args.service)),'Sai tên project/service.')
    require(1<=args.timeout<=600,'Timeout phải từ 1 đến 600 giây.')
    engine=docker('info','--format','{{.ID}}')
    require(engine,'Thiếu ID của Docker Engine.')
    root=args.state_dir.resolve()
    key=hashlib.sha256(json.dumps([engine,args.project,args.service]).encode()).hexdigest()
    base=root/key
    base.mkdir(mode=0o700,parents=True,exist_ok=True)
    with exclusive(base/'lock'):
        if args.action=='switch':
            require(args.file,'Cần tệp Compose của dịch vụ đang chạy.')
            r=switch(args,base)
        else:
            current=base/'current.json'
            require(current.exists(),'Chưa có giao dịch.')
            folder=base/json.loads(current.read_text())['operation']
            r=json.loads((folder/'journal.json').read_text())
            if args.action=='rollback' or (args.action=='recover' and r['state'] in ('switching','rolling_back','recovery_required')):
                rollback(folder,r)
        print(json.dumps({'operation':r['operation'],'state':r['state'],'service':args.service}))


if __name__=='__main__':
    os.umask(0o077)
    try:main()
    except (OSError,RuntimeError,ValueError,subprocess.CalledProcessError) as exc:sys.exit(str(exc))
