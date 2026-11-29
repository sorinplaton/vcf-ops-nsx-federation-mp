"""install/install_pak.py and install/install_unsigned.sh, with fake HTTP sessions (no VCF Operations needed).

The calls follow what the lab showed on VCF Operations 9.1.2 (docs/BETA-LAB.md): the CaSA API guide of the appliance
documents GET/POST /casa/upgrade/cluster/pak/allow_unsigned_pak; the CaSA upload refuses a pack without a Broadcom
signature even with that setting on, so the upload is done in the UI; after an install, the account must be stopped and
started."""
import importlib.util
import json
import os
import shutil
import subprocess

import pytest

from conftest import ROOT

SPEC = importlib.util.spec_from_file_location("install_pak", os.path.join(ROOT, "install", "install_pak.py"))
CASA = "https://ops.example.test/casa/upgrade/cluster/pak/allow_unsigned_pak"


class Resp:
    def __init__(self, status, doc=None, text=None):
        self.status_code, self._doc = status, doc
        self.text = text if text is not None else json.dumps(doc)

    def json(self):
        return self._doc

    def raise_for_status(self):
        if self.status_code >= 400:
            import requests
            raise requests.HTTPError(f"HTTP {self.status_code}")


class FakeOps:
    """The CaSA setting, the installed version (a list: one value per poll), the accounts."""

    def __init__(self, unsigned=False, versions=("1.13.0",), sticky=False, login=200, busy=0):
        self.unsigned, self.sticky, self.login = unsigned, sticky, login
        self.busy = busy  # how many switch requests answer 412 (an install still running)
        self.versions = list(versions)
        self.calls = []

    def session(self):
        fake = self

        class Session:
            def __init__(self):
                self.headers, self.auth, self.verify = {}, None, True

            def get(self, url, params=None, timeout=None):
                fake.calls.append(("GET", url, self.auth, self.verify))
                if fake.login != 200 and url == CASA:
                    return Resp(fake.login, {}, "Unauthorized")
                if url == CASA:
                    return Resp(200, {"node_states": [{"address": "ops", "status": str(fake.unsigned).lower()}],
                                      "cluster_state": fake.unsigned})
                if url.endswith("/api/solutions"):
                    v = fake.versions.pop(0) if len(fake.versions) > 1 else fake.versions[0]
                    return Resp(200, {"solution": [{"id": "iSDK_NSXFederation", "version": v}, {"id": "other", "version": "9"}]})
                if url.endswith("/api/adapters"):
                    return Resp(200, {"adapterInstancesInfoDto": [{"id": "ai-1", "resourceKey": {"name": "fed-a"}}]})
                return Resp(404, {})

            def post(self, url, data=None, json=None, timeout=None):
                fake.calls.append(("POST", url, data or json, self.auth, self.verify))
                if url == CASA and fake.busy:
                    fake.busy -= 1
                    return Resp(412, {}, "Cluster is in PAK installing state.")
                if url == CASA:
                    if not fake.sticky:
                        fake.unsigned = __import__("json").loads(data)["action"] == "ENABLE"
                    return Resp(200, {})
                if url.endswith("/api/auth/token/acquire"):
                    return Resp(fake.login, {"token": "t"})
                return Resp(404, {})

            def put(self, url, timeout=None):
                fake.calls.append(("PUT", url))
                return Resp(200, {})
        return Session


@pytest.fixture
def ops(monkeypatch, tmp_path):
    def make(**kw):
        mod = importlib.util.module_from_spec(SPEC)
        SPEC.loader.exec_module(mod)
        fake = FakeOps(**kw)
        monkeypatch.setattr(mod.requests, "Session", fake.session())
        monkeypatch.setattr(mod.time, "sleep", lambda s: None)
        monkeypatch.setenv("OPS_HOST", "ops.example.test")
        monkeypatch.setenv("OPS_PW", "secret")
        return mod, fake
    return make


def pak(tmp_path, version="1.14.0"):
    import zipfile
    p = tmp_path / f"NSXFederation_{version}.pak"
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("manifest.txt", json.dumps({"name": "iSDK_NSXFederation", "version": version,
                                               "vcops_minimum_version": "8.10.0"}))
    return str(p)


def test_the_unsigned_setting_is_switched_with_the_casa_api_and_read_back(ops, capsys):
    mod, fake = ops()
    assert mod.main(["install_pak.py", "unsigned", "enable"]) == 0 and fake.unsigned is True
    post = next(c for c in fake.calls if c[0] == "POST")
    assert post[1] == CASA and json.loads(post[2]) == {"action": "ENABLE"}
    assert post[3] == ("admin", "secret") and post[4] is True  # basic auth, certificate checked
    assert "allow unsigned PAK installation: on" in capsys.readouterr().out
    assert mod.main(["install_pak.py", "unsigned", "disable"]) == 0 and fake.unsigned is False
    assert mod.main(["install_pak.py", "unsigned", "status"]) == 0


def test_the_switch_retries_while_an_install_still_runs(ops, capsys, monkeypatch):
    """VCF Operations reports the new version before the install has finished, and answers 412 until then (lab)."""
    mod, fake = ops(unsigned=True, busy=3)
    assert mod.main(["install_pak.py", "unsigned", "disable"]) == 0 and fake.unsigned is False
    assert capsys.readouterr().out.count("HTTP 412") == 3
    mod, fake = ops(unsigned=True, busy=100)
    monkeypatch.setenv("FEDMP_SWITCH_TIMEOUT_S", "0")
    with pytest.raises(SystemExit) as e:
        mod.main(["install_pak.py", "unsigned", "disable"])
    assert e.value.code == 1 and "HTTP 412" in capsys.readouterr().err


