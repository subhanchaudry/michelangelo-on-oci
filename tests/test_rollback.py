"""A configuration rollback must never cross the active data boundary."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'all-in-one/installer'))
import upgrade_control as uc


class RollbackTests(unittest.TestCase):
    def setUp(self):
        self.core = Mock(APP='michelangelo', NS='ma-system')
        self.config = {'mysql_expected_hostname': 'mysql-restore.example', 'artifact_bucket': 'retained'}
        self.values = {'objectStorage': {'bucket': 'retained'}, 'temporal': {'server': {'config': {
            'persistence': {k: {'sql': {'host': 'mysql-restore.example',
                'tls': {'enabled': True, 'enableHostVerification': True, 'serverName': 'mysql-restore.example'}}}
                for k in ('default', 'visibility')}}}}}
        self.core.run.side_effect = lambda *a, **kw: json.dumps(self.values)

    def test_compatible(self):
        uc.verify_data_target(self.core, 4, self.config)
        self.assertIn('--revision', self.core.run.call_args.args[0])
        self.assertIn('4', self.core.run.call_args.args[0])

    def test_old_database_or_tls(self):
        for store in ('default', 'visibility'):
            sql = self.values['temporal']['server']['config']['persistence'][store]['sql']
            for obj, key, bad in [(sql, 'host', 'original.example'), (sql['tls'], 'enabled', False),
                                 (sql['tls'], 'enableHostVerification', False), (sql['tls'], 'serverName', 'original.example')]:
                with self.subTest(store=store,key=key), patch.dict(obj,{key:bad}), self.assertRaises(uc.IncompatibleTarget):
                    uc.verify_data_target(self.core, 1, self.config)

    def test_old_bucket_or_missing_settings(self):
        for value in ('original', None):
            self.values['objectStorage']['bucket'] = value
            with self.assertRaises(uc.IncompatibleTarget):
                uc.verify_data_target(self.core, 1, self.config)
        self.values.clear()
        with self.assertRaises(uc.IncompatibleTarget):
            uc.verify_data_target(self.core, 1, self.config)

    def test_mismatch_stops_before_reconciliation(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            (directory / 'checkpoint.json').write_text(json.dumps({
                'security_profile': 2, 'ready': True, 'helm_revision': 1
            }))
            self.values['objectStorage']['bucket'] = 'old'
            with patch.object(uc, 'set_gate') as gate, patch.object(uc, 'native_gate'), \
                    patch.object(uc, 'verify_native_gate'), self.assertRaises(uc.IncompatibleTarget):
                uc.rollback(self.core, directory, self.config)
            gate.assert_called_once_with(self.core, True)
            self.core.run.assert_called_once()
            self.assertEqual(self.core.run.call_args.args[0][:3], ['helm', 'get', 'values'])
            self.core.apply.assert_not_called()
            self.core.save.assert_not_called()

    def test_external_credentials(self):
        try:
            import yaml
        except ImportError:
            self.skipTest('Requires the installer PyYAML dependency')
        from transport.render import bind_secret_revisions
        revisions = {'michelangelo-mysql': 'a'*64}
        docs = []
        for component in ('apiserver', 'temporal-frontend'):
            doc = {'kind': 'Deployment', 'metadata': {'name': 'michelangelo-' + component},
                   'spec': {'template': {'metadata': {}, 'spec': {
                       'containers': [{'envFrom': [{'secretRef': {'name': 'michelangelo-mysql'}}]}]}}}}
            bind_secret_revisions(doc, revisions)
            docs.append(doc)
        self.core.run.side_effect = None
        self.core.run.return_value = yaml.safe_dump_all(docs)
        self.core.runtime_secret_revisions.return_value = revisions
        uc.verify_secret_bindings(self.core, 4)
        self.core.runtime_secret_revisions.return_value = {'michelangelo-mysql': 'b'*64}
        with self.assertRaises(uc.IncompatibleTarget):
            uc.verify_secret_bindings(self.core, 4)
        self.core.run.return_value = ''
        with self.assertRaises(uc.IncompatibleTarget):
            uc.verify_secret_bindings(self.core, 4)
