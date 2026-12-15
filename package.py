import argparse
import gzip
import hashlib
import io
import json
import shutil
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FILES = ['.dockerignore','compose.yaml','compose.controller.yaml','Dockerfile','install.sh',
         'rehearse.py','cutover.py','package.py','README.md','LICENSE','THIRD_PARTY_NOTICES.md','docs/decrypt.md','docs/filesystem-policy.md','docs/filesystem-test-report.md']


def sources():
    result = [ROOT/name for name in FILES]
    for folder in ['app','tests']:
        result += [p for p in (ROOT/folder).rglob('*') if p.is_file() and '__pycache__' not in p.parts
                   and p.suffix in {'.py','.sh','.yaml','.js','.css','.html','.mjs','.svg'}]
    return sorted(result)


def validate_image(archive, arch):
    with tarfile.open(archive) as tar:
        record, = json.load(tar.extractfile('manifest.json'))
        cfg = json.load(tar.extractfile(record['Config']))
        expected = 'arm' if arch=='armv7' else arch
        if cfg['os']!='linux' or cfg['architecture']!=expected or 'local/rclone-backup:2-dev-'+arch not in record['RepoTags']:
            raise ValueError('Wrong platform or tag: '+arch)
        layer=tar.extractfile(record['Layers'][-1])
        with tarfile.open(fileobj=io.BytesIO(layer.read())) as app:
            files={p.relative_to(ROOT).as_posix():p for p in sources() if (ROOT/'app') in p.parents}
            for f in app:
                if f.isfile():
                    name=f.name.removeprefix('./')
                    if name not in files or app.extractfile(f).read()!=files.pop(name).read_bytes():
                        raise ValueError('Stale application layer: '+name)
            if files:raise ValueError('Files missing from image: '+str(list(files)))


def assemble(path, image=None):
    with tarfile.open(path,'w:gz',compresslevel=1) as target:
        for p in sources():
            target.add(p,arcname=p.relative_to(ROOT).as_posix(),recursive=False)
        if image:
            target.add(image,arcname=image.name,recursive=False)


def checksum(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()


def main():
    parser=argparse.ArgumentParser(description="Build Ubuntu offline install bundles from tested Docker image tar files.")
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('images',nargs='+',metavar='ARCH=IMAGE_TAR')
    args=parser.parse_args()
    dest=args.output.resolve()
    dest.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest) as temp:
        stage=Path(temp)
        archives=[]
        source=stage/'rclone-backup-v2-source.tar.gz'
        assemble(source);archives.append(source)
        for key in args.images:
            arch,path=key.split('=',1)
            if arch not in ('amd64','arm64','armv7'):raise ValueError(arch)
            image=Path(path)
            validate_image(image,arch)
            packed=stage/('rclone-backup-v2-linux-'+arch+'.tar.gz')
            with image.open('rb') as reader,gzip.open(packed,'wb',compresslevel=1) as writer:
                shutil.copyfileobj(reader,writer,length=1024*1024)
            bundle=stage/('rclone-backup-v2-ubuntu-'+arch+'.tar.gz')
            assemble(bundle,packed);archives.append(bundle)
        manifest=stage/'SHA256SUMS'
        manifest.write_text(''.join(checksum(p)+'  '+p.name+'\n' for p in archives),encoding='ascii')
        for p in archives+[manifest]:p.replace(dest/p.name)


if __name__=='__main__':main()
