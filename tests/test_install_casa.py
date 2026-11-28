"""install/install_pak.py: the CaSA API of VCF Operations, with a fake HTTP session (no VCF Operations needed).

The request and answer shapes here follow the public Broadcom KBs that use these calls (upload with the form fields
"contents" and "pak_handling_advice", a "pak_id" in the answer, a status per PAK). The full CaSA API guide is served
only by the appliance (https://<VCF Operations>/casa/api-guide.html): the lab confirms the rest (docs/BETA-LAB.md)."""
import importlib.util
import os

import pytest

from conftest import ROOT

SPEC = importlib.util.spec_from_file_location("install_pak", os.path.join(ROOT, "install", "install_pak.py"))


class Resp:
    def __init__(self, status, doc=None, text=None):
        self.status_code, self._doc = status, doc
        self.text = text if text is not None else ("" if doc is None else __import__("json").dumps(doc))

    def json(self):
        if self._doc is None:
            raise ValueError("no JSON")
        return self._doc


class FakeCasa:
    """Answers of the three CaSA calls; `statuses` are returned one per poll."""

    def __init__(self, upload=None, install=None, statuses=()):
        self.upload = upload or Resp(200, {"pak_id": "NSXFederation-1140"})
        self.install = install or Resp(200, {})
        self.statuses = list(statuses) or [Resp(200, {"cluster_pak_install_status": "COMPLETED"})]
        self.calls = []

    def session(self):
        fake = self

        class Session:
            def __init__(self):
                self.headers, self.auth, self.verify = {}, None, True

            def post(self, url, **kw):
                fake.calls.append(("POST", url, kw, self.auth, self.verify))
                return fake.upload if url.endswith("/reserved/operation/upload") else fake.install

            def get(self, url, **kw):
                fake.calls.append(("GET", url, kw, self.auth, self.verify))
                return fake.statuses.pop(0) if len(fake.statuses) > 1 else fake.statuses[0]
        return Session


@pytest.fixture
def casa(monkeypatch, tmp_path):
    def make(**kw):
        mod = importlib.util.module_from_spec(SPEC)
        SPEC.loader.exec_module(mod)
        fake = FakeCasa(**kw)
        monkeypatch.setattr(mod.requests, "Session", fake.session())
        monkeypatch.setattr(mod.time, "sleep", lambda s: None)
        pak = tmp_path / "NSXFederation_1.14.0.pak"
        pak.write_bytes(b"PK\x03\x04 not a real pack")
        monkeypatch.setenv("OPS_HOST", "ops.example.test")
        monkeypatch.setenv("OPS_PW", "secret")
        monkeypatch.setenv("FEDMP_UNSIGNED_PAK_ENABLED", "1")
        return mod, fake, str(pak)
    return make


def test_the_install_uploads_installs_and_waits_for_the_status(casa):
    mod, fake, pak = casa(statuses=[Resp(200, {"cluster_pak_install_status": "CANDIDATE"}),
                                    Resp(200, {"cluster_pak_install_status": "IN_PROGRESS"}),
                                    Resp(200, {"cluster_pak_install_status": "COMPLETED"})])
    assert mod.main(["install_pak.py", pak]) == 0
    upload, install = fake.calls[0], fake.calls[1]
    assert upload[1] == "https://ops.example.test/casa/upgrade/cluster/pak/reserved/operation/upload"
    assert upload[2]["data"]["pak_handling_advice"] == "CLOBBER" and "contents" in upload[2]["files"]
    assert upload[3] == ("admin", "secret") and upload[4] is True  # basic auth, certificate checked
    assert install[1].endswith("/casa/upgrade/cluster/pak/NSXFederation-1140/operation/install")
    assert [c[1] for c in fake.calls[2:]] == ["https://ops.example.test/casa/upgrade/cluster/pak/NSXFederation-1140/status"] * 3


def test_without_the_unsigned_pak_confirmation_nothing_is_uploaded(casa, monkeypatch, capsys):
    mod, fake, pak = casa()
    monkeypatch.delenv("FEDMP_UNSIGNED_PAK_ENABLED")
    with pytest.raises(SystemExit) as e:
        mod.main(["install_pak.py", pak])
    assert e.value.code == 3 and fake.calls == []
    assert "KB 415279" in capsys.readouterr().err


def test_a_refused_signature_stops_with_the_kb(casa, capsys):
    mod, fake, pak = casa(upload=Resp(400, None, "No signature found on PAK file"))
    with pytest.raises(SystemExit) as e:
        mod.main(["install_pak.py", pak])
    assert e.value.code == 3 and "KB 415279" in capsys.readouterr().err
    assert len(fake.calls) == 1  # no install call


def test_a_failed_install_and_a_refused_login_are_errors(casa, capsys):
    mod, _, pak = casa(statuses=[Resp(200, {"cluster_pak_install_status": "FAILED"})])
    with pytest.raises(SystemExit) as e:
        mod.main(["install_pak.py", pak])
    assert e.value.code == 1 and "install failed" in capsys.readouterr().err
    mod, _, pak = casa(upload=Resp(401, None, "Unauthorized"))
    with pytest.raises(SystemExit) as e:
        mod.main(["install_pak.py", pak])
    assert e.value.code == 1 and "refused the login" in capsys.readouterr().err


def test_a_node_in_error_fails_the_install_and_an_upload_without_id_is_an_error(casa, capsys):
    mod, _, pak = casa(statuses=[Resp(200, {"cluster_pak_install_status": "IN_PROGRESS",
                                            "node_pak_install_status": [{"pak_state": "ERROR"}]})])
    with pytest.raises(SystemExit):
        mod.main(["install_pak.py", pak])
    mod, _, pak = casa(upload=Resp(200, {"something": "else"}))
    with pytest.raises(SystemExit):
        mod.main(["install_pak.py", pak])
    assert "without a pak_id" in capsys.readouterr().err


def test_extra_fields_from_the_appliance_guide_and_the_ca_file(casa, monkeypatch):
    mod, fake, pak = casa()
    monkeypatch.setenv("FEDMP_CASA_UPLOAD_FIELDS", '{"ignore_signature": "true"}')
    monkeypatch.setenv("FEDMP_CASA_INSTALL_BODY", '{"force_content_update": true}')
    monkeypatch.setenv("OPS_CA", "/etc/pki/ops-ca.pem")
    assert mod.main(["install_pak.py", pak]) == 0
    assert fake.calls[0][2]["data"] == {"pak_handling_advice": "CLOBBER", "ignore_signature": "true"}
    assert fake.calls[1][2]["json"] == {"force_content_update": True} and fake.calls[0][4] == "/etc/pki/ops-ca.pem"


def test_install_unsigned_stops_before_anything_without_the_confirmation(tmp_path):
    import subprocess
    pak = tmp_path / "x.pak"
    pak.write_bytes(b"x")
    env = dict(os.environ, OPS_HOST="ops.example.test", OPS_PW="secret", FEDMP_VERIFY="0")
    env.pop("FEDMP_UNSIGNED_PAK_ENABLED", None)
    r = subprocess.run([os.path.join(ROOT, "install", "install_unsigned.sh"), str(pak)], env=env,
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 3 and "KB 415279" in r.stderr and "ENABLE UNSIGNED PAK INSTALLATION" in r.stderr
