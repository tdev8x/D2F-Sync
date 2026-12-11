import ctypes, os, platform, shutil, stat, uuid
from common import *

def snapshot(p):
    if not p.exists():return None
    need(p.is_dir() and not p.is_symlink() and (p/'restored-manifest.json').is_file(),'Chỉ cập nhật thư mục xuất do V2 tạo.')
    h=hashlib.sha256();size=0;entries=0
    for f in sorted(p.rglob('*')):
        s=f.lstat();need(stat.S_ISREG(s.st_mode) or stat.S_ISDIR(s.st_mode),'Đích có liên kết hoặc tệp đặc biệt.')
        entries+=1;need(entries<=200000,'Đích vượt giới hạn.')
        h.update(dump([str(f.relative_to(p)),s.st_mode,s.st_size,s.st_mtime_ns,s.st_ino]).encode());size+=s.st_size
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
        for old in sorted(dest.rglob('*')):
            sub=str(old.relative_to(dest))
            if sub=='restored-manifest.json':continue
            new=child(tmp,sub)
            if old.is_dir():
                need(not new.exists() or new.is_dir(),'Tệp và thư mục xung đột.');new.mkdir(exist_ok=True)
            else:
                need(not new.is_dir(),'Tệp và thư mục xung đột.')
                shutil.copy2(old,new,follow_symlinks=False)
    need(snapshot(dest)==expected,'Đích đã đổi trong lúc chuẩn bị.',409)
    hold=dest.parent/('.rollback-'+uuid.uuid4().hex);tmp.rename(hold)
    try:exchange(hold,dest)
    except BaseException:
        hold.rename(tmp)
        raise
    return dict(rollback=hold.name)
