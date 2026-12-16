"""Offline packaging and change selection. Only tracked, reviewed files enter a ZIP."""
from pathlib import Path
import argparse
import hashlib
import json
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
STACK = ROOT/'all-in-one'
sys.path.insert(0, str(STACK/'installer'))
import release_images as images

VERSION = json.loads((STACK/'installer/distribution.json').read_text())['release']
PROFILES = ('all-in-one', 'resource-manager', 'terraform')
ALL = images.APP | images.SUPPORT
FULL = {'install', 'upgrade', 'rollback', 'restore', 'iam', 'workflow', 'health'}
GROUPS = {
    'caddy': ({'caddy'}, {'https', 'iam'}),
    'temporal': ({'temporal_admin', 'temporal_server'}, {'heatwave-tls', 'schema', 'workflow'}),
    'temporal_cli': ({'temporal_admin'}, {'schema', 'workflow'}),
    'gateway': ({'gateway'}, {'serving'}),
    'kuberay': ({'kuberay'}, {'training'}),
    'kyverno': ({n for n in ALL if n.startswith('kyverno_')}, {'admission', 'workflow'}),
    'collector': ({'collector'}, {'training'}),
    'cpu': ({'examples'}, {'training', 'prediction'}),
    'identity': ({'identity'}, {'iam', 'access'}),
}


def select(paths):
    builds, checks = set(), {'package'}
    for path in paths:
        if path in ('README.md', 'SECURITY.md') or path.startswith('docs/'):
            continue
        if path.startswith('all-in-one/installer/'):
            rel = path[len('all-in-one/installer/'):]
            if rel in ('dependencies/cpu.in', 'dependencies/cpu-requirements.lock'):
                builds.add('examples')
                checks.update({'scan', 'health', 'training', 'prediction'})
                continue
            if rel in ('python-hardening.Dockerfile', 'sqlite_security.py', 'sqlite-security-stage.Dockerfile'):
                builds.update({'delivery', 'examples', 'identity'})
                checks.update({'scan', 'health', 'iam', 'access', 'training', 'prediction', 'serving', 'workflow'})
                continue
            if rel in ('auth.py', 'service_auth.py'):
                checks.update({'iam', 'access', 'https', 'health'})
                if rel == 'auth.py':
                    continue
            group = next((g for g in GROUPS if rel.startswith('dependencies/'+g+'/')
                          or rel == g+'-runtime.Dockerfile'), None)
            if rel.startswith('identity-service/'):
                group = 'identity'
            if group:
                names, tests = GROUPS[group]
                builds.update(names)
                checks.update(tests | {'scan', 'health'})
                continue
        builds.update(ALL)
        checks.update(FULL | {'scan'})
    return {'build': sorted(builds), 'checks': sorted(checks)}


def changed_since(base):
    paths = {x.decode() for x in git('diff','--name-only','--no-renames','-z',base,'HEAD').split(b'\0') if x}
    distribution = 'all-in-one/installer/distribution.json'
    if distribution in paths:
        old = json.loads(git('show',base+':'+distribution))
        new = json.loads(git('show','HEAD:'+distribution))
        if old.pop('release',None) and new.pop('release',None) and old == new:
            paths.remove(distribution)
    return select(paths)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def git(*args):
    return subprocess.check_output(['git', '-C', ROOT, *args])


def inventory():
    return {p.decode() for p in git('ls-files', '-z').split(b'\0') if p}


def payload(profile, files):
    paths = {p[len(profile)+1:]:p for p in files if p.startswith(profile+'/')}
    if profile == 'all-in-one':
        paths.pop('scripts/check-publication.py', None)
        for old in ('compatibility.patch', 'manifest.json'):
            paths.pop('installer/sources/v0.12.0/'+old, None)
        expected = set(json.loads((STACK/'PACKAGE-FILES.json').read_text()))
        if set(paths) != expected:
            raise ValueError('Update PACKAGE-FILES.json: '+str(sorted(set(paths)^expected)))
    for name in files:
        if name.startswith(('docs/', 'LICENSES/')) or name in ('LICENSE', 'README.md', 'SECURITY.md', 'THIRD-PARTY-NOTICES.md', 'DEPENDENCIES.json'):
            paths[name] = name
    result = {}
    for name, path in paths.items():
        f = ROOT/path
        if f.is_symlink() or not f.resolve().is_relative_to(ROOT) or any(
                x in path for x in ('.tfstate', '.tfplan', '.pem', '.runtime/', '/.terraform/', '.key', '/config.json')) or path.endswith(('.tfvars', '.tfvars.json')):
            raise ValueError('Unsafe package input '+path)
        result[name] = f.read_bytes()
    return result


def source_manifest(profile, data):
    doc = dict(format='Michelangelo OCI consolidated stack v1', release=VERSION,
               profile=profile, production_ready=False, files={k:sha(v) for k,v in sorted(data.items())})
    return (json.dumps(doc, indent=2)+'\n').encode()


def archive(profile, data):
    import io
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w') as z:
        for name, raw in sorted(data.items()):
            info = zipfile.ZipInfo(name)
            info.external_attr = (0o100755 if name.endswith(('.py','.sh')) else 0o100644) << 16
            info.create_system = 3
            z.writestr(info, raw, compress_type=zipfile.ZIP_DEFLATED)
        z.writestr(zipfile.ZipInfo('SOURCE-MANIFEST.json'), source_manifest(profile, data))
    return out.getvalue()


def package(bundle, out):
    if git('status', '--porcelain', '--untracked-files=normal').strip():
        raise ValueError('Package from a clean revision')
    doc = images.verify(bundle, VERSION)
    if doc['recipe_sha256'] != images.recipe_hash(STACK/'installer'):
        raise ValueError('Installer inputs differ from signed recipe')
    if doc['revision'] != git('rev-parse', 'HEAD').decode().strip():
        raise ValueError('Image manifest was built for a different revision')
    if sha((bundle/'release.pub').read_bytes()) != (ROOT/'tools/release-key.sha256').read_text().strip():
        raise ValueError('Untrusted release key')
    files = inventory()
    out.mkdir(exist_ok=False, parents=True)
    for profile in PROFILES:
        data = payload(profile, files)
        if profile == 'all-in-one':
            for name in ('images.lock.json', 'images.lock.sig', 'release.pub'):
                data['installer/'+name] = (bundle/name).read_bytes()
        raw = archive(profile, data)
        if raw != archive(profile, data):
            raise ValueError('Non-reproducible package')
        path = out/f'michelangelo-{profile}-{VERSION}.zip'
        path.write_bytes(raw)
        path.with_suffix('.zip.sha256').write_text(sha(raw)+'  '+path.name+'\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest='cmd', required=True)
    sub.add_parser('check')
    sub.add_parser('select').add_argument('base')
    pack = sub.add_parser('package')
    pack.add_argument('bundle', type=Path)
    pack.add_argument('out', type=Path)
    args = parser.parse_args()
    if args.cmd == 'select':
        print(json.dumps(changed_since(args.base)))
    elif args.cmd == 'check':
        for profile in PROFILES:
            data = payload(profile, inventory())
            if archive(profile, data) != archive(profile, data):
                raise ValueError('Non-reproducible ZIP')
            print(profile, len(data), 'source files verified')
        subprocess.run([sys.executable, STACK/'installer/release/scripts/verify-review-bundle.py'], check=True)
    else:
        package(args.bundle, args.out)
