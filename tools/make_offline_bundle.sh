#!/bin/bash
# PROTOTYPE (docs/OFFLINE-BUNDLE.md): build one file that puts the adapter image on a cloud proxy with no registry.
#
# Run on a connected Linux machine with Docker, skopeo, curl, python3 and GNU tar. From a published release it builds
# nsxfederation-offline-<release>.tar, which holds one folder:
#   registry/                    the storage folder of a registry:2 (distribution) holding the adapter image, copied
#                                by digest with skopeo --all --preserve-digests: blobs byte for byte, same digest
#   registry-image.tar           `docker save` of registry:2, pinned by digest, tagged fedmp-offline-registry:2
#   NSXFederation_<v>_offline.pak     the pack with REGISTRY=127.0.0.1:5000 and REPOSITORY=/nsxfederation (repack.py);
#   NSXFederation_<v>_offline.pak.sha256   the DIGEST line is unchanged
#   offline_load.sh              the cloud proxy side (install/offline_load.sh)
#   bundle.info                  release, digests, image ID of the registry image
#   SHA256SUMS                   every file above
# and nsxfederation-offline-<release>.tar.sha256 beside it.
#
# The pack comes from the GitHub release (default) or, with --pak-image, from the pack image on ghcr.io. The adapter
# image comes from the repository the pack names (ghcr.io/sorinplaton/nsxfederation), by the digest the pack names;
# FEDMP_IMAGE_REPO names another copy of it (Docker Hub, a mirror). Any digest or checksum mismatch stops the build.
#
# usage: make_offline_bundle.sh <release, e.g. 1.14.3> [--pak-image] [--out DIR]
set -euo pipefail

GH_REPO=sorinplaton/vcf-ops-nsx-federation-mp
PAK_IMAGE=ghcr.io/sorinplaton/nsxfederation-pak
# registry:2 (distribution), the one the release workflow uses for its tests, by digest: a tag can be moved
REGISTRY_IMAGE=registry@sha256:a3d8aaa63ed8681a604f1dea0aa03f100d5895b6a58ace528858a7b332415373
LOCAL_NAME=fedmp-offline-registry:2   # the name the image carries in the bundle (docker load keeps tags, not digests)
TARGET_REGISTRY=127.0.0.1:5000
TARGET_REPO=nsxfederation
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(dirname "$HERE")"

die() { echo "ERROR: $*" >&2; exit 1; }
usage() { echo "usage: make_offline_bundle.sh <release, e.g. 1.14.3> [--pak-image] [--out DIR]" >&2; exit 2; }

REL=""; FROM_IMAGE=0; OUT="$PWD"
while [ $# -gt 0 ]; do
  case "$1" in
    --pak-image) FROM_IMAGE=1 ;;
    --out) [ $# -ge 2 ] || usage; OUT="$2"; shift ;;
    -h|--help) usage ;;
    -*) usage ;;
    *) [ -z "$REL" ] || usage; REL="${1#v}" ;;
  esac
  shift
done
[ -n "$REL" ] || usage
printf '%s' "$REL" | grep -Eq '^[0-9]+\.[0-9]+\.[0-9]+$' || die "the release must look like 1.14.3, not $REL"
for t in docker skopeo curl python3 sha256sum tar; do
  command -v "$t" >/dev/null 2>&1 || die "$t is needed on this machine"
done
tar --version 2>/dev/null | grep -q 'GNU tar' || die "GNU tar is needed (the bundle is unpacked by GNU tar on the cloud proxy)"
[ -d "$OUT" ] || die "no such folder: $OUT"
OUT="$(cd "$OUT" && pwd)"
NAME="nsxfederation-offline-$REL"
TARFILE="$OUT/$NAME.tar"
[ ! -e "$TARFILE" ] || die "$TARFILE exists already; move it away first"

WORK="$(mktemp -d "$OUT/.fedmp-bundle.XXXXXX")"
B="$WORK/$NAME"
mkdir -p "$B/registry"
CONTAINER="fedmp-bundle-registry-$$"
cleanup() {
  rc=$?
  trap '' INT TERM HUP
  docker rm -f "$CONTAINER" >/dev/null 2>&1 || true
  docker rmi "$LOCAL_NAME" >/dev/null 2>&1 || true   # only the tag; the pinned image stays
  # files the registry container wrote can belong to root: hand them back before removing the work folder
  if ! rm -rf "$WORK" 2>/dev/null; then
    docker run --rm --entrypoint chown -v "$WORK:/w" "$REGISTRY_IMAGE" -R "$(id -u):$(id -g)" /w >/dev/null 2>&1 || true
    rm -rf "$WORK" || echo "WARNING: could not remove $WORK" >&2
  fi
  [ $rc = 0 ] || { rm -f "$TARFILE" "$TARFILE.sha256"; echo "FAILED: no bundle was written" >&2; }
  exit $rc
}
trap cleanup EXIT
trap 'exit 1' INT TERM HUP

