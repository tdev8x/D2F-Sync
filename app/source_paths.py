import json, os, re, time
from pathlib import Path
from common import Problem, child, ident, need, rel
import file_policy

SOURCE=os.getenv('SOURCE_ROOT','/srv')
VOLUMES=os.getenv('VOLUME_ROOT','/var/lib/docker/volumes')

def projects():
    roots=json.loads(os.getenv('PROJECT_ROOTS','{}'))
    reserved=[Path(p) for p in (SOURCE,VOLUMES,os.getenv('BACKUP_ROOT','/var/backups/rclone-v2'),os.getenv('RESTORE_ROOT','/var/lib/rclone-restore-v2'))]
    for alias,host in roots.items():
        ident(alias)
        p=Path(host)
        need(p.is_absolute() and len(p.parts)>=3 and '..' not in p.parts and str(p)==host,'Gốc dự án không hợp lệ.')
        need(not any(p.is_relative_to(x) or x.is_relative_to(p) for x in reserved),'Các gốc dữ liệu phải tách biệt.')
        reserved.append(p)
    return roots

def project(ref):
    alias,_,sub=rel(ref,False).partition('/')
    need(alias in projects(),'Dự án chưa được cấp quyền đọc.')
    root=child('/projects',alias)
    need(root.is_dir(),'Chưa gắn thư mục dự án vào worker.')
    return root,sub

def bind(host):
    p=Path(host)
    for alias,base in [('',SOURCE),*projects().items()]:
        if p.is_relative_to(base):
            sub=p.relative_to(base).as_posix()
            return (project(alias)[0] if alias else Path('/sources')),('' if sub=='.' else rel(sub))
    raise Problem('Bind mount nằm ngoài các thư mục được cấp quyền.')

def volume(name):
    need(isinstance(name,str) and re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.-]{0,254}',name),'Tên volume không hợp lệ.')
    prefix=os.getenv('INTERNAL_PROJECT','rclone-backup-v2')+'_'
    need(name not in {prefix+s for s in ('rpc','catalog','discovery','control')},'Volume nội bộ của D2F-Sync.')
    return name

def volumes():
    names=[]
    for p in Path('/volumes').iterdir():
        try:
            if child('/volumes',volume(p.name)+'/_data').is_dir():names.append(p.name)
        except (Problem,OSError):continue
    return sorted(names)

def inventory(items,error,databases):
    names=volumes()
    owners={name:[] for name in names}
    containers=[]
    db_paths=[]
    for c in sorted(items,key=lambda c:c['name']):
        mounts=c['mounts']
        db=bool(re.search(r'postgres|mariadb|mysql|redis|valkey|mongo|clickhouse|timescale',c['image'].lower()))
        active=db and c['state'] in ('running','restarting','paused')
        reason='' if mounts else 'Không có dữ liệu gắn ngoài'
        paths=[]
        for m in mounts:
            dest=m['Destination']
            if m['Type']=='volume':
                name=m['Name']
                paths.append(name+' → '+dest)
                if name in owners:owners[name].append(dict(name=c['name'],state=c['state'],database=active))
                else:reason='Volume không khả dụng'
            elif m['Type']=='bind':
                path=m['Source']
                paths.append(path+' → '+dest)
                if active:db_paths.append(path)
                try:
                    p=child(*bind(path))
                    if not (p.is_dir() or p.is_file()):reason='Không đọc được mount'
                except (Problem,OSError):reason='Có mount ngoài phạm vi cho phép'
            else:reason='Loại mount chưa hỗ trợ'
        containers.append(dict(ref=c['id'],name=c['name'],state=c['state'],paths=paths,reason=reason,database=active))
    roots=[dict(kind='directory',ref='',path=SOURCE)]
    for alias,path in projects().items():
        roots.append(dict(kind='project',ref=alias,path=path,reason='' if child('/projects',alias).is_dir() else 'Chưa gắn vào worker'))
    return dict(containers=containers,volumes=[dict(ref=n,path=str(Path(VOLUMES)/n/'_data'),owners=owners[n]) for n in names],
                roots=roots,databases=databases,db_paths=db_paths,error=error,backup=os.getenv('BACKUP_ROOT','/var/backups/rclone-v2'),
                controller=Path('/control/controller.sock').is_socket())

def measure(paths, policy=None):
    deadline=time.monotonic()+2
    total=count=0
    omitted=file_policy.omissions();rejected=file_policy.omissions()
    partial=False;errors=[];seen=set();source=None
    class ScanLimit(Exception):pass
    def check():
        nonlocal count
        count+=1
        if count>50000 or time.monotonic()>deadline:raise ScanLimit
    def enter(fd,st,arc,kind):
        nonlocal total
        if kind=='file':total+=st.st_size
    def issue(arc,kind,action,reason):
        summary=omitted if action=='skip' else rejected
        file_policy.record(summary,arc,kind,reason)
        if source and summary['count']<=file_policy.SAMPLE_LIMIT:summary['sample'][-1]['source']=source
    for item in paths:
        path,desc=item if isinstance(item,tuple) else (item,{})
        if path in seen:continue
        seen.add(path)
        source={k:desc[k] for k in ('kind','ref','container','volume','mount') if k in desc}
        try:file_policy.walk(path,file_policy.for_source(policy if policy is not None else {},desc),check,enter,issue=issue,inspect=True)
        except ScanLimit:partial=True;break
        except file_policy.EntryProblem as exc:
            partial=True
            if len(errors)<12:errors.append(dict(exc.detail,**({'source':source} if source else {})))
    return dict(bytes=total,partial=partial,unsupported=bool(rejected['count'] or errors),omissions=omitted,rejected=rejected,errors=errors)
