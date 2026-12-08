# Offline bundle (prototype)

Status: spike on branch `claude/offline-bundle-spike`, not for merge. Nothing here has run on a cloud proxy or
against a real registry. Do not give it to a customer before the lab checks at the end of this page pass.

## What it is

Some sites want one file and nothing to run beside it: no registry, no Artifactory. The pack installed in VCF
Operations does not hold the adapter. `adapter.zip` inside it has a `.conf` with `REGISTRY`, `REPOSITORY` and
`DIGEST`, and the cloud proxy pulls `REGISTRY/REPOSITORY@DIGEST` without a login when the account starts. If an
image with that RepoDigest is already in the image store of the cloud proxy, the adapter starts from it even when
the registry refuses the pull (seen in the lab).

`docker load` of a saved image does not help: on the classic overlay2 store it loses the RepoDigests, so the pull by
digest still goes to the registry and fails. The bundle therefore carries a registry instead of an image:

- **Build side** (connected Linux machine with Docker, skopeo, curl, python3, GNU tar):
  `tools/make_offline_bundle.sh` starts a throwaway `registry:2` container with a folder of the bundle as its storage,
  copies the released adapter image into it by digest with `skopeo copy --all --preserve-digests`, stops it, and
  packs that folder (blobs byte for byte, so the digest does not change), the registry image (`docker save`, pinned
  by digest), the pack rewritten to `REGISTRY=127.0.0.1:5000` and `REPOSITORY=/nsxfederation` (the `DIGEST` line is
  unchanged), the cloud proxy script and a `SHA256SUMS` into one tar file.
- **Cloud proxy side** (root, on every member of the collector group): `install/offline_load.sh` checks the
  checksums, loads the registry image, runs it on `127.0.0.1:5000` only with the storage mounted read-only, pulls
  `127.0.0.1:5000/nsxfederation@<digest>` (Docker trusts `127.0.0.0/8` over plain HTTP by default, so no TLS and no
  certificate), checks that `docker image inspect` shows that RepoDigest, then removes the registry container and
  its image. The adapter image stays in the store. Nothing keeps running.

VCF Operations then gets the rewritten pack. When the account starts, the cloud proxy finds the image by its
RepoDigest and does not need the registry.

## Commands

Connected machine:

```bash
tools/make_offline_bundle.sh 1.14.3                  # pack from the GitHub release v1.14.3
tools/make_offline_bundle.sh 1.14.3 --pak-image      # pack from ghcr.io/sorinplaton/nsxfederation-pak:1.14.3
FEDMP_IMAGE_REPO=docker.io/sorinplaton/nsxfederation tools/make_offline_bundle.sh 1.14.3   # image from Docker Hub
```

It writes `nsxfederation-offline-1.14.3.tar` and `nsxfederation-offline-1.14.3.tar.sha256`. Record the SHA-256 with
the transfer. The build stops, and writes no bundle, on any mismatch: pack checksum against the release, digest
served by the build registry, a blob that does not hash to its name, a missing manifest or blob, a rewritten pack
that names another digest, or a registry image that is not `linux/amd64`.

The tar holds one folder `nsxfederation-offline-<release>/`:

| File | What |
| --- | --- |
| `registry/` | storage of the registry, with `nsxfederation@<digest>` (all platforms) |
| `registry-image.tar` | `docker save` of `registry@sha256:a3d8aaa6…` (the one `release.yml` uses), named `fedmp-offline-registry:2` |
| `NSXFederation_<v>_offline.pak` and `.sha256` | the pack to install, pointing at `127.0.0.1:5000/nsxfederation` |
| `offline_load.sh` | the cloud proxy script |
| `bundle.info` | release, digest, sources, image ID of the registry image |
| `SHA256SUMS` | every file above |

Each cloud proxy of the collector group, as root (SSH or vCenter guest operations), with the tar file and its
`.sha256` copied to a partition with room (see disk space below):

```bash
tar -xOf nsxfederation-offline-1.14.3.tar nsxfederation-offline-1.14.3/offline_load.sh > offline_load.sh
bash offline_load.sh nsxfederation-offline-1.14.3.tar          # or the unpacked folder
bash offline_load.sh --check nsxfederation-offline-1.14.3.tar  # exit 0 if the image with that RepoDigest is there
```

