"""The limits that keep a collection honest in a large or slow environment: the time limit of a cycle, a list that
is cut, the paging of the VCF Operations inventory, and the cache after a cycle that ends on an error."""
import json
import os
import time

import pytest

import nsxclient
from conftest import run


class Resp:
    def __init__(self, doc, status=200):
        self.status_code, self._doc, self.content, self.text, self.headers = status, doc, b"x", "", {}

    def json(self):
        return self._doc


class Session:
    """Stands for requests.Session: answers every GET with answer(url, params) and keeps what it was asked."""

    def __init__(self, answer):
        self.answer, self.asked = answer, []

    def get(self, url, params=None, timeout=None):
        self.asked.append((url, dict(params or {}), timeout))
        return self.answer(url, params or {})

    def mount(self, *a):
        pass

    def close(self):
        pass


def client(monkeypatch, answer, **kw):
    monkeypatch.setattr(nsxclient, "server_cert_sha256", lambda host, port=443, timeout=10.0: "f" * 64)
    c = nsxclient.NsxClient("gm.example.test", "audit", "x", **kw)
    c._session = Session(answer)
    return c


# ---- the time limit of a cycle
def test_no_call_is_sent_once_the_cycle_has_no_time_left(monkeypatch):
    c = client(monkeypatch, lambda url, p: Resp({}), deadline=time.monotonic() - 1)
    with pytest.raises(nsxclient.DeadlineExceeded):
        c.get("/api/v1/node")
    assert c._session.asked == [] and c.calls == 0
    assert c.deadline_hit and c.budget_hit  # reported like a used budget: the cycle is partial
    assert isinstance(nsxclient.DeadlineExceeded("x"), nsxclient.BudgetExceeded)  # and handled where a budget is


def test_a_call_cannot_wait_longer_than_the_time_left(monkeypatch):
    c = client(monkeypatch, lambda url, p: Resp({"ok": 1}), timeout=30, deadline=time.monotonic() + 5)
    assert c.get("/api/v1/node") == {"ok": 1}
    assert 1.0 <= c._session.asked[0][2] <= 5.0
    c = client(monkeypatch, lambda url, p: Resp({"ok": 1}), timeout=30)  # the connection test: no limit
    c.get("/api/v1/node")
    assert c._session.asked[0][2] == 30 and not c.deadline_hit


def test_a_cycle_that_runs_out_of_time_is_partial_not_failed(nsx, monkeypatch):
    real = nsx.get

    def slow(client, path, params=None):  # the time runs out after 40 calls, in the middle of the cycle
        if nsx.calls >= 40:
            client.deadline = time.monotonic() - 1
        return real(client, path, params)
    monkeypatch.setattr(nsx, "get", slow)
    r = run()
    f = next(iter(r["federation"].values()))
    assert r["_error"] is None
    assert f["m"]["collection|managers_over_budget"] >= 1
    assert f["p"]["failed_calls"].startswith("not read to the end within")


def test_the_time_limit_can_be_switched_off(nsx, monkeypatch):
    import adapter
    monkeypatch.setattr(adapter, "CYCLE_DEADLINE_S", 0.0)
    r = run()
    f = next(iter(r["federation"].values()))
    assert f["m"]["collection|managers_over_budget"] == 0 and f["p"]["failed_calls"] == "none"


def test_a_normal_cycle_is_far_from_the_time_limit(nsx):
    f = next(iter(run()["federation"].values()))
    assert f["m"]["collection|managers_over_budget"] == 0 and f["p"]["failed_calls"] == "none"


# ---- a list that is longer than the client reads
def pages(url, params):
    n = int(params.get("cursor") or 0)
    return Resp({"results": [{"id": n}, {"id": n + 1}], "cursor": str(n + 2)} if n < 6 else {"results": [{"id": n}]})


def test_a_list_read_to_its_end_is_complete(monkeypatch):
    c = client(monkeypatch, pages)
    assert [i["id"] for i in c.list("/policy/api/v1/x")] == [0, 1, 2, 3, 4, 5, 6]
    assert c.ok("/policy/api/v1/x") and c.failed == {}


def test_a_list_that_is_cut_is_a_gap_not_an_answer(monkeypatch):
    c = client(monkeypatch, pages)
    assert len(c.list("/policy/api/v1/x", max_items=4)) == 4
    assert not c.ok("/policy/api/v1/x") and c.failed["/policy/api/v1/x"] == "list cut at 4 items"


# ---- the inventory of VCF Operations, page after page
class PagedOps:
    def __init__(self, total, fail_page=None):
        self.total, self.fail_page, self.urls = total, fail_page, []

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def get(self, url):
        self.urls.append(url)
        q = dict(kv.split("=") for kv in url.split("?")[1].split("&"))
        size, page = int(q["pageSize"]), int(q["page"])
        ok = page != self.fail_page
        rows = [{"identifier": str(i)} for i in range(page * size, min(self.total, (page + 1) * size))]

        class R:
            content = b"x"
            status_code = 200 if ok else 500

            def __enter__(s):
                return s

            def __exit__(s, *a):
                return False

            def json(s):
                return {"resourceList": rows, "pageInfo": {"totalCount": self.total, "page": page, "pageSize": size}}
        R.ok = ok
        return R()


def ops_api(fake):
    import adapter

    class Ai:
        suite_api_client = fake
    return adapter.OpsApi(Ai())


@pytest.mark.parametrize("total,calls", [(0, 1), (999, 1), (1000, 1), (1001, 2), (5000, 5), (12345, 13)])
def test_every_object_of_a_kind_is_read_whatever_their_number(total, calls):
    fake = PagedOps(total)
    got = ops_api(fake).resources("segment")
    assert len(got) == total and len({r["identifier"] for r in got}) == total and len(fake.urls) == calls
    assert all("resourceKind=segment" in u and "adapterKind=NSXFederation" in u for u in fake.urls)


def test_a_page_that_fails_ends_the_list_and_is_reported():
    api = ops_api(PagedOps(3500, fail_page=2))
    assert len(api.resources("segment")) == 2000 and api.state().startswith("not available: HTTP 500")


# ---- the cache after a cycle that ends on an error
def test_what_a_cycle_learned_is_kept_when_it_ends_on_an_error(nsx, monkeypatch):
    import adapter

    def boom(self):
        raise RuntimeError("injected")
    monkeypatch.setattr(adapter.Collector, "rollups", boom)
    r = run()
    assert "injected" in r["_error"]
    files = [f for f in os.listdir(nsxclient.CACHE_DIR) if f.endswith(".json")]
    assert len(files) == 1
    kept = json.load(open(os.path.join(nsxclient.CACHE_DIR, files[0])))
    assert kept.get("federation_id") and kept.get("sites_doc")
