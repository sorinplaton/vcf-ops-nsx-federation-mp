# 1.14.0-beta.1: lab-only beta

This beta exists only on the branch `beta/1.14.0` and in the lab. Nothing is published:

- no `v*` tag and no GitHub release (a `v*` tag would start the release workflow, which publishes);
- no image on `ghcr.io` or Docker Hub: the adapter image goes to the registry of the lab only;
- no merge to `main`.

The pack version is `1.14.0` (`pack/manifest.txt`). `1.14.0-beta.1` is only the tag of the adapter image in the
lab registry. The pack names its image by digest, so the tag is a label for people, not something the cloud proxy
reads.

## What the beta changes

| Area | 1.13.x | 1.14.0-beta.1 |
| --- | --- | --- |
| Replication of each location | `GET /api/v1/federation/replication/gm/sites/{id}/status` on the active Global Manager, which is not in the public NSX API reference | `GET /global-manager/api/v1/observability/flow-details` (flow types, flow status, latency, queues) and the connection state of `GET /api/v1/sites/status`. The old call is made only for a location the flow details do not cover |
| Inter-site (RTEP) data | `GET /api/v1/edge-clusters/{id}/inter-site/status`, `/api/v1/transport-nodes/{id}/inter-site/bgp/summary` and `/inter-site/statistics` (Manager API) | `GET /policy/api/v1/infra/sites/default/enforcement-points/default/edge-clusters/{id}/remote-tep-connectivity/status`, `.../edge-nodes/{node}/remote-tep-connectivity/bgp/summary` and `/tunnels/statistics` (Policy API), with the Manager calls as the fallback |
| Install | Headless Chrome driving calls internal to the VCF Operations UI | CaSA API of VCF Operations (`/casa/upgrade/cluster/pak/...`), basic authentication of the local `admin` account, certificate checked |
| Unsigned-PAK setting | Switched on and off by the scripts | Switched by the administrator in the admin console (no API, KB 415279); the script stops until `FEDMP_UNSIGNED_PAK_ENABLED=1` confirms it is on |

Object keys and metric names do not change, so an upgrade keeps every object and its history. Two location
properties are new: "Replication data source" (`replication_source`: `flow details` or `replication status`) and
"API of the inter-site (RTEP) data" (`rtep_api`: `Policy API`, or `Manager API` with the reason).

How the fallback of the RTEP calls works: the Policy cluster call comes first. A 404 means the Local Manager does not
have that API; it is then asked only the Manager API for 30 minutes. Any other failure of a Policy call, or a member
of the cluster that cannot be matched to its transport node, falls back to the Manager call in the same cycle. When
the fallback answers, the data is known, so the failed Policy call is not counted in "NSX API calls without an
answer".

Two values behave differently on the new replication path:

- "Seen by the Global Manager (min ago)" (`gm_last_seen_minutes`) has no value: the flow details carry no such
  time. It keeps a value for a location that falls back to the replication status call.
- "Replication flows" counts the flows between the Global Manager and the location in the flow details
  (`GM_TO_LM`, `LM_TO_GM`), where 1.13 counted the flows of the replication status (three in the lab:
  `LM_2_GM_ONBOARD_CONFIG`, `GM_2_LM`, `LM_2_GM_NOTIFICATION`). "Replication flows in error" counts the flows whose
  status is `ERROR` or `DISCONNECTED`, and every flow of a location that `/api/v1/sites/status` shows disconnected.

## What is still temporary

`tests/fixtures/policy_rtep_temporary.json` is not a recording. It holds the answers of the new calls built from
the example responses of the NSX 9.1.0 API reference, with the values of the lab recording of 1.13
(`tests/fixtures/federation.json`). The reference's own example of the flow details does not match its schema
(`monitoring_info` and `queue_info` in the example, `flow_info` and `queue_infos` in the schema); the adapter reads
both. Step 2 below replaces this file with a recording, `tests/fixtures/policy_rtep_recorded.json`, which the tests
read when it exists.

