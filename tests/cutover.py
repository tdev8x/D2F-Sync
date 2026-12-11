import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
import uuid

ROOT=Path(__file__).resolve().parents[1]
engine='local/rclone-backup:2-dev'
project='rbv2-switch-'+uuid.uuid4().hex[:12]


def call(*args,check=True):
    return subprocess.run(args,check=check,stdout=subprocess.PIPE,text=True).stdout.strip()


def get(port):
    deadline=time.monotonic()+25
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    while True:
        try:
            with opener.open(f'http://127.0.0.1:{port}/value',timeout=4) as response:
                return response.read().decode()
        except OSError:
            if time.monotonic()>=deadline:raise
            time.sleep(.3)


with tempfile.TemporaryDirectory() as temporary:
    root=Path(temporary)
    original=root/'original';original.mkdir()
    (original/'value').write_text('original')
    (original/'ok').touch()
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    service={'image':engine,'labels':{'backup.v2.allow-cutover':'true'},
             'command':['python3','-m','http.server','8080','--directory','/data'],
             'ports':[f'127.0.0.1:{port}:8080'],'volumes':[{'type':'bind','source':str(original),'target':'/data'}],
             'healthcheck':{'test':['CMD','python3','-c',"from pathlib import Path;assert Path('/data/ok').exists()"],
                            'interval':'1s','timeout':'2s','retries':2}}
    cfg=root/'compose.json'
    cfg.write_text(json.dumps({'services':{'app':service}}))
    compose=['docker','compose','-p',project,'-f',str(cfg)]
    runner=("import runpy,subprocess,sys;real=subprocess.run\n"
            "def traced(*a,**kw):\n r=real(*a,**kw)\n if r.returncode: print(r.stderr,file=sys.stderr)\n return r\n"
            "subprocess.run=traced;sys.argv=sys.argv[1:];runpy.run_path(sys.argv[0],run_name='__main__')")
    cli=[sys.executable,'-c',runner,str(ROOT/'cutover.py')]
    options=['--project',project,'--service','app','--state-dir',str(root/'state'),'--timeout','20']
    volumes=[]
    try:
        call(*compose,'up','-d','--wait','--pull','never')
        assert get(port)=='original'
        for good in (True,False):
            vol=call('docker','volume','create','--label','backup.v2.restored='+uuid.uuid4().hex)
            volumes.append(vol)
            code="from pathlib import Path;Path('/output/value').write_text('recovered')"
            if good:code+=";Path('/output/ok').touch()"
            call('docker','run','--rm','--network','none','-v',vol+':/output',engine,'python3','-c',code)
            run=subprocess.run(cli+['switch',*options,'-f',str(cfg),'--volume','/data='+vol],text=True,capture_output=True)
            if good:
                assert run.returncode==0,run.stderr
                assert get(port)=='recovered'
                assert json.loads(call(*cli,'rollback',*options))['state']=='rolled_back'
                assert json.loads(call(*cli,'rollback',*options))['state']=='rolled_back'
            else:
                assert run.returncode and json.loads(call(*cli,'status',*options))['state']=='rolled_back',run.stderr
            assert get(port)=='original'
        restored=root/'restore';(restored/'data-1').mkdir(parents=True)
        (restored/'restored-manifest.json').write_text('{"_trusted":true}')
        (restored/'data-1'/'value').write_text('bind-copy')
        (restored/'data-1'/'ok').touch()
        call(*cli,'switch',*options,'-f',str(cfg),'--restore',str(restored),'--bind','/data=data-1')
        assert get(port)=='bind-copy'
        call(*cli,'rollback',*options)
        assert get(port)=='original'
        print('PASS fixed HTTP port, restored Docker volume and bind, healthcheck, manual and automatic rollback')
    finally:
        call(*compose,'down')
        for vol in volumes:call('docker','volume','rm',vol)
