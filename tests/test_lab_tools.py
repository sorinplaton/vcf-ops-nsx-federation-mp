"""tools/compare_runs.py and tools/record_fixture.py, on the mock NSX."""
import copy
import importlib.util
import json
import os

from conftest import ROOT
from test_policy_rtep import empty_cache, policy_answers


def tool(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, "tools", f"{name}.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def collect_json():
    """The JSON localrun.py writes with OUT=<file>: the result of collect()."""
    import adapter
    from conftest import GM_HOSTS
    from aria.ops.adapter_instance import AdapterInstance
    ids = {"gm_hosts": ",".join(GM_HOSTS), "certificate_trust": "report"}
    ai = AdapterInstance({
        "adapter_key": {"adapter_kind": "NSXFederation", "object_kind": "NSXFederation_adapter_instance", "name": "t",
                        "identifiers": [{"key": k, "value": v, "is_part_of_uniqueness": True} for k, v in ids.items()]},
        "credential_config": {"credential_key": "nsx_credential", "credential_fields": [
            {"key": "username", "value": "audit"}, {"key": "password", "value": "x"}]}})
    return adapter.collect(ai).get_json()


def as_text(doc):
    """The text localrun.py prints for the same result."""
    lines = []
    for o in doc["result"]:
        m = {x["key"]: x.get("numberValue") for x in o.get("metrics", [])}
        p = {x["key"]: x.get("stringValue", x.get("numberValue")) for x in o.get("properties", [])}
        lines += [f"\n[{o['key']['objectKind']}] {o['key']['name']}", f"  metrics: {m}", f"  props: {p}"]
        lines += [f"  EVENT {e.get('criticality')} {e.get('message')}" for e in o.get("events", [])]
    return "\n".join(lines)


def test_the_text_and_the_json_of_localrun_read_the_same(nsx, tmp_path):
    cr = tool("compare_runs")
    doc = collect_json()
    (tmp_path / "a.json").write_text(json.dumps(doc))
    (tmp_path / "a.txt").write_text("definition ok: 16 object types\n" + as_text(doc))
    assert cr.load(str(tmp_path / "a.json")) == cr.load(str(tmp_path / "a.txt"))


def test_the_manager_and_the_policy_runs_differ_only_by_what_1_14_adds(nsx, tmp_path_factory, capsys):
    cr = tool("compare_runs")
    tmp_path = tmp_path_factory.mktemp("runs")  # not the tmp_path of the mock, whose cache empty_cache() empties
    (tmp_path / "manager.json").write_text(json.dumps(collect_json()))
    empty_cache()
    policy_answers(nsx)
    (tmp_path / "policy.json").write_text(json.dumps(collect_json()))
    assert cr.main(["compare_runs.py", str(tmp_path / "manager.json"), str(tmp_path / "policy.json")]) == 0
    out = capsys.readouterr().out
    assert "== CHECK: 0" in out and "rtep_api: 'Manager API (the Policy API is not on this Local Manager)' -> 'Policy API'" in out


def test_a_value_or_an_object_that_differs_is_a_finding(nsx, tmp_path, capsys):
    cr = tool("compare_runs")
    doc = collect_json()
    changed = copy.deepcopy(doc)
    edge = next(o for o in changed["result"] if o["key"]["objectKind"] == "edge_node")
    next(x for x in edge["metrics"] if x["key"] == "intersite|intersite_bgp_established")["numberValue"] = 0
    lo = next(o for o in changed["result"] if o["key"]["objectKind"] == "location")
    lo["metrics"] = [x for x in lo["metrics"] if x["key"] != "connectivity|gm_last_seen_minutes"]
    changed["result"] = [o for o in changed["result"] if o["key"]["objectKind"] != "segment"]
    (tmp_path / "a.json").write_text(json.dumps(doc))
    (tmp_path / "b.json").write_text(json.dumps(changed))
    assert cr.main(["compare_runs.py", str(tmp_path / "a.json"), str(tmp_path / "b.json")]) == 1
    out = capsys.readouterr().out
    assert "intersite|intersite_bgp_established: 2.0 -> 0" in out
    assert "connectivity|gm_last_seen_minutes: only in the first run" in out  # a key one run lacks is never "moves"
    assert "segment 'fed-stretched': object only in the first run" in out


def test_record_fixture_reproduces_the_anonymised_answers_and_leaks_nothing(nsx, tmp_path_factory, monkeypatch):
    """A lab made from the fixture with "real" values (other addresses, another domain, other UUIDs) is recorded:
    the recorder must learn the pairs from the calls the fixture holds and give back exactly the answers of
    tests/fixtures/federation.json and of the Policy data, with no real value left."""
    import re
    from conftest import FIXTURE, GM_HOSTS
    from test_policy_rtep import TEMPORARY
    uuid = re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b")

    def real(s):  # the "real" value of an anonymised one
        s = uuid.sub(lambda m: m.group(0)[::-1].replace("-", "")[:8] + m.group(0)[8:], s)
        s = re.sub(r"\b192\.0\.2\.(\d+)\b", r"10.20.30.\1", s)
        return s.replace("example.test", "corp.lab")

    def walk(x):
        if isinstance(x, dict):
            return {real(k): walk(v) for k, v in x.items()}
        if isinstance(x, list):
            return [walk(v) for v in x]
        return real(x) if isinstance(x, str) else x
    world = copy.deepcopy(FIXTURE)
    for host, calls in TEMPORARY.items():
        if not host.startswith("_"):
            world.setdefault(host, {}).update(copy.deepcopy(calls))
    nsx.data = walk(world)
    out_dir = tmp_path_factory.mktemp("recording")
    # A recording from the lab can hold values that federation.json never had (a new neighbor address, a new ID):
    # the recorder cannot learn those from the fixture, it takes them from the map that the first recording wrote.
    # Give it that map, as the lab has it.
    fixture_text = json.dumps(FIXTURE)
    tokens = set(re.findall(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b|\b192\.0\.2\.\d+\b",
                            json.dumps({h: c for h, c in TEMPORARY.items() if not h.startswith("_")})))
    (out_dir / "map.json").write_text(json.dumps({real(t): t for t in tokens if t not in fixture_text}))
    monkeypatch.setenv("GM_HOSTS", ",".join(real(h) for h in GM_HOSTS))
    monkeypatch.setenv("NSX_PASSWORD", "x")
    monkeypatch.setenv("OUT", str(out_dir / "recorded.json"))
    monkeypatch.setenv("MAP", str(out_dir / "map.json"))
    assert tool("record_fixture").main() == 0
    text = (out_dir / "recorded.json").read_text()
    assert "10.20.30." not in text and "corp.lab" not in text
    recorded = json.loads(text)
    assert set(h for h in recorded if not h.startswith("_")) == {"192.0.2.2", "192.0.2.4", "192.0.2.6"}
    answers = 0
    for host, calls in recorded.items():
        if host.startswith("_"):
            continue
        for path, answer in calls.items():
            expected = world[host][path] if path in world[host] else world[host][path.split("?")[0]]
            assert answer == expected, path
            answers += 1
    assert answers == 2 + 2 * (1 + 1 + 1 + 2 * 4)  # GM: flows, sites/status; per LM: Policy and Manager calls
    assert oct(os.stat(out_dir / "map.json").st_mode)[-3:] == "600"


def test_record_fixture_skips_a_manager_that_does_not_answer(nsx, tmp_path_factory, monkeypatch, capsys):
    import nsxclient
    from conftest import GM_HOSTS

    def cert(host, port=443, timeout=10.0):
        if host == "192.0.2.6":
            raise ConnectionRefusedError(111, "Connection refused")
        return "f" * 64
    monkeypatch.setattr(nsxclient, "server_cert_sha256", cert)
    out_dir = tmp_path_factory.mktemp("recording")
    monkeypatch.setenv("GM_HOSTS", ",".join(GM_HOSTS))
    monkeypatch.setenv("NSX_PASSWORD", "x")
    monkeypatch.setenv("OUT", str(out_dir / "recorded.json"))
    monkeypatch.setenv("MAP", str(out_dir / "map.json"))
    assert tool("record_fixture").main() == 0
    recorded = json.loads((out_dir / "recorded.json").read_text())
    assert "192.0.2.2" in recorded and "192.0.2.6" not in recorded
    assert "192.0.2.6 (site-a-wld03): not reachable, not recorded" in capsys.readouterr().err


def test_compare_runs_writes_its_report_with_json(nsx, tmp_path):
    cr = tool("compare_runs")
    (tmp_path / "a.json").write_text(json.dumps(collect_json()))
    assert cr.main(["compare_runs.py", str(tmp_path / "a.json"), str(tmp_path / "a.json"), "--json", str(tmp_path / "r.json")]) == 0
    assert json.loads((tmp_path / "r.json").read_text()) == {"moves": [], "added": [], "CHECK": []}
    assert cr.main(["compare_runs.py", str(tmp_path / "a.json"), str(tmp_path / "a.json"), "--json"]) == 2
