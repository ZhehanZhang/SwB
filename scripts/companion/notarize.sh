#!/bin/bash
set -euo pipefail
umask 077
[[ $# == 1 ]]
work=$(cd "$1" && pwd)
key="${ASC_KEY_PATH:?}"
key_id="${ASC_KEY_ID:?}"
issuer="${ASC_ISSUER_ID:?}"
test -f "$key" && test ! -L "$key"
[[ "$key_id" =~ ^[A-Z0-9]{10}$ ]] || { echo 'Key ID format invalid' >&2; exit 1; }
[[ "$issuer" =~ ^[A-Fa-f0-9]{8}(-[A-Fa-f0-9]{4}){3}-[A-Fa-f0-9]{12}$ ]] || { echo 'Issuer format invalid' >&2; exit 1; }
cd "$work/input"
shasum -a 256 -c submission.zip.sha256
zip="$PWD/submission.zip"
if ! xcrun notarytool submit "$zip" --key "$key" --key-id "$key_id" --issuer "$issuer" --wait --timeout 15m --output-format json >"$work/notary-result.json" 2>"$work/notary-submit.log"; then
  jq -r 'if ((.id // "")|test("^[A-Fa-f0-9-]{36}$")) then "Apple submission ID: " + .id else empty end' "$work/notary-result.json" 2>/dev/null || :
  if grep -Eiq 'unauthorized|invalid credentials|401' "$work/notary-submit.log"; then
    echo 'Apple rejected the API credentials.' >&2
  elif grep -Eiq '403|forbidden|permission' "$work/notary-submit.log"; then
    echo 'Apple denied access with the API credentials.' >&2
  else
    echo 'Apple submission returned nonzero.' >&2
  fi
  exit 1
fi
jq -er 'select(.status == "Accepted") | "Apple accepted submission " + .id' "$work/notary-result.json" || { jq -r '.status' "$work/notary-result.json"; exit 1; }
exported=$(mktemp -d "$work/notary-accepted.XXXXXXXX")
ditto -x -k "$zip" "$exported"
app="$exported/SwB Companion.app"
req='anchor apple generic and identifier "one.swb.companion" and certificate 1[field.1.2.840.113635.100.6.2.6] exists and certificate leaf[field.1.2.840.113635.100.6.1.13] exists and certificate leaf[subject.OU] = "Q64ZL36CJN"'
codesign --verify --all-architectures --deep --strict -R "=$req" "$app"
xcrun stapler staple "$app"
xcrun stapler validate "$app"
spctl --assess --type execute -a -vv "$app"
spctl --assess --type install -a -vv "$app"
mkdir "$work/release"
cd "$work/release"
ditto -c -k --sequesterRsrc --keepParent "$app" swb-companion-macos.zip
shasum -a 256 swb-companion-macos.zip >swb-companion-macos.zip.sha256
shasum -a 256 -c swb-companion-macos.zip.sha256
shasum -a 256 swb-companion-macos.zip swb-companion-macos.zip.sha256 >SHA256SUMS
cat swb-companion-macos.zip.sha256
