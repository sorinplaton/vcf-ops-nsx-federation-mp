# Changelog

Each release has a tag `v<version>`; the commit messages give the details.

## 1.15.1 (not published)

Pack version 1.15.1. The adapter image changes its base only: the adapter code, the object model and the alert,
symptom and recommendation definitions are those of 1.15.0.

- Adapter image: the Wolfi base moves to `sha256:08fde33c72c0…`, which carries glibc 2.44-r38. The previous base had
  2.44-r32, with a HIGH privilege escalation issue in programs that run with raised privileges (CVE-2026-136270,
  fixed in 2.44-r34). The weekly scan of the released image (`scan-released`) found it on 2026-12-21 in 1.15.0.

## 1.15.0 (2026-12-18)

Pack version 1.15.0. The managers of a federation no longer have to share one password.

- Credential: new optional fields. "User name" and "Password (second Global Manager address, if different)" are
  used on the second address of "Global Manager addresses". "Local Manager credential 2", "3" and "4" each take a
  list of locations (`name;name`), a user name and a password, used on the Local Managers of those locations.
  With the shared Local Manager fields, the Local Managers can have four different accounts. A field left empty
  takes the value of the fields it falls back to, and a location that no numbered credential names is read as
  before.
- Connection test: each Global Manager address is tested with its own credential.
- Password expiry: read on each manager for the user name used on that manager. Up to 1.14.3 it was read for the
  Global Manager user name on Global Managers and the shared Local Manager user name on locations.
- Upgrade: a credential made with an older pack has the new fields empty and collects as before. This is covered
  by a test of the suite, and not yet by an upgrade in the lab.
- `docs/OPERATIONS.md`: new section "Credentials per manager". README, `docs/INSTALL.md` (EN, FR) and the install
  runbook (EN, FR) name the new fields, and `docs/FEATURES.md` (EN, FR) has one line on them.
  `tools/localrun.py` takes them as `GM2_*` and `LM2_*` to `LM4_*`.
- Tests: `tests/test_credentials.py`. The fake NSX of the suite now refuses a manager's calls with HTTP 403 unless
  the adapter presents the account that manager accepts.

## 1.14.4 (2026-12-09)

Release 1.14.4, pack version 1.14.3. It is the first published release of that pack version: 1.14.2 and 1.14.3 were
built but not published, so an upgrade from 1.14.1 also brings the changes listed under them below. Against 1.14.3,
the content of the pack does not change: adapter code, object model, alert definitions and the base of the adapter
image are those of 1.14.3. The pack image changes. The workflow builds the pack again, as for every release: its
SHA-256 and the adapter digest it names are those of the 1.14.4 release notes.

- Pack image (`nsxfederation-pak`): it now carries `repack.py` next to the pack, and `SHA256SUMS` lists both
  files. An install from an internal registry (INSTALL-QUICK, INSTALL-ENTERPRISE) no longer downloads `repack.py`
  from `raw.githubusercontent.com`: the host that prepares the pack talks to the registry only. The digest and the
  signature of the pack image now cover the script as well. Up to 1.14.3 the image held the pack and `SHA256SUMS`.
- Build: after the push, the workflow takes both files out of the image, checks them against `SHA256SUMS`, and runs
  that `repack.py` on a copy of that pack (new address, same adapter digest). A pull request that changes
  `tools/repack.py` now runs the build.
- Install guides (EN, FR): step 2 of INSTALL-QUICK and step 7 of INSTALL-ENTERPRISE run `pak/repack.py`, and say
  where to get the script for an older release. The network table of INSTALL-ENTERPRISE names `github.com` only
  for the optional install scripts of steps 8 and 9. Both guides name release 1.14.4.
- After the publication: README, `docs/INSTALL.md` (EN, FR) and the upgrade section of `docs/OPERATIONS.md`, now
  "Upgrade from 1.14.1 to 1.14.4", name release 1.14.4. The Option A download and its checksum check were run
  against the published release.