# REGISTRY REPOSITORY DIGEST of the .conf at the top of adapter.zip in a pack
read_conf() {
  python3 -I -c 'import io,sys,zipfile
z=zipfile.ZipFile(io.BytesIO(zipfile.ZipFile(sys.argv[1]).read("adapter.zip")))
c=[n for n in z.namelist() if n.endswith(".conf") and "/" not in n][0]
v=dict(l.split("=",1) for l in z.read(c).decode().splitlines() if "=" in l)
print(v.get("REGISTRY","") or "-", v.get("REPOSITORY","") or "-", v["DIGEST"])' "$1"
}

# ---- 1. the pack, with its checksum
PAKDIR="$WORK/pak"; mkdir -p "$PAKDIR"
if [ "$FROM_IMAGE" = 0 ]; then
  echo "== pack: GitHub release v$REL"
  curl -fsSL -o "$WORK/release.json" "https://api.github.com/repos/$GH_REPO/releases/tags/v$REL" \
    || die "cannot read the GitHub release v$REL"
  ASSETS=$(python3 -I -c 'import json,re,sys
a=[x for x in json.load(open(sys.argv[1])).get("assets",[]) if re.fullmatch(r"NSXFederation_[0-9.]+\.pak",x["name"])]
if len(a)!=1: sys.exit("the release has %d packs, expected 1" % len(a))
print(a[0]["name"], a[0]["browser_download_url"])' "$WORK/release.json") || die "release v$REL: no single NSXFederation_<version>.pak asset"
  read -r PAKNAME PAKURL <<< "$ASSETS"
  curl -fsSL -o "$PAKDIR/$PAKNAME" "$PAKURL" || die "cannot download $PAKURL"
  curl -fsSL -o "$PAKDIR/$PAKNAME.sha256" "$PAKURL.sha256" || die "cannot download $PAKURL.sha256"
  want=$(awk 'NF {print tolower($1); exit}' "$PAKDIR/$PAKNAME.sha256")
  PAK_SOURCE="https://github.com/$GH_REPO/releases/tag/v$REL"
else
  echo "== pack: $PAK_IMAGE:$REL"
  PAK_DIGEST=$(skopeo inspect --format '{{.Digest}}' "docker://$PAK_IMAGE:$REL") || die "cannot read $PAK_IMAGE:$REL"
  printf '%s' "$PAK_DIGEST" | grep -Eq '^sha256:[0-9a-f]{64}$' || die "not a digest: $PAK_DIGEST"
  skopeo copy --all "docker://$PAK_IMAGE@$PAK_DIGEST" "oci:$WORK/pakimg:pak" >/dev/null || die "cannot copy $PAK_IMAGE@$PAK_DIGEST"
  python3 -I - "$WORK/pakimg" "$WORK" <<'EOF' || die "cannot unpack the pack image"
import json, os, sys, tarfile
img, dest = sys.argv[1], sys.argv[2]
blob = lambda d: os.path.join(img, "blobs", "sha256", d.split(":")[1])
man = json.load(open(blob(json.load(open(os.path.join(img, "index.json")))["manifests"][0]["digest"])))
while "manifests" in man:
    man = json.load(open(blob(man["manifests"][0]["digest"])))
with tarfile.open(blob(man["layers"][0]["digest"])) as t:
    for m in t.getmembers():
        if not (m.isfile() or m.isdir()) or m.name.startswith("/") or ".." in m.name.split("/"):
            sys.exit(f"unexpected member in the pack image: {m.name}")
    t.extractall(dest)
EOF
  [ -f "$PAKDIR/SHA256SUMS" ] || die "the pack image holds no pak/SHA256SUMS"
  PAKNAME=$(cd "$PAKDIR" && ls NSXFederation_*.pak 2>/dev/null | head -1) || true
  [ -n "$PAKNAME" ] || die "the pack image holds no pak/NSXFederation_<version>.pak"
  want=$(awk -v n="$PAKNAME" '{f=$2; sub(/^\*/,"",f)} f==n {print tolower($1); exit}' "$PAKDIR/SHA256SUMS")
  PAK_SOURCE="$PAK_IMAGE@$PAK_DIGEST"
fi
printf '%s' "$want" | grep -Eq '^[0-9a-f]{64}$' || die "no SHA-256 published for $PAKNAME"
got=$(sha256sum "$PAKDIR/$PAKNAME" | cut -d' ' -f1)
[ "$got" = "$want" ] || die "checksum MISMATCH: $PAKNAME is $got, the release says $want"
echo "pack: $PAKNAME, SHA-256 $got (matches the published value)"
V="${PAKNAME#NSXFederation_}"; V="${V%.pak}"

read -r SRC_REGISTRY SRC_REPOSITORY DIGEST <<< "$(read_conf "$PAKDIR/$PAKNAME")" || die "cannot read the adapter image from $PAKNAME"
printf '%s' "$DIGEST" | grep -Eq '^sha256:[0-9a-f]{64}$' || die "the pack names no image digest: $DIGEST"
[ "$SRC_REGISTRY" != - ] || SRC_REGISTRY=docker.io
SRC_REPO="${FEDMP_IMAGE_REPO:-$SRC_REGISTRY$SRC_REPOSITORY}"
echo "adapter image: $SRC_REGISTRY$SRC_REPOSITORY@$DIGEST (copied from $SRC_REPO)"

# ---- 2. a throwaway registry with the storage folder of the bundle, the adapter image copied into it by digest
echo "== registry image: $REGISTRY_IMAGE"
docker pull --platform linux/amd64 "$REGISTRY_IMAGE" >/dev/null || die "cannot pull $REGISTRY_IMAGE"
ARCH=$(docker image inspect --format '{{.Os}}/{{.Architecture}}' "$REGISTRY_IMAGE") || die "cannot inspect $REGISTRY_IMAGE"
[ "$ARCH" = linux/amd64 ] || die "the registry image is $ARCH; the cloud proxy needs linux/amd64"
PORT=$(python3 -I -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1])')
docker run -d --name "$CONTAINER" -p "127.0.0.1:$PORT:5000" -v "$B/registry:/var/lib/registry" "$REGISTRY_IMAGE" >/dev/null \
  || die "cannot start the build registry"
