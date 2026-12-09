"""What the pack image carries next to the .pak: tools/repack.py, listed in SHA256SUMS.

An install from an internal registry rewrites the registry address in the pack with repack.py. The script comes out
of the pack image with the pack, so that host needs no access to GitHub. It must run with python3 alone."""
import io
import os
import subprocess
import sys
import zipfile

from conftest import ROOT

REPACK = os.path.join(ROOT, "tools", "repack.py")
DIGEST = "sha256:" + "ab" * 32


def make_pak(tmp_path):
    inner = io.BytesIO()
    with zipfile.ZipFile(inner, "w") as z:
        z.writestr("NSXFederation.conf", f"KINDKEY=NSXFederation\nREGISTRY=ghcr.io\nREPOSITORY=/sorinplaton/nsxfederation\nDIGEST={DIGEST}\n")
        z.writestr("conf/describe.xml", "<AdapterKind/>")
    p = tmp_path / "NSXFederation_9.9.9.pak"
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("adapter.zip", inner.getvalue())
        z.writestr("manifest.txt", '{"version": "9.9.9"}')
    return p


def conf(pak):
    inner = zipfile.ZipFile(io.BytesIO(zipfile.ZipFile(pak).read("adapter.zip")))
    return inner.read("NSXFederation.conf").decode().splitlines()


def test_repack_runs_with_the_standard_library_alone(tmp_path):
    """-I -S: no site-packages, no environment. The host that rewrites the pack has python3 and nothing else."""
    p = make_pak(tmp_path)
    r = subprocess.run([sys.executable, "-I", "-S", REPACK, str(p), "artifactory.example.test", "vcfops-approved/nsxfederation"],
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    want = ["KINDKEY=NSXFederation", "REGISTRY=artifactory.example.test", "REPOSITORY=/vcfops-approved/nsxfederation", f"DIGEST={DIGEST}"]
    assert conf(p) == want                                  # the address changed, the digest did not
    assert all(line in r.stdout.splitlines() for line in want)   # and the guide reads the three lines from the output
    assert zipfile.ZipFile(p).read("manifest.txt") == b'{"version": "9.9.9"}'


def test_the_pack_image_carries_repack_and_its_checksum():
    """The Dockerfile copies repack.py into /pak, and the build lists it in SHA256SUMS and runs the copy it took out."""
    dockerfile = open(os.path.join(ROOT, "pak-image", "Dockerfile")).read()
    copy = [line for line in dockerfile.splitlines() if line.startswith("COPY ")]
    assert len(copy) == 1 and copy[0].split()[1:] == ["NSXFederation_${VERSION}.pak", "repack.py", "SHA256SUMS", "/pak/"]
    action = open(os.path.join(ROOT, ".github", "actions", "build-pack", "action.yml")).read()
    assert "cp tools/repack.py pak-image/" in action
    assert 'sha256sum "NSXFederation_$V.pak" repack.py > SHA256SUMS' in action
    assert "cmp tools/repack.py /tmp/out/repack.py" in action
    assert "python3 /tmp/out/repack.py" in action
    # a pull request that changes the script runs the build that ships it
    assert '- "tools/repack.py"' in open(os.path.join(ROOT, ".github", "workflows", "release.yml")).read()
    assert "pak-image/repack.py" in open(os.path.join(ROOT, ".gitignore")).read().split()