- `SUPPORT.md` and README: the lab results of the 1.14.2 and 1.14.3 builds (install through an internal
  Artifactory, a collector group of two cloud proxies and one failover, collection in degraded mode without an
  active Global Manager), and what the lab has not tested.
- `docs/INSTALL-RUNBOOK.html` and `docs/INSTALL-RUNBOOK.fr.html`: the install from JFrog Artifactory as one HTML
  page to open in a browser. The reader types the names of the site once and every command is filled in; each
  step has a done box. The page loads nothing from the network and keeps what is typed in the browser. It holds
  the two digests of release 1.14.4, to update with every release (`docs/RELEASE.md`).
- `install/verify_pak.sh` is unchanged: in a `SHA256SUMS` with several lines it reads the line of the pack (test
  added).
- `docs/INSTALL-QUICK.md` (EN, FR): a new section "How the pieces fit" before the steps. It says what Artifactory,
  the pack and the adapter are, with a diagram of what each image holds and where it goes, numbered by the steps
  of the guide (`docs/img/quick-install-concept.svg`, drawn by `tools/gen_concept_diagram.py`). The two images
  the guide expects are now the first item of "What you need", and the network diagram closes that section.

## 1.14.3 (2026-12-08, not published)

Tagged and built, then replaced by 1.14.4 before publication: the tag stays, and its draft release was deleted.
Pack version 1.14.3. The adapter code, the object model and the alert, symptom and recommendation definitions are
those of 1.14.2, so an upgrade keeps every object and its history. The adapter image changes its base only; the
install scripts and the install guides change more.

Release 1.14.2 was tagged and built but not published: the Wolfi base of its adapter image carries OpenSSL 4.0.3-r8
(below). 1.14.3 replaces it; the 1.14.2 tag stays, its draft release was deleted, and nothing is published under 1.14.2.

- Adapter image: the Wolfi base moves to `sha256:cc7d4006ee76…`, which carries OpenSSL 4.0.4-r0. The previous base
  had 4.0.3-r8, with two HIGH denial-of-service issues in QUIC handling (CVE-2026-107494, CVE-2026-124709) that
  stopped the Trivy gate of the build. The adapter talks HTTPS over TCP, not QUIC.
- Cosign is optional at install. `install/verify_pak.sh` (called by `install/install_unsigned.sh`) checks by
  default the SHA-256 of the pack and reads the adapter image digest from it: no cosign, no Docker, no network.
  - The checksum is `FEDMP_PAK_SHA256` when set (it may be pasted as `sha256sum` prints it); else `<pack>.sha256`
    next to the pack, whatever name its line gives (a `.sha256` without a SHA-256 stops the install); else a
    `SHA256SUMS` next to the pack that lists it. Windows line ends are ignored.
  - Without any of them the pack is refused, as a rewritten (`_site`) pack without `FEDMP_PAK_SHA256` was up to
    1.14.2. `FEDMP_ALLOW_UNCHECKED=1` installs it anyway, with a warning; with `FEDMP_VERIFY=1` and the
    `.sigstore.json` of the pack next to it, the signature of the pack is checked instead. Up to 1.14.2 the scripts
    checked the signatures of a released pack by default.
  - The signature check runs only with `FEDMP_VERIFY=1`. `auto`, the default up to 1.14.2, is now another name for
    `1`: a host that sets `FEDMP_VERIFY=auto` needs cosign or Docker and access to Sigstore. Any other value is
    refused. `FEDMP_RELEASE` is read only with `FEDMP_VERIFY=1`.
  - `FEDMP_VERIFY=0` no longer skips the checksum: a stale `.sha256` of the original file next to a rewritten pack
    now stops the install (`MISMATCH`). Remove it, or set `FEDMP_PAK_SHA256`.
- Collector groups: `install/cluster_ca.py` puts the CA of the registry in `/etc/docker/certs.d/<registry>/` on
  every cloud proxy of a collector group over SSH, and tests an anonymous pull of the adapter image by digest on each
  one (`--check` writes nothing). INSTALL-ENTERPRISE step 8 now applies to every member of the group. The Custom CA
  field of the cloud proxy OVA does not reach Docker: tested in the lab in December 2026.
