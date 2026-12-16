"""Build pinned workflow, proxy and database-client dependencies for this release."""
import json
import re
from pathlib import Path
import shutil
import tempfile

SOURCES = {
    'gateway': ('https://github.com/envoyproxy/gateway.git', 'v1.10.1', 'e2c83b25ec870dfaec99f116ef971ddc08c8b075'),
    'caddy': ('https://github.com/caddyserver/caddy.git', 'v2.11.9', '0d98caea58f794f88e709b1bef2880996a471bca'),
    'temporal': ('https://github.com/temporalio/temporal.git', 'v1.24.2', '5677de76317b572458b8f151525886df87869972'),
    'temporal_cli': ('https://github.com/temporalio/cli.git', 'v1.10.2', '1740694e64d7c667e880a0c48c78178c3acce386'),
    'kuberay': ('https://github.com/ray-project/kuberay.git', 'v1.7.2', 'fb5edf56ce1e2783bf3adbc4fbec97488ef208f1'),
    'kyverno': ('https://github.com/kyverno/kyverno.git', 'v1.19.2', 'e63308f1e16c05cd009ac4864be6ec25c66b49be'),
    'dockerize': ('https://github.com/jwilder/dockerize.git', 'v0.16.0', '079eb740a8fecb12b7705bfaa1abb06888c60c2e'),
}


def source(core, name):
    repository, tag, commit = SOURCES[name]
    path = core.WORK / ('support-source-' + name + '-' + commit)
    if not path.exists():
        core.run(['git', 'clone', '--depth', '1', '--single-branch', '--branch', tag, repository, path])
    if core.run(['git', 'rev-parse', 'HEAD'], cwd=path, capture=True).strip() != commit:
        raise RuntimeError('Support source tag differs from its pinned commit')
    if core.run(['git', 'status', '--porcelain', '--untracked-files=all'], cwd=path, capture=True).strip():
        raise RuntimeError('Support source checkout has unreviewed changes')
    return path


def patch_kuberay_node_probes(operator):
    """Use Python for the pinned operator's loopback exec health probes."""
    constants = operator / 'controllers/ray/utils/constant.go'
    wget = ('// BaseWgetHealthCommand checks a single health URL; args: timeout_sec, port, path (no leading slash).\n'
            '\t// This is used for Ray versions that rely on exec probes and assume common CLI tools exist in the image.\n'
            '\tBaseWgetHealthCommand = "wget --tries 1 -T %d -q -O- http://localhost:%d/%s | grep success"')
    probe = ('from http.client import HTTPConnection; c=HTTPConnection(\'localhost:%d\', timeout=%d); '
             'c.request(\'GET\', \'/%s\'); r=c.getresponse(); '
             'raise SystemExit(0 if 200 <= r.status < 300 and b\'success\' in r.read(4096) else 1)')
    replacement = ('// BaseRayNodeHealthCommand checks a loopback health URL; args: port, timeout_sec, path.\n'
                   '\tBaseRayNodeHealthCommand = `python -c "' + probe + '"`')
    original = constants.read_text()
    if original.count(wget) != 1:
        raise RuntimeError('KubeRay health command differs from the pinned release')
    pods = operator / 'controllers/ray/common/pod.go'
    template = pods.read_text()
    pattern = r'utils\.BaseWgetHealthCommand,(\s+)([^\n]+),\s+([^\n]+),\s+(utils\.Ray\w+HealthPath),'
    def migrate(match):
        indent, timeout, port, path = match.groups()
        return ('utils.BaseRayNodeHealthCommand,' + indent + (',' + indent).join((port, timeout, path)) + ',')
    template, count = re.subn(pattern, migrate, template)
    if count != 3 or 'BaseWgetHealthCommand' in template:
        raise RuntimeError('KubeRay node health probes differ from the pinned release')
    constants.write_text(original.replace(wget, replacement))
    pods.write_text(template)


