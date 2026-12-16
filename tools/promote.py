"""Promote reviewed artifacts without rebuilding. Default mode only checks local inputs."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile

from approve import require, read
import release

REPO = 'subhanchaudry/michelangelo-on-oci'


def prepare(candidate, bundle, receipt):
    manifest = release.images.verify(bundle,release.VERSION)
    require(release.sha((bundle/'release.pub').read_bytes()) ==
            (release.ROOT/'tools/release-key.sha256').read_text().strip(), 'Signer mismatch')
    require(receipt['publish_revision']==manifest['revision'],'Publication approval required')
    require(release.git('rev-parse','HEAD').decode().strip()==manifest['revision'],'Wrong checkout')
    sources = read(candidate/'private-sources.json')
    copies = []
    for name, item in manifest['images'].items():
        if name in release.images.PRIVATE_BUILD:
            continue
        ref = item['repository']+'@'+item['digest']
        src = sources.get(name,ref)
        require(src.endswith('@'+item['digest']),'Source digest drift')
        if name in sources:
            require(src.split('/')[0].endswith('.ocir.io'),'Unexpected staging host')
        copies.append((src, item['repository']+':'+release.VERSION,ref))
    assets = []
    for profile in release.PROFILES:
        path = bundle/'assets'/f'michelangelo-{profile}-{release.VERSION}.zip'
        checksum = path.with_suffix('.zip.sha256')
        require(checksum.read_text().strip()==release.sha(path.read_bytes())+'  '+path.name,
                'Checksum mismatch')
        assets.extend([path,checksum])
    return manifest,copies,assets


def main():
    parser=argparse.ArgumentParser()
    for name in ('candidate','decision','keys','bundle','qualification'):
        parser.add_argument(name,type=Path)
    parser.add_argument('--publish',action='store_true')
    args=parser.parse_args()
    subprocess.run(['python3','-B',Path(__file__).with_name('approve.py'),args.candidate,
                    args.decision,args.keys,args.bundle,'--qualification',args.qualification],check=True)
    manifest,copies,assets=prepare(args.candidate,args.bundle,read(args.qualification))
    tag='v'+release.VERSION
    if not args.publish:
        print('Local checks passed. No remote changes.')
        return
    gh=['gh','api','repos/'+REPO+'/commits/'+tag]
    require(json.loads(subprocess.check_output(gh))['sha']==manifest['revision'],'Publish only a matching tag')
    for src,dst,ref in copies:
        if src!=ref:
            subprocess.run(['skopeo','copy','--preserve-digests','docker://'+src,'docker://'+dst],check=True)
    # Deliberately do not change package visibility. A private package must fail this check.
    with tempfile.TemporaryDirectory() as tmp:
        auth=Path(tmp)/'auth.json'
        auth.write_text('{"auths":{}}')
        for _,dst,ref in copies:
            digest=ref.split('@')[1]
            for image in (dst,ref):
                subprocess.run(['skopeo','inspect','--no-creds','--raw','docker://'+image],
                               check=True,stdout=subprocess.DEVNULL)
                release.images.inspect_image('docker://'+image,digest,auth)
    public=[args.bundle/n for n in ('images.lock.json','images.lock.sig','release.pub')]
    subprocess.run(['gh','release','create',tag,'--repo',REPO,'--verify-tag',
                    '--title','Michelangelo on OCI '+release.VERSION,'--notes-file',
                    release.ROOT/'docs/release-notes.md',*assets,*public],check=True)


if __name__=='__main__':
    main()
