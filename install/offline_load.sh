#!/bin/bash
# PROTOTYPE (docs/OFFLINE-BUNDLE.md): put the adapter image of an offline bundle in the Docker image store of a cloud
# proxy, with no registry and nothing left running. Run as root on every cloud proxy of the collector group that will
# run the account. The bundle comes from tools/make_offline_bundle.sh.
#
# Steps:
#   1. stop if the image is already there with the RepoDigest 127.0.0.1:5000/nsxfederation@<digest> (nothing to do);
#   2. check the bundle: the SHA-256 of the tar file (<tar>.sha256 next to it, or FEDMP_BUNDLE_SHA256) when there is
#      one, then SHA256SUMS of every file inside, and that the pack names that image;
#   3. refuse to go on if anything listens on port 5000;
#   4. docker load the registry image, and check its image ID;
#   5. run it on 127.0.0.1:5000 only (host network, REGISTRY_HTTP_ADDR), the storage folder of the bundle mounted
#      read-only;
#   6. docker pull 127.0.0.1:5000/nsxfederation@<digest>, without a login (Docker trusts 127.0.0.0/8 over plain HTTP
#      by default), and check that docker image inspect shows that RepoDigest;
#   7. always, also on failure or Ctrl-C: remove the registry container, the registry image (unless it was there
#      before, or --keep-registry-image) and the unpacked bundle. The adapter image stays in the store.
# --check only reports whether the image with that RepoDigest is in the store (exit 0) or not (exit 1); it changes
# nothing and does not check the checksums.
#
# usage: offline_load.sh [--check] [--keep-registry-image] <bundle folder or nsxfederation-offline-<release>.tar>
set -u

CONTAINER=fedmp-offline-registry
PORT=5000
WANT_REGISTRY=127.0.0.1:5000
WANT_REPOSITORY=/nsxfederation

say() { echo "$*"; }
die() { echo "ERROR: $*" >&2; exit 1; }
usage() { echo "usage: offline_load.sh [--check] [--keep-registry-image] <bundle folder or .tar>" >&2; exit 2; }

CHECK=0; KEEP=0; SRC=""
while [ $# -gt 0 ]; do
  case "$1" in
    --check) CHECK=1 ;;
    --keep-registry-image) KEEP=1 ;;
    -h|--help) usage ;;
    -*) usage ;;
    *) [ -z "$SRC" ] || usage; SRC="$1" ;;
  esac
  shift
done
[ -n "$SRC" ] || usage

# state for the cleanup
XDIR=""; CFG=""; STARTED=0; LOADED=0; HAD_REGISTRY_IMAGE=1; REG_NAME=""
cleanup() {
  rc=$?
  trap '' INT TERM HUP
  if [ "$STARTED" = 1 ]; then
    if docker rm -f "$CONTAINER" >/dev/null 2>&1; then
      say "cleanup: registry container removed, nothing listens on $WANT_REGISTRY any more"
    else
      echo "WARNING: could not remove the container $CONTAINER: remove it by hand (docker rm -f $CONTAINER)" >&2; rc=1
    fi
  fi
  if [ "$LOADED" = 1 ] && [ "$HAD_REGISTRY_IMAGE" = 0 ]; then
    if [ "$KEEP" = 1 ]; then
      say "cleanup: registry image $REG_NAME kept (--keep-registry-image)"
    elif docker rmi "$REG_NAME" >/dev/null 2>&1; then
      say "cleanup: registry image $REG_NAME removed"
    else
      echo "WARNING: could not remove the image $REG_NAME (docker rmi $REG_NAME)" >&2
    fi
  fi
  [ -z "$CFG" ] || rm -rf "$CFG"
  [ -z "$XDIR" ] || rm -rf "$XDIR"
  [ "$CHECK" = 1 ] || { [ "$rc" = 0 ] && say "DONE" || echo "FAILED (exit $rc). Nothing is left running." >&2; }
  exit "$rc"
}
trap cleanup EXIT
trap 'exit 1' INT TERM HUP

# ---- the bundle: a folder, or the tar file (only regular files and folders, under one top folder)
if [ -d "$SRC" ]; then
  TARF=""; BDIR="$(cd "$SRC" && pwd)"
elif [ -f "$SRC" ]; then
  TARF="$SRC"
  LIST=$(tar -tf "$TARF" 2>/dev/null) || die "$TARF is not a tar file"
  TOPS=$(printf '%s\n' "$LIST" | cut -d/ -f1 | sort -u)
  [ "$(printf '%s\n' "$TOPS" | wc -l)" = 1 ] && printf '%s' "$TOPS" | grep -Eq '^nsxfederation-offline-[0-9.]+$' \
    || die "$TARF is not an offline bundle (one folder nsxfederation-offline-<release> expected)"
  printf '%s\n' "$LIST" | grep -Eq '(^/|(^|/)\.\.(/|$))' && die "$TARF holds absolute paths or '..': refused"
  tar -tvf "$TARF" | cut -c1 | grep -qv '[-d]' && die "$TARF holds links or special files: refused"
  BUNDLE_NAME="$TOPS"
