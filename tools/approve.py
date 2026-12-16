"""Offline release gate. Consume private review records; never auto-accept findings."""
import argparse
import datetime as dt
import json
from pathlib import Path
import shutil
import subprocess

import release


def require(value, message):
    if not value:
        raise ValueError(message)


def read(path):
    return json.loads(path.read_bytes())


def review(candidate, decision, now):
    lock = candidate/'images.lock.json'
    doc = release.images.validate(read(lock),release.VERSION)
    require(doc['recipe_sha256']==release.images.recipe_hash(release.STACK/'installer'),'Recipe mismatch')
    require(decision['manifest_sha256'] == release.sha(lock.read_bytes()),'Stale decision')
    require(decision['reviewer'].strip() and decision['distribution_approved'] is True,
            'Distribution approval missing')
    for name, image in doc['images'].items():
        path = candidate/(name+'.json')
        record = decision['scans'][name]
        require(record['sha256'] == release.sha(path.read_bytes()),'Changed scan: '+name)
        report = read(path)
        when = dt.datetime.fromisoformat(report['CreatedAt'].replace('Z','+00:00'))
        require(dt.timedelta(0) <= now-when <= dt.timedelta(days=7),'Refresh scan: '+name)
        refs = report['Metadata'].get('RepoDigests',[])
        require(report.get('Results') and any(ref.endswith('@'+image['digest']) for ref in refs),
                'Scan does not cover '+name)
        for result in report['Results']:
            for vuln in result.get('Vulnerabilities',[]):
                if vuln['Severity'] in ('CRITICAL','HIGH'):
                    key = '|'.join([vuln['VulnerabilityID'],result['Target'],vuln['PkgName'],vuln['InstalledVersion']])
                    evidence = record.get('not_affected',{}).get(key,{})
                    require(evidence.get('reviewer','').strip() and evidence.get('evidence','').strip(),
                            'Unresolved finding on '+name+' '+key)
    return doc


def qualify(bundle, assets, approval):
    require(approval['manifest_sha256']==release.sha((bundle/'images.lock.json').read_bytes()),'Manifest drift')
    expected = {'michelangelo-'+p+'-'+release.VERSION+'.zip' for p in release.PROFILES}
    actual = {p.name:release.sha(p.read_bytes()) for p in assets.glob('*.zip')}
    require(set(actual)==expected and actual==approval['assets'],'Unqualified ZIP')
    for name in ('fresh_install','heatwave_tls','temporal','iam_callback','studio','training',
                 'batch','serving','upgrade','rollback','restore','runtime_inventory','external_images','archive'):
        check = approval['checks'][name]
        require(check['passed'] is True and check['receipt'].strip(),'Missing evidence: '+name)
    infra = approval['infrastructure']
    require(infra['inventory_sha256'] and infra['reviewer'].strip() and infra['evidence'].strip(),
            'Incomplete infrastructure review')
    if infra['status']!='cleared':
        require(infra['status']=='accepted' and infra['authorized'] is True and
                infra.get('scope')=='public-release' and infra.get('public_release') is True and
                infra['authority'].strip() and infra['owner'].strip() and
                dt.date.fromisoformat(infra['review_by']) >= dt.date.today(),'OKE risk decision required')


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('candidate',type=Path)
    parser.add_argument('decision',type=Path)
    parser.add_argument('keys',type=Path)
    parser.add_argument('out',type=Path)
    parser.add_argument('--qualification',type=Path)
    args=parser.parse_args()
    doc=review(args.candidate,read(args.decision),dt.datetime.now(dt.timezone.utc))
    require(doc['revision']==release.git('rev-parse','HEAD').decode().strip(),'Revision mismatch')
    if args.qualification:
        release.images.verify(args.out,release.VERSION)
        require((args.out/'images.lock.json').read_bytes()==(args.candidate/'images.lock.json').read_bytes(),'Candidate changed')
        qualify(args.out,args.out/'assets',read(args.qualification))
        print('Local review records complete. Verify public pull access and digests before announcing.')
    else:
        pub=args.keys/'release.pub'
        require(release.sha(pub.read_bytes())==(release.ROOT/'tools/release-key.sha256').read_text().strip(),'Unexpected signer')
        args.out.mkdir(mode=0o700,parents=True,exist_ok=False)
        shutil.copyfile(pub,args.out/'release.pub')
        shutil.copyfile(args.candidate/'images.lock.json',args.out/'images.lock.json')
        subprocess.run(['openssl','dgst','-sha256','-sign',args.keys/'manifest.key',
                        '-out',args.out/'images.lock.sig',args.out/'images.lock.json'],check=True)
        release.package(args.out,args.out/'assets')
