FROM docker.io/library/alpine@sha256:0f49f331d9212aff11b932863be4eb01cdf962969aa86dab7d1ee21ac6f5f52b AS wait-tools
# Retain security floors as Alpine supersedes builds. Capture exact versions in the image SBOM.
RUN apk add --no-cache --upgrade 'busybox>=1.37.0-r32' 'busybox-binsh>=1.37.0-r32' 'ssl_client>=1.37.0-r32' \
    'libcrypto3>=3.5.10-r0' 'libssl3>=3.5.10-r0'

FROM docker.io/library/redis@sha256:4bb14c07ce857ce857405c3403df345b53639b25473bb57fc909d396f10eebb9 AS session-store
# Retain security floors as Alpine supersedes builds. Capture exact versions in the image SBOM.
RUN apk add --no-cache --upgrade 'busybox>=1.37.0-r21' 'busybox-binsh>=1.37.0-r21' 'ssl_client>=1.37.0-r21' \
    'libcrypto3>=3.5.10-r0' 'libssl3>=3.5.10-r0'
