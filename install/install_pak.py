"""The steps around the install of the pack that VCF Operations lets a script do. The upload itself is done by an
administrator in the UI: the pack is not signed by Broadcom, and the CaSA upload API refuses an unsigned pack even
while "Allow unsigned PAK installation" is on (tested on VCF Operations 9.1.2: HTTP 500,
pak_manager.pakfile.no_signature, "missing required signature files signature.mf and signature.cert"). Only the UI
offers "Ignore the PAK file signature checking".

usage:
  install_pak.py unsigned status|enable|disable   read or switch "Allow unsigned PAK installation" (CaSA API)
  install_pak.py wait <pak>                       wait until VCF Operations reports the version of <pak>
  install_pak.py restart                          stop and start every NSX Federation account

Environment: OPS_HOST (VCF Operations), OPS_PW (password of OPS_USER, default "admin", the local admin account), OPS_CA
(a PEM file to check the certificate with) or OPS_INSECURE=1 (no check, lab only), OPS_AUTH_SOURCE (default "local",
for the suite API), FEDMP_INSTALL_TIMEOUT_S (default 2400, for "wait"), FEDMP_SWITCH_TIMEOUT_S (default 900: how long "unsigned disable" retries while an install still runs).

Calls:
  GET/POST /casa/upgrade/cluster/pak/allow_unsigned_pak, body {"action": "ENABLE" | "DISABLE"}, basic authentication
           (from the CaSA API guide of the appliance, https://<VCF Operations>/casa/api-guide.html);
  GET /suite-api/api/solutions, the installed version of the pack;
  GET /suite-api/api/adapters?adapterKindKey=NSXFederation and PUT .../{id}/monitoringstate/stop and /start.
VCF Operations reports the new version of a pack before its install has fully finished, and refuses to change the
setting until then (HTTP 412, "Cluster is in PAK installing state"): "unsigned enable|disable" retries on 412.
An account must be stopped and started after every install of the pack: VCF Operations starts it before the cloud
proxy has loaded the new adapter ("Unknown adapter type ... NSXFederation"), leaves it FAILED, and does not retry.
Exit code 0 when the step succeeded."""
import json
import os
import re
import sys
import time
import zipfile

import requests

SOLUTION = "iSDK_NSXFederation"


def fail(message, code=1):
    print(message, file=sys.stderr)
    raise SystemExit(code)


def settings():
    host, password = os.environ.get("OPS_HOST"), os.environ.get("OPS_PW")
    if not host or not password:
        fail("set OPS_HOST and OPS_PW")
    insecure = os.environ.get("OPS_INSECURE") == "1"
    if insecure:
        import urllib3
        urllib3.disable_warnings()
    return host, os.environ.get("OPS_USER", "admin"), password, False if insecure else (os.environ.get("OPS_CA") or True)


def casa(host, user, password, verify):
    s = requests.Session()
    s.auth, s.verify = (user, password), verify
    s.headers.update({"Accept": "application/json", "Content-Type": "application/json"})
    return s, f"https://{host}/casa/upgrade/cluster/pak/allow_unsigned_pak"


def unsigned_state(s, url):
    """True or False: the cluster state of "Allow unsigned PAK installation"; every node has to agree for True."""
    r = s.get(url, timeout=60)
    if r.status_code in (401, 403):
        fail("VCF Operations refused the login: check OPS_USER and OPS_PW (the local admin account)")
    r.raise_for_status()
    doc = r.json()
    nodes = [str(n.get("status")).lower() == "true" for n in doc.get("node_states") or []]
    state = doc.get("cluster_state")
    state = state if isinstance(state, bool) else str(state).lower() == "true"
    return state and all(nodes), doc


def unsigned(action):
    host, user, password, verify = settings()
    s, url = casa(host, user, password, verify)
    if action != "status":
        deadline = time.time() + float(os.environ.get("FEDMP_SWITCH_TIMEOUT_S", "900"))
        while True:
            r = s.post(url, data=json.dumps({"action": action.upper()}), timeout=120)
            if r.status_code in (401, 403):
                fail("VCF Operations refused the login: check OPS_USER and OPS_PW (the local admin account)")
            if r.status_code == 412 and time.time() < deadline:  # an install is still running: try again
                print(f"an install is still running (HTTP 412), trying to {action} again in 30 s")
                time.sleep(30)
                continue
            if r.status_code >= 300:
                fail(f"VCF Operations refused to {action} the setting: HTTP {r.status_code} {r.text[:200]}")
            break
    want = {"status": None, "enable": True, "disable": False}[action]
    for _ in range(10):  # read it back: the change reaches every node within seconds
        state, doc = unsigned_state(s, url)
        if want is None or state == want:
            break
        time.sleep(3)
    print(f"allow unsigned PAK installation: {'on' if state else 'off'} {json.dumps(doc, sort_keys=True)}")
    if want is not None and state != want:
        fail(f"the setting is still {'on' if state else 'off'} after the {action}")
    return 0


