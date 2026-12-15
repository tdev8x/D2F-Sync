import ctypes, os, platform, shutil, stat, uuid
from common import *
import file_policy

def snapshot(p):
    need(not p.is_symlink(),'Đích không được là liên kết.')
    if not p.exists():return None
    need(p.is_dir() and not p.is_symlink() and (p/'restored-manifest.json').is_file(),'Chỉ cập nhật thư mục xuất do V2 tạo.')
    h=hashlib.sha256();size=0;entries=0
    def reject(arc,kind,action,reason):file_policy.require_regular(kind,arc)
    def inspect(fd,st,arc,kind):
        nonlocal size,entries
        if arc!='.':
            entries+=1;need(entries<=200000,'Đích vượt giới hạn.');size+=st.st_size
        else:need(kind=='directory','Đích cần là thư mục.')
        h.update(dump([arc,*file_policy.fingerprint(st)]).encode())
    file_policy.walk(p,file_policy.STRICT,lambda:None,inspect,issue=reject,inspect=True)
    return dict(hash=h.hexdigest(),bytes=size,entries=entries)
def exchange(a,b):
    libc=ctypes.CDLL(None,use_errno=True)
    args=(-100,os.fsencode(a),-100,os.fsencode(b),2)
    if hasattr(libc,'renameat2'):
        rc=libc.renameat2(*args)
    else:
        number={'x86_64':316,'aarch64':276,'armv7l':382}.get(platform.machine())
        need(number is not None and hasattr(libc,'syscall'),'Nền tảng thiếu renameat2.')
        rc=libc.syscall(number,*args)
    need(rc==0,'Hệ tệp không hỗ trợ đổi thư mục nguyên tử.')
def commit(tmp,dest,plan):
    mode=plan.get('mode','new');expected=plan.get('before')
    need(snapshot(dest)==expected,'Nội dung đích đã thay đổi. Xem trước lại.',409)
    if mode=='new':
        need(expected is None,'Đích cần trống.');tmp.rename(dest);return {}
    need(expected is not None and mode in ('merge','replace'),'Không áp dụng được kế hoạch.')
    if mode=='merge':
        need(shutil.disk_usage(tmp).free>expected['bytes'],'Thiếu dung lượng gộp và hoàn tác.')
        def merge_entry(fd,st,arc,kind):
            if arc=='.':return
            new=child(tmp,arc)
            if kind=='directory':
                need(not new.exists() or new.is_dir(),'Tệp và thư mục xung đột.');new.mkdir(exist_ok=True)
            else:
                need(not new.exists() or new.is_file(),'Tệp và thư mục xung đột.')
                out=os.open(new,os.O_WRONLY|os.O_CREAT|os.O_TRUNC|os.O_NOFOLLOW,0o600)
                with os.fdopen(os.dup(fd),'rb') as r,os.fdopen(out,'wb') as w:
                    shutil.copyfileobj(r,w,1024*1024)
                shutil.copystat(f'/proc/self/fd/{fd}',new)
                os.chmod(new,st.st_mode&0o777,follow_symlinks=False)
        file_policy.walk(dest,dict(file_policy.STRICT,exclude=['restored-manifest.json']),lambda:None,merge_entry)
    need(snapshot(dest)==expected,'Đích đã đổi trong lúc chuẩn bị.',409)
    hold=dest.parent/('.rollback-'+uuid.uuid4().hex);tmp.rename(hold)
    try:exchange(hold,dest)
    except BaseException:
        hold.rename(tmp)
        raise
    return dict(rollback=hold.name)
