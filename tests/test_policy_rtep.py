"""1.14.0: the inter-site (RTEP) data from the Policy API with the Manager API as the fallback, and the replication of
each location from the flow details with the replication status call as the fallback.

TEMPORARY DATA: the Policy and flow-details answers come from tests/fixtures/policy_rtep_temporary.json, which is
built from the example responses of the NSX 9.1.0 API reference, not recorded. Step 2 of docs/BETA-LAB.md replaces
it with tests/fixtures/policy_rtep_recorded.json, recorded in the lab with tools/record_fixture.py: these tests read
that file when it exists, find the IDs they need in it, and take their expected values from the data, so that they
pass unchanged on the recording."""
import copy
import json
import os
import time

import pytest

import alert_engine
import nsxclient
from conftest import GM_HOSTS, ROOT, run
from test_alerts_fire import Clock, cycles

_RECORDED = os.path.join(ROOT, "tests", "fixtures", "policy_rtep_recorded.json")
_TEMPORARY = os.path.join(ROOT, "tests", "fixtures", "policy_rtep_temporary.json")
TEMPORARY = json.load(open(_RECORDED if os.path.exists(_RECORDED) else _TEMPORARY))
LEP = "/policy/api/v1/infra/sites/default/enforcement-points/default"
FLOWS = "/global-manager/api/v1/observability/flow-details"
GM = GM_HOSTS[0]
LM_A = "192.0.2.2"  # site-a-wld01
EC_A = "a2225e06-d12a-4b5b-868d-f4805dd57139"
EDGE_A = "0c93aefb-3c4d-45cd-4e06-3a368184f76a"  # transport node ID of edge-wld01-01a, a member of EC_A


def pnode(tn=EDGE_A, host=LM_A, ec=EC_A):
    """The Policy edge node ID of a transport node, from the Policy edge-node list of the data."""
    nodes = TEMPORARY[host][f"{LEP}/edge-clusters/{ec}/edge-nodes?page_size=500"]["results"]
    return next(n["id"] for n in nodes if n["edge_transport_node_uuid"] == tn)


def flows_of(site):
    """The flows of the flow details of the data that touch a location (by site path)."""
    return [f for f in TEMPORARY[GM][FLOWS]["flow_info"] if site in (f["cross_site_flow_info"].get("from_site_path"),
                                                                     f["cross_site_flow_info"].get("to_site_path"))
            and f.get("flow_type") in ("GM_TO_LM", "LM_TO_GM")]
D = alert_engine.defs()


@pytest.fixture
def clock(monkeypatch):
    """Cycles five minutes apart, so that rates are computed (the same as the fixture of test_adapter.py)."""
    import time
    import adapter
    now = {"now": time.time()}
    monkeypatch.setattr(adapter.time, "time", lambda: now["now"])
    return now


def policy_answers(nsx, flows=False, policy=True):
    """Add the answers of the data: the Manager inter-site answers recorded with them (a recording has them, the
    temporary data does not), the Policy RTEP answers when `policy`, and the flow details and /api/v1/sites/status of
    the Global Manager when `flows`."""
    for host, calls in TEMPORARY.items():
        if host.startswith("_"):
            continue
        for path, answer in calls.items():
            if host == GM and not flows:
                continue
            if "/remote-tep-connectivity/" in path or path.endswith("/edge-nodes?page_size=500"):
                if not policy:
                    continue
            nsx.data[host][path] = copy.deepcopy(answer)


def spy(nsx):
    """Record the paths the adapter asks for: host -> [path]."""
    seen = {}
    orig = nsx.get

    def get(client, path, params=None):
        seen.setdefault(client.host, []).append(path)
        return orig(client, path, params)
    nsx.get = get
    return seen


def manager_rtep(paths):
    return [p for p in paths if p.startswith(("/api/v1/edge-clusters/", "/api/v1/transport-nodes/")) and "/inter-site/" in p]


def policy_rtep(paths):
    return [p for p in paths if "/remote-tep-connectivity/" in p]


def empty_cache():
    for f in os.listdir(nsxclient.CACHE_DIR):
        os.remove(os.path.join(nsxclient.CACHE_DIR, f))


