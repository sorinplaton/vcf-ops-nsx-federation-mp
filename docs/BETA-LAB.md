# 1.14.0-beta.1: lab-only beta

This beta exists only on the branch `beta/1.14.0` and in the lab. Nothing is published:

- no `v*` tag and no GitHub release (a `v*` tag would start the release workflow, which publishes);
- no image on `ghcr.io` or Docker Hub: the adapter image goes to the registry of the lab only;
- no merge to `main`.

This file is kept as the record of the lab test of 1.14: the release 1.14.1 is this beta, with the pack icon,
licence text and minimum VCF Operations version of pull request 27 (tested on a lab build of their own), the
hardening of pull request 30, the lab recording in place of the temporary test data, and these findings in the
docs. 1.14.0 was the same without the hardening and the recording; it was published for about an hour and
withdrawn.

The pack version is `1.14.0` (`pack/manifest.txt`). `1.14.0-beta.1` is only the tag of the adapter image in the
lab registry. The pack names its image by digest, and the cloud proxy reads only the digest: the tag is a label for
people.

## What the beta changes

| Area | 1.13.x | 1.14.0-beta.1 |
| --- | --- | --- |
| Replication of each location | `GET /api/v1/federation/replication/gm/sites/{id}/status` on the active Global Manager, which is not in the public NSX API reference | `GET /global-manager/api/v1/observability/flow-details` (flow types, flow status, latency, queues) and the connection state of `GET /api/v1/sites/status`. The old call is made only for a location the flow details do not cover |
| Inter-site (RTEP) data | `GET /api/v1/edge-clusters/{id}/inter-site/status`, `/api/v1/transport-nodes/{id}/inter-site/bgp/summary` and `/inter-site/statistics` (Manager API) | `GET /policy/api/v1/infra/sites/default/enforcement-points/default/edge-clusters/{id}/remote-tep-connectivity/status`, `.../edge-nodes/{node}/remote-tep-connectivity/bgp/summary` and `/tunnels/statistics` (Policy API), with the Manager calls as the fallback |
| Install | Headless Chrome driving calls internal to the VCF Operations UI | The upload is done by the administrator in the UI (the CaSA upload API refuses an unsigned pack); `install_unsigned.sh` does every step around it, with no browser and the certificate checked |
| Unsigned-PAK setting | Switched on and off by the scripts, through the UI | Switched on and off by the script through the CaSA API (`/casa/upgrade/cluster/pak/allow_unsigned_pak`), read back each time, off again however the script ends |