def build(core, config, tag, manifest_sha256, selected=None, failures=None):
    import image_provenance
    context = Path(tempfile.mkdtemp(prefix='release-support-build-', dir=core.WORK))
    sources = set(SOURCES)
    if selected in ({'caddy'}, {'gateway'}):
        sources = set(selected)
    for name in sorted(sources):
        shutil.copytree(source(core, name), context / name, ignore=shutil.ignore_patterns('.git'))
    for dependency, destination in [('gateway', 'gateway'), ('caddy', 'caddy'), ('temporal', 'temporal'), ('temporal_cli', 'temporal_cli'), ('kuberay', 'kuberay/ray-operator'), ('kyverno', 'kyverno')]:
        if dependency not in sources:
            continue
        for filename in ('go.mod', 'go.sum'):
            shutil.copyfile(core.ROOT / 'dependencies' / dependency / filename, context / destination / filename)
    if 'temporal_cli' in sources:
        for filename in ('go.mod', 'go.sum'):
            shutil.copyfile(core.ROOT / 'dependencies/temporal_cli/cliext' / filename, context / 'temporal_cli/cliext' / filename)
        patch_kuberay_node_probes(context / 'kuberay/ray-operator')
    images = json.loads((core.WORK / 'support-images.json').read_text())
    builds = [
        ('caddy', 'caddy-runtime.Dockerfile', None),
        ('wait_tools', 'alpine-support.Dockerfile', 'wait-tools'),
        ('session_store', 'alpine-support.Dockerfile', 'session-store'),
        ('mysql_client', 'mysql-client-runtime.Dockerfile', None),
        ('envoy', 'envoy-runtime.Dockerfile', None),
        ('temporal_admin', 'temporal-runtime.Dockerfile', 'admin'),
        ('temporal_server', 'temporal-runtime.Dockerfile', 'server'),
    ]
    operator_binaries = {'gateway': 'envoy-gateway', 'kuberay': 'kuberay', **{'kyverno_' + n.replace('-', '_'): n for n in ('kyverno', 'kyverno-init', 'kubectl-kyverno', 'background-controller', 'cleanup-controller', 'reports-controller', 'readiness-checker')}}
    builds += [(name, 'operator-runtime.Dockerfile', name if name in ('gateway', 'kuberay') else 'kyverno') for name in operator_binaries]
    for name, dockerfile, target in builds:
        if selected is not None and name not in selected:
            continue
        try:
            shutil.copyfile(core.ROOT / dockerfile, context / dockerfile)
            image = config['registry'] + ':' + name.replace('_', '-') + '-' + tag
            metadata = core.WORK / (name + '-build.json')
            args = ['docker', 'buildx', 'build', '--platform', 'linux/amd64', '--push',
                    '--metadata-file', metadata, '-f', context / dockerfile, '-t', image]
            if name in operator_binaries:
                args += ['--build-arg', 'BINARY=' + operator_binaries[name]]
            if name == 'envoy':
                args += ['--no-cache-filter', 'runtime-security']
            if target:
                args += ['--target', target]
            args.append(context)
            core.run(args)
            digest = json.loads(metadata.read_text())['containerimage.digest']
            record = image_provenance.pin({name: {'image': image, 'digest': digest,
                'pinned': config['registry'] + '@' + digest}}, core.run)[name]
            if name == 'temporal_admin':
                # Exercise the chart's non-root reader before publishing any schema Job.
                core.run(['docker', 'run', '--rm', '--platform', 'linux/amd64',
                          '--user', '1000:1000', '--network=none', '--read-only',
                          '--cap-drop=ALL', '--security-opt=no-new-privileges',
                          '--entrypoint', 'sh', record['pinned'], '-ec',
                          'test -d /etc/temporal/schema/mysql/v8/temporal/versioned && '
                          'test -d /etc/temporal/schema/mysql/v8/visibility/versioned && '
                          'find /etc/temporal/schema/mysql/v8 -type f -exec cat {} + >/dev/null'],
                         capture=True)
                record['nonroot_schema_read_verified'] = True
            if name == 'gateway':
                # The chart's pre-install/upgrade hook overrides the entrypoint.
                core.run(['docker', 'run', '--rm', '--platform', 'linux/amd64',
                          '--entrypoint', 'envoy-gateway', record['pinned'],
                          'certgen', '--help'], capture=True)
                record['chart_certgen_command_verified'] = True
            if name == 'kuberay':
                core.run(['docker', 'run', '--rm', '--platform', 'linux/amd64',
                          '--entrypoint', '/manager', record['pinned'], '--help'],
                         capture=True)
                record['chart_manager_command_verified'] = True
            record.update(installer_source_manifest_sha256=manifest_sha256,
                          platform='linux/amd64', release=tag, security_gate='requires-runtime-scan')
            images[name] = record
            # Helm dependencies concatenate repository:tag; retain the tag alongside
            # the immutable executable digest rather than producing repository:@digest.
            config[name + '_image'] = image + '@' + record['digest']
            core.save(core.WORK / 'support-images.json', images)
        except Exception as exc:
            if failures is None:
                raise
            failures.append(name)
            print('Build failed:', name, type(exc).__name__, flush=True)
    return images
