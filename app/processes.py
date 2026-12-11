import contextlib, os, signal, subprocess, threading, time
from common import Problem
thread=threading.local()

@contextlib.contextmanager
def cancellation(event):
    old=getattr(thread,'cancel',None);thread.cancel=event
    try:yield
    finally:thread.cancel=old

def run(argv,**opts):
    event=getattr(thread,'cancel',None)
    if event is None:return subprocess.run(argv,**opts)
    if event.is_set():raise Problem('Đã yêu cầu hủy.')
    timeout=opts.pop('timeout',None);data=opts.pop('input',None)
    if data is not None:opts['stdin']=subprocess.PIPE
    proc=subprocess.Popen(argv,start_new_session=True,**opts)
    start=time.monotonic()
    try:
        while True:
            if event.is_set():raise Problem('Đã yêu cầu hủy.')
            if timeout and time.monotonic()-start>=timeout:raise subprocess.TimeoutExpired(argv,timeout)
            try:
                out,err=proc.communicate(data,timeout=.5)
                return subprocess.CompletedProcess(argv,proc.returncode,out,err)
            except subprocess.TimeoutExpired:data=None
    finally:
        if proc.poll() is None:
            try:os.killpg(proc.pid,signal.SIGTERM);proc.wait(3)
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid,signal.SIGKILL);proc.wait()
            except ProcessLookupError:pass
