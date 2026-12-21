import sys
import unittest
from pathlib import Path
from unittest.mock import Mock

root = Path(__file__).resolve().parents[1] / 'all-in-one/installer'
sys.path.insert(0, str(root))
import qualification_runtime


class PublicationRefresh(unittest.TestCase):
    def template(self, config_version, secret_version):
        core = Mock(NS='ma-system', RELEASE=root/'release')
        def kubectl(args, **kwargs):
            if 'get' in args:
                self.assertEqual(args[-1], 'jsonpath={.metadata.resourceVersion}')
                return config_version if 'configmap' in args else secret_version
        core.run.side_effect = kubectl
        qualification_runtime.install(core, {'examples': {'pinned': 'test'}})
        return core.apply.call_args.args[0][-1]['spec']['template']

    def test_restore_and_rotation_change_template(self):
        base = self.template('12', '20')
        self.assertEqual(base, self.template('12', '20'))
        self.assertNotEqual(base, self.template('13', '20'))
        self.assertNotEqual(base, self.template('12', '21'))

    def test_missing_version_aborts(self):
        for cfg, sec in [('', '20'), ('12', '')]:
            with self.assertRaises(RuntimeError):
                self.template(cfg, sec)
