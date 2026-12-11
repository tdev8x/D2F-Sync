import http.client, socket, time, json
from common import atom, dump

class Docker(http.client.HTTPConnection):
    def connect(self):
        self.sock=socket.socket(socket.AF_UNIX)
        self.sock.settimeout(8)
        self.sock.connect('/discovery/catalog.sock')

def get(path):
    h=Docker('docker')
    try:
        h.request('GET',path)
        r=h.getresponse()
        if r.status!=200: raise OSError(r.status)
        return json.load(r)
    finally: h.close()

while True:
    try:
        api=get('/version')['ApiVersion']
        rows=get('/v'+api+'/containers/json?all=1')
        out=[dict(id=c['Id'],name=c['Names'][0].lstrip('/'),image=c['Image'],state=c['State'],mounts=[{k:m.get(k,'') for k in ('Type','Name','Source','Destination','Driver')} for m in c.get('Mounts',[])]) for c in rows if c.get('Labels',{}).get('backup.internal')!='true']
        lookup={c['Id']:c for c in rows};images={}
        for row in out:
            c=lookup[row['id']];row['service']=(c.get('Labels') or {}).get('com.docker.compose.service','')
            sha=c.get('ImageID','')
            if sha and sha not in images:
                try:images[sha]=(get('/v'+api+'/images/'+sha+'/json').get('RepoDigests') or [''])[0]
                except Exception:images[sha]=''
            row['image_digest']=images.get(sha,'')
        atom('/catalog/list.json',dump(dict(time=time.time(),items=out)))
    except Exception as e: print('Catalog unavailable',type(e).__name__,flush=True)
    time.sleep(10)
