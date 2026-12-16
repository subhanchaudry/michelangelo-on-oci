"""Check private qualification PodList snapshots without writing their contents."""
import argparse
import hashlib
import json
from pathlib import Path
from posixpath import normpath
import release

ROLES = {'identity': {'ma-identity'}, 'delivery': {'logs', 'model-delivery'},
         'examples': {'reconciler', 'ray'}, 'envoy': {'envoy'}}
PROTECTED = ('/usr', '/sbin', '/bin', '/lib', '/lib64', '/etc/fstab',
             '/etc/ld.so.preload', '/etc/ld.so.conf', '/etc/ld.so.conf.d')


def require(ok, message):
    if not ok:
        raise ValueError(message)


def restrictions(spec, c):
    pod = spec.get('securityContext', {})
    sec = c.get('securityContext', {})
    caps = sec.get('capabilities', {})
    require(not any(spec.get(k) for k in ('hostPID','hostIPC','hostNetwork','ephemeralContainers')),
            'Host namespace or ephemeral container')
    require(not sec.get('privileged') and sec.get('allowPrivilegeEscalation') is False and
            'ALL' in caps.get('drop', []) and not caps.get('add'), 'Privilege restrictions missing')
    uid = sec.get('runAsUser', pod.get('runAsUser'))
    require(sec.get('runAsNonRoot', pod.get('runAsNonRoot')) is True and
            type(uid) is int and uid > 0, 'Non-root UID missing')
    require(not c.get('volumeDevices') and not any('hostPath' in v for v in spec.get('volumes', [])),
            'Host volume or raw device')
    for m in c.get('volumeMounts', []):
        path = '/' + normpath(m['mountPath']).lstrip('/')
        require(path != '/' and not any(path == p or path.startswith(p+'/') or
                p.startswith(path+'/') for p in PROTECTED), 'Runtime file overlay')
        require(m.get('mountPropagation','None') == 'None', 'Unexpected mount propagation')
    return uid


def check(manifest, snapshots):
    release.images.validate(manifest,release.VERSION)
    digests = {manifest['images'][n]['digest']:n for n in ROLES}
    require(len(digests)==len(ROLES),'Ambiguous digest')
    required = {(n,r) for n,roles in ROLES.items() for r in roles}
    observed = set()
    evidence = []
    for snapshot in snapshots:
        for pod in snapshot['items']:
            spec = pod['spec']
            for key, status_key in [('containers','containerStatuses'),('initContainers','initContainerStatuses')]:
                statuses = {x['name']:x for x in pod.get('status',{}).get(status_key,[])}
                for c in spec.get(key,[]):
                    status = statuses.get(c['name'],{})
                    digest = c['image'].partition('@')[2]
                    actual = status.get('imageID','').split('@')[-1].removeprefix('docker-pullable://')
                    if actual not in digests and digest not in digests:
                        continue
                    require(actual == digest and digest in digests, 'Runtime digest mismatch')
                    name = digests[digest]
                    uid = restrictions(spec,c)
                    role = c['name']
                    if name=='examples' and pod['metadata'].get('labels',{}).get('ray.io/node-type') in ('head','worker'):
                        role='ray'
                    if name=='envoy' and pod['metadata'].get('namespace') not in ('ma-gateway','envoy-gateway-system'):
                        continue
                    if status.get('ready') or status.get('state',{}).get('terminated',{}).get('exitCode')==0:
                        observed.add((name,role))
                        evidence.append(dict(component=name,role=role,digest=digest,uid=uid))
    require(required<=observed,'Missing running workloads '+str(sorted(required-observed)))
    return evidence


if __name__ == '__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('bundle',type=Path)
    parser.add_argument('pod_lists',type=Path,nargs='+')
    args=parser.parse_args()
    doc=release.images.verify(args.bundle,release.VERSION)
    samples=[p.read_bytes() for p in args.pod_lists]
    print(json.dumps(dict(manifest_sha256=release.sha((args.bundle/'images.lock.json').read_bytes()),
                          snapshots=[hashlib.sha256(s).hexdigest() for s in samples],
                          observations=check(doc,[json.loads(s) for s in samples])),indent=2))
