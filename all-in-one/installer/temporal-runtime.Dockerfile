# Source directories are verified against pinned commits before the build.
FROM --platform=$BUILDPLATFORM docker.io/library/golang@sha256:dc0963f32053e4bc451d24d87e3892d42d01021b61f093e98eb95c0352bb84b0 AS build
ENV GOOS=linux GOARCH=amd64 CGO_ENABLED=0
WORKDIR /src/temporal
COPY temporal/ ./
RUN CGO_ENABLED=0 go build -mod=readonly -trimpath -o /out/temporal-server ./cmd/server && CGO_ENABLED=0 go build -mod=readonly -trimpath -o /out/temporal-sql-tool ./cmd/tools/sql
WORKDIR /src/dockerize
COPY dockerize/ ./
RUN CGO_ENABLED=0 go build -mod=readonly -trimpath -o /out/dockerize .
FROM docker.io/temporalio/server@sha256:16de74d893e813053b82551eb4463c795b368d2029520b4c8fe2e47e1c336bb9 AS legacy
FROM docker.io/temporalio/admin-tools@sha256:d6655e288364110b61204fbae5f103232b2c5c78e647a27bc11603d274145809 AS admin-base
FROM admin-base AS cli
USER 0:0
# Verify the published Linux AMD64 CLI archive before extracting only its binary and license.
ADD --checksum=sha256:83393382bc386e64e6b18fd62e2f145662e38a130b075c9c71c4ff65eacf7894 https://github.com/temporalio/cli/releases/download/v1.10.2/temporal_cli_1.10.2_linux_amd64.tar.gz /tmp/temporal-cli.tar.gz
RUN mkdir /out && tar -xzf /tmp/temporal-cli.tar.gz -C /out temporal LICENSE
FROM admin-base AS admin
USER 0:0
RUN apk add --no-cache --upgrade busybox=1.37.0-r32 busybox-binsh=1.37.0-r32 ssl_client=1.37.0-r32 \
    libcrypto3=3.5.10-r0 libssl3=3.5.10-r0
# This distribution needs the MySQL schema tool and namespace CLI only.
RUN rm -f /usr/local/bin/tdbg /usr/local/bin/temporal-cassandra-tool /usr/local/bin/temporal-elasticsearch-tool && rm -rf /etc/temporal/schema
COPY --from=build /out/temporal-sql-tool /usr/local/bin/temporal-sql-tool
COPY --from=cli --chmod=0755 /out/temporal /usr/local/bin/temporal
COPY --from=cli --chmod=0644 /out/LICENSE /usr/share/licenses/temporal/CLI-LICENSE
COPY temporal/schema/mysql /etc/temporal/schema/mysql
# Git checkouts inherit the private installer umask; schema assets are public.
RUN chmod -R a+rX /etc/temporal/schema/mysql
COPY temporal/LICENSE /usr/share/licenses/temporal/LICENSE
USER 1000:1000
FROM admin AS server
USER 0:0
RUN apk add --no-cache bash
COPY --from=legacy /etc/temporal /etc/temporal
COPY --from=build /out/temporal-server /out/dockerize /usr/local/bin/
COPY dockerize/LICENSE /usr/share/licenses/dockerize/LICENSE
RUN chown -R 1000:1000 /etc/temporal
USER 1000:1000
WORKDIR /etc/temporal
ENTRYPOINT ["/etc/temporal/entrypoint.sh"]
CMD []