def comparable(r, drop=("rtep_api",)):
    """The objects of a cycle: object keys, the names of all their metrics and properties, and the values of those
    that do not move between two calls (counters, rates, call counts, durations and values computed from the wall
    clock move: two NSX answers a few seconds apart differ there), without the properties named in `drop`."""
    moves = ("collection|", "age_hours", "_minutes", "totals|", "rates|", "seconds_established", "messages_",
             "connection_drops", "clock_", "skew")
    out = {}
    for kind, objs in r.items():
        if kind.startswith("_"):
            continue
        for name, o in objs.items():
            out[(kind, name)] = (o["id"], sorted(o["m"]),
                                 {k: v for k, v in o["m"].items() if not any(x in k for x in moves)},
                                 {k: v for k, v in o["p"].items() if k not in drop and "clock_offset" not in k})
    return out


# ---- Policy RTEP API -----------------------------------------------------------------------------------------------
def test_the_policy_api_gives_the_same_objects_and_values_as_the_manager_api(nsx):
    policy_answers(nsx, policy=False)  # the Manager answers recorded with the Policy ones, when the data has them
    manager = run()
    assert all(lo["p"]["rtep_api"].startswith("Manager API") for lo in manager["location"].values())
    empty_cache()
    policy_answers(nsx)
    seen = spy(nsx)
    policy = run()
    assert all(lo["p"]["rtep_api"] == "Policy API" for lo in policy["location"].values())
    assert comparable(policy) == comparable(manager)  # same object keys, metric and property values
    lm_paths = seen[LM_A]
    assert manager_rtep(lm_paths) == [] and len(policy_rtep(lm_paths)) == 1 + 2 * 2  # cluster status, 2 nodes x 2
    assert fed(policy)["m"]["collection|data_gaps"] == 0


def test_the_policy_data_counts_on_the_tunnels_and_names_the_remote_location(nsx, clock):
    policy_answers(nsx)
    run()
    stats = nsx.data[LM_A][f"{LEP}/edge-clusters/{EC_A}/edge-nodes/{pnode()}/remote-tep-connectivity/tunnels/statistics"]
    t = stats["stats_per_site"][0]["stats_per_tunnel"][0]
    t["rx"]["total_packets"] += 1000
    t["rx"]["dropped_packets"] += 200
    clock["now"] += 300
    r = run()
    name = f"edge-wld01-01a: {t['tunnel_source_address']} -> {t['tunnel_destination_address']}"
    tunnel = r["rtep_tunnel"][name]
    assert tunnel["p"]["remote_location"] == "site-a-wld03"  # from remote_site_path, through the location list
    assert tunnel["m"]["rates|rx_dropped_per_min"] == 40.0 and tunnel["m"]["rates|rx_drop_pct"] == 20.0  # total_packets counts the dropped ones


def test_a_404_from_the_policy_api_falls_back_and_is_remembered(nsx):
    seen = spy(nsx)  # the recorded lab has no Policy RTEP answers: NSX answers 404
    r = run()
    lo = r["location"]["site-a-wld01"]
    assert lo["p"]["rtep_api"] == "Manager API (the Policy API is not on this Local Manager)"
    assert fed(r)["m"]["collection|data_gaps"] == 0 and len(r["rtep_tunnel"]) == 8
    assert len(policy_rtep(seen[LM_A])) == 1 and len(manager_rtep(seen[LM_A])) == 1 + 2 * 2
    seen.clear()
    run()  # within RTEP_API_TTL: no Policy call at all
    assert policy_rtep(seen[LM_A]) == [] and len(manager_rtep(seen[LM_A])) == 5


def test_a_failing_policy_call_falls_back_in_the_same_cycle_without_a_data_gap(nsx):
    policy_answers(nsx)
    nsx.fail = ["/remote-tep-connectivity/status"]
    seen = spy(nsx)
    r = run()
    lo = r["location"]["site-a-wld01"]
    assert lo["p"]["rtep_api"] == "Manager API (Policy call failed: HTTP 500)"
    assert fed(r)["m"]["collection|data_gaps"] == 0 and len(r["rtep_tunnel"]) == 8
    assert r["edge_node"]["edge-wld01-01a (site-a-wld01)"]["m"]["intersite|intersite_bgp_established"] == 2
    nsx.fail = []
    seen.clear()
    r = run()  # not remembered: the next cycle asks the Policy API again
    assert r["location"]["site-a-wld01"]["p"]["rtep_api"] == "Policy API" and manager_rtep(seen[LM_A]) == []


