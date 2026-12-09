# NSX Federation management pack (.pak)

This repository holds the `.pak` file of the
[NSX Federation management pack for VCF Operations](https://github.com/sorinplaton/vcf-ops-nsx-federation-mp),
packed in a `FROM scratch` image so that it can be distributed through a container registry such as JFrog
Artifactory.

The project's release workflow publishes the image from a Git tag; nobody pushes it by hand. GitHub is the source
of truth: every version tag here matches a
[GitHub release](https://github.com/sorinplaton/vcf-ops-nsx-federation-mp/releases) of the same version, with the
same file. `latest` is the highest stable release, from 1.14.0 on; an install should name a version, or better a
digest, so that it does not change when `latest` moves.

The image cannot run. Take the file out:

```bash
docker pull <namespace>/nsxfederation-pak:<version>
docker create --name pak <namespace>/nsxfederation-pak:<version>
docker cp pak:/pak/. ./ && docker rm pak
sha256sum -c SHA256SUMS
```

From release 1.14.4 the image also carries `repack.py`, listed in `SHA256SUMS` with the pack. The pack names the
adapter image on `ghcr.io`; `python3 repack.py <pack> <registry> <repository>` points a copy of it at your own
registry and leaves the image digest as it is. An install from an internal registry then needs nothing from
GitHub.

The pack needs its adapter image, `<namespace>/nsxfederation` (here and on `ghcr.io/sorinplaton/nsxfederation`,
same digest). Both images are signed keyless with Sigstore by the release workflow. The install steps are in
[INSTALL-ENTERPRISE.md](https://github.com/sorinplaton/vcf-ops-nsx-federation-mp/blob/main/docs/INSTALL-ENTERPRISE.md).
They need only the checksum above; checking the signatures with cosign is optional
([Optional: check the signatures](https://github.com/sorinplaton/vcf-ops-nsx-federation-mp/blob/main/docs/INSTALL-ENTERPRISE.md#optional-check-the-signatures)).
Once the images are in your own registry, the short version is
[INSTALL-QUICK.md](https://github.com/sorinplaton/vcf-ops-nsx-federation-mp/blob/main/docs/INSTALL-QUICK.md).
