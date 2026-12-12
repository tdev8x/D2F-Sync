import base64
import contextlib
import hashlib
import os
import secrets
import tempfile
from pathlib import Path
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from common import Problem, atom, dump, filehash, ident, json, need
import remotes

KEYFILE=Path('/vault/archive-keys.aes')
IDENTFILE=Path('/vault/archive-identities.aes')
SEVENFILE=Path('/vault/seven-passwords.aes')
MAGIC=b'RBV2GCM1'
XMAGIC=b'RBV2X255'
CHUNK=1024*1024

def keys():
    if not KEYFILE.exists():return {}
    return json.loads(remotes.unseal(remotes.key(),KEYFILE.read_bytes(),b'archive-keys'))
def install(mapping):
    current=keys()
    for name,value in mapping.items():
        ident(name)
        need(isinstance(value,str) and len(base64.b64decode(value,validate=True))==32,'Khóa archive không hợp lệ.')
        need(name not in current or current[name]==value,'Trùng ID khóa khác nội dung.',409)
    atom(KEYFILE,remotes.seal(remotes.key(),dump({**current,**mapping}).encode(),b'archive-keys'))
def create():
    kid=secrets.token_hex(12)
    install({kid:base64.b64encode(secrets.token_bytes(32)).decode()})
    return kid
def create_from_passphrase(passphrase):
    need(isinstance(passphrase,str) and 14<=len(passphrase)<=512,'Mật khẩu 14–512 ký tự.')
    salt=os.urandom(16)
    key=Scrypt(salt=salt,length=32,n=2**15,r=8,p=1).derive(passphrase.encode())
    kid='pp2-'+salt.hex()
    install({kid:base64.b64encode(key).decode()})
    return {'key_id':kid}
def rotate_keys():
    new_kid=create()
    return {'new_key_id':new_kid,'active':sorted(keys())}
def retire_key(kid):
    kid=ident(kid)
    current=keys()
    need(kid in current,'Không tìm thấy khóa archive '+kid+'.')
    need(len(current)>1,'Không thể ngừng khóa archive cuối cùng.')
    del current[kid]
    atom(KEYFILE,remotes.seal(remotes.key(),dump(current).encode(),b'archive-keys'))
    return {'retired':kid,'remaining':sorted(current.keys())}
def seven_passwords():
    if not SEVENFILE.exists():return {}
    return json.loads(remotes.unseal(remotes.key(),SEVENFILE.read_bytes(),b'seven-passwords'))

def install_seven(mapping):
    need(isinstance(mapping,dict),'Gói mật khẩu 7-Zip không hợp lệ.')
    if not mapping:return
    current=seven_passwords()
    for kid,password in mapping.items():
        need(ident(kid).startswith('z7-') and len(kid)==35,'ID 7-Zip không hợp lệ.')
        need(isinstance(password,str) and 14<=len(password)<=96 and password.isprintable()
             and password.strip()==password,'Mật khẩu 7-Zip cần 14–96 ký tự in được, không có khoảng trắng ở hai đầu.')
        need(kid not in current or current[kid]==password,'ID 7-Zip trùng nhưng mật khẩu khác.')
    atom(SEVENFILE,remotes.seal(remotes.key(),dump({**current,**mapping}).encode(),b'seven-passwords'))

def create_seven(password):
    kid='z7-'+secrets.token_hex(16)
    install_seven({kid:password})
    return kid

def seven_password(kid):
    password=seven_passwords().get(ident(kid))
    need(password,'Thiếu mật khẩu 7-Zip. Hãy nhập gói khôi phục có chứa khóa này.')
    return password

def rawkey(kid):
    if ident(kid).startswith('z7-'):
        return Scrypt(salt=kid.encode(),length=32,n=2**15,r=8,p=1).derive(seven_password(kid).encode())
    data=keys()
    need(ident(kid) in data,'Thiếu khóa giải mã '+kid+'. Nhập bộ khôi phục.')
    return base64.b64decode(data[kid])
def writer_key(key,salt):
    return HKDF(algorithm=hashes.SHA256(),length=32,salt=salt,info=b'rclone-backup-v2:archive').derive(key)
class Sink:
    def __init__(self,stream,kid):
        self.stream=stream
        salt=os.urandom(32);nonce=os.urandom(12);header=MAGIC+salt+nonce
        self.encryptor=Cipher(algorithms.AES(writer_key(rawkey(kid),salt)),modes.GCM(nonce)).encryptor()
        self.encryptor.authenticate_additional_data(header)
        stream.write(header);self.plain=hashlib.sha256()
    def write(self,b):
        self.stream.write(self.encryptor.update(b));self.plain.update(b);return len(b)
    def finish(self):
        self.stream.write(self.encryptor.finalize());self.stream.write(self.encryptor.tag)

