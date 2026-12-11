import os, shutil, stat
from pathlib import Path
from common import need
def copy(src,dst):
    need(not any(dst.iterdir()),'Volume đích cần trống.')
    for root,dirs,files in os.walk(src,followlinks=False):
        a=Path(root);b=dst/a.relative_to(src);b.mkdir(parents=True,exist_ok=True)
        for name in dirs:
            s=a/name;need(stat.S_ISDIR(s.lstat().st_mode),'Liên kết trong bản xuất.')
        for name in files:
            s=a/name;need(stat.S_ISREG(s.lstat().st_mode),'Mục không phải tệp thường.')
            with s.open('rb') as r,(b/name).open('xb') as w:shutil.copyfileobj(r,w,1024*1024)
            os.chmod(b/name,s.stat().st_mode&0o777)
    for root,dirs,_ in os.walk(src,topdown=False):
        a=Path(root);b=dst/a.relative_to(src);os.chmod(b,a.stat().st_mode&0o777)
if __name__=='__main__':copy(Path('/verified'),Path('/output'))
