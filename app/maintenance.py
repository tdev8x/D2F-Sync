import contextlib
import json
import re
import shutil
import tempfile
import time
from pathlib import Path

from common import Problem, atom, child, digest, dump, ident, need, rel
from remotes import config, target
import file_policy

RUN = re.compile(r'[0-9a-f]{32}')
DEFAULT = {'interval_hours':0, 'partial_hours':0, 'quarantine_days':0}


def policy(data):
    result = {}
    for name, maximum in [('interval_hours',8760),('partial_hours',8760),('quarantine_days',3650)]:
        value = data.get(name,0)
        need(type(value) is int and 0<=value<=maximum,'Giá trị bảo trì không hợp lệ.')
        result[name]=value
    return result


def pending(host,job,rid,folder,remote='',files=None):
    directory=Path('/vault/partial-receipts')
    directory.mkdir(exist_ok=True)
    ref={'folder':rel(folder,False),'remote':remote}
    path=directory/(digest(dump(ref).encode())+'.json')
    atom(path,dump({'host':host,'job':job,'run':rid,'ref':ref,'files':files or [],'since':time.time()}))
    return path


def checksum(path,check):
    import hashlib
    h=hashlib.sha256()
    with path.open('rb') as stream:
        while block:=stream.read(1024*1024):
            check()
            h.update(block)
    return h.hexdigest()


class Repository:
    def __init__(self,remote,rc=None,typ=None):
        self.remote,self.rc,self.typ=remote,rc,typ

    def path(self,folder):
        return target(self.remote,self.typ,folder) if self.remote else child('/backups',folder)

    def list(self,folder,dirs=False):
        path=self.path(folder)
        if self.remote:
            option='--dirs-only' if dirs else '--files-only'
            raw=self.rc('lsf',path,option,*(['--max-depth','1'] if dirs else ['--recursive']))
            return {x.rstrip('/') for x in raw.decode().splitlines()}
        if not path.exists():return set()
        if dirs:return {p.name for p in path.iterdir() if p.is_dir()}
        return {p.relative_to(path).as_posix() for p in path.rglob('*') if not p.is_dir() or p.is_symlink()}

    def verify(self,folder,host,job,rid,check):
        import engine
        ref={'folder':folder,'remote':self.remote}
        manifest,h=engine.fetch_info(ref)
        need(manifest.get('_trusted') and (manifest['host_id'],manifest['job_id'],manifest['run_id'])==(host,job,rid),
             'Chữ ký hoặc định danh bản sao không hợp lệ.')
        with tempfile.TemporaryDirectory(dir='/restore') as tmp:
            for a in manifest['artifacts']:
                check()
                name=rel(a['path'],False)
                if self.remote:
                    f=Path(tmp)/'archive'
                    need(a['bytes']<=shutil.disk_usage(tmp).free,'Thiếu chỗ để xác minh archive.')
                    self.rc('copyto',self.path(folder)+'/'+name,str(f),'--max-transfer',str(a['bytes']+1),'--cutoff-mode','CAUTIOUS')
                else:f=child(self.path(folder),name)
                need(f.is_file() and f.stat().st_size==a['bytes'] and checksum(f,check)==a.get('stored_sha256',a['sha256']),
                     'Archive sai kích thước hoặc SHA-256.')
                if self.remote:f.unlink()
        return h,[a['path'] for a in manifest['artifacts']]+['manifest.json','manifest.sha256','COMPLETE'],manifest

    def remove_files(self,folder,allowed,check):
        names=self.list(folder)
        need(names<=set(allowed) and all('/' not in rel(n,False) for n in names),'Có tệp ngoài biên nhận.')
        path=self.path(folder)
        for n in sorted(names,key=lambda n:n!='COMPLETE'):
            check()
            if self.remote:self.rc('deletefile',path+'/'+n)
            else:child(path,n).unlink()
        if self.remote:
            parent,name=folder.rsplit('/',1)
            if name in self.list(parent,dirs=True):self.rc('rmdir',path)
        elif path.exists():path.rmdir()


