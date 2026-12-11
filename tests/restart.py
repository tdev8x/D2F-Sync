import json
import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0,'/app')
import db
import web
from common import atom, dump

Path('/rpc').mkdir(exist_ok=True)
db.init()
job=dict(id='restart-job',sources=[dict(kind='directory',ref='source')],folder='repo')
with db.tx() as conn:
    rid=db.queue(conn,'backup',{'job':job},'fixture',job['id'])
    record=conn.execute('SELECT * FROM runs WHERE id=?',(rid,)).fetchone()
    db.reserve(conn,record,{'job':job})
    conn.execute("UPDATE runs SET state='running' WHERE id=?",(rid,))


def boot():
    proc=subprocess.Popen([sys.executable,'/app/worker.py'])
    for _ in range(100):
        if proc.poll() is not None:raise AssertionError('worker exited')
        try:
            if web.rpc('health')['ready']:return proc
        except Exception:pass
        time.sleep(.05)
    proc.kill();proc.wait()
    raise AssertionError('worker startup timeout')


worker=boot()
try:
    atom(Path('/vault/runs')/(rid+'.json'),dump(dict(status='running',stage='switch')))
    worker.kill();worker.wait(timeout=10)
    worker=boot()
    web.tick()
    assert db.rows('SELECT state FROM runs WHERE id=?',rid)[0]['state']=='recovery_required'
    assert db.rows('SELECT run FROM resources_locked WHERE run=?',rid)
    assert db.rows('SELECT finished FROM attempts WHERE run=?',rid)[0]['finished']
    other=subprocess.run([sys.executable,'/app/worker.py'],capture_output=True,timeout=5)
    assert other.returncode and web.rpc('health')['ready']
    print('PASS restarted worker reconciles uncertain switch, retains lease and rejects a second owner')
finally:
    worker.terminate();worker.wait(timeout=10)
