#!/bin/bash
# Check a pack before it is installed. install_unsigned.sh calls this first.
#
# By default nothing beyond a checksum is needed: no cosign, no Docker, no network.
#   - FEDMP_PAK_SHA256, when set, is the SHA-256 the organisation recorded for this exact file (for a rewritten _site
#     pack, the value of INSTALL-ENTERPRISE.md step 7). The file must match it, whatever FEDMP_VERIFY says.
#   - Otherwise, <pack>.sha256 next to the pack (from the GitHub release, or written at step 7 of the enterprise
#     guide) must match; a .sha256 without a SHA-256 in it stops the install. Without it, a SHA256SUMS file next to the
#     pack (from the pack image) must match when it lists the pack.
#   - Without any of them the pack is refused, unless FEDMP_ALLOW_UNCHECKED=1 (installed with a warning), or
#     FEDMP_VERIFY=1 with the .sigstore.json of the pack next to it (its signature is checked instead).
#   - The pack must be a pack of this project: the adapter image digest is read from it and printed.
#
# Optional signature check, FEDMP_VERIFY=1: the keyless signature of the .pak (its .sigstore.json from the GitHub
# release, next to the pack, when present) and of the adapter image the pack names, both made by this project's
# release workflow from a v* tag. Needs cosign on the PATH, or Docker to run the cosign 2.4.1 image, and access to
# Sigstore and to the registry of the image. VCF Operations cannot check these signatures itself (KB 415279).
# FEDMP_ALLOW_UNCHECKED=1 installs a pack for which no checksum is given at all, with a warning.
# FEDMP_VERIFY=0   (default) no signature check.
# FEDMP_VERIFY=1   (also: auto) the signature check above; any failure stops the install. Any other value is refused.
# FEDMP_IMAGE_REPO where to read the adapter image signature, default ghcr.io/sorinplaton/nsxfederation (the digest is
#                  the same on Docker Hub and in a registry that mirrors it, so any of them can be named here).
# FEDMP_RELEASE    only with FEDMP_VERIFY=1: the release expected, e.g. 1.13.7: the signatures must come from the workflow
#                  run of that tag, not of any release tag, so an older signed release is refused.
# Needs python3.
# usage: verify_pak.sh <pak>
set -u
PAK="${1:?usage: verify_pak.sh <pak>}"
case "${FEDMP_VERIFY:-0}" in
  0) MODE=0 ;;
  1|auto) MODE=1 ;;
  *) echo "FEDMP_VERIFY must be 0 (default, no signature check) or 1, not ${FEDMP_VERIFY}" >&2; exit 1 ;;
esac
REPO="${FEDMP_IMAGE_REPO:-ghcr.io/sorinplaton/nsxfederation}"
TAG_RX='v[0-9]+\.[0-9]+\.[0-9]+'
if [ "$MODE" = 1 ] && [ -n "${FEDMP_RELEASE:-}" ]; then
  REL="${FEDMP_RELEASE#v}"
  printf '%s' "$REL" | grep -Eq '^[0-9]+\.[0-9]+\.[0-9]+$' || { echo "FEDMP_RELEASE must look like 1.13.7, not $FEDMP_RELEASE" >&2; exit 1; }
  TAG_RX="v$(printf '%s' "$REL" | sed 's/\./\\./g')"
fi
ID_RX="^https://github\.com/sorinplaton/vcf-ops-nsx-federation-mp/\.github/workflows/release\.yml@refs/tags/${TAG_RX}\$"
ISSUER=https://token.actions.githubusercontent.com
BUNDLE="$PAK.sigstore.json"

[ -f "$PAK" ] || { echo "no such pack: $PAK" >&2; exit 1; }
HEX64='^[0-9a-f]{64}$'
if [ -n "${FEDMP_PAK_SHA256:-}" ]; then
  # the first word, so "<sha256>  <file>" as sha256sum prints it, or a trailing space, still work
  want=$(printf '%s\n' "$FEDMP_PAK_SHA256" | awk 'NR==1 {print tolower($1)}')
  printf '%s' "$want" | grep -Eq "$HEX64" || { echo "FEDMP_PAK_SHA256 is not a SHA-256 (64 hexadecimal characters): $FEDMP_PAK_SHA256" >&2; exit 1; }
  got=$(sha256sum "$PAK" | cut -d' ' -f1)
  if [ "$got" = "$want" ]; then
    echo "pack checksum: matches the recorded value (FEDMP_PAK_SHA256)"
  else
    echo "pack checksum: MISMATCH: $PAK is $got, the recorded value is $want. Not installing." >&2; exit 1
  fi
