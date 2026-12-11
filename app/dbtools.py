import json, os, re, shutil, subprocess
from pathlib import Path
from common import *
import remotes, processes

def managed():
    p=Path('/vault/dbprofiles.aes')
    return json.loads(remotes.unseal(remotes.key(),p.read_bytes(),b'database-profiles')) if p.is_file() else {}

def save_profile(d):
    name=ident(d['name'])
    store=managed()
    old=store.get(name,{})
    c={k:v for k,v in d.items() if k in ('engine','host','port','user','database','password','tls','role','probe_table','min_rows','probe_key')}
    need(c.get('engine') in ('postgres','mariadb','redis') and c.get('role') in ('source','restore'),'Loại profile không hợp lệ.')
    need(isinstance(c.get('host'),str) and re.fullmatch(r'[a-zA-Z0-9.:_-]{1,253}',c['host']) and not c['host'].startswith('-'),'Host không hợp lệ.')
    if c.get('port'):need(0<int(c['port'])<65536,'Port không hợp lệ.')
    else:c.pop('port',None)
    if not c.get('password'):c['password']=old.get('password','')
    c['isolated']=c['role']=='restore'
    if c['isolated']:need(d.get('confirm_isolated') is True,'Cần xác nhận server đích dành riêng cho phục hồi.')
    store[name]=c
    atom('/vault/dbprofiles.aes',remotes.seal(remotes.key(),dump(store).encode(),b'database-profiles'))
    return {'id':name,'role':c['role'],'engine':c['engine']}
def profiles():
    p=Path('/profiles/databases.json')
    base=json.loads(p.read_text()) if p.exists() else {}
    return {**base,**{k:v for k,v in managed().items() if v['role']=='source'}}
def info():
    return [{'id':k,'engine':v['engine']} for k,v in profiles().items()]
def export(ref,target):
    spec=profiles().get(ident(ref));need(spec,'Không tìm thấy cấu hình cơ sở dữ liệu.')
    kind=spec['engine'];host=spec['host'];db=spec.get('database','');user=spec.get('user','');pw=spec.get('password','')
    port=str(int(spec.get('port',{'postgres':5432,'mariadb':3306,'redis':6379}[kind])))
    env={'PATH':os.environ['PATH'],'HOME':'/tmp','LC_ALL':'C'}
    if kind=='postgres':
        need(re.fullmatch('[A-Za-z_][A-Za-z0-9_$-]*',db),'Tên database không hợp lệ.')
        cmd=['pg_dump','--format=custom','--no-password','--host',host,'--port',port,'--username',user,'--dbname',db]
        env.update(PGPASSWORD=pw,PGCONNECT_TIMEOUT='12',PGSSLMODE=spec.get('sslmode','prefer'));suffix='dump'
        client=subprocess.check_output(['pg_dump','--version'],env=env,text=True).strip()
        probe=subprocess.run(['psql','-XAt','-w','-h',host,'-p',port,'-U',user,'-d',db,'-c','SHOW server_version_num'],env=env,text=True,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=20)
        need(probe.returncode==0 and probe.stdout.strip().isdigit(),'Không đọc được phiên bản PostgreSQL.')
        need(int(probe.stdout.strip())//10000==int(re.search(r'(\d+)\.',client).group(1)),'Cần pg_dump cùng major với PostgreSQL để xác nhận khả năng phục hồi.')
    elif kind=='mariadb':
        need(re.fullmatch('[A-Za-z_][A-Za-z0-9_$-]*',db),'Tên database không hợp lệ.')
        cmd=['mariadb-dump','--single-transaction','--quick','--routines','--triggers','--events','--host',host,'--port',port,'--user',user,db]
        if spec.get('tls') is False:cmd.insert(1,'--skip-ssl')
        env['MYSQL_PWD']=pw;suffix='sql'
    elif kind=='redis':
        cmd=['redis-cli','-h',host,'-p',port]
        if user:cmd+=['--user',user]
        if spec.get('tls'):cmd+=['--tls']
        cmd+=['--rdb',str(target/'database.rdb')]
        if pw:env['REDISCLI_AUTH']=pw
        suffix='rdb'
    else:raise Problem('Adapter chưa hỗ trợ.')
    need(shutil.which(cmd[0]),'Image chưa có công cụ '+cmd[0]+'.')
    out=target/('database.'+suffix)
    if kind=='redis':
        rc=processes.run(cmd,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=3600).returncode
    else:
        with out.open('xb') as f:rc=processes.run(cmd,env=env,stdout=f,stderr=subprocess.DEVNULL,timeout=3600).returncode
    need(rc==0 and out.exists() and out.stat().st_size>0,'Xuất dữ liệu thất bại. Kiểm tra phiên bản, mạng và quyền.')
    if kind=='postgres':
        need(subprocess.run(['pg_restore','--list',str(out)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode==0,'Không đọc được dump PostgreSQL.')
    version=subprocess.check_output([cmd[0],'--version'],env=env,text=True).strip()
    atom(target/'database.json',dump({'engine':kind,'database':db,'profile':ref,'tool':version,'file':out.name,'scope':'single_database' if kind=='mariadb' else kind}))
    return kind
