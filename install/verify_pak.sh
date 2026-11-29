#!/bin/bash
# Verify a released pack before it is installed: the keyless signature of the .pak (the .sigstore.json bundle of the
# GitHub release, next to the pack) and the keyless signature of the adapter image the pack names, both made by this
# project's release workflow from a v* tag. VCF Operations cannot check them itself (KB 415279), so
# install_unsigned.sh calls this first.
#
# FEDMP_VERIFY=auto (default): a pack with <pack>.sigstore.json next to it must verify, or the install stops. A pack
#                  without it that names this project's release image (ghcr.io or Docker Hub, sorinplaton/nsxfederation)
#                  must still have a signed image, so removing the bundle does not skip the check. Any other pack (a
#                  build of your own, or a pack rewritten with repack.py) has no signature to check and is REFUSED,
#                  unless FEDMP_PAK_SHA256 names its checksum (and it matches) or FEDMP_VERIFY=0 is set on purpose.
# FEDMP_VERIFY=1   both checks are required; a missing bundle only skips the .pak check, the image check still runs.
# FEDMP_VERIFY=0   no check.
# FEDMP_IMAGE_REPO where to read the adapter image signature, default ghcr.io/sorinplaton/nsxfederation (the digest is
#                  the same on Docker Hub and in a registry that mirrors it, so any of them can be named here).
# FEDMP_PAK_SHA256 the SHA-256 the organisation recorded for this exact file (for a rewritten _site pack, the value
#                  of INSTALL-ENTERPRISE.md step 7). When set, it is checked first, whatever FEDMP_VERIFY says, and a
#                  mismatch stops the install. It needs no network, so it also works on an air-gapped site.
# FEDMP_RELEASE    the release expected, e.g. 1.13.7: the signatures must come from the workflow run of that tag, not of
#                  any release tag, so an older signed release is refused.
# cosign from the PATH, or the cosign 2.4.1 image through Docker. Needs python3.
# usage: verify_pak.sh <pak>
set -u
PAK="${1:?usage: verify_pak.sh <pak>}"
MODE="${FEDMP_VERIFY:-auto}"
REPO="${FEDMP_IMAGE_REPO:-ghcr.io/sorinplaton/nsxfederation}"
TAG_RX='v[0-9]+\.[0-9]+\.[0-9]+'
if [ -n "${FEDMP_RELEASE:-}" ]; then
  REL="${FEDMP_RELEASE#v}"
  printf '%s' "$REL" | grep -Eq '^[0-9]+\.[0-9]+\.[0-9]+$' || { echo "FEDMP_RELEASE must look like 1.13.7, not $FEDMP_RELEASE" >&2; exit 1; }
  TAG_RX="v$(printf '%s' "$REL" | sed 's/\./\\./g')"
fi
ID_RX="^https://github\.com/sorinplaton/vcf-ops-nsx-federation-mp/\.github/workflows/release\.yml@refs/tags/${TAG_RX}\$"
ISSUER=https://token.actions.githubusercontent.com
BUNDLE="$PAK.sigstore.json"

[ -f "$PAK" ] || { echo "no such pack: $PAK" >&2; exit 1; }
SHA_OK=0
if [ -n "${FEDMP_PAK_SHA256:-}" ]; then
  want=$(printf '%s' "$FEDMP_PAK_SHA256" | tr 'A-F' 'a-f'); got=$(sha256sum "$PAK" | cut -d' ' -f1)
  if [ "$got" = "$want" ]; then
    echo "pack checksum: matches the recorded value (FEDMP_PAK_SHA256)"; SHA_OK=1
  else
    echo "pack checksum: MISMATCH: $PAK is $got, the recorded value is $want. Not installing." >&2; exit 1
  fi
fi
[ "$MODE" = 0 ] && { echo "signature check skipped (FEDMP_VERIFY=0)"; exit 0; }

