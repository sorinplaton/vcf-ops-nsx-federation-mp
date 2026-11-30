"""The install scripts that change VCF Operations, run end to end (main()) against a fake Suite API: no VCF
Operations needed.

cleanup_content.py deletes alert, symptom and recommendation definitions, and with --legacy-objects objects;
federation_groups.py creates and updates custom groups and assigns a policy; notification_rules.py creates and
updates a notification rule. The fake records every call, so the tests check what each script sends, in which order,
and what it refuses to do."""
import importlib
import json
import os
import sys

import pytest

from conftest import ROOT

sys.path.insert(0, os.path.join(ROOT, "install"))
XML = os.path.join(ROOT, "pack", "content", "alertdefs", "nsxfederation_alerts.xml")
HOST = "ops.example.test"
BASE = f"https://{HOST}/suite-api"


class Resp:
    def __init__(self, status, doc=None):
        self.status_code, self._doc = status, doc
        self.text = "" if doc is None else json.dumps(doc)

    def json(self):
        return self._doc

    def raise_for_status(self):
        if self.status_code >= 400:
            import requests
            raise requests.HTTPError(f"HTTP {self.status_code}")


class Suite:
    """The parts of the Suite API the scripts use. Lists are paged like VCF Operations (page, pageSize, pageInfo)."""

    def __init__(self):
        self.alerts, self.symptoms, self.recs = [], [], []
        self.resources = {}  # resource kind -> [resource]
        self.properties = {}  # resource id -> {name: value}
        self.groups, self.policies, self.plugins, self.templates, self.rules = [], [], [], [], []
        self.group_policy = {}  # group id -> policy id
        self.stats, self.collectors, self.accounts, self.open_alerts = {}, [], [], []
        self.last_params = None
        self.fail_delete, self.fail_assign = set(), False
        self.calls, self.verify = [], None
        self.next_id = 0

    def _new_id(self, kind):
        self.next_id += 1
        return f"{kind}-{self.next_id}"

    def session(self):
        suite = self

        class Session:
            def __init__(self):
                self.headers, self.verify = {}, True

            def _path(self, url):
                assert url.startswith(BASE), url
                return url[len(BASE):]

            def post(self, url, json=None, timeout=None, params=None):
                suite.verify, suite.last_params = self.verify, params
                if self._path(url) == "/api/auth/token/acquire":
                    return Resp(200, {"token": "t"})
                return self.request("POST", url, json=json)

            def get(self, url, params=None, timeout=None):
                path, params = self._path(url), dict(params or {})
                suite.calls.append(("GET", path))
                return Resp(200, suite.answer(path, params))

            def delete(self, url, timeout=None):
                path = self._path(url)
                suite.calls.append(("DELETE", path))
                if path in suite.fail_delete:
                    return Resp(500, {"message": "refused"})
                return Resp(204)

            def request(self, method, url, json=None, timeout=None):
                path = self._path(url)
                suite.calls.append((method, path, json))
                return suite.write(method, path, json)
        return Session

    @staticmethod
    def _page(items, params, key):
        page, size = int(params.get("page", 0)), int(params.get("pageSize", 1000))
        return {key: items[page * size:(page + 1) * size], "pageInfo": {"totalCount": len(items)}}

    def answer(self, path, params):
        if path == "/api/alertdefinitions":
            return {"alertDefinitions": self.alerts}
        if path == "/api/symptomdefinitions":
            return {"symptomDefinitions": self.symptoms}
        if path == "/api/recommendations":
            return {"recommendations": self.recs}
        if path == "/api/resources":
            kind = params.get("resourceKind")
            items = self.resources.get(kind, []) if kind else [r for rs in self.resources.values() for r in rs]
            return self._page(items, params, "resourceList")
        if path.startswith("/api/resources/") and path.endswith("/stats/latest"):
            rid = path.split("/")[3]
            return {"values": [{"stat-list": {"stat": [{"statKey": {"key": k}, "data": [v]}
                                                        for k, v in self.stats.get(rid, {}).items()]}}]}
        if path.startswith("/api/resources/groups/"):
            gid = path.rsplit("/", 1)[1]
            return {"id": gid, "policy": self.group_policy.get(gid)}
        if path == "/api/resources/groups":
            return self._page(self.groups, params, "groups")
        if path.startswith("/api/resources/") and path.endswith("/properties"):
            rid = path.split("/")[3]
            return {"property": [{"name": k, "value": v} for k, v in self.properties.get(rid, {}).items()]}
        if path == "/api/policies":
            return {"policySummaries": self.policies}
        if path == "/api/alertplugins":
            return {"notificationPluginInstances": self.plugins}
        if path == "/api/notifications/templates":
            return {"notificationTemplates": self.templates}
        if path == "/api/notifications/rules":
            return self._page(self.rules, params, "rules")
        if path == "/api/versions/current":
            return {"releaseName": "VCF Operations 9.1.2", "major": 9, "minor": 1, "minorMinor": 2, "buildNumber": 1}
        if path == "/api/solutions":
            return {"solution": [{"id": "iSDK_NSXFederation", "version": "1.14.2"}]}
        if path == "/api/collectors":
            return {"collector": self.collectors}
        if path == "/api/adapters":
            return {"adapterInstancesInfoDto": self.accounts}
        raise AssertionError(f"unexpected GET {path}")

    def write(self, method, path, body):
        if path == "/api/resources/groups":
            if method == "POST":
                body = dict(body, id=self._new_id("group"))
                self.groups.append(body)
                return Resp(201, body)
            self.groups = [body if g["id"] == body["id"] else g for g in self.groups]
            return Resp(200, body)
        if path.startswith("/api/policies/") and path.endswith("/assign"):
            pid = path.split("/")[3]
            if self.fail_assign:
                return Resp(200, {"failedGroupIds": body["groupIds"]})
            for g in body["groupIds"]:
                self.group_policy[g] = pid
            return Resp(200, {"failedGroupIds": []})
        if path == "/api/notifications/rules":
            if method == "POST":
                body = dict(body, id=self._new_id("rule"))
                self.rules.append(body)
                return Resp(201, body)
            self.rules = [body if r["id"] == body["id"] else r for r in self.rules]
            return Resp(200, body)
        if path == "/api/alerts/query" and method == "POST":  # a query: reads, changes nothing
            page = int((self.last_params or {}).get("page", 0))
            return Resp(200, self._page(self.open_alerts, {"page": page, "pageSize": 1000}, "alerts"))
        raise AssertionError(f"unexpected {method} {path}")

    def writes(self):
        return [c for c in self.calls if c[0] != "GET" and c[1] != "/api/alerts/query"]


