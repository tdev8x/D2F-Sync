import json
import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile

def call(*args):
    return subprocess.check_output(args,text=True).strip()

tool=Path(__file__).resolve().parents[1]/'rehearse.py'
details=json.loads(call('docker','image','inspect','redis:7-alpine'))[0]
image=next(s for s in details['RepoDigests'] if '@sha256:' in s)
with tempfile.TemporaryDirectory() as temp:
    root=Path(temp)/'restored'
    root.mkdir()
    (root/'restored-manifest.json').write_text(json.dumps({'_trusted':True}))
    (root/'data-1').mkdir()
    service={'image':image,'environment':{},'volumes':[{'type':'bind','source':'./data-1','target':'/data'}]}
    (root/'compose.recovery.json').write_text(json.dumps({'services':{'redis':service}}))
    result=call(sys.executable,str(tool),'start',str(root),'--tcp','redis=6379')
    stage=Path(result.splitlines()[-1])
    try:
        cid=call('docker','ps','-q','--filter','label=com.docker.compose.project='+stage.name)
        assert cid and call('docker','exec',cid,'redis-cli','PING')=='PONG'
        assert call('docker','exec',cid,'redis-cli','SET','evidence','restore-verified')=='OK'
        assert call('docker','exec',cid,'redis-cli','SAVE')=='OK'
        call('docker','cp',cid+':/data/dump.rdb',str(root/'data-1'/'dump.rdb'))
        networks=json.loads(call('docker','network','inspect',stage.name+'_recovery'))
        assert networks[0]['Internal']
    finally:
        call(sys.executable,str(tool),'stop',str(stage))
    assert not call('docker','ps','-aq','--filter','label=com.docker.compose.project='+stage.name)
    assert stage.is_dir() and root.is_dir()
    evidence=root/'data-1'/'dump.rdb'
    before=hashlib.sha256(evidence.read_bytes()).digest()
    stage=Path(call(sys.executable,str(tool),'start',str(root),'--tcp','redis=6379').splitlines()[-1])
    try:
        cid=call('docker','ps','-q','--filter','label=com.docker.compose.project='+stage.name)
        assert call('docker','exec',cid,'redis-cli','GET','evidence')=='restore-verified'
        assert call('docker','exec',cid,'redis-cli','DEL','evidence')=='1'
        assert call('docker','exec',cid,'redis-cli','SAVE')=='OK'
        assert before==hashlib.sha256(evidence.read_bytes()).digest()
    finally:
        call(sys.executable,str(tool),'stop',str(stage))
    print('PASS isolated Compose startup, TCP, restored Redis value, original RDB checksum and scoped stop')
