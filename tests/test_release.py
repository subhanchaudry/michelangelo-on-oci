import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import release
from release import images


def fixture():
    return dict(schema=2, revision='a'*40, release=release.VERSION,
                recipe_sha256=images.recipe_hash(release.STACK/'installer'),
                images={n:images.record(n, 'sha256:'+hashlib.sha256(n.encode()).hexdigest())
                        for n in release.ALL})


def site(config):
    return {n:dict(pinned=config['registry']+'@'+item['digest'], digest=item['digest'],
                   scan_digest=item['digest']) for n,item in fixture()['images'].items()
            if n in images.PRIVATE_BUILD}


class Checks(unittest.TestCase):
    def test_signature(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            key = root/'test.key'
            lock = root/'images.lock.json'
            lock.write_text(json.dumps(fixture()))
            def openssl(*args):
                subprocess.run(['openssl',*args],check=True,capture_output=True)
            openssl('genrsa','-out',key,'2048')
            openssl('rsa','-in',key,'-pubout','-out',root/'release.pub')
            openssl('dgst','-sha256','-sign',key,'-out',root/'images.lock.sig',lock)
            with self.assertRaisesRegex(ValueError, 'signing key'):
                images.verify(root,release.VERSION)
            trust = patch.object(images, 'KEY_SHA256', release.sha((root/'release.pub').read_bytes()))
            trust.start()
            self.addCleanup(trust.stop)
            self.assertEqual(images.verify(root,release.VERSION),fixture())
            lock.write_text('{}')
            with self.assertRaises(subprocess.CalledProcessError):
                images.verify(root,release.VERSION)

    def test_incomplete(self):
        data = fixture()
        del data['images']['caddy']
        with self.assertRaises(ValueError):
            images.validate(data,release.VERSION)

    def test_bad_reference(self):
        for k in ('platform','repository','digest'):
            data = fixture()
            data['images']['identity'][k] = 'unexpected'
            with self.assertRaises(ValueError):
                images.validate(data,release.VERSION)

    def test_registry(self):
        raw = b'{"schemaVersion":2}'
        digest = 'sha256:'+hashlib.sha256(raw).hexdigest()
        for results in ([raw+b' '], [raw,b'{"os":"linux","architecture":"arm64"}']):
            with patch('subprocess.check_output',side_effect=results),self.assertRaises(ValueError):
                images.inspect_image('docker://example',digest)

    def test_import(self):
        with tempfile.TemporaryDirectory() as d, patch.object(images,'inspect_image') as inspect:
            core = Mock(ROOT=Path(d)/'installer',WORK=Path(d))
            (Path(d)/'SOURCE-MANIFEST.json').write_text('{}')
            config = dict(registry='ord.ocir.io/example/test', registry_username='writer',
                runtime_registry_username='reader', registry_password='a',runtime_registry_password='b')
            records = images.mirror(core, config, fixture(), site(config))
            self.assertEqual(set(records),release.ALL)
            self.assertEqual(inspect.call_count,2*len(records))
            self.assertIn(':temporal-admin-',config['temporal_admin_image'])
            self.assertEqual(config['mysql_router_image'],records['mysql_router']['pinned'])
            self.assertFalse(any('build' in c.args[0] for c in core.run.call_args_list))
            self.assertFalse(list(Path(d).glob('*/config.json')))

    def test_order(self):
        src = (release.STACK/'installer/install.py').read_text()
        self.assertLess(src.index('release_images.mirror('),src.index('upgrade_control.begin('))
        self.assertNotIn('images = build(',src)

    def test_changes(self):
        self.assertEqual(release.select(['README.md'])['checks'],['package'])
        plan = release.select(['all-in-one/installer/dependencies/caddy/go.mod'])
        self.assertEqual(plan['build'],['caddy'])
        self.assertIn('iam',plan['checks'])
        self.assertNotIn('restore',plan['checks'])
        self.assertEqual(set(release.select(['all-in-one/oke.tf'])['build']),release.ALL)

    def test_reproducible(self):
        self.assertEqual(release.archive('terraform',{'a':b'b','b':b'c'}),
                         release.archive('terraform',{'b':b'c','a':b'b'}))

class Gate(unittest.TestCase):
    def test_unapproved(self):
        import approve
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            (p/'images.lock.json').write_text('{}')
            with self.assertRaisesRegex(ValueError,'Manifest drift'):
                approve.qualify(p,p,{'manifest_sha256':'wrong'})

    def test_infrastructure(self):
        import approve
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            (p/'images.lock.json').write_text('{}')
            checks = {n:dict(passed=True,receipt='fixture') for n in
                'fresh_install heatwave_tls temporal iam_callback studio training batch serving upgrade rollback restore runtime_inventory external_images archive'.split()}
            assets = {}
            for profile in release.PROFILES:
                path=p/('michelangelo-'+profile+'-'+release.VERSION+'.zip')
                path.write_bytes(b'test')
                assets[path.name]=release.sha(path.read_bytes())
            infra=dict(status='accepted',authorized=False,inventory_sha256='example',reviewer='fixture',evidence='example')
            record=dict(assets=assets,checks=checks,infrastructure=infra,manifest_sha256=release.sha(b'{}'))
            with self.assertRaisesRegex(ValueError,'OKE risk'):
                approve.qualify(p,p,record)
            infra.update(authorized=True,scope='isolated-qualification-only',public_release=False,
                         authority='owner',owner='owner',review_by='2099-12-23')
            with self.assertRaisesRegex(ValueError,'OKE risk'):
                approve.qualify(p,p,record)
            infra['status']='cleared'
            approve.qualify(p,p,record)
            checks['iam_callback']['passed']=False
            with self.assertRaisesRegex(ValueError,'iam_callback'):
                approve.qualify(p,p,record)

class ImportFailure(unittest.TestCase):
    def test_copy_then_reject_bad_destination(self):
        with tempfile.TemporaryDirectory() as d, patch.object(images,'inspect_image') as inspect:
            core = Mock(ROOT=Path(d)/'installer',WORK=Path(d))
            (Path(d)/'SOURCE-MANIFEST.json').write_text('{}')
            config = dict(registry='ord.ocir.io/example/test',registry_username='writer',
                runtime_registry_username='reader',registry_password='a',runtime_registry_password='b')
            inspect.side_effect = [subprocess.CalledProcessError(1,'skopeo'),None]+[None]*(len(release.ALL)-1)+[ValueError('mismatch')]
            with self.assertRaisesRegex(ValueError,'mismatch'):
                images.mirror(core,config,fixture(),site(config))
            self.assertTrue(any('--preserve-digests' in c.args[0] for c in core.run.call_args_list))
            core.save.assert_not_called()
            self.assertNotIn('identity_image',config)

class PatchSelection(unittest.TestCase):
    def test_combined(self):
        changes = release.select(['all-in-one/installer/identity-service/server.py',
                                  'all-in-one/installer/cpu-runtime.Dockerfile'])
        self.assertEqual(changes['build'],['examples','identity'])
        self.assertTrue({'health','training','prediction','iam','scan'} <= set(changes['checks']))

    def test_version_and_caddy(self):
        old = b'{"release":"0.13.0-oci.1","upstream":"v0.13.0"}'
        new = old.replace(b'oci.1',b'oci.2')
        paths = b'all-in-one/installer/distribution.json\0all-in-one/installer/caddy-runtime.Dockerfile\0'
        with patch.object(release,'git',side_effect=[paths,old,new]):
            self.assertEqual(release.changed_since('base')['build'],['caddy'])
        with patch.object(release,'git',side_effect=[paths,old,new.replace(b'v0.13',b'v0.14')]):
            self.assertIn('restore',release.changed_since('base')['checks'])

class AlpinePackages(unittest.TestCase):
    def test_generated_and_static_alpine_floors(self):
        import re
        import shlex
        root = release.STACK / 'installer'
        checked = 0
        for path in [*root.glob('*Dockerfile'),root/'dependency_overlay.py']:
            for line in path.read_text().replace('\\\n',' ').splitlines():
                if 'apk add --no-cache --upgrade' not in line or '-r' not in line:
                    continue
                command = line.split('--upgrade ',1)[1].removesuffix("')")
                for spec in shlex.split(command):
                    self.assertRegex(spec,r'^[a-z0-9_-]+>=[0-9.]+-r\d+$',path.name)
                    checked += 1
        self.assertGreaterEqual(checked,34)

class BuildIsolation(unittest.TestCase):
    def test_failed_triton_does_not_block_identity(self):
        import os
        import build_candidate as builder
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            source = root/'base'
            source.mkdir()
            failures = []
            with (patch.dict(os.environ,STAGE_USER='fixture',STAGE_PASSWORD='fixture'),
                  patch.object(builder.install,'ROOT',root/'installer'),
                  patch.object(builder.install,'WORK',root/'work'),
                  patch.object(builder.install,'prepare_source',return_value=source),
                  patch.object(builder.install,'build',side_effect=[RuntimeError('fixture'),{'identity':{}}])):
                result = builder.build('ord.ocir.io/example/test',{'triton','identity'},release.VERSION,failures)
            self.assertEqual(failures,['triton'])
            self.assertEqual(set(result),{'identity'})
