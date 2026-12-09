# Quick install, once the images are in your Artifactory

The short version of the [enterprise install guide](INSTALL-ENTERPRISE.md), for the person who installs once the
images are approved. Version française : [INSTALL-QUICK.fr.md](INSTALL-QUICK.fr.md).

The same steps exist as a page that fills your names into every command, with the Artifactory set-up before
them: [INSTALL-RUNBOOK.html](INSTALL-RUNBOOK.html). It is one HTML file: take it from a clone of the repository,
or download it, and open it in a browser. It loads nothing from the network, and what you type stays in that
browser.

## How the pieces fit

The pack and the adapter take two different roads. The pack goes from Artifactory to the Linux host, where its
address is rewritten, and then into VCF Operations. The adapter image goes from Artifactory straight to the cloud
proxy. The numbers of the picture are the steps of this guide.

![What each image holds and where it goes, numbered by the steps of this guide](img/quick-install-concept.svg)

Three words come back in every step.

- **Artifactory** is your internal store of container images. Nothing runs there: the Linux host and the cloud
  proxies pull images from it. It is the only system of the install that reaches the Internet, once per release.
- **The pack** (`.pak`) is the file VCF Operations installs: dashboards, alert definitions, the object model, and
  the address of the adapter image. It does not contain the adapter. It reaches you inside the pack image,
  `nsxfederation-pak`, which holds three files and is never run. **Where it lands:** in VCF Operations, where
  step 4 installs it.
- **The adapter** is the program that reads NSX. It is a container image of its own, `nsxfederation`: the adapter
  code, Python and the Linux libraries it needs. It is not an operating system: it has no kernel and uses the one
  of the cloud proxy that runs it. **Where it lands:** on each cloud proxy that runs the account. Step 3 pulls
  the image into the Docker engine of the cloud proxy, and VCF Operations starts it there as a container when the
  account starts (step 5).

## What you need

- The two images of the release you chose, in your approved repository, under the digests given in the notes of
  that [release](https://github.com/sorinplaton/vcf-ops-nsx-federation-mp/releases):
  `artifactory.example.com/vcfops-approved/nsxfederation-pak`, which carries the pack file, and
  `artifactory.example.com/vcfops-approved/nsxfederation`, the adapter image the cloud proxy runs. Replace
  `artifactory.example.com` and `vcfops-approved` with your own names in every command.
- A Linux host with Docker and `python3`, logged in to Artifactory. It needs no access to the Internet: the pack
  and the script that rewrites it both come out of the pack image.
- Root access to each cloud proxy that will run the account.
- The approved change for the unsigned-pack setting in VCF Operations.
- A read-only NSX account that works on the Global Managers and the Local Managers.
- The network flows of the picture below. Each arrow starts at the system that opens the connection. Its numbers
  count the flows, and its legend names the steps that use each flow.

![The systems of the install and the network flows between them](img/quick-install-flows.svg)

## 1. Take the pack out of its image

*Where: the Linux host.*

```bash
ART=artifactory.example.com
APPROVED=vcfops-approved
RELEASE=1.14.4                       # or 1.13.6, the last on Debian 12

docker pull $ART/$APPROVED/nsxfederation-pak:$RELEASE
docker create --name pak $ART/$APPROVED/nsxfederation-pak:$RELEASE
rm -rf pak && docker cp pak:/pak/. ./pak && docker rm pak
(cd pak && sha256sum -c SHA256SUMS)
```

Expected: `NSXFederation_1.14.3.pak: OK` and `repack.py: OK`. The digest that `docker pull` prints must be the pack
image digest of the release notes. Release 1.14.4 carries the pack of version 1.14.3. With `RELEASE=1.13.6` the
pack is `NSXFederation_1.13.0.pak`: use that name in the commands below.

## 2. Point the pack at your Artifactory

*Where: the Linux host.*

The released pack tells the cloud proxy to pull the adapter image from `ghcr.io`. `repack.py`, which came out of
the pack image with the pack, changes that address to your repository and leaves the image digest as it is.

```bash
cp pak/NSXFederation_1.14.3.pak NSXFederation_1.14.3_site.pak
python3 pak/repack.py NSXFederation_1.14.3_site.pak $ART $APPROVED/nsxfederation
sha256sum NSXFederation_1.14.3_site.pak      # record this value with the change
```

Expected: `REGISTRY=artifactory.example.com`, `REPOSITORY=/vcfops-approved/nsxfederation`, and a `DIGEST` line
equal to the adapter image digest of the release notes. `NSXFederation_1.14.3_site.pak` is the file to install.

The pack image carries `repack.py` from release 1.14.4. For an older release, download it once from the tag of
that release, on a machine that reaches GitHub, and run `python3 repack.py` instead of `python3 pak/repack.py`:

```bash
curl -LO https://raw.githubusercontent.com/sorinplaton/vcf-ops-nsx-federation-mp/v$RELEASE/tools/repack.py
```

## 3. Let the cloud proxy pull the image

*Where: each cloud proxy that will run the account, as root.*

```bash
mkdir -p /etc/docker/certs.d/artifactory.example.com
cp internal-ca.crt /etc/docker/certs.d/artifactory.example.com/ca.crt     # only if Artifactory uses an internal CA
docker pull artifactory.example.com/vcfops-approved/nsxfederation@sha256:...   # the adapter image digest
```

Expected: `Status: Downloaded newer image`.

The cloud proxy pulls without a login, so the user `anonymous` needs the Read permission on `vcfops-approved`.
If your site does not allow anonymous access, run `docker login artifactory.example.com` before the pull and
`docker logout` after it. The account then starts from the copy on the cloud proxy. Pull again for every new
release.

A cloud proxy upgrade or redeploy removes the certificate folder and the image. Repeat this step after each one.

## 4. Install the pack

*Where: a browser.*

1. Open the admin console, `https://<vcf-operations>/admin`. Under Administrator Settings, Security Settings,
   activate "Allow unsigned PAK installation".
2. Open the product UI. Under Administration, Integrations, Repository, add a pack.
3. Run `sha256sum` on `NSXFederation_1.14.3_site.pak` and compare the result with the value recorded in step 2.
   Then select that file. Tick "install even if already installed" and "Ignore the PAK file
   signature checking".
4. Upload the file, accept the warning about the unsigned file, and wait until the install has finished.
5. Go back to the admin console and deactivate "Allow unsigned PAK installation". The console refuses the change
   while the install is still running, so try again once it is done.

## 5. Create the account

*Where: the product UI.*

1. Under Administration, Integrations, Accounts, add an account of type NSX Federation.
2. Enter the cluster address of the active Global Manager and of the standby, separated by a comma.
3. Enter the read-only NSX credential, and select the cloud proxy of step 3 as the collector.
4. Validate the connection, accept the Global Manager certificates, and save. With the default certificate
   trust, the account collects nothing until the certificates are accepted.

## 6. Check the collection

The account reaches "Collecting". Objects appear first and metrics follow after about ten minutes. The NSX
Federation dashboards then show data.

If the account stays failed with an empty message, the cloud proxy could not pull the image. Run the pull of
step 3 again and read its error.

## Upgrades and rollback

For a new release, repeat steps 1 to 4 with the new release number, then stop and start the account. To go
back, install the previous `_site` file the same way. Keep the previous images in `vcfops-approved` until the
new release is running.
