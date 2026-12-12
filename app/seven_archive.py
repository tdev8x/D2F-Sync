import contextlib
import fcntl
import hashlib
import struct
import subprocess
import termios
import time

from common import Problem, need
from archive_crypto import seven_password, CHUNK


class Payload:
    def __init__(self, stream, limit=None):
        self.stream=stream
        self.plain=hashlib.sha256()
        self.limit=limit

    def write(self,data):
        self.plain.update(data)
        return self.stream.write(data)

    def read(self,size):
        data=self.stream.read(min(size,CHUNK))
        self.limit-=len(data)
        need(self.limit>=0,'Dữ liệu 7-Zip vượt kích thước cho phép.')
        self.plain.update(data)
        return data


@contextlib.contextmanager
def command(args,kid,reading):
    password=seven_password(kid)
    proc=subprocess.Popen(['7z',*args],stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE if reading else subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL)
    try:
        proc.stdin.write(password.encode('utf-8')+b'\n')
        proc.stdin.flush()
        if reading:
            proc.stdin.close()
        else:
            deadline=time.monotonic()+15
            while struct.unpack('I',fcntl.ioctl(proc.stdin,termios.FIONREAD,bytes(4)))[0]:
                need(proc.poll() is None and time.monotonic()<deadline,'7-Zip chưa nhận được mật khẩu.')
                time.sleep(.01)
        yield proc
        proc.stdin.close()
        need(proc.wait(timeout=60)==0,'Không thể xử lý tệp 7-Zip. Kiểm tra mật khẩu và dung lượng.')
    except (BrokenPipeError,subprocess.TimeoutExpired):
        raise Problem('7-Zip bị gián đoạn.')
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
        if proc.stdout:proc.stdout.close()
        with contextlib.suppress(BrokenPipeError):
            proc.stdin.close()


@contextlib.contextmanager
def writer(path,kid):
    need(not path.exists(),'Tệp 7-Zip đã tồn tại.')
    with command(['a','-t7z','-mx=0','-p','-mhe=on','-sidata.tar.gz','--',str(path)],kid,False) as proc:
        yield Payload(proc.stdin)


@contextlib.contextmanager
def reader(path,art,check):
    with command(['x','-t7z','-so','--',str(path),'data.tar.gz'],art['key_id'],True) as proc:
        data=Payload(proc.stdout,art['bytes'])
        yield data
        while data.read(CHUNK):check()
    need(data.plain.hexdigest()==art['sha256'],'SHA-256 của dữ liệu bên trong tệp 7-Zip không khớp.')
