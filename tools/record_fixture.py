"""Record, from a live NSX federation, the answers of the calls that 1.14.0 adds, anonymised the way
tests/fixtures/federation.json is, as tests/fixtures/policy_rtep_recorded.json, the data of tests/test_policy_rtep.py.

Run it like tools/localrun.py (in the tooling image, from the repository root, read-only account is enough):
  docker run --rm --network host -v $PWD:/work -e GM_HOSTS=gm1.example.com,gm2.example.com \\
      -e NSX_USER=audit -e NSX_PASSWORD=... fedmp-tooling python tools/record_fixture.py

Optional: LM_USER and LM_PASSWORD (Local Managers), LM_OVERRIDES (name=address;...), OUT (default
tests/fixtures/policy_rtep_recorded.json), MAP (default ~/.fedmp-anonymise-map.json).

What it records, for every location:
  Policy API: the edge clusters, and for each one .../remote-tep-connectivity/status and .../edge-nodes; for each
  Policy edge node .../remote-tep-connectivity/bgp/summary and .../tunnels/statistics;
  Manager API, at the same time, the calls they replace (/api/v1/edge-clusters/{id}/inter-site/status,
  /api/v1/transport-nodes/{id}/inter-site/bgp/summary and /inter-site/statistics), so that a test compares both
  APIs on the same moment;
and, on the active Global Manager, observability/flow-details and /api/v1/sites/status.

How it anonymises, like tests/fixtures/federation.json: object names are kept (the lab names); IPv4 addresses
(except 0.0.0.0, 127/8, 169.254/16 and 100.64/10, which NSX uses inside) become 192.0.2.x; host names become
<first label>.example.test; UUIDs and 64-hex thumbprints become random values of the same form; e-mail addresses
become user@example.test; PEM certificates are dropped. The pairs real -> anonymised are learnt first from the calls
that tests/fixtures/federation.json already holds (records matched by name, values paired at the same place), so
that the IDs and addresses of the recording are the ones the tests use. They are kept in MAP (mode 600) for the next
recording. MAP holds the real values: never commit it.

Before writing, every real value of the map is searched in the output: the file is written only if none is left.
Exit code 0 when the recording was written.
"""
import ipaddress
import json
import os
import random
import re
import sys
from typing import Any, Dict, List

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "pack", "app"))
from nsxclient import NsxClient  # noqa: E402

FIXTURE = os.path.join(ROOT, "tests", "fixtures", "federation.json")
LEP = "/policy/api/v1/infra/sites/default/enforcement-points/default"
GI = "/global-manager/api/v1/global-infra"
FLOWS = "/global-manager/api/v1/observability/flow-details"
UUID = re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b")
HEX64 = re.compile(r"\b[0-9a-fA-F]{64}\b")
IPV4 = re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PEM = re.compile(r"-----BEGIN [A-Z ]+-----.*?-----END [A-Z ]+-----", re.S)
KEEP_NETS = [ipaddress.ip_network(n) for n in ("0.0.0.0/32", "127.0.0.0/8", "169.254.0.0/16", "100.64.0.0/10",
                                                "192.0.2.0/24")]
NAME_KEYS = ("display_name", "name", "node_display_name", "site_name", "edge_cluster_name")


class Anonymiser:
    def __init__(self, pairs: Dict[str, str], domains: List[str]) -> None:
        self.pairs = dict(pairs)  # real -> anonymised
        self.domains = sorted(set(d.lower() for d in domains if d), key=len, reverse=True)  # real DNS domains
        used = set(self.pairs.values())
        self.free_ips = [f"192.0.2.{i}" for i in range(1, 255) if f"192.0.2.{i}" not in used]
        self.rng = random.Random()

    def _new_uuid(self) -> str:
        h = "%032x" % self.rng.getrandbits(128)
        return f"{h[:8]}-{h[8:12]}-{h[12:16]}-{h[16:20]}-{h[20:]}"

    def ip(self, value: str) -> str:
        try:
            addr = ipaddress.ip_address(value)
        except ValueError:
            return value
        if any(addr in n for n in KEEP_NETS):
            return value
        if value not in self.pairs:
            if not self.free_ips:
                raise SystemExit("more than 254 addresses to anonymise")
            self.pairs[value] = self.free_ips.pop(0)
        return self.pairs[value]

    def text(self, s: str) -> str:
        if s in self.pairs:
            return self.pairs[s]
        s = PEM.sub("<certificate removed>", s)
        s = EMAIL.sub("user@example.test", s)
        s = UUID.sub(lambda m: self.pairs.setdefault(m.group(0).lower(), self.pairs.get(m.group(0), self._new_uuid())), s)
        s = HEX64.sub(lambda m: self.pairs.setdefault(m.group(0).lower(), "%064x" % self.rng.getrandbits(256)), s)
        s = IPV4.sub(lambda m: self.ip(m.group(0)), s)
        for d in self.domains:  # host.real.domain -> host.example.test
            s = re.sub(r"\b([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*)\." + re.escape(d) + r"\b",
                       lambda m: m.group(1).split(".")[0] + ".example.test", s, flags=re.I)
        return s

    def walk(self, x: Any) -> Any:
        if isinstance(x, dict):
            return {self.text(k): self.walk(v) for k, v in x.items()}
        if isinstance(x, list):
            return [self.walk(v) for v in x]
        if isinstance(x, str):
            return self.text(x)
        return x


