"""PROTOTYPE: tools/make_offline_bundle.sh and install/offline_load.sh, end to end, with fakes on the PATH.

No network, no Docker, no registry. The fake docker, skopeo, curl and ss keep what a real one would hold in a JSON
state file (images with their tags and RepoDigests, containers with their mounts) and log every call:
  - skopeo copy into 127.0.0.1:<port> writes a real registry:2 storage layout into the folder the running registry
    container mounts on /var/lib/registry (blobs under their sha256, the revision link of the manifest);
  - docker pull 127.0.0.1:5000/... succeeds only while that container runs, with that layout in its mount, and with
    an empty DOCKER_CONFIG; it then records the RepoDigest, as the classic image store does;
  - docker save writes a small JSON file that docker load reads back (tag and image ID).
The build machine and the cloud proxy have separate state files, so the proxy starts with an empty store."""
import hashlib
import io
import json
import os
import subprocess
import sys
import tarfile
import zipfile

import pytest

from conftest import ROOT

BUILD = os.path.join(ROOT, "tools", "make_offline_bundle.sh")
LOAD = os.path.join(ROOT, "install", "offline_load.sh")
REL = "9.9.9"
PAKV = "1.14.3"
PAKNAME = f"NSXFederation_{PAKV}.pak"
NAME = f"nsxfederation-offline-{REL}"
REG_PIN = "registry@sha256:a3d8aaa63ed8681a604f1dea0aa03f100d5895b6a58ace528858a7b332415373"
GH = "https://github.com/sorinplaton/vcf-ops-nsx-federation-mp/releases/download"

CONFIG = json.dumps({"architecture": "amd64", "os": "linux"}).encode()
LAYER = b"layer bytes of the adapter image"
MANIFEST = json.dumps({
    "schemaVersion": 2, "mediaType": "application/vnd.oci.image.manifest.v1+json",
    "config": {"mediaType": "application/vnd.oci.image.config.v1+json",
               "digest": "sha256:" + hashlib.sha256(CONFIG).hexdigest(), "size": len(CONFIG)},
    "layers": [{"mediaType": "application/vnd.oci.image.layer.v1.tar+gzip",
                "digest": "sha256:" + hashlib.sha256(LAYER).hexdigest(), "size": len(LAYER)}]}).encode()
DIGEST = "sha256:" + hashlib.sha256(MANIFEST).hexdigest()
REF = f"127.0.0.1:5000/nsxfederation@{DIGEST}"
CONF = (f"KINDKEY=NSXFederation\nREGISTRY=ghcr.io\nREPOSITORY=/sorinplaton/nsxfederation\nDIGEST={DIGEST}\n"
        "MEMORY_LIMIT=1024\n")