Options: `--keep-registry-image` keeps `fedmp-offline-registry:2` after the run; `FEDMP_BUNDLE_SHA256` gives the
recorded SHA-256 of the tar (otherwise `<tar>.sha256` next to it is used, if there); `FEDMP_WORKDIR` is where the
tar is unpacked (default: next to it). The script refuses to start if anything listens on port 5000, and stops
nothing it did not start. A second run with the image present does nothing. On any failure or Ctrl-C it removes the
registry container, the registry image it loaded and the unpacked copy, and exits 1.

Then install `NSXFederation_<v>_offline.pak` in VCF Operations as for any rewritten pack (`install_unsigned.sh` or
the UI, with the unsigned-pack switch). `verify_pak.sh` finds the `.sha256` next to it.

## What was tested

Only with fakes: `tests/test_offline_bundle.py`, 29 tests, Python 3.11. Fake `docker`, `skopeo`, `curl` and `ss` on
the PATH keep images, RepoDigests and containers in a state file; the fake skopeo writes a real registry storage
layout into the folder the build registry mounts. No network, no Docker daemon, no registry.

Covered: bundle layout; `SHA256SUMS` lists every file and verifies; blobs hash to their names; rewritten pack lines
(`REGISTRY`, `REPOSITORY` changed, `DIGEST` and the rest unchanged); the build stops on a pack checksum mismatch, a
served digest mismatch, a damaged blob, an image not found by digest, a registry image of another architecture, a
release without a pack, bad arguments; the pack-image source. Cloud proxy: order of the calls (load, run with host
network on `127.0.0.1:5000` and read-only storage, pull with an empty Docker client configuration, RepoDigest
check, container and image removed); a second run does nothing; `--check` before and after; refusal when port 5000
is busy; cleanup after a failed pull, a registry that does not answer, a failed start; a damaged bundle, a wrong tar
checksum, a tar with a link, a pack naming another digest, a container left by an earlier run.

## Not tested: to prove in a lab first

1. **The pull from `127.0.0.1:5000` on a real cloud proxy**: Docker 29.x on Photon trusting `127.0.0.0/8` without
   TLS, the registry container on the host network bound to `127.0.0.1` only, the Photon firewall, an HTTP proxy
   configured for Docker (loopback should not go through it). Also that `registry:2` serves from a read-only mount
   with upload purging turned off by environment variable.
2. **The adapter starts from the cached image when port 5000 is closed.** The lab saw the adapter start when the
   registry refused the pull. With this bundle nothing listens on `127.0.0.1:5000` at that moment, so the pull fails
   with "connection refused", a different error. Check that VCF Operations still starts the adapter, on the first
   start, after a stop/start of the account, and after an upgrade of the pack.
3. **`REGISTRY=127.0.0.1:5000` in the pack**: that VCF Operations and the cloud proxy accept an IP address with a
   port and no domain, and join it with `REPOSITORY=/nsxfederation` as expected (`repack.py` exists because
   `mp-build` misparses such values).
4. **Reboot, upgrade, redeploy of a cloud proxy.** If the image store is emptied, collection fails until
   `offline_load.sh` is run again on that cloud proxy. Find out which of these empty it, and say so in the guides.
5. **Disk space.** During the run: the tar, its unpacked copy, the registry image and the adapter image (all
   platforms of the adapter are in the bundle; only the cloud proxy's platform is pulled). Find a partition of the
   cloud proxy with room and whether `/tmp` or the root partition is too small.
6. **`docker image prune`** or any cleanup by VCF Operations or Photon that removes unused images: the adapter
   image is unused while the account is stopped.
7. **Collector groups**: run on every member, then `--check` on every member; a member added later needs the run
   too. Failover to a member without the image fails.
8. **The unsigned-pack switch**: the rewritten pack is installed like any rewritten pack, so VCF Operations still
   needs "Allow unsigned PAK installation" for the upload.
9. **The build itself against the real services**: the GitHub release API and asset download, skopeo on ghcr.io,
   the storage layout written by `registry:2`, `docker save` of the pinned registry image, the bundle size.

Also open: the `SHA256SUMS` inside the tar only finds damage; it proves nothing about origin. The tar SHA-256 must
travel by another channel, and no signature is checked on the cloud proxy.
