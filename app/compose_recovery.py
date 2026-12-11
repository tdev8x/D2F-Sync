import re
from common import atom, dump, ident, need

def definition(file):
    import yaml
    need(file.is_file() and not file.is_symlink() and file.stat().st_size<=512*1024,'Tệp Compose không hợp lệ.')
    cfg=yaml.safe_load(file.read_text())
    need(isinstance(cfg,dict) and isinstance(cfg.get('services'),dict),'Compose thiếu services.')
    result={}
    for name,s in cfg['services'].items():
        ident(name);need(isinstance(s,dict),'Compose service không hợp lệ.')
        env=s.get('environment',{}) or {}
        names=list(env) if isinstance(env,dict) else [x.split('=',1)[0] for x in env]
        need(all(re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*',n) for n in names),'Tên biến môi trường lỗi.')
        result[name]=dict(image=s.get('image',''),depends_on=list(s.get('depends_on') or []),env_refs=names,
            secret_refs=[x if isinstance(x,str) else x['source'] for x in s.get('secrets',[])],
            mounts=[x.split(':')[1] if isinstance(x,str) and ':' in x else x.get('target','') if isinstance(x,dict) else x for x in s.get('volumes',[])],
            requires_review=[k for k in ('command','entrypoint','privileged','devices','cap_add','network_mode','build','env_file','extends','ports') if k in s])
    return result

def build(manifest,root):
    packages=[s for s in manifest.get('sources',[]) if s.get('kind')=='compose' and 'services' in s]
    if not packages:return None
    need(len(packages)==1,'Chỉ chọn một cấu hình Compose mỗi tác vụ.')
    services={};warnings=[];arts={a.get('id'):i for i,a in enumerate(manifest['artifacts'],1)}
    for name,item in packages[0]['services'].items():
        ident(name);sources=[s for s in manifest['sources'] if s.get('service')==name and s.get('mount')]
        digests={s['image_digest'] for s in sources if s.get('image_digest')}
        image=next(iter(digests)) if len(digests)==1 else item.get('image','')
        need(isinstance(image,str) and '\n' not in image,'Image không hợp lệ.')
        if not re.fullmatch(r'[a-zA-Z0-9._/:-]+@sha256:[0-9a-f]{64}',image):warnings.append(name+' cần image đã ghim digest.')
        service={'image':image,'networks':['recovery'],'security_opt':['no-new-privileges:true']}
        if item['depends_on']:service['depends_on']=item['depends_on']
        if item['env_refs']:service['environment']={k:chr(36)+'{'+k+':?Required for recovery}' for k in item['env_refs']}
        if item['secret_refs']:warnings.append(name+' cần cấp secret riêng.')
        if item['requires_review']:warnings.append(name+' cần duyệt '+', '.join(item['requires_review']))
        bindings=[]
        for s in sources:
            dest=s['mount'];need(dest.startswith('/') and '..' not in dest.split('/') and dest not in ('/','/proc','/sys','/dev','/var/run/docker.sock'),'Mount không an toàn.')
            local='./data-'+str(arts[s['artifact_id']])
            if s.get('leaf'):
                need(re.fullmatch(r'[^/\\:\x00]+',s['leaf']) and s['leaf'] not in ('.','..'),'Tên tệp không hợp lệ.')
                local+='/'+s['leaf']
            bindings.append({'type':'bind','source':local,'target':dest,'bind':{'create_host_path':False}})
        service['volumes']=bindings
        missing=set(item['mounts'])-{s['mount'] for s in sources}
        if missing:warnings.append(name+' cần ánh xạ '+', '.join(sorted(missing)))
        services[name]=service
    atom(root/'compose.recovery.json',dump({'services':services,'networks':{'recovery':{'internal':True}}}))
    atom(root/'compose.review.json',dump({'review':warnings,'isolated_network':True,'published_ports':[]}))
    return {'file':'compose.recovery.json','review':warnings}
