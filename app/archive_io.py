import base64, os, stat, tarfile
from common import Problem, need

def capture(tar,source,check):
    stats={'files':0,'bytes':0,'sample':[],'truncated':False}
    def visit(parent,name,arc):
        check()
        initial=os.stat(name,dir_fd=parent,follow_symlinks=False)
        need(stat.S_ISDIR(initial.st_mode) or stat.S_ISREG(initial.st_mode),'Nguồn chứa liên kết hoặc tệp đặc biệt.')
        flags=os.O_RDONLY|os.O_NONBLOCK|os.O_NOFOLLOW
        fd=os.open(name,flags,dir_fd=parent)
        try:
            st=os.fstat(fd)
            need(stat.S_ISDIR(st.st_mode) or stat.S_ISREG(st.st_mode),'Nguồn chứa tệp đặc biệt.')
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
            if stat.S_ISDIR(st.st_mode):
                info.type=tarfile.DIRTYPE;tar.addfile(info)
                for entry in sorted(os.listdir(fd)):
                    child=entry if arc=='.' else arc+'/'+entry
                    visit(fd,entry,child)
            else:
                info.size=st.st_size
                with os.fdopen(os.dup(fd),'rb') as f:tar.addfile(info,f)
                stats['bytes']+=st.st_size
            after=os.fstat(fd)
            need((st.st_mtime_ns,st.st_ctime_ns,st.st_size)==(after.st_mtime_ns,after.st_ctime_ns,after.st_size),'Nguồn thay đổi khi đang sao lưu. Hãy thử lại hoặc dùng dump/stop.')
            stats['files']+=1
            if len(stats['sample'])<75:stats['sample'].append(dict(path=arc,bytes=info.size,uid=info.uid,gid=info.gid))
            else:stats['truncated']=True
        finally:os.close(fd)
    visit(None,str(source),'.' if source.is_dir() else source.name)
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
