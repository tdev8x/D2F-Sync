import base64, configparser, contextlib, io, json, os, secrets, socket, subprocess, tempfile, threading, time
import processes
from pathlib import Path
from urllib.parse import urlsplit, quote, quote_plus, unquote, parse_qsl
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
GATEWAY_URL='http://filen-webdav:1900'
GATEWAY_HINT='Bật gateway: docker compose --profile webdav up -d --build filen-webdav'
_gateway_dns_lock=threading.Lock()
_gateway_dns_pending=None
_probe_diag=threading.local()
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
        diag=getattr(_probe_diag,'url',None)
        r=processes.run(args,input=inp,stdout=subprocess.PIPE,stderr=subprocess.PIPE if diag else subprocess.DEVNULL,timeout=timeout)
        if diag and r.returncode!=0:_probe_diag.dns=gateway_dns(diag,(r.stderr or b'').decode('utf-8','replace'))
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
        out={'list':'chưa thử','write':'chưa thử','read':'chưa thử','delete':'chưa thử','list_reason':None}
        url=read().get(n,{}).get('url','') if typ=='webdav' else ''
        _probe_diag.url=url if gateway_host(url) else None;_probe_diag.dns=False
        try:rc('lsf',dest,'--dirs-only','--max-depth','1',timeout=120);out['list']='đạt'
        except Problem:
            out['list']='không đọc được'
            if _probe_diag.dns:out['list_reason']=gateway_message()
        finally:_probe_diag.url=None;_probe_diag.dns=False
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
def gateway_host(url):
    try:return urlsplit(url).hostname==urlsplit(GATEWAY_URL).hostname
    except (TypeError,ValueError):return False

def gateway_dns(url,text):
    return gateway_host(url) and any(x in text.lower() for x in ('lookup filen-webdav','no such host','server misbehaving','name resolution'))

def gateway_message():
    return 'Gateway Filen chưa chạy trong mạng Compose nên worker không phân giải được tên. '+GATEWAY_HINT+'. Nếu dùng máy chủ WebDAV khác, sửa url của kết nối.'

def redact_tail(text,values,config):
    sensitive=set()
    def remember(v):
        if v:
            encoded=(quote(v,safe=''),quote_plus(v))
            sensitive.update((v,*encoded,*(re.sub(r'%[0-9A-F]{2}',lambda m:m[0].lower(),x) for x in encoded),json.dumps(v,ensure_ascii=False)[1:-1],json.dumps(v)[1:-1]))
    for source in (values,config):
        for k in ('pass','password','password2','api_key','secret_access_key','access_key_id','user','email'):
            remember(source.get(k,''))
        try:
            u=urlsplit(source.get('url',''))
            for v in (u.username,u.password):
                if v:remember(v);remember(unquote(v))
            for k,v in parse_qsl(u.query):
                if k.lower() in ('pass','password','password2','api_key','secret_access_key','twofactorauthentication','access_key_id'):remember(v)
        except ValueError:pass
    # A WebDAV proxy password can contain separate password and 2FA values.
    for v in (values.get('pass',''),config.get('pass','')):
        for part in v.split('&'):
            k,sep,value=part.partition('=')
            if sep and k.lower() in ('password','twofactorauthentication'):remember(value)
    # Replace complete values first, including spaces and encoded variants.
    for v in sorted(sensitive,key=len,reverse=True):text=text.replace(v,'[redacted]')
    text=re.sub(r'(?i)([a-z][a-z0-9+.-]*://)[^/\s]*@',r'\1[redacted]@',text)
    text=re.sub(r"""(?i)\b(?:pass(?:word2?)?|api_key|secret_access_key|access_key_id|twoFactorAuthentication)["']?\s*(?:=|%3d|:)\s*(?:"[^"\r\n]*"|'[^'\r\n]*'|[^&\s"'<>;,]+)""", '[redacted]',text)
    text=re.sub(r'(?i)\b(?:Proxy-)?Authorization\s*:\s*(?:Basic|Bearer)\s+[^\s,;|]+','[redacted]',text)
    return text

def gateway_status():
    hint=GATEWAY_HINT; deadline=time.monotonic()+3.75
    u=urlsplit(GATEWAY_URL);host,port=u.hostname,u.port
    def result(reason):
        return {'available':reason=='ok','url':GATEWAY_URL,'reason':reason,'hint':hint+('. Gateway đang chạy nhưng chưa sẵn sàng; đợi healthcheck rồi thử lại.' if reason=='unhealthy' else '')}
    # libc DNS has no per-call timeout. Concurrent probes share one in-flight
    # daemon resolver, so a stuck lookup cannot accumulate threads.
    global _gateway_dns_pending
    with _gateway_dns_lock:
        if _gateway_dns_pending is None:
            done=threading.Event();addresses=[];_gateway_dns_pending=(done,addresses)
            def resolve():
                global _gateway_dns_pending
                try:addresses.extend(socket.getaddrinfo(host,port,proto=socket.IPPROTO_TCP))
                except OSError:pass
                finally:
                    with _gateway_dns_lock:_gateway_dns_pending=None;done.set()
            try:threading.Thread(target=resolve,daemon=True).start()
            except RuntimeError:_gateway_dns_pending=None;return result('dns')
        else:done,addresses=_gateway_dns_pending
    if not done.wait(min(1.5,max(0,deadline-time.monotonic()))) or not addresses:return result('dns')
    def remaining(cap):
        left=min(cap,deadline-time.monotonic())
        if left<=0:raise TimeoutError()
        return left
    # Reuse the resolved address to avoid another potentially unbounded DNS lookup.
    connected=None;tcp_deadline=min(deadline,time.monotonic()+2)
    for address in dict.fromkeys(a[4][0] for a in addresses):
        try:
            timeout=min(remaining(2),tcp_deadline-time.monotonic())
            if timeout<=0:break
            with socket.create_connection((address,port),timeout=timeout):pass
            connected=address;break
        except OSError:continue
    if connected is None:return result('unreachable')
    deadline=min(deadline,time.monotonic()+3)
    try:
        with socket.create_connection((connected,port),timeout=remaining(3)) as s:
            s.settimeout(remaining(3));s.sendall(f'PROPFIND / HTTP/1.1\r\nHost: {host}:{port}\r\nDepth: 0\r\nConnection: close\r\nContent-Length: 0\r\n\r\n'.encode('ascii'))
            line=b''
            while b'\n' not in line and len(line)<1024:
                s.settimeout(remaining(3));b=s.recv(1024-len(line))
                if not b:break
                line+=b
            status=re.match(rb'^HTTP/1\.[01] (401|207)(?:[ \t][^\r\n]*)?\r?\n',line)
            return result('ok' if status else 'unhealthy')
    except OSError:return result('unhealthy')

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
        raw=(r.stderr or b'').decode('utf-8','replace');lines=[x for x in raw.splitlines() if x.strip()]
        tail=redact_tail(' | '.join(lines[-3:]),d.get('values') or {},c)
        message=gateway_message()+' Chi tiết: ' if typ=='webdav' and gateway_dns(c.get('url',''),raw) else 'Không kết nối được: '
        raise Problem((message+tail)[:500])
    entries=[x for x in r.stdout.decode('utf-8','replace').splitlines() if x.strip()]
    return {'ok':True,'count':len(entries),'entries':entries[:30]}