def run(d,notify,check):
    import retention
    host=ident(d['host']);job=d['job'];jid=ident(job['id'])
    settings=policy(d['policy'])
    result={'verified':[],'errors':[],'removed':[]}
    receipts=Path('/vault/partial-receipts')
    now=time.time()
    for remote in dict.fromkeys(['',job.get('remote','')]):
        tail=f'rclone-backup/v2/{host}/jobs/{jid}'
        parent='/'.join(x for x in (job.get('cloud' if remote else 'folder',''),tail) if x)
        runs=parent+'/runs'
        with (config(remote) if remote else contextlib.nullcontext((None,None))) as (typ,rc):
            repo=Repository(remote,rc,typ)
            partials={}
            for path in receipts.glob('*.json'):
                record=json.loads(path.read_text())
                if record['host']==host and record['job']==jid and record['ref']['remote']==remote and record['ref']['folder'].rsplit('/',1)[0]==runs:
                    partials[record['ref']['folder'].rsplit('/',1)[1]]=(path,record)
            archived={}
            for path in sorted(retention.directory().glob('delete-*.json')):
                record=json.loads(path.read_text())
                ref=record.get('ref',{})
                if record.get('quarantined') and ref.get('remote','')==remote and ref.get('folder','').rsplit('/',1)[0]==runs:
                    archived.setdefault(record['id'],[]).append((path,record))
            archived={rid:[max(entries,key=lambda e:e[1].get('quarantined_at',e[0].stat().st_mtime))] for rid,entries in archived.items()}
            known={p['path'].rsplit('/',1)[1] for p in d.get('copies',[]) if p['target']==(remote or 'local') and p['path'].rsplit('/',1)[0]==runs}
            listed=repo.list(runs,dirs=True)
            tested=False;latest=None
            verified=set()
            target_errors=False
            for rid in sorted(known|listed):
                check()
                if rid.startswith('.partial-'):continue
                if rid not in listed and any(not rec.get('returned') for _,rec in archived.get(rid,[])):continue
                folder=runs+'/'+rid
                if rid in partials and 'COMPLETE' not in repo.list(folder) and rid not in known:continue
                try:
                    need(RUN.fullmatch(rid),'Định danh phiên ngoài kế hoạch.')
                    notify('scrub',folder)
                    h,_,manifest=repo.verify(folder,host,jid,rid,check)
                    omitted=file_policy.coverage(manifest)['omitted_count']
                    result['verified'].append({'target':remote or 'local','path':folder,'sha256':h,'omitted_count':omitted})
                    verified.add(rid)
                    key=(manifest['captured_at'],rid)
                    if latest is None or key>latest[0]:latest=(key,omitted)
                    tested|=not omitted and bool(retention.proof({'folder':folder,'remote':remote},h))
                except (Problem,OSError,ValueError,KeyError) as exc:
                    check()
                    target_errors=True
                    result['errors'].append({'target':remote or 'local','path':folder,'error':str(exc)})
            if target_errors:continue
            for name,(path,record) in partials.items():
                check()
                rid=record['run']
                need(RUN.fullmatch(rid),'Biên nhận partial sai.')
                if remote and rid in verified:
                    path.unlink(missing_ok=True);continue
                if not settings['partial_hours'] or now-record['since']<settings['partial_hours']*3600:continue
                folder=record['ref']['folder']
                if remote:
                    need(name==rid,'Sai thư mục partial cloud.')
                    local='/'.join(x for x in (job['folder'],tail,'runs',rid) if x)
                    Repository('').verify(local,host,jid,rid,check)
                    if name in listed:
                        files=repo.list(folder)
                        need('COMPLETE' not in files,'Không xóa phiên đã hoàn tất.')
                        repo.remove_files(folder,record['files'],check)
                else:
                    need(name=='.partial-'+rid,'Sai thư mục staging.')
                    stage=repo.path(folder)
                    if stage.exists():
                        need(not (stage/'COMPLETE').exists(),'Staging có COMPLETE cần đối soát.')
                        shutil.rmtree(stage)
                path.unlink(missing_ok=True);result['removed'].append(folder)
            if not settings['quarantine_days'] or not tested or (latest and latest[1]):continue
            for rid,entries in archived.items():
                need(RUN.fullmatch(rid),'Sai biên nhận cách ly.')
                for path,record in entries:
                    check()
                    if record.get('purged') or (record.get('returning') and not record.get('returned')):continue
                    if record.get('returned') and not remote:continue
                    if now-record.get('quarantined_at',path.stat().st_mtime)<settings['quarantine_days']*86400:continue
                    if retention.pinned(record['ref']):continue
                    folder=parent+'/.quarantine/'+rid
                    if not record.get('purging'):
                        h,names,_=repo.verify(folder,host,jid,rid,check)
                        need(not record.get('hash') or record['hash']==h,'Bản cách ly đã thay đổi.')
                        record.update(purging=True,files=names);atom(path,dump(record))
                    repo.remove_files(folder,record['files'],check)
                    record.update(purged=True,purging=False);atom(path,dump(record))
                    result['removed'].append(folder)
    return result
