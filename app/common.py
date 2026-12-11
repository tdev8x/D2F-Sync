import hashlib, json, os, re, secrets, tempfile
from pathlib import Path, PurePosixPath

os.umask(0o077)

class Problem(Exception):
    def __init__(self, message, status=422):
        super().__init__(message)
        self.status = status

def need(ok, message, status=422):
    if not ok:
        raise Problem(message, status)

def dump(o):
    return json.dumps(o, ensure_ascii=False, sort_keys=True, separators=(',', ':'))

def digest(data):
    return hashlib.sha256(data).hexdigest()

def atom(p, data):
    p = Path(p)
    fd, tmp = tempfile.mkstemp(dir=p.parent, prefix='.tmp-')
    try:
        with os.fdopen(fd,'wb') as f:
            f.write(data if isinstance(data,bytes) else data.encode())
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp,p)
    finally:
        Path(tmp).unlink(missing_ok=True)

def rel(s, empty=True):
    need(isinstance(s,str) and len(s)<=2048 and not any(ord(x)<32 or x in '\\:' for x in s),'Đường dẫn không hợp lệ.')
    if not s and empty: return ''
    need(s and not any(x in ('','.','..') for x in s.split('/')),'Cần đường dẫn tương đối hợp lệ.')
    return s

def child(root, s, create=False):
    root=Path(root)
    p=root
    for x in rel(s).split('/') if s else []:
        p=p/x
        need(not p.is_symlink(),'Không cho phép đường dẫn qua liên kết.')
        if create: p.mkdir(exist_ok=True)
    return p

def ident(s):
    need(isinstance(s,str) and re.fullmatch('[a-zA-Z0-9][a-zA-Z0-9_-]{0,79}',s),'ID không hợp lệ.')
    return s

def filehash(p):
    with open(p,'rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()

def secret_file(p, n=32):
    p=Path(p)
    if not p.exists():
        key=secrets.token_bytes(n)
        try:
            with p.open('xb') as f: f.write(key)
        except FileExistsError: pass
    return p.read_bytes()
