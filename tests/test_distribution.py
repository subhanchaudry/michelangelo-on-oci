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