def test_a_setting_that_does_not_change_or_a_refused_login_is_an_error(ops, capsys):
    mod, _ = ops(sticky=True)
    with pytest.raises(SystemExit) as e:
        mod.main(["install_pak.py", "unsigned", "enable"])
    assert e.value.code == 1 and "still off" in capsys.readouterr().err
    mod, _ = ops(login=401)
    with pytest.raises(SystemExit) as e:
        mod.main(["install_pak.py", "unsigned", "status"])
    assert e.value.code == 1 and "refused the login" in capsys.readouterr().err


def test_wait_returns_when_vcf_operations_reports_the_version_of_the_pack(ops, tmp_path, capsys):
    mod, fake = ops(versions=("1.13.0", "1.13.0", "1.13.0", "1.14.0"))
    assert mod.main(["install_pak.py", "wait", pak(tmp_path)]) == 0
    assert "installed: 1.14.0" in capsys.readouterr().out
    # a rollback: a lower version is seen the same way
    mod, fake = ops(versions=("1.14.0", "1.14.0", "1.13.0"))
    assert mod.main(["install_pak.py", "wait", pak(tmp_path, "1.13.0")]) == 0


def test_wait_cannot_see_a_reinstall_of_the_same_version_without_a_person(ops, tmp_path, monkeypatch, capsys):
    mod, _ = ops(versions=("1.14.0",))
    monkeypatch.setattr(mod.sys.stdin, "isatty", lambda: False)
    with pytest.raises(SystemExit) as e:
        mod.main(["install_pak.py", "wait", pak(tmp_path)])
    assert e.value.code == 1 and "already installed" in capsys.readouterr().err


def test_wait_gives_up_after_the_timeout(ops, tmp_path, monkeypatch, capsys):
    mod, _ = ops(versions=("1.13.0",))
    monkeypatch.setenv("FEDMP_INSTALL_TIMEOUT_S", "0")
    with pytest.raises(SystemExit) as e:
        mod.main(["install_pak.py", "wait", pak(tmp_path)])
    assert e.value.code == 1 and "does not report 1.14.0" in capsys.readouterr().err


def test_restart_stops_and_starts_every_nsx_federation_account(ops):
    mod, fake = ops()
    assert mod.main(["install_pak.py", "restart"]) == 0
    puts = [c[1] for c in fake.calls if c[0] == "PUT"]
    assert puts == ["https://ops.example.test/suite-api/api/adapters/ai-1/monitoringstate/stop",
                    "https://ops.example.test/suite-api/api/adapters/ai-1/monitoringstate/start"]


# ---- install_unsigned.sh: the order of the steps, with the Python steps replaced by stubs that log their arguments
def script(tmp_path, wait_rc=0, disable_rc=0):
    d = tmp_path / "install"
    d.mkdir()
    shutil.copy(os.path.join(ROOT, "install", "install_unsigned.sh"), d)
    log = tmp_path / "log"
    for name, rc in (("verify_pak.sh", 0), ("install_pak.py", None), ("cleanup_content.py", 0)):
        body = f'echo "{name} $*" >> {log}\n'
        if name == "install_pak.py":
            body += f'[ "$1" = wait ] && exit {wait_rc}\n[ "$2" = disable ] && exit {disable_rc}\nexit 0\n'
        (d / name).write_text("#!/bin/bash\n" + body)
        (d / name).chmod(0o755)
    shim = tmp_path / "bin"
    shim.mkdir()
    (shim / "python3").write_text('#!/bin/bash\nexec "$@"\n')  # run the stubs directly
    (shim / "python3").chmod(0o755)
    p = tmp_path / "x.pak"
    p.write_bytes(b"x")
    env = dict(os.environ, OPS_HOST="ops.example.test", OPS_PW="secret", PATH=f"{shim}:{os.environ['PATH']}")
    r = subprocess.run([str(d / "install_unsigned.sh"), str(p)], env=env, capture_output=True, text=True, timeout=60)
    return r, [line.split(" ", 2)[:2] for line in log.read_text().splitlines()]


def test_install_unsigned_switches_on_waits_switches_off_restarts_and_cleans_up(tmp_path):
    r, steps = script(tmp_path)
    assert r.returncode == 0, r.stderr
    assert steps == [["verify_pak.sh", str(tmp_path / "x.pak")], ["install_pak.py", "unsigned"], ["install_pak.py", "wait"],
                     ["install_pak.py", "unsigned"], ["install_pak.py", "restart"], ["cleanup_content.py", str(tmp_path / "x.pak")]]
    assert "Ignore the PAK file signature checking" in r.stdout


def test_install_unsigned_switches_the_setting_off_when_the_install_is_not_seen(tmp_path):
    r, steps = script(tmp_path, wait_rc=1)
    assert r.returncode != 0
    assert steps[-1] == ["install_pak.py", "unsigned"]  # the disable of the clean-up, after the failed wait
    assert ["install_pak.py", "restart"] not in steps


def test_install_unsigned_still_restarts_and_cleans_up_when_the_switch_off_fails(tmp_path):
    """The pack is installed: the accounts are restarted and the clean-up runs; the exit code says the setting may
    still be on."""
    r, steps = script(tmp_path, disable_rc=1)
    assert r.returncode != 0
    assert ["install_pak.py", "restart"] in steps and steps.count(["install_pak.py", "unsigned"]) == 3  # on, off, off again
    assert "may still be on" in r.stderr