def test_a_failing_node_call_falls_back_for_that_call_only(nsx):
    policy_answers(nsx)
    nsx.fail = [f"{EC_A}/edge-nodes/{pnode()}/remote-tep-connectivity/tunnels/statistics"]
    seen = spy(nsx)
    r = run()
    lo = r["location"]["site-a-wld01"]
    assert lo["p"]["rtep_api"] == "Policy API, Manager API for 1 call(s) (Policy call failed: HTTP 500)"
    assert manager_rtep(seen[LM_A]) == [f"/api/v1/transport-nodes/{EDGE_A}/inter-site/statistics"]
    assert fed(r)["m"]["collection|data_gaps"] == 0
    assert all("totals|rx_packets" in t["m"] for n, t in r["rtep_tunnel"].items() if n.startswith("edge-wld01-01a"))


def test_members_that_cannot_be_matched_to_a_transport_node_use_the_manager_api(nsx):
    policy_answers(nsx)
    nodes = nsx.data[LM_A][f"{LEP}/edge-clusters/{EC_A}/edge-nodes?page_size=500"]
    nodes["results"] = nodes["results"][:1]  # node 1 unknown: its object key could not be kept
    baseline = comparable(run(), drop=("rtep_api",))
    lo = run()["location"]["site-a-wld01"]
    assert lo["p"]["rtep_api"] == "Manager API (Policy edge nodes not matched to transport nodes)"
    empty_cache()
    policy_answers(nsx)
    assert comparable(run()) == baseline


def test_both_apis_failing_is_a_data_gap_and_unknown_not_zero(nsx):
    policy_answers(nsx)
    nsx.fail = ["/remote-tep-connectivity/status", "/inter-site/status"]
    r = run()
    assert fed(r)["m"]["collection|data_gaps"] >= 2
    assert all("intersite|intersite_bgp_total" not in lo["m"] for lo in r["location"].values())


def test_a_policy_answer_of_another_shape_is_read_without_failing():
    import adapter
    assert adapter.policy_cluster_status({"member_status": [{"policy_edge_node_path": "/x/edge-nodes/7"}]}, {}) is None
    doc = adapter.policy_cluster_status({"overall_status": "UP", "member_status": []}, {})
    assert doc == {"overall_status": "UP", "member_status": [], "_policy_node": {}}


@pytest.mark.parametrize("alert_id", ["loc_intersite", "edge_bgp_down", "tun_bgp_down", "ec_status", "tun_drops"])
def test_the_rtep_alerts_fire_on_the_policy_data(nsx, monkeypatch, alert_id):
    policy_answers(nsx)
    status = f"{LEP}/edge-clusters/{EC_A}/remote-tep-connectivity/status"
    stats = f"{LEP}/edge-clusters/{EC_A}/edge-nodes/{pnode()}/remote-tep-connectivity/tunnels/statistics"

    def mutate(data, i):
        st = data[LM_A][status]
        if alert_id == "ec_status":
            st["overall_status"] = "DOWN"
        elif alert_id == "tun_drops":
            t = data[LM_A][stats]["stats_per_site"][0]["stats_per_tunnel"][0]
            t["rx"]["dropped_packets"] += 200 if i else 0
            t["rx"]["total_packets"] += 1000 if i else 0
        else:
            m = next(m for m in st["member_status"] if m["policy_edge_node_path"].endswith(f"/edge-nodes/{pnode()}"))
            m["established_bgp_sessions"] = 0
            for n in m["neighbor_status"]:
                n["connection_state"] = "IDLE"
    fired, last = cycles(nsx, Clock(monkeypatch), max(3, D.alerts[alert_id]["wait"]), mutate)
    assert last["location"]["site-a-wld01"]["p"]["rtep_api"] == "Policy API"
    assert alert_id in fired, sorted(fired)


# ---- replication from the flow details -----------------------------------------------------------------------------
def test_replication_comes_from_the_flow_details_when_they_cover_the_location(nsx):
    policy_answers(nsx, flows=True)
    seen = spy(nsx)
    r = run()
    import adapter
    summary = adapter.flow_summary(TEMPORARY[GM][FLOWS])
    for name, lo in r["location"].items():
        m, p = lo["m"], lo["p"]
        flows = flows_of(lo["p"]["site_path"])
        states = [(f["flow_type"], f["cross_site_flow_info"].get("status", "UNKNOWN")) for f in flows]
        assert p["replication_source"] == "flow details"
        assert p["replication_state"] == "; ".join(f"{t}: {st}" for t, st in states)
        assert m["sync|replication_flows"] == len(flows)
        assert m["sync|replication_flows_unhealthy"] == sum(1 for _, st in states if st in adapter.FLOW_BAD)
        assert m.get("sync|sync_queue_used_pct") == summary[lo["p"]["site_path"]]["queue_pct"]
        assert m.get("connectivity|gm_rtt_ms") == summary[lo["p"]["site_path"]]["rtt_ms"]
        measured = summary[lo["p"]["site_path"]]["measured_ms"]
        if measured:  # the last time the Global Manager measured the location
            assert abs(m["connectivity|gm_last_seen_minutes"] - (time.time() * 1000 - measured) / 60000.0) < 1
        else:
            assert "connectivity|gm_last_seen_minutes" not in m
    assert not [p for p in seen[GM] if p.startswith("/api/v1/federation/replication/")]
    assert fed(r)["m"]["collection|data_gaps"] == 0


