"""install/cluster_ca.py, end to end, with a fake ssh and a fake docker on the PATH: no cloud proxy needed.

The fake ssh runs the remote command with bash, on a folder per host under the test folder in place of
/etc/docker/certs.d, so the shell lines the script sends are run for real. The fake docker succeeds, or fails with
the message in FAKE_PULL_<host> (dots as underscores). An unreachable host is one named in FAKE_DOWN."""
import io
import os
import subprocess
import sys
import zipfile

import pytest

from conftest import ROOT

sys.path.insert(0, os.path.join(ROOT, "install"))
import cluster_ca  # noqa: E402

DIGEST = "sha256:" + "ab" * 32
REG = "artifactory.example.test"
IMAGE = f"{REG}/vcfops-approved/nsxfederation@{DIGEST}"
CA = b"-----BEGIN CERTIFICATE-----\nMIIBinternal\n-----END CERTIFICATE-----\n"
OTHER_CA = b"-----BEGIN CERTIFICATE-----\nMIIBother\n-----END CERTIFICATE-----\n"


@pytest.fixture
def lab(tmp_path, monkeypatch):
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    root = tmp_path / "proxies"
    log = tmp_path / "calls.log"
    (bin_ / "ssh").write_text(f"""#!/bin/bash
target="${{@: -2:1}}"; cmd="${{@: -1}}"; host="${{target#*@}}"
echo "$target :: $cmd" >> {log}
case " $FAKE_DOWN " in *" $host "*) echo "ssh: connect to host $host port 22: No route to host" >&2; exit 255;; esac
mkdir -p {root}/$host/certs.d
export FAKE_HOST="$host"
exec bash -c "${{cmd//\\/etc\\/docker\\/certs.d/{root}/$host/certs.d}}"
""")
    (bin_ / "docker").write_text("""#!/bin/bash
[ "$1" = pull ] || exit 2
[ -n "$DOCKER_CONFIG" ] && [ -d "$DOCKER_CONFIG" ] || { echo "no empty client configuration" >&2; exit 3; }
v="FAKE_PULL_${FAKE_HOST//[.-]/_}"
[ -n "${!v:-}" ] && { echo "Error response from daemon: ${!v}" >&2; exit 1; }
echo "$2: Pulling from vcfops-approved/nsxfederation"; echo "Status: Downloaded newer image for $2"
""")
    for f in ("ssh", "docker"):
        (bin_ / f).chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_}:{os.environ['PATH']}")
    monkeypatch.delenv("FEDMP_SSH_OPTS", raising=False)
    (tmp_path / "ca.crt").write_bytes(CA)
    (tmp_path / "hosts").write_text("# collector group site-a\ncp1.example.test\ncp2.example.test   # added in March\n\n")

    class Lab:
        path = tmp_path

        def ca_file(self, host):
            p = root / host / "certs.d" / REG / "ca.crt"
            return p.read_bytes() if p.exists() else None

        def put(self, host, data):
            p = root / host / "certs.d" / REG
            p.mkdir(parents=True, exist_ok=True)
            (p / "ca.crt").write_bytes(data)

        def calls(self):
            return log.read_text().splitlines() if log.exists() else []

        def run(self, *args, capsys=None):
            rc = cluster_ca.main(["--ca", str(tmp_path / "ca.crt"), "--hosts", str(tmp_path / "hosts"), *args])
            return rc
    return Lab()


def test_writes_the_ca_on_every_member_and_pulls(lab, capsys):
    assert lab.run("--image", IMAGE) == 0
    out = capsys.readouterr().out
    for h in ("cp1.example.test", "cp2.example.test"):
        assert lab.ca_file(h) == CA
    assert out.count("CA file: written") == 2 and out.count("pulled without a login") == 2
    assert "All 2 cloud proxies" in out
    assert all(c.startswith("root@") for c in lab.calls())


def test_second_run_changes_nothing(lab, capsys):
    lab.run("--image", IMAGE)
    capsys.readouterr()
    assert lab.run("--image", IMAGE) == 0
    assert capsys.readouterr().out.count("already in place") == 2
    assert not any("cat >" in c for c in lab.calls()[-4:])


def test_check_writes_nothing_and_fails_on_a_missing_ca(lab, capsys):
    lab.put("cp1.example.test", CA)
    assert lab.run("--image", IMAGE, "--check") == 1
    out = capsys.readouterr().out
    assert lab.ca_file("cp2.example.test") is None
    assert "CA file: missing" in out and "already in place" in out and "1 of 2" in out
    assert not any("cat >" in c for c in lab.calls())