else
  die "no such bundle: $SRC"
fi

# bundle.info, without unpacking anything yet
if [ -n "$TARF" ]; then
  INFO_TEXT=$(tar -xOf "$TARF" "$BUNDLE_NAME/bundle.info" 2>/dev/null) || die "the bundle holds no bundle.info"
else
  [ -f "$BDIR/bundle.info" ] || die "$BDIR holds no bundle.info: not an offline bundle"
  INFO_TEXT=$(cat "$BDIR/bundle.info")
fi
info() { printf '%s\n' "$INFO_TEXT" | tr -d '\r' | sed -n "s/^$1=//p" | head -1; }
RELEASE=$(info RELEASE); DIGEST=$(info DIGEST); PAK=$(info PAK)
REG_NAME=$(info REGISTRY_IMAGE_NAME); REG_ID=$(info REGISTRY_IMAGE_ID)
printf '%s' "$DIGEST" | grep -Eq '^sha256:[0-9a-f]{64}$' || die "bundle.info: DIGEST is not an image digest: $DIGEST"
printf '%s' "$REG_NAME" | grep -Eq '^[a-z0-9][a-z0-9._/-]*:[A-Za-z0-9._-]+$' || die "bundle.info: REGISTRY_IMAGE_NAME is not an image name: $REG_NAME"
printf '%s' "$PAK" | grep -Eq '^NSXFederation_[0-9.]+_offline\.pak$' || die "bundle.info: PAK is not an offline pack: $PAK"
[ "$(info REGISTRY)" = "$WANT_REGISTRY" ] && [ "$(info REPOSITORY)" = "$WANT_REPOSITORY" ] \
  || die "bundle.info names $(info REGISTRY)$(info REPOSITORY), this script serves only $WANT_REGISTRY$WANT_REPOSITORY"
REF="$WANT_REGISTRY$WANT_REPOSITORY@$DIGEST"

docker info >/dev/null 2>&1 || die "cannot reach Docker: run as root on the cloud proxy"

present() {
  docker image inspect --format '{{range .RepoDigests}}{{println .}}{{end}}' "$REF" 2>/dev/null | grep -Fxq "$REF"
}

if [ "$CHECK" = 1 ]; then
  if present; then
    say "present: $REF (image $(docker image inspect --format '{{.Id}}' "$REF" 2>/dev/null)), release $RELEASE"
    say "The account can start on this cloud proxy without a registry."
    exit 0
  fi
  echo "NOT present: $REF (release $RELEASE). Run: offline_load.sh $SRC" >&2
  exit 1
fi

say "release $RELEASE, adapter image $REF"

# ---- 1. already done? (nothing is unpacked or loaded for that)
if docker container inspect "$CONTAINER" >/dev/null 2>&1; then
  say "      a container $CONTAINER is left from an earlier run: removing it"
  docker rm -f "$CONTAINER" >/dev/null 2>&1 || die "cannot remove the old container $CONTAINER"
fi
if present; then
  say "[1/6] the image is already in the store with RepoDigest $REF: nothing to do"
  exit 0
fi
say "[1/6] the image is not in the store yet"

# ---- 2. checksums
say "[2/6] checksums"
if [ -n "$TARF" ]; then
  want=""; from=""
  if [ -n "${FEDMP_BUNDLE_SHA256:-}" ]; then
    want=$(printf '%s\n' "$FEDMP_BUNDLE_SHA256" | awk 'NR==1 {print tolower($1)}'); from=FEDMP_BUNDLE_SHA256
  elif [ -f "$TARF.sha256" ]; then
    want=$(tr -d '\r' < "$TARF.sha256" | awk 'NF {print tolower($1); exit}'); from="$(basename "$TARF").sha256"
  fi
  if [ -n "$from" ]; then
    printf '%s' "$want" | grep -Eq '^[0-9a-f]{64}$' || die "$from holds no SHA-256"
    got=$(sha256sum "$TARF" | cut -d' ' -f1)
    [ "$got" = "$want" ] || die "bundle checksum MISMATCH: $TARF is $got, $from says $want"
    say "      bundle file: matches $from"
  else
    say "      bundle file: not checked (no $(basename "$TARF").sha256 next to it, FEDMP_BUNDLE_SHA256 not set)"
  fi
  XDIR=$(mktemp -d "${FEDMP_WORKDIR:-$(dirname "$TARF")}/.fedmp-offline.XXXXXX") || die "cannot make a work folder next to $TARF (set FEDMP_WORKDIR)"
  tar -xf "$TARF" -C "$XDIR" --no-same-owner --no-same-permissions || die "cannot unpack $TARF (disk space?)"
  BDIR="$XDIR/$BUNDLE_NAME"
  chmod -R a+rX "$BDIR/registry" 2>/dev/null