# the adapter image the pack names: REGISTRY, REPOSITORY and DIGEST of the .conf at the top of adapter.zip
CONF=$(python3 -c 'import io,sys,zipfile
z=zipfile.ZipFile(io.BytesIO(zipfile.ZipFile(sys.argv[1]).read("adapter.zip")))
c=[n for n in z.namelist() if n.endswith(".conf") and "/" not in n][0]
v=dict(l.split("=",1) for l in z.read(c).decode().splitlines() if "=" in l)
print(v.get("REGISTRY","") or "-", v.get("REPOSITORY","") or "-", v["DIGEST"])' "$PAK" 2>/dev/null)
read -r IMG_REGISTRY IMG_REPOSITORY DIGEST <<< "$CONF"
[ -n "${DIGEST:-}" ] || { echo "Not installing: cannot read the adapter image digest from $PAK (not a pack of this project?)" >&2; exit 1; }
case "$IMG_REGISTRY$IMG_REPOSITORY" in
  ghcr.io/sorinplaton/nsxfederation|docker.io/sorinplaton/nsxfederation|registry-1.docker.io/sorinplaton/nsxfederation|index.docker.io/sorinplaton/nsxfederation)
    RELEASED_IMAGE=1 ;;
  *) RELEASED_IMAGE=0 ;;
esac
if [ "$MODE" = auto ] && [ ! -f "$BUNDLE" ]; then
  if [ "$RELEASED_IMAGE" = 0 ]; then
    # a build of your own or a rewritten pack: no signature of this project covers it
    if [ "$SHA_OK" = 1 ]; then
      echo "signatures: none to check (no $(basename "$BUNDLE"), and the pack names $IMG_REGISTRY$IMG_REPOSITORY, not the release image); accepted on its checksum"
      exit 0
    fi
    echo "Not installing: $PAK cannot be verified. It has no $(basename "$BUNDLE") next to it and names $IMG_REGISTRY$IMG_REPOSITORY, not the release image." >&2
    echo "  - a released pack: download its .sigstore.json from the GitHub release and put it next to the pack;" >&2
    echo "  - a rewritten pack or a build of your own: set FEDMP_PAK_SHA256 to the checksum you recorded for this file," >&2
    echo "    or FEDMP_VERIFY=0 to install it without any check." >&2
    exit 1
  fi
  echo "no $(basename "$BUNDLE"): the pack names the release image $IMG_REGISTRY$IMG_REPOSITORY, whose signature is checked"
fi

# the official cosign 2.4.1 image, by digest: a tag can be moved to another image
COSIGN_IMAGE=ghcr.io/sigstore/cosign/cosign:v2.4.1@sha256:b03690aa52bfe94054187142fba24dc54137650682810633901767d8a3e15b31
if command -v cosign >/dev/null 2>&1; then
  cosign() { command cosign "$@"; }
elif command -v docker >/dev/null 2>&1; then
  DIR="$(cd "$(dirname "$PAK")" && pwd)"
  SUDO=""; docker info >/dev/null 2>&1 || SUDO=sudo
  cosign() { $SUDO docker run --rm -u "$(id -u):$(id -g)" -e HOME=/tmp -v "$DIR:$DIR:ro" -w "$DIR" \
               "$COSIGN_IMAGE" "$@"; }
else
  echo "cannot verify: neither cosign nor docker is installed (install cosign, or set FEDMP_VERIFY=0)" >&2; exit 1
fi

ERR=$(mktemp) || exit 1
trap 'rm -f "$ERR"' EXIT
rc=0
if [ -f "$BUNDLE" ]; then
  if cosign verify-blob --certificate-identity-regexp "$ID_RX" --certificate-oidc-issuer "$ISSUER" \
       --bundle "$(cd "$(dirname "$BUNDLE")" && pwd)/$(basename "$BUNDLE")" "$(cd "$(dirname "$PAK")" && pwd)/$(basename "$PAK")" >/dev/null 2>"$ERR"; then
    echo "pack signature: verified (release workflow of sorinplaton/vcf-ops-nsx-federation-mp)"
  else
    echo "pack signature: FAILED" >&2; tail -3 "$ERR" >&2; rc=1
  fi
else
  echo "pack signature: not checked, no $(basename "$BUNDLE") (the image check below still runs)"
fi
if cosign verify --certificate-identity-regexp "$ID_RX" --certificate-oidc-issuer "$ISSUER" "$REPO@$DIGEST" >/dev/null 2>"$ERR"; then
  echo "adapter image signature: verified ($REPO@$DIGEST)"
else
  echo "adapter image signature: FAILED ($REPO@$DIGEST)" >&2; tail -3 "$ERR" >&2; rc=1
fi
[ $rc = 0 ] || echo "Not installing: the pack or its image is not the one the release workflow built. FEDMP_VERIFY=0 skips this check." >&2
exit $rc