- Install guides (EN, FR), README, SECURITY.md and diagrams: no install path needs cosign; the signature checks are
  in an "Optional: check the signatures" section at the end of `INSTALL.md` and `INSTALL-ENTERPRISE.md`. Releases
  are still signed keyless with Sigstore, with an SBOM and provenance. The guides name release 1.14.3.
- `docs/OPERATIONS.md`: "Upgrade from 1.14.1 or 1.14.2 to 1.14.3" (the install scripts to take, what changes in
  the pack check, the pull test of the new digest on every member of the collector group).
- `docs/OPERATIONS.md`: "Upgrade from 1.13.x to 1.14.x" (the new install path, the pack check before and from
  1.14.3, the new NSX calls, the two values that change meaning, the new properties, the time limit of a cycle, the
  rollback).
- `docs/OPERATIONS.md`: where the adapter logs are on the cloud proxy. The cloud proxy mounts a folder of its own,
  `/usr/lib/vmware-vcops/user/log/adapters/NSXFederation/<id>/` (mode 750, the adapter user), over `/var/log` in
  the adapter container, so the mode the image sets since 1.14.2 applies only where the container runs without it
  (lab, VCF Operations 9.1.2). Documentation only: the image of 1.14.3 is unchanged.
- Tests: `install/diagnostics.py` runs end to end against the fake Suite API: it sends no change, writes no
  credential to its report, reads every page of open alerts and names the problems it finds.
  `install/cluster_ca.py` runs against a fake ssh, docker and Suite API.

## 1.14.2 (2026-11-30, not published)

Pack version 1.14.2. The adapter code, the object model and the alert, symptom and recommendation definitions are
those of 1.14.1, so an upgrade keeps every object and its history. The adapter image changes in one place.

- Adapter image: `/var/log` belongs to the adapter user with mode 755, where the image of the SDK makes it writable
  by everyone (mode 777). The SDK writes its logs there as that user; when it cannot, it logs to standard error.
- Signatures: releases are signed keyless only. `cosign.pub` is removed from the root of `main`; it stays in the
  repository at the tag `v1.14.1` and on the release pages up to it, for the releases it signed. The install guides
  fetch it from that tag.
- Tests: `cleanup_content.py`, `federation_groups.py` and `notification_rules.py`, the install scripts that change
  VCF Operations, run end to end against a fake Suite API (`tests/test_install_scripts.py`): what each one sends,
  in which order, and what it refuses.
- Repository: `CONTRIBUTING.md`, an issue template that asks for the versions and the output of
  `install/diagnostics.py`, a pull-request template, and `CODEOWNERS`.
- The install guides (EN, FR) name release 1.14.2.

## 1.14.1 (2026-11-29)

Pack version 1.14.1: 1.14.0 with the hardening of an independent review, and the lab recording as the test data of
the new NSX calls. Object keys, metric names and the alert, symptom and recommendation definitions are those of
1.14.0, so an upgrade from 1.13.x or 1.14.0 keeps every object and its history. Install this release, not 1.14.0.

- Install:
  - `install/verify_pak.sh` refuses a pack it cannot check. A pack without its `.sigstore.json` that names a
    registry other than the release one (a rewritten pack, a build of your own, or a pack someone repointed) was
    installed with a notice; it now stops the install unless `FEDMP_PAK_SHA256` gives its checksum, or
    `FEDMP_VERIFY=0` is set on purpose. **This changes the install of a build of your own and of a rewritten
    pack**: set `FEDMP_PAK_SHA256` (INSTALL.md, INSTALL-ENTERPRISE.md step 9).
  - `verify_pak.sh` no longer needs `unzip`, and runs the cosign image by digest when `cosign` is not installed.
  - The script has tests of its own (`tests/test_verify_pak.py`, with a fake cosign); before, it was only stubbed.