def identities():
    if not IDENTFILE.exists():return {}
    return json.loads(remotes.unseal(remotes.key(),IDENTFILE.read_bytes(),b'archive-identities'))
def _save_identities(m):
    atom(IDENTFILE,remotes.seal(remotes.key(),dump(m).encode(),b'archive-identities'))
def install_identities(mapping):
    current=identities()
    for name,value in mapping.items():
        ident(name)
        need(isinstance(value,str) and len(base64.b64decode(value,validate=True))==32,'Khóa riêng không hợp lệ.')
        X25519PrivateKey.from_private_bytes(base64.b64decode(value))
        need(name not in current or current[name]==value,'Trùng tên khóa khác nội dung.',409)
    _save_identities({**current,**mapping})
def create_identity(name):
    name=ident(name);cur=identities()
    need(name not in cur,'Trùng tên khóa công khai.')
    raw=secrets.token_bytes(32)
    pub=X25519PrivateKey.from_private_bytes(raw).public_key().public_bytes_raw()
    cur[name]=base64.b64encode(raw).decode();_save_identities(cur)
    return {'name':name,'public':base64.b64encode(pub).decode()}
def _pub_bytes(name):
    cur=identities();need(name in cur,'Không có khóa công khai '+name+'.')
    return X25519PrivateKey.from_private_bytes(base64.b64decode(cur[name])).public_key().public_bytes_raw()
def public_list():
    out=[]
    for n,v in identities().items():
        out.append({'name':n,'public':base64.b64encode(X25519PrivateKey.from_private_bytes(base64.b64decode(v)).public_key().public_bytes_raw()).decode()})
    return out
def recipient_bytes(name_or_b64):
    cur=identities()
    if name_or_b64 in cur:return _pub_bytes(name_or_b64)
    try:
        raw=base64.b64decode(name_or_b64,validate=True)
        need(len(raw)==32,'Khóa công khai phải 32 byte.')
        return raw
    except Exception:
        raise Problem('Không tìm thấy khóa công khai '+str(name_or_b64)+'.')
def _x_key(shared,eph_pub):
    return HKDF(algorithm=hashes.SHA256(),length=32,salt=eph_pub[:16],info=b'rclone-backup-v2:x25519').derive(shared)
class PubSink:
    def __init__(self,stream,recipient):
        self.stream=stream
        rp=X25519PublicKey.from_public_bytes(recipient)
        eph=X25519PrivateKey.generate();pub=eph.public_key().public_bytes_raw()
        nonce=os.urandom(12);header=XMAGIC+pub+nonce
        self.encryptor=Cipher(algorithms.AES(_x_key(eph.exchange(rp),pub)),modes.GCM(nonce)).encryptor()
        self.encryptor.authenticate_additional_data(header)
        stream.write(header);self.plain=hashlib.sha256()
    def write(self,b):
        self.stream.write(self.encryptor.update(b));self.plain.update(b);return len(b)
    def finish(self):
        self.stream.write(self.encryptor.finalize());self.stream.write(self.encryptor.tag)
def _ecies_seal(recipient,data):
    rp=X25519PublicKey.from_public_bytes(recipient)
    eph=X25519PrivateKey.generate();pub=eph.public_key().public_bytes_raw()
    nonce=os.urandom(12);header=XMAGIC+pub+nonce
    enc=Cipher(algorithms.AES(_x_key(eph.exchange(rp),pub)),modes.GCM(nonce)).encryptor();enc.authenticate_additional_data(header)
    return header+enc.update(data)+enc.finalize()+enc.tag
def _ecies_open(blob):
    need(isinstance(blob,(bytes,bytearray)) and len(blob)>=68 and bytes(blob[:8])==XMAGIC,'Bản mã công khai sai định dạng.')
    pub=bytes(blob[8:40]);nonce=bytes(blob[40:52]);tag=bytes(blob[-16:]);ct=bytes(blob[52:-16]);header=bytes(blob[:52])
    for name,val in identities().items():
        try:
            priv=X25519PrivateKey.from_private_bytes(base64.b64decode(val))
            dec=Cipher(algorithms.AES(_x_key(priv.exchange(X25519PublicKey.from_public_bytes(pub)),pub)),modes.GCM(nonce,tag)).decryptor()
            dec.authenticate_additional_data(header);return dec.update(ct)+dec.finalize()
        except InvalidTag:continue
    raise Problem('Không có khóa riêng phù hợp để giải mã manifest công khai.')