def test_a_flow_in_error_fires_the_replication_alert(nsx, monkeypatch):
    policy_answers(nsx, flows=True)

    def mutate(data, i):
        for f in data[GM][FLOWS]["flow_info"]:
            if f["cross_site_flow_info"]["to_site_path"] == "/global-infra/sites/site-a-wld03":
                f["cross_site_flow_info"]["status"] = "ERROR"
    fired, last = cycles(nsx, Clock(monkeypatch), 2, mutate)
    assert "site-a-wld03" in fired.get("loc_repl", set())
    assert last["location"]["site-a-wld03"]["m"]["sync|replication_flows_unhealthy"] == sum(
        1 for f in flows_of("/global-infra/sites/site-a-wld03") if f["cross_site_flow_info"]["to_site_path"].endswith("site-a-wld03"))


def test_a_location_cut_off_from_the_global_manager_has_no_flow_that_replicates(nsx, monkeypatch):
    policy_answers(nsx, flows=True)

    def mutate(data, i):
        for rc in data[GM]["/api/v1/sites/status"]["remote_connections"]:
            if rc["site_name"] == "site-a-wld01":
                for s in rc["stubs"]:
                    s["connection_up"] = False
    fired, last = cycles(nsx, Clock(monkeypatch), 2, mutate)
    assert last["location"]["site-a-wld01"]["m"]["sync|replication_flows_unhealthy"] == len(flows_of("/global-infra/sites/site-a-wld01"))
    assert "loc_gm_down" in fired and "site-a-wld01" not in fired.get("loc_repl", set())  # the outage is the root cause


def test_a_location_the_flow_details_do_not_cover_falls_back_to_the_replication_status(nsx):
    policy_answers(nsx, flows=True)
    nsx.data[GM][FLOWS]["flow_info"] = [f for f in nsx.data[GM][FLOWS]["flow_info"]
                                        if "site-a-wld03" not in json.dumps(f)]
    r = run()
    assert r["location"]["site-a-wld01"]["p"]["replication_source"] == "flow details"
    wld03 = r["location"]["site-a-wld03"]
    assert wld03["p"]["replication_source"] == "replication status" and "connectivity|gm_last_seen_minutes" in wld03["m"]


def test_the_spelling_of_the_api_reference_example_is_read_too(nsx):
    import adapter
    flows = TEMPORARY[GM][FLOWS]["flow_info"]
    example = {"monitoring_info": [dict({k: v for k, v in f.items() if k != "queue_infos"}, queue_info=f["queue_infos"])
                                   for f in flows]}
    assert adapter.flow_summary(example) == adapter.flow_summary({"flow_info": flows})


def fed(r):
    return next(iter(r["federation"].values()))


def test_last_seen_comes_from_the_newest_latency_measurement(nsx, monkeypatch):
    import adapter
    gm, a = "/global-infra/global-managers/gm-site-a", "/global-infra/sites/site-a-wld01"
    now_ms = time.time() * 1000

    def flow(src, dst, ts):
        return {"flow_type": "GM_TO_LM", "cross_site_flow_info": {"status": "GOOD", "from_site_path": src,
                                                                  "to_site_path": dst, "latency_measured_ts": ts}}
    doc = {"flow_info": [flow(gm, a, now_ms - 10 * 60000), flow(a, gm, now_ms - 3 * 60000)]}
    assert adapter.flow_summary(doc)[a]["measured_ms"] == now_ms - 3 * 60000
    seconds = {"flow_info": [flow(gm, a, (now_ms - 3 * 60000) / 1000)]}  # a time in seconds is read as such
    assert abs(adapter.flow_summary(seconds)[a]["measured_ms"] - (now_ms - 3 * 60000)) < 1
    policy_answers(nsx, flows=True)
    nsx.data[GM][FLOWS] = doc
    m = run()["location"]["site-a-wld01"]["m"]
    assert 2.9 <= m["connectivity|gm_last_seen_minutes"] <= 3.1