@pytest.fixture
def suite(monkeypatch):
    """Load a script with the fake Suite API in place of requests.Session; returns (fake, run(name, *args))."""
    fake = Suite()
    monkeypatch.setenv("OPS_HOST", HOST)
    monkeypatch.setenv("OPS_PW", "secret")
    monkeypatch.delenv("OPS_INSECURE", raising=False)
    monkeypatch.delenv("OPS_CA", raising=False)

    def run(name, *args):
        for m in ("cleanup_content", "federation_groups", "notification_rules", "diagnostics"):
            sys.modules.pop(m, None)
        mod = importlib.import_module(name)
        monkeypatch.setattr(mod.requests, "Session", fake.session())
        monkeypatch.setattr(sys, "argv", [name + ".py", *args])
        try:
            mod.main()
        except SystemExit as e:
            return e.code if isinstance(e.code, int) or e.code is None else str(e.code)
        return 0
    return fake, run


# ---- cleanup_content.py: what an upgrade leaves behind
def _installed(fake, extra_alerts=(), extra_symptoms=(), extra_recs=()):
    """VCF Operations holds exactly what the pack ships, plus the given extras."""
    sys.modules.pop("cleanup_content", None)
    ship = importlib.import_module("cleanup_content").shipped(XML)
    fake.alerts = [{"id": i, "adapterKindKey": "NSXFederation", "states": []} for i in sorted(ship["alert"])]
    fake.alerts += [dict(a, adapterKindKey=a.get("adapterKindKey", "NSXFederation")) for a in extra_alerts]
    fake.symptoms = [{"id": i} for i in sorted(ship["symptom"]) + list(extra_symptoms)]
    fake.recs = [{"id": i} for i in sorted(ship["recommendation"]) + list(extra_recs)]
    return ship


