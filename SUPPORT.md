# Support

This is a community project, not a Broadcom product. Broadcom does not sign the pack, and Broadcom support does not
cover it. There is no SLA: one maintainer answers issues and releases fixes when time allows.

## What "unsigned" means, and what replaces the signature

VCF Operations accepts a pack without a prompt only when Broadcom signed it. This pack cannot be signed by Broadcom,
so it is installed with "Allow unsigned PAK installation" on for the length of the upload, and "Ignore the PAK file
signature checking" ticked in the UI. In place of that signature:

- every release is built by the release workflow from a `v*` tag and signed keyless with Sigstore (the pack, the
  adapter image and the pack image), with a build provenance attestation and an SBOM
  ([SECURITY.md](SECURITY.md#supply-chain));
- `install/verify_pak.sh` checks the checksum of the pack before anything is changed in VCF Operations; checking
  the signatures as well is optional (`FEDMP_VERIFY=1`, needs cosign or Docker), see
  [docs/INSTALL.md](docs/INSTALL.md#optional-check-the-signatures);
- `install/install_unsigned.sh` switches the setting on just before the upload and off again however it ends;
- an organisation that takes no outside binary can build the pack and its image from the source
  (Option B of [docs/INSTALL.md](docs/INSTALL.md)), or promote the release through its own registry
  ([docs/INSTALL-ENTERPRISE.md](docs/INSTALL-ENTERPRISE.md), which also holds the justification for a change
  board).

Whether running an unsigned pack, or the changes the install makes on the cloud proxy, affect the support Broadcom
gives for VCF Operations itself is a question for your Broadcom support contact. This project cannot answer it.

## Which releases get fixes

| Release line | Fixes |
| --- | --- |
| The latest release (`1.14.x`) | Bug fixes and security fixes |
| Older releases | None. Upgrade to the latest release; object keys and metric names are kept across upgrades unless the [CHANGELOG](CHANGELOG.md) says otherwise |

A fix is a new release, with a new version number. From 1.14.1 on, a published release is immutable (GitHub
immutable releases): its tag and its files cannot be changed. 1.14.0 was published for about an hour on 2026-11-29
and withdrawn before that setting applied; its changes ship in 1.14.1 ([CHANGELOG](CHANGELOG.md)). The adapter
image of a release is never rebuilt, so a vulnerability found later in its base image is fixed by the next release.
Each release carries the Trivy report of its image.

## What was tested with what

"Tested" means installed and collected in the maintainer's lab. Anything else may work, but nobody has checked it.

| Component | Tested | Not tested |
| --- | --- | --- |
| NSX | 9.1.1, two Global Managers (active and standby), two locations | Any other version; more than two locations |
| VCF Operations | 9.1.1.0 and 9.1.2.0, one node, one cloud proxy. On 9.1.2.0 with the 1.14.3 build: a collector group of two cloud proxies and one failover (the member that ran the account was shut down; the other one collected 649 seconds later, from the image it already held, and the account moved back when the first member returned) | Any other version; a multi-node cluster; a collector group of more than two members; FIPS mode; an HTTP proxy between the cloud proxy and NSX |
| Size | The lab (about 100 objects). 1,310 stretched objects against a simulated NSX in the test suite | A large federation against real managers |
| Install | Install, upgrade and rollback between 1.13.7 and the 1.14.0 beta build. Install of the 1.14.2 build, then of the 1.14.3 build over it, through an internal Artifactory: pack rewritten with `repack.py`, CA of the registry on each cloud proxy, upload in the UI ([docs/INSTALL-ENTERPRISE.md](docs/INSTALL-ENTERPRISE.md)) | Uninstall; release 1.14.4 as published (a new build of the 1.14.3 content; the release workflow checked its pack image, the lab did not install it); the pull from `ghcr.io` by the cloud proxy (Option A); the limits added in 1.14.1 (time limit of a cycle, lists cut short, paged inventory) against real managers: they ran in the test suite only |
| Collection without an active Global Manager | With the 1.14.3 build: both Global Managers powered off, then only the standby one up. The adapter collected in degraded mode (location list from VCF Operations) from the standby Global Manager and the one Local Manager that answered, with the account in "Collecting". The alerts of that state were open on the federation object ("NSX Federation has no active Global Manager", "Global Manager is not reachable by the collector", "NSX Federation collection runs without a Global Manager", "NSX Federation collection has data gaps") and stayed open through the install of the 1.14.3 build and the failover | A complete collection of the 1.14.3 build with the active Global Manager up |
| Alerts | Four faults made in the lab; 85 of the 87 alert definitions fire in the offline test suite | The other alert definitions against a real fault |

The pack states `vcops_minimum_version` 9.1.1. [README.md](README.md#tested-with) and
[docs/BETA-LAB.md](docs/BETA-LAB.md) give the details of the lab runs.

## Asking for help

- A bug or a question: a [GitHub issue](https://github.com/sorinplaton/vcf-ops-nsx-federation-mp/issues), with the
  versions of the pack, NSX and VCF Operations, and the output of `install/diagnostics.py` (it only reads, and
  prints no credential; remove host names if you need to).
- A vulnerability: privately, as [SECURITY.md](SECURITY.md) describes.
- A result from an environment in the "Not tested" column, working or not, is welcome as an issue, and goes into
  the table above.
