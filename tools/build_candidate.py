"""Run on a clean, dedicated Linux AMD64 builder with a private staging registry."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile
import shutil

import release
import install
import support_images
import release_support_images


def build(registry, names, version, failures):
    config = dict(registry=registry, registry_username=os.environ['STAGE_USER'],
                  registry_password=os.environ['STAGE_PASSWORD'], object_storage_namespace='build',
                  region='us-chicago-1', artifact_bucket='build', public_hostname='build.invalid')
    manifest = install.ROOT.parent / 'SOURCE-MANIFEST.json'
    data = release.payload('all-in-one', release.inventory())
    manifest.write_bytes(release.source_manifest('all-in-one',data))
    install.WORK.mkdir(mode=0o700, exist_ok=True)
    os.environ.pop('STAGE_PASSWORD',None)
    os.environ.pop('STAGE_USER',None)
    app = {}
    support_names = names & release.images.SUPPORT
    if names & release.images.APP:
        base = install.prepare_source()
        groups = [{'apiserver','controllermgr','worker','ui'}, {'delivery'}, {'triton'},
                  {'collector'}, {'examples'}, {'identity'}]
        for group in groups:
            if not names & group:
                continue
            try:
                if 'apiserver' in group:
                    install.toolchains('v1.37.1', builder=True)
                with tempfile.TemporaryDirectory(dir=install.WORK) as tmp:
                    source = shutil.copytree(base,Path(tmp)/'src',symlinks=True)
                    result = install.build(config,source,install.values(config,'mysql.invalid'),group)
                    if set(result) != group:
                        raise ValueError('Incomplete application build group')
                    app.update(result)
            except Exception as exc:
                failures.extend(sorted(group))
                print('Build failed:', sorted(group), type(exc).__name__, flush=True)
    if not support_names:
        return app
    install.run(['docker','login',registry.split('/')[0],'-u',config['registry_username'],'--password-stdin'],
                stdin=config['registry_password']+'\n', sensitive=True)
    install.save(install.WORK/'support-images.json',{})
    checksum = release.sha(manifest.read_bytes())
    if 'mysql_router' in support_names:
        try:
            support_images.build(install,config,version,checksum)
        except Exception as exc:
            failures.append('mysql_router')
            print('Build failed: mysql_router',type(exc).__name__,flush=True)
    try:
        support = release_support_images.build(install,config,version,checksum,support_names,failures)
    except Exception as exc:
        support = json.loads((install.WORK/'support-images.json').read_bytes())
        failures.extend(sorted(support_names-set(support)))
        print('Support build failed:',type(exc).__name__,flush=True)
    return {**app, **support}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('registry')
    parser.add_argument('out', type=Path)
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument('--baseline',type=Path)
    scope.add_argument('--trial-python',action='store_true',help='Only delivery, examples and identity. Produces an incomplete trial lock.')
    scope.add_argument('--trial-caddy',action='store_true')
    args = parser.parse_args()
    if not args.registry.split('/')[0].endswith('.ocir.io') or '/' not in args.registry:
        raise ValueError('Private staging requires a dedicated OCIR repository')
    if release.git('status','--porcelain').strip():
        raise ValueError('Run in a clean checkout')
    revision = release.git('rev-parse','HEAD').decode().strip()
    records = {}
    names = release.ALL
    if args.trial_caddy:
        names = {'caddy'}
    elif args.trial_python:
        names = {'delivery','examples','identity'}
    elif args.baseline:
        if release.sha((args.baseline/'release.pub').read_bytes()) != (release.ROOT/'tools/release-key.sha256').read_text().strip():
            raise ValueError('Baseline key is not trusted')
        version = json.loads((args.baseline/'images.lock.json').read_text())['release']
        old = release.images.verify(args.baseline, version)
        subprocess.run(['git','merge-base','--is-ancestor',old['revision'],revision],check=True)
        names = set(release.changed_since(old['revision'])['build'])
        if names & ((release.images.APP - {'examples','collector','identity','delivery'}) | {'mysql_router'}):
            names = release.ALL
        records = old['images'].copy()
    args.out.mkdir(parents=True,exist_ok=False)
    with tempfile.TemporaryDirectory() as tmp:
        os.environ['DOCKER_CONFIG'] = tmp
        failed = []
        fresh = build(args.registry,names,release.VERSION,failed) if names else {}
        if set(fresh) | set(failed) != names or set(fresh) & set(failed):
            raise ValueError('Build inventory mismatch')
        sources = {}
        for name, item in fresh.items():
            records[name] = dict(platform='linux/amd64',digest=item['runtime_digest'],
                                 repository=release.images.PREFIX+name.replace('_','-'))
            sources[name] = item['pinned']
        doc = dict(schema=1, revision=revision, release=release.VERSION, images=records)
        for missing in failed:
            records.pop(missing,None)
        if not (args.trial_caddy or args.trial_python or failed):
            release.images.validate(doc,release.VERSION)
        install.save(args.out/'images.lock.json',doc)
        install.save(args.out/'private-sources.json',sources)
        for name, item in sorted(records.items()):
            try:
                digest = item['digest']
                ref = sources.get(name,item['repository']+'@'+digest)
                if name == 'caddy':
                    subprocess.run(['docker','run','--rm','--network=none',ref,'caddy','version'],check=True)
                for fmt in ('cyclonedx','json'):
                    subprocess.run(['trivy','image','--timeout','20m','--image-src','remote','--platform','linux/amd64',
                                    '--scanners','vuln','--format',fmt,'--output',args.out/(name+'.'+fmt),ref],check=True)
                report = json.loads((args.out/(name+'.json')).read_bytes())
                if not report.get('Results') or ref not in report['Metadata'].get('RepoDigests',[]):
                    raise ValueError('Missing digest-bound scan for '+name)
                if any(v['Severity'] in ('HIGH','CRITICAL') for r in report['Results'] for v in r.get('Vulnerabilities',[])):
                    failed.append(name)
            except Exception as exc:
                failed.append(name)
                print('Scan failed:',name,type(exc).__name__,flush=True)
        if failed:
            raise SystemExit('Review required for '+', '.join(failed))


if __name__ == '__main__':
    main()
