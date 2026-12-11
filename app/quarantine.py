import json
import re
from pathlib import Path

import engine
import retention
from common import atom, child, dump, filehash, need
from remotes import config, target


def records():
    result = []
    for file in sorted(retention.directory().glob('delete-*.json')):
        item = json.loads(file.read_text())
        if item.get('quarantined') and not any(item.get(k) for k in ('returned','purged','purging')):
            result.append({'receipt':file.stem, 'run':item['id'], 'ref':item['ref']})
    return result


def put_back(receipt):
    need(isinstance(receipt,str) and re.fullmatch(r'delete-[0-9a-f]{32}',receipt),'Biên nhận không hợp lệ.')
    file = retention.directory() / (receipt+'.json')
    need(file.is_file(),'Không tìm thấy biên nhận.',404)
    item = json.loads(file.read_text())
    need(item.get('quarantined'),'Bản sao chưa được cách ly.')
    if item.get('returned'):
        return item['ref']
    need(not item.get('purged') and not item.get('purging'),'Biên nhận đã hết hạn.',409)
    ref = item['ref']
    base, run = ref['folder'].rsplit('/runs/',1)
    need(run==item['id'] and re.fullmatch(r'[0-9a-f]{32}',run),'Sai đường dẫn kho.')
    source = dict(ref,folder=base+'/.quarantine/'+run)
    remote = ref.get('remote')
    resumed = item.get('returning',False)
    here = child('/backups',source['folder']) if not remote else None
    manifest,_ = engine.fetch_info(ref if here and resumed and not here.exists() else source)
    need(manifest.get('_trusted') and manifest['run_id']==run,'Chữ ký hoặc ID phiên không hợp lệ.')
    artifacts = manifest['artifacts']
    names = [a['path'] for a in artifacts]+['manifest.json','manifest.sha256','COMPLETE']
    need(all('/' not in n for n in names),'Archive cần xử lý thủ công.')
    if remote:
        with config(remote) as (typ,rc):
            src = target(remote,typ,source['folder'])
            dest = target(remote,typ,ref['folder'])
            listing = rc('lsf',src,'--recursive','--files-only').decode().splitlines()
            need(set(listing)==set(names),'Kho cách ly có tệp thiếu hoặc dư.')
            root = target(remote,typ,base+'/runs')
            if not resumed:
                children=rc('lsf',root,'--dirs-only','--max-depth','1').decode().splitlines()
                need(run+'/' not in children,'Đích đã tồn tại.',409)
            atom(file,dump(dict(item,returning=True)))
            import tempfile
            with tempfile.TemporaryDirectory(dir='/restore') as tmp:
                local = Path(tmp)/'payload'
                for artifact in artifacts:
                    name=artifact['path']
                    rc('copyto',src+'/'+name,str(local))
                    need(filehash(local)==artifact.get('stored_sha256',artifact['sha256']),'Archive cách ly lỗi.')
                    rc('copyto',str(local),dest+'/'+name,'--immutable')
                    local.unlink()
            for name in names[-3:-1]:
                rc('copyto',src+'/'+name,dest+'/'+name,'--immutable')
            rc('check',src,dest,'--download','--exclude','/COMPLETE')
            rc('copyto',src+'/COMPLETE',dest+'/COMPLETE','--immutable')
            engine.fetch_info(ref)
    else:
        dest = child('/backups',ref['folder'])
        root = here if here.exists() else dest
        need(set(x.name for x in root.iterdir())==set(names),'Kho cách ly có tệp thiếu hoặc dư.')
        for a in artifacts:
            need(filehash(child(root,a['path']))==a.get('stored_sha256',a['sha256']),'Archive cách ly lỗi.')
        if here.exists():
            need(not dest.exists(),'Đích đã tồn tại.',409)
            atom(file,dump(dict(item,returning=True)))
            here.rename(dest)
    atom(file,dump(dict(item,returned=True)))
    return ref
