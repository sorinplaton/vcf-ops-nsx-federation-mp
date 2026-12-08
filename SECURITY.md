# Security

## Reporting a vulnerability

Report a vulnerability through the repository's Security tab ("Report a vulnerability"), not in a public issue.
Give the version of the pack, the versions of NSX and VCF Operations, and the steps to reproduce.

This is a community project with one maintainer: reports are handled on a best-effort basis, with no guaranteed
response time. A fix for a confirmed vulnerability of the adapter or its image is released in the latest release
line only ([SUPPORT.md](SUPPORT.md)). An organisation that needs a guaranteed time can build the pack and
its image itself from the source (Option B of [docs/INSTALL.md](docs/INSTALL.md)).

## What the pack can do

- **NSX:** the adapter only sends GET requests (`pack/app/nsxclient.py`). A read-only account is enough; the
  built-in `audit` account was tested. With certificate trust `enforce` or `ca`, each session is bound to the
  certificate that was checked.
- **VCF Operations:** the adapter uses the connection the collector gives it. It reads the objects of its own
  adapter kind and the NSX clusters of the built-in NSX integration. It deletes objects of its own account only
  when "Delete objects that left NSX after (days)" is above 0 (default 0).
- **Install scripts:** `install/` holds scripts run by an administrator from the build host. `diagnostics.py` only
  reads. `install_unsigned.sh` and `install_pak.py` switch "Allow unsigned PAK installation" through the CaSA API
  of VCF Operations (local admin account, basic authentication), wait for the administrator's upload in the UI,
  switch the setting off again and restart the accounts. `federation_groups.py` and
  `notification_rules.py` create or update the per-federation groups (and their policy assignment) and a
  notification rule. `cleanup_content.py` deletes only definitions with the IDs the pack generates and, with
  `--legacy-objects`, the objects of the pack keyed by name before 1.9.0. No script reads or prints a credential
  of an account.

## Supply chain

Releases come from Git only. A `v*` tag runs `.github/workflows/release.yml`, which builds the pack and both images
from that tag and publishes them; nobody pushes an image by hand. That path is protected as follows:

- **Who can release.** Only a repository admin can create, move or delete a `v*` tag (ruleset "release tags").
  The release job runs in the environment `release`, which waits for the maintainer's approval and alone holds
  the Docker Hub token. `main` changes only through a pull request with green checks (ruleset "main").
- **Least privilege.** Pull-request builds run with a read-only token, publish nothing and sign nothing. Only the
  release job can write packages or create a release. Two jobs can request an OIDC token: the release job, for
  signing, and the Scorecard job, to publish its results. Checkouts keep no credentials
  (`persist-credentials: false`).
- **Pinned inputs.** Every GitHub Action is pinned by commit SHA. The tooling image's base is pinned by digest,
  and every Python package of the build, of the CI tools and of the test tools is locked with its hashes
  (`--require-hashes`). The test job also installs the package list of the adapter image
  (`pack/image-requirements.txt`), which gives exact versions without hashes. The adapter image adds exactly
  five packages to the SDK base image, installed with `--no-deps --require-hashes`
  (`pack/adapter_requirements.txt`, written by `tools/hash_requirements.py`); a test checks that their versions
  equal the image lock. The SDK's own `base-adapter` image is built by `mp-build` from a template inside the SDK
  and cannot be pinned from this repository; it is only a build stage. The image that ships is built on a Wolfi
  base pinned by digest (`pack/Dockerfile`), whose `python-3.11` package is the current one at build time.
  Dependabot proposes updates monthly, except for that base, which is moved by hand.
- **Signatures and attestations.** Each release signs the pack and both images keyless with Sigstore: the
  certificate names this repository, `release.yml` and the tag. All three also get a SLSA build provenance
  attestation (`gh attestation verify`), and the adapter image a signed CycloneDX SBOM attestation
  (`cosign verify-attestation --type cyclonedx`), on `ghcr.io` and on Docker Hub. The release job verifies them
  before it creates the draft release, except the SBOM attestation of the Docker Hub copy.