class Suite:
    def __init__(self, host, user, password, verify):
        self.base = f"https://{host}/suite-api"
        self.s = requests.Session()
        self.s.verify = verify
        self.s.headers.update({"Accept": "application/json", "Content-Type": "application/json"})
        r = self.s.post(self.base + "/api/auth/token/acquire", timeout=60, json={
            "username": user, "password": password, "authSource": os.environ.get("OPS_AUTH_SOURCE", "local")})
        if r.status_code in (401, 403):
            fail("VCF Operations refused the login to the suite API: check OPS_USER, OPS_PW and OPS_AUTH_SOURCE")
        r.raise_for_status()
        self.s.headers["Authorization"] = "OpsToken " + r.json()["token"]

    def get(self, path, params=None):
        r = self.s.get(self.base + path, params=params, timeout=120)
        r.raise_for_status()
        return r.json()

    def put(self, path):
        r = self.s.put(self.base + path, timeout=120)
        r.raise_for_status()

    def version(self):
        return next((x.get("version") for x in self.get("/api/solutions").get("solution", []) if x.get("id") == SOLUTION), None)


def pak_version(pak):
    """The pack version written in the manifest of the PAK (pack/manifest.txt)."""
    with zipfile.ZipFile(pak) as z:
        name = next((n for n in z.namelist() if n.endswith("manifest.txt") and "/" not in n), None)
        text = z.read(name).decode() if name else ""
    m = re.search(r'"version"\s*:\s*"([^"]+)"', text)
    if not m:
        fail(f"no version in the manifest of {pak}")
    return m.group(1)


def wait(pak):
    want = pak_version(pak)
    ops = Suite(*settings())
    start_version = ops.version()
    print(f"installed now: {start_version or 'none'}; waiting for {want}")
    if start_version and start_version.split(".")[:3] == want.split(".")[:3]:
        # a reinstall of the same version cannot be told apart from no install: the administrator confirms it
        if not sys.stdin.isatty():
            fail(f"{want} is already installed, so the end of a reinstall cannot be seen: confirm it in the UI")
        input("The same version is installed: press Enter once the UI shows the install completed. ")
        return 0
    deadline = time.time() + float(os.environ.get("FEDMP_INSTALL_TIMEOUT_S", "2400"))
    while time.time() < deadline:
        time.sleep(15)
        try:
            v = ops.version()
        except requests.RequestException:  # the UI can be busy during an install: try again
            continue
        if v and v.split(".")[:3] == want.split(".")[:3]:
            print(f"installed: {v}")
            return 0
    fail(f"VCF Operations does not report {want} after the timeout; see Administration, Integrations, Repository")


def restart():
    ops = Suite(*settings())
    accounts = ops.get("/api/adapters", {"adapterKindKey": "NSXFederation"}).get("adapterInstancesInfoDto") or []
    if not accounts:
        print("no NSX Federation account to restart")
        return 0
    for a in accounts:
        name = (a.get("resourceKey") or {}).get("name", a["id"])
        ops.put(f"/api/adapters/{a['id']}/monitoringstate/stop")
        time.sleep(10)
        ops.put(f"/api/adapters/{a['id']}/monitoringstate/start")
        print(f"restarted: {name}")
    return 0


def main(argv):
    if len(argv) >= 3 and argv[1] == "unsigned" and argv[2] in ("status", "enable", "disable"):
        return unsigned(argv[2])
    if len(argv) == 3 and argv[1] == "wait":
        if not os.path.isfile(argv[2]):
            fail(f"no such pack: {argv[2]}")
        return wait(argv[2])
    if len(argv) == 2 and argv[1] == "restart":
        return restart()
    fail(__doc__.split("\n\n")[1], 2)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
