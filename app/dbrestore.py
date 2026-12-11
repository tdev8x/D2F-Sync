import contextlib, json, os, re, secrets, subprocess, tempfile, time
import processes
from pathlib import Path
from common import Problem, atom, dump, ident, need

CONFIG=Path('/profiles/restore-databases.json')
def profiles():
    from dbtools import managed
    base=json.loads(CONFIG.read_text()) if CONFIG.is_file() else {}
    return {**base,**{k:v for k,v in managed().items() if v['role']=='restore'}}
def choices():
    return [{'id':k,'engine':v['engine']} for k,v in profiles().items() if v.get('isolated') is True]
def run(argv,env,stdin=None,timeout=3600):
    try:
        r=processes.run(argv,env=env,stdin=stdin,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=timeout)
    except (OSError,subprocess.TimeoutExpired) as e:
        raise Problem('Không hoàn tất công cụ phục hồi '+Path(argv[0]).name) from e
    need(r.returncode==0,'Lệnh phục hồi thất bại: '+Path(argv[0]).name)
    return r.stdout.decode(errors='replace').strip()
def preview(profile,source):
    c=profiles().get(ident(profile))
    need(c and c.get('isolated') is True and c['engine']==source.get('engine'),'Cần profile đích cô lập cùng loại database.')
    need(c['engine'] in ('postgres','mariadb','redis'),'Engine đích chưa hỗ trợ.')
    return {'profile':profile,'engine':c['engine'],'artifact_id':source['artifact_id'],
            'profile_digest':__import__('hashlib').sha256(dump(c).encode()).hexdigest()}
def recover(plan,folder,rid,check):
    c=profiles().get(ident(plan['profile']))
    need(c and c.get('isolated') is True and __import__('hashlib').sha256(dump(c).encode()).hexdigest()==plan['profile_digest'],'Profile đích đã thay đổi.',409)
    meta=json.loads((folder/'database.json').read_bytes())
    kind=plan['engine'];need(meta['engine']==kind==c['engine'],'Engine dump và đích không khớp.')
    env={'PATH':os.environ['PATH'],'HOME':'/tmp','LC_ALL':'C'}
    target='rbv2_'+ident(rid)
    check()
    if kind=='redis':
        need((folder/'database.rdb').is_file(),'Thiếu RDB.')
        with tempfile.TemporaryDirectory() as td:
            sock=str(Path(td)/'redis.sock')
            argv=['redis-server','--dir',str(folder),'--dbfilename','database.rdb','--port','0','--unixsocket',sock,
                  '--unixsocketperm','600','--appendonly','no','--save','','--enable-module-command','no']
            proc=subprocess.Popen(argv,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            try:
                deadline=time.monotonic()+int(c.get('timeout',90))
                while time.monotonic()<deadline:
                    check();need(proc.poll() is None,'Redis từ chối RDB.')
                    if os.path.exists(sock):
                        try:
                            count=run(['redis-cli','-s',sock,'DBSIZE'],env,timeout=5)
                            if count.isdigit():break
                        except Problem:pass
                    time.sleep(.2)
                else:raise Problem('Hết hạn chờ Redis đọc RDB.')
                expected=c.get('probe_key')
                if expected:need(run(['redis-cli','-s',sock,'EXISTS',expected],env)=='1','Thiếu khóa kiểm tra trong RDB.')
                return {'engine':'redis','database_format':'RDB','db0_keys':int(count),'health':'loaded','tcp_listener':False}
            finally:
                proc.terminate()
                try:proc.wait(10)
                except subprocess.TimeoutExpired:proc.kill();proc.wait()
    host=c['host'];user=c['user'];port=str(int(c.get('port',5432 if kind=='postgres' else 3306)))
    created=False
    if kind=='postgres':
        env.update(PGPASSWORD=c['password'],PGCONNECT_TIMEOUT='12',PGSSLMODE=c.get('sslmode','prefer'))
        cli=['psql','-XAt','--no-password','-v','ON_ERROR_STOP=1','-h',host,'-U',user,'-p',port]
        def sql(q,name='postgres'):return run(cli+['-d',name,'-c',q],env)
        major=int(sql('SHOW server_version_num'))//10000
        need(re.search(r'\b'+str(major)+r'\.',meta['tool']),'Major PostgreSQL đích khác công cụ tạo dump.')
        def load():run(['pg_restore','--exit-on-error','--single-transaction','--no-owner','--no-acl','--no-tablespaces','-w','-h',host,'-U',user,'-p',port,'-d',target,str(folder/'database.dump')],env)
        def health():return sql("SELECT count(*) FROM pg_catalog.pg_tables WHERE schemaname NOT IN ('pg_catalog','information_schema')",target)
    else:
        need(meta.get('scope')=='single_database','Dump MariaDB cũ chứa tên database gốc. Tạo bản mới hoặc nạp thủ công vào máy chủ cô lập.')
        env['MYSQL_PWD']=c['password']
        cli=['mariadb','--batch','--skip-column-names','--local-infile=0','--binary-mode','-h',host,'-u',user,'-P',port]
        if c.get('tls') is False:cli.append('--skip-ssl')
        def sql(q,name=None):return run(cli+(['--database',name] if name else [])+['-e',q],env)
        need('MariaDB' in sql('SELECT VERSION()'),'Đích cần sử dụng MariaDB.')
        def load():
            with (folder/'database.sql').open('rb') as f:run(cli+['--database',target],env,f)
        def health():return sql('SELECT COUNT(*) FROM information_schema.tables WHERE table_schema=DATABASE()',target)
    try:
        sql('CREATE DATABASE '+target);created=True
        load();check();count=health()
        relation=c.get('probe_table')
        if relation:
            need(re.fullmatch('[A-Za-z_][A-Za-z0-9_]*',relation),'Tên bảng kiểm tra không hợp lệ.')
            rows=sql('SELECT COUNT(*) FROM '+relation,target)
            need(int(rows)>=int(c.get('min_rows',1)),'Dữ liệu phục hồi thiếu bản ghi.')
        return {'engine':kind,'database':target,'tables':int(count),'health':'queried'}
    except BaseException:
        if created:
            try:
                with processes.cancellation(None):sql('DROP DATABASE '+target)
            except Exception:raise Problem('RECOVERY_REQUIRED: cần kiểm tra database thử '+target)
        raise