- **Scanning.** The release and pull-request builds scan the adapter image with Trivy and stop on a HIGH or
  CRITICAL vulnerability that has a fixed version (CRITICAL only up to 1.13.7). The full report is a release asset
  (`NSXFederation_<version>.trivy.txt`). The SBOM of a release is read from the built image by the same tool, so it
  lists the Python packages and the OS packages that ship. After a release, the workflow `scan-released` scans the
  adapter image of the latest release every Monday and fails on a HIGH or CRITICAL vulnerability with a fix
  published since; the fix is a new release. CodeQL analyses the Python code and the workflows on every pull
  request and weekly (`codeql.yml`).
- **Install-time check.** VCF Operations cannot read these signatures (KB 415279). `install/install_unsigned.sh`
  runs `install/verify_pak.sh` first. By default it checks the SHA-256 of the pack and needs no cosign, Docker or
  network: against `FEDMP_PAK_SHA256` (the value the organisation recorded for that file), else against
  `<pack>.sha256` or a `SHA256SUMS` that lists the pack, next to it. A mismatch stops the install. Without any of
  them the pack is refused, unless `FEDMP_ALLOW_UNCHECKED=1` (installed with a warning) or the signature of the pack
  is checked instead (`FEDMP_VERIFY=1` with its `.sigstore.json`). A checksum file that travels with the
  pack catches a damaged download, not a replaced one: the value recorded with the change, given in
  `FEDMP_PAK_SHA256`, is the control. It also prints the adapter image digest the pack names, to compare with the
  release notes or the digest that was promoted.
  The signature check is optional, with `FEDMP_VERIFY=1`: a released pack whose `.sigstore.json` is next to it must
  verify, and the adapter image the pack names must have a verified signature, even without the bundle.
  `FEDMP_RELEASE=<version>` then accepts only the signatures of that release, which refuses an older signed
  release. The organisations that check signatures usually do it once, before the images enter their registry
  ([INSTALL-ENTERPRISE.md](docs/INSTALL-ENTERPRISE.md), step 4), not on each install.
- **Scorecard.** OpenSSF Scorecard scores the repository weekly; the results are in the Security tab and on
  scorecard.dev.
- **Key signatures end with v1.14.1.** Releases up to `v1.13.2` were signed with the project key (`cosign.pub`).
  From `v1.13.3` to `v1.14.1` the maintainer added key signatures next to the keyless ones. From `v1.14.2` releases
  are keyless only: `cosign.pub` is no longer at the root of `main`, and stays in the repository at the tag
  `v1.14.1` and on the release pages up to it, for the releases it signed.
- `pack/image-requirements.txt` lists the Python packages of the adapter image, written from a built image by
  `tools/image_lock.sh`. CI checks it against the known-vulnerability databases on every push and every Monday
  (`pip-audit`), and produces a CycloneDX SBOM as the build artifact `sbom`.
- The SDK library pins `cryptography` 44.0.0, which has known vulnerabilities. The image installs 50.0.2 in its
  place; the SDK only uses it to load a PEM certificate. The base image's `setuptools` is upgraded to 84.2.1, and
  `pip` is removed from the image.
- From release 1.13.7 the adapter image is built in two stages: the SDK's `base-adapter` image (Debian 12) is the
  build stage, and its Python files are copied onto a Wolfi base with Python 3.11. The Trivy report of release
  1.13.7 lists no vulnerability. The image ships OpenSSL 4.0 (4.0.3 in release 1.13.7, per its Trivy report) where the Debian base had
  OpenSSL 3.
- Releases up to 1.13.6 ship the Debian 12 base itself. The Trivy report of release 1.13.5
  (`NSXFederation_1.13.0.trivy.json`) lists 102 HIGH or CRITICAL vulnerabilities (100 HIGH, 2 CRITICAL) in Debian
  packages that have no fixed version in Debian 12, and three on setuptools 70.3.0, the `pkg_resources` copy that
  pip bundles.
- The pack is not signed by Broadcom: installing it requires "Allow unsigned PAK installation" in VCF Operations.
  KB 415279 shows the admin console; the CaSA API of the appliance sets it too
  (`/casa/upgrade/cluster/pak/allow_unsigned_pak`). `install/install_unsigned.sh` turns it on just before the
  upload and off again however it ends, and reads it back each time. The upload stays in the UI: the CaSA upload
  API refuses an unsigned pack even with the setting on (VCF Operations 9.1.2).
