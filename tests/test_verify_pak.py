"""install/verify_pak.sh itself, with a fake cosign on the PATH (no network, no registry).

The fake logs its arguments and ends with the exit code of COSIGN_BLOB_RC (verify-blob) or COSIGN_IMAGE_RC (verify).
The packs are built here: a zip that holds adapter.zip, which holds the .conf naming the adapter image."""
import hashlib
import io
import os
import subprocess
import zipfile

from conftest import ROOT

SCRIPT = os.path.join(ROOT, "install", "verify_pak.sh")
DIGEST = "sha256:" + "ab" * 32
RELEASE = ("ghcr.io", "/sorinplaton/nsxfederation")
OTHER = ("registry.example.test", "/vcfops-approved/nsxfederation")

def make_pak(tmp_path, image=RELEASE, bundle=False):
    inner = io.BytesIO()
    with zipfile.ZipFile(inner, "w") as z:
        z.writestr("NSXFederation.conf", f"KINDKEY=NSXFederation\nREGISTRY={image[0]}\nREPOSITORY={image[1]}\nDIGEST={DIGEST}\n")
    p = tmp_path / "NSXFederation_9.9.9.pak"
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("adapter.zip", inner.getvalue())
        z.writestr("manifest.txt", '{"version": "9.9.9"}')
    if bundle:
        (tmp_path / (p.name + ".sigstore.json")).write_text("{}")
    return p


def run(tmp_path, pak, blob_rc=0, image_rc=0, **env):
    shim = tmp_path / "bin"
    shim.mkdir(exist_ok=True)
    log = tmp_path / "cosign.log"
    (shim / "cosign").write_text(
        f'#!/bin/bash\necho "$*" >> {log}\n[ "$1" = verify-blob ] && exit ${{COSIGN_BLOB_RC:-0}}\nexit ${{COSIGN_IMAGE_RC:-0}}\n')
    (shim / "cosign").chmod(0o755)
    full = {k: v for k, v in os.environ.items() if not k.startswith("FEDMP_")}
    full.update(PATH=f"{shim}:{os.environ['PATH']}", COSIGN_BLOB_RC=str(blob_rc), COSIGN_IMAGE_RC=str(image_rc), **env)
    r = subprocess.run(["bash", SCRIPT, str(pak)], env=full, capture_output=True, text=True, timeout=60)
    calls = log.read_text().splitlines() if log.exists() else []
    return r, calls


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


# ---- a released pack
def test_a_released_pack_with_its_bundle_has_both_signatures_checked(tmp_path):
    r, calls = run(tmp_path, make_pak(tmp_path, bundle=True))
    assert r.returncode == 0, r.stderr
    assert [c.split()[0] for c in calls] == ["verify-blob", "verify"]
    assert "pack signature: verified" in r.stdout and f"adapter image signature: verified (ghcr.io/sorinplaton/nsxfederation@{DIGEST})" in r.stdout
    for c in calls:  # the identity is the release workflow of a v* tag, and the issuer is exactly GitHub's
        args = c.split()
        assert "release\\.yml@refs/tags/v[0-9]+" in args[args.index("--certificate-identity-regexp") + 1]
        assert args[args.index("--certificate-oidc-issuer") + 1] == "https://token.actions.githubusercontent.com"


def test_a_released_pack_whose_pack_signature_fails_is_refused(tmp_path):
    r, _ = run(tmp_path, make_pak(tmp_path, bundle=True), blob_rc=1)
    assert r.returncode == 1 and "pack signature: FAILED" in r.stderr and "Not installing" in r.stderr


def test_a_released_pack_whose_image_signature_fails_is_refused(tmp_path):
    r, _ = run(tmp_path, make_pak(tmp_path, bundle=True), image_rc=1)
    assert r.returncode == 1 and "adapter image signature: FAILED" in r.stderr


def test_removing_the_bundle_of_a_released_pack_does_not_skip_the_image_check(tmp_path):
    r, calls = run(tmp_path, make_pak(tmp_path))
    assert r.returncode == 0, r.stderr
    assert [c.split()[0] for c in calls] == ["verify"] and "pack signature: not checked" in r.stdout
    r, _ = run(tmp_path, make_pak(tmp_path), image_rc=1)
    assert r.returncode == 1


def test_the_expected_release_is_part_of_the_identity(tmp_path):
    r, calls = run(tmp_path, make_pak(tmp_path, bundle=True), FEDMP_RELEASE="1.14.0")
    assert r.returncode == 0, r.stderr
    assert all("release\\.yml@refs/tags/v1\\.14\\.0$" in c for c in calls)
    r, _ = run(tmp_path, make_pak(tmp_path, bundle=True), FEDMP_RELEASE="latest")
    assert r.returncode == 1 and "FEDMP_RELEASE must look like" in r.stderr


# ---- a pack no signature covers: a rewritten pack, a build of your own, or a tampered pack repointed at another registry
def test_a_pack_that_names_another_registry_and_has_no_bundle_is_refused(tmp_path):
    r, calls = run(tmp_path, make_pak(tmp_path, image=OTHER))
    assert r.returncode == 1 and calls == []
    assert "cannot be verified" in r.stderr and "FEDMP_PAK_SHA256" in r.stderr and "FEDMP_VERIFY=0" in r.stderr


def test_it_is_accepted_on_the_checksum_the_organisation_recorded(tmp_path):
    p = make_pak(tmp_path, image=OTHER)
    r, calls = run(tmp_path, p, FEDMP_PAK_SHA256=sha(p).upper())
    assert r.returncode == 0, r.stderr
    assert calls == [] and "matches the recorded value" in r.stdout and "accepted on its checksum" in r.stdout


def test_a_wrong_checksum_stops_everything_even_with_the_check_switched_off(tmp_path):
    p = make_pak(tmp_path, image=OTHER)
    for extra in ({}, {"FEDMP_VERIFY": "0"}, {"FEDMP_VERIFY": "1"}):
        r, calls = run(tmp_path, p, FEDMP_PAK_SHA256="0" * 64, **extra)
        assert r.returncode == 1 and calls == [] and "MISMATCH" in r.stderr


def test_it_is_installed_without_a_check_only_when_asked_on_purpose(tmp_path):
    r, calls = run(tmp_path, make_pak(tmp_path, image=OTHER), FEDMP_VERIFY="0")
    assert r.returncode == 0 and calls == [] and "signature check skipped (FEDMP_VERIFY=0)" in r.stdout


def test_required_mode_checks_the_image_of_any_pack_in_the_registry_named(tmp_path):
    p = make_pak(tmp_path, image=OTHER)
    r, calls = run(tmp_path, p, FEDMP_VERIFY="1", FEDMP_IMAGE_REPO="registry.example.test/vcfops-approved/nsxfederation")
    assert r.returncode == 0, r.stderr
    assert len(calls) == 1 and calls[0].endswith(f"registry.example.test/vcfops-approved/nsxfederation@{DIGEST}")
    r, _ = run(tmp_path, p, image_rc=1, FEDMP_VERIFY="1")
    assert r.returncode == 1


def test_a_file_that_is_not_a_pack_is_refused(tmp_path):
    p = tmp_path / "x.pak"
    p.write_bytes(b"not a zip")
    r, calls = run(tmp_path, p)
    assert r.returncode == 1 and calls == []
    r, _ = run(tmp_path, tmp_path / "missing.pak")
    assert r.returncode == 1 and "no such pack" in r.stderr