@contextlib.contextmanager
def archive_writer(path,kid='',recipient=None):
    with path.open('xb') as stream:
        if recipient is not None:sink=PubSink(stream,recipient)
        elif kid:sink=Sink(stream,kid)
        else:sink=stream
        yield sink
        if kid or recipient is not None:sink.finish()
        stream.flush();os.fsync(stream.fileno())
@contextlib.contextmanager
def _readable_public(path,art):
    path=Path(path)
    with tempfile.TemporaryDirectory(prefix='read-archive-') as td:
        plain=Path(td)/'archive.tar.gz'
        for name,val in identities().items():
            hasher=hashlib.sha256()
            try:
                with path.open('rb') as src,plain.open('xb') as dst:
                    header=src.read(52);need(len(header)==52 and header[:8]==XMAGIC,'Archive công khai sai định dạng.')
                    pub=header[8:40];nonce=header[40:52]
                    size=src.seek(0,2);need(size>=68,'Archive công khai bị cắt.')
                    src.seek(size-16);tag=src.read(16);src.seek(52)
                    priv=X25519PrivateKey.from_private_bytes(base64.b64decode(val))
                    dec=Cipher(algorithms.AES(_x_key(priv.exchange(X25519PublicKey.from_public_bytes(pub)),pub)),modes.GCM(nonce,tag)).decryptor()
                    dec.authenticate_additional_data(header)
                    remaining=size-68
                    while remaining:
                        chunk=src.read(min(CHUNK,remaining));need(chunk,'Archive bị cắt.')
                        remaining-=len(chunk);b=dec.update(chunk);dst.write(b);hasher.update(b)
                    dec.finalize()
                need(hasher.hexdigest()==art['sha256'],'SHA-256 bản giải mã không khớp.')
                yield plain;return
            except InvalidTag:
                try:plain.unlink()
                except FileNotFoundError:pass
                continue
        raise Problem('Không có khóa riêng phù hợp để giải mã archive công khai.')
@contextlib.contextmanager
def readable(path,art):
    path=Path(path)
    if art.get('recipient'):
        with _readable_public(path,art) as p:yield p
        return
    kid=art.get('key_id')
    if not kid:
        yield path;return
    with tempfile.TemporaryDirectory(prefix='read-archive-') as td:
        plain=Path(td)/'archive.tar.gz';hasher=hashlib.sha256()
        with path.open('rb') as src,plain.open('xb') as dst:
            header=src.read(52);need(len(header)==52 and header[:8]==MAGIC,'Archive mã hóa sai định dạng.')
            size=src.seek(0,2);need(size>=68,'Archive mã hóa bị cắt.')
            src.seek(size-16);tag=src.read(16);src.seek(52)
            decryptor=Cipher(algorithms.AES(writer_key(rawkey(kid),header[8:40])),modes.GCM(header[40:],tag)).decryptor()
            decryptor.authenticate_additional_data(header)
            remaining=size-68
            while remaining:
                chunk=src.read(min(CHUNK,remaining));need(chunk,'Archive bị cắt.')
                remaining-=len(chunk);b=decryptor.update(chunk);dst.write(b);hasher.update(b)
            try:decryptor.finalize()
            except InvalidTag:raise Problem('Sai khóa hoặc archive bị sửa.')
        need(hasher.hexdigest()==art['sha256'],'SHA-256 bản giải mã không khớp.')
        yield plain

def wrap_manifest(m,kid='',recipient=None):
    if recipient is not None:
        blob=_ecies_seal(recipient,dump(m).encode())
        return dump(dict(format_version=2,recipient=base64.b64encode(recipient).decode(),encrypted_manifest=base64.b64encode(blob).decode()))
    if not kid:return dump(m)
    ct=remotes.seal(rawkey(kid),dump(m).encode(),b'manifest-v2')
    return dump(dict(format_version=2,key_id=kid,encrypted_manifest=base64.b64encode(ct).decode()))
def unwrap(m):
    if 'encrypted_manifest' not in m:return m
    if m.get('recipient'):
        return json.loads(_ecies_open(base64.b64decode(m['encrypted_manifest'],validate=True)))
    return json.loads(remotes.unseal(rawkey(m['key_id']),base64.b64decode(m['encrypted_manifest'],validate=True),b'manifest-v2'))
