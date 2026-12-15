import datetime as dt, json, time, uuid
from pathlib import Path
from common import *
import engine
import file_policy
from remotes import config,target

DIR=Path('/vault/retention')
def directory():
    DIR.mkdir(exist_ok=True);return DIR
def locator(ref):
    return (ref.get('remote') or '')+'\0'+rel(ref['folder'],False)
def verified_restore(ref,h):
    atom(directory()/('tested-'+digest(locator(ref).encode())),dump({'h':h,'time':time.time()}))
def proof(ref,h):
    p=directory()/('tested-'+digest(locator(ref).encode()))
    if p.exists():
        j=json.loads(p.read_text());return j['time'] if j['h']==h else 0
    return 0
def pinned(ref,val=None):
    p=directory()/('pin-'+digest(locator(ref).encode()))
    if val is True:atom(p,'1')
    if val is False:p.unlink(missing_ok=True)
    return p.exists()
def plan(d):
    job=d['job'];n=job['remote'] if d.get('cloud') else ''
    need(not d.get('cloud') or n,'Tác vụ không có cloud.')
    tail='rclone-backup/v2/'+ident(d['host'])+'/jobs/'+ident(job['id'])+'/runs'
    base='/'.join(s for s in [job.get('cloud' if n else 'folder',''),tail] if s)
    opts={k:int(d.get(k,v)) for k,v in {'keep_last':7,'keep_weekly':4,'keep_monthly':12,'min_verified':2,'max_delete':5}.items()}
    need(all(0<=v<=500 for v in opts.values()) and opts['min_verified']>=1 and opts['max_delete']>=1,'Chính sách không hợp lệ.')
    if n:
        with config(n) as (typ,rc):
            root=target(n,typ,base)
            names=[s.rstrip('/') for s in rc('lsf',root,'--dirs-only','--max-depth','1').decode().splitlines()]
    else:names=[p.name for p in child('/backups',base).iterdir() if p.is_dir()]
    need(len(names)<=1000,'Kho quá lớn để áp dụng trong một lượt.')
    items=[]
    for name in names:
        need(re.fullmatch('[0-9a-f]{32}',name),'Có phiên dở hoặc đường dẫn không nhận diện. Tạm khóa xóa.')
        ref={'folder':base+'/'+name,'remote':n};m,h=engine.fetch_info(ref)
        need(m.get('_trusted'),'Kho có bản chưa xác minh được chữ ký. Tạm khóa retention.')
        need(m.get('format_version')==2 and m['host_id']==d['host'] and m['job_id']==job['id'] and m['run_id']==name,'Không xác nhận được nguồn gốc.')
        items.append(dict(name=name,ref=ref,hash=h,date=m['captured_at'],pinned=pinned(ref),tested=proof(ref,h),omitted_count=file_policy.coverage(m)['omitted_count'],bytes=sum(a['bytes'] for a in m['artifacts'])))
    items.sort(key=lambda x:(x['date'],x['name']),reverse=True)
    keep=set(i['name'] for i in items[:max(opts['keep_last'],opts['min_verified'])])
    for key,count in [('week',opts['keep_weekly']),('month',opts['keep_monthly'])]:
        buckets=set()
        for item in items:
            date=dt.datetime.fromisoformat(item['date']).astimezone()
            period=date.isocalendar()[:2] if key=='week' else (date.year,date.month)
            if period not in buckets and len(buckets)<count:keep.add(item['name']);buckets.add(period)
    keep.update(i['name'] for i in items if i['pinned'])
    full=[i for i in items if not i['omitted_count']]
    keep.update(i['name'] for i in full[:opts['min_verified']])
    tested=[i for i in full if i['tested']]
    if tested:keep.add(max(tested,key=lambda x:x['tested'])['name'])
    drop=[i for i in reversed(items) if i['name'] not in keep]
    blocked=bool(items and items[0]['omitted_count'])
    allowed=not blocked and len(full)>=opts['min_verified'] and bool(tested) and len(drop)<=opts['max_delete']
    return {'items':items,'candidates':drop,'allowed':allowed,'reason':'Bản mới nhất có mục bị loại trừ.' if blocked else '','policy':opts,'digest':digest(dump([items,drop,opts]).encode())}
def apply(d):
    p=plan(d);need(p['allowed'] and p['digest']==d.get('digest'),'Kế hoạch thay đổi hoặc thiếu lần khôi phục thử.',409)
    if p['candidates']:
        survivor=max((i for i in p['items'] if i['tested'] and not i['omitted_count']),key=lambda i:i['tested'])
        ref=survivor['ref'];m,h=engine.fetch_info(ref);need(h==survivor['hash'],'Bản bảo vệ đã thay đổi.')
        for a in m['artifacts']:
            if ref['remote']:
                import tempfile
                with config(ref['remote']) as (typ,rc),tempfile.TemporaryDirectory(dir='/restore') as tmp:
                    f=Path(tmp)/'archive';rc('copyto',target(ref['remote'],typ,ref['folder'])+'/'+a['path'],str(f))
                    need(f.stat().st_size==a['bytes'] and filehash(f)==a.get('stored_sha256',a['sha256']),'Bản giữ lại không đạt xác minh.')
            else:
                f=child(child('/backups',ref['folder']),a['path'])
                need(f.is_file() and f.stat().st_size==a['bytes'] and filehash(f)==a.get('stored_sha256',a['sha256']),'Bản giữ lại không đạt xác minh.')
    for it in p['candidates']:
        ref=it['ref'];m,h=engine.fetch_info(ref);need(h==it['hash'],'Manifest thay đổi.',409)
        names=['COMPLETE']+[a['path'] for a in m['artifacts']]+['manifest.sha256','manifest.json']
        need(all('/' not in s for s in names),'Định dạng cần xử lý thủ công.')
        journal=directory()/('delete-'+uuid.uuid4().hex+'.json')
        atom(journal,dump(it))
        if ref['remote']:
            with config(ref['remote']) as (typ,rc):
                dst=target(ref['remote'],typ,ref['folder'])
                files=rc('lsf',dst,'--recursive','--files-only').decode().splitlines()
                need(set(files)==set(names),'Đích có tệp ngoài kế hoạch.')
                base=ref['folder'].rsplit('/runs/',1)[0]
                archived=target(ref['remote'],typ,base+'/.quarantine/'+it['name'])
                for name in names[1:]+['COMPLETE']:
                    rc('copyto',dst+'/'+name,archived+'/'+name,'--immutable')
                rc('check',dst,archived,'--download')
                for name in names:rc('deletefile',dst+'/'+name)
                rc('rmdir',dst)
        else:
            root=child('/backups',ref['folder'])
            need(set(x.name for x in root.iterdir())==set(names),'Đích có tệp ngoài kế hoạch.')
            quarantine=child(root.parent.parent,'.quarantine',True)
            archived=quarantine/it['name']
            need(not archived.exists(),'Đã có bản cách ly trùng tên.',409)
            root.rename(archived)
        atom(journal,dump(dict(done=True,id=it['name'],ref=ref,quarantined=True,quarantined_at=time.time(),hash=h)))
    return {'removed':len(p['candidates'])}