A, S, R = "AlertDefinition-NSXFederation-", "SymptomDefinition-NSXFederation-", "Recommendation-df-NSXFederation-"


def test_cleanup_reports_the_orphans_and_deletes_nothing_without_delete(suite, capsys):
    fake, run = suite
    _installed(fake, [{"id": A + "old"}], [S + "old"], [R + "old"])
    assert run("cleanup_content", XML) == 0
    out = capsys.readouterr().out
    assert "orphan " + A + "old" in out and "orphan " + S + "old" in out and "orphan " + R + "old" in out
    assert "report only" in out and fake.writes() == []


def test_cleanup_deletes_alerts_before_their_symptoms_and_keeps_what_others_use(suite, capsys):
    fake, run = suite
    ui_alert = {"id": "AlertDefinition-made-in-ui", "states": [{"base-symptom-set": {
        "symptomDefinitionIds": ["!" + S + "used"]}, "recommendationPriorityMap": {R + "used": 1}}]}
    other_pack = {"id": "AlertDefinition-OtherPack-x", "adapterKindKey": "OtherPack", "states": []}
    _installed(fake, [{"id": A + "old"}, ui_alert, other_pack], [S + "old", S + "used", "SymptomDefinition-ui"],
               [R + "old", R + "used"])
    assert run("cleanup_content", XML, "--delete") == 0
    deleted = [c[1] for c in fake.writes()]
    assert deleted == ["/api/alertdefinitions/" + A + "old", "/api/symptomdefinitions/" + S + "old",
                       "/api/recommendations/" + R + "old"]
    out = capsys.readouterr().out
    assert f"kept {S}used" in out and f"kept {R}used" in out
    assert fake.verify is True  # the certificate is checked by default


def test_cleanup_exits_1_when_a_delete_is_refused_and_goes_on_with_the_rest(suite, capsys):
    fake, run = suite
    _installed(fake, [{"id": A + "old"}], [S + "old"])
    fake.fail_delete = {"/api/alertdefinitions/" + A + "old"}
    assert run("cleanup_content", XML, "--delete") == 1
    out = capsys.readouterr().out
    assert f"NOT deleted {A}old (HTTP 500" in out and f"deleted {S}old" in out


def test_cleanup_refuses_a_kind_where_the_installed_ids_do_not_match_the_pak(suite, capsys):
    fake, run = suite
    ship = _installed(fake)
    fake.recs = [{"id": R + f"other{i}"} for i in range(len(ship["recommendation"]))]  # stored another way
    assert run("cleanup_content", XML, "--delete") == 1
    assert "NOT cleaned: nothing installed matches the PAK" in capsys.readouterr().out
    assert not any(c[1].startswith("/api/recommendations/") for c in fake.writes())


def test_cleanup_reads_the_definitions_of_a_pak(suite, tmp_path, capsys):
    import zipfile
    fake, run = suite
    _installed(fake, [{"id": A + "old"}])
    pak = tmp_path / "NSXFederation_1.0.0.pak"
    with zipfile.ZipFile(pak, "w") as z:
        z.write(XML, "content/alertdefs/nsxfederation_alerts.xml")
    assert run("cleanup_content", str(pak)) == 0
    assert "orphan " + A + "old" in capsys.readouterr().out