else
  # <pack>.sha256 is what the GitHub release carries (and step 7 of INSTALL-ENTERPRISE.md writes): it is about this
  # pack whatever name its line gives, so its first hash is taken. SHA256SUMS is what the pack image carries: only
  # the line that names the pack counts. Windows line ends are ignored.
  want=""; SUMS=""
  if [ -f "$PAK.sha256" ]; then
    SUMS="$(basename "$PAK.sha256")"
    want=$(tr -d '\r' < "$PAK.sha256" | awk 'NF {print tolower($1); exit}')
    printf '%s' "$want" | grep -Eq "$HEX64" || { echo "pack checksum: $SUMS holds no SHA-256. Not installing; fix or remove it, or set FEDMP_PAK_SHA256." >&2; exit 1; }
  elif [ -f "$(dirname "$PAK")/SHA256SUMS" ]; then
    want=$(tr -d '\r' < "$(dirname "$PAK")/SHA256SUMS" | awk -v n="$(basename "$PAK")" '{f=$2; sub(/^\*/,"",f)} f==n {print tolower($1); exit}')
    if [ -n "$want" ]; then
      SUMS=SHA256SUMS
    else
      echo "WARNING: SHA256SUMS next to the pack does not list $(basename "$PAK"): it was not used" >&2
    fi
  fi
  if [ -n "$want" ]; then
    got=$(sha256sum "$PAK" | cut -d' ' -f1)
    if [ "$got" = "$want" ]; then
      echo "pack checksum: matches $SUMS"
    else
      echo "pack checksum: MISMATCH: $PAK is $got, $SUMS says $want. Not installing." >&2; exit 1
    fi
  else
    if [ "${FEDMP_ALLOW_UNCHECKED:-0}" = 1 ]; then
      echo "pack checksum: not checked (FEDMP_ALLOW_UNCHECKED=1)"
      echo "WARNING: no checksum was checked; the pack is installed as it is" >&2
    elif [ "$MODE" = 1 ] && [ -f "$BUNDLE" ]; then
      echo "pack checksum: none; the signature of the pack is checked below instead"
    else
      echo "Not installing: no checksum for $(basename "$PAK"). Set FEDMP_PAK_SHA256 to the value recorded for this file," >&2
      echo "or put $(basename "$PAK").sha256 next to it; FEDMP_ALLOW_UNCHECKED=1 installs it without any check." >&2
      exit 1
    fi
  fi
fi

# the adapter image the pack names: REGISTRY, REPOSITORY and DIGEST of the .conf at the top of adapter.zip
CONF=$(python3 -c 'import io,sys,zipfile
z=zipfile.ZipFile(io.BytesIO(zipfile.ZipFile(sys.argv[1]).read("adapter.zip")))
c=[n for n in z.namelist() if n.endswith(".conf") and "/" not in n][0]
v=dict(l.split("=",1) for l in z.read(c).decode().splitlines() if "=" in l)
print(v.get("REGISTRY","") or "-", v.get("REPOSITORY","") or "-", v["DIGEST"])' "$PAK" 2>/dev/null)
read -r IMG_REGISTRY IMG_REPOSITORY DIGEST <<< "$CONF"
[ -n "${DIGEST:-}" ] || { echo "Not installing: cannot read the adapter image digest from $PAK (not a pack of this project?)" >&2; exit 1; }
echo "adapter image: $IMG_REGISTRY$IMG_REPOSITORY@$DIGEST"
[ "$MODE" = 0 ] && { echo "signatures: not checked (optional: FEDMP_VERIFY=1, needs cosign or Docker)"; exit 0; }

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
  echo "cannot verify: neither cosign nor docker is installed (install cosign, or leave FEDMP_VERIFY unset to skip the optional signature check)" >&2; exit 1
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
[ $rc = 0 ] || echo "Not installing: the pack or its image is not the one the release workflow built. Leave FEDMP_VERIFY unset to install without the optional signature check." >&2
exit $rc
