import base64, configparser, contextlib, io, json, os, secrets, subprocess, tempfile, threading
import processes
from pathlib import Path
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
from common import *

LOCK=threading.RLock()
ALLOW={
 'filen':('email password api_key','password api_key'),
 's3':('provider region endpoint access_key_id secret_access_key',''),
 'webdav':('url vendor user pass','pass'),
 'sftp':('host port user pass','pass'),
 'local':('',''),
 'crypt':('remote password password2 filename_encryption directory_name_encryption','password password2')
}
def key():
    return secret_file('/keys/remotes.key')
def seal(k,b,aad):
    nonce=secrets.token_bytes(12)
    return nonce+AESGCM(k).encrypt(nonce,b,aad)
def unseal(k,b,aad):
    try:return AESGCM(k).decrypt(b[:12],b[12:],aad)
    except Exception:raise Problem('Sai khóa hoặc cấu hình đã bị sửa.')
def read():
    p=Path('/vault/remotes.aes')
    return json.loads(unseal(key(),p.read_bytes(),b'v2-vault')) if p.exists() else {}
def write(cfg):
    atom('/vault/remotes.aes',seal(key(),dump(cfg).encode(),b'v2-vault'))
def pack(password,raw=None):
    need(isinstance(password,str) and 14<=len(password)<=256,'Mật khẩu mở gói phải dài từ 14 ký tự.')
    try:
        b=base64.b64decode(raw,validate=True) if raw else None
        salt=b[:16] if b else secrets.token_bytes(16)
        k=Scrypt(salt=salt,length=32,n=2**15,r=8,p=1).derive(password.encode())
        if b:return json.loads(unseal(k,b[16:],b'v2-recovery-1'))
        import archive_crypto
        payload={'bundle_version':2,'remotes':read(),'archive_keys':archive_crypto.keys(),
                 'archive_identities':archive_crypto.identities(),'seven_passwords':archive_crypto.seven_passwords()}
        return base64.b64encode(salt+seal(k,dump(payload).encode(),b'v2-recovery-1')).decode()
    except Problem:raise
    except Exception:raise Problem('Gói khóa không hợp lệ.')
def tool(args,inp=None,timeout=120):
    try:
        r=processes.run(args,input=inp,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=timeout)
        need(r.returncode==0,'Rclone không hoàn tất. Kiểm tra quyền, kết nối và dung lượng.')
        return r.stdout
    except subprocess.TimeoutExpired: raise Problem('Rclone quá thời gian.')
def configure(d):
    n=ident(d['name']); typ=d['type']
    need(n[0].isalpha() and n.lower() not in ('local','true','false') and typ in ALLOW,'Tên hoặc loại kết nối không hợp lệ.')
    with LOCK:
        cfg=read(); exists=n in cfg
        need(exists==bool(d.get('edit')) and (not exists or cfg[n]['type']==typ),'Tên đã dùng hoặc loại dịch vụ thay đổi.')
        need(exists or n.lower() not in [x.lower() for x in cfg],'Tên trùng.')
        c=dict(cfg.get(n,{'type':typ})); fields,pw=ALLOW[typ]
        for k,v in d.get('values',{}).items():
            need(k in fields.split() and isinstance(v,str) and len(v)<8192 and not any(ord(x)<32 for x in v),'Tùy chọn không hợp lệ.')
            if not v:continue
            if k=='remote':
                dest,sep,sub=v.partition(':')
                need(sep and dest in cfg and cfg[dest]['type']!='crypt','Chọn remote cơ sở.')
                v=dest+':'+rel(sub)
            c[k]=tool(['rclone','obscure','-'],v.encode()).decode().strip() if k in pw.split() else v
        for k in {'filen':['email','password','api_key'],'sftp':['host','user'],'webdav':['url'],'crypt':['remote','password']}.get(typ,[]):
            need(c.get(k),'Thiếu trường '+k)
        if typ=='sftp':c.update(shell_type='none',disable_hashcheck='true')
        cfg[n]=c;write(cfg)
def public():
    return [{'name':k,'type':c['type'],'configured':[x for x in c if x!='type']} for k,c in read().items()]
