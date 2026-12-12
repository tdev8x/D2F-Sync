import io, json, os, sys, tarfile, tempfile, unittest, uuid
from pathlib import Path
sys.path.insert(0,'/app')
import db, engine, migrate, remotes
from common import *
class Regression(unittest.TestCase):
    def test_seven_zip_password_and_integrity(self):
        import archive_crypto as crypto, seven_archive, subprocess
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            with patch.object(crypto,'SEVENFILE',root/'vault'):
                kid=crypto.create_seven('Mật khẩu kiểm thử 2026')
                path=root/'data-1.7z'
                payload=os.urandom(1050000)
                with seven_archive.writer(path,kid) as stream:
                    stream.write(payload)
                denied=subprocess.run(['7z','l',str(path)],input=b'wrong-password\n',capture_output=True)
                self.assertNotEqual(denied.returncode,0)
                self.assertNotIn(b'data.tar.gz',denied.stdout)
                art=dict(key_id=kid,sha256=digest(payload),bytes=path.stat().st_size)
                with seven_archive.reader(path,art,lambda:None) as reader:
                    self.assertEqual(reader.read(123),payload[:123])
                with self.assertRaises(Problem):
                    with seven_archive.reader(path,dict(art,sha256='0'*64),lambda:None):
                        pass

    def test_portable_decryption(self):
        import archive_crypto as crypto, d2f_decrypt
        from unittest.mock import patch
        password='portable test secret'
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            with patch.object(crypto,'KEYFILE',root/'keys'),patch.object(crypto,'IDENTFILE',root/'ids'),patch.object(crypto,'SEVENFILE',root/'zip'):
                kid=crypto.create_from_passphrase(password)['key_id']
                regular=crypto.create()
                crypto.create_identity('test')
                recipient=crypto.recipient_bytes('test')
                seven=crypto.create_seven(password)
                recovery=root/'keys.txt'
                recovery.write_text(remotes.pack(password))
                bundle=d2f_decrypt.open_bundle(recovery,password)
                self.assertEqual(bundle['seven_passwords'][seven],password)
                with self.assertRaises(ValueError):d2f_decrypt.open_bundle(recovery,'incorrect')
                for name,key,public in [('random',regular,None),('password',kid,None),('public','',recipient)]:
                    file=root/(name+'.tar.gz.enc')
                    payload=os.urandom(1050000)
                    with crypto.archive_writer(file,key,public) as stream:stream.write(payload)
                    self.assertEqual(d2f_decrypt.decrypt(file,root/'out',bundle).read_bytes(),payload)
                    with self.assertRaises(FileExistsError):d2f_decrypt.decrypt(file,root/'out',bundle)
                    if key==kid:
                        (root/'manifest.json').write_text(crypto.wrap_manifest({},kid))
                        self.assertEqual(d2f_decrypt.decrypt(file,root/'pass',password=password).read_bytes(),payload)
                    file.write_bytes(file.read_bytes()[:-1])
                    with self.assertRaises(ValueError):d2f_decrypt.decrypt(file,root/'broken',bundle)
                    self.assertFalse(list((root/'broken').iterdir()))

    def test_stop_permissions_and_release_after_revoke(self):
        import control
        from unittest.mock import patch
        cid='a'*64
        labels={'backup.v2.allow-stop':'true'}
        container={'Config':{'Labels':labels},'State':{'Running':False},'Name':'/sample'}
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            with patch.object(control,'STATE',root/'paused.json'), patch.object(control,'inspect_container',return_value=container), patch.object(control,'docker') as docker:
                self.assertIn(cid,control.permitted_targets([cid]))
                control.set_permission(cid,False)
                with self.assertRaises(Problem):control.permitted_targets([cid])
                atom(control.STATE,dump({'restart':[cid]}))
                control.release()
                docker.assert_called_once_with('POST','/containers/'+cid+'/start')
                self.assertFalse(control.STATE.exists())
                atom(root/'approved.json','[]')
                with self.assertRaises(Problem):control.set_permission(cid,True)
                atom(root/'approved.json',dump([cid]))
                labels.clear()
                control.set_permission(cid,True)
                self.assertIn(cid,control.permitted_targets([cid]))
                atom(root/'approved.json','[]')
                with self.assertRaises(Problem):control.permitted_targets([cid])
                labels['backup.internal']='true'
                with self.assertRaises(Problem):control.set_permission(cid,False)

    def test_dashboard_totals_respect_grants_and_history_window(self):
        import sqlite3, time, web
        from unittest.mock import patch
        with sqlite3.connect(':memory:') as conn:
            conn.row_factory=sqlite3.Row
            conn.executescript('CREATE TABLE runs(job,kind,state,created); CREATE TABLE grants(user,job);')
            now=time.time()
            conn.executemany('INSERT INTO runs VALUES(?,?,?,?)',[('a','backup','succeeded',now)]*160+
                [('b','backup','failed',now),('a','backup','failed',now-10*86400),('a','restore','failed',now)])
            conn.execute('INSERT INTO grants VALUES(?,?)',('reader','b'))
            with patch.object(db,'rows',side_effect=lambda sql,*args:conn.execute(sql,args).fetchall()):
                admin=web.activity_week({'role':'admin','user':'admin'},'Asia/Ho_Chi_Minh')
                viewer=web.activity_week({'role':'viewer','user':'reader'},'Asia/Ho_Chi_Minh')
                self.assertEqual(len(admin),7)
                self.assertEqual((sum(d['ok'] for d in admin),sum(d['bad'] for d in admin)),(160,1))
                self.assertEqual((sum(d['ok'] for d in viewer),sum(d['bad'] for d in viewer)),(0,1))

    def test_dst_and_preview(self):
        import datetime as dt, timing
        job={'timezone':'America/New_York','schedule':'daily','time':'02:30'}
        now=dt.datetime(2025,3,8,12,tzinfo=dt.timezone.utc)
        times=timing.upcoming(job,now)
        self.assertEqual(times[0],'2025-03-10T02:30:00-04:00')
        self.assertEqual(len(times),3)

    def test_compose_recovery(self):
        import compose_recovery
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            f=root/'compose.yaml'
            f.write_text('services:\n  probe:\n    image: alpine:3.23\n    environment: {KEY: private-value}\n    ports: ["1234:80"]\n    volumes: ["probe:/data"]\n')
            cfg=compose_recovery.definition(f)
            manifest={'artifacts':[{'id':'data-1'}],'sources':[{'kind':'compose','services':cfg},{'service':'probe','mount':'/data','artifact_id':'data-1'}]}
            compose_recovery.build(manifest,root)
            raw=(root/'compose.recovery.json').read_text()
            self.assertNotIn('private-value',raw)
            data=json.loads(raw)
            self.assertTrue(data['networks']['recovery']['internal'])
            self.assertNotIn('ports',data['services']['probe'])
            self.assertEqual(data['services']['probe']['volumes'][0]['source'],'./data-1')

    def test_archive_metadata(self):
        import archive_io
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            source=root/'src';source.mkdir()
            f=source/'proof';f.write_bytes(b'test');os.chmod(f,0o640)
            os.setxattr(f,'user.proof',b'preserved')
            p=root/'item.tar.gz'
            with tarfile.open(p,'w:gz') as tar:
                result=archive_io.capture(tar,source,lambda:None)
            self.assertEqual(result['bytes'],4)
            dst=root/'restored';dst.mkdir()
            engine.extract_archive(p,dst,[0,0],lambda:None)
            self.assertEqual(os.getxattr(dst/'proof','user.proof'),b'preserved')
            self.assertEqual((dst/'proof').stat().st_mode&0o777,0o640)

    def test_archive_policy(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t)
            for name,kind in [('../bad',tarfile.REGTYPE),('/bad',tarfile.REGTYPE),('link',tarfile.SYMTYPE),('hard',tarfile.LNKTYPE),('fifo',tarfile.FIFOTYPE)]:
                p=root/'a.tar.gz'
                with tarfile.open(p,'w:gz') as f:
                    x=tarfile.TarInfo(name);x.type=kind;f.addfile(x)
                with self.assertRaises(Problem):engine.extract_archive(p,root,[0,0],lambda:None)
    def test_migration(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);salt='a'*64
            pw='fixture-password-v1'
            j=dict(id='a'*64,name='fixture',containers=['old'],source='',folder='',remote='disk',cloud='abc',time='03:15',enabled=True)
            (p/'state.json').write_text(dump(dict(admin=dict(user='old',salt=salt,hash=db.pw_hash(pw,salt,True)),jobs=[j],history=[dict(name='old',status='ok')])))
            (p/'rclone.conf').write_text('[disk]\ntype = local\n')
            before=filehash(p/'state.json');self.assertEqual(migrate.migrate(p)['jobs'],1)
            migrate.migrate(p,True);self.assertTrue(migrate.migrate(p,True)['already_imported'])
            self.assertTrue(db.verify(db.rows('SELECT * FROM users')[0],pw))
            j=db.rows('SELECT * FROM jobs')[0];self.assertEqual(j['enabled'],0)
            self.assertEqual(json.loads(j['body'])['sources'][0]['ref'],'')
            self.assertEqual(before,filehash(p/'state.json'))
    def test_legacy_manifest(self):
        a=dict(file='one.tar.gz',sha256='a'*64,bytes=12)
        m,_=engine.parse_manifest(dump(dict(id='legacy',inputs=[a,a])).encode(),None)
        self.assertEqual(len(m['artifacts']),1)
if __name__=='__main__':unittest.main()