- Adapter:
  - A time limit per cycle: from 270 s after its start no further NSX call is sent, and a call in progress waits
    no longer than the time left. A manager that answers slowly can no longer hold a cycle past the collection
    interval. The cycle is then partial: "Managers that used their call budget" counts the managers not read to
    the end, the property "NSX API calls without an answer" names them, and the alert "NSX Federation collection is
    partial" opens. `FEDMP_CYCLE_DEADLINE_S` in the container changes the limit; `0` turns it off.
  - A list longer than 50,000 items is reported as a call without an answer (`list cut at 50000 items`) instead
    of being cut silently.
  - The objects of the pack are read from VCF Operations page by page (1,000 per page). One call of 5,000 objects
    per kind was made before, so the deletion of stale objects and the start from an empty cache saw only the
    first 5,000 of a kind.
  - The cache is saved, and the NSX sessions closed, also when a cycle ends on an unexpected error.
  - The counter of consecutive transport failures is read and reset under the client lock.
  - One INFO line per cycle in the adapter log: mode, duration, and per manager the calls, errors and gaps.
- Build and CI:
  - The SBOM of a release is read from the built image (Trivy, CycloneDX): it lists the OS packages of the base as
    well as the Python packages. It was written from `pack/image-requirements.txt`, Python packages only.
  - The build stops on a HIGH or CRITICAL vulnerability with a fix (CRITICAL only before). The image of 1.14.1 has
    neither.
  - New workflow `scan-released`: every Monday, the adapter image of the latest release is scanned again.
  - New workflow `codeql`: static analysis of the Python code and of the workflows.
  - The `registry` service image of the pull-request build is pinned by digest.
- Docs: `SUPPORT.md` (what unsigned means and what replaces the signature, which releases get fixes, what was
  tested with which versions); SECURITY.md says how reports are handled; the lab address is removed from the
  enterprise guide; OPERATIONS.md describes the time limit, the cut list and the log line.
- Tests: the test data of the new NSX calls is the lab recording `tests/fixtures/policy_rtep_recorded.json` (NSX
  9.1.1, recorded with `tools/record_fixture.py` and anonymised). It replaces the data built from the examples of
  the NSX 9.1.0 API reference.
- The install guides (EN, FR) name release 1.14.1.
- `v1.14.1` is the last release with key signatures (`cosign.pub`) next to the keyless ones.

## 1.14.0 (2026-11-28, withdrawn)

**Withdrawn.** Published on 2026-11-29 for about an hour (adapter image
`sha256:becdb7b92160a52df88e7f64cce38ff15847b56e78937224d09468328081947a`), then withdrawn: its GitHub release was
removed, and its changes ship in 1.14.1 with the hardening. Its images stay on ghcr.io and Docker Hub under the tag
`1.14.0`, so that a copy taken that day can still be identified; install 1.14.1 instead.

Pack version 1.14.0, and from this release the release number and the pack version are the same again. The NSX calls
move to the public API reference, with the calls of 1.13 as fallbacks; the install no longer drives a browser; the
pack carries an icon and a licence text and states the VCF Operations version it needs. Object keys and metric names
are unchanged, so an upgrade keeps every object and its history. The adapter image base (Wolfi) is that of 1.13.7.