def test_cleanup_deletes_the_objects_keyed_by_name_on_every_page(suite, capsys):
    fake, run = suite
    _installed(fake)

    def res(i, ident):
        return {"identifier": f"r{i}", "resourceKey": {"name": f"edge {i} &amp; co", "resourceIdentifiers": [
            {"identifierType": {"name": "id"}, "value": ident}]}}
    fake.resources["edge_node"] = [res(i, f"site:edge:{i}") for i in range(1500)] + [res(9999, "uuid-of-nsx")]
    assert run("cleanup_content", XML) == 0
    assert "objects keyed by name" not in capsys.readouterr().out  # without --legacy-objects, not looked at
    assert run("cleanup_content", XML, "--legacy-objects") == 0  # report only: every page read, nothing deleted
    assert "objects keyed by name (before 1.9.0): 1500" in capsys.readouterr().out and fake.writes() == []
    assert run("cleanup_content", XML, "--legacy-objects", "--delete") == 0
    gone = [c[1] for c in fake.writes() if c[1].startswith("/api/resources/")]
    assert len(gone) == 1500 and "/api/resources/r9999" not in gone
    assert "edge_node: edge 1 & co" in capsys.readouterr().out


def test_cleanup_needs_the_credentials_and_skips_the_certificate_only_on_request(suite, monkeypatch, capsys):
    fake, run = suite
    _installed(fake)
    monkeypatch.delenv("OPS_PW")
    assert run("cleanup_content", XML) == "set OPS_HOST and OPS_PW"
    monkeypatch.setenv("OPS_PW", "secret")
    monkeypatch.setenv("OPS_INSECURE", "1")
    assert run("cleanup_content", XML) == 0 and fake.verify is False


# ---- federation_groups.py: one custom group per federation
def _federations(fake, *feds):
    fake.resources["federation"] = []
    for name, fid in feds:
        rid = f"fed-{len(fake.resources['federation'])}"
        fake.resources["federation"].append({"identifier": rid, "resourceKey": {"name": name}})
        fake.properties[rid] = {"federation_id": fid} if fid else {}


def test_groups_are_created_per_federation_and_a_federation_without_its_id_is_skipped(suite, capsys):
    fake, run = suite
    _federations(fake, ("NSX Federation lab", "fid-1"), ("prod", "fid-2"), ("new", None))
    assert run("federation_groups") == 0
    posts = [c[2] for c in fake.writes() if c[0] == "POST"]
    assert [p["resourceKey"]["name"] for p in posts] == ["NSX Federation - lab", "NSX Federation - prod"]
    rule = posts[1]["membershipDefinition"]["rules"][0]
    assert rule["propertyConditionRules"][0]["stringValue"] == "fid-2"
    out = capsys.readouterr().out
    assert "created: NSX Federation - lab" in out and "skipped new: no federation_id" in out


def test_running_again_updates_the_group_and_keeps_its_policy(suite, capsys):
    fake, run = suite
    _federations(fake, ("lab", "fid-1"))
    assert run("federation_groups") == 0
    gid = fake.groups[0]["id"]
    fake.group_policy[gid] = {"id": "pol-1", "name": "Production"}
    fake.calls.clear()
    assert run("federation_groups") == 0
    (put,) = [c for c in fake.writes()]
    assert put[0] == "PUT" and put[2]["id"] == gid and put[2]["policy"] == {"id": "pol-1", "name": "Production"}
    assert len(fake.groups) == 1 and f"updated: NSX Federation - lab ({gid})" in capsys.readouterr().out


def test_a_policy_is_assigned_by_name_and_a_refused_assignment_is_an_error(suite, capsys):
    fake, run = suite
    _federations(fake, ("lab", "fid-1"))
    fake.policies = [{"id": "pol-9", "name": "NSX"}]
    assert run("federation_groups", "--policy", "NSX") == 0
    assert fake.group_policy == {fake.groups[0]["id"]: "pol-9"}
    assert run("federation_groups", "--policy", "Missing") == "no policy named 'Missing'"
    fake.fail_assign = True
    assert run("federation_groups", "--policy", "NSX") == "  policy NSX NOT assigned to NSX Federation - lab"


