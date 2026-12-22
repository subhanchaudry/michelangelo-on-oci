# Michelangelo AI on Oracle Cloud Infrastructure

Train, evaluate and serve models in your OCI tenancy. Studio uses OCI IAM for sign-in. Training, batch prediction and model serving run on private Oracle Kubernetes Engine (OKE) nodes.

**[Download the all-in-one installer](https://github.com/subhanchaudry/michelangelo-on-oci/releases/download/v0.13.0-oci.1/michelangelo-all-in-one-0.13.0-oci.1.zip)** · [SHA-256](https://github.com/subhanchaudry/michelangelo-on-oci/releases/download/v0.13.0-oci.1/michelangelo-all-in-one-0.13.0-oci.1.zip.sha256) · [Release 0.13.0-oci.1](https://github.com/subhanchaudry/michelangelo-on-oci/releases/tag/v0.13.0-oci.1) · [Documentation](https://subhanchaudry.github.io/michelangelo-on-oci/)

## Deploy Michelangelo AI

1. Review [capacity, IAM and networking](docs/installation.md#prerequisites) and the [OKE advisory](docs/security.md#managed-infrastructure-advisory). OCI resources incur charges.
2. Use the [installation guide](docs/installation.md) to verify the package, configure one environment and apply with Terraform or OCI Resource Manager. GitHub’s automatic source ZIP omits the signed image inventory.
3. Open the Terraform output `application_url` as an invited user. [Run a first workflow](docs/operations.md#first-workflow) and confirm the model and predictions are available.

## Choose one package

| Download | What it creates | When to use it |
| --- | --- | --- |
| [All-in-one](https://github.com/subhanchaudry/michelangelo-on-oci/releases/download/v0.13.0-oci.1/michelangelo-all-in-one-0.13.0-oci.1.zip) | Studio, IAM integration, model services and infrastructure in an existing compartment | Install the complete platform |
| [Terraform foundation](https://github.com/subhanchaudry/michelangelo-on-oci/releases/download/v0.13.0-oci.1/michelangelo-terraform-0.13.0-oci.1.zip) | Infrastructure in a new child compartment | Manage the infrastructure separately with Terraform |
| [Resource Manager foundation](https://github.com/subhanchaudry/michelangelo-on-oci/releases/download/v0.13.0-oci.1/michelangelo-resource-manager-0.13.0-oci.1.zip) | Infrastructure in a new child compartment with Console forms | Manage the infrastructure separately through OCI |

Each package owns independent Terraform state. The foundations do not install Studio. Applying multiple packages to the same resources can cause conflicts.

## Reference architecture

[![Studio access through OCI IAM with private OKE compute, MySQL, OCIR and Object Storage](docs/architecture.svg)](docs/architecture.md)

[Runtime design](docs/architecture.md) · [Image distribution](docs/architecture.md#image-distribution-and-trust-boundaries) · [Download PNG](docs/architecture.png)

The installer mirrors 24 digest-pinned Linux AMD64 images from GitHub Container Registry and builds MySQL Router and Triton in your tenancy. Workloads pull all 26 images from private OCI Container Registry.

## Operate a site

- [Operations](docs/operations.md) covers access, model workflows, monitoring, upgrades, backups and recovery.
- [Security](docs/security.md) explains application permissions, image verification and the separate review of managed infrastructure.
- [Release notes](docs/release-notes.md) include version compatibility, source archives and notices. See the [license](LICENSE) and [third-party notices](THIRD-PARTY-NOTICES.md).

## Upstream and compatibility

[Michelangelo AI](https://github.com/michelangelo-ai/michelangelo) is Uber's open-source ML platform. This distribution pins [v0.13.0 at 22f282b](https://github.com/michelangelo-ai/michelangelo/tree/22f282b7641ed88af97061c66040cdc18f04347d); newer upstream documentation may describe different behavior. Upstream features labeled **Coming soon**, including Studio resource views, retain that status.

The included configuration uses Temporal, Ray, Triton, MySQL, OCI IAM, Object Storage, and OCIR. It is a CPU deployment with one system node and two CPU workers by default. High availability, project-level team isolation, GPU workloads, and migration of an existing site's history are outside this configuration. See the operating boundaries before selecting a customer deployment topology.

This repository supplies deployment software; it does not establish an Oracle or Uber managed-service support commitment. Upstream components and dependencies retain their respective licenses and support arrangements.