The CaSA calls are tested against a fake: the full CaSA API guide is served only by the appliance
(`https://<VCF Operations>/casa/api-guide.html`).

## Step 1: what the branch already has

- The adapter changes above, with their fallbacks.
- Tests: every test of 1.13 passes unchanged except one (`test_flow_latency_is_kept_when_the_replication_status_
  call_fails`, which expected the flows to come from the old call), and every alert scenario fires the same alerts
  on the same objects as before, on Python 3.11 and 3.13. New tests cover the Policy path, each fallback, the flow
  details, the CaSA install and the lab tools.
- `tools/compare_runs.py`: compares two `localrun.py` outputs and lists every value that differs.
- `tools/record_fixture.py`: records the answers of the new calls from a live NSX, anonymised like
  `tests/fixtures/federation.json`.

## Step 2: the lab checklist

Run every command on the build host, from the clone, with the settings file of
[INSTALL.md](INSTALL.md#the-settings-file) (`set -a; source ~/fedmp.env; set +a`). Keep the output of each step:
it is the report of the beta.

### 2.0 Before anything

- [ ] A snapshot of VCF Operations (or a backup), so the lab can go back to the state before the beta whatever
      happens.
- [ ] Note the version of the pack (Administration, Integrations, Repository), the number of objects of the
      account (Environment, Object Browser, NSX Federation) and the open alerts of the pack.
- [ ] Record a collection of 1.13.7, the reference for the comparison of 2.3. From a clone of the tag:

```bash
git clone --branch v1.13.7 https://github.com/sorinplaton/vcf-ops-nsx-federation-mp.git ~/fedmp-1.13.7
cd ~/fedmp-1.13.7 && sudo docker build -t fedmp-tooling:1.13.7 tooling
sudo --preserve-env=GM_HOSTS,NSX_USER,NSX_PASSWORD docker run --rm --network host -v $PWD:/work \
  -e GM_HOSTS -e NSX_USER -e NSX_PASSWORD fedmp-tooling:1.13.7 python tools/localrun.py > ~/run-1.13.7.txt
```

### 2.1 Build the beta into the lab registry

The registry of the lab is the one of [INSTALL.md, step 2](INSTALL.md#2-registry-over-https) (or the Harbor variant).
Never `ghcr.io` or Docker Hub.

```bash
cd ~/vcf-ops-nsx-federation-mp && git fetch origin beta/1.14.0 && git checkout beta/1.14.0
grep '"version"' pack/manifest.txt                       # 1.14.0; VERSION=1.14.0 in ~/fedmp.env
sudo docker build -t fedmp-tooling tooling
sudo docker run --rm --network host -u $(id -u):$(getent group docker | cut -d: -f3) -e HOME=$PWD/.sdkhome \
  -v /var/run/docker.sock:/var/run/docker.sock -v $(which docker):/usr/bin/docker -v $PWD:$PWD -w $PWD/pack \
  fedmp-tooling mp-build --no-ttl -r localhost:5000/nsxfederation --registry-username lab --registry-password lab
rm -f .sdkhome/.docker/config.json
python3 tools/repack.py pack/build/NSXFederation_1.14.0.pak $IP:5000 nsxfederation
# the tag of the beta, on the image the pack names (by digest)
DIGEST=$(unzip -p pack/build/NSXFederation_1.14.0.pak adapter.zip | python3 -c 'import io,sys,zipfile
z=zipfile.ZipFile(io.BytesIO(sys.stdin.buffer.read())); c=[n for n in z.namelist() if n.endswith(".conf") and "/" not in n][0]
print([l[7:] for l in z.read(c).decode().splitlines() if l.startswith("DIGEST=")][0])')
sudo docker pull localhost:5000/nsxfederation@$DIGEST
sudo docker tag localhost:5000/nsxfederation@$DIGEST localhost:5000/nsxfederation:1.14.0-beta.1
sudo docker push localhost:5000/nsxfederation:1.14.0-beta.1
sha256sum pack/build/NSXFederation_1.14.0.pak            # keep it in the report
```

- [ ] Expected: the build ends with the `.pak`; `REGISTRY=<IP>:5000` in the pack
      ([INSTALL.md, step 3](INSTALL.md#3-build-the-pack)); the tag `1.14.0-beta.1` in
      `https://$IP:5000/v2/nsxfederation/tags/list`.

### 2.2 Run the test suite in the tooling image

```bash
sudo docker run --rm -u $(id -u):$(id -g) -v $PWD:/work -w /work fedmp-tooling python -m pytest -q tests -p no:cacheprovider
```

- [ ] Expected: every test passes.

### 2.3 Collect without VCF Operations, and compare with 1.13.7

```bash
sudo --preserve-env=GM_HOSTS,NSX_USER,NSX_PASSWORD docker run --rm --network host -u $(id -u):$(id -g) \
  -v $PWD:/work -v $HOME:/out -e GM_HOSTS -e NSX_USER -e NSX_PASSWORD -e OUT=/out/run-1.14.0.json \
  fedmp-tooling python tools/localrun.py
python3 tools/compare_runs.py ~/run-1.13.7.txt ~/run-1.14.0.json --json ~/compare-1.13.7-1.14.0.json
```

`compare_runs.py` lists every difference in three groups. `moves` are values that change between any two
collections (ages, counters, call counts, clock offsets); `added` are the two new properties; `CHECK` is everything
else. Expected in `CHECK`, and only this:

- [ ] `location ... metric connectivity|gm_last_seen_minutes: only in the first run`, for each location (the flow
      details carry no last-seen time).
- [ ] `location ... metric sync|replication_flows`: the count of the flows of the flow details (2 per location
      expected) where 1.13 counted the 3 flows of the replication status.
- [ ] `location ... property replication_state`: `GM_TO_LM: GOOD; LM_TO_GM: GOOD` where 1.13 showed
      `GM_2_LM: SYNCHRONIZING; ...`.

Anything else in `CHECK` is a finding: send it with the report. Also expected:

- [ ] in `added`: `rtep_api` = `Policy API` and `replication_source` = `flow details` on every location;
- [ ] in the output of `localrun.py`: `collection|data_gaps` 0 on the federation, and the same object count per
      kind as in `~/run-1.13.7.txt`.

Then the fallback of the RTEP calls, live: make every Policy RTEP call fail and compare with the normal run.

```bash
sudo --preserve-env=GM_HOSTS,NSX_USER,NSX_PASSWORD docker run --rm --network host -u $(id -u):$(id -g) \
  -v $PWD:/work -v $HOME:/out -e GM_HOSTS -e NSX_USER -e NSX_PASSWORD -e FAIL=/remote-tep-connectivity/ \
  -e OUT=/out/run-1.14.0-fallback.json fedmp-tooling python tools/test_gaps.py
python3 tools/compare_runs.py ~/run-1.14.0.json ~/run-1.14.0-fallback.json
```

- [ ] Expected: `CHECK` empty apart from moving values; in `added`, `rtep_api` = `Manager API (Policy call failed:
      HTTP 500)` on every location; `collection|data_gaps` 0 (the fallback answered).

### 2.4 Record the new calls and replace the temporary test data

```bash
sudo --preserve-env=GM_HOSTS,NSX_USER,NSX_PASSWORD docker run --rm --network host -u $(id -u):$(id -g) \
  -v $PWD:/work -v $HOME:/home/lab -e HOME=/home/lab -e GM_HOSTS -e NSX_USER -e NSX_PASSWORD \
  fedmp-tooling python tools/record_fixture.py
git rm tests/fixtures/policy_rtep_temporary.json
sudo docker run --rm -u $(id -u):$(id -g) -v $PWD:/work -w /work fedmp-tooling python -m pytest -q tests -p no:cacheprovider
```

`record_fixture.py` learns the pairs real -> anonymised from the calls `tests/fixtures/federation.json` already
holds, and keeps them in `~/.fedmp-anonymise-map.json` (mode 600). That file holds real values: never commit it.
It writes nothing while a real value is left in its output.

- [ ] Expected: `written: tests/fixtures/policy_rtep_recorded.json`, and every test passes on the recording.
- [ ] Read the recording before committing it: no address outside `192.0.2.x` and the NSX-internal ranges, no host
      name outside `example.test`.
- [ ] Commit `tests/fixtures/policy_rtep_recorded.json` and the removal of the temporary file on `beta/1.14.0`.

A test that fails on the recording is a finding (an answer of another shape than the API reference shows): keep
the output for the report rather than changing the test.

### 2.5 Install the beta in VCF Operations (CaSA API)

```bash
# admin console: Administrator Settings > Security Settings > Enable unsigned PAK installation
FEDMP_UNSIGNED_PAK_ENABLED=1 install/install_unsigned.sh pack/build/NSXFederation_1.14.0.pak 2>&1 | tee ~/install-1.14.0.txt
# admin console: turn the setting off again
```

- [ ] Expected: `pack signature: ...` / `NOTICE` (a build of your own has no signature), the `upload:`, `pak_id:`,
      `install:` and `status:` lines, then `completed` and exit code 0.
- [ ] Without `FEDMP_UNSIGNED_PAK_ENABLED=1`, the script stops with exit code 3 before any call to VCF Operations.
- [ ] If VCF Operations refuses a call, open `https://<VCF Operations>/casa/api-guide.html` and compare the upload,
      install and status calls with what the script sends: a missing field goes into `FEDMP_CASA_UPLOAD_FIELDS` or
      `FEDMP_CASA_INSTALL_BODY` (JSON). Report the field names, and the `status:` lines (the names of the install
      states).
- [ ] Administration, Integrations, Repository shows the NSX Federation pack in version 1.14.0. Stop and start the
      account; it reaches "Collecting".

### 2.6 In VCF Operations, after three cycles

- [ ] The same number of objects as noted in 2.0, and no object twice (an object key that changed would create a
      second object with no history).
- [ ] On each location: "API of the inter-site (RTEP) data" = `Policy API`, "Replication data source" =
      `flow details`; metrics "Replication flows", "Round-trip time to the Global Manager", "Sync queue used".
- [ ] On the edge nodes and RTEP tunnels: BGP sessions, packets, bytes, drops; rates from the fourth cycle.
- [ ] The dashboards Inter-site Connectivity and Location Matrix show the same as before the upgrade.
- [ ] No new open alert, except those of conditions that really exist in the lab.

### 2.7 Fire alerts in VCF Operations

One fault at a time, each undone before the next. Wait the cycles the alert needs (one to three) and note when it
opens and when it cancels.

| Fault | How | Expected alert |
| --- | --- | --- |
| A Global Manager the collector cannot reach | Account: add an address that does not answer to the Global Manager list | Global Manager is not reachable by the collector |
| A call budget too small | Account: call budget 50 | NSX Federation collection is partial |
| Certificates not trusted | Account: certificate trust `enforce`, without accepting the certificates | Global Manager is not reachable by the collector (untrusted certificate) |
| Inter-site BGP session down (Policy data) | In the lab, shut one inter-site BGP session of an edge, or disconnect its RTEP interface | Inter-site BGP of the location, edge node and RTEP tunnel alerts |
| Tier-0 uplink BGP neighbor down | In the lab, shut the neighbor on the physical router side | Tier-0 BGP neighbor is down |

- [ ] Each alert opens on the object named in the table and cancels when the fault is undone.
- [ ] An NSX federation alarm that opens on its own during the beta shows as its named alert ("NSX alarm: ...").

### 2.8 Signature check of the released pack

On a host with access to `tuf-repo-cdn.sigstore.dev`, `rekor.sigstore.dev`, `ghcr.io` and
`pkg-containers.githubusercontent.com`:

```bash
mkdir -p ~/verify && cd ~/verify
curl -fsSLO https://github.com/sorinplaton/vcf-ops-nsx-federation-mp/releases/download/v1.13.7/NSXFederation_1.13.0.pak
~/vcf-ops-nsx-federation-mp/install/verify_pak.sh NSXFederation_1.13.0.pak
```

- [ ] Expected (no `.sigstore.json` next to the pack): `adapter image signature: verified (ghcr.io/sorinplaton/
      nsxfederation@sha256:67c648cd...)`.

## Expected results, in short

| Check | Expected |
| --- | --- |
| Tests in the tooling image (2.2, and 2.4 on the recording) | all pass |
| `compare_runs.py` 1.13.7 against 1.14.0 (2.3) | `CHECK` holds only the three expected lines of 2.3 |
| Fallback run (2.3) | `rtep_api` names the Manager API and the reason; no data gap |
| `record_fixture.py` (2.4) | the recording is written, without a real value; tests pass on it |
| CaSA install (2.5) | `completed`, exit code 0; exit code 3 without the confirmation |
| VCF Operations (2.6) | same objects, no duplicate, new properties filled, no new alert |
| Alerts (2.7) | each fault opens its alert on its object, and the alert cancels |
| Signature check (2.8) | `adapter image signature: verified` |

## What only the lab can confirm

- That NSX 9.1.1 answers the Policy `remote-tep-connectivity` calls with the shape of the API reference, and that
  the `audit` account may read them (the reference requires the permission "read", features `policy_ep_edge` and
  `site_admin`).
- That the Policy edge-node IDs map to the transport node IDs as the edge-node list says, so that no object key
  changes.
- That the flow details cover every location, with a status per flow, so that the replication status call is not
  needed any more.
- The exact CaSA request fields, the names of the install states, and whether the upload of an unsigned pack works
  through CaSA once the setting is on.
- That the alerts fire in VCF Operations itself: the tests only evaluate the alert definitions offline.
- The signature check of the image (2.8), which the environment of the review could not reach.

## Roll back to 1.13.x

The beta keeps every object key and metric name, so a rollback keeps the objects and their history. The two new
properties stop being updated and keep their last value.

1. Get the pack of the release to go back to (`NSXFederation_1.13.0.pak` of `v1.13.7`, from the GitHub release or the
   registry of the lab), with its `.sigstore.json` for the signature check.
2. Turn "Allow unsigned PAK installation" on in the admin console.
3. Install it over 1.14.0. Its pack version (1.13.0) is lower than the installed one, so tick "Install the PAK file
   even if it is already installed" (by hand: Administration, Integrations, Repository, Add). The scripts of
   v1.13.7 also work (the clone `~/fedmp-1.13.7` of 2.0: `install/upi.sh enableUPI` then
   `install/install_unsigned.sh`; they need Google Chrome and Node.js 22, as INSTALL.md of that tag says), and they
   upload with that option. The CaSA script of 1.14.0 sends `pak_handling_advice=CLOBBER`; whether CaSA then
   accepts a lower version is to be confirmed in the lab before relying on it.
4. `install/cleanup_content.py NSXFederation_1.13.0.pak` (without `--delete` first): the content of `pack/content` of
   1.14.0 is the one of v1.13.7, byte for byte, so nothing should be listed for deletion.
5. Stop and start the account; check that it reaches "Collecting" and that the object count is the one of 2.0.
6. Turn "Allow unsigned PAK installation" off.

If the rollback fails, revert VCF Operations to the snapshot of 2.0. A rollback to a lower pack version has not been
tested yet (INSTALL-ENTERPRISE.md tested a rollback between two releases of the same pack version).

The image `localhost:5000/nsxfederation:1.14.0-beta.1` can stay in the lab registry; nothing outside the lab refers
to it.

## What to send back

The outputs of 2.1 (SHA-256), 2.2, 2.3 (`~/compare-1.13.7-1.14.0.json` and the fallback comparison), 2.4 (the test
run on the recording, and the recording itself once read), 2.5 (`~/install-1.14.0.txt`), the checks of 2.6 and 2.7,
and 2.8.