def test_a_different_ca_is_left_alone_without_replace(lab, capsys):
    lab.put("cp2.example.test", OTHER_CA)
    assert lab.run("--image", IMAGE) == 1
    out = capsys.readouterr().out
    assert lab.ca_file("cp2.example.test") == OTHER_CA
    assert "left alone (--replace" in out
    assert lab.ca_file("cp1.example.test") == CA  # the other member is still done


def test_replace_keeps_the_old_file(lab, capsys, tmp_path):
    lab.put("cp2.example.test", OTHER_CA)
    assert lab.run("--image", IMAGE, "--replace") == 0
    assert lab.ca_file("cp2.example.test") == CA
    backups = list((tmp_path / "proxies" / "cp2.example.test" / "certs.d" / REG).glob("ca.crt.bak-*"))
    assert len(backups) == 1 and backups[0].read_bytes() == OTHER_CA


def test_a_failed_pull_is_reported_with_its_cause(lab, capsys, monkeypatch):
    monkeypatch.setenv("FAKE_PULL_cp2_example_test", "x509: certificate signed by unknown authority")
    assert lab.run("--image", IMAGE) == 1
    out = capsys.readouterr().out
    assert "FAIL cp2.example.test" in out and "OK   cp1.example.test" in out
    assert "folder name differs from REGISTRY" in out


def test_an_unreachable_member_does_not_stop_the_others(lab, capsys, monkeypatch):
    monkeypatch.setenv("FAKE_DOWN", "cp1.example.test")
    assert lab.run("--image", IMAGE) == 1
    out = capsys.readouterr().out
    assert "SSH failed: ssh: connect to host cp1.example.test" in out
    assert lab.ca_file("cp2.example.test") == CA


def test_image_and_registry_come_from_the_pack(lab, capsys, tmp_path):
    inner = io.BytesIO()
    with zipfile.ZipFile(inner, "w") as z:
        z.writestr("NSXFederation.conf",
                   f"KINDKEY=NSXFederation\nREGISTRY={REG}:8443\nREPOSITORY=/vcfops-approved/nsxfederation\nDIGEST={DIGEST}\n")
    pak = tmp_path / "NSXFederation_1.14.0_site.pak"
    with zipfile.ZipFile(pak, "w") as z:
        z.writestr("adapter.zip", inner.getvalue())
    assert lab.run("--pak", str(pak), "--list") == 0
    out = capsys.readouterr().out
    assert f"image: {REG}:8443/vcfops-approved/nsxfederation@{DIGEST}" in out
    assert f"/etc/docker/certs.d/{REG}:8443/" in out
    assert lab.calls() == []  # --list touches no cloud proxy


@pytest.mark.parametrize("image", [f"{REG}/x:latest", f"{REG}/x@sha256:abc", f"{REG};rm -rf /x/x@{DIGEST}"])
def test_refuses_an_image_not_by_digest(lab, image):
    with pytest.raises(SystemExit):
        lab.run("--image", image)


def test_refuses_a_file_that_is_not_a_certificate(lab, tmp_path):
    (tmp_path / "ca.crt").write_text("not a certificate")
    with pytest.raises(SystemExit):
        lab.run("--image", IMAGE)
    assert lab.calls() == []


def test_members_from_a_collector_group(monkeypatch, capsys):
    class FakeOps:
        def __init__(self, *a):
            pass

        def get(self, path, params=None):
            if path == "/api/collectorgroups":
                return {"collectorGroups": [{"id": "g1", "name": "site-a-cloud-proxies", "collectorId": [3, 4]},
                                            {"id": "g2", "name": "other", "collectorId": [5]}]}
            assert path == "/api/collectors"
            return {"collector": [{"id": "3", "name": "cp1", "hostName": "10.0.0.3"},
                                  {"id": "4", "name": "cp2", "hostName": "10.0.0.4"},
                                  {"id": "5", "name": "cp3", "hostName": "10.0.0.5"}]}
    import cleanup_content
    monkeypatch.setattr(cleanup_content, "Ops", FakeOps)
    monkeypatch.setenv("OPS_HOST", "ops.example.test")
    monkeypatch.setenv("OPS_PW", "x")
    assert cluster_ca.hosts_from_group("site-a-cloud-proxies") == ["10.0.0.3", "10.0.0.4"]
    with pytest.raises(SystemExit, match="no collector group named 'nope'"):
        cluster_ca.hosts_from_group("nope")


def test_runs_as_a_command():
    r = subprocess.run([sys.executable, os.path.join(ROOT, "install", "cluster_ca.py"), "--help"],
                       capture_output=True, text=True)
    assert r.returncode == 0 and "--check" in r.stdout