FAKE_DOCKER = r'''
import json, os, shutil, sys
state_f, log_f = os.environ["FAKE_STATE"], os.environ["FAKE_LOG"]
st = json.load(open(state_f)) if os.path.exists(state_f) else {"images": [], "containers": {}}
a = sys.argv[1:]
open(log_f, "a").write("docker " + " ".join(a) + "\n")
def save(): json.dump(st, open(state_f, "w"))
def find(ref):
    for im in st["images"]:
        if ref == im["id"] or ref in im["tags"] or ref in im["repodigests"]:
            return im
def fmt(im, f):
    if ".Id" in f: return im["id"]
    if "RepoDigests" in f: return "".join(d + "\n" for d in im["repodigests"])
    if ".Os" in f: return os.environ.get("FAKE_ARCH", "linux/amd64")
    return json.dumps(im)
def opt(name):
    return a[a.index(name) + 1] if name in a else None
cmd = a[0]
if cmd == "info":
    sys.exit(1 if os.environ.get("FAKE_DOCKER_DOWN") else 0)
if cmd == "image" and a[1] == "inspect":
    im = find(a[-1])
    if not im: print(f"Error: No such image: {a[-1]}", file=sys.stderr); sys.exit(1)
    print(fmt(im, opt("--format") or ""), end="" if "RepoDigests" in (opt("--format") or "") else "\n"); sys.exit(0)
if cmd == "container" and a[1] == "inspect":
    sys.exit(0 if a[2] in st["containers"] else 1)
if cmd == "pull":
    ref = a[-1]
    if os.environ.get("FAKE_PULL_FAIL"):
        print("Error response from daemon: " + os.environ["FAKE_PULL_FAIL"], file=sys.stderr); sys.exit(1)
    if ref.startswith("127.0.0.1:5000/"):
        cfg = os.environ.get("DOCKER_CONFIG")
        if not cfg or not os.path.isdir(cfg) or os.listdir(cfg):
            print("not an empty client configuration", file=sys.stderr); sys.exit(3)
        c = st["containers"].get("fedmp-offline-registry")
        if not c or "--network host" not in c["args"] or "REGISTRY_HTTP_ADDR=127.0.0.1:5000" not in c["args"]:
            print("dial tcp 127.0.0.1:5000: connect: connection refused", file=sys.stderr); sys.exit(1)
        repo, digest = ref.split("/", 1)[1].split("@")
        link = os.path.join(c["storage"], "docker/registry/v2/repositories", repo, "_manifests/revisions/sha256",
                            digest.split(":")[1], "link")
        if not os.path.isfile(link):
            print("manifest unknown", file=sys.stderr); sys.exit(1)
        st["images"].append({"id": "sha256:" + "cd" * 32, "tags": [], "repodigests": [ref]})
    else:
        st["images"].append({"id": "sha256:" + "11" * 32, "tags": [], "repodigests": [ref]})
    save(); print("Status: Downloaded newer image for " + ref); sys.exit(0)
if cmd == "run":
    if "--rm" in a:
        sys.exit(0)  # chown of the storage folder
    if os.environ.get("FAKE_RUN_FAIL"): print("run failed", file=sys.stderr); sys.exit(125)
    name = opt("--name")
    if name in st["containers"]: print("Conflict", file=sys.stderr); sys.exit(125)
    vol = opt("-v").split(":")
    if vol[1] != "/var/lib/registry": sys.exit(9)
    image = [x for x in a if x.startswith(("registry@", "fedmp-offline-registry"))][-1]
    if not find(image): print("Unable to find image " + image, file=sys.stderr); sys.exit(125)
    st["containers"][name] = {"storage": vol[0], "ro": vol[2:] == ["ro"], "args": " ".join(a), "image": image}
    save(); print("c0ffee"); sys.exit(0)
if cmd == "rm":
    if a[-1] not in st["containers"]: print("No such container", file=sys.stderr); sys.exit(1)
    del st["containers"][a[-1]]; save(); sys.exit(0)
if cmd == "tag":
    im = find(a[1]); im["tags"].append(a[2]); save(); sys.exit(0)
if cmd == "rmi":
    im = find(a[-1])
    if not im: sys.exit(1)
    if a[-1] in im["tags"]: im["tags"].remove(a[-1])
    if not im["tags"] and (a[-1] not in im["repodigests"] and not im["repodigests"] or a[-1] == im["id"]):
        st["images"].remove(im)
    save(); sys.exit(0)
if cmd == "save":
    im = find(a[-1]); json.dump({"tag": a[-1], "id": im["id"]}, open(opt("-o"), "w")); sys.exit(0)
if cmd == "load":
    if os.environ.get("FAKE_LOAD_FAIL"): sys.exit(1)
    d = json.load(open(opt("-i")))
    im = find(d["id"])
    if im: im["tags"].append(d["tag"])
    else: st["images"].append({"id": d["id"], "tags": [d["tag"]], "repodigests": []})
    save(); sys.exit(0)
if cmd == "logs":
    print("registry log line"); sys.exit(0)
sys.exit(f"fake docker: unexpected {a}")
'''

