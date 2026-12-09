"""install/verify_pak.sh itself, with a fake cosign on the PATH (no network, no registry).

By default the script needs no cosign: it checks the checksum and reads the pack. The signature check is optional
(FEDMP_VERIFY=1).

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


# ---- the default: no cosign, no Docker, no network
def run_without_cosign(tmp_path, pak, **env):
    """PATH holds only what the default check needs: no cosign and no docker can be found."""
    shim = tmp_path / "nocosign"
    shim.mkdir(exist_ok=True)
    for tool in ("python3", "sha256sum", "awk", "cut", "tr", "grep", "dirname", "basename"):
        src = subprocess.run(["bash", "-c", f"command -v {tool}"], capture_output=True, text=True).stdout.strip()
        if src and not (shim / tool).exists():
            (shim / tool).symlink_to(src)
    full = {k: v for k, v in os.environ.items() if not k.startswith("FEDMP_")}
    full.update(PATH=str(shim), **env)
    return subprocess.run(["/bin/bash", SCRIPT, str(pak)], env=full, capture_output=True, text=True, timeout=60)


def with_sha256(p):
    """The <pack>.sha256 the GitHub release carries, next to the pack."""
    (p.parent / (p.name + ".sha256")).write_text(f"{sha(p)}  {p.name}\n")
    return p


def test_by_default_a_released_pack_installs_without_cosign(tmp_path):
    r = run_without_cosign(tmp_path, with_sha256(make_pak(tmp_path, bundle=True)))
    assert r.returncode == 0, r.stderr
    assert f"adapter image: ghcr.io/sorinplaton/nsxfederation@{DIGEST}" in r.stdout
    assert "signatures: not checked" in r.stdout


def test_by_default_a_rewritten_pack_installs_on_its_recorded_checksum_without_cosign(tmp_path):
    p = make_pak(tmp_path, image=OTHER)
    r = run_without_cosign(tmp_path, p, FEDMP_PAK_SHA256=sha(p).upper())
    assert r.returncode == 0, r.stderr
    assert "matches the recorded value" in r.stdout and "registry.example.test/vcfops-approved/nsxfederation@" in r.stdout


def test_by_default_a_pack_without_any_checksum_is_refused(tmp_path):
    for image, bundle in ((OTHER, False), (RELEASE, True), (RELEASE, False)):
        r, calls = run(tmp_path, make_pak(tmp_path, image=image, bundle=bundle))
        assert r.returncode == 1 and calls == [] and "Not installing: no checksum" in r.stderr, (image, bundle)
        assert "FEDMP_ALLOW_UNCHECKED=1" in r.stderr


def test_allow_unchecked_installs_a_pack_without_any_checksum_with_a_warning(tmp_path):
    r, calls = run(tmp_path, make_pak(tmp_path, image=OTHER), FEDMP_ALLOW_UNCHECKED="1")
    assert r.returncode == 0, r.stderr
    assert calls == [] and "pack checksum: not checked (FEDMP_ALLOW_UNCHECKED=1)" in r.stdout
    assert "WARNING: no checksum was checked" in r.stderr
    r, _ = run(tmp_path, make_pak(tmp_path, image=OTHER), FEDMP_ALLOW_UNCHECKED="yes")
    assert r.returncode == 1  # only 1 allows it


def test_the_pack_signature_can_stand_in_for_a_missing_checksum(tmp_path):
    r, calls = run(tmp_path, make_pak(tmp_path, bundle=True), FEDMP_VERIFY="1")
    assert r.returncode == 0 and "the signature of the pack is checked below instead" in r.stdout, r.stderr
    assert [c.split()[0] for c in calls] == ["verify-blob", "verify"]
    r, _ = run(tmp_path, make_pak(tmp_path, bundle=True), blob_rc=1, FEDMP_VERIFY="1")
    assert r.returncode == 1


def test_the_sha256sums_next_to_the_pack_is_checked(tmp_path):
    p = make_pak(tmp_path)
    (tmp_path / "SHA256SUMS").write_text(f"{sha(p)}  {p.name}\n")
    r = run_without_cosign(tmp_path, p)
    assert r.returncode == 0 and "matches SHA256SUMS" in r.stdout, r.stderr
    (tmp_path / "SHA256SUMS").write_text(f"{'0' * 64}  {p.name}\n")
    r = run_without_cosign(tmp_path, p)
    assert r.returncode == 1 and "MISMATCH" in r.stderr and "SHA256SUMS" in r.stderr


def test_a_sha256sums_that_also_lists_repack_is_read_for_the_pack(tmp_path):
    """From 1.14.4 the pack image carries repack.py, and SHA256SUMS lists it next to the pack, in either order."""
    p = make_pak(tmp_path)
    other = f"{'1' * 64}  repack.py\n"
    for text in (f"{sha(p)}  {p.name}\n{other}", f"{other}{sha(p)}  {p.name}\n"):
        (tmp_path / "SHA256SUMS").write_text(text)
        r = run_without_cosign(tmp_path, p)
        assert r.returncode == 0 and "matches SHA256SUMS" in r.stdout, r.stderr
    (tmp_path / "SHA256SUMS").write_text(f"{'0' * 64}  {p.name}\n{sha(p)}  repack.py\n")   # the hash of another line
    r = run_without_cosign(tmp_path, p)
    assert r.returncode == 1 and "MISMATCH" in r.stderr


def test_the_sha256_file_of_the_github_release_is_checked(tmp_path):
    p = make_pak(tmp_path)
    side = tmp_path / (p.name + ".sha256")
    side.write_text(f"{sha(p)}  {p.name}\n")
    r = run_without_cosign(tmp_path, p)
    assert r.returncode == 0 and f"matches {side.name}" in r.stdout, r.stderr
    side.write_text(f"{'0' * 64}  {p.name}\n")
    r = run_without_cosign(tmp_path, p)
    assert r.returncode == 1 and "MISMATCH" in r.stderr


def test_a_sha256sums_that_does_not_list_the_pack_is_ignored_with_a_warning(tmp_path):
    p = make_pak(tmp_path, image=OTHER)
    (tmp_path / "SHA256SUMS").write_text(f"{'0' * 64}  NSXFederation_1.0.0.pak\n")
    r = run_without_cosign(tmp_path, p)
    assert r.returncode == 1 and "Not installing: no checksum" in r.stderr
    assert "does not list NSXFederation_9.9.9.pak" in r.stderr
    r = run_without_cosign(tmp_path, p, FEDMP_ALLOW_UNCHECKED="1")
    assert r.returncode == 0 and "pack checksum: not checked" in r.stdout, r.stderr


def test_the_sha256_file_counts_whatever_name_its_line_gives(tmp_path):
    p = make_pak(tmp_path)
    side = tmp_path / (p.name + ".sha256")
    for text in (f"{sha(p)}\n", f"{sha(p)}  renamed.pak\n", f"{sha(p).upper()}  {p.name}\r\n"):
        side.write_text(text)
        r = run_without_cosign(tmp_path, p)
        assert r.returncode == 0 and f"matches {side.name}" in r.stdout, (text, r.stderr)
    side.write_text(f"{'0' * 64}\n")
    r = run_without_cosign(tmp_path, p)
    assert r.returncode == 1 and "MISMATCH" in r.stderr


def test_a_sha256_file_without_a_checksum_stops_the_install(tmp_path):
    p = make_pak(tmp_path)
    (tmp_path / (p.name + ".sha256")).write_text("see the release page\n")
    r = run_without_cosign(tmp_path, p)
    assert r.returncode == 1 and "holds no SHA-256" in r.stderr


def test_the_sha256_file_wins_over_sha256sums(tmp_path):
    p = make_pak(tmp_path)
    (tmp_path / (p.name + ".sha256")).write_text(f"{sha(p)}  {p.name}\n")
    (tmp_path / "SHA256SUMS").write_text(f"{'0' * 64}  {p.name}\n")
    r = run_without_cosign(tmp_path, p)
    assert r.returncode == 0 and f"matches {p.name}.sha256" in r.stdout, r.stderr


def test_sha256sums_with_windows_line_ends_is_read(tmp_path):
    p = make_pak(tmp_path)
    (tmp_path / "SHA256SUMS").write_bytes(f"{sha(p)}  {p.name}\r\n".encode())
    r = run_without_cosign(tmp_path, p)
    assert r.returncode == 0 and "matches SHA256SUMS" in r.stdout, r.stderr


def test_the_recorded_checksum_may_be_pasted_as_sha256sum_prints_it(tmp_path):
    p = make_pak(tmp_path, image=OTHER)
    for value in (f"{sha(p)} ", f"{sha(p)}  {p.name}"):
        r = run_without_cosign(tmp_path, p, FEDMP_PAK_SHA256=value)
        assert r.returncode == 0 and "matches the recorded value" in r.stdout, (value, r.stderr)
    r = run_without_cosign(tmp_path, p, FEDMP_PAK_SHA256="abc")
    assert r.returncode == 1 and "is not a SHA-256" in r.stderr


def test_a_checksum_file_still_counts_with_the_signature_check_off(tmp_path):
    p = make_pak(tmp_path, image=OTHER)
    (tmp_path / (p.name + ".sha256")).write_text(f"{'0' * 64}  {p.name}\n")
    r = run_without_cosign(tmp_path, p, FEDMP_VERIFY="0")
    assert r.returncode == 1 and "MISMATCH" in r.stderr


def test_an_unknown_verify_value_is_refused(tmp_path):
    for value in ("false", "no", "off", "AUTO", "2"):
        r, calls = run(tmp_path, make_pak(tmp_path), FEDMP_VERIFY=value)
        assert r.returncode == 1 and calls == [] and "FEDMP_VERIFY must be 0" in r.stderr, value


def test_the_expected_release_is_ignored_without_the_signature_check(tmp_path):
    r, calls = run(tmp_path, with_sha256(make_pak(tmp_path)), FEDMP_RELEASE="latest")
    assert r.returncode == 0 and calls == [], r.stderr


def test_the_recorded_checksum_wins_over_sha256sums(tmp_path):
    p = make_pak(tmp_path)
    (tmp_path / "SHA256SUMS").write_text(f"{'0' * 64}  {p.name}\n")
    r = run_without_cosign(tmp_path, p, FEDMP_PAK_SHA256=sha(p))
    assert r.returncode == 0 and "matches the recorded value" in r.stdout, r.stderr


def test_without_cosign_or_docker_the_optional_check_says_what_is_missing(tmp_path):
    r = run_without_cosign(tmp_path, with_sha256(make_pak(tmp_path)), FEDMP_VERIFY="1")
    assert r.returncode == 1 and "neither cosign nor docker" in r.stderr


# ---- the optional signature check, FEDMP_VERIFY=1
def test_a_released_pack_with_its_bundle_has_both_signatures_checked(tmp_path):
    r, calls = run(tmp_path, make_pak(tmp_path, bundle=True), FEDMP_VERIFY="1")
    assert r.returncode == 0, r.stderr
    assert [c.split()[0] for c in calls] == ["verify-blob", "verify"]
    assert "pack signature: verified" in r.stdout and f"adapter image signature: verified (ghcr.io/sorinplaton/nsxfederation@{DIGEST})" in r.stdout
    for c in calls:  # the identity is the release workflow of a v* tag, and the issuer is exactly GitHub's
        args = c.split()
        assert "release\\.yml@refs/tags/v[0-9]+" in args[args.index("--certificate-identity-regexp") + 1]
        assert args[args.index("--certificate-oidc-issuer") + 1] == "https://token.actions.githubusercontent.com"


def test_a_released_pack_whose_pack_signature_fails_is_refused(tmp_path):
    r, _ = run(tmp_path, make_pak(tmp_path, bundle=True), blob_rc=1, FEDMP_VERIFY="1")
    assert r.returncode == 1 and "pack signature: FAILED" in r.stderr and "Not installing" in r.stderr


def test_a_released_pack_whose_image_signature_fails_is_refused(tmp_path):
    r, _ = run(tmp_path, make_pak(tmp_path, bundle=True), image_rc=1, FEDMP_VERIFY="1")
    assert r.returncode == 1 and "adapter image signature: FAILED" in r.stderr


def test_removing_the_bundle_of_a_released_pack_does_not_skip_the_image_check(tmp_path):
    p = make_pak(tmp_path)
    r, calls = run(tmp_path, p, FEDMP_VERIFY="1", FEDMP_PAK_SHA256=sha(p))
    assert r.returncode == 0, r.stderr
    assert [c.split()[0] for c in calls] == ["verify"] and "pack signature: not checked" in r.stdout
    r, _ = run(tmp_path, p, image_rc=1, FEDMP_VERIFY="1", FEDMP_PAK_SHA256=sha(p))
    assert r.returncode == 1


def test_the_expected_release_is_part_of_the_identity(tmp_path):
    r, calls = run(tmp_path, make_pak(tmp_path, bundle=True), FEDMP_RELEASE="1.14.0", FEDMP_VERIFY="1")
    assert r.returncode == 0, r.stderr
    assert all("release\\.yml@refs/tags/v1\\.14\\.0$" in c for c in calls)
    r, _ = run(tmp_path, make_pak(tmp_path, bundle=True), FEDMP_RELEASE="latest", FEDMP_VERIFY="1")
    assert r.returncode == 1 and "FEDMP_RELEASE must look like" in r.stderr


def test_auto_is_kept_as_another_name_for_the_signature_check(tmp_path):
    r, calls = run(tmp_path, make_pak(tmp_path, bundle=True), FEDMP_VERIFY="auto")
    assert r.returncode == 0 and [c.split()[0] for c in calls] == ["verify-blob", "verify"], r.stderr


# ---- checksums
def test_a_wrong_checksum_stops_everything_even_with_the_check_switched_off(tmp_path):
    p = make_pak(tmp_path, image=OTHER)
    for extra in ({}, {"FEDMP_VERIFY": "0"}, {"FEDMP_VERIFY": "1"}):
        r, calls = run(tmp_path, p, FEDMP_PAK_SHA256="0" * 64, **extra)
        assert r.returncode == 1 and calls == [] and "MISMATCH" in r.stderr


def test_no_cosign_call_is_made_unless_asked(tmp_path):
    for extra in ({}, {"FEDMP_VERIFY": "0"}):
        r, calls = run(tmp_path, with_sha256(make_pak(tmp_path, bundle=True)), **extra)
        assert r.returncode == 0 and calls == [] and "signatures: not checked" in r.stdout, r.stderr


def test_required_mode_checks_the_image_of_any_pack_in_the_registry_named(tmp_path):
    p = make_pak(tmp_path, image=OTHER)
    r, calls = run(tmp_path, p, FEDMP_VERIFY="1", FEDMP_PAK_SHA256=sha(p),
                   FEDMP_IMAGE_REPO="registry.example.test/vcfops-approved/nsxfederation")
    assert r.returncode == 0, r.stderr
    assert len(calls) == 1 and calls[0].endswith(f"registry.example.test/vcfops-approved/nsxfederation@{DIGEST}")
    r, _ = run(tmp_path, p, image_rc=1, FEDMP_VERIFY="1", FEDMP_PAK_SHA256=sha(p))
    assert r.returncode == 1


def test_a_file_that_is_not_a_pack_is_refused(tmp_path):
    p = tmp_path / "x.pak"
    p.write_bytes(b"not a zip")
    r, calls = run(tmp_path, p)
    assert r.returncode == 1 and calls == []
    r, _ = run(tmp_path, tmp_path / "missing.pak")
    assert r.returncode == 1 and "no such pack" in r.stderr