Tested in the lab (NSX 9.1.1, VCF Operations 9.1.2), in two builds: the NSX call and install changes as the beta
`1.14.0-beta.1` (install over v1.13.7, the same 77 objects, four faults that each opened and cancelled their alert,
and a rollback to v1.13.7,
[docs/BETA-LAB.md](docs/BETA-LAB.md#findings-of-the-lab-run-2026-11-28-nsx-911-vcf-operations-912)), and the icon,
licence and minimum version on a lab build of their own (upgrade from pack 1.13.0, licence text shown at install,
same alert, symptom and recommendation definitions, account collecting with every object reporting metrics).

- Pack:
  - `pack/manifest.txt`: `vcops_minimum_version` is `9.1.1`, the version the pack is written for (it was `8.10.0`,
    the default of the SDK template).
  - `pack/eula.txt`: the install wizard shows that the pack is a community project, not signed or supported by
    Broadcom, followed by the MIT licence. Before, it showed "There is no EULA associated with this Management
    Pack".
  - `pack/icon.png`: the federation icon at 256 px, written by `tools/gen_icons.py`, is the icon of the pack.
  - The pack file is `NSXFederation_1.14.0.pak`.
- NSX calls:
  - Replication of each location: from the flow details of the Global Manager
    (`/global-manager/api/v1/observability/flow-details`, public API) and the connection state of
    `/api/v1/sites/status`. `/api/v1/federation/replication/gm/sites/{id}/status`, which is not in the public API
    reference, is read only for a location the flow details do not cover. On the new path
    "Seen by the Global Manager (min ago)" (`gm_last_seen_minutes`) is the time since the Global Manager last
    measured the location (the newest `latency_measured_ts` of its flows). New property "Replication data
    source".
  - Inter-site (RTEP) data of each edge cluster and edge node: from the Policy API (`.../edge-clusters/{id}/
    remote-tep-connectivity/status`, `.../edge-nodes/{id}/remote-tep-connectivity/bgp/summary` and
    `.../tunnels/statistics`), with the Manager calls (`/api/v1/edge-clusters/{id}/inter-site/status`,
    `/api/v1/transport-nodes/{id}/inter-site/bgp/summary` and `.../inter-site/statistics`) as the fallback. A 404
    from the Policy API sends that Local Manager to the Manager API for 30 minutes; any other failure falls back in
    the same cycle, and is not a data gap when the fallback answers. New property "API of the inter-site (RTEP)
    data" on the location.
  - The flow details are read in both spellings of their lists (`flow_info`/`queue_infos` of the schema and
    `monitoring_info`/`queue_info` of the example of the NSX 9.1 API reference).
- Install: the headless Chrome and the calls internal to the UI are gone (`chrome.sh`, `upi.sh`, `uitoken.mjs`,
  `uisess.mjs`, `adminupi.mjs`, `opsui.py`). The administrator uploads the pack in the UI: the CaSA upload API
  refuses a pack without a Broadcom signature even with "Allow unsigned PAK installation" on (lab, VCF Operations
  9.1.2). `install_unsigned.sh` and `install_pak.py` do every step around the upload, with the local admin account,
  the certificate checked and no browser: they switch the setting on through the CaSA API
  (`/casa/upgrade/cluster/pak/allow_unsigned_pak`) and read it back, wait until VCF Operations reports the version of
  the pack, switch the setting off again however the script ends (retrying while VCF Operations answers HTTP 412 at
  the end of an install), and stop and start the NSX Federation accounts, which VCF Operations leaves FAILED
  after an install.
- Tests: the Policy RTEP path, its fallback and the flow-details path; the install steps around the UI upload. The
  test data of the new calls was built from the examples of the NSX 9.1.0 API reference
  (`tests/fixtures/policy_rtep_temporary.json`).
  One test changed: `test_flow_latency_is_kept_when_the_replication_status_call_fails` now expects the flows of a
  location covered by the flow details to come from them.
- Release workflow: `latest` on Docker Hub moves to a stable release that is the highest one, with the same
  digests, once both copies are signed and verified.
- Lab tools: `tools/compare_runs.py` (two `localrun.py` outputs, every value that differs) and
  `tools/record_fixture.py` (records the new calls from a live NSX, anonymised like `tests/fixtures/federation.json`).

Also in this release, from the review merged in pull request 26 (no change to the adapter or the pack content):

- `install/verify_pak.sh`: a pack without its `.sigstore.json` that names the release image
  (`sorinplaton/nsxfederation` on ghcr.io or Docker Hub) must have a verified image signature; before, it was
  installed with a notice, so removing the bundle skipped the check. `FEDMP_RELEASE=<release>` accepts only the
  signatures of that release. The cosign errors go to a private temporary file instead of a fixed path in `/tmp`.
- Tests: `tests/test_alerts_fire.py` and `tests/alert_engine.py` inject one fault at a time and check that each
  alert definition fires on its object; 85 of the 87 fire, the other two use dynamic thresholds only. The test
  certificates carry CA extensions, so the suite also passes on Python 3.13.
- CI runs `ruff` (errors only). Removed an unused variable in the realization loop of `adapter.py`, a repeated
  dictionary key in `tools/gen_dashboards.py` and an unused import; the generated content is unchanged.
- Docs: the federation alarm types not in the public NSX event catalog, the NSX call outside the public API
  reference, what a call that keeps failing does, CA extensions for trust `ca`, the OpenSSL version of the 1.13.7
  image, the signature options of `verify_pak.sh` (EN and FR).
- Release 1.13.6, the last one on the Debian 12 base, was installed through Artifactory and collected in the lab.

## 1.13.7 (2026-11-27)

The adapter image moves to a Wolfi base; the adapter code and the pack content are unchanged.

- `pack/Dockerfile` builds in two stages: the SDK's `base-adapter` image (Debian 12) as before, then the same
  Python files on a Wolfi base pinned by digest, with Python 3.11. `pip` is removed from the image. The Trivy scan
  goes from 102 HIGH or CRITICAL findings without a fixed version (report of release 1.13.5) to none, and the
  image from 405 MB to about 220 MB. The image now has OpenSSL 4. A lab build of this Dockerfile was tested with
  VCF Operations 9.1.2.0: same adapter definition, same objects in a collection cycle, account collecting.
- `tools/image_lock.sh` reads the package list from the package metadata, since the image has no `pip`.
- `docs/INSTALL-ENTERPRISE.md`: the path ran end to end with `v1.13.5` (anonymous read, pull by the cloud proxy,
  install from Artifactory), and the rollback was tested. New section "Without anonymous read": an administrator
  pulls the image once with a login on each cloud proxy, and the account starts from that copy.
- `NSXFederation_1.13.0.pak` of this release names the new adapter image: same pack content as 1.13.6, different
  file.

## 1.13.6 (2026-11-26)

This release revises the enterprise install guide after a review; the pack is unchanged.

- `install/verify_pak.sh` checks `FEDMP_PAK_SHA256`, the checksum the organisation recorded for a rewritten pack,
  before anything else and whatever `FEDMP_VERIFY` says. A mismatch stops the install. The check needs no network.
- `docs/INSTALL-ENTERPRISE.md`: request lists per team, a justification of "Allow unsigned PAK installation" for
  a change board, Docker as an alternative to installing skopeo and cosign (tested: digests kept with the
  containerd image store), rollback, uninstall, and air-gapped sites (transfer with `skopeo copy dir:`, tested;
  `oci-archive:` changes the digest of the pack image). The guide now states that the path has not run end to
  end.
- The release notes say why the release number and the pack version differ, when they do.
- README: the enterprise path, keyless signing, a Support section (no SLA, GitHub issues), manual install
  recommended for production, untested versions named as such. SECURITY.md: findings counted from the 1.13.5
  Trivy report.
- Dependabot no longer proposes major updates of `sigstore/cosign-installer`: the release job uses it and only runs
  on a tag. Scorecard action 2.6.0 and CodeQL upload-sarif 4.39.4.
- 1.13.5 rebuilt the adapter image, so its `NSXFederation_1.13.0.pak` names another adapter digest than the pack
  of 1.13.3: same pack content, different file.

## 1.13.5 (2026-11-26)

This release hardens the supply chain of the release path; the pack itself is unchanged. `v1.13.4` was tagged
but never published: its release job stopped at the verification step, because the Trivy cache mount had created
`~/.cache` as root and `gh attestation verify` could not start. Its images on `ghcr.io` belong to no release; use
`v1.13.5`.

- Only a repository admin can push a `v*` tag, and `main` changes only through a pull request with green checks
  (rulesets). The release job runs in the environment `release`: it waits for the maintainer's approval and alone
  holds the Docker Hub token. Pull-request builds run in a separate job with a read-only token.
- Every GitHub Action is pinned by commit SHA, and the tooling image's base by digest. Every Python package of
  the build, the CI tools and the test tools is locked with hashes. The adapter image installs its five added
  packages with `--no-deps --require-hashes` (`tools/hash_requirements.py`), and a test checks them against the
  image lock. Dependabot proposes updates monthly.
- Each release adds a SLSA build provenance attestation for the pack and both images, and a signed CycloneDX SBOM
  attestation on the adapter image (on `ghcr.io` and Docker Hub). The build scans the adapter image with Trivy,
  stops on a CRITICAL vulnerability with a fix, and attaches the report to the release.
- `install/install_unsigned.sh` checks the signatures first (`install/verify_pak.sh`): a released pack with its
  `.sigstore.json` must verify, or nothing is installed.
- Key signatures (`cosign.pub`) continue up to and including `v1.14.0`; later releases are keyless only.
- OpenSSF Scorecard runs weekly.

## 1.13.3 (2026-11-26)

The pack is unchanged and still reports 1.13.0; this release adds the release workflow, Docker Hub and the
enterprise install guide.

- Releases are built and published by a workflow (`.github/workflows/release.yml`) from a Git tag, which is the
  single source of truth: pack and adapter image built from the tag, pushed to `ghcr.io` and copied byte for
  byte to Docker Hub (`docker.io/sorinplaton/nsxfederation`), signed keyless with Sigstore, verified, and left as a
  draft release for the maintainer. The signature names the workflow and the tag; `docs/INSTALL.md` gives the
  keyless check. Releases up to `v1.13.2` keep their key signatures, and the next ones carry both for a while.
- New pack image `nsxfederation-pak`: the `.pak` and its checksum in a `FROM scratch` image, on `ghcr.io` and
  Docker Hub, for sites that receive files through a container registry. The Docker Hub description comes from
  `pak-image/DOCKERHUB.md`.
- New `docs/INSTALL-ENTERPRISE.md` (and the French copy): install through JFrog Artifactory with a Docker Hub
  remote repository: pull, verify by signer identity, scan, promote by digest to a repository of approved
  images, point the pack at it, cloud proxy pull without a login. Tested against JFrog Container Registry.
- The mirror variant copies with `skopeo copy --all`: without it, an image published as a list comes out with
  another digest than the one signed.
- The SBOM of the adapter image is attached to each release. The tooling image pins the SDK to 1.3.1.
- `docs/RELEASE.md` describes the workflow; the manual steps stay as the fallback.

- Option A of the install guide explains why the cloud proxy reaches the internet: it downloads the adapter
  image from `ghcr.io` when the account starts, and only that. The mirror variant avoids it.

## 1.13.2 (2026-11-26)

Install guide and install scripts only: the pack is unchanged and still reports version 1.13.0. The released
pack of `v1.13.1` stays the one to download.

- The adapter image is public on `ghcr.io/sorinplaton/nsxfederation`, and release `v1.13.1` carries a ready-to-install
  `NSXFederation_1.13.0.pak` that pulls it. The install guide offers this as Option A (download the released pack),
  next to Option B (build your own, the previous steps). The network diagram shows both.
- The released pack and image are signed with cosign; `cosign.pub` is at the root of the repository. Option A
  gives the commands to install cosign and verify both signatures.
- Option A lists `pkg-containers.githubusercontent.com` next to `ghcr.io`: the image layers come from there.
- New variant of Option A: copy the released image by digest into an internal registry with `skopeo`, then point
  the pack at it with `tools/repack.py`. No build needed.
- New `docs/RELEASE.md` for the maintainer: build from the tag, push to `ghcr.io`, sign the image and the pack
  with cosign, verify as a user would, publish the GitHub release, and recover from a lost or exposed key.

- `docs/INSTALL.md` (and the French copy) follows the order of the blog post: registry, build, then the
  certificate on the cloud proxy. Steps 3 and 4 swapped places.
- The `docker` commands carry `sudo`, and the address of the build host is read from one variable, `IP`.
- The build pushes the image to `localhost:5000`, so the build host needs no certificate folder. The registry
  certificate also names `127.0.0.1` and `localhost`.
- The Build section of `README.md` uses the same commands.
- New variant in the install guide for an environment that already has a Harbor registry. It replaces steps
  2 to 4 and was not tested in the lab.
- The install guide reads every address, name and password from one settings file, `~/fedmp.env`, made from
  the new `install/fedmp.env.example`. The commands carry no address and no password.
- The install guide opens with the four install paths and what each is for: Option A, Option A with the mirror
  variant, Option B, and the Harbor variant of Option B.
- Two more network drawings: the flows of Option A and of the mirror variant. The port table lists them.
- A flow check of the guide fixed the places where a reader was stopped: the test of step 5 lost its NSX
  settings under `sudo`, the scripted install had no folder and a pack path that only fitted Option B, the
  mirror variant used the settings file, the Harbor values and the digest before they existed, and a site
  without internet access on the cloud proxy was sent to Option B only.
- Each step now says what it is for, what the command does and what a good result looks like.
- `install/federation_groups.py`, `notification_rules.py`, `cleanup_content.py` and `diagnostics.py` honour
  `OPS_INSECURE=1`, like `install_unsigned.sh`. The guide has a section for the tools some steps need: `govc`,
  Node.js 22 and Google Chrome.

## 1.13.1 (2026-11-26)

Install guide and install scripts only: the pack is unchanged and still reports version 1.13.0.

- `docs/INSTALL.md` (and the French copy) gives the commands to install Docker Engine, `git` and Python 3 with
  `requests` on Ubuntu/Debian and RHEL-family build hosts, and a diagram with the ports the build host and the
  cloud proxy must reach.
- The "NSX Federation - Non-production" policy, `install/import_policy.py` and `tools/gen_policy.py` are removed.
  `install/federation_groups.py --policy` assigns any existing policy.

## 1.13.0 (2026-11-22)

- Every object carries the property `federation_id`. `install/federation_groups.py` creates one custom group per
  federation from it, and can assign a policy to the group.
- `install/notification_rules.py` sends the alerts of the pack to an email, webhook, ServiceNow, Slack, SNMP or
  log file outbound instance, optionally for one group only.
- `install/diagnostics.py` collects the state of the accounts, collectors and collection into one JSON file for
  a support request, and lists the problems it finds.
- The adapter image replaces the `cryptography` pinned by the SDK (44.0.0, known vulnerabilities) with 50.0.2,
  and upgrades `setuptools`. CI audits the image's Python packages every week and produces an SBOM.
- `SECURITY.md`, this changelog, Dependabot for the GitHub Actions, troubleshooting in
  `docs/OPERATIONS.md`.

## 1.12.0 (2026-11-22)

Password expiry of the collection account, firewall rule review (unused, shadowed, any-allow), availability and
the Availability report, the "NSX Federation - Non-production" policy, scale test.

## 1.11.0 (2026-11-21)

Clock difference between managers, NSX configuration limits, global objects overridden at a location.

## 1.10.0 (2026-11-21)

Edge capacity, Tier-0 service routers and failover, change timeline.

## 1.9.0 (2026-11-21)

CA-chain trust, objects keyed by NSX ID, cleanup of orphan definitions on upgrade.

## 1.8.0 (2026-11-21)

Switchover readiness, location health, Location Matrix and Switchover Readiness dashboards.

## 1.7.x (2026-11-19 to 2026-11-20)

No double alarm alerts with the built-in NSX integration, versions and upgrades, replication flows, tiered
realization, icons, optional stale-object deletion; latency, packet loss and BGP flaps; all 15 federation alarm
types; many fixes from reviews.

## 1.6.0 and earlier (2026-11-19)

Certificate-bound sessions, quiet alerts during a location outage, test suite with a mock NSX, failed calls
reported as unknown data, self-monitoring alerts, first release.
