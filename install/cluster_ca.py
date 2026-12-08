#!/usr/bin/env python3
"""Give the CA of the registry to Docker on every cloud proxy of a collector group, then test the pull there.

Docker on a cloud proxy trusts a private registry only through /etc/docker/certs.d/<registry>/ca.crt. The Custom CA
field of the cloud proxy (vApp property) does not reach Docker: in the lab in December 2026 a cloud proxy with the
registry CA in that field still answered "x509: certificate signed by unknown authority". Every member of the collector group that runs the
account can be asked to start the adapter, so each one needs the file (INSTALL-ENTERPRISE.md, step 8).

For each member, over SSH as root:
  1. the CA file: written when missing; left alone when it is already the same; a different one is kept and the
     member is reported, unless --replace (the old file is then kept as ca.crt.bak-<date>);
  2. a pull of the adapter image by digest, without a login (an empty Docker client configuration, so a login stored
     on the cloud proxy is neither used nor removed), the way VCF Operations pulls it.
With --check nothing is written: the CA file is compared and the pull is tested.

The members come from a file (--hosts, one host per line, # for comments) or from VCF Operations (--group, the name
of the collector group; needs OPS_HOST and OPS_PW, a read-only user is enough; OPS_USER, OPS_AUTH_SOURCE, OPS_CA and
OPS_INSECURE as for the other scripts). The image comes from the pack (--pak, the _site pack of step 7) or is given
(--image registry/repository@sha256:...). The registry folder name is the REGISTRY of the pack, with :port if any.

SSH is off on a cloud proxy by default: turn it on for the length of the run. The script uses the ssh command of this
host, so keys, an agent or a typed password all work; FEDMP_SSH_OPTS adds options (for example -i key).

usage: cluster_ca.py --ca CA.crt (--pak PAK | --image IMAGE) (--hosts FILE | --group NAME) [--check] [--replace]
                     [--list] [--user root]
Exit code: 0 when every member is ready, 1 otherwise.
"""
import argparse
import datetime
import hashlib
import io
import os
import re
import shlex
import subprocess
import sys
import zipfile

CERTS = "/etc/docker/certs.d"
REGISTRY_RX = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?(?::[0-9]{1,5})?$")
IMAGE_RX = re.compile(r"^([A-Za-z0-9.-]+(?::[0-9]{1,5})?)/([a-z0-9._/-]+)@sha256:[0-9a-f]{64}$")
HOST_RX = re.compile(r"^[A-Za-z0-9_.:-]+$")


def image_from_pak(pak):
    """registry/repository@digest of the adapter image the pack names (the .conf at the top of adapter.zip)."""
    with zipfile.ZipFile(pak) as outer:
        inner = zipfile.ZipFile(io.BytesIO(outer.read("adapter.zip")))
    conf = [n for n in inner.namelist() if n.endswith(".conf") and "/" not in n][0]
    v = dict(line.split("=", 1) for line in inner.read(conf).decode().splitlines() if "=" in line)
    if not v.get("REGISTRY"):
        sys.exit(f"{pak} names no registry: the image is on Docker Hub, and no CA is needed for it")
    return f"{v['REGISTRY']}{v.get('REPOSITORY', '')}@{v['DIGEST']}".replace("//", "/")


def hosts_from_file(path):
    out = []
    for line in open(path, encoding="utf-8"):
        h = line.split("#", 1)[0].strip()
        if h:
            out.append(h)
    return out


def hosts_from_group(name):
    """Host names of the members of a collector group, from the Suite API."""
    import requests
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from cleanup_content import Ops

    host, password = os.environ.get("OPS_HOST"), os.environ.get("OPS_PW")
    if not host or not password:
        sys.exit("--group needs OPS_HOST and OPS_PW")
    insecure = os.environ.get("OPS_INSECURE") == "1"
    if insecure:
        requests.packages.urllib3.disable_warnings()
    ops = Ops(host, os.environ.get("OPS_USER", "admin"), password, os.environ.get("OPS_AUTH_SOURCE", "local"),
              False if insecure else (os.environ.get("OPS_CA") or True))
    groups = ops.get("/api/collectorgroups").get("collectorGroups", [])
    group = next((g for g in groups if g.get("name") == name), None)
    if group is None:
        sys.exit(f"no collector group named {name!r}; there are: {', '.join(sorted(g.get('name', '') for g in groups))}")
    ids = {str(i) for i in group.get("collectorId") or []}
    collectors = [c for c in ops.get("/api/collectors").get("collector", []) if str(c.get("id")) in ids]
    if not collectors:
        sys.exit(f"collector group {name!r} has no member")
    return [c.get("hostName") or c.get("name") for c in collectors]


def ssh(user, host, command, stdin=None):
    cmd = ["ssh", "-o", "ConnectTimeout=15", *shlex.split(os.environ.get("FEDMP_SSH_OPTS", "")), f"{user}@{host}", command]
    try:
        r = subprocess.run(cmd, input=stdin, capture_output=True, timeout=600)
    except subprocess.TimeoutExpired:
        return 124, b"", b"timed out"
    return r.returncode, r.stdout, r.stderr


def last_line(b):
    lines = [x for x in b.decode(errors="replace").strip().splitlines() if x.strip()]
    return lines[-1].strip() if lines else ""


