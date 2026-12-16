"""Run on a clean, dedicated Linux AMD64 builder with a private staging registry."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile

import release
import install
import release_support_images


def build(registry, names, version):
    config = dict(registry=registry, registry_username=os.environ['STAGE_USER'],
                  registry_password=os.environ['STAGE_PASSWORD'], object_storage_namespace='build',
                  region='us-chicago-1', artifact_bucket='build', public_hostname='build.invalid')
    manifest = install.ROOT.parent / 'SOURCE-MANIFEST.json'
    data = release.payload('all-in-one', release.inventory())
    manifest.write_bytes(release.source_manifest('all-in-one',data))
    install.WORK.mkdir(mode=0o700, exist_ok=True)
    os.environ.pop('STAGE_PASSWORD',None)
    os.environ.pop('STAGE_USER',None)
    if names == release.ALL:
        install.toolchains('v1.37.1', builder=True)
        app = install.build(config, install.prepare_source(), install.values(config,'mysql.invalid'))
        return {**app,**json.loads((install.WORK/'support-images.json').read_text())}
    app_names = names & release.images.APP
    support_names = names - app_names
    if not app_names <= {'examples', 'collector', 'identity'} or 'mysql_router' in names:
        raise ValueError('Shared source changes require the complete build')
    app = install.build(config,install.prepare_source(),{},app_names) if app_names else {}
    if not support_names:
        return app
    install.run(['docker','login',registry.split('/')[0],'-u',config['registry_username'],'--password-stdin'],
                stdin=config['registry_password']+'\n', sensitive=True)
    install.save(install.WORK/'support-images.json',{})
    support = release_support_images.build(install,config,version,release.sha(manifest.read_bytes()),support_names)
    return {**app, **support}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('registry')
    parser.add_argument('out', type=Path)
    parser.add_argument('--baseline',type=Path)
    parser.add_argument('--trial-caddy',action='store_true')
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
    elif args.baseline:
        if release.sha((args.baseline/'release.pub').read_bytes()) != (release.ROOT/'tools/release-key.sha256').read_text().strip():
            raise ValueError('Baseline key is not trusted')
        version = json.loads((args.baseline/'images.lock.json').read_text())['release']
        old = release.images.verify(args.baseline, version)
        subprocess.run(['git','merge-base','--is-ancestor',old['revision'],revision],check=True)
        names = set(release.changed_since(old['revision'])['build'])
        if names & ((release.images.APP - {'examples','collector','identity'}) | {'mysql_router'}):
            names = release.ALL
        records = old['images'].copy()
    args.out.mkdir(parents=True,exist_ok=False)
    with tempfile.TemporaryDirectory() as tmp:
        os.environ['DOCKER_CONFIG'] = tmp
        fresh = build(args.registry,names,release.VERSION) if names else {}
        if set(fresh) != names:
            raise ValueError('Build inventory mismatch')
        sources = {}
        for name, item in fresh.items():
            records[name] = dict(platform='linux/amd64',digest=item['runtime_digest'],
                                 repository=release.images.PREFIX+name.replace('_','-'))
            sources[name] = item['pinned']
        doc = dict(schema=1, revision=revision, release=release.VERSION, images=records)
        if not args.trial_caddy:
            release.images.validate(doc,release.VERSION)
        install.save(args.out/'images.lock.json',doc)
        install.save(args.out/'private-sources.json',sources)
        failed = []
        for name, item in sorted(records.items()):
            digest = item['digest']
            ref = sources.get(name,item['repository']+'@'+digest)
            if name == 'caddy':
                subprocess.run(['docker','run','--rm','--network=none',ref,'caddy','version'],check=True)
            for fmt in ('cyclonedx','json'):
                subprocess.run(['trivy','image','--image-src','remote','--platform','linux/amd64',
                                '--scanners','vuln','--format',fmt,'--output',args.out/(name+'.'+fmt),ref],check=True)
            report = json.loads((args.out/(name+'.json')).read_bytes())
            if not report.get('Results') or ref not in report['Metadata'].get('RepoDigests',[]):
                raise ValueError('Missing digest-bound scan for '+name)
            if any(v['Severity'] in ('HIGH','CRITICAL') for r in report['Results'] for v in r.get('Vulnerabilities',[])):
                failed.append(name)
        if failed:
            raise SystemExit('Review required for '+', '.join(failed))


if __name__ == '__main__':
    main()
