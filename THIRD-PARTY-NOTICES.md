# Third-party notices

Original OCI deployment and integration code in this repository is licensed under Apache-2.0. Third-party material retains its original license; the repository license does not replace those terms.

## Michelangelo AI

This distribution integrates Michelangelo AI v0.13.0, upstream commit `22f282b7641ed88af97061c66040cdc18f04347d`, from [michelangelo-ai/michelangelo](https://github.com/michelangelo-ai/michelangelo). Michelangelo AI is licensed under Apache-2.0. A copy is included in [LICENSES/Michelangelo-Apache-2.0.txt](LICENSES/Michelangelo-Apache-2.0.txt). The OCI overlays modify authentication, runtime configuration, dependency selection, and model lifecycle integration. Upstream copyright notices remain applicable.

## Temporal and Dockerize source builds

The workflow images rebuild Temporal 1.24.2 (MIT) with dependency updates and use Dockerize 0.16.0 (MIT). Their pinned source commits are recorded by the installer. Original license files are retained in built images. The Temporal server and MySQL schema sources remain on 1.24.2.

## Caddy, KubeRay, Kyverno, and Envoy Gateway source builds

The installer rebuilds Caddy 2.11.9, KubeRay 1.7.2, Kyverno 1.19.2, and Envoy Gateway 1.10.1 with pinned source commits and dependency updates. These projects use Apache-2.0; original license and applicable notice files are retained in the built images. Kyverno 1.19.2 retains the legacy ClusterPolicy behavior required by this distribution.

## SQLite source build

The identity, artifact-delivery, and CPU workflow images build SQLite 3.54.1 from checksum-pinned upstream source. SQLite is dedicated to the public domain. The source copyright disclaimer is retained in the installed library package. Source and checksum records are included in `DEPENDENCIES.json`.

## Dependencies and images

Release ZIPs contain deployment source and dependency instructions; they do not bundle upstream container-image layers or downloaded Python, Go, or operating-system packages. The all-in-one installer copies 24 approved prebuilt images by digest into the customer's private registry. MySQL Router and Triton derivatives are excluded from GHCR and release assets. The installer retrieves their vendor bases by digest and builds them privately on the customer bootstrap host. Do not publish those local derivatives without a separate redistribution review. The source revision and image inventory accompany each release. External dependencies remain subject to their own terms.

Dependency inputs are recorded in `DEPENDENCIES.json`, the Terraform provider lock files, and the all-in-one installer dependency locks. The installer records the executable digests it deploys. Retain the licenses and notices supplied in those components. Redistribution of built images requires reviewing their own terms, including source-availability obligations where applicable.

The deployment uses components including Kubernetes, Temporal, Ray, KubeRay, Triton, Envoy, MySQL Router, Caddy, OAuth2 Proxy, Redis, and OCI Terraform providers. These projects have independent licenses and maintenance policies. MySQL Router is obtained from Oracle Container Registry; its upstream license and source-distribution terms apply to any redistribution of that image.

Project and product names identify compatibility and do not imply sponsorship or certification.

## Image sources and license records

The source tree includes build recipes and dependency pins. An image distribution also requires its own notices and source materials. Use the exact release inventory to identify the binaries installed at a site.

| Component | Source and build references |
| --- | --- |
| Redis 8.2.13 | The selected license for Redis 8 code is [AGPLv3](https://www.gnu.org/licenses/agpl-3.0.html). Retain the [upstream license and earlier contribution terms](https://github.com/redis/redis/blob/8.2.13/LICENSE.txt). The [Alpine recipe](https://github.com/redis/docker-library-redis/blob/5957de048ebc5574b2ab20b2a87f835c2bcb8fa1/alpine/Dockerfile) pins the [source archive](https://github.com/redis/redis/archive/refs/tags/8.2.13.tar.gz). |
| BusyBox 1.37.0 | Retain GPLv2, the upstream source, build configurations and Alpine patches for the installed revision. See [r23](https://github.com/alpinelinux/aports/tree/e61d2b098f0b92d1d2714b5feb2998f947fbed1b/main/busybox) and [r34](https://github.com/alpinelinux/aports/tree/6422f83c4def36e87e1f3dab6033284a72f85dae/main/busybox). |
| Studio web server | [NGINX 1.31.6](https://nginx.org/download/nginx-1.31.6.tar.gz), [packaging revision](https://github.com/nginx/pkg-oss/tree/3f35c0cbac32cd1ceb2ba325347c514f9e9d4ec6), [njs](https://github.com/nginx/njs/tree/1b648f8805596c95368f8fa428a5c38c5d279857) and [ACME module](https://github.com/nginx/nginx-acme/tree/17a35ab2c8cb94a63c828a9ead41e1f39d0c6ff8). Retain the [NGINX notice](https://nginx.org/LICENSE) and the applicable module notices. |
| libyuv | [Source revision and license](https://chromium.googlesource.com/libyuv/libyuv/+/94644361b4fc21befdadbf425a5d256b17f20565/) and [Alpine recipe](https://github.com/alpinelinux/aports/tree/6d055fa770a2fbbd807ee496c4dc8c69d00fbee4). |
| Python and native dependencies | Retain each installed wheel’s metadata, bundled library notices and source records. The CPU examples image uses the [CPU-only XGBoost distribution](https://pypi.org/project/xgboost-cpu/2.1.4/). Earlier image digests containing NCCL retain their original notice requirements. |

These references identify upstream materials. Keep the corresponding source, build scripts, modifications and notices with each binary release as required by the applicable licenses. The MySQL setup image includes MySQL Community packages and requires separate source coverage from the site-built Router.