FAKE_SKOPEO = r'''
import hashlib, io, json, os, shutil, sys, tarfile
a = sys.argv[1:]
open(os.environ["FAKE_LOG"], "a").write("skopeo " + " ".join(a) + "\n")
img = os.environ["FAKE_IMAGE_DIR"]
if a[0] == "inspect":
    print(os.environ["FAKE_PAK_DIGEST"]); sys.exit(0)
src, dst = a[-2], a[-1]
if dst.startswith("oci:"):  # the pack image: one layer with pak/
    out = dst[4:].rsplit(":", 1)[0]
    os.makedirs(os.path.join(out, "blobs", "sha256"))
    def put(b):
        h = hashlib.sha256(b).hexdigest(); open(os.path.join(out, "blobs", "sha256", h), "wb").write(b); return "sha256:" + h
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as t:
        for n in sorted(os.listdir(os.environ["FAKE_PAKIMG_DIR"])):
            t.add(os.path.join(os.environ["FAKE_PAKIMG_DIR"], n), "pak/" + n)
    man = json.dumps({"schemaVersion": 2, "config": {"digest": put(b"{}")}, "layers": [{"digest": put(buf.getvalue())}]}).encode()
    json.dump({"manifests": [{"digest": put(man)}]}, open(os.path.join(out, "index.json"), "w")); sys.exit(0)
want = open(os.path.join(img, "index")).read().strip()
if src.split("@")[1] != want:
    print("manifest unknown", file=sys.stderr); sys.exit(1)
st = json.load(open(os.environ["FAKE_STATE"]))
c = [c for c in st["containers"].values() if c["storage"]]
if not c: print("connection refused", file=sys.stderr); sys.exit(1)
v2 = os.path.join(c[0]["storage"], "docker", "registry", "v2")
repo, tag = dst.split("/", 3)[3].split(":")
for f in os.listdir(img):
    if f == "index": continue
    data = open(os.path.join(img, f), "rb").read()
    if os.environ.get("FAKE_SKOPEO_CORRUPT") and f != want.split(":")[1]:
        data += b"!"
    d = os.path.join(v2, "blobs", "sha256", f[:2], f); os.makedirs(d, exist_ok=True)
    open(os.path.join(d, "data"), "wb").write(data)
r = os.path.join(v2, "repositories", repo, "_manifests")
link = os.path.join(r, "revisions", "sha256", want.split(":")[1]); os.makedirs(link)
open(os.path.join(link, "link"), "w").write(want)
os.makedirs(os.path.join(r, "tags", tag, "current"))
open(os.path.join(r, "tags", tag, "current", "link"), "w").write(want)
print("Writing manifest to image destination"); sys.exit(0)
'''

FAKE_CURL = r'''
import json, os, shutil, sys
a = sys.argv[1:]
open(os.environ["FAKE_LOG"], "a").write("curl " + " ".join(a) + "\n")
out = a[a.index("-o") + 1] if "-o" in a else None
url = a[-1]
def emit(data):
    if out and out != "/dev/null": open(out, "wb").write(data)
    elif not out: sys.stdout.buffer.write(data)
if url.startswith("https://api.github.com/") or url.startswith("https://github.com/"):
    f = os.path.join(os.environ["FAKE_GH_DIR"], "release.json" if "api.github.com" in url else url.rsplit("/", 1)[1])
    if not url.endswith("/tags/v" + os.environ.get("FAKE_GH_TAG", "9.9.9")) and "api.github.com" in url or not os.path.exists(f):
        print("curl: (22) The requested URL returned error: 404", file=sys.stderr); sys.exit(22)
    emit(open(f, "rb").read()); sys.exit(0)
if url.startswith("http://127.0.0.1:"):
    if "--noproxy" not in a: sys.exit(5)  # a proxy set on the host must not be used for 127.0.0.1
    st = json.load(open(os.environ["FAKE_STATE"]))
    if os.environ.get("FAKE_REGISTRY_DOWN") or not st["containers"]:
        print("curl: (7) Failed to connect", file=sys.stderr); sys.exit(7)
    if "/manifests/" in url:
        d = url.rsplit("/", 1)[1]
        served = os.environ.get("FAKE_SERVED_DIGEST", d)
        emit(f"HTTP/1.1 200 OK\r\nContent-Type: application/vnd.oci.image.manifest.v1+json\r\nDocker-Content-Digest: {served}\r\n\r\n".encode())
    else:
        emit(b"{}")
    sys.exit(0)
sys.exit(f"fake curl: unexpected {a}")
'''