def pull_hint(err):
    if "x509" in err or "certificate" in err:
        return "the CA file does not match the certificate of the registry, or its folder name differs from REGISTRY"
    if "unauthorized" in err or "authentication required" in err:
        return "anonymous read is missing on the repository (step 1, item 3)"
    if "manifest unknown" in err or "not found" in err:
        return "the image is not there under that digest (step 6)"
    return ""


def member(host, a, ca, folder):
    """One member: (ready, what was done to the CA file, result of the pull)."""
    q = shlex.quote
    path = f"{CERTS}/{folder}/ca.crt"
    rc, out, err = ssh(a.user, host, f"cat {q(path)} 2>/dev/null || true")
    if rc != 0:
        return False, f"SSH failed: {last_line(err) or 'exit ' + str(rc)}", "not tried"
    have = out
    if have.strip() == ca.strip():
        ca_state = "already in place"
    elif a.check:
        ca_state = "missing" if not have.strip() else "DIFFERENT from the given CA"
    elif have.strip() and not a.replace:
        return False, "DIFFERENT from the given CA, left alone (--replace to change it)", "not tried"
    else:
        backup = ""
        if have.strip():
            backup = f"cp -p {q(path)} {q(path + '.bak-' + datetime.date.today().isoformat())} && "
        rc, _, err = ssh(a.user, host,
                         f"{backup}mkdir -p {q(CERTS + '/' + folder)} && cat > {q(path + '.new')} && "
                         f"chmod 644 {q(path + '.new')} && mv {q(path + '.new')} {q(path)}", stdin=ca)
        if rc != 0:
            return False, f"write failed: {last_line(err) or 'exit ' + str(rc)}", "not tried"
        ca_state = "replaced (old file kept)" if have.strip() else "written"
    # an empty client configuration: no stored login is used, and none is removed
    rc, out, err = ssh(a.user, host, f'd=$(mktemp -d) && DOCKER_CONFIG="$d" docker pull {q(a.image)}; rc=$?; '
                                     f'rm -rf "$d"; exit $rc')
    if rc == 0:
        pull = "pulled without a login"
    else:
        e = last_line(err) or last_line(out) or f"exit {rc}"
        hint = pull_hint(e)
        pull = f"FAILED: {e}" + (f" ({hint})" if hint else "")
    ready = rc == 0 and ca_state not in ("missing", "DIFFERENT from the given CA")
    return ready, ca_state, pull


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--ca", help="the CA certificate of the registry (PEM), the issuer of its certificate")
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--pak", help="the pack to install (the _site pack): the image and the registry come from it")
    src.add_argument("--image", help="registry/repository@sha256:... of the adapter image")
    who = ap.add_mutually_exclusive_group(required=True)
    who.add_argument("--hosts", help="file with the cloud proxies, one host name or address per line")
    who.add_argument("--group", help="name of the collector group in VCF Operations")
    ap.add_argument("--check", action="store_true", help="write nothing: compare the CA file and test the pull")
    ap.add_argument("--replace", action="store_true", help="replace a different CA file (the old one is kept)")
    ap.add_argument("--list", action="store_true", help="print the members and the image, then stop")
    ap.add_argument("--user", default="root", help="SSH user on the cloud proxies (default root)")
    a = ap.parse_args(argv)

    a.image = image_from_pak(a.pak) if a.pak else a.image
    m = IMAGE_RX.match(a.image or "")
    if not m:
        sys.exit(f"not an image by digest on a registry: {a.image}")
    folder = m.group(1)
    if not REGISTRY_RX.match(folder):
        sys.exit(f"not a registry name: {folder}")
    hosts = hosts_from_file(a.hosts) if a.hosts else hosts_from_group(a.group)
    bad = [h for h in hosts if not HOST_RX.match(h)]
    if bad:
        sys.exit(f"not a host name: {', '.join(bad)}")
    if not hosts:
        sys.exit("no cloud proxy to work on")
    print(f"image: {a.image}")
    print(f"CA folder: {CERTS}/{folder}/")
    print(f"members ({len(hosts)}): {', '.join(hosts)}")
    if a.list:
        return 0
    if not a.ca:
        sys.exit("--ca is needed")
    ca = open(a.ca, "rb").read()
    if b"-----BEGIN CERTIFICATE-----" not in ca:
        sys.exit(f"{a.ca} is not a PEM certificate")
    if not ca.endswith(b"\n"):
        ca += b"\n"
    print(f"CA: {a.ca}, SHA-256 {hashlib.sha256(ca).hexdigest()[:16]}...")
    print("mode: " + ("check only, nothing is written" if a.check else "write the CA file where it is missing"))
    print()

    failed = 0
    for h in hosts:
        ready, ca_state, pull = member(h, a, ca, folder)
        failed += not ready
        print(f"{'OK  ' if ready else 'FAIL'} {h}")
        print(f"     CA file: {ca_state}")
        print(f"     pull:    {pull}")
    print()
    if failed:
        print(f"{failed} of {len(hosts)} cloud proxies are not ready. Fix them before the install, or before the "
              f"account runs on them.")
        return 1
    print(f"All {len(hosts)} cloud proxies trust the registry and pull the image without a login.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
