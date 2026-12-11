import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import uuid


def check(condition, message):
    if not condition:
        raise ValueError(message)


def docker(*args, capture=False, env=None):
    return subprocess.run(['docker', *args], check=True, text=True,
                          stdout=subprocess.PIPE if capture else None, env=env).stdout


def validate_project(folder):
    project = folder.name
    check(re.fullmatch(r'rbv2-rehearsal-[0-9a-f]{32}', project), 'Sai thư mục diễn tập.')
    spec = folder/'compose.json'
    check(spec.is_file() and not spec.is_symlink(), 'Thiếu cấu hình diễn tập.')
    return ['compose', '-p', project, '--project-directory', str(folder), '-f', str(spec)]


def stop(folder):
    validate_project(folder)
    for cid in docker('ps','-aq','--filter','label=com.docker.compose.project='+folder.name,capture=True).split():
        docker('rm','-f',cid)
    networks = docker('network','ls','-q','--filter','label=com.docker.compose.project='+folder.name,capture=True)
    for network in networks.split():
        docker('network','rm',network)


def copy_mount(root,stage,mount):
    check(mount.get('type')=='bind','Chỉ chấp nhận dữ liệu đã xuất.')
    match = re.fullmatch(r'\./(data-[1-9][0-9]*)(/[^/:\\]+)?',mount['source'])
    check(match and match[2] not in ('/.','/..'),'Sai đường dẫn nguồn phục hồi.')
    src = root/match[1]
    check(src.is_dir() and not src.is_symlink(),'Thiếu archive đã giải nén.')
    dest = stage/match[1]
    if not dest.exists():
        for p in src.rglob('*'):
            check(not p.is_symlink() and (p.is_file() or p.is_dir()),'Nguồn có tệp đặc biệt.')
        shutil.copytree(src,dest)
    target = mount['target']
    check(isinstance(target,str) and target.startswith('/') and target!='/' and '..' not in target.split('/')
          and '$' not in target,'Sai đường dẫn mount trong container.')
    return {'type':'bind','source':mount['source'],'target':target,'bind':{'create_host_path':False}}


def start(args):
    root = args.restore.resolve(strict=True)
    manifest = json.loads((root/'restored-manifest.json').read_text(encoding='utf-8'))
    check(manifest.get('_trusted') is True,'Cần bản phục hồi có chữ ký tin cậy.')
    original = json.loads((root/'compose.recovery.json').read_text(encoding='utf-8'))
    services = original['services']
    check(isinstance(services,dict) and 0<len(services)<=32,'Số service không hợp lệ.')
    ports = {}
    for item in args.tcp:
        service, value = item.split('=',1)
        check(service in services and 1<=int(value)<=65535,'Sai service hoặc port.')
        ports[service]=int(value)
    supplied = json.loads(args.env_json.read_text(encoding='utf-8')) if args.env_json else {}
    check(isinstance(supplied,dict) and all(isinstance(v,str) for v in supplied.values()),'Sai tệp môi trường.')
    project = 'rbv2-rehearsal-'+uuid.uuid4().hex
    stage = root.parent/project
    stage.mkdir(mode=0o700)
    cfg = {}
    process_env=os.environ.copy()
    for name, item in services.items():
        check(re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_-]{0,62}',name),'Tên service không hợp lệ.')
        image = item['image']
        check(re.fullmatch(r'[a-zA-Z0-9._/:\-]+@sha256:[a-f0-9]{64}',image),'Cần ghim image digest cho '+name)
        details = json.loads(docker('image','inspect',image,capture=True))[0]
        health = (details['Config'].get('Healthcheck') or {}).get('Test',[])
        check(name in ports or (health and health[0]!='NONE'),'Cần --tcp cho '+name)
        env = {}
        for key in item.get('environment',{}):
            check(re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*',key) and key in supplied,'Thiếu biến '+key)
            variable='RBV2_INPUT_'+uuid.uuid4().hex
            process_env[variable]=supplied[key]
            env[key]=chr(36)+'{'+variable+':?Required}'
        deps=item.get('depends_on',[])
        check(isinstance(deps,list) and set(deps)<=set(services),'Sai depends_on.')
        cfg[name]={'image':image,'networks':['recovery'],'security_opt':['no-new-privileges:true'],
                   'environment':env,'depends_on':deps,'volumes':[copy_mount(root,stage,m) for m in item.get('volumes',[])]}
    spec=stage/'compose.json'
    spec.write_text(json.dumps({'services':cfg,'networks':{'recovery':{'internal':True}}}),encoding='utf-8')
    spec.chmod(0o600)
    command=validate_project(stage)
    try:
        docker(*command,'up','-d','--pull','never','--no-build','--wait','--wait-timeout',str(args.timeout),env=process_env)
        if ports:
            probe = ("import socket,sys,time\n"
                     "end=time.monotonic()+int(sys.argv[3])\n"
                     "while True:\n"
                     " try:\n  socket.create_connection((sys.argv[1],int(sys.argv[2])),2).close();break\n"
                     " except OSError:\n  if time.monotonic()>end: raise\n  time.sleep(1)")
            for service,port in ports.items():
                docker('run','--rm','--pull','never','--network',project+'_recovery','--read-only',
                       '--cap-drop','ALL','--security-opt','no-new-privileges:true','local/rclone-backup:2-dev',
                       'python3','-c',probe,service,str(port),str(args.timeout))
    except BaseException:
        stop(stage)
        raise
    print(stage)


def main():
    parser=argparse.ArgumentParser(description="Start a reviewed recovery project on an internal Docker network, from a fresh data copy.")
    sub=parser.add_subparsers(dest='action',required=True)
    run=sub.add_parser('start')
    run.add_argument('restore',type=Path)
    run.add_argument('--tcp',action='append',default=[],metavar='SERVICE=PORT')
    run.add_argument('--env-json',type=Path)
    run.add_argument('--timeout',type=int,default=90)
    halt=sub.add_parser('stop');halt.add_argument('stage',type=Path)
    args=parser.parse_args()
    os.umask(0o077)
    if args.action=='stop':stop(args.stage.resolve(strict=True))
    else:
        check(1<=args.timeout<=600,'Thời gian chờ phải từ 1 đến 600 giây.')
        start(args)


if __name__=='__main__':
    try:main()
    except (ValueError,KeyError,OSError,subprocess.CalledProcessError) as exc:
        sys.exit('Không hoàn tất diễn tập: '+str(exc))
