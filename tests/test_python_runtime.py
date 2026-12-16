from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import release
import sqlite_security


class RuntimeTests(unittest.TestCase):
    def test_cpu_only_xgboost(self):
        path = 'all-in-one/installer/dependencies/cpu-requirements.lock'
        entries = (release.ROOT / path).read_text().splitlines()
        packages = [line.split()[0].lower().replace('_', '-') for line in entries if line.strip()]
        self.assertEqual(packages.count('xgboost-cpu'), 1)
        self.assertNotIn('xgboost', packages)
        self.assertFalse(any(name.startswith('nvidia-nccl') for name in packages))
        plan = release.select([path, 'all-in-one/installer/cpu-runtime.Dockerfile'])
        self.assertEqual(plan['build'], ['examples'])
        self.assertTrue({'training', 'prediction', 'scan'} <= set(plan['checks']))

    def test_scope(self):
        for file in ('python-hardening.Dockerfile', 'sqlite_security.py', 'sqlite-security-stage.Dockerfile'):
            plan = release.select(['all-in-one/installer/' + file])
            self.assertEqual(plan['build'], ['delivery', 'examples', 'identity'])
            self.assertTrue({'scan', 'iam', 'training', 'serving'} <= set(plan['checks']))

    def test_final_stages(self):
        root = release.STACK / 'installer'
        for filename, target in [('cpu-runtime.Dockerfile', 'runtime-security'),
                                 ('identity-service/Dockerfile', 'runtime-security'),
                                 ('release/platform/releases/v0.11.0/support-runtime.Dockerfile', 'delivery')]:
            with self.subTest(filename=filename), tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / 'Dockerfile'
                path.write_bytes((root / filename).read_bytes())
                sqlite_security.apply(path, target)
                result = path.read_text()
                self.assertEqual(result.count('libacl1_2.4.0-1_amd64.deb'), 1)
                tail = result.split(' AS ' + target + '\n')[1]
                self.assertLess(tail.index('/usr/bin/nsenter'), tail.index('USER '))
                sqlite_security.apply(path, target)
                self.assertEqual(result, path.read_text())
