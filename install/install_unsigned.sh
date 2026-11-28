#!/bin/bash
# Install the pack, which is not signed by Broadcom, with the cluster administration API of VCF Operations (CaSA,
# basic authentication of the local admin account). No browser, no call internal to the UI.
#
# 1. Checks the signatures with verify_pak.sh: a released pack (its .sigstore.json next to it, or a pack that names the
#    release image) must verify, or nothing is installed. FEDMP_VERIFY=0 skips the check, FEDMP_VERIFY=1 requires it.
# 2. Stops unless the admin confirms that "Allow unsigned PAK installation" is on (FEDMP_UNSIGNED_PAK_ENABLED=1): no API
#    sets or reads that setting (KB 415279), so the admin turns it on in the admin console before, and off after.
# 3. Uploads and installs the pack (install_pak.py), then deletes the alert and symptom definitions an older version
#    left behind (cleanup_content.py).
#
# Needs OPS_HOST and OPS_PW (password of the local admin account; OPS_USER to use another one) in the environment, and
# python3 with "requests". OPS_CA names a PEM file to check the certificate of VCF Operations; OPS_INSECURE=1 skips the
# check (lab only). Exit code: 0 when the install completed, 3 when the unsigned-PAK setting must be turned on first.
# usage: install_unsigned.sh <pak>
D="$(cd "$(dirname "$0")" && pwd)"
: "${OPS_HOST:?set OPS_HOST}" "${OPS_PW:?set OPS_PW}" "${1:?usage: install_unsigned.sh <pak>}"

"$D/verify_pak.sh" "$1" || exit 1

if [ "${FEDMP_UNSIGNED_PAK_ENABLED:-0}" != 1 ]; then
  cat >&2 <<'MSG'
STOP: this pack is not signed by Broadcom. VCF Operations installs it only while "Allow unsigned PAK installation"
is on, and no API can turn that setting on or off (Broadcom KB 415279). An administrator turns it on:

  https://<VCF Operations>/admin > Administrator Settings > Security Settings > ENABLE UNSIGNED PAK INSTALLATION

then runs this script again with FEDMP_UNSIGNED_PAK_ENABLED=1, and turns the setting off again after the install.
MSG
  exit 3
fi

FEDMP_UNSIGNED_PAK_ENABLED=1 timeout 2400 python3 "$D/install_pak.py" "$1"; rc=$?
if [ $rc = 0 ]; then
  # an upgrade keeps the definitions the new version no longer ships: delete those orphans (pack IDs only)
  python3 "$D/cleanup_content.py" "$1" --delete $([ "${OPS_INSECURE:-0}" = 1 ] && echo --insecure) \
    || echo "WARNING: orphan definitions were not all removed; run cleanup_content.py again" >&2
fi
echo >&2
echo "REMINDER: turn \"Allow unsigned PAK installation\" off again: https://$OPS_HOST/admin > Administrator Settings > Security Settings" >&2
exit $rc