def learn(real: Any, anon: Any, pairs: Dict[str, str]) -> None:
    """Pair the strings at the same place of two answers of the same call: a real one and its anonymised fixture.
    Lists of records are matched by name when they have one, otherwise by position."""
    if isinstance(real, dict) and isinstance(anon, dict):
        for k, v in real.items():
            if k in anon:
                learn(v, anon[k], pairs)
    elif isinstance(real, list) and isinstance(anon, list):
        def name(r):
            return next((r.get(k) for k in NAME_KEYS if isinstance(r, dict) and r.get(k)), None)
        by_name = {name(a): a for a in anon if name(a)}
        for i, r in enumerate(real):
            a = by_name.get(name(r)) if name(r) else (anon[i] if i < len(anon) else None)
            if a is not None:
                learn(r, a, pairs)
    elif isinstance(real, str) and isinstance(anon, str) and real != anon:
        for rx in (UUID, HEX64, IPV4):
            r_all, a_all = rx.findall(real), rx.findall(anon)
            if r_all and len(r_all) == len(a_all):
                for r, a in zip(r_all, a_all):
                    pairs.setdefault(r.lower() if rx is not IPV4 else r, a)


def domains_of(values: List[str]) -> List[str]:
    out = []
    for v in values:
        parts = (v or "").split(".")
        if len(parts) > 2 and not IPV4.fullmatch(v or ""):
            out.append(".".join(parts[1:]))
    return out


def client(host: str, user: str, password: str) -> NsxClient:
    c = NsxClient(host, user, password, timeout=30, call_budget=5000)  # trust "report": a recording only reads
    return c


def record_location(lmc: NsxClient, lm_addr: str, fx_lm: Any, fixture: Dict[str, Any], pairs: Dict[str, str],
                    rec: Dict[str, Any]) -> None:
    """Record the new calls of one Local Manager into `rec`, and learn pairs from the calls the fixture holds."""
    ecs = lmc.try_list(f"{LEP}/edge-clusters")
    tns = lmc.try_list("/api/v1/transport-nodes", {"node_types": "EdgeNode"})
    if fx_lm:
        for path, live in ((f"{LEP}/edge-clusters?page_size=500", {"results": ecs}),
                           ("/api/v1/transport-nodes?node_types=EdgeNode&page_size=500", {"results": tns})):
            if path in fixture[fx_lm]:
                learn(live, fixture[fx_lm][path], pairs)
    for ec in ecs:
        if not ec.get("rtep_ips"):
            continue
        base = f"{LEP}/edge-clusters/{ec['id']}"
        for path in (f"{base}/remote-tep-connectivity/status", f"/api/v1/edge-clusters/{ec.get('nsx_id') or ec['id']}/inter-site/status"):
            doc = lmc.try_get(path)
            if doc is not None:
                rec[path] = doc
        listing = lmc.try_get(f"{base}/edge-nodes", {"page_size": 500})  # an edge cluster has 10 nodes at most
        if listing is None:
            continue
        rec[f"{base}/edge-nodes?page_size=500"] = listing
        nodes = listing.get("results") or []
        for n in nodes:
            for path in (f"{base}/edge-nodes/{n['id']}/remote-tep-connectivity/bgp/summary",
                         f"{base}/edge-nodes/{n['id']}/remote-tep-connectivity/tunnels/statistics",
                         f"/api/v1/transport-nodes/{n.get('edge_transport_node_uuid')}/inter-site/bgp/summary",
                         f"/api/v1/transport-nodes/{n.get('edge_transport_node_uuid')}/inter-site/statistics"):
                doc = lmc.try_get(path)
                if doc is not None:
                    rec[path] = doc


