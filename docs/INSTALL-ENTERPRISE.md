# Enterprise install: Docker Hub and Artifactory

This guide installs the NSX Federation pack in an organisation where everything that runs must come through its own
JFrog Artifactory, and where Artifactory gets public images from Docker Hub. The pack and its adapter image are
published on Docker Hub by the project's release workflow. The organisation pulls them through Artifactory, scans
them, copies them by digest into a repository of approved images, records the checksum of the pack, and installs
from there. Only Artifactory needs to reach Docker Hub, and no step needs GitHub: the script that rewrites the pack
comes out of the pack image with it. Only the optional install scripts of steps 8 and 9 come from the repository on
GitHub. No signature tool is needed; a site that wants to check the signatures of the
release as well follows [Optional: check the signatures](#optional-check-the-signatures). Once the images are
approved, the person who installs can follow the short version, [INSTALL-QUICK.md](INSTALL-QUICK.md), or the page
that fills the names of the site into every command, [INSTALL-RUNBOOK.html](INSTALL-RUNBOOK.html) (one HTML file to
open in a browser from a clone or a download).

Steps 2 to 7 were tested on 2026-11-26 with releases `v1.13.3`, `v1.13.5` and `v1.13.6`, against JFrog Container
Registry 7.161.26 (the free edition of Artifactory) behind HTTPS with an internal CA. The path then ran end to end
on 2026-11-27 with release `v1.13.5`: anonymous read on `vcfops-approved`, the pull by the cloud proxy, the install
from Artifactory, the account, and a rollback to `v1.13.3`. Release `v1.13.7` ran the same path the same day,
without the rollback. On 2026-11-28, 1.14.0 was installed over `v1.13.7` and rolled back to it, from the lab
registry. Uninstall and JFrog Xray are still to be tested. [What was tested](#what-was-tested)
lists each step.

For the other install paths (download from GitHub, a build of your own, Harbor), see
[INSTALL.md](INSTALL.md). Version française : [INSTALL-ENTERPRISE.fr.md](INSTALL-ENTERPRISE.fr.md).

## How a release reaches the organisation

GitHub is the single source of truth. Nobody pushes to Docker Hub by hand: a Git tag starts the release
workflow, which builds the pack and the adapter image from that tag and publishes both. It also signs them;
checking those signatures is optional ([Optional: check the signatures](#optional-check-the-signatures)).

![How a release reaches the organisation](img/enterprise-path.svg)

Three things are published for each release:

| Item | Where | What it is |
| --- | --- | --- |
| Pack image | `docker.io/sorinplaton/nsxfederation-pak:<release>` | The `.pak` file, `repack.py` (the script of step 7, from release 1.14.4) and a `SHA256SUMS` file, in an image built `FROM scratch`: no operating system, no shell. It cannot run; it only carries the files |
| Adapter image | `docker.io/sorinplaton/nsxfederation@sha256:<digest>` | The collector that the cloud proxy runs. The pack names it by digest |
| GitHub release | `github.com/sorinplaton/vcf-ops-nsx-federation-mp/releases` | The same `.pak`, its checksum, its signature bundle and an SBOM of the adapter image. Not needed on this path |

The two images are the same bytes as on `ghcr.io/sorinplaton/`, with the same digests.

The release number and the pack version are two different numbers. The release (the Git tag, `1.14.4`) changes with
every publication; the pack version (in `pack/manifest.txt` and in the file name, `NSXFederation_1.14.3.pak`)
changes only when the content of the pack changes: object model, alerts, dashboards, adapter code. Release 1.14.4
has pack version 1.14.3: it adds `repack.py` to the pack image and does not change the content of the pack.
Releases `1.13.1` to `1.13.7` changed the build, the signing and the documentation, so they
all ship a pack that reports 1.13.0. The file is not the same in each of them: `1.13.5` rebuilt the adapter image
with hashed dependencies, so its pack names a different adapter digest from the pack of `1.13.3`. Identify a pack by
its SHA-256 and the adapter digest it names, as in the release notes, not by its file name.

Two images are needed because the `.pak` holds the content of the pack (object model, alerts, dashboards) and the
address of the adapter image, not the adapter itself. Inside the pack, `adapter.zip` holds `NSXFederation.conf`:

```
REGISTRY=ghcr.io
REPOSITORY=/sorinplaton/nsxfederation
DIGEST=sha256:...
```

When the account starts, the cloud proxy runs a `docker pull` of `REGISTRY` + `REPOSITORY` + `@DIGEST`. Step 7
rewrites the first two lines so that the pull goes to Artifactory instead. The digest does not change, so the cloud
proxy still runs exactly the image that was promoted and scanned.

Every step below copies and checks images by digest. A tag such as `1.13.3` is a label that can be moved to
another image; a digest is the SHA-256 of the image itself and cannot.

## Who does what

| Role | Machine | Steps |
| --- | --- | --- |
| Artifactory administrator | Artifactory UI | 1, once |
| Platform or security engineer | Promotion host: a Linux machine that reaches Artifactory, with `python3`, `unzip` and either `skopeo` or Docker ([step 2](#2-prepare-the-promotion-host)) | 2 to 7, at each release |
| VMware administrator | Promotion host or any machine with a browser that reaches VCF Operations | 8 and 9 |

One person can hold all three roles. The split helps where approvals are required: an image becomes usable in
production at step 6, when it is copied into `vcfops-approved`.

## Requests to send before the first install

Each team gets its own list. Copy the lists into the tickets as they are; the values in angle brackets are the
ones the organisation chooses.

**Artifactory administrators**

- A Docker remote repository of Docker Hub (`https://registry-1.docker.io/`, token authentication on), or the key
  of the existing one. A Docker Hub account on it if the site pulls many images from Docker Hub.
- A local Docker repository `vcfops-approved`, Docker API V2.
- Anonymous access on, and one permission: user `anonymous`, Read, on `vcfops-approved` only.
- A service account `<svc-vcfops-promote>` with Read on the remote repository and Read, Annotate and Deploy on
  `vcfops-approved`, and an identity token for it.
- Optional: a generic local repository for the rewritten packs, for example `vcfops-generic-local`, with Deploy
  for the same account and Read for the VMware administrators.
- The Docker access method of the instance (Repository Path or Subdomain) and the certificate of the CA that issued
  its HTTPS certificate, if that CA is internal.

**Network and firewall**

- The rows of [Network access](#network-access) below. On an air-gapped site, see [Air-gapped sites](#air-gapped-sites)
  instead.

**Platform or security engineering**

- A promotion host (Linux) and the tools of step 2, or permission to run them as containers.
- The scan policy for the two images (for example Xray on `vcfops-approved`) and who signs off on the result.
- A place to record, for each release, the two image digests (step 3) and the SHA-256 of the rewritten pack
  (step 7).

**VMware administrators**

- The admin password of VCF Operations, for the install and the unsigned-pack switch.
- Root on each cloud proxy that will run the account, for step 8: an SSH window, or vCenter guest operations.
- A read-only NSX account on every Global Manager and Local Manager; the built-in `audit` account works.

**Change advisory board**

- Approval to turn on "Allow unsigned PAK installation" for the length of the install. The justification is in
  the next section.

## The unsigned-pack switch: justification for the change board

VCF Operations installs a pack without this switch only when Broadcom signed it (KB 415279). For any other pack, an
administrator turns on "Allow unsigned PAK installation" in the admin console, installs, and turns it off.

The scripts switch it through CaSA. CaSA (Cluster and Slice Administration) is the administration API of the VCF
Operations nodes, at `https://<VCF Operations>/casa`. The admin console (`https://<VCF Operations>/admin`) runs on
it: cluster state, upgrades, pack installs, and settings such as "Allow unsigned PAK installation". It takes the
local `admin` account with basic authentication, and each appliance documents it at
`https://<VCF Operations>/casa/api-guide.html`. The suite API (`/suite-api`) is the other API of VCF Operations, the
one for objects, adapters and alerts.

- **Why there is no Broadcom signature.** This is a community pack under the MIT licence, published on GitHub. It
  is not a Broadcom product, so Broadcom does not sign it, and no third party can obtain that signature.
- **How long the switch stays on.** For the length of the upload and install only. `install/install_unsigned.sh`
  turns it on through the CaSA API of VCF Operations immediately before the upload, and off again however the
  install ends (success, failure, Ctrl-C), reading it back each time; it exits with a code other than 0 if the switch
  could still be on. The upload is done by the administrator in the UI: the CaSA upload API refuses an unsigned pack
  even with the switch on (VCF Operations 9.1.2). The switch applies to the whole instance, so the
  administrator checks at the end that the admin console shows it off.
- **What replaces the Broadcom signature.** Three controls, all held by the organisation:
  1. Step 6: both images are copied by digest into `vcfops-approved`, and only the promotion account can write
     there. The pack names the adapter image by digest, so the cloud proxy can only run the image that was promoted
     and scanned.
  2. Step 7: the organisation records the SHA-256 of the rewritten `_site` pack. Step 9 gives it to the install
     script (`FEDMP_PAK_SHA256`), which refuses any other file before anything is uploaded.
  3. Step 9: the unsigned-pack switch is on only for the install window, as described above.

  An optional additional control checks the signatures that the release workflow puts on the images:
  [Optional: check the signatures](#optional-check-the-signatures).
- **What the rewrite changes.** `repack.py` changes two lines of the pack, `REGISTRY` and `REPOSITORY`, so that
  the cloud proxy pulls from Artifactory. The `DIGEST` line, which decides what runs, stays as published. Step 7
  prints the three lines for the record.
- **Residual risk.** While the switch is on, an administrator could install any unsigned pack. Keep the window
  short, and run the checks before turning the switch on (step 9 shows the order).

## Network access

![Enterprise install: network flows](img/enterprise-network.svg)

| From | To | Port | Used for |
| --- | --- | --- | --- |
| Artifactory | `registry-1.docker.io`, `auth.docker.io`, `production.cloudflare.docker.com` | TCP 443 | The Docker Hub remote repository. Most Artifactory instances have this already |
| Promotion host | Artifactory | TCP 443 | Pulling from the remote repository, pushing to `vcfops-approved` |
| Promotion host or workstation | `github.com` | TCP 443 | Only for the install scripts of steps 8 and 9 (`install/`, from a clone of the repository). An install through the UI needs nothing from GitHub: the pack image carries `repack.py`. Only a release before 1.14.4 needs `raw.githubusercontent.com`, once, to fetch `repack.py` (step 2) |
| Promotion host | `quay.io` and the hosts it sends layer downloads to | TCP 443 | Only with the Docker variant of step 2, which runs skopeo from its image. The image can also come through an Artifactory remote repository |
| Promotion host or workstation | VCF Operations | TCP 443 | Installing the pack and creating the account (step 9) |
| Every cloud proxy of the collector group | Artifactory | TCP 443 | Pulling the adapter image from `vcfops-approved`, without a login |
| Promotion host or workstation | Every cloud proxy of the collector group | TCP 22 | Only with `install/cluster_ca.py` (step 8), for the length of the run |
| Cloud proxy | Global Managers and Local Managers | TCP 443 | Collection |

The cloud proxy needs no internet access on this path. Collection stays between the cloud proxy, the NSX
managers and VCF Operations. The optional signature check needs more rows, listed in
[Optional: check the signatures](#network-access-for-the-signature-check).

## Checklist

- [ ] 1. Artifactory: Docker Hub remote, `vcfops-approved`, anonymous read on it, promotion account
- [ ] 2. Promotion host: tools, settings
- [ ] 3. Pack image pulled through Artifactory, pack taken out, checksum OK, both digests recorded
- [ ] 4. Optional: signatures of the pack image and the adapter image verified
- [ ] 5. Both images scanned, if the organisation requires it
- [ ] 6. Both images copied by digest into `vcfops-approved`
- [ ] 7. Pack pointed at `vcfops-approved`, stored for the installers
- [ ] 8. Every cloud proxy of the collector group trusts Artifactory and pulls the adapter image without a login
- [ ] 9. Pack installed and account created ([INSTALL.md](INSTALL.md), steps 6 to 10)

## 1. Prepare Artifactory (once)

*Run on: the Artifactory UI, as an administrator.* Menu names are from the JFrog Platform 7.x UI.

1. **Docker Hub remote repository.** Most sites have one already, often called `docker-remote` or
   `dockerhub-remote`; reuse it. To create one: Administration, Repositories, Create a Repository, Remote, Docker.
   URL `https://registry-1.docker.io/`, "Enable Token Authentication" on. Add a Docker Hub user and token in the
   repository settings if the site pulls many images from Docker Hub: anonymous pulls are rate limited per IP
   address, and Artifactory's cache only helps after the first pull.
2. **Repository of approved images.** Create a Repository, Local, Docker, key `vcfops-approved`, Docker API
   version V2. Only promoted images go there.
3. **Anonymous read on that repository only.** The cloud proxy pulls without credentials: VCF Operations has no
   setting for a registry login. Administration, User Management, Settings: "Allow Anonymous Access" on. Then
   Permissions, New Permission: resource `vcfops-approved` only, user `anonymous`, action Read. The remote
   repository and every other repository stay closed to anonymous users. A site that does not allow anonymous
   access at all can skip this item and follow [Without anonymous read](#without-anonymous-read) at step 8.
4. **Promotion account.** A user or service account with Read on the Docker Hub remote and Read, Annotate and
   Deploy on `vcfops-approved`. Create an identity token for it (Edit Profile, Generate an Identity Token): the
   commands below use the token as the password.

The image address depends on the Docker access method of the Artifactory instance. With the default,
Repository Path, an image is `<artifactory>/<repository key>/<image>`. With the Subdomain method it is
`<repository key>.<artifactory>/<image>`: change the variables of step 2 to match.

## 2. Prepare the promotion host

*Run on: the promotion host.* Install the tools from the distribution packages:

```bash
# Ubuntu or Debian
sudo apt-get install -y skopeo python3 unzip curl

# RHEL, Rocky Linux or AlmaLinux
sudo dnf install -y skopeo python3 unzip curl
```

`repack.py`, the script of step 7, needs no download: it comes out of the pack image with the pack (step 3). The
pack image carries it from release 1.14.4. For an older release, fetch it once from the tag of that release and run
`python3 repack.py` in step 7:

```bash
curl -LO https://raw.githubusercontent.com/sorinplaton/vcf-ops-nsx-federation-mp/v<release>/tools/repack.py
```

**Docker instead of skopeo.** Many sites allow Docker on a host but not extra packages. skopeo then runs as a
container, and nothing else is installed. Define the function below in the shell and keep every command of steps
3 to 7 as it is; this is how the lab runbook ran them. `certs/ca.crt` is the internal CA of Artifactory:

```bash
mkdir -p certs && cp internal-ca.crt certs/ca.crt
skopeo() { docker run --rm --network host -u "$(id -u)" -v "$PWD:/w" -w /w -v "$PWD/certs:/certs:ro" \
             quay.io/skopeo/stable:v1.25.1 "$@"; }
```

Inside the container, skopeo does not see `/etc/containers/certs.d`: add `--cert-dir /certs` to `skopeo inspect`,
and `--src-cert-dir /certs --dest-cert-dir /certs` to `skopeo copy`.

Step 6 can also use Docker itself: see [Docker only](#docker-only).

If Artifactory uses a certificate from an internal CA, give that CA to skopeo. skopeo reads a folder named after
the registry:

```bash
sudo mkdir -p /etc/containers/certs.d/artifactory.example.com
sudo cp internal-ca.crt /etc/containers/certs.d/artifactory.example.com/ca.crt
```

The commands below use these settings. Set them in each new shell; the token is typed, not stored:

```bash
ART=artifactory.example.com          # Artifactory host name, with :port if it is not 443
HUB=dockerhub-remote                 # key of the Docker Hub remote repository
APPROVED=vcfops-approved             # key of the local repository of step 1
RELEASE=1.14.4                       # release to install: the GitHub release tag without the v
ART_USER=svc-vcfops-promote
read -rs ART_TOKEN                   # identity token of the promotion account
```

Releases from 1.13.7 are built on a Wolfi base (step 5). A site that does not accept it sets `RELEASE=1.13.6`,
the last release on the Debian 12 base: pack version 1.13.0 (`NSXFederation_1.13.0.pak`), without the changes of
1.14 (CHANGELOG.md). The commands of this guide take the pack version from the pack, so nothing else changes. Both bases, Debian 12
and Wolfi, were tested end to end in the lab.

## 3. Get the pack through Artifactory

*Run on: the promotion host.* The first command resolves the tag to a digest; every later command uses the
digest, so a tag moved in the meantime changes nothing. The second copies the pack image out of Artifactory into
a local folder in OCI layout, and the Python lines unpack its single layer:

```bash
PAK_DIGEST=$(skopeo inspect --creds "$ART_USER:$ART_TOKEN" --format '{{.Digest}}' \
  docker://$ART/$HUB/sorinplaton/nsxfederation-pak:$RELEASE)
echo "$PAK_DIGEST"

rm -rf pakimg && skopeo copy --all --src-creds "$ART_USER:$ART_TOKEN" \
  docker://$ART/$HUB/sorinplaton/nsxfederation-pak@$PAK_DIGEST oci:pakimg:pak
python3 - <<'EOF'
import json, tarfile
blob = lambda d: json.load(open("pakimg/blobs/sha256/" + d.split(":")[1]))
man = blob(json.load(open("pakimg/index.json"))["manifests"][0]["digest"])
while "manifests" in man:                      # an image list: take the image it holds
    man = blob(man["manifests"][0]["digest"])
tarfile.open("pakimg/blobs/sha256/" + man["layers"][0]["digest"].split(":")[1]).extractall(".")
EOF
ls pak/ && (cd pak && sha256sum -c SHA256SUMS)
```

Expected: `pak/NSXFederation_<version>.pak`, `pak/repack.py` and `pak/SHA256SUMS`, then
`NSXFederation_<version>.pak: OK` and `repack.py: OK`. The pack version can differ from the release number: a
release that does not change the content of the pack keeps the pack version of the previous one (release 1.14.4
carries `NSXFederation_1.14.3.pak`).

On a machine with Docker that trusts Artifactory, the same file comes out with `docker pull`,
`docker create --name pak <image>`, `docker cp pak:/pak/. ./` and `docker rm pak`.

Then read the digest of the adapter image that the pack names. Steps 6 to 8 use it:

```bash
unzip -p pak/NSXFederation_*.pak adapter.zip > /tmp/adapter.zip
AD_DIGEST=$(unzip -p /tmp/adapter.zip '*.conf' | sed -n 's/^DIGEST=//p'); echo "$AD_DIGEST"
```

Record `PAK_DIGEST` and `AD_DIGEST`. The release notes on GitHub give the SHA-256 of the pack and the adapter
digest it names: compare them with what step 3 printed.

## 4. Optional: verify the signatures

Optional, and not needed by the steps that follow. To add this check, see
[Optional: check the signatures](#optional-check-the-signatures).

## 5. Scan

*Run on: Artifactory or the scanner of the organisation.* Scan both images where the organisation scans images,
for example JFrog Xray on the remote repository or on `vcfops-approved`. What to expect:

- The pack image holds two files and no operating system. A scanner finds no package in it.
- The adapter image is a Wolfi base with Python 3.11 and the packages of the SDK (Debian 12 up to release 1.13.6).
  Its SBOM is a file on the GitHub release (`NSXFederation_<version>.sbom.cdx.json`), and also comes with the
  image as a signed attestation ([Optional: check the signatures](#check-the-images-after-step-3)). The release
  also carries the project's own Trivy report (`NSXFederation_<version>.trivy.txt`): the release build stops on a HIGH or CRITICAL vulnerability that has a fix (CRITICAL only up to 1.13.7). The
  scan of the 1.13.7 build found no vulnerability; releases up to 1.13.6 carry about a hundred HIGH or CRITICAL
  findings of the Debian base without a fixed version, as [SECURITY.md](../SECURITY.md) explains.

## 6. Promote: copy into the approved repository

*Run on: the promotion host.* Copy both images by digest. `--all` copies the image exactly as published. Both
images are single manifests today, yet in the lab the pack image came out with another digest when it was copied
without `--all`. With another digest, what is in `vcfops-approved` is no longer the image that the pack names and
that was scanned. `--preserve-digests` makes skopeo stop rather than change a digest:

```bash
C="--all --preserve-digests --src-creds $ART_USER:$ART_TOKEN --dest-creds $ART_USER:$ART_TOKEN"
skopeo copy $C docker://$ART/$HUB/sorinplaton/nsxfederation@$AD_DIGEST       docker://$ART/$APPROVED/nsxfederation:$RELEASE
skopeo copy $C docker://$ART/$HUB/sorinplaton/nsxfederation-pak@$PAK_DIGEST  docker://$ART/$APPROVED/nsxfederation-pak:$RELEASE

for i in nsxfederation nsxfederation-pak; do
  skopeo inspect --creds "$ART_USER:$ART_TOKEN" --format "$i {{.Digest}}" docker://$ART/$APPROVED/$i:$RELEASE
done
```

Expected: the two digests of step 3. Only the promotion account can write to `vcfops-approved` (step 1), so an
image there with the recorded digest is the one that was promoted. To check the signatures again later from
`vcfops-approved`, copy them too: see [Optional: check the signatures](#copy-the-signatures-step-6).

With Artifactory Pro, the Docker promotion API or `jf rt docker-promote` can do this copy inside Artifactory. This
route was not tested; check the digests afterwards the same way.

### Docker only

Both images are single manifests, not lists, so `docker pull`, `docker tag` and `docker push` can promote them.
The digest only survives when Docker keeps the layers exactly as it received them, which the containerd image
store does: `docker info` then shows `driver-type io.containerd.snapshotter.v1`. With the older store (`overlay2`
alone), Docker can compress the layers again and push an image with another digest. Check the digest after the
push, every time:

```bash
docker login $ART -u "$ART_USER" --password-stdin <<< "$ART_TOKEN"
for i in "nsxfederation@$AD_DIGEST" "nsxfederation-pak@$PAK_DIGEST"; do
  docker pull $ART/$HUB/sorinplaton/$i
  docker tag  $ART/$HUB/sorinplaton/$i $ART/$APPROVED/${i%@*}:$RELEASE
  docker push $ART/$APPROVED/${i%@*}:$RELEASE | tail -1      # the line "digest: sha256:..." must show the digest of step 3
done
docker logout $ART
```

If a digest differs, delete that tag from `vcfops-approved` and copy with skopeo, installed or as a container.

## 7. Point the pack at the approved repository

*Run on: the promotion host.* `repack.py`, taken out of the pack image in step 3, rewrites the `REGISTRY` and
`REPOSITORY` lines inside the pack, in
place, and prints the rewritten `.conf` file. Work on a copy, so the original stays as it was published:

```bash
V=$(ls pak/NSXFederation_*.pak | sed 's/.*NSXFederation_\(.*\)\.pak/\1/')
cp pak/NSXFederation_$V.pak NSXFederation_${V}_site.pak
python3 pak/repack.py NSXFederation_${V}_site.pak $ART $APPROVED/nsxfederation | grep -E '^(REGISTRY|REPOSITORY|DIGEST)='
```

Expected:

```
REGISTRY=artifactory.example.com
REPOSITORY=/vcfops-approved/nsxfederation
DIGEST=sha256:...          # the same as AD_DIGEST
```

The rewritten pack is what the organisation installs. Its checksum no longer matches the published one, because
two lines changed; the digest line, which decides what runs, did not. Record its SHA-256 with the two digests of
step 3: the installer checks it at step 9.

```bash
sha256sum NSXFederation_${V}_site.pak | tee NSXFederation_${V}_site.pak.sha256
```

Keep the pack where installers take approved files, for example in a generic repository:

```bash
curl -fS -u "$ART_USER:$ART_TOKEN" -T NSXFederation_${V}_site.pak \
  -H "X-Checksum-Sha256: $(sha256sum NSXFederation_${V}_site.pak | cut -d' ' -f1)" \
  "https://$ART/artifactory/vcfops-generic-local/nsx-federation/$RELEASE/NSXFederation_${V}_site.pak"
```

## 8. Cloud proxies: trust Artifactory and test the pull

*Run on: every cloud proxy of the collector group that runs the account, as root.* VCF Operations can start the
adapter on any member of the group, and again on another one when a member fails, so each member needs what this
step sets up. With one cloud proxy, the group is that one. [Collector groups](#collector-groups) below does the
whole group in one run. SSH is off on a cloud proxy by default. Enable it for the length of the step, or run the
commands through vCenter guest operations as in [INSTALL.md, step 4](INSTALL.md#4-cloud-proxy-trusts-the-registry-certificate).

If Artifactory uses an internal CA, Docker on the cloud proxy needs the certificate of that CA, in a folder named
exactly like the `REGISTRY` value of step 7, with `:port` if there is one. Docker reads the folder at each pull; it
needs no restart:

```bash
mkdir -p /etc/docker/certs.d/artifactory.example.com
cp internal-ca.crt /etc/docker/certs.d/artifactory.example.com/ca.crt
```

Then pull the adapter image the way VCF Operations will, without a login:

```bash
docker logout artifactory.example.com 2>/dev/null
docker pull artifactory.example.com/vcfops-approved/nsxfederation@sha256:...   # AD_DIGEST
```

| Result | Meaning |
| --- | --- |
| `Status: Downloaded newer image` or `Image is up to date` | Ready. The image also stays cached on the cloud proxy |
| `unauthorized` or `authentication required` | Anonymous read is missing on `vcfops-approved` (step 1, item 3) |
| `x509: certificate signed by unknown authority` | The CA is missing, or its folder name does not match `REGISTRY` |
| `manifest unknown` | The image is not in `vcfops-approved` under that digest: step 6 was skipped, or the copy changed the digest (done without `--all`) |

A cloud proxy upgrade or redeploy removes the certificate folder; check it after each one (see
[When the group changes](#when-the-group-changes)).

**The Custom CA field of the cloud proxy is not enough.** The cloud proxy OVA has a field for a custom CA
certificate (KB 320340). The lab tested it in December 2026 on the second cloud proxy of a collector group, with
the CA of the lab registry in that field: the certificate reached the Java truststores of the cloud proxy, not the
certificate bundle of the operating system and not Docker. `curl` failed on the registry, and `docker pull` still
answered `x509: certificate signed by unknown authority`, also after a restart of Docker. Only the `certs.d` folder
above made the pull work. Fill the field if the organisation wants it
for other reasons; it does not replace this step.

### Collector groups

`install/cluster_ca.py` does step 8 on every member of a collector group from the promotion host or a workstation,
over SSH: it writes the CA file where it is missing, leaves it alone where it is already the same, and pulls the
adapter image by digest on each member without a login, the way VCF Operations pulls it. A login stored on a cloud
proxy is neither used nor removed. The members come from VCF Operations (`--group`, a read-only user is enough) or
from a file (`--hosts`, one host per line); the image and the registry folder come from the `_site` pack of step 7.
It needs Python 3 and the `ssh` command; SSH must be on for the cloud proxies during the run.

```bash
export OPS_HOST=ops.example.com; read -rs OPS_PW; export OPS_PW     # only for --group
python3 install/cluster_ca.py --pak NSXFederation_${V}_site.pak --group <collector group> --list
python3 install/cluster_ca.py --pak NSXFederation_${V}_site.pak --group <collector group> --ca internal-ca.crt
```

Expected: one `OK` per member, and `All <n> cloud proxies trust the registry and pull the image without a login`.
The exit code is 1 when one member is not ready; the line of that member says why (SSH, CA file, or the pull with
the meaning of the table above). A member that already has a different `ca.crt` for that registry is reported
and left alone; `--replace` replaces it and keeps the old file as `ca.crt.bak-<date>`. `--check` writes nothing:
it compares the CA file and tests the pull, for a periodic check or after a change of the group.

`--group` reads `/api/collectorgroups` and `/api/collectors` of the Suite API. The script was tested against fake
cloud proxies and a fake Suite API (`tests/test_cluster_ca.py`); the run against the two cloud proxies of the lab
group is still to come. Until then, `--hosts` with a file of the members is the safer input.

#### When the group changes

| Event | What to do |
| --- | --- |
| A cloud proxy joins the group | Run `cluster_ca.py` again before the account can run on it. It does only the new member; the others report `already in place` |
| A cloud proxy is upgraded or redeployed | The `certs.d` folder and the cached image are gone. Run `cluster_ca.py` again, or with `--check` to see which ones |
| A new release is installed | Run `cluster_ca.py --check` with the new `_site` pack: the CA stays, the pull of the new digest is tested on every member |
| The CA of Artifactory changes | Run with the new CA and `--replace`, before the certificate of Artifactory changes |

A member without the CA works until the account moves to it. The account then fails with `Failed to download
image` in `collector.log` of that member, unless the image is already cached there. Moving the account from one
member to another, when a member fails, was not tested in the lab yet.

#### Without anything on the cloud proxies

When Artifactory presents a certificate from a public CA, one that the cloud proxy already trusts, nothing of step 8
is needed on any member, now or after an upgrade, a redeploy or a new member. On many Artifactory instances a load
balancer or a reverse proxy in front of it holds that certificate: a second host name with a public certificate,
for the Docker endpoint only, is enough. `REGISTRY` of step 7 is then that host name. The pull test of step 8 still
applies. This route was not tested in the lab, which has no public certificate.

### Without anonymous read

The adapter starts from an image that is already on the cloud proxy, even when the registry refuses the pull. On a
site that forbids anonymous access, an administrator pulls the image once with a login, as root on each cloud
proxy that runs the account, and logs out again. No credential stays on the cloud proxy:

```bash
docker login artifactory.example.com -u <account with Read on vcfops-approved>
docker pull artifactory.example.com/vcfops-approved/nsxfederation@sha256:...   # AD_DIGEST
docker logout artifactory.example.com
```

Repeat the pull for every new release, before the install of step 9, and after anything that empties the image
store of the cloud proxy (a redeploy, an upgrade, a `docker image prune`). Without the image, the account fails
with `Failed to download image` in `collector.log`. A login stored for the collector user, so that the cloud proxy
pulls by itself, was not tested.

## 9. Install

Install `NSXFederation_<version>_site.pak` with [INSTALL.md](INSTALL.md), steps 6 to 10: unsigned-pack switch,
install, account, collection check, optional group and alerts. Without that switch, VCF Operations accepts only
packs signed by Broadcom (KB 415279).

The install script checks the pack first (`install/verify_pak.sh`). It needs no extra tool and no network. Give it
the SHA-256 recorded at step 7: it then refuses any other file before the switch goes on. It also prints the
adapter image that the pack names; the digest must be the `AD_DIGEST` of step 3. Run the check on its own first,
before the switch goes on:

```bash
export FEDMP_PAK_SHA256=<the SHA-256 of step 7>
install/verify_pak.sh NSXFederation_${V}_site.pak      # "pack checksum: matches the recorded value", then the adapter image
install/install_unsigned.sh NSXFederation_${V}_site.pak   # checks again, switch on, upload in the UI, switch off, restart
```

Without `FEDMP_PAK_SHA256`, the script checks `NSXFederation_${V}_site.pak.sha256` of step 7 when it is next to the
pack. With neither, it refuses the pack; `FEDMP_ALLOW_UNCHECKED=1` installs it anyway, with a warning. Recording the
checksum at step 7 and giving it here is the recommended control: a `.sha256` file travels with the pack and proves
less than a value kept with the change. To check the signatures at this point as well, see
[Optional: check the signatures](#check-at-install-time-step-9).

## Upgrade to a new release

Repeat steps 3 to 9 with the new `RELEASE`. Nothing in Artifactory needs to change: the remote repository
fetches the new tag from Docker Hub the first time it is asked for it. Keep the previous images in
`vcfops-approved` until the new version runs, to be able to install the previous pack again.

## Roll back to the previous release

A rollback installs the previous pack again over the current one. It was tested on 2026-11-27 from `v1.13.5` back
to `v1.13.3`, two releases with the same pack version, and on 2026-11-28 to a lower pack version, from 1.14.0 (as
the lab beta `1.14.0-beta.1`) back to `v1.13.7` (pack 1.13.0), from the lab registry. It needs
three things from the previous release: its images still in `vcfops-approved` (the reason
[Upgrade](#upgrade-to-a-new-release) says to keep them), its `_site` pack, and the recorded SHA-256 of that pack.

1. Check that the previous adapter image is still there, by the digest its pack names:
   `skopeo inspect docker://$ART/$APPROVED/nsxfederation@<previous AD_DIGEST>`.
2. Install the previous `_site` pack as in step 9, with its own `FEDMP_PAK_SHA256`. In the UI upload, tick
   "Install the PAK file even if it is already installed", the option that lets VCF Operations install a pack that
   is not newer than the installed one. Both a same and a lower pack version were tested this way. VCF Operations
   reports the previous version a few minutes before the install has finished; `install_unsigned.sh` waits out
   that time (HTTP 412) before it switches the setting off.
3. `install_unsigned.sh` then deletes the alert, symptom and recommendation definitions that the previous pack does
   not ship, the ones the newer version added. Objects and their history stay.
4. Stop and start the account, and check that it reaches "Collecting" (INSTALL.md, step 8).

If the previous images were deleted from `vcfops-approved`, promote them again from the remote repository with
steps 3 to 6 of the previous release; their digests do not change.

## Uninstall

The uninstall is not tested yet. Follow this order, so that nothing collects against a pack that is gone:

1. VCF Operations, Administration, Integrations, Accounts: stop the NSX Federation accounts, then delete them.
2. Optional: delete what the pack created outside the pack itself, namely the per-federation groups (INSTALL.md,
   step 9) and the notification rules (step 10).
3. Administration, Integrations, Repository: select the NSX Federation pack and uninstall it. Check under
   Inventory that no object of the NSX Federation adapter type is left; delete any that remain, with their history.
4. Each cloud proxy that ran the account, as root: `docker rmi $ART/$APPROVED/nsxfederation@<AD_DIGEST>`, and remove
   `/etc/docker/certs.d/<artifactory>` if nothing else pulls from Artifactory.
5. Artifactory, once no VCF Operations instance uses the pack: delete `nsxfederation` and `nsxfederation-pak` from
   `vcfops-approved`, and the anonymous Read permission if the repository holds nothing else.

## Air-gapped sites

On a site with no internet access at all, Artifactory cannot reach Docker Hub. Pull on a connected host, carry the
images across as files, and check on the inside that the digests are still the ones recorded:

1. **Connected host.** Run step 3 against `docker.io/sorinplaton/...` directly, without Artifactory. Keep the two
   digests, the SHA-256 of the pack and the release notes with the transfer. A site that checks the signatures does
   it here ([Optional: check the signatures](#air-gapped-sites-and-the-signature-check)).
2. **Export.** Copy both images into folders with the `dir:` transport, which keeps each manifest byte for byte,
   then pack them into one file for the transfer:

   ```bash
   skopeo copy --all --preserve-digests docker://docker.io/sorinplaton/nsxfederation@$AD_DIGEST      dir:transfer/nsxfederation
   skopeo copy --all --preserve-digests docker://docker.io/sorinplaton/nsxfederation-pak@$PAK_DIGEST dir:transfer/nsxfederation-pak
   tar -cf nsxfederation-$RELEASE.tar -C transfer . && sha256sum nsxfederation-$RELEASE.tar
   ```

   Do not use `oci-archive:`: it converts the pack image, a Docker manifest, to an OCI manifest, and its digest
   changes (`sha256:eb35...` became `sha256:00a9...` in the test).
3. **Inside.** Check the SHA-256 of the tar file, unpack it, and push both folders into `vcfops-approved` with
   `skopeo copy --all --preserve-digests dir:<folder> docker://$ART/$APPROVED/<image>:$RELEASE`. Then check the
   digests as in step 6: they must match the ones recorded on the connected host. Images with the same
   digests are the bytes that left the connected host.
4. Run steps 7 to 9 as written. The `FEDMP_PAK_SHA256` check needs no network.

A site that accepts no outside binary at all can build the pack and its image from the source instead (Option B of
[INSTALL.md](INSTALL.md)), after reviewing the source.

## Troubleshooting

| Symptom | Cause and fix |
| --- | --- |
| The digest in `vcfops-approved` differs from the one of step 3 | The copy rewrote the image, as a copy without `--all` did in the lab. Copy again with the command of step 6 |
| `verify_pak.sh`: `pack checksum: MISMATCH` | The file is not the one whose SHA-256 was recorded at step 7. Take the `_site` pack again from where step 7 stored it |
| `toomanyrequests` from Artifactory | Docker Hub rate limit on anonymous pulls. Add a Docker Hub account to the remote repository |
| Account `FAILED` after the install, empty message | The cloud proxy could not pull the image. Run the pull of step 8 on it |
| Account fails on one cloud proxy of the group only, `Failed to download image` in its `collector.log` | That member lacks the CA or the image. Run `install/cluster_ca.py --check` on the group ([Collector groups](#collector-groups)) |

Errors of the signature check are in [Optional: check the signatures](#signature-check-troubleshooting).

## Optional: check the signatures

Nothing in steps 1 to 9 needs this section. It adds one control on top of them, for a site that wants it.

The release workflow signs the `.pak`, the pack image and the adapter image with cosign, keyless: the signature
names this repository, its release workflow and the release tag, and is recorded in the public Sigstore
transparency log. An image that did not come from that workflow fails the check, even if someone pushed it to
Docker Hub with a stolen token. VCF Operations does not read these signatures (KB 415279); the organisation checks
them on the promotion host, and the install script can check them again.

The check needs:

- cosign 2.4.1 on the promotion host, or Docker to run it as a container;
- access from the promotion host to Sigstore, below;
- the commands below, at steps 2, 3 (after the pack is taken out), 6 and, if wanted, 9.

### Network access for the signature check

| From | To | Port | Used for |
| --- | --- | --- | --- |
| Promotion host | `tuf-repo-cdn.sigstore.dev`, `rekor.sigstore.dev` | TCP 443 | The Sigstore trust root and the public transparency log |
| Promotion host | `github.com` | TCP 443 | Once, to fetch the cosign package. It can also come through an Artifactory generic remote |
| Promotion host | `ghcr.io` and the hosts it sends layer downloads to | TCP 443 | Only when cosign runs from its image (Docker variant below, or `install/verify_pak.sh` with `FEDMP_VERIFY=1` and no `cosign` installed). The image can also come through an Artifactory remote repository |
| Promotion host | `api.github.com` | TCP 443 | Optional: the build provenance check (`gh attestation verify`) |

### Tools and settings (step 2)

Install cosign from its release:

```bash
# Ubuntu or Debian
curl -LO https://github.com/sigstore/cosign/releases/download/v2.4.1/cosign_2.4.1_amd64.deb
sudo dpkg -i cosign_2.4.1_amd64.deb

# RHEL, Rocky Linux or AlmaLinux
sudo rpm -ivh https://github.com/sigstore/cosign/releases/download/v2.4.1/cosign-2.4.1-1.x86_64.rpm
```

cosign reads the system trust store. If Artifactory uses a certificate from an internal CA, add that CA there:

```bash
sudo cp internal-ca.crt /usr/local/share/ca-certificates/ && sudo update-ca-certificates   # RHEL: /etc/pki/ca-trust/source/anchors/ + update-ca-trust
```

**Docker instead of cosign.** Define this function next to the `skopeo` function of step 2. `bundle.pem` is the
public CAs plus the internal CA of Artifactory, and `dc/config.json` a Docker login file for Artifactory that only
cosign reads:

```bash
mkdir -p dc && chmod 700 dc
cat /etc/ssl/certs/ca-certificates.crt certs/ca.crt > bundle.pem     # RHEL: /etc/pki/tls/certs/ca-bundle.crt
cosign() { docker run --rm --network host -u "$(id -u)" -e HOME=/tmp -e SSL_CERT_FILE=/w/bundle.pem \
             -e DOCKER_CONFIG=/w/dc -v "$PWD:/w" -w /w ghcr.io/sigstore/cosign/cosign:v2.4.1 "$@"; }
```

Write `dc/config.json` once the settings of step 2 are defined, because it uses `ART`, `ART_USER` and `ART_TOKEN`,
and remove the `dc` folder at the end:

```bash
printf '{"auths":{"%s":{"auth":"%s"}}}' "$ART" "$(printf '%s:%s' "$ART_USER" "$ART_TOKEN" | base64 -w0)" > dc/config.json
chmod 600 dc/config.json
```

Add two settings to the ones of step 2:

```bash
SIGNER="https://github.com/sorinplaton/vcf-ops-nsx-federation-mp/.github/workflows/release.yml@refs/tags/v$RELEASE"
ISSUER=https://token.actions.githubusercontent.com
```

`SIGNER` and `ISSUER` are what the signature must say: built by the release workflow of this repository, from
the tag of this release, on GitHub Actions. The release notes on GitHub show the same two values.

### Check the images (after step 3)

*Run on: the promotion host, after step 3, before step 6.* Both checks go through Artifactory: cosign reads the
signature stored next to each image (tag `sha256-<digest>.sig`), and Artifactory serves it from Docker Hub like any
other tag.

The first check is on the pack image. Its digest covers every byte of the `.pak`, of `repack.py` and of
`SHA256SUMS`, so this check also covers the files of step 3:

```bash
cosign login $ART -u "$ART_USER" -p "$ART_TOKEN"
cosign verify --certificate-identity "$SIGNER" --certificate-oidc-issuer "$ISSUER" \
  $ART/$HUB/sorinplaton/nsxfederation-pak@$PAK_DIGEST > /dev/null && echo "pack image: verified"
```

The second check is on the adapter image that the pack names, with the `AD_DIGEST` of step 3:

```bash
cosign verify --certificate-identity "$SIGNER" --certificate-oidc-issuer "$ISSUER" \
  $ART/$HUB/sorinplaton/nsxfederation@$AD_DIGEST > /dev/null && echo "adapter image: verified"
```

Both commands must print a line that ends with `verified`. cosign prints the checks it made: the signature, the
certificate that names `SIGNER`, and the entry in the public transparency log. A failure means the image is not the
one the release workflow built for that tag: stop and do not promote it.

From `v1.13.5`, two more checks are available. The SBOM of the adapter image travels with the image as a signed
attestation (tag `sha256-<digest>.att`, served by Artifactory like the signature). cosign checks the attestation
and can write the SBOM to a file for the scanner of step 5. The build provenance (SLSA) says which commit and which
workflow run built each image. The GitHub CLI checks it against `api.github.com`, by digest, so the check applies
to the copy in Artifactory too:

```bash
cosign verify-attestation --type cyclonedx --certificate-identity "$SIGNER" --certificate-oidc-issuer "$ISSUER" \
  $ART/$HUB/sorinplaton/nsxfederation@$AD_DIGEST | jq -r '.payload' | base64 -d | jq '.predicate' > adapter.sbom.cdx.json
gh attestation verify oci://docker.io/sorinplaton/nsxfederation@$AD_DIGEST -R sorinplaton/vcf-ops-nsx-federation-mp \
  --signer-workflow sorinplaton/vcf-ops-nsx-federation-mp/.github/workflows/release.yml
```

`jq` comes from the distribution packages and `gh` from https://cli.github.com. Both checks were tested with
`v1.13.5`, the first release with these attestations.

Releases up to `v1.13.2` are signed with the project key instead, and their images are on `ghcr.io` only. For
those, [INSTALL.md](INSTALL.md#key-based-check-releases-up-to-v1141) gives the commands with `cosign.pub`.

### Copy the signatures (step 6)

skopeo copies the images, not their signatures. To check the images again later from `vcfops-approved`, for
example at step 9, copy the signatures after the skopeo copy of step 6:

```bash
cosign copy $ART/$HUB/sorinplaton/nsxfederation@$AD_DIGEST       $ART/$APPROVED/nsxfederation
cosign copy $ART/$HUB/sorinplaton/nsxfederation-pak@$PAK_DIGEST  $ART/$APPROVED/nsxfederation-pak
```

### Check at install time (step 9)

By default `install/verify_pak.sh` checks only the checksum. With `FEDMP_VERIFY=1` it also checks the signature of
the adapter image that the pack names, and the signature of the `.pak` when its `.sigstore.json` from the GitHub
release is next to it (a `_site` pack has none). It then needs `cosign`, or Docker to run the cosign 2.4.1 image,
and access to Sigstore and to the registry named by `FEDMP_IMAGE_REPO`. `FEDMP_IMAGE_REPO` and `FEDMP_RELEASE`
apply only with `FEDMP_VERIFY=1`. Any failure stops the install. Point `FEDMP_IMAGE_REPO` at `vcfops-approved`
once the signatures are copied there; the default is `ghcr.io/sorinplaton/nsxfederation`, where the same digest is
signed.

```bash
export FEDMP_PAK_SHA256=<the SHA-256 of step 7>
export FEDMP_VERIFY=1 FEDMP_IMAGE_REPO=$ART/$APPROVED/nsxfederation    # only after the cosign copy above
export FEDMP_RELEASE=<release, e.g. 1.14.4>                           # optional: refuses the signatures of other releases
install/verify_pak.sh NSXFederation_${V}_site.pak                     # must end without an error
install/install_unsigned.sh NSXFederation_${V}_site.pak
```

### Air-gapped sites and the signature check

cosign cannot reach Sigstore from the inside of an air-gapped site. Run the checks of
[Check the images](#check-the-images-after-step-3) on the connected host, against `docker.io/sorinplaton/...`, and
keep the output of `cosign verify` with the transfer. Images with the same digests inside are the bytes whose
signatures were verified there. Leave `FEDMP_VERIFY` unset or `0` on the inside.

### Signature check troubleshooting

| Symptom | Cause and fix |
| --- | --- |
| `cosign verify`: `no signatures found` | The signature tag did not come through. Check that the remote repository lists `sha256-<digest>.sig` for the image, or verify against `docker.io/sorinplaton/...` directly from a machine with internet access. In `vcfops-approved`, the signatures are there only after `cosign copy` |
| `cosign verify`: `none of the expected identities matched` | `SIGNER` names another tag than the image was built from, or the image was not built by the release workflow. Compare with the release notes |
| `verify_pak.sh`: `cannot verify: neither cosign nor docker is installed` | `FEDMP_VERIFY=1` is set on a host without cosign or Docker. Install one, or leave `FEDMP_VERIFY` unset |

### Signature checks tested

All with cosign 2.4.1, through the lab Artifactory (JFrog Container Registry 7.161.26):

- 2026-11-26: the adapter image `v1.13.1` (from a remote repository of `ghcr.io`), signature verified with the key
  of that release.
- 2026-11-26: `v1.13.3`, keyless signatures of the pack image and of the adapter image verified through
  Artifactory, as above.
- 2026-11-26: `v1.13.5`, keyless signatures of both images and the signed SBOM attestation (46 components)
  verified through Artifactory, and the build provenance of the Docker Hub copy verified with
  `gh attestation verify`.
- 2026-11-26: `v1.13.6`, both keyless signatures, the SBOM attestation and the provenance verified. Then the check
  at install time: signatures copied into `vcfops-approved` with `cosign copy`, and `verify_pak.sh` with
  `FEDMP_PAK_SHA256`, `FEDMP_VERIFY=1` and `FEDMP_IMAGE_REPO` pointing at `vcfops-approved` passed; with the
  checksum of another file it refused the pack.
- 2026-11-27: `v1.13.7`, both signatures verified with Docker only on the promotion host.

## What was tested

On 2026-11-26, on a JFrog Container Registry 7.161.26 with PostgreSQL, behind nginx with a certificate from a
test CA, with skopeo 1.25.1. Each release was also run through the optional signature check; those results are
in [Signature checks tested](#signature-checks-tested).

- A Docker Hub image pulled through a Docker Hub remote repository: same digest as on Docker Hub.
- The released adapter image `v1.13.1` pulled through a remote repository (of `ghcr.io`, the only place it was
  published then).
- Release `v1.13.3`, the first one on Docker Hub, run through steps 3, 6 and 7 as written: pack image pulled
  through the Docker Hub remote repository and pack taken out (checksum OK), both images promoted with the same
  digests (`nsxfederation-pak` `sha256:1ff264cf...`, `nsxfederation` `sha256:bd533626...`), pack rewritten to the
  approved repository with the adapter digest unchanged.
- Both images copied into a local repository with `skopeo copy --all --preserve-digests`: same digests. Without
  `--all`, the pack image came out with another digest; that is why step 6 uses it.
- The pack taken out of the pack image in Artifactory, checksum OK, and rewritten with `repack.py` to the local
  repository.
- Docker only, with Docker Engine 29.6.2 and the containerd image store: both `v1.13.5` images pulled from Docker
  Hub by digest, tagged and pushed to a test registry kept their digests. The pack taken out with
  `docker create` and `docker cp` passed its checksum.
- The air-gapped transfer: both `v1.13.5` images through `dir:` folders and a tar file into a test registry, same
  digests. Through `oci-archive:`, the pack image came out with another digest.
- `verify_pak.sh` with `FEDMP_PAK_SHA256`: the right value passes, any other value stops the install, with and
  without `FEDMP_VERIFY`.
- Release `v1.13.6` through the lab Artifactory, steps 2 to 7: pack image `sha256:e241b3f2...` and adapter image
  `sha256:15cd0535...`, both images promoted with the same digests, pack rewritten with the adapter digest
  unchanged. The check of step 9 before the switch ran with the optional signature check as well
  ([Signature checks tested](#signature-checks-tested)); with the checksum of another file it refused the pack.

On 2026-11-27, with VCF Operations 9.1.2.0 and Docker only on the promotion host (Docker Engine 29.6.2, no
skopeo):

- Release `v1.13.5` end to end: anonymous Read on `vcfops-approved` set in the UI (the free edition has no API for
  it), the pull by the cloud proxy without a login, the install of the `_site` pack, and the account collecting
  from `vcfops-approved` with metrics on every object.
- Rollback from `v1.13.5` to `v1.13.3` through Artifactory: install completed, the cloud proxy pulled the previous
  image by itself after the stop and start of the account, and collection resumed. Then `v1.13.5` again.
- Without anonymous read: with the pack pointing at a repository that refuses anonymous pulls, the account failed
  (`Failed to download image`); after one pull with a login as root on the cloud proxy, and a logout, it started
  and collected.
- Release `v1.13.7`, the first on the Wolfi base, through the lab Artifactory with Docker only: both images
  promoted with the same digests, the pull by the cloud proxy without a login, the install
  of the `_site` pack, and the account collecting from `vcfops-approved` with metrics on every object.

On 2026-11-28, with VCF Operations 9.1.2.0, NSX 9.1.1 and the lab registry (not Artifactory):

- 1.14.0, built as the lab beta `1.14.0-beta.1`, installed over `v1.13.7` with `install_unsigned.sh` and the UI
  upload: the same objects, no duplicate, and the account collecting after the restart the script does.
- Rollback from it to `v1.13.7`, a lower pack version (1.13.0), the same way: installed, the setting switched off
  after the install finished, the account restarted and collecting. The details are in
  [BETA-LAB.md](BETA-LAB.md#findings-of-the-lab-run-2026-11-28-nsx-911-vcf-operations-912).

Not tested yet:

- The uninstall.
- A registry login stored on the cloud proxy for the collector user.
- JFrog Xray, the Artifactory Pro promotion API, and the Subdomain access method.
- Promotion with Docker only ([Docker only](#docker-only)) on a Docker Engine older than 29 or with the classic
  image store.
