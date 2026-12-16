FROM --platform=$BUILDPLATFORM docker.io/library/golang@sha256:69a66737734b5ce5a8fd0d5f4a6f2cfa052d4c5771d9617947b0603680551deb AS build
ENV GOOS=linux GOARCH=amd64 CGO_ENABLED=0
COPY caddy /src/caddy
WORKDIR /src/caddy
RUN go build -mod=readonly -trimpath -o /out/caddy ./cmd/caddy
FROM docker.io/library/caddy@sha256:fc9cbc100585871d18d4e451cca7021785c90a7006087427ae5ceb3e4efe6424
# Retain security floors as Alpine supersedes builds. Capture exact versions in the image SBOM.
RUN apk add --no-cache --upgrade 'busybox>=1.37.0-r32' 'busybox-binsh>=1.37.0-r32' 'ssl_client>=1.37.0-r32' \
    'libcrypto3>=3.5.10-r0' 'libssl3>=3.5.10-r0'
COPY --from=build /out/caddy /usr/bin/caddy
COPY --from=build /src/caddy/LICENSE /licenses/caddy-LICENSE