@contextlib.contextmanager
def config(n):
    cfg=read()
    need(n in cfg,'Không tìm thấy kết nối.')
    subset={n:cfg[n]}
    if cfg[n]['type']=='crypt':
        base,sub=cfg[n]['remote'].split(':',1);subset[base]=cfg[base]
        if cfg[base]['type']=='local':
            subset[n]=dict(cfg[n],remote=target(base,'local',sub))
    cp=configparser.RawConfigParser()
    cp.read_dict(subset)
    with tempfile.NamedTemporaryFile(mode='w',prefix='rc-',suffix='.conf') as f:
        cp.write(f);f.flush()
        def rc(*args,timeout=3600,inp=None):
            return tool(['rclone','--config',f.name,'--ask-password=false','--retries','2','--low-level-retries','2',*args],inp,timeout)
        yield cfg[n]['type'],rc
def target(n,typ,folder):
    sub=rel(folder)
    if typ=='local':
        p=child('/backups', '.remote-test/'+ident(n),True)
        return n+':'+str(child(p,sub))
    return n+':'+sub
def probe(d):
    n=ident(d['name'])
    with config(n) as (typ,rc):
        dest=target(n,typ,d.get('folder',''))
        out={'list':'chưa thử','write':'chưa thử','read':'chưa thử','delete':'chưa thử'}
        try:rc('lsf',dest,'--dirs-only','--max-depth','1',timeout=120);out['list']='đạt'
        except Problem:out['list']='không đọc được'
        if d.get('write'):
            test=dest+('' if dest.endswith(':') else '/')+'.rclone-probe-'+secrets.token_hex(16)
            b=secrets.token_bytes(64)
            rc('rcat',test,inp=b);out['write']='đạt'
            out['read']='đạt' if rc('cat',test)==b else 'sai dữ liệu'
            out['test_file']=test
            if d.get('delete'):
                try:rc('deletefile',test);out['delete']='đạt';out.pop('test_file')
                except Problem:out['delete']='không xóa được'
        return out
def probe_values(d):
    typ=d.get('type'); need(typ in ALLOW and typ not in ('crypt','local'),'Loại kết nối không hỗ trợ kiểm tra.')
    fields,pw=ALLOW[typ]; name='v2test'; c={'type':typ}
    for k,v in (d.get('values') or {}).items():
        need(k in fields.split() and isinstance(v,str) and len(v)<8192 and not any(ord(x)<32 for x in v),'Tùy chọn không hợp lệ.')
        if not v:continue
        c[k]=tool(['rclone','obscure','-'],v.encode()).decode().strip() if k in pw.split() else v
    for k,v in {'webdav':{'vendor':'other'},'s3':{'provider':'Other'}}.get(typ,{}).items():c.setdefault(k,v)
    for k in {'filen':['email','password'],'sftp':['host','user'],'webdav':['url'],'s3':['endpoint','access_key_id','secret_access_key']}.get(typ,[]):
        need(c.get(k),'Thiếu trường '+k)
    if typ=='sftp':c.update(shell_type='none',disable_hashcheck='true')
    cp=configparser.RawConfigParser(); cp.read_dict({name:c})
    with tempfile.NamedTemporaryFile(mode='w',prefix='rc-',suffix='.conf') as f:
        cp.write(f); f.flush()
        try:
            r=processes.run(['rclone','--config',f.name,'--ask-password=false','--retries','1','--low-level-retries','1','--timeout','150s','--contimeout','30s','lsd',name+':'],stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=180)
        except subprocess.TimeoutExpired:raise Problem('Kiểm tra quá thời gian (180 giây). Filen có thể đang đăng nhập/lấy metadata lần đầu rất chậm; hãy lưu và chạy thử một lần sao lưu thật.')
    if r.returncode!=0:
        lines=[x for x in (r.stderr or b'').decode('utf-8','replace').splitlines() if x.strip()]
        raise Problem('Không kết nối được: '+' | '.join(lines[-3:])[:500])
    entries=[x for x in r.stdout.decode('utf-8','replace').splitlines() if x.strip()]
    return {'ok':True,'count':len(entries),'entries':entries[:30]}
