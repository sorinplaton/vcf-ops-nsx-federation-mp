#!/bin/bash
# Install the pack, which is not signed by Broadcom, with an administrator doing the one step VCF Operations keeps for
# its UI. The CaSA upload API refuses a pack without a Broadcom signature even while "Allow unsigned PAK installation"
# is on (VCF Operations 9.1.2), so the upload is done in the UI; this script does everything around it:
#
# 1. checks the pack with verify_pak.sh: its SHA-256 against FEDMP_PAK_SHA256, <pack>.sha256 or a SHA256SUMS next to
#    it, no cosign needed; FEDMP_VERIFY=1 adds the optional signature check (cosign or Docker); a failed check stops everything;
# 2. turns "Allow unsigned PAK installation" on with the CaSA API, and reads it back;
# 3. tells the administrator what to do in the UI, and waits until VCF Operations reports the version of the pack;
# 4. turns the setting off again, however the script ends (success, failure, Ctrl-C), and reads it back; VCF
#    Operations refuses that while the install still runs (HTTP 412), so it retries for up to 15 minutes;
# 5. stops and starts the NSX Federation accounts (VCF Operations leaves them FAILED after an install), and deletes
#    the alert and symptom definitions an older version left behind (cleanup_content.py).
#
# Needs OPS_HOST and OPS_PW (the local admin account; OPS_USER for another one) and python3 with "requests". OPS_CA
# names a PEM file to check the certificate of VCF Operations; OPS_INSECURE=1 skips the check (lab only).
# Exit code 0 only when the install was seen AND the setting is off again.
# usage: install_unsigned.sh <pak>
D="$(cd "$(dirname "$0")" && pwd)"
: "${OPS_HOST:?set OPS_HOST}" "${OPS_PW:?set OPS_PW}" "${1:?usage: install_unsigned.sh <pak>}"
PAK="$1"

"$D/verify_pak.sh" "$PAK" || exit 1

rc=1; switched=0; done=0
finish() {
  [ $done = 1 ] && return; done=1
  trap '' INT TERM HUP
  if [ $switched = 1 ]; then
    if ! python3 "$D/install_pak.py" unsigned disable; then
      echo "WARNING: \"Allow unsigned PAK installation\" may still be on: check https://$OPS_HOST/admin > Administrator Settings > Security Settings" >&2
      rc=1
    fi
  fi
  exit $rc
}
trap finish EXIT
trap 'rc=130; exit 130' INT TERM HUP

python3 "$D/install_pak.py" unsigned enable || exit 1
switched=1

cat <<MSG

Now, in VCF Operations (https://$OPS_HOST/ui), Administration > Integrations > Repository > Add:
  - file: $(cd "$(dirname "$PAK")" && pwd)/$(basename "$PAK")
  - tick "Install the PAK file even if it is already installed" and "Ignore the PAK file signature checking";
  - Upload, accept the agreement, Install.
This script waits for VCF Operations to report the new version, then switches the setting off.

MSG
python3 "$D/install_pak.py" wait "$PAK" || exit 1
# VCF Operations reports the version before the install has fully finished: the disable retries while it runs
off=1; python3 "$D/install_pak.py" unsigned disable && { switched=0; off=0; }
# the pack is installed: restart the accounts and clean up whatever the switch-off did
python3 "$D/install_pak.py" restart || echo "WARNING: stop and start the NSX Federation accounts by hand" >&2
# an upgrade keeps the definitions the new version no longer ships: delete those orphans (pack IDs only)
python3 "$D/cleanup_content.py" "$PAK" --delete $([ "${OPS_INSECURE:-0}" = 1 ] && echo --insecure) \
  || echo "WARNING: orphan definitions were not all removed; run cleanup_content.py again" >&2
rc=$off
