import argparse, configparser, hashlib, json, re, uuid
from pathlib import Path
from common import *
import db, remotes

def prepare(root):
    f=root/'state.json';cf=root/'rclone.conf'
    need(f.is_file() and cf.is_file(),'Thiếu state.json hoặc rclone.conf.')
    raw=f.read_bytes();cfgbytes=cf.read_bytes()
    state=json.loads(raw);a=state['admin'];ident(a['user'])
    need(re.fullmatch('[0-9a-f]{128}',a['hash']) and re.fullmatch('[0-9a-f]{64}',a['salt']),'Thông tin quản trị V1 không hợp lệ.')
    ini=configparser.RawConfigParser(interpolation=None,strict=True)
    ini.read_string(cfgbytes.decode('utf-8-sig'))
    cfg={}
    for n in ini.sections():
        ident(n);c=dict(ini[n]);t=c['type']
        need(t in remotes.ALLOW,'Backend chưa cho phép chuyển tự động: '+t)
        need(set(c)-{'type'}<=set(remotes.ALLOW[t][0].split()),'Có tùy chọn cần kiểm tra thủ công cho '+n)
        need(all(not any(ord(x)<32 for x in v) for v in c.values()),'Cấu hình nhiều dòng không được hỗ trợ.')
        if t=='sftp':c.update(shell_type='none',disable_hashcheck='true')
        cfg[n]=c
    for c in cfg.values():
        if c['type']=='crypt':
            b,sep,s=c['remote'].partition(':');need(sep and b in cfg and cfg[b]['type']!='crypt','Cấu hình Crypt không hợp lệ.');rel(s)
    jobs=[]
    for j in state.get('jobs',[]):
        ident(j['id']);sources=[]
        if j.get('source') is not None:sources.append({'kind':'directory','ref':rel(j['source'])})
        sources += [{'kind':'container_name','ref':ident(n)} for n in j.get('containers',[])]
        need(sources,'Tác vụ không có nguồn.')
        n=j.get('remote') or '';need(not n or n in cfg,'Remote không tồn tại.')
        jobs.append(dict(id=j['id'],name=j['name'],sources=sources,folder=rel(j.get('folder','')),remote=n,cloud=rel(j.get('cloud','')),time=j.get('time',''),limit=int(j.get('limit',0)),transfers=int(j.get('transfers',2))))
    return digest(raw+b'\0'+cfgbytes),a,cfg,jobs,state.get('history',[])
def migrate(root,apply=False):
    marker,a,cfg,jobs,history=prepare(root)
    summary=dict(users=1,remotes=len(cfg),jobs=len(jobs),history=len(history),schedules='disabled',source_sha256=marker)
    if not apply:return summary
    db.init()
    with db.tx() as c:
        old=c.execute("SELECT v FROM meta WHERE k='v1_import'").fetchone()
        if old:need(old['v']==marker,'Đã nhập một nguồn V1 khác.');return dict(summary,already_imported=True)
        need(not c.execute('SELECT name FROM users').fetchone() and not c.execute('SELECT id FROM jobs').fetchone(),'Chỉ nhập vào V2 trống trước khi lập tài khoản.')
        current=remotes.read()
        need(not current or current==cfg,'Kho bí mật V2 đã có cấu hình khác.')
        remotes.write(cfg)
        c.execute('INSERT INTO users VALUES(?,?,?,?,1)',(a['user'],'admin',a['salt'],a['hash']))
        for j in jobs:c.execute('INSERT INTO jobs(id,body,enabled) VALUES(?,?,0)',(j['id'],dump(j)))
        for i,h in enumerate(history):
            rid=uuid.uuid5(uuid.NAMESPACE_URL,marker+':'+str(i)).hex
            detail={'message':'V1 · '+str(h.get('name','')),'legacy_id':h.get('id'),'original_status':h.get('status')}
            c.execute('INSERT INTO runs VALUES(?,?,?,?,?,?,?,?)',(rid,'legacy',None,'v1:'+rid,'{}','legacy',dump(detail),float(h.get('start',0))/1000))
        c.execute("INSERT INTO meta VALUES('v1_import',?)",(marker,));db.audit(c,a['user'],'migrate-v1')
    (db.ROOT/'setup-token').unlink(missing_ok=True)
    return summary
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--apply',action='store_true')
    args=p.parse_args()
    print(dump(migrate(Path('/v1'),args.apply)))