def main() -> int:
    gm_hosts = [h.strip() for h in os.environ["GM_HOSTS"].split(",") if h.strip()]
    user, password = os.environ.get("NSX_USER", "audit"), os.environ["NSX_PASSWORD"]
    lm_user, lm_password = os.environ.get("LM_USER") or user, os.environ.get("LM_PASSWORD") or password
    overrides = dict(p.split("=", 1) for p in os.environ.get("LM_OVERRIDES", "").replace(",", ";").split(";") if "=" in p)
    out_path = os.environ.get("OUT", os.path.join(ROOT, "tests", "fixtures", "policy_rtep_recorded.json"))
    map_path = os.path.expanduser(os.environ.get("MAP", "~/.fedmp-anonymise-map.json"))
    fixture = json.load(open(FIXTURE))
    pairs: Dict[str, str] = json.load(open(map_path)) if os.path.exists(map_path) else {}

    gm = None
    for h in gm_hosts:
        c = client(h, user, password)
        try:
            site = (c.try_get("/api/v1/sites/self", default={}) or {}).get("site") or {}
        except OSError as e:  # no answer at all (refused, no route, TLS): report it and try the next address
            print(f"{h}: not reachable: {e}", file=sys.stderr)
            continue
        if str(site.get("active_gm", "")).upper() == "ACTIVE":
            gm = (h, c, site)
            break
    if not gm:
        print("no active Global Manager answered", file=sys.stderr)
        return 1
    gm_host, gmc, gm_site = gm
    fx_gm = next(h for h, calls in fixture.items() if (calls.get("/api/v1/sites/self") or {}).get("site", {}).get("active_gm") == "ACTIVE")
    pairs.setdefault(gm_host, fx_gm)
    recorded: Dict[str, Dict[str, Any]] = {gm_host: {}}
    # learn the pairs from the calls the fixture holds, then record the new ones
    for path in ("/api/v1/sites/self", "/api/v1/sites", f"{GI}/sites?page_size=500", "/api/v1/sites/status"):
        p, _, q = path.partition("?")
        live = gmc.try_get(p, dict(x.split("=") for x in q.split("&")) if q else None)
        if live and path in fixture[fx_gm]:
            learn(live, fixture[fx_gm][path], pairs)
        if path == "/api/v1/sites/status" and live is not None:
            recorded[gm_host][path] = live
    flows = gmc.try_get(FLOWS)
    if flows is not None:
        recorded[gm_host][FLOWS] = flows
    sites = gmc.try_list(f"{GI}/sites")
    names = [gm_site.get("fqdn") or ""]
    for st in sites:
        info = (st.get("site_connection_info") or [{}])[0]
        lm_addr = overrides.get(st.get("display_name")) or info.get("fqdn")
        if not lm_addr:
            continue
        names.append(lm_addr)
        # the fixture names the Local Manager of each location in its site list, by the anonymised address
        fx_site = next((x for x in fixture[fx_gm].get(f"{GI}/sites?page_size=500", {}).get("results", [])
                        if x.get("display_name") == st.get("display_name")), {})
        fx_lm = (fx_site.get("site_connection_info") or [{}])[0].get("fqdn")
        fx_lm = fx_lm if fx_lm in fixture else None
        if fx_lm:
            pairs.setdefault(lm_addr, fx_lm)
        try:
            record_location(lmc := client(lm_addr, lm_user, lm_password), lm_addr, fx_lm, fixture, pairs,
                            recorded.setdefault(lm_addr, {}))
        except OSError as e:  # a location that does not answer at all: record the others, and say so
            recorded.pop(lm_addr, None)
            print(f"{lm_addr} ({st.get('display_name')}): not reachable, not recorded: {e}", file=sys.stderr)
            continue
        if lmc.failed:
            print(f"{lm_addr}: no answer from {len(lmc.failed)} call(s): {sorted(lmc.failed.items())[:6]}", file=sys.stderr)
    an = Anonymiser(pairs, domains_of(names))
    out: Dict[str, Any] = {"_about": (
        "Recorded from the lab with tools/record_fixture.py and anonymised like tests/fixtures/federation.json: "
        f"NSX {gm_site.get('site_version', '?')}. The Policy RTEP calls, the Manager calls they replace (recorded at "
        "the same time), the flow details and /api/v1/sites/status of the active Global Manager.")}
    for host, calls in recorded.items():
        out[an.text(host) if host not in pairs else pairs[host]] = {an.text(k): an.walk(v) for k, v in calls.items()}
    text = json.dumps(out, indent=1, sort_keys=True)
    leaks = sorted({real for real in an.pairs if len(real) > 3 and real in text and real != an.pairs[real]})
    leaks += [d for d in an.domains if d in text.lower()]
    if leaks:
        print(f"NOT WRITTEN: {len(leaks)} real value(s) left in the output, e.g. {leaks[:3]}", file=sys.stderr)
        return 1
    with open(out_path, "w") as fd:
        fd.write(text)
    old = os.umask(0o077)
    try:
        with open(map_path, "w") as fd:
            json.dump(an.pairs, fd, indent=1, sort_keys=True)
        os.chmod(map_path, 0o600)
    finally:
        os.umask(old)
    print(f"written: {out_path} ({sum(len(v) for k, v in out.items() if not k.startswith('_'))} answers); "
          f"map of real values: {map_path} (do not commit)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