for _ in $(seq 1 "${FEDMP_WAIT:-30}"); do
  curl -fsS --noproxy '*' -o /dev/null "http://127.0.0.1:$PORT/v2/" 2>/dev/null && break
  sleep 1
done
curl -fsS --noproxy '*' -o /dev/null "http://127.0.0.1:$PORT/v2/" || die "the build registry does not answer on 127.0.0.1:$PORT"

echo "== copy $SRC_REPO@$DIGEST"
skopeo copy --all --preserve-digests --dest-tls-verify=false \
  "docker://$SRC_REPO@$DIGEST" "docker://127.0.0.1:$PORT/$TARGET_REPO:$REL" || die "skopeo copy failed"
ACCEPT='application/vnd.oci.image.index.v1+json, application/vnd.docker.distribution.manifest.list.v2+json, application/vnd.oci.image.manifest.v1+json, application/vnd.docker.distribution.manifest.v2+json'
SERVED=$(curl -fsS --noproxy '*' -I -H "Accept: $ACCEPT" "http://127.0.0.1:$PORT/v2/$TARGET_REPO/manifests/$DIGEST" \
  | tr -d '\r' | awk -F': ' 'tolower($1)=="docker-content-digest" {print $2}') || die "the build registry does not serve $DIGEST"
[ "$SERVED" = "$DIGEST" ] || die "digest MISMATCH: the build registry serves ${SERVED:-nothing} for $DIGEST"
docker rm -f "$CONTAINER" >/dev/null || die "cannot stop the build registry"

# files written by the registry container: owned by this user, so they can be read, packed and removed
docker run --rm --entrypoint chown -v "$B/registry:/s" "$REGISTRY_IMAGE" -R "$(id -u):$(id -g)" /s >/dev/null \
  || die "cannot take ownership of the registry storage"
# every blob hashes to its name; the manifest of DIGEST and what it names are there, in the repository
python3 -I - "$B/registry" "$TARGET_REPO" "$DIGEST" <<'EOF' || die "the registry storage does not hold the image as named by the pack"
import hashlib, json, os, sys
root, repo, digest = sys.argv[1], sys.argv[2], sys.argv[3]
v2 = os.path.join(root, "docker", "registry", "v2")
blobs = os.path.join(v2, "blobs", "sha256")
def path(d):
    h = d.split(":", 1)[1]
    return os.path.join(blobs, h[:2], h, "data")
n = 0
for dirpath, _, files in os.walk(blobs):
    if "data" in files:
        h = hashlib.sha256(open(os.path.join(dirpath, "data"), "rb").read()).hexdigest()
        if h != os.path.basename(dirpath):
            sys.exit(f"blob {os.path.basename(dirpath)} hashes to {h}")
        n += 1
