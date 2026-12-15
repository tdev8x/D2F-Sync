import os, shutil
from pathlib import Path
from common import child, need
import file_policy


def copy(src,dst):
    need(dst.is_dir() and not dst.is_symlink() and not any(dst.iterdir()),'Volume đích cần trống.')
    first=True
    def enter(fd,st,arc,kind):
        nonlocal first
        if first:
            need(arc=='.' and kind=='directory','Cần thư mục bản xuất.');first=False
        if arc=='.':
            need(kind=='directory','Cần thư mục bản xuất.');return
        target=child(dst,arc)
        if kind=='directory':target.mkdir()
        else:
            with os.fdopen(os.dup(fd),'rb') as r,target.open('xb') as w:
                shutil.copyfileobj(r,w,1024*1024)
            os.chmod(target,st.st_mode&0o777)
    def leave(fd,st,arc,kind):
        if kind=='directory':os.chmod(dst if arc=='.' else child(dst,arc),st.st_mode&0o777)
    need(src.is_dir() and not src.is_symlink(),'Cần thư mục bản xuất.')
    file_policy.walk(src,file_policy.STRICT,lambda:None,enter,leave)

if __name__=='__main__':copy(Path('/verified'),Path('/output'))