FAKE_SS = r'''
import os, sys
open(os.environ["FAKE_LOG"], "a").write("ss " + " ".join(sys.argv[1:]) + "\n")
if os.environ.get("FAKE_PORT_BUSY"):
    print("LISTEN 0 4096 127.0.0.1:5000 0.0.0.0:* users:((\"python3\",pid=4242,fd=3))")
'''


def make_pak(path, conf=CONF):
    inner = io.BytesIO()
    with zipfile.ZipFile(inner, "w") as z:
        z.writestr("NSXFederation.conf", conf)
        z.writestr("content/x.txt", "other content")
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("adapter.zip", inner.getvalue())
        z.writestr("manifest.txt", json.dumps({"version": PAKV}))


def read_conf(pak):
    inner = zipfile.ZipFile(io.BytesIO(zipfile.ZipFile(pak).read("adapter.zip")))
    return inner.read("NSXFederation.conf").decode()


def sha(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


class Machine:
    """A fake host: its own PATH of fakes, state file and call log."""

    def __init__(self, base, name, env):
        self.dir = base / name
        self.bin = self.dir / "bin"
        self.bin.mkdir(parents=True)
        self.state = self.dir / "state.json"
        self.log = self.dir / "calls.log"
        self.state.write_text(json.dumps({"images": [], "containers": {}}))
        for tool, src in (("docker", FAKE_DOCKER), ("skopeo", FAKE_SKOPEO), ("curl", FAKE_CURL), ("ss", FAKE_SS)):
            (self.bin / tool).write_text(f"#!{sys.executable}\n" + src)
            (self.bin / tool).chmod(0o755)
        self.env = env

    def run(self, script, *args, cwd=None, **extra):
        env = {k: v for k, v in os.environ.items() if not k.startswith(("FEDMP_", "FAKE_"))}
        env.update(self.env, PATH=f"{self.bin}:{os.environ['PATH']}", FAKE_STATE=str(self.state),
                   FAKE_LOG=str(self.log), **extra)
        return subprocess.run(["bash", script, *args], env=env, capture_output=True, text=True, timeout=120,
                              cwd=cwd or str(self.dir))

    def calls(self, prog="docker"):
        lines = self.log.read_text().splitlines() if self.log.exists() else []
        return [x for x in lines if x.startswith(prog + " ")]

    def st(self):
        return json.loads(self.state.read_text())


@pytest.fixture
def world(tmp_path):
    img = tmp_path / "upstream-image"
    img.mkdir()
    for b in (MANIFEST, CONFIG, LAYER):
        (img / hashlib.sha256(b).hexdigest()).write_bytes(b)
    (img / "index").write_text(DIGEST)
    gh = tmp_path / "github"
    gh.mkdir()
    make_pak(gh / PAKNAME)
    (gh / (PAKNAME + ".sha256")).write_text(f"{sha(gh / PAKNAME)}  {PAKNAME}\n")
    (gh / "release.json").write_text(json.dumps({"tag_name": "v" + REL, "assets": [
        {"name": n, "browser_download_url": f"{GH}/v{REL}/{n}"}
        for n in (PAKNAME, PAKNAME + ".sha256", PAKNAME + ".sigstore.json")]}))
    env = {"FAKE_IMAGE_DIR": str(img), "FAKE_GH_DIR": str(gh), "FEDMP_WAIT": "2"}

    class World:
        path = tmp_path
        github = gh
        build = Machine(tmp_path, "build", env)
        proxy = Machine(tmp_path, "proxy", env)
        out = tmp_path / "build" / "out"

        def make(self, *args, **extra):
            self.out.mkdir(exist_ok=True)
            return self.build.run(BUILD, REL, "--out", str(self.out), *args, **extra)

        def bundle(self):
            r = self.make()
            assert r.returncode == 0, r.stdout + r.stderr
            dest = tmp_path / "proxy" / "media"
            dest.mkdir(exist_ok=True)
            for f in (NAME + ".tar", NAME + ".tar.sha256"):
                (dest / f).write_bytes((self.out / f).read_bytes())
            return dest / (NAME + ".tar")

        def unpacked(self):
            t = self.bundle()
            with tarfile.open(t) as tf:
                tf.extractall(t.parent)
            return t.parent / NAME
    return World()


def leftovers(folder):
    return [p.name for p in folder.iterdir() if p.name.startswith((".fedmp-bundle", ".fedmp-offline"))]


# ---------------------------------------------------------------- build side
def test_bundle_layout_and_sha256sums(world):
    r = world.make()
    assert r.returncode == 0, r.stdout + r.stderr
    tar = world.out / (NAME + ".tar")
    assert (world.out / (NAME + ".tar.sha256")).read_text() == f"{sha(tar)}  {NAME}.tar\n"
    with tarfile.open(tar) as tf:
        members = tf.getmembers()
        assert {m.name.split("/")[0] for m in members} == {NAME}
        assert all(m.isfile() or m.isdir() for m in members) and all(m.uid == 0 for m in members)
        tf.extractall(world.path / "x")
    b = world.path / "x" / NAME
    files = sorted(str(p.relative_to(b)) for p in b.rglob("*") if p.is_file())
    top = [f for f in files if "/" not in f]
    assert top == sorted(["SHA256SUMS", "bundle.info", "offline_load.sh", "registry-image.tar",
                          f"NSXFederation_{PAKV}_offline.pak", f"NSXFederation_{PAKV}_offline.pak.sha256"])
    blobs = [f for f in files if f.startswith("registry/docker/registry/v2/blobs/sha256/")]
    assert len(blobs) == 3
    for f in blobs:  # byte for byte: every blob still hashes to its folder name
        assert sha(b / f) == f.split("/")[-2]
    assert (b / "registry/docker/registry/v2/repositories/nsxfederation/_manifests/revisions/sha256"
            / DIGEST.split(":")[1] / "link").read_text() == DIGEST
    sums = (b / "SHA256SUMS").read_text().splitlines()
    assert sorted(line.split("  ", 1)[1] for line in sums) == sorted(f for f in files if f != "SHA256SUMS")
    assert subprocess.run(["sha256sum", "--strict", "-c", "SHA256SUMS"], cwd=b, capture_output=True).returncode == 0
    info = dict(line.split("=", 1) for line in (b / "bundle.info").read_text().splitlines())
    assert info["DIGEST"] == DIGEST and info["RELEASE"] == REL and info["REGISTRY"] == "127.0.0.1:5000"
    assert info["REGISTRY_IMAGE"] == REG_PIN and info["REGISTRY_IMAGE_NAME"] == "fedmp-offline-registry:2"
    assert info["PAK_ORIGINAL_SHA256"] == sha(world.github / PAKNAME)
    assert json.loads((b / "registry-image.tar").read_text()) == {"tag": "fedmp-offline-registry:2",
                                                                  "id": info["REGISTRY_IMAGE_ID"]}
    assert (b / "offline_load.sh").read_bytes() == open(LOAD, "rb").read()
    assert leftovers(world.out) == []


def test_rewritten_pack_keeps_the_digest(world):
    b = world.unpacked()
    opak = b / f"NSXFederation_{PAKV}_offline.pak"
    conf = read_conf(opak).splitlines()
    assert "REGISTRY=127.0.0.1:5000" in conf and "REPOSITORY=/nsxfederation" in conf
    assert f"DIGEST={DIGEST}" in conf
    assert [x for x in conf if not x.startswith(("REGISTRY=", "REPOSITORY="))] == \
        [x for x in CONF.splitlines() if not x.startswith(("REGISTRY=", "REPOSITORY="))]
    assert zipfile.ZipFile(opak).read("manifest.txt") == zipfile.ZipFile(world.github / PAKNAME).read("manifest.txt")
    assert (b / (opak.name + ".sha256")).read_text() == f"{sha(opak)}  {opak.name}\n"


def test_build_pulls_the_pinned_registry_for_the_cloud_proxy_and_copies_by_digest(world):
    assert world.make().returncode == 0
    calls = world.build.calls()
    assert f"docker pull --platform linux/amd64 {REG_PIN}" in calls
    sk = [c for c in world.build.calls("skopeo") if " copy " in f" {c} "]
    assert len(sk) == 1 and "--all" in sk[0] and "--preserve-digests" in sk[0]
    assert f"docker://ghcr.io/sorinplaton/nsxfederation@{DIGEST}" in sk[0]
    assert world.build.st()["containers"] == {}  # the build registry is gone
    assert not any("fedmp-offline-registry:2" in im["tags"] for im in world.build.st()["images"])


def test_build_refuses_another_architecture(world):
    r = world.make(FAKE_ARCH="linux/arm64")
    assert r.returncode == 1 and "needs linux/amd64" in r.stderr
    assert not (world.out / (NAME + ".tar")).exists()


def test_build_stops_on_a_pack_checksum_mismatch(world):
    (world.github / (PAKNAME + ".sha256")).write_text("0" * 64 + f"  {PAKNAME}\n")
    r = world.make()
    assert r.returncode == 1 and "checksum MISMATCH" in r.stderr and "no bundle was written" in r.stderr
    assert not (world.out / (NAME + ".tar")).exists() and leftovers(world.out) == []
    assert world.build.calls("skopeo") == []


def test_build_stops_when_the_registry_serves_another_digest(world):
    r = world.make(FAKE_SERVED_DIGEST="sha256:" + "ee" * 32)
    assert r.returncode == 1 and "digest MISMATCH" in r.stderr
    assert not (world.out / (NAME + ".tar")).exists() and leftovers(world.out) == []
    assert world.build.st()["containers"] == {}


def test_build_stops_on_a_blob_that_does_not_match_its_digest(world):
    r = world.make(FAKE_SKOPEO_CORRUPT="1")
    assert r.returncode == 1 and "hashes to" in r.stderr
    assert not (world.out / (NAME + ".tar")).exists() and leftovers(world.out) == []


def test_build_stops_when_the_image_is_not_found_by_digest(world):
    (world.path / "upstream-image" / "index").write_text("sha256:" + "aa" * 32)
    r = world.make()
    assert r.returncode == 1 and "skopeo copy failed" in r.stderr
    assert world.build.st()["containers"] == {}


def test_build_from_the_pack_image(world):
    pakimg = world.path / "pakimg-content"
    pakimg.mkdir()
    (pakimg / PAKNAME).write_bytes((world.github / PAKNAME).read_bytes())
    (pakimg / "SHA256SUMS").write_text(f"{sha(pakimg / PAKNAME)}  {PAKNAME}\n")
    pd = "sha256:" + "5a" * 32
    r = world.make("--pak-image", FAKE_PAKIMG_DIR=str(pakimg), FAKE_PAK_DIGEST=pd)
    assert r.returncode == 0, r.stderr
    assert world.build.calls("curl") and not any("github.com" in c for c in world.build.calls("curl"))
    with tarfile.open(world.out / (NAME + ".tar")) as tf:
        info = tf.extractfile(f"{NAME}/bundle.info").read().decode()
    assert f"PAK_SOURCE=ghcr.io/sorinplaton/nsxfederation-pak@{pd}" in info


def test_build_from_the_pack_image_stops_on_a_checksum_mismatch(world):
    pakimg = world.path / "pakimg-content"
    pakimg.mkdir()
    (pakimg / PAKNAME).write_bytes((world.github / PAKNAME).read_bytes())
    (pakimg / "SHA256SUMS").write_text("1" * 64 + f"  {PAKNAME}\n")
    r = world.make("--pak-image", FAKE_PAKIMG_DIR=str(pakimg), FAKE_PAK_DIGEST="sha256:" + "5a" * 32)
    assert r.returncode == 1 and "checksum MISMATCH" in r.stderr


@pytest.mark.parametrize("args", [(), ("1.14",), ("1.14.3;id",), ("1.14.3", "--bogus")])
def test_build_refuses_bad_arguments(world, args):
    world.out.mkdir()
    r = world.build.run(BUILD, *args, "--out", str(world.out)) if args else world.build.run(BUILD)
    assert r.returncode in (1, 2) and world.build.calls() == []


def test_build_stops_on_a_release_without_a_pack(world):
    r = world.make(FAKE_GH_TAG="0.0.1")
    assert r.returncode == 1 and "cannot read the GitHub release" in r.stderr


# ---------------------------------------------------------------- cloud proxy side
def order(calls, *needles):
    """Index of the first call that starts with each needle; fails if one is missing."""
    out = []
    for n in needles:
        hit = [i for i, c in enumerate(calls) if c.startswith(n)]
        assert hit, f"no call {n!r} in {calls}"
        out.append(hit[0])
    return out


def test_load_runs_the_steps_in_order_and_leaves_nothing_running(world):
    t = world.bundle()
    r = world.proxy.run(LOAD, str(t))
    assert r.returncode == 0, r.stdout + r.stderr
    calls = world.proxy.calls()
    idx = order(calls, "docker info", "docker image inspect --format {{range .RepoDigests}}",
                "docker load -q -i", "docker run -d --name fedmp-offline-registry", f"docker pull {REF}",
                "docker rm -f fedmp-offline-registry", "docker rmi fedmp-offline-registry:2")
    assert idx == sorted(idx)
    port = [i for i, c in enumerate(world.proxy.log.read_text().splitlines()) if c.startswith("ss ")]
    assert port, "the port is checked"
    run = next(c for c in calls if c.startswith("docker run -d"))
    assert "--network host" in run and "REGISTRY_HTTP_ADDR=127.0.0.1:5000" in run and "-p" not in run.split()
    assert "/registry:/var/lib/registry:ro" in run
    st = world.proxy.st()
    assert st["containers"] == {}
    assert [im["repodigests"] for im in st["images"]] == [[REF]]  # only the adapter image is left
    assert "SHA256SUMS: every file matches" in r.stdout and "matches nsxfederation-offline-9.9.9.tar.sha256" in r.stdout
    assert leftovers(t.parent) == []


def test_load_from_an_unpacked_folder_and_keep_the_registry_image(world):
    b = world.unpacked()
    r = world.proxy.run(LOAD, "--keep-registry-image", str(b))
    assert r.returncode == 0, r.stderr
    assert any("fedmp-offline-registry:2" in im["tags"] for im in world.proxy.st()["images"])
    assert world.proxy.st()["containers"] == {}


def test_a_second_run_does_nothing(world):
    t = world.bundle()
    assert world.proxy.run(LOAD, str(t)).returncode == 0
    n = len(world.proxy.calls())
    r = world.proxy.run(LOAD, str(t))
    assert r.returncode == 0 and "nothing to do" in r.stdout
    again = world.proxy.calls()[n:]
    assert not any(c.startswith(("docker load", "docker run", "docker pull")) for c in again)


def test_check_reports_the_image(world):
    t = world.bundle()
    r = world.proxy.run(LOAD, "--check", str(t))
    assert r.returncode == 1 and f"NOT present: {REF}" in r.stderr
    assert world.proxy.run(LOAD, str(t)).returncode == 0
    n = len(world.proxy.calls())
    r = world.proxy.run(LOAD, "--check", str(t))
    assert r.returncode == 0 and f"present: {REF}" in r.stdout
    assert all(c.startswith(("docker info", "docker image inspect")) for c in world.proxy.calls()[n:])
    assert leftovers(t.parent) == []


def test_refuses_when_the_port_is_busy(world):
    t = world.bundle()
    r = world.proxy.run(LOAD, str(t), FAKE_PORT_BUSY="1")
    assert r.returncode == 1 and "port 5000 is in use" in r.stderr and "pid=4242" in r.stderr
    assert not any(c.startswith(("docker load", "docker run", "docker pull", "docker rm")) for c in world.proxy.calls())
    assert leftovers(t.parent) == []


@pytest.mark.parametrize("fault, message", [
    ({"FAKE_PULL_FAIL": "manifest unknown"}, "docker pull"),
    ({"FAKE_REGISTRY_DOWN": "1"}, "does not answer"),
    ({"FAKE_RUN_FAIL": "1"}, "cannot start the registry"),
])
def test_cleanup_on_failure(world, fault, message):
    t = world.bundle()
    r = world.proxy.run(LOAD, str(t), **fault)
    assert r.returncode == 1 and message in r.stderr and "FAILED" in r.stderr
    calls = world.proxy.calls()
    assert "docker rm -f fedmp-offline-registry" in calls
    assert "docker rmi fedmp-offline-registry:2" in calls
    st = world.proxy.st()
    assert st["containers"] == {} and st["images"] == []
    assert leftovers(t.parent) == []


def test_a_damaged_bundle_is_refused_before_docker_load(world):
    b = world.unpacked()
    blob = next((b / "registry").rglob("data"))
    blob.write_bytes(blob.read_bytes() + b"x")
    r = world.proxy.run(LOAD, str(b))
    assert r.returncode == 1 and "SHA256SUMS" in r.stderr
    assert not any(c.startswith(("docker load", "docker run")) for c in world.proxy.calls())


def test_a_tar_with_a_wrong_checksum_is_refused(world):
    t = world.bundle()
    (t.parent / (t.name + ".sha256")).write_text("f" * 64 + "  x.tar\n")
    r = world.proxy.run(LOAD, str(t))
    assert r.returncode == 1 and "bundle checksum MISMATCH" in r.stderr
    assert leftovers(t.parent) == []
    r = world.proxy.run(LOAD, str(t), FEDMP_BUNDLE_SHA256=sha(t))  # the recorded value wins over the file
    assert r.returncode == 0, r.stderr


def test_a_tar_with_a_link_is_refused(world, tmp_path):
    b = world.unpacked()
    evil = tmp_path / "evil.tar"
    with tarfile.open(evil, "w") as tf:
        tf.add(b, NAME)
        link = tarfile.TarInfo(f"{NAME}/registry/escape")
        link.type, link.linkname = tarfile.SYMTYPE, "/etc"
        tf.addfile(link)
    r = world.proxy.run(LOAD, str(evil))
    assert r.returncode == 1 and "links or special files" in r.stderr
    assert not any(c.startswith("docker load") for c in world.proxy.calls())


def test_a_pack_that_names_another_image_is_refused(world):
    b = world.unpacked()
    opak = b / f"NSXFederation_{PAKV}_offline.pak"
    make_pak(opak, CONF.replace("REGISTRY=ghcr.io", "REGISTRY=127.0.0.1:5000")
             .replace("/sorinplaton/nsxfederation", "/nsxfederation").replace(DIGEST, "sha256:" + "77" * 32))
    lines = [x for x in (b / "SHA256SUMS").read_text().splitlines() if not x.endswith("  " + opak.name)]
    (b / "SHA256SUMS").write_text("\n".join(lines + [f"{sha(opak)}  {opak.name}"]) + "\n")
    r = world.proxy.run(LOAD, str(b))
    assert r.returncode == 1 and "bundle.info says" in r.stderr
    assert not any(c.startswith("docker load") for c in world.proxy.calls())


def test_a_container_left_by_an_earlier_run_is_removed(world):
    b = world.unpacked()
    st = world.proxy.st()
    st["containers"]["fedmp-offline-registry"] = {"storage": "", "ro": True, "args": "", "image": "x"}
    world.proxy.state.write_text(json.dumps(st))
    r = world.proxy.run(LOAD, str(b))
    assert r.returncode == 0, r.stderr
    assert "left from an earlier run" in r.stdout


def test_scripts_parse():
    for s in (BUILD, LOAD):
        assert subprocess.run(["bash", "-n", s]).returncode == 0
