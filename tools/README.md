# Release operations

Use a clean checkout. Run `python3 -B tools/release.py check` and `python3 -B -m unittest discover -s tests`. Compare the candidate with the prior approved Git revision using `python3 -B tools/release.py select BASE`. Unknown changes require full qualification.

## Private build

The protected private-candidate environment needs STAGE_USER, STAGE_PASSWORD and STAGE_REPOSITORY for a dedicated private OCIR repository. Use an ephemeral Linux AMD64 builder with Docker Buildx, Git, Python, npm, Helm, Trivy and a private persistent /var/lib/ma-evidence mount. Only allow trusted main revisions. Keep credentials and raw scans out of public artifacts.

Run the caddy dispatch first. Then run full, or invoke `python3 -B tools/build_candidate.py REGISTRY OUTPUT --baseline PREVIOUS_SIGNED_BUNDLE` from the repository root. Omit the baseline for the first build. Retain the source revision, image list, SBOMs and scan JSON. The trial alone cannot be packaged. CPU runtime, collector, identity and support patches can rebuild separately. Shared application inputs trigger a full build.

## Review and sign

Keep the key directory offline. Compare release.pub to tools/release-key.sha256 through an independently trusted checkout. Never pass the private key to CI. Run `python3 -B tools/approve.py CANDIDATE DECISION KEYS OUTPUT` on the matching clean revision. DECISION is a private JSON object with manifest_sha256, reviewer, distribution_approved and scans keyed by component. Each entry contains sha256 of its Trivy report. Each disputed High or Critical match needs a not_affected entry keyed by vulnerability ID, target, package and installed version joined with |, containing reviewer and evidence. Review the underlying evidence manually. Refresh reports older than seven days and verify the scanner database is current.

## Qualification and promotion

Use separate Chicago state. Keep staging private until approved. Import each executable digest into the test site's private repository before testing the exact ZIP. Keep the same digest and manifest for promotion. Verify HTTPS and IAM separately. Check the inventory of actual containers, init containers, jobs, operator-created data planes and managed add-ons against the scan and review records.

Rerun the signing command with `--qualification RECEIPTS` to validate the asset hashes, functional checks and separate infrastructure decision. See qualify() for required fields. Review receipts and confirm authority independently. Only after both gates pass, copy approved digests with skopeo copy --preserve-digests, check anonymous pull access, and publish the same three ZIPs and checksums under the signed revision. Keep private records, backups and the signing key out of release assets.

Use tools/promote.py with the same candidate, decision, key directory, bundle and qualification file for a dry run. The qualification file must include publish_revision matching the approved commit. Only an authorized publisher should create the corresponding v-prefixed GitHub tag and invoke the command with --publish. Authenticate Skopeo to private staging and GHCR separately. Confirm package names and visibility first. The command copies by digest, checks anonymous access and creates the Release without changing package visibility. If a publication attempt is interrupted, inspect the remote tag, assets and package digests before retrying.

## Private vendor builds and runtime evidence

Schema 2 separates 24 GHCR destinations from two site builds. A reference scan for each site recipe remains mandatory during release review. Preserve site-specific image records and scan evidence separately. Never promote site builds. Verify that each retained public component has a distribution basis, including notices and corresponding source where required.

Collect protected PodList JSON snapshots during isolated training, serving and signed-in checks. Include the Gateway data plane, Ray, delivery sidecar, log service, publication reconciler and identity. Run `python3 -B tools/check_runtime.py BUNDLE POD_LIST...` and review the resulting digest and privilege evidence alongside the full runtime inventory. Keep snapshots private. Acceptance limited to isolated qualification does not authorize public release. An accepted infrastructure disposition for publication must specify scope `public-release` and `public_release` true.