CaSA (Cluster and Slice Administration) is the administration API of the VCF Operations nodes, at
`https://<VCF Operations>/casa`, the one the admin console runs on ([INSTALL.md](INSTALL.md#scripted)).

Object keys and metric names do not change, so an upgrade keeps every object and its history. Two location
properties are new: "Replication data source" (`replication_source`: `flow details` or `replication status`) and
"API of the inter-site (RTEP) data" (`rtep_api`: `Policy API`, or `Manager API` with the reason).

How the fallback of the RTEP calls works: the Policy cluster call comes first. A 404 means the Local Manager does not
have that API; it is then asked only the Manager API for 30 minutes. Any other failure of a Policy call, or a member
of the cluster that cannot be matched to its transport node, falls back to the Manager call in the same cycle. When
the fallback answers, the data is known, so the failed Policy call is not counted in "NSX API calls without an
answer".

Two values change meaning slightly on the new replication path:

- "Seen by the Global Manager (min ago)" (`gm_last_seen_minutes`) is the time since the Global Manager last measured
  the latency of the location (the newest `latency_measured_ts` of its flows), where 1.13 read `last_seen_online`
  from the replication status. It keeps that older meaning for a location that falls back to the replication status
  call.
- "Replication flows" counts the flows between the Global Manager and the location in the flow details
  (`GM_TO_LM`, `LM_TO_GM`), where 1.13 counted the flows of the replication status (three in the lab:
  `LM_2_GM_ONBOARD_CONFIG`, `GM_2_LM`, `LM_2_GM_NOTIFICATION`). "Replication flows in error" counts the flows whose
  status is `ERROR` or `DISCONNECTED`, and every flow of a location that `/api/v1/sites/status` shows disconnected.

## The test data of the new calls

`tests/fixtures/policy_rtep_recorded.json` is the recording of step 2.4, made in the lab on NSX 9.1.1 and anonymised
like `tests/fixtures/federation.json`. It replaced `policy_rtep_temporary.json`, which held answers built from the
example responses of the NSX 9.1.0 API reference and was used until the lab run. The reference's own example of the
flow details does not match its schema (`monitoring_info` and `queue_info` in the example, `flow_info` and
`queue_infos` in the schema); the adapter reads both.

The CaSA and suite API calls of the install scripts are tested against a fake; the calls themselves come from the
CaSA API guide of the appliance and were run in the lab (see "Findings of the lab run").

## Step 1: what the branch already has

- The adapter changes above, with their fallbacks.
- Tests: every test of 1.13 passes unchanged except one (`test_flow_latency_is_kept_when_the_replication_status_
  call_fails`, which expected the flows to come from the old call), and every alert scenario fires the same alerts
  on the same objects as before, on Python 3.11 and 3.13. New tests cover the Policy path, each fallback, the flow
  details, the install steps around the UI upload and the lab tools.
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
else. `CHECK` should hold these two lines per location and nothing else:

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

### 2.5 Install the beta in VCF Operations

```bash
install/install_unsigned.sh pack/build/NSXFederation_1.14.0.pak 2>&1 | tee ~/install-1.14.0.txt
```

While the script waits, upload the pack in Administration, Integrations, Repository, Add, with "Install the PAK file
even if it is already installed" and "Ignore the PAK file signature checking", and accept the agreement.

- [ ] Expected (scripts from 1.14.3): `pack checksum: ...`, `adapter image: ...`, `signatures: not checked`,
      `allow unsigned PAK installation: on`, the instructions, `installed: 1.14.0`, `allow unsigned PAK installation: off`,
      `restarted: <account>`, then exit code 0.
- [ ] The account reaches "Collecting" within two cycles of the restart.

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
| A call budget too small | Account: call budget 10 (the lab of 2026-11-28 makes fewer than 50 calls per cycle) | NSX Federation collection is partial |
| Certificates not trusted | Account: certificate trust `enforce`, without accepting the certificates | Global Manager is not reachable by the collector (untrusted certificate) |
| Inter-site BGP session down (Policy data) | In the lab, shut one inter-site BGP session of an edge, or disconnect its RTEP interface | Inter-site BGP of the location, edge node and RTEP tunnel alerts |
| Tier-0 uplink BGP neighbor down | In the lab, shut the neighbor on the physical router side, or disable it on the Tier-0 | Tier-0 BGP neighbor of a stretched gateway is down |

- [ ] Each alert opens on the object named in the table and cancels when the fault is undone.
- [ ] An NSX federation alarm that opens on its own during the beta shows as its named alert ("NSX alarm: ...").

### 2.8 Signature check of the released pack (optional)

The install does not need this check. It needs cosign, or Docker to run it, and is described in
[INSTALL.md](INSTALL.md#optional-check-the-signatures). On a host with access to `tuf-repo-cdn.sigstore.dev`,
`rekor.sigstore.dev`, `ghcr.io` and `pkg-containers.githubusercontent.com`:

```bash
mkdir -p ~/verify && cd ~/verify
curl -fsSLO https://github.com/sorinplaton/vcf-ops-nsx-federation-mp/releases/download/v1.13.7/NSXFederation_1.13.0.pak
FEDMP_VERIFY=1 ~/vcf-ops-nsx-federation-mp/install/verify_pak.sh NSXFederation_1.13.0.pak
```

- [ ] Expected (no `.sigstore.json` next to the pack): `adapter image signature: verified (ghcr.io/sorinplaton/
      nsxfederation@sha256:67c648cd...)`.

## Expected results

| Check | Expected |
| --- | --- |
| Tests in the tooling image (2.2, and 2.4 on the recording) | all pass |
| `compare_runs.py` 1.13.7 against 1.14.0 (2.3) | `CHECK` holds only the two expected lines of 2.3 per location |
| Fallback run (2.3) | `rtep_api` names the Manager API and the reason; no data gap |
| `record_fixture.py` (2.4) | the recording is written, without a real value; tests pass on it |
| Install (2.5) | `installed: 1.14.0`, the setting off again, the account restarted and collecting; exit code 0 |
| VCF Operations (2.6) | same objects, no duplicate, new properties filled, no new alert |
| Alerts (2.7) | each fault opens its alert on its object, and the alert cancels |
| Signature check (2.8, optional) | `adapter image signature: verified` |

## What only the lab could confirm

The lab run of 2026-11-28 answered each of these ("Findings of the lab run" has the details):

- NSX 9.1.1 answers the Policy `remote-tep-connectivity` calls with the shape of the API reference, and the `audit`
  account may read them (the reference requires the permission "read", features `policy_ep_edge` and `site_admin`).
- The Policy edge-node IDs map to the transport node IDs as the edge-node list says, so no object key changes.
- The flow details cover both locations of the lab, with a status per flow, so the replication status call is needed
  only as a fallback.
- The CaSA upload refuses an unsigned pack even with the setting on, so the upload stays in the UI.
- The alerts fire in VCF Operations itself for four of the five faults of 2.7. The certificate fault cannot be made
  in that lab, because its certificates are already trusted.
- The image signature check of 2.8 passes on a host that reaches Sigstore and `ghcr.io`.

## Roll back to 1.13.x

The beta keeps every object key and metric name, so a rollback keeps the objects and their history. The two new
properties stop being updated and keep their last value.

1. Get the pack of the release to go back to (`NSXFederation_1.13.0.pak` of `v1.13.7`, from the GitHub release or the
   registry of the lab), with its checksum, and its `.sigstore.json` only for the optional signature check.
2. `install/install_unsigned.sh NSXFederation_1.13.0.pak` from the beta clone, and upload that file in the UI while it
   waits, ticking "Install the PAK file even if it is already installed" (its pack version, 1.13.0, is lower than the
   installed one) and "Ignore the PAK file signature checking". The script switches the setting on and off, sees
   1.13.0 installed, and stops and starts the account.
3. `install/cleanup_content.py NSXFederation_1.13.0.pak` (without `--delete` first): the content of `pack/content` of
   1.14.0 is the one of v1.13.7, byte for byte, so nothing should be listed for deletion.
4. Check that the account reaches "Collecting" and that the objects are the ones of 2.0.

If the rollback fails, revert VCF Operations to the snapshot of 2.0, if one was taken. The move to a lower pack
version was done twice in the lab run, from a 1.14.0 build to 1.13.7 by hand and from 1.14.0-beta.1 to 1.13.7 with
these steps, and kept every object.

The image `localhost:5000/nsxfederation:1.14.0-beta.1` can stay in the lab registry; nothing outside the lab refers
to it.

## Findings of the lab run (2026-11-28, NSX 9.1.1, VCF Operations 9.1.2)

- Phase 1 (read-only) passed: the Policy `remote-tep-connectivity` calls answer on NSX 9.1.1 with the shape of the
  API reference and the `audit` account reads them; the Policy edge nodes map to the transport nodes (76 objects in
  1.13.7 and 1.14.0, same keys); the flow details cover both locations; `compare_runs.py` shows only the three
  expected differences (two since commit 36db51d, which takes "Seen by the Global Manager" from the flow details);
  the fallback run, with every Policy call failing, gives the same data and no data gap; every test passes on the
  recording that replaces the temporary test data.
- "Allow unsigned PAK installation" has an API: `GET` and `POST /casa/upgrade/cluster/pak/allow_unsigned_pak`, with
  `{"action": "ENABLE"}` or `{"action": "DISABLE"}` (CaSA API guide of the appliance). KB 415279 shows only the admin
  console.
- The CaSA upload (`POST /casa/upgrade/cluster/pak/reserved/operation/upload`) refuses a pack without a Broadcom
  signature even with that setting on: HTTP 500, `pak_manager.pakfile.no_signature`, "missing required signature
  files signature.mf and signature.cert". The upload is therefore done in the UI.
- After a pack install, VCF Operations starts the account before the cloud proxy has loaded the new adapter
  (`Unknown adapter type is specified in collector configuration. (Type = NSXFederation)`), leaves it FAILED and does
  not retry. A stop and start of the account fixes it at once: it is required after every install.
- VCF Operations reports the new version of a pack a few minutes before its install has fully finished, and refuses
  to switch "Allow unsigned PAK installation" until then (HTTP 412, "Cluster is in PAK installing state"). The first
  live run of `install_unsigned.sh` stopped there, before the account restart; the switch-off now retries on 412, and
  the restart and the clean-up run once the install is seen.
- The lab was on a 1.14.0 development build, not on 1.13.7. Installing the v1.13.7 release over it by hand (a lower
  pack version) kept every object: 98 in total, 77 live and 21 stale from before 1.9.0, no duplicate.

### Phase 2 (VCF Operations)

| Step | Result |
| --- | --- |
| 2.1 Build into the lab registry | Passed. Pack SHA-256 `a70b7ecb…881da8`, image tagged `1.14.0-beta.1` in the lab registry only |
| 2.5 Install with `install_unsigned.sh` | Passed after commit 1179528 (the HTTP 412 above): setting on, UI upload, `installed: 1.14.0`, setting off, account restarted |
| 2.6 After three cycles | Passed: the same 77 live objects, no duplicate, both new properties filled (`Policy API`, `flow details`), the same five open alerts as before the upgrade |
| "Seen by the Global Manager" on the new path | Passed: 0.0 and 0.1 min on the two locations, no data gap |
| 2.7 Fault 1, a Global Manager that does not answer | Passed: the alert opened on the Global Manager and cancelled once the address was removed |
| 2.7 Fault 2, call budget | Passed at budget 10 (opened 18:59, cancelled 19:04 after the undo). At budget 50 nothing fires: this lab makes fewer calls than that per cycle |
| 2.7 Fault 3, certificate trust `enforce` | Not run: the certificates of the lab are already trusted, so `enforce` changes nothing. The offline test covers it |
| 2.7 Fault 5, Tier-0 BGP neighbor down | Passed: neighbor `10.1.6.1` of the Tier-0 of one location disabled through the NSX API; the alert opened after 8.5 min and cancelled after the neighbor was restored from its saved copy |
| 2.7 Fault 4, inter-site BGP down | Passed, with lab problems: one edge put in NSX maintenance mode (NSX has no setting to shut one inter-site session). The inter-site alerts of the location, the edge node and its RTEP tunnels opened, and all cancelled by 22:15 |
| 2.8 Signature check of the v1.13.7 pack | Passed: `adapter image signature: verified` |
| Rollback to 1.13.7 with `install_unsigned.sh` | Passed: both signatures of v1.13.7 verified, `installed: 1.13.0`, seven HTTP 412 answers then the setting off, account restarted and collecting, 0 orphan definitions, exit code 0. After three cycles, the same 98 object IDs as in 2.0 (77 live, 21 stale), which keeps the history; the account settings and the five open alerts are also unchanged |

The problems of fault 4 came from the lab. NSX reported the maintenance-mode change as failed (error 8804) although
the edge entered it, and the edge took 14 minutes to recover once taken out. The edges of that location are SMALL
(2 vCPU) on hosts at 77 to 100% CPU, with 15 to 30% CPU ready, which also explains BGP flaps seen earlier that day.
CPU reservations were then set on the four Tier-0 edges of the lab. On a lab this loaded, an alert that depends on BGP
timing can open later than the table of 2.7 suggests.

## What to send back

The outputs of 2.1 (SHA-256), 2.2, 2.3 (`~/compare-1.13.7-1.14.0.json` and the fallback comparison), 2.4 (the test
run on the recording, and the recording itself once read), 2.5 (`~/install-1.14.0.txt`), the checks of 2.6 and 2.7,
and 2.8.