def test_groups_refuse_duplicates_and_names_that_clash(suite):
    fake, run = suite
    _federations(fake, ("lab", "fid-1"), ("NSX Federation - lab", "fid-2"))
    assert "several federations map to the group name(s) NSX Federation - lab" in run("federation_groups")
    assert run("federation_groups", "--federation", "nope") == "no federation object named nope in VCF Operations"
    _federations(fake, ("lab", "fid-1"))
    dup = {"resourceKey": {"name": "NSX Federation - lab", "adapterKindKey": "Container", "resourceKindKey": "Environment"}}
    fake.groups = [dict(dup, id="g1"), dict(dup, id="g2")]
    assert "2 custom groups are named 'NSX Federation - lab'" in run("federation_groups")
    assert fake.writes() == []


# ---- notification_rules.py: the alerts of the pack to an outbound instance
def _outbound(fake):
    fake.plugins = [{"name": "mail", "pluginId": "plug-1", "pluginTypeId": "StandardEmailPlugin"}]
    fake.templates = [
        {"name": "Custom mail", "templateId": "t-custom", "pluginTypeId": "StandardEmailPlugin", "editable": True},
        {"name": "Other built-in", "templateId": "t-other", "pluginTypeId": "StandardEmailPlugin", "editable": False},
        {"name": "Default Email Template", "templateId": "t-default", "pluginTypeId": "StandardEmailPlugin",
         "editable": False, "templateType": "ALERT"},
        {"name": "Default Webhook", "templateId": "t-hook", "pluginTypeId": "RestPlugin", "editable": False},
    ]


def test_a_rule_is_created_with_the_default_template_and_updated_on_a_second_run(suite, capsys):
    fake, run = suite
    _outbound(fake)
    assert run("notification_rules", "--outbound", "mail") == 0
    (post,) = fake.writes()
    rule = post[2]
    assert post[0] == "POST" and rule["name"] == "NSX Federation - mail" and rule["pluginId"] == "plug-1"
    assert rule["templateId"] == "t-default" and rule["criticalities"] == ["IMMEDIATE", "CRITICAL"]
    fake.calls.clear()
    assert run("notification_rules", "--outbound", "mail", "--min-criticality", "warning") == 0
    (put,) = fake.writes()
    assert put[0] == "PUT" and put[2]["id"] == fake.rules[0]["id"] and len(fake.rules) == 1
    assert fake.rules[0]["criticalities"] == ["WARNING", "IMMEDIATE", "CRITICAL"]
    assert "updated: NSX Federation - mail" in capsys.readouterr().out


def test_a_rule_can_name_its_template_and_its_group(suite):
    fake, run = suite
    _outbound(fake)
    fake.groups = [{"id": "g7", "resourceKey": {"name": "NSX Federation - lab", "adapterKindKey": "Container",
                                                "resourceKindKey": "Environment"}}]
    assert run("notification_rules", "--outbound", "mail", "--template", "Custom mail",
               "--group", "NSX Federation - lab", "--name", "lab mail") == 0
    rule = fake.rules[0]
    assert rule["name"] == "lab mail" and rule["templateId"] == "t-custom"
    assert rule["resourceFilters"] == [{"resourceId": "g7", "relationship": "CHILD"}]


def test_a_rule_is_refused_without_its_outbound_template_or_group_or_when_it_is_ambiguous(suite):
    fake, run = suite
    _outbound(fake)
    assert run("notification_rules", "--outbound", "slack") == "no outbound instance named 'slack'; there are: mail"
    assert "no template named 'Nope'" in run("notification_rules", "--outbound", "mail", "--template", "Nope")
    assert run("notification_rules", "--outbound", "mail", "--group", "x") == "no custom group named 'x'"
    fake.rules = [{"id": "r1", "name": "NSX Federation - mail"}, {"id": "r2", "name": "NSX Federation - mail"}]
    assert "2 notification rules are named" in run("notification_rules", "--outbound", "mail")
    assert fake.writes() == []


