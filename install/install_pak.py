"""Upload and install a management pack with the cluster administration API of VCF Operations (CaSA), with basic
authentication of the local admin account. No browser and no call internal to the UI.

usage: install_pak.py <pak>

Environment:
  OPS_HOST        VCF Operations primary node (FQDN or address)
  OPS_PW          password of OPS_USER
  OPS_USER        default "admin": the local admin account of the admin console
  OPS_CA          a PEM file to check the certificate of VCF Operations with; OPS_INSECURE=1 skips the check (lab only)
  FEDMP_UNSIGNED_PAK_ENABLED=1
                  the admin confirms that "Allow unsigned PAK installation" is on. The pack is not signed by Broadcom,
                  and no API sets or reads that setting (KB 415279): without this confirmation the script stops before
                  anything is uploaded.
  FEDMP_CASA_UPLOAD_FIELDS, FEDMP_CASA_INSTALL_BODY
                  extra form fields of the upload and JSON body of the install, as JSON objects, if the CaSA API guide
                  of the appliance (https://<OPS_HOST>/casa/api-guide.html) asks for more than the defaults below.
  FEDMP_INSTALL_TIMEOUT_S
                  default 2100: how long to wait for the install to end.

Calls: POST /casa/upgrade/cluster/pak/reserved/operation/upload (multipart: contents, pak_handling_advice=CLOBBER),
POST /casa/upgrade/cluster/pak/{pak_id}/operation/install, GET /casa/upgrade/cluster/pak/{pak_id}/status.
Exit code 0 only when the install completed."""
import json
import os
import sys
import time

import requests

KB = ("Turn it on in the admin console: https://<VCF Operations>/admin, Administrator Settings, Security Settings, "
      "ENABLE UNSIGNED PAK INSTALLATION (Broadcom KB 415279), then set FEDMP_UNSIGNED_PAK_ENABLED=1 and run again. "
      "Turn it off again after the install.")
DONE = ("COMPLETED", "COMPLETE", "INSTALLED", "SUCCESS", "SUCCEEDED", "ACTIVATED")
FAILED = ("FAILED", "FAILURE", "ERROR", "CANCELLED", "CANCELED", "ABORTED", "ROLLED_BACK")


def fail(message, code=1):
    print(message, file=sys.stderr)
    raise SystemExit(code)


def env_json(name):
    raw = os.environ.get(name, "").strip()
    if not raw:
        return {}
    try:
        value = json.loads(raw)
    except ValueError as e:
        fail(f"{name} is not JSON: {e}")
    if not isinstance(value, dict):
        fail(f"{name} must be a JSON object")
    return value


def state_of(doc):
    """The install state in a status answer, whatever the field is called on this release, and the states per node."""
    if not isinstance(doc, dict):
        return "", []
    for key in ("cluster_pak_install_status", "pak_install_status", "install_status", "status", "state"):
        v = doc.get(key)
        if isinstance(v, str) and v:
            overall = v.upper()
            break
    else:
        overall = ""
    nodes = []
    for key in ("node_pak_install_status", "nodes", "node_status", "slices"):
        for n in doc.get(key) or []:
            if isinstance(n, dict):
                nodes.append(str(n.get("pak_state") or n.get("status") or n.get("state") or "").upper())
    return overall, nodes


def signature_refused(resp):
    text = (resp.text or "").lower()
    return resp.status_code >= 400 and ("signature" in text or "signed" in text)


def main(argv):
    if len(argv) != 2:
        fail(__doc__.split("\n\n")[1])
    pak = argv[1]
    if not os.path.isfile(pak):
        fail(f"no such pack: {pak}")
    host, password = os.environ.get("OPS_HOST"), os.environ.get("OPS_PW")
    if not host or not password:
        fail("set OPS_HOST and OPS_PW")
    if os.environ.get("FEDMP_UNSIGNED_PAK_ENABLED") != "1":
        fail("This pack is not signed by Broadcom: VCF Operations installs it only while \"Allow unsigned PAK "
             "installation\" is on, and no API can set it. " + KB, 3)
    insecure = os.environ.get("OPS_INSECURE") == "1"
    s = requests.Session()
    s.auth = (os.environ.get("OPS_USER", "admin"), password)
    s.verify = False if insecure else (os.environ.get("OPS_CA") or True)
    if insecure:
        import urllib3
        urllib3.disable_warnings()
    s.headers["Accept"] = "application/json"
    base = f"https://{host}/casa/upgrade/cluster/pak"

    fields = dict({"pak_handling_advice": "CLOBBER"}, **env_json("FEDMP_CASA_UPLOAD_FIELDS"))
    print(f"upload {os.path.basename(pak)} ({os.path.getsize(pak)} bytes) to {host}")
    with open(pak, "rb") as fd:
        r = s.post(f"{base}/reserved/operation/upload", data=fields,
                   files={"contents": (os.path.basename(pak), fd, "application/octet-stream")}, timeout=900)
    print("upload:", r.status_code, r.text[:400])
    if r.status_code in (401, 403):
        fail("VCF Operations refused the login: check OPS_USER and OPS_PW (the local admin account)")
    if signature_refused(r):
        fail("VCF Operations refused the pack signature. " + KB, 3)
    if r.status_code >= 300:
        fail(f"upload failed: HTTP {r.status_code}")
    try:
        answer = r.json()
    except ValueError:
        answer = {}
    pak_id = answer.get("pak_id") or answer.get("pakId") or answer.get("id")
    if not pak_id:
        fail("the upload answered without a pak_id: " + r.text[:300])
    print("pak_id:", pak_id)

    r = s.post(f"{base}/{pak_id}/operation/install", json=env_json("FEDMP_CASA_INSTALL_BODY"), timeout=300)
    print("install:", r.status_code, r.text[:400])
    if signature_refused(r):
        fail("VCF Operations refused the pack signature. " + KB, 3)
    if r.status_code >= 300:
        fail(f"install refused: HTTP {r.status_code}")

    deadline = time.time() + float(os.environ.get("FEDMP_INSTALL_TIMEOUT_S", "2100"))
    last, errors = None, 0
    while time.time() < deadline:
        time.sleep(15)
        try:  # the cluster may restart services during an install: a poll without an answer is tried again
            r = s.get(f"{base}/{pak_id}/status", timeout=60)
            doc = r.json()
            errors = 0
        except (requests.RequestException, ValueError) as e:
            errors += 1
            if errors >= 8:
                fail("no install status for two minutes: " + repr(e)[:160])
            continue
        overall, nodes = state_of(doc)
        line = json.dumps(doc, sort_keys=True)[:300]
        if line != last:
            print("status:", line)
            last = line
        if overall in FAILED or any(n in FAILED for n in nodes):
            fail(f"install failed: {overall or nodes}")
        if overall in DONE and all(not n or n in DONE for n in nodes):
            print("completed")
            return 0
    fail("the install did not end in time; see Administration, Integrations, Repository")


if __name__ == "__main__":
    sys.exit(main(sys.argv))
