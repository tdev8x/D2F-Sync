"""Filesystem policy regressions. Linux only, run in a disposable test container."""
import io
import os
import socket
import sys
import tarfile
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch
from contextlib import ExitStack

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'app'))
sys.path.insert(0, '/app')
import archive_io, archive_crypto, engine, file_policy, source_paths, restore_target, volume_copy, retention
from common import Problem, child, dump, filehash


def check(): pass


def capture(source, policy=None):
    stream=io.BytesIO()
    with tarfile.open(fileobj=stream,mode='w:gz') as tar:
        stats=archive_io.capture(tar,source,check,policy)
    stream.seek(0)
    return stream,stats


class Filesystem(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.src=self.root/'source';self.src.mkdir()
        (self.src/'file').write_bytes(b'payload')

    def unix_socket(self, name='sock'):
        s=socket.socket(socket.AF_UNIX)
        self.addCleanup(s.close)
        s.bind(str(self.src/name));return s

    def test_default_socket_round_trip_and_scan_agree(self):
        self.unix_socket()
        (self.src/'sub').mkdir();(self.src/'sub'/'file').write_bytes(b'123')
        stream,stats=capture(self.src)
        scan=source_paths.measure([self.src])
        self.assertEqual(scan['omissions'],stats['omissions'])
        self.assertEqual(scan['bytes'],stats['bytes'])
        self.assertFalse(scan['unsupported'])
        self.assertEqual(stats['omissions']['by_type'],{'socket':1})
        out=self.root/'out';out.mkdir();total=[0,0]
        engine.extract_archive(stream,out,total,check)
        self.assertEqual((out/'file').read_bytes(),b'payload')
        self.assertEqual((out/'sub'/'file').read_bytes(),b'123')
        self.assertFalse((out/'sock').exists())
        self.assertEqual(total,[stats['files'],stats['bytes']])

    def test_strict_socket_and_generated_sources(self):
        self.unix_socket()
        for policy in ({'socket':'fail'},file_policy.for_source({}, {'kind':'database'}),file_policy.for_source({'socket':'skip','exclude':['sock']},{'kind':'compose'})):
            with self.subTest(policy=policy),self.assertRaises(file_policy.EntryProblem) as error:capture(self.src,policy)
            self.assertEqual(error.exception.detail,dict(code='UNSUPPORTED_ENTRY',path='sock',entry_type='socket'))
        self.assertTrue(source_paths.measure([self.src],{'socket':'fail'})['unsupported'])

    def test_symlink_external_broken_directory_and_fifo_fail_closed(self):
        outside=self.root/'secret';outside.write_text('outside secret')
        for name,target in [('external',outside),('broken',self.root/'missing'),('dirlink',self.root)]:
            link=self.src/name;link.symlink_to(target)
            with self.assertRaises(file_policy.EntryProblem) as err:capture(self.src)
            self.assertEqual(err.exception.detail['path'],name)
            self.assertEqual(err.exception.detail['entry_type'],'symlink')
            link.unlink()
        os.mkfifo(self.src/'pipe')
        with self.assertRaises(file_policy.EntryProblem) as err:capture(self.src)
        self.assertEqual(err.exception.detail['entry_type'],'fifo')

    def test_explicit_exclusions_preserve_other_files_and_do_not_follow(self):
        outside=self.root/'secret';outside.write_text('outside secret')
        (self.src/'link').symlink_to(outside)
        os.mkfifo(self.src/'fifo')
        (self.src/'cache').mkdir();(self.src/'cache'/'nested').write_text('excluded')
        (self.src/'cache2').mkdir();(self.src/'cache2'/'nested').write_text('kept')
        policy={'exclude':['cache','link'],'fifo':'skip'}
        stream,stats=capture(self.src,policy)
        self.assertEqual(stats['omissions']['count'],3)
        self.assertEqual(stats['omissions']['by_reason'],{'exclude':2,'policy':1})
        with tarfile.open(fileobj=stream) as tar:
            self.assertEqual(set(tar.getnames()),{'.','cache2','cache2/nested','file'})
        self.assertFalse(source_paths.measure([self.src],policy)['unsupported'])
        self.assertEqual(outside.read_text(),'outside secret')

    def test_skip_symlinks_only_explicit_and_never_root(self):
        (self.src/'link').symlink_to(self.root/'missing')
        _,stats=capture(self.src,{'symlink':'skip'})
        self.assertEqual(stats['omissions']['by_type'],{'symlink':1})
        with self.assertRaises(file_policy.EntryProblem):capture(self.src/'link',{'symlink':'skip'})
        root_link=self.root/'root-link';root_link.symlink_to(self.src)
        with self.assertRaises(file_policy.EntryProblem):capture(root_link/'file')
        # A selected ordinary file is not excluded by its basename.
        _,stats=capture(self.src/'file',{'exclude':['file']})
        self.assertEqual(stats['bytes'],7)
        self.assertEqual(stats['omissions']['count'],0)

    def test_devices_never_skipped_and_invalid_policy(self):
        policy=file_policy.normalize({'exclude':['device']})
        for k in ('block_device','character_device','unknown'):
            self.assertEqual(file_policy.decision(policy,k,'device')[0],'reject')
        for p in (None,[],{'socket':'follow'},{'device':'skip'},{'exclude':'file'}, {'exclude':['..']},{'exclude':['/x']},{'exclude':['a/*']},{'exclude':['.']},{'exclude':['a//b']},{'exclude':['a\\b']}):
            with self.subTest(policy=p),self.assertRaises(Problem):file_policy.normalize(p)

    def test_bounded_summary_and_manifest_validation(self):
        for i in range(30):os.mkfifo(self.src/f'fifo-{i}')
        _,stats=capture(self.src,{'fifo':'skip'})
        omissions=stats['omissions']
        self.assertEqual(omissions['count'],30);self.assertEqual(len(omissions['sample']),file_policy.SAMPLE_LIMIT)
        self.assertTrue(omissions['truncated'])
        m=dict(filesystem_policy={'fifo':'skip'},artifacts=[dict(id='data-1',omissions=omissions)])
        self.assertEqual(file_policy.coverage(m)['omitted_count'],30)
        self.assertTrue(file_policy.coverage(m)['truncated'])
        with self.assertRaises(Problem):file_policy.coverage(dict(m,artifacts=[dict(id='data-1')]))
        with self.assertRaises(Problem):file_policy.coverage(dict(m,artifacts=[dict(id='data-1',omissions=dict(omissions,count=1))]))
        self.assertEqual(file_policy.coverage({'artifacts':[{'id':'old'}]})['omitted_count'],0)

    def test_mutation_after_lstat_and_during_capture(self):
        # Inject a race between lstat and O_PATH. The new symlink is never read.
        real_open=os.open
        target=self.root/'outside';target.write_text('secret')
        def racing_open(path, flags, *args, **kwargs):
            if path=='file' and flags&os.O_PATH:
                (self.src/'file').unlink();(self.src/'file').symlink_to(target)
            return real_open(path,flags,*args,**kwargs)
        with patch.object(file_policy.os,'open',side_effect=racing_open),self.assertRaises(file_policy.EntryProblem) as err:capture(self.src)
        self.assertEqual(err.exception.detail['code'],'SOURCE_CHANGED')
        self.assertEqual(target.read_text(),'secret')
        (self.src/'file').unlink();(self.src/'file').write_bytes(b'payload')
        def mutate(fd,st,arc,kind):
            if arc=='file':(self.src/'file').write_bytes(b'modified')
        with self.assertRaises(file_policy.EntryProblem) as err:file_policy.walk(self.src,{},check,mutate)
        self.assertEqual(err.exception.detail['code'],'SOURCE_CHANGED')

    def test_restore_rejects_links_devices_duplicates_and_bad_paths(self):
        cases=[('link',tarfile.SYMTYPE),('hard',tarfile.LNKTYPE),('fifo',tarfile.FIFOTYPE),('device',tarfile.CHRTYPE),('../outside',tarfile.REGTYPE),('/outside',tarfile.REGTYPE)]
        for name,t in cases:
            stream=io.BytesIO()
            with tarfile.open(fileobj=stream,mode='w:gz') as tar:
                meta=tarfile.TarInfo(name);meta.type=t;meta.linkname='/etc/passwd';tar.addfile(meta)
            stream.seek(0);out=self.root/uuid.uuid4().hex;out.mkdir()
            with self.subTest(name=name),self.assertRaises(Problem):engine.extract_archive(stream,out,[0,0],check)
            self.assertFalse(list(out.iterdir()))
        stream=io.BytesIO()
        with tarfile.open(fileobj=stream,mode='w:gz') as tar:
            for _ in range(2):
                meta=tarfile.TarInfo('.');meta.type=tarfile.DIRTYPE;tar.addfile(meta)
        stream.seek(0);out=self.root/'duplicate';out.mkdir()
        with self.assertRaises(Problem):engine.extract_archive(stream,out,[0,0],check)

    def test_unrestorable_name_is_rejected_at_capture_and_scan(self):
        (self.src/'bad:name').write_text('bad')
        with self.assertRaises(file_policy.EntryProblem) as err:capture(self.src)
        self.assertEqual(err.exception.detail['code'],'UNRESTORABLE_PATH')
        self.assertTrue(source_paths.measure([self.src])['unsupported'])

    def test_cancel_stops_capture(self):
        n=0
        def cancel():
            nonlocal n
            n+=1
            if n>1:raise Problem('cancelled')
        with tarfile.open(fileobj=io.BytesIO(),mode='w:gz') as tar:
            with self.assertRaisesRegex(Problem,'cancelled'):archive_io.capture(tar,self.src,cancel)

    def test_merge_and_volume_copy_preserve_regular_files_and_refuse_links(self):
        dest=self.root/'dest';dest.mkdir();(dest/'restored-manifest.json').write_text('old');(dest/'old').write_text('keep');(dest/'file').write_text('old wins')
        tmp=self.root/'stage';tmp.mkdir();(tmp/'restored-manifest.json').write_text('new');(tmp/'file').write_text('archive')
        os.setxattr(dest/'old','user.marker',b'ok')
        before=restore_target.snapshot(dest)
        extra=restore_target.commit(tmp,dest,dict(mode='merge',before=before))
        self.assertEqual((dest/'file').read_text(),'old wins');self.assertEqual((dest/'old').read_text(),'keep')
        self.assertEqual(os.getxattr(dest/'old','user.marker'),b'ok')
        self.assertEqual((dest/'restored-manifest.json').read_text(),'new')
        self.assertTrue((self.root/extra['rollback']).is_dir())
        out=self.root/'volume';out.mkdir();volume_copy.copy(self.src,out)
        self.assertEqual((out/'file').read_bytes(),b'payload')
        (self.src/'link').symlink_to('/etc/passwd')
        out2=self.root/'volume2';out2.mkdir()
        with self.assertRaises(Problem):volume_copy.copy(self.src,out2)
        self.assertFalse((out2/'link').exists())
        (dest/'link').symlink_to('/etc/passwd')
        with self.assertRaises(Problem):restore_target.snapshot(dest)

    def test_maintenance_does_not_purge_with_omitted_latest(self):
        import maintenance, time
        from common import atom
        full_id,omitted_id,archived_id=[uuid.uuid4().hex for _ in range(3)]
        base='repo/rclone-backup/v2/host/jobs/job/runs'
        omissions=file_policy.omissions();file_policy.record(omissions,'sock','socket','policy')
        manifests={full_id:dict(captured_at='2026-01-01T00:00:00+00:00',artifacts=[dict(id='data-1')]),
                   omitted_id:dict(captured_at='2026-01-02T00:00:00+00:00',artifacts=[dict(id='data-1',omissions=omissions)])}
        def verify(self,folder,host,job,rid,check):return rid,[],manifests[rid]
        with patch.object(retention,'DIR',self.root/'retention'),patch.object(retention,'proof',return_value=1),patch.object(maintenance.Repository,'list',return_value={full_id,omitted_id}),patch.object(maintenance.Repository,'verify',verify),patch.object(maintenance.Repository,'remove_files') as remove:
            journal=retention.directory()/('delete-'+archived_id+'.json')
            atom(journal,dump(dict(id=archived_id,quarantined=True,quarantined_at=time.time()-999999,ref=dict(folder=base+'/'+archived_id,remote=''))))
            result=maintenance.run(dict(host='host',job=dict(id='job',folder='repo',remote=''),policy=dict(quarantine_days=1)),lambda *_:None,check)
            self.assertEqual(len(result['verified']),2);self.assertEqual(result['removed'],[]);remove.assert_not_called()

    def test_worker_structured_failure_and_warning(self):
        import worker, web, json
        self.unix_socket()
        (self.src/'bad').symlink_to('/etc/passwd')
        job=web.sanitize_job(dict(name='fixture',sources=[dict(kind='directory',ref='source')],folder='repo',remote='',cloud='',transfers=2,limit=0,time='',filesystem={}))
        job['id']='job';job['retention']={'local':True}
        p=self.root/'state.json'
        def invoke():
            worker.gate.acquire();worker.cancel.clear()
            worker.execute(dict(kind='backup',job=job,id=uuid.uuid4().hex,host='host'),p,dict(status='running',stage='start'))
            return json.loads(p.read_text())
        def fail(job,rid,host,notify,check,reuse,report):
            notify('pack','Đóng gói 1/1')
            try:capture(self.src,job['filesystem'])
            except file_policy.EntryProblem as exc:raise exc.attach(job['sources'][0],1,1)
        with patch.object(engine,'srcs',return_value=[(self.src,job['sources'][0])]),patch.object(engine,'publish',side_effect=fail):
            row=invoke()
        self.assertEqual(row['status'],'failed');self.assertEqual(row['stage'],'pack')
        self.assertEqual(row['error']['entry_type'],'symlink');self.assertEqual(row['error']['path'],'bad')
        job['filesystem']={'exclude':['bad']}
        self.assertEqual(web.sanitize_job(job)['filesystem'],{'exclude':['bad']})
        def succeed(job,rid,host,notify,check,reuse,report):
            _,stats=capture(self.src,job['filesystem'])
            coverage=file_policy.coverage(dict(artifacts=[dict(id='data-1',omissions=stats['omissions'])]))
            notify('local','repo/fixture');report(coverage)
            return dict(local='repo/fixture',coverage=coverage)
        with patch.object(engine,'srcs',return_value=[(self.src,job['sources'][0])]),patch.object(engine,'publish',side_effect=succeed),patch.object(retention,'plan') as plan:
            row=invoke();plan.assert_not_called()
        self.assertEqual(row['status'],'succeeded');self.assertEqual(row['coverage']['omitted_count'],2)
        self.assertIn('cảnh báo',row['message']);self.assertIn('Tạm khóa',row['result']['retention_local'])

    def test_publish_restore_signed_manifest_and_retention(self):
        # Real pack/sign/verify/restore. Redirect runtime roots into a fixture;
        # only rclone version discovery is mocked (no upload in this test).
        backups=self.root/'backups';backups.mkdir();restores=self.root/'restore';restores.mkdir();receipt=self.root/'receipt'
        sources=self.root/'sources';sources.mkdir();self.src.rename(sources/'source');self.src=sources/'source'
        paths={'/backups':backups,'/restore':restores,'/sources':sources}
        real_temp=tempfile.mkdtemp
        def mapped_child(root,s,create=False):return child(paths.get(str(root),root),s,create)
        def mapped_temp(*args,**kwargs):
            if kwargs.get('dir')=='/restore':kwargs['dir']=restores
            return real_temp(*args,**kwargs)
        job=dict(id='job',name='fixture',folder='repo',cloud='',remote='',sources=[dict(kind='directory',ref='source')],transfers=2,limit=0)
        host='host';ids=[uuid.uuid4().hex for _ in range(3)];updates=[]
        with ExitStack() as stack:
            stack.enter_context(patch.object(engine,'child',side_effect=mapped_child))
            stack.enter_context(patch.object(engine.tempfile,'mkdtemp',side_effect=mapped_temp))
            stack.enter_context(patch.object(engine.maintenance,'pending',return_value=receipt))
            stack.enter_context(patch.object(engine.subprocess,'check_output',return_value='rclone fixture\n'))
            stack.enter_context(patch.object(retention,'child',side_effect=mapped_child))
            stack.enter_context(patch.object(retention,'DIR',self.root/'retention'))
            # A full plain archive then an omitted encrypted archive; check safety and acknowledgement.
            full=engine.publish(job,ids[0],host,lambda *_:None,check)
            self.assertEqual(full['coverage']['omitted_count'],0)
            fref={'folder':full['local']};m,h=engine.fetch_info(fref)
            self.assertTrue(m['_trusted']);self.assertEqual(m['filesystem_policy']['socket'],'skip')
            plan=dict(ref=fref,hash=h,target='full',before=None,mode='new')
            engine.restore(plan,'restore-full',lambda *_:None,check)
            self.assertEqual((restores/'full'/'data-1'/'file').read_bytes(),b'payload')
            retention.verified_restore(fref,h)
            self.unix_socket()
            key=archive_crypto.create();job['archive_key']=key
            omitted=engine.publish(job,ids[1],host,lambda *_:None,check,report_coverage=updates.append)
            self.assertEqual(omitted['coverage']['omitted_count'],1);self.assertEqual(updates,[omitted['coverage']])
            ref={'folder':omitted['local']};m,h=engine.fetch_info(ref)
            self.assertTrue(m['_trusted']);self.assertEqual(m['artifacts'][0]['omissions']['by_type'],{'socket':1})
            self.assertEqual(engine.scan({'folder':'repo'})[-1]['version'],2)
            plan=dict(ref=ref,hash=h,target='omitted',before=None,mode='new')
            with self.assertRaisesRegex(Problem,'xác nhận'):engine.restore(plan,'restore-no',lambda *_:None,check)
            self.assertFalse((restores/'omitted').exists())
            result=engine.restore(dict(plan,accept_omissions=True),'restore-yes',lambda *_:None,check)
            self.assertEqual(result['coverage']['omitted_count'],1)
            self.assertEqual((restores/'omitted'/'data-1'/'file').read_bytes(),b'payload')
            self.assertFalse((restores/'omitted'/'data-1'/'sock').exists())
            retention.verified_restore(ref,h)
            rule=dict(job=job,host=host,keep_last=1,min_verified=1,keep_weekly=0,keep_monthly=0,max_delete=5)
            # Dates may be tied only if clocks are frozen; UTC microseconds distinguish them.
            rp=retention.plan(rule);self.assertFalse(rp['allowed']);self.assertTrue(rp['reason'])
            self.assertNotIn(ids[0],[x['name'] for x in rp['candidates']])
            self.assertEqual(engine.publish(job,ids[1],host,lambda *_:None,check,reuse=True)['coverage']['omitted_count'],1)
            (self.src/'bad').symlink_to('/etc/passwd')
            with self.assertRaises(file_policy.EntryProblem) as err:engine.publish(job,ids[2],host,lambda *_:None,check)
            self.assertEqual(err.exception.detail['source_index'],1);self.assertEqual(err.exception.detail['source']['ref'],'source')
            self.assertFalse(list(backups.rglob('.partial-*')))
            self.assertFalse(any(p.name==ids[2] for p in backups.rglob('*')))
            # Public-key-only local backups must not require the recipient's private key.
            import base64
            from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey
            (self.src/'bad').unlink()
            public=base64.b64encode(X25519PrivateKey.generate().public_key().public_bytes_raw()).decode()
            pubjob=dict(job,archive_key='',archive_public=public)
            public_run=engine.publish(pubjob,uuid.uuid4().hex,host,lambda *_:None,check)
            self.assertEqual(public_run['coverage']['omitted_count'],1)
            self.assertTrue((backups/public_run['local']/'COMPLETE').is_file())


if __name__=='__main__':unittest.main()
