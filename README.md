# NSX Federation management pack for VCF Operations

[![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/sorinplaton/vcf-ops-nsx-federation-mp/badge)](https://scorecard.dev/viewer/?uri=github.com/sorinplaton/vcf-ops-nsx-federation-mp)

A management pack for VCF Operations 9.1.1 that monitors NSX Federation (NSX 9.1). It is written in Python with
the [VCF Operations Integration SDK](https://vmware.github.io/vmware-vcf-operations-integration-sdk/introduction).
The latest release is 1.15.1 and its pack version is 1.15.1. The release number changes with every publication,
and the pack version changes only with the content of the pack, so the two can differ: releases 1.13.1 to 1.13.7
carry pack 1.13.0.

This is a community project under the MIT licence, not a Broadcom product. The pack is not signed by Broadcom and
only reads from NSX. See [Support](#support).

Two blog posts cover the design, the install and the tests:

- [Part 1: design](https://sorinplaton.github.io/posts/nsx-federation-management-pack-design/)
- [Part 2: building, installing and what the pack captures](https://sorinplaton.github.io/posts/nsx-federation-management-pack-install/)

## What it monitors

[docs/FEATURES.md](docs/FEATURES.md) (French: [docs/FEATURES.fr.md](docs/FEATURES.fr.md)) lists every object
type, metric, property and alert, with the condition and the recommendation of each alert. In short:

- 16 object types: the federation, Global Managers and their nodes, locations, sync channels, edge clusters,
  edge nodes, RTEP tunnels, Tier-0 service routers, Tier-0 BGP neighbors, stretched Tier-0 and Tier-1 gateways,
  segments, global security policies, and the realization of each stretched object at each location. Global
  firewall rules are opt-in per policy.
- Metrics in 25 groups, with rates computed from the NSX counters, federation rollups and 26 key indicators.
- 87 alert definitions, 153 symptoms and 53 recommendations. They include 15 federation alarm types of NSX as
  named alerts, the sync state of a standby Global Manager, and alerts on the collection itself. 13 of the alarm
  types are in the public NSX event catalogs; `error_in_delta_sync` and `connectivity_to_ldap_server_lost` were
  not found there.
- Latency and packet loss: round-trip time to the Global Manager against the maximum RTT set in NSX and against
  its usual range, drops of each RTEP tunnel as a share of its packets, blocked packets, and flaps of the Tier-0
  and inter-site BGP sessions. [docs/FEATURES.md](docs/FEATURES.md#thresholds) lists the thresholds.
- A failed NSX call is reported as unknown data, not as an empty answer. No alert fires on data that never
  arrived, and the federation object lists the calls without an answer.
- During a location outage, the alerts of the objects that depend on the location stay quiet behind the alert
  of the location.
- Versions and upgrades: Global Managers on different versions, a location ahead of the Global Manager, an
  upgrade in progress, paused or failed.
- Switchover readiness: each standby Global Manager reads ready, not ready with the reasons (sync with the
  active, cluster health, version, expired certificate, upgrade in progress or paused), or unknown when a value
  could not be read. The metric is 1 only when readiness is confirmed. The federation reads ready when one
  standby is.
- A healthy flag per location, from the same checks as the share of locations healthy.
- Edge capacity: datapath and services CPU, system and datapath memory, and the fullest memory pool and file
  system of each federation edge node. The status and threshold alerts stay quiet when the built-in NSX
  integration monitors the edge.
- Tier-0 failover: the HA state and routing of each stretched Tier-0 service router on each edge. One alert
  fires when a Tier-0 has no active service router (in the federation, or at a location for an active-active
  Tier-0), another when a service router changes HA state.
- Change timeline: each cycle compares the active Global Manager, Global Manager roles and versions, locations,
  edge nodes, service router HA state and stretched objects with the previous one. Each change is an information
  event on its object, and the federation lists the last ten.
- Clocks: the clock of each manager against the active Global Manager, and the NTP servers and service of each.
- Configuration limits: each Local Manager's usage of the NSX limits, as NSX rates it, and the global objects
  overridden at a location.
- Password expiry: the days until the password of the collection account expires on each manager, with an alert
  before the collection stops.
- Firewall rule review: rules of the global security policies that are shadowed by an earlier rule, unused for
  a period (30 days by default) at every location of their span, or allowing any traffic everywhere.
- Availability: a 0/100 value per cycle for the federation, the Global Managers, the locations and the stretched
  Tier-0 gateways, and a 30-day availability report.
- One custom group per federation, from the federation ID every object carries (`install/federation_groups.py`),
  to assign a policy, scope a notification rule or filter a dashboard.
- Alerts sent to an email, webhook, ServiceNow, Slack, SNMP or log file outbound instance when they are new,
  updated or cancelled (`install/notification_rules.py`).
- A diagnostics script for support requests (`install/diagnostics.py`), and troubleshooting in
  [docs/OPERATIONS.md](docs/OPERATIONS.md#troubleshooting).
- Replication flows, last-seen time and onboarding status of each location, as on the Location Manager page of
  NSX, from the flow details of the Global Manager. The call of 1.13, which is not in the public NSX API
  reference, is kept only as a fallback ([docs/OPERATIONS.md](docs/OPERATIONS.md#nsx-calls-and-their-fallbacks)).
- The federation alarms of a Local Manager that the built-in NSX integration monitors are left to that
  integration, so no alert is raised twice.
- Four custom groups, five dashboards (Federation Overview, Location Matrix, Switchover Readiness, Inter-site
  Connectivity, Stretched Objects), thirteen list views, two reports (health, availability) and an inventory
  tree.
- Optional links from edge nodes and edge clusters to the objects of the built-in NSX integration.

The account takes one or two Global Manager addresses and one credential. That credential can hold another user
name and password for the second Global Manager, for the Local Managers and for chosen locations
([docs/OPERATIONS.md](docs/OPERATIONS.md#credentials-per-manager)). The pack discovers the Local Managers
from the Global Manager and checks them against the certificate thumbprint the Global Manager holds for each.
With certificate trust `ca`, a certificate signed by a trusted CA and valid for the address is trusted too. A
read-only NSX account is enough; the built-in `audit` account was tested.

## Layout

| Path | Content |
| --- | --- |
| `pack/` | The SDK project: `app/adapter.py` (object model, collection, events), `app/nsxclient.py` (read-only NSX client), `content/` (alerts, dashboards, views, reports, custom groups, traversal spec) |
| `tools/gen_*.py` | Generators for the content, the icons and the feature list. They read the object model from `adapter.py` and write into `pack/content`, `pack/conf/images`, `docs/FEATURES.md` and `docs/FEATURES.fr.md` |
| `tools/localrun.py` | Runs a collection against live NSX managers without VCF Operations |
| `tools/test_gaps.py` | The same run with chosen NSX calls made to fail, to check that their data is reported as unknown |
| `tools/compare_runs.py` | Compares two `localrun.py` outputs (text or JSON) and lists every value that differs |
| `tools/record_fixture.py` | Records the answers of the calls 1.14.0 adds from a live NSX, anonymised like `tests/fixtures/federation.json` |
| `tools/repack.py` | Rewrites the registry address inside a built `.pak` |
| `tools/image_lock.sh` | Writes `pack/image-requirements.txt`, the Python packages of a built adapter image, which CI audits |
| `tools/schemas/` | The SDK schema files for alert definitions and traversal specs. They must stay out of `pack/content` (see the blog) |
| `tooling/Dockerfile` | An image with the SDK tools (`mp-init`, `mp-test`, `mp-build`) |
| `install/` | Scripts for the scripted install of an unsigned pack (with the checksum check of `verify_pak.sh`, and an optional signature check), the per-federation groups, the notification rule and the diagnostics |
| `tests/` | Test suite with a mock NSX (an anonymised recording of a small federation). `test_alerts_fire.py` injects one fault at a time and checks, with the offline evaluator `alert_engine.py`, that each alert definition fires on its object (85 of 87; the other two use dynamic thresholds only, which VCF Operations learns from history) |
| `docs/FEATURES.md`, `docs/FEATURES.fr.md` | Every object type, metric, property and alert of the pack, in English and in French (generated) |
| `docs/INSTALL.md` | Install guide: checklist and the commands for each step, with the machine they run on ([French](docs/INSTALL.fr.md)) |
| `tools/gen_diagrams.py` | Draws the diagrams of the install guides and of the release guide into `docs/img`, in English and French |
| `tools/gen_quick_diagram.py` | Draws the network diagram of `docs/INSTALL-QUICK.md` (`docs/img/quick-install-flows.svg` and its French version) |
| `tools/gen_concept_diagram.py` | Draws the concept diagram of `docs/INSTALL-QUICK.md` (`docs/img/quick-install-concept.svg` and its French version) |
| `docs/INSTALL-QUICK.md` | Quick install once the images are in the organisation's Artifactory: pack, cloud proxy, install, account ([French](docs/INSTALL-QUICK.fr.md)) |
| `docs/INSTALL-RUNBOOK.html` | The install from JFrog Artifactory as one HTML page to open in a browser: it fills the names of the site into every command, with a done box per step, and loads nothing from the network ([French](docs/INSTALL-RUNBOOK.fr.html)) |
| `docs/INSTALL-ENTERPRISE.md` | Enterprise install through JFrog Artifactory and Docker Hub: pull, scan, promote, install, with an optional signature check ([French](docs/INSTALL-ENTERPRISE.fr.md)) |
| `docs/OPERATIONS.md` | Account settings, certificate trust, sizing, alert behaviour, groups, notifications, troubleshooting, upgrade |
| `docs/BETA-LAB.md` | The lab test of 1.14.0 (as the beta 1.14.0-beta.1): checklist, findings, and the rollback to 1.13.x |
| `docs/RELEASE.md` | Maintainer guide: the release workflow (tag, build, keyless signatures, ghcr.io and Docker Hub), the manual fallback, and what to do if the signing key is lost |
| `pak-image/` | The image that carries the `.pak` and `repack.py` on `ghcr.io` and Docker Hub, and its Docker Hub description |
| `SECURITY.md`, `CHANGELOG.md` | How to report a vulnerability, what the pack can do, supply chain; the changes of each release |
| `SUPPORT.md`, `CONTRIBUTING.md` | The support model and what was tested; how to report a bug and run the checks of CI |

## Build

The build needs Docker and an image registry the cloud proxy can reach over HTTPS. The commands come from
[docs/INSTALL.md](docs/INSTALL.md), which also sets up that registry on the build host (step 2). They carry
`sudo`, so the build user does not have to be in the `docker` group.

The addresses and the passwords are read from one settings file, `~/fedmp.env`, made from
[install/fedmp.env.example](install/fedmp.env.example) (install guide, step 1).

```bash
set -a; source ~/fedmp.env; set +a
sudo docker build -t fedmp-tooling tooling

# regenerate the content after a change to the object model
for g in alerts dashboards groups views features; do python3 tools/gen_$g.py; done

# test a collection without VCF Operations
sudo --preserve-env=GM_HOSTS,NSX_USER,NSX_PASSWORD docker run --rm --network host -v $PWD:/work \
  -e GM_HOSTS -e NSX_USER -e NSX_PASSWORD fedmp-tooling python tools/localrun.py

# build the pack and push the adapter image to the registry on the build host
sudo docker run --rm --network host -u $(id -u):$(getent group docker | cut -d: -f3) -e HOME=$PWD/.sdkhome \
  -v /var/run/docker.sock:/var/run/docker.sock -v $(which docker):/usr/bin/docker -v $PWD:$PWD -w $PWD/pack \
  fedmp-tooling mp-build --no-ttl -r localhost:5000/nsxfederation --registry-username lab --registry-password lab

# write the address the cloud proxy uses into the pack
python3 tools/repack.py pack/build/NSXFederation_$VERSION.pak $IP:5000 nsxfederation
```

The registry of the install guide has no login. `mp-build` still asks for a user and a password, and any value
works. When the registry is given as `host:port` without a domain, `mp-build` writes Docker Hub into the pack;
`tools/repack.py <pak> <host:port> <repository>` corrects it. With an existing Harbor registry, follow
[Variant: an existing Harbor registry](docs/INSTALL.md#variant-an-existing-harbor-registry) in the install guide.

After a change to the Dockerfile or to `pack/adapter_requirements.txt`, run `tools/image_lock.sh <built image>` and
commit `pack/image-requirements.txt`: CI checks those packages for known vulnerabilities (see
[SECURITY.md](SECURITY.md)).

## Install

[docs/INSTALL.md](docs/INSTALL.md) (French: [docs/INSTALL.fr.md](docs/INSTALL.fr.md)) gives each step with the
machine its commands run on.

The pack can be installed in three ways:

- **Option A, download the released pack.** The `.pak` on the
  [releases page](https://github.com/sorinplaton/vcf-ops-nsx-federation-mp/releases/latest) pulls its adapter
  image from `ghcr.io/sorinplaton/nsxfederation`. This option needs no build and no registry of your own, but
  the cloud proxy must reach `ghcr.io` and `pkg-containers.githubusercontent.com` on TCP 443. The image can also
  be mirrored to an internal registry without a build.
- **Enterprise, through Artifactory.** The pack and the adapter image are also on Docker Hub
  (`sorinplaton/nsxfederation-pak`, `sorinplaton/nsxfederation`). An organisation pulls them through its
  Artifactory, verifies, scans and promotes them by digest, and installs from there:
  [docs/INSTALL-ENTERPRISE.md](docs/INSTALL-ENTERPRISE.md).
- **Option B, build your own.** Build the pack and push the image to a registry the cloud proxy trusts. This
  option is for a cloud proxy without internet access, or for a site whose policy requires an internal registry.

Releases are built by a GitHub workflow from a Git tag and signed keyless with Sigstore: the signature names this
repository, the release workflow and the tag. Each release also carries SLSA build provenance and a signed SBOM of
the adapter image. The install needs only the checksum of the pack. Checking the signatures is optional and needs
cosign: [docs/INSTALL.md](docs/INSTALL.md#optional-check-the-signatures) shows how, and
[SECURITY.md](SECURITY.md#supply-chain) describes the checks. From 1.14.2 releases are signed keyless only;
`cosign.pub`, kept at the tag `v1.14.1`, serves the releases up to 1.14.1.

The pack is not signed by Broadcom, so VCF Operations 9 refuses it until "Allow unsigned PAK installation" is
turned on (Broadcom KB 415279: in the admin console; also through CaSA, the cluster administration API of VCF
Operations that the admin console runs on, [docs/INSTALL.md](docs/INSTALL.md#scripted)). The cloud proxy must also
trust the certificate of the registry. Part 2 of the blog shows both steps with screenshots.

The manual install is recommended for production: turn the setting on, upload the `.pak` under Administration,
Integrations, Repository with "Ignore the PAK file signature checking", then turn the setting off.

The upload itself is always done in the UI: the CaSA upload API of VCF Operations refuses a pack without a Broadcom
signature even while the setting is on (tested on 9.1.2). `install/install_unsigned.sh` does everything around that
step, with Python `requests` and the local `admin` account, and no browser: it checks the checksum of the pack
(and, with `FEDMP_VERIFY=1`, the optional signature check), turns the setting on through the CaSA API, waits while
you upload the pack in the UI, turns the setting off again however it ends, stops and starts the NSX Federation
accounts, and deletes the definitions an older version left behind:

```bash
export OPS_HOST=<vcf-operations-fqdn> OPS_PW=<admin password>
# the pack is checked against FEDMP_PAK_SHA256, or else against a <pack>.sha256 or SHA256SUMS file next to it
export FEDMP_PAK_SHA256=$(sha256sum pack/build/NSXFederation_<version>.pak | cut -d' ' -f1)
install/install_unsigned.sh pack/build/NSXFederation_<version>.pak   # then upload the file in the UI as it says
```

After an install, the account must be stopped and started: VCF Operations starts it before the cloud proxy has
loaded the new adapter and leaves it FAILED (`install_unsigned.sh` does it; after an install by hand, do it in
Administration, Integrations, Accounts).

## Tested with

The pack was tested in a lab with NSX 9.1.1 (two Global Managers, active and standby, and two locations), VCF
Operations 9.1.1.0 and 9.1.2.0 and Integration SDK 1.3.1 (the PyPI release). Both bases of the adapter image,
Debian 12 and Wolfi, were installed and collected there. For 1.14.0, four faults were made in the lab with the
pack installed in VCF Operations 9.1.2 (an unreachable Global Manager, a call budget too small, a Tier-0 BGP
neighbor down, an edge in maintenance mode for the inter-site BGP sessions), and each alert opened on its object
and cancelled ([docs/BETA-LAB.md](docs/BETA-LAB.md#findings-of-the-lab-run-2026-11-28-nsx-911-vcf-operations-912));
most other alert definitions have never fired in the lab, because the lab has none of those faults. Offline, the
test suite injects them one at a time and 85 of the 87 alert definitions fire
([docs/OPERATIONS.md](docs/OPERATIONS.md#tests)). Other versions of NSX or VCF Operations have not been tested.

In December 2026 the 1.14.3 build, whose content release 1.14.4 carries, was installed through the lab Artifactory
on a collector group of two cloud proxies (VCF Operations 9.1.2). After the shutdown of the member that ran the
account, the other member collected 649 seconds later from the image it already held, and the account moved back
when the first member returned. The active Global Manager was powered off during these runs (first both Global
Managers, then only the active one), so they show the degraded mode and its alerts, which were open on the
federation object, not a complete collection. Releases 1.14.4 and 1.15.1 themselves have not been installed in the lab.
[SUPPORT.md](SUPPORT.md#what-was-tested-with-what) lists what was tested and what was not.

## Support

There is no SLA, and Broadcom support does not cover this pack. [SUPPORT.md](SUPPORT.md) says which releases get
fixes, what was tested with which versions, and what to expect. Report bugs and ask questions in the
[GitHub issues](https://github.com/sorinplaton/vcf-ops-nsx-federation-mp/issues), with the output of
`install/diagnostics.py`. Report a vulnerability privately, as [SECURITY.md](SECURITY.md) describes. Known
findings of the adapter image without a fixed version are listed in SECURITY.md and in the Trivy report of each
release. [CONTRIBUTING.md](CONTRIBUTING.md) says how to report a bug usefully and how to run the checks of CI
before a pull request.

## Licence

MIT, see [LICENSE](LICENSE). The files under `pack/conf` and `tools/schemas` come from the Integration SDK
project template.