# ---- diagnostics.py: reads only, and holds no credential
def test_diagnostics_reads_only_writes_no_credential_and_names_the_problems(suite, tmp_path, capsys):
    fake, run = suite
    fed = {"identifier": "fed-1", "resourceKey": {"name": "NSX Federation lab", "resourceKindKey": "federation"},
           "resourceStatusStates": [{"resourceStatus": "DATA_RECEIVING", "resourceState": "STARTED"}]}
    stale = [{"identifier": f"e{i}", "resourceKey": {"name": f"edge {i}", "resourceKindKey": "edge_node"},
              "resourceStatusStates": [{"resourceStatus": "NO_DATA_RECEIVING"}]} for i in range(3)]
    account = {"identifier": "acc-1", "resourceKey": {"name": "NSX Federation - gm", "resourceKindKey": "NSXFederation_adapter_instance"},
               "resourceStatusStates": [{"resourceStatus": "DATA_RECEIVING", "resourceState": "STARTED"}]}
    fake.resources = {"federation": [fed], "edge_node": stale, "NSXFederation_adapter_instance": [account]}
    fake.properties["fed-1"] = {"collection_mode": "normal", "failed_calls": "gm-a /api/v1/x (HTTP 500)",
                                "global_manager_errors": "none", "vcf_operations_api": "ok", "federation_id": "fid-1"}
    fake.stats["fed-1"] = {"collection|data_gaps": 2.0, "collection|api_calls": 40.0}
    fake.collectors = [{"id": 2, "name": "cp-1", "state": "UP", "type": "CLOUD_PROXY", "hostName": "cp-1.example.test"}]
    fake.accounts = [{"id": "acc-1", "collectorId": 2, "monitoringInterval": 5, "lastCollected": 1,
                      "credentialInstanceId": "cred-9", "messageFromAdapterInstance": "",
                      "resourceKey": {"name": "NSX Federation - gm", "resourceIdentifiers": [
                          {"identifierType": {"name": "gm_hosts"}, "value": "gm-a.example.test,gm-b.example.test"},
                          {"identifierType": {"name": "call_budget"}, "value": "2000"}]}}]
    fake.open_alerts = [{"alertDefinitionName": f"alert {i}", "alertLevel": "WARNING", "resourceId": "fed-1",
                         "startTimeUTC": i} for i in range(1200)]  # two pages
    out = tmp_path / "diag.json"
    assert run("diagnostics", "--out", str(out)) == 0
    assert fake.writes() == []  # only GETs and the alert query
    text = out.read_text()
    assert "secret" not in text and "cred-9" not in text and "password" not in text.lower()
    report = json.loads(text)
    assert report["pack"]["version"] == "1.14.2" and len(report["open_alerts"]) == 1200
    assert report["accounts"][0]["settings"] == {"gm_hosts": "gm-a.example.test,gm-b.example.test", "call_budget": "2000"}
    assert report["objects_without_data"] == {"edge_node": 3}
    printed = capsys.readouterr().out
    for part in ("last collected", "3 object(s) of the pack receive no data", "2 NSX API calls without an answer"):
        assert part in printed


# ---- the adapter image
def test_only_the_adapter_user_may_write_the_log_folder_of_the_image():
    docker = open(os.path.join(ROOT, "pack", "Dockerfile")).read()
    shipped = docker[docker.rindex("\nFROM "):]  # the stage that ships
    assert "chmod 777" not in shipped
    assert "chown aria-ops-adapter-user /var/log && chmod 0755 /var/log" in shipped
    assert shipped.index("adduser") < shipped.index("chown aria-ops-adapter-user")
