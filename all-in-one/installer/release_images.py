"""Verify the release and import Linux/amd64 images before application drain."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

KEY_SHA256 = '2b89870b70f7691a05907a01ee914c328b68b395bcc0d93cce20829c8dcba0fb'
PREFIX = 'ghcr.io/subhanchaudry/michelangelo-on-oci/'
APP = frozenset('apiserver controllermgr worker ui delivery triton collector examples identity'.split())
SUPPORT = frozenset('mysql_router caddy wait_tools session_store mysql_client envoy temporal_admin temporal_server gateway kuberay kyverno_kyverno kyverno_kyverno_init kyverno_kubectl_kyverno kyverno_background_controller kyverno_cleanup_controller kyverno_reports_controller kyverno_readiness_checker'.split())
PRIVATE_BUILD = frozenset({'triton', 'mysql_router'})
DIGEST = re.compile(r'sha256:[a-f0-9]{64}')


def recipe_hash(root):
    # Hash the reviewed installer inputs only, independent of the output lock.
    root = Path(root)
    index = root.parent / 'PACKAGE-FILES.json'
    if index.exists():
        paths = json.loads(index.read_text())
    else:
        # Terraform copies only installer/ and SOURCE-MANIFEST.json to the host.
        files = json.loads((root.parent/'SOURCE-MANIFEST.json').read_text())['files']
        paths = set(files) - {'installer/'+name for name in
                              ('images.lock.json', 'images.lock.sig', 'release.pub')}
    h = hashlib.sha256()
    for name in sorted(paths):
        if not name.startswith('installer/'):
            continue
        path = root.parent / name
        if path.is_symlink() or not path.resolve().is_relative_to(root.resolve()):
            raise ValueError('Invalid recipe input')
        h.update(name.encode() + b'\0' + hashlib.sha256(path.read_bytes()).digest())
    return h.hexdigest()


def record(name, digest):
    item = dict(platform='linux/amd64', digest=digest)
    if name in PRIVATE_BUILD:
        item['delivery'] = 'site-build'
    else:
        item['repository'] = PREFIX + name.replace('_', '-')
    return item


def validate(data, version):
    if data['schema'] != 2 or not re.fullmatch('[a-f0-9]{64}',data.get('recipe_sha256','')) or data['release'] != version or not re.fullmatch('[a-f0-9]{40}', data['revision']):
        raise ValueError('Unexpected image manifest version or revision')
    if set(data['images']) != APP | SUPPORT:
        raise ValueError('Incomplete or unexpected release inventory')
    for name, item in data['images'].items():
        if item != record(name, item['digest']):
            raise ValueError('Unexpected image source for ' + name)
        if item['platform'] != 'linux/amd64' or not DIGEST.fullmatch(item['digest']):
            raise ValueError('Invalid image platform or digest for ' + name)
    return data


def verify(root, version):
    if hashlib.sha256((root/'release.pub').read_bytes()).hexdigest() != KEY_SHA256:
        raise ValueError('Unexpected signing key')
    manifest = root / 'images.lock.json'
    subprocess.run(['openssl', 'dgst', '-sha256', '-verify', root / 'release.pub',
                    '-signature', root / 'images.lock.sig', manifest], check=True)
    return validate(json.loads(manifest.read_bytes()), version)


def inspect_image(ref, digest, auth=None):
    args = ['skopeo', 'inspect'] + (['--authfile', str(auth)] if auth else [])
    raw = subprocess.check_output(args + ['--raw', ref], stderr=subprocess.PIPE)
    if 'sha256:' + hashlib.sha256(raw).hexdigest() != digest or 'manifests' in json.loads(raw):
        raise ValueError('Executable image digest mismatch')
    cfg = json.loads(subprocess.check_output(args + ['--config', ref]))
    if (cfg.get('os'), cfg.get('architecture')) != ('linux', 'amd64'):
        raise ValueError('Expected a Linux AMD64 image')


def mirror(core, config, manifest, site=None):
    site = site or {}
    if set(site) != PRIVATE_BUILD:
        raise ValueError('Both privately built and scanned images are required')
    registry = config['registry']
    if not re.fullmatch(r'[a-z0-9.-]+\.ocir\.io/[a-z0-9_-]+/[a-z0-9._/-]+', registry):
        raise ValueError('Invalid OCIR repository')
    records = {}
    checksum = hashlib.sha256((core.ROOT.parent / 'SOURCE-MANIFEST.json').read_bytes()).hexdigest()
    with tempfile.TemporaryDirectory(dir=core.WORK) as tmp:
        auth = Path(tmp) / 'config.json'
        env = dict(os.environ, DOCKER_CONFIG=tmp)
        for role in ('', 'runtime_'):
            core.run(['docker', 'login', registry.split('/')[0], '--username',
                      config[role+'registry_username'], '--password-stdin'],
                     env=env, stdin=config[role+'registry_password']+'\n', sensitive=True)
            for name, item in sorted(manifest['images'].items()):
                if name in PRIVATE_BUILD:
                    rec = site[name]
                    digest = rec['digest']
                    if not DIGEST.fullmatch(digest) or rec['pinned'] != registry+'@'+digest or rec.get('scan_digest') != digest:
                        raise ValueError('Site build scan or target mismatch')
                    inspect_image('docker://' + rec['pinned'], digest, auth)
                    records[name] = rec
                    continue
                digest = item['digest']
                pinned = registry + '@' + digest
                tag = registry + ':' + name.replace('_', '-') + '-' + digest[7:31]
                if not role:
                    src = 'docker://' + item['repository'] + '@' + digest
                    # A pre-seeded site or retry can already have the approved leaf.
                    # A mismatch must never trigger fallback to another image.
                    try:
                        inspect_image('docker://' + pinned, digest, auth)
                    except subprocess.CalledProcessError:
                        inspect_image(src, digest)
                        core.run(['skopeo', 'copy', '--preserve-digests', '--dest-authfile',
                                  auth, src, 'docker://' + tag])
                    records[name] = dict(image=tag, pinned=pinned, digest=digest,
                        runtime_digest=digest, platform='linux/amd64', release=manifest['release'],
                        installer_source_manifest_sha256=checksum)
                else:
                    inspect_image('docker://' + pinned, digest, auth)
        core.run(['docker', 'pull', '--platform', 'linux/amd64', records['examples']['pinned']], env=env)
    for name in SUPPORT | {'identity'}:
        rec = records[name]
        config[name+'_image'] = rec['pinned'] if name in ('identity', 'mysql_router') else rec['image']+'@'+rec['digest']
    return records


def activate(core, records):
    for filename, names in [('images.json', APP), ('support-images.json', SUPPORT)]:
        core.save(core.WORK / filename, {k:records[k] for k in sorted(names)})
