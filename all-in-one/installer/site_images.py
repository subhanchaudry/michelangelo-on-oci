"""Build two vendor derivatives only in the site's Terraform-managed private OCIR."""
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import tarfile
import tempfile
import types

import release_images
import support_images


def scanner(core, work):
    archive = work/'trivy.tgz'
    core.download('https://github.com/aquasecurity/trivy/releases/download/v0.77.0/trivy_0.77.0_Linux-64bit.tar.gz',
                  archive, 'c9504e6ff8184b91e8e7266c84ad8538f76347f1e5488e07cb083855883cd9a6')
    tool = work/'trivy'
    with tarfile.open(archive) as tar:
        member = tar.getmember('trivy')
        if not member.isfile():
            raise ValueError('Unexpected scanner archive')
        tool.write_bytes(tar.extractfile(member).read())
    tool.chmod(0o700)
    return tool


def verify_scan(report, ref):
    if not report.get('Results') or ref not in report['Metadata'].get('RepoDigests', []):
        raise ValueError('Site scan does not cover the exact executable image')
    if report['Metadata'].get('OS', {}).get('EOSL'):
        raise ValueError('Unsupported site image OS')
    if not any(r.get('Class') == 'os-pkgs' for r in report['Results']):
        raise ValueError('Missing OS scan')
    if any(v['Severity'] in ('HIGH', 'CRITICAL') for r in report['Results'] for v in r.get('Vulnerabilities', [])):
        raise ValueError('Site image requires security review before deployment')


def prepare(core, config, manifest, source):
    release_images.validate(manifest, manifest['release'])
    if release_images.recipe_hash(core.ROOT) != manifest['recipe_sha256']:
        raise ValueError('Unsigned or modified site build inputs')
    registry = config['registry']
    if not re.fullmatch(r'[a-z0-9.-]+\.ocir\.io/[a-z0-9_-]+/[a-z0-9._/-]+', registry) or '..' in registry:
        raise ValueError('Site builds require the private OCIR target')
    checksum = hashlib.sha256((core.ROOT.parent/'SOURCE-MANIFEST.json').read_bytes()).hexdigest()
    evidence = Path(tempfile.mkdtemp(prefix='vendor-evidence-', dir=core.WORK))
    previous = os.environ.get('DOCKER_CONFIG')
    with tempfile.TemporaryDirectory(dir=core.WORK) as tmp:
        work = Path(tmp)
        tool = scanner(core, work)
        auth = work/'auth'
        auth.mkdir(mode=0o700)
        os.environ['DOCKER_CONFIG'] = str(auth)
        try:
            # Keep the previous release's active records intact through preflight.
            staging = types.SimpleNamespace(ROOT=core.ROOT, WORK=work, run=core.run, save=core.save)
            core.run(['docker','login',registry.split('/')[0],'-u',config['registry_username'],'--password-stdin'],
                     stdin=config['registry_password']+'\n', sensitive=True)
            suffix = '-site-' + secrets.token_hex(8)
            records = support_images.build(staging, dict(config), manifest['release'], checksum, site_suffix=suffix)
            copied = shutil.copytree(source, work/'source', symlinks=True)
            records.update(core.build(dict(config), copied, {}, {'triton'}, site_suffix=suffix))
            if set(records) != release_images.PRIVATE_BUILD:
                raise ValueError('Incomplete site build')
            for name, record in records.items():
                digest = record['digest']
                ref = record['pinned']
                if not release_images.DIGEST.fullmatch(digest) or ref != registry+'@'+digest:
                    raise ValueError('Unexpected site build destination')
                for fmt in ('cyclonedx', 'json'):
                    core.run([tool,'image','--timeout','20m','--image-src','remote','--platform','linux/amd64',
                              '--scanners','vuln','--format',fmt,'--output',evidence/(name+'.'+fmt),ref])
                report = evidence/(name+'.json')
                verify_scan(json.loads(report.read_bytes()), ref)
                sbom = evidence/(name+'.cyclonedx')
                if json.loads(sbom.read_bytes()).get('bomFormat') != 'CycloneDX':
                    raise ValueError('Missing site SBOM')
                record.update(scan_digest=digest, scan_sha256=hashlib.sha256(report.read_bytes()).hexdigest(),
                              sbom_sha256=hashlib.sha256(sbom.read_bytes()).hexdigest(),
                              recipe_sha256=manifest['recipe_sha256'], security_gate='passed')
            core.save(evidence/'site-images.json', records)
            return records
        finally:
            if previous is None:
                os.environ.pop('DOCKER_CONFIG', None)
            else:
                os.environ['DOCKER_CONFIG'] = previous
