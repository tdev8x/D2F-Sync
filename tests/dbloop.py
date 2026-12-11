import os, subprocess, tempfile, time
from pathlib import Path
import dbtools
from common import dump,atom
pw='fixture-test-only';env=dict(os.environ,PGPASSWORD=pw,MYSQL_PWD=pw)
def cmd(*args,inp=None):
    return subprocess.check_output(args,env=env,input=inp,stderr=subprocess.DEVNULL)
def pg(sql):return cmd('psql','-At','-v','ON_ERROR_STOP=1','-h','pg','-U','postgres','-c',sql)
def my(sql):return cmd('mariadb','--skip-ssl','-N','-h','maria','-u','root','-e',sql)
def red(*args):return cmd('redis-cli','-h','redis',*args)
for _ in range(90):
    try:pg('SELECT 1');my('SELECT 1');red('PING');break
    except subprocess.CalledProcessError:time.sleep(1)
else:raise RuntimeError('Database fixtures unavailable')
pg("CREATE TABLE evidence(v text); INSERT INTO evidence VALUES('restore-ok')")
my("CREATE TABLE sample.evidence(v varchar(60)); INSERT INTO sample.evidence VALUES('restore-ok')")
red('SET','evidence','restore-ok')
profiles={'p':dict(engine='postgres',host='pg',user='postgres',database='postgres',password=pw),
          'm':dict(engine='mariadb',host='maria',user='root',database='sample',password=pw,tls=False),
          'r':dict(engine='redis',host='redis')}
atom(Path('/profiles/databases.json'),dump(profiles))
for n in profiles:
    with tempfile.TemporaryDirectory() as t:
        p=Path(t);dbtools.export(n,p)
        if n=='p':
            pg('CREATE DATABASE restore_probe')
            cmd('pg_restore','--exit-on-error','-h','pg','-U','postgres','-d','restore_probe',str(p/'database.dump'))
            assert cmd('psql','-At','-h','pg','-U','postgres','-d','restore_probe','-c','SELECT v FROM evidence').strip()==b'restore-ok'
        elif n=='m':
            my('DROP DATABASE sample; CREATE DATABASE sample')
            cmd('mariadb','--skip-ssl','-h','maria','-u','root','sample',inp=(p/'database.sql').read_bytes())
            assert my('SELECT v FROM sample.evidence').strip()==b'restore-ok'
        else:
            proc=subprocess.Popen(['redis-server','--dir',t,'--dbfilename','database.rdb','--port','16381','--bind','127.0.0.1','--save',''],stdout=subprocess.DEVNULL)
            try:
                for _ in range(50):
                    try:
                        if cmd('redis-cli','-p','16381','GET','evidence').strip()==b'restore-ok':break
                    except subprocess.CalledProcessError:pass
                    time.sleep(.1)
                else:raise AssertionError('RDB restore failed')
            finally:proc.terminate();proc.wait(10)
        print('PASS export/restore',profiles[n]['engine'],flush=True)