fi
[ -f "$BDIR/SHA256SUMS" ] || die "the bundle holds no SHA256SUMS"
(cd "$BDIR" && sha256sum --quiet --strict -c SHA256SUMS) || die "SHA256SUMS: the bundle is damaged or changed"
for f in bundle.info registry-image.tar "$PAK"; do
  grep -Eq "^[0-9a-f]{64}  $f\$" "$BDIR/SHA256SUMS" || die "SHA256SUMS does not list $f"
done
grep -Eq "^[0-9a-f]{64}  registry/" "$BDIR/SHA256SUMS" || die "SHA256SUMS lists no file of registry/"
say "      SHA256SUMS: every file matches"
if command -v python3 >/dev/null 2>&1; then
  PAKDIGEST=$(python3 -I -c 'import io,sys,zipfile
z=zipfile.ZipFile(io.BytesIO(zipfile.ZipFile(sys.argv[1]).read("adapter.zip")))
c=[n for n in z.namelist() if n.endswith(".conf") and "/" not in n][0]
v=dict(l.split("=",1) for l in z.read(c).decode().splitlines() if "=" in l)
print(v.get("REGISTRY",""), v.get("REPOSITORY",""), v["DIGEST"])' "$BDIR/$PAK" 2>/dev/null)
  [ "$PAKDIGEST" = "$WANT_REGISTRY $WANT_REPOSITORY $DIGEST" ] \
    || die "the pack $PAK names '${PAKDIGEST:-nothing}', bundle.info says $WANT_REGISTRY $WANT_REPOSITORY $DIGEST"
  say "      pack $PAK names $REF"
fi

# ---- 3. port 5000 must be free
say "[3/6] port $PORT"
if command -v ss >/dev/null 2>&1; then
  BUSY=$(ss -ltnH "sport = :$PORT" 2>/dev/null)
else
  BUSY=$( (exec 3<>"/dev/tcp/127.0.0.1/$PORT") 2>/dev/null && echo "127.0.0.1:$PORT answers" )
fi
[ -z "$BUSY" ] || die "port $PORT is in use on this cloud proxy, refusing to start a registry:
$BUSY
Find what listens there (ss -ltnp 'sport = :$PORT'); this script stops nothing it did not start."
say "      free"

# ---- 4. the registry image
say "[4/6] docker load registry-image.tar"
docker image inspect "$REG_NAME" >/dev/null 2>&1 || HAD_REGISTRY_IMAGE=0
LOADED=1
docker load -q -i "$BDIR/registry-image.tar" >/dev/null || die "docker load failed (disk space?)"
GOT_ID=$(docker image inspect --format '{{.Id}}' "$REG_NAME" 2>/dev/null)
[ -n "$REG_ID" ] && [ "$GOT_ID" = "$REG_ID" ] || die "the loaded image $REG_NAME is ${GOT_ID:-missing}, bundle.info says $REG_ID"
say "      $REG_NAME = $REG_ID"

# ---- 5. the registry, on 127.0.0.1:5000 only, storage read-only
say "[5/6] start the registry on $WANT_REGISTRY (read-only storage)"
STARTED=1
docker run -d --name "$CONTAINER" --network host --restart no \
  -e "REGISTRY_HTTP_ADDR=$WANT_REGISTRY" \
  -e REGISTRY_STORAGE_MAINTENANCE_UPLOADPURGING_ENABLED=false \
  -v "$BDIR/registry:/var/lib/registry:ro" "$REG_NAME" >/dev/null || die "cannot start the registry container"
up=0
for _ in $(seq 1 "${FEDMP_WAIT:-30}"); do
  if curl -fsS --noproxy '*' -o /dev/null "http://$WANT_REGISTRY/v2/" 2>/dev/null; then up=1; break; fi
  sleep 1
done
if [ $up = 0 ]; then
  docker logs --tail 5 "$CONTAINER" >&2 2>&1
  die "the registry does not answer on http://$WANT_REGISTRY/v2/"
fi

# ---- 6. the pull, as VCF Operations does it: by digest, without a login
say "[6/6] docker pull $REF"
CFG=$(mktemp -d) || die "mktemp failed"
DOCKER_CONFIG="$CFG" docker pull "$REF" || die "docker pull $REF failed"
present || die "pulled, but docker image inspect shows no RepoDigest $REF"
say "      the image is in the store: $REF (image $(docker image inspect --format '{{.Id}}' "$REF" 2>/dev/null))"
say "Install $PAK (from the bundle) in VCF Operations, with \"Allow unsigned PAK installation\". Run this script"
say "on every other cloud proxy of the collector group, and again after a reboot, upgrade or redeploy of this one."
exit 0
