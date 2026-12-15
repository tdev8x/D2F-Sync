import base64, os, tarfile
from common import need
import file_policy

def capture(tar,source,check,policy=None):
    stats={'files':0,'bytes':0,'sample':[],'truncated':False,'omissions':file_policy.omissions()}
    def issue(arc,kind,action,reason):
        if action=='skip':file_policy.record(stats['omissions'],arc,kind,reason)
    def enter(fd,st,arc,kind):
        info=tarfile.TarInfo(arc)
        info.mode=st.st_mode&0o7777;info.uid=st.st_uid;info.gid=st.st_gid;info.mtime=st.st_mtime
        try:
            for attr in os.listxattr(fd):
                if attr.startswith('user.') or attr in ('system.posix_acl_default','system.posix_acl_access'):
                    val=os.getxattr(fd,attr)
                    need(len(val)<=65536,'Thuộc tính tệp quá lớn.')
                    info.pax_headers['RBV2.xattr.'+attr]=base64.b64encode(val).decode()
        except OSError as exc:
            if exc.errno not in (95,61):raise
        if kind=='directory':
            info.type=tarfile.DIRTYPE;tar.addfile(info)
        else:
            info.size=st.st_size
            with os.fdopen(os.dup(fd),'rb') as f:tar.addfile(info,f)
            stats['bytes']+=st.st_size
        stats['files']+=1
        if len(stats['sample'])<75:stats['sample'].append(dict(path=arc,bytes=info.size,uid=info.uid,gid=info.gid))
        else:stats['truncated']=True
    file_policy.walk(source,policy if policy is not None else {},check,enter,issue=issue)
    return stats

def apply_attrs(p,m):
    if os.environ.get('RESTORE_OWNERS')=='true':
        os.chown(p,m.uid,m.gid,follow_symlinks=False)
    os.chmod(p,m.mode&0o777,follow_symlinks=False)
    for k,v in m.pax_headers.items():
        if not k.startswith('RBV2.xattr.'):continue
        attr=k.removeprefix('RBV2.xattr.')
        if attr.startswith('user.') or (os.environ.get('RESTORE_ACL')=='true' and attr in ('system.posix_acl_default','system.posix_acl_access')):
            data=base64.b64decode(v,validate=True);need(len(data)<=65536,'Thuộc tính archive quá lớn.')
            os.setxattr(p,attr,data,follow_symlinks=False)
    os.utime(p,(m.mtime,m.mtime),follow_symlinks=False)