def need(d, kind):
    if not os.path.isfile(path(d)):
        sys.exit(f"missing {kind} {d}")
link = os.path.join(v2, "repositories", repo, "_manifests", "revisions", "sha256", digest.split(":")[1], "link")
if not os.path.isfile(link) or open(link).read().strip() != digest:
    sys.exit(f"the repository {repo} has no manifest {digest}")
need(digest, "manifest")
todo = [digest]
while todo:
    m = json.load(open(path(todo.pop())))
    for c in m.get("manifests", []):
        need(c["digest"], "manifest"); todo.append(c["digest"])
    for b in ([m["config"]] if "config" in m else []) + m.get("layers", []):
        need(b["digest"], "blob")
print(f"registry storage: {n} blobs, all match their digest; {digest} complete")
EOF

# ---- 3. the registry image, as docker save output under a local name (docker load keeps tags, not digests)
docker tag "$REGISTRY_IMAGE" "$LOCAL_NAME" || die "cannot tag $REGISTRY_IMAGE"
REGISTRY_IMAGE_ID=$(docker image inspect --format '{{.Id}}' "$LOCAL_NAME") || die "cannot inspect $LOCAL_NAME"
docker save -o "$B/registry-image.tar" "$LOCAL_NAME" || die "docker save failed"
docker rmi "$LOCAL_NAME" >/dev/null || true

# ---- 4. the pack, pointed at 127.0.0.1:5000/nsxfederation; the digest line must not change
OPAK="NSXFederation_${V}_offline.pak"
cp "$PAKDIR/$PAKNAME" "$B/$OPAK"
python3 -I "$HERE/repack.py" "$B/$OPAK" "$TARGET_REGISTRY" "$TARGET_REPO" >/dev/null || die "repack.py failed"
read -r NEW_REGISTRY NEW_REPOSITORY NEW_DIGEST <<< "$(read_conf "$B/$OPAK")" || die "cannot read the rewritten pack"
[ "$NEW_REGISTRY" = "$TARGET_REGISTRY" ] && [ "$NEW_REPOSITORY" = "/$TARGET_REPO" ] \
  || die "the rewritten pack names $NEW_REGISTRY$NEW_REPOSITORY, not $TARGET_REGISTRY/$TARGET_REPO"
[ "$NEW_DIGEST" = "$DIGEST" ] || die "digest MISMATCH: the rewritten pack names $NEW_DIGEST, the release $DIGEST"
(cd "$B" && sha256sum "$OPAK" > "$OPAK.sha256")
echo "rewritten pack: $OPAK -> $TARGET_REGISTRY/$TARGET_REPO@$DIGEST"

# ---- 5. the cloud proxy script, bundle.info, SHA256SUMS, the tar file
cp "$ROOT/install/offline_load.sh" "$B/offline_load.sh"
chmod 755 "$B/offline_load.sh"
cat > "$B/bundle.info" <<EOF
RELEASE=$REL
PAK=$OPAK
PAK_SOURCE=$PAK_SOURCE
PAK_ORIGINAL=$PAKNAME
PAK_ORIGINAL_SHA256=$got
IMAGE_SOURCE=$SRC_REPO@$DIGEST
REGISTRY=$TARGET_REGISTRY
REPOSITORY=/$TARGET_REPO
DIGEST=$DIGEST
REGISTRY_IMAGE=$REGISTRY_IMAGE
REGISTRY_IMAGE_NAME=$LOCAL_NAME
REGISTRY_IMAGE_ID=$REGISTRY_IMAGE_ID
EOF
(cd "$B" && find . -type f ! -name SHA256SUMS -print | sed 's|^\./||' | LC_ALL=C sort | while IFS= read -r f; do
  sha256sum "$f"; done > SHA256SUMS)
tar -cf "$TARFILE" -C "$WORK" --owner=0 --group=0 --numeric-owner --sort=name "$NAME" || die "tar failed"
(cd "$OUT" && sha256sum "$NAME.tar" > "$NAME.tar.sha256")
echo
echo "bundle: $TARFILE ($(du -h "$TARFILE" | cut -f1))"
echo "SHA-256: $(cut -d' ' -f1 "$TARFILE.sha256")   (also in $NAME.tar.sha256; record it with the transfer)"
echo "adapter image: $TARGET_REGISTRY/$TARGET_REPO@$DIGEST"
echo "next: on every cloud proxy of the collector group, as root: bash offline_load.sh $NAME.tar"
echo "      (offline_load.sh is inside the bundle: tar -xOf $NAME.tar $NAME/offline_load.sh > offline_load.sh)"
