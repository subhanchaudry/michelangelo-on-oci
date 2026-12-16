import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock
from test_release import fixture, site, images, release
import site_images
import promote


class Distribution(unittest.TestCase):
    def test_public_copy_plan(self):
        data = fixture()
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root/'release.pub').write_bytes(b'test')
            (root/'private-sources.json').write_text(json.dumps({
                n:'ord.ocir.io/tenant/test@'+i['digest'] for n,i in data['images'].items()}))
            (root/'assets').mkdir()
            for profile in release.PROFILES:
                p=root/'assets'/f'michelangelo-{profile}-{release.VERSION}.zip'
                p.write_bytes(b'test')
                p.with_suffix('.zip.sha256').write_text(release.sha(b'test')+'  '+p.name)
            with patch.object(images,'verify',return_value=data), patch.object(release,'git',return_value=data['revision'].encode()), patch.object(release,'ROOT',root):
                (root/'tools').mkdir()
                (root/'tools/release-key.sha256').write_text(release.sha(b'test'))
                _, copies, _ = promote.prepare(root,root,dict(publish_revision=data['revision']))
            self.assertEqual(len(copies),24)
            for n in images.PRIVATE_BUILD:
                self.assertNotIn(data['images'][n]['digest'],str(copies))
                self.assertNotIn('repository',data['images'][n])
                bad=fixture()
                bad['images'][n]['repository']=images.PREFIX+n
                with self.assertRaises(ValueError):
                    images.validate(bad,release.VERSION)

    def test_site_scan(self):
        ref='ord.ocir.io/example/test@sha256:'+'a'*64
        report={'Metadata':{'RepoDigests':[ref]},'Results':[{'Class':'os-pkgs'}]}
        site_images.verify_scan(report,ref)
        for broken in [dict(report,Results=[]),dict(report,Metadata={'RepoDigests':['other']}),
                       dict(report,Results=[{'Class':'lang-pkgs'}])]:
            with self.assertRaises(ValueError):
                site_images.verify_scan(broken,ref)
        for severity in ['HIGH','CRITICAL']:
            report['Results'][0]['Vulnerabilities']=[dict(Severity=severity)]
            with self.assertRaises(ValueError):
                site_images.verify_scan(report,ref)

    def test_site_build_cannot_fall_back_to_public(self):
        core=Mock()
        with self.assertRaisesRegex(ValueError,'privately built'):
            images.mirror(core,{},fixture())
        core.run.assert_not_called()
        with self.assertRaisesRegex(ValueError,'private OCIR'):
            site_images.prepare(Mock(ROOT=release.STACK/'installer'),{'registry':'ghcr.io/owner/test'},fixture(),None)

    def test_recipe_drift(self):
        bad=fixture()
        bad['recipe_sha256']='0'*64
        with self.assertRaisesRegex(ValueError,'modified'):
            site_images.prepare(Mock(ROOT=release.STACK/'installer'),{},bad,None)

class RuntimeGate(unittest.TestCase):
    def test_require_workloads_and_reject_drift(self):
        import check_runtime as runtime
        doc = fixture()
        pods=[]
        for name, roles in runtime.ROLES.items():
            for role in roles:
                digest=doc['images'][name]['digest']
                sec={'runAsNonRoot':True,'runAsUser':65532,'capabilities':{'drop':['ALL']},
                     'allowPrivilegeEscalation':False}
                c=dict(name=role,image='example@'+digest,securityContext=sec)
                pods.append(dict(metadata=dict(namespace='ma-gateway',labels={'ray.io/node-type':'head'} if role=='ray' else {}),
                                 spec=dict(containers=[c]),
                                 status=dict(containerStatuses=[dict(name=role,imageID='example@'+digest,ready=True)])))
        self.assertEqual(len(runtime.check(doc,[dict(items=pods)])),len(pods))
        with self.assertRaisesRegex(ValueError,'Missing running'):
            runtime.check(doc,[dict(items=pods[:-1])])
        pods[0]['status']['containerStatuses'][0]['imageID']='unexpected'
        with self.assertRaisesRegex(ValueError,'digest mismatch'):
            runtime.check(doc,[dict(items=pods)])

    def test_restrictions(self):
        import check_runtime as runtime
        sec={'runAsUser':1000,'runAsNonRoot':True,'allowPrivilegeEscalation':False,
             'capabilities':{'drop':['ALL']}}
        for override in [dict(privileged=True),dict(allowPrivilegeEscalation=True),dict(runAsUser=0),
                         dict(capabilities={'drop':['ALL'],'add':['SYS_ADMIN']})]:
            with self.assertRaises(ValueError):
                runtime.restrictions({},dict(securityContext={**sec,**override}))
        for path in ('/usr/bin/mount','/etc','/etc/fstab','/bin','/lib64','/'):
            with self.assertRaises(ValueError):
                runtime.restrictions({},dict(securityContext=sec,volumeMounts=[dict(mountPath=path)]))

    def test_bootstrap_recipe_inputs(self):
        import shutil
        root=release.STACK/'installer'
        data=release.payload('all-in-one',release.inventory())
        with tempfile.TemporaryDirectory() as tmp:
            copied=Path(tmp)/'installer'
            for name,raw in data.items():
                if name.startswith('installer/'):
                    p=Path(tmp)/name
                    p.parent.mkdir(exist_ok=True,parents=True)
                    p.write_bytes(raw)
            for name in ('release.pub','images.lock.sig','images.lock.json'):
                data['installer/'+name]=b'fixture'
            (Path(tmp)/'SOURCE-MANIFEST.json').write_bytes(release.source_manifest('all-in-one',data))
            self.assertEqual(images.recipe_hash(root),images.recipe_hash(copied))
            (copied/'router-runtime.Dockerfile').write_text('changed')
            self.assertNotEqual(images.recipe_hash(root),images.recipe_hash(copied))

class Gateway(unittest.TestCase):
    def test_enforced_proxy(self):
        import install
        import check_runtime
        ref='ord.ocir.io/tenant/site:envoy-test@sha256:'+'b'*64
        block=install.gateway_deployment(ref)
        self.assertEqual(block['container']['image'],ref)
        self.assertEqual(check_runtime.restrictions(block['pod'],block['container']),65532)
        with self.assertRaises(ValueError):
            install.gateway_deployment('envoy:latest')
