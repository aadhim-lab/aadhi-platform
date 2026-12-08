#!/usr/bin/env bash
set -euo pipefail

: "${AADHI_IOS_CERTIFICATE_BASE64:?Configure the iOS distribution certificate secret}"
: "${AADHI_IOS_CERTIFICATE_PASSWORD:?Configure the certificate password secret}"
: "${AADHI_IOS_PROFILE_BASE64:?Configure the iOS ad hoc provisioning profile secret}"

work_dir=$(mktemp -d "${RUNNER_TEMP:-/tmp}/aadhi-ios-sign.XXXXXXXX")
keychain="$work_dir/signing.keychain-db"
profile_path=
cleanup() {
  security delete-keychain "$keychain" >/dev/null 2>&1 || true
  if [[ -n "$profile_path" ]]; then rm -f "$profile_path"; fi
  rm -rf "$work_dir"
}
trap cleanup EXIT

printf '%s' "$AADHI_IOS_CERTIFICATE_BASE64" | base64 -D > "$work_dir/certificate.p12"
printf '%s' "$AADHI_IOS_PROFILE_BASE64" | base64 -D > "$work_dir/profile.mobileprovision"
security cms -D -i "$work_dir/profile.mobileprovision" > "$work_dir/profile.plist"

python3 - "$work_dir" <<'PY'
from datetime import datetime, timezone
from pathlib import Path
import plistlib
import sys
import uuid

work = Path(sys.argv[1])
profile = plistlib.loads((work / "profile.plist").read_bytes())
team, = profile["TeamIdentifier"]
bundle = "io.aadhi.browser"
entitlements = profile["Entitlements"]
prefix, = profile["ApplicationIdentifierPrefix"]
if entitlements["application-identifier"] != f"{prefix}.{bundle}":
    sys.exit(f"The provisioning profile must target {bundle}.")
if not profile.get("ProvisionedDevices") or entitlements.get("get-task-allow"):
    sys.exit("Use an ad hoc distribution profile with registered iPhones.")
if profile["ExpirationDate"].replace(tzinfo=timezone.utc) <= datetime.now(timezone.utc):
    sys.exit("The provisioning profile has expired.")

profile_uuid = str(uuid.UUID(profile["UUID"]))
(work / "team.txt").write_text(team)
(work / "uuid.txt").write_text(profile_uuid)
with (work / "export.plist").open("wb") as export:
    plistlib.dump({
        "method": "release-testing",
        "teamID": team,
        "signingStyle": "manual",
        "signingCertificate": "Apple Distribution",
        "provisioningProfiles": {bundle: profile_uuid},
    }, export)
PY

team=$(cat "$work_dir/team.txt")
profile_uuid=$(cat "$work_dir/uuid.txt")
profile_dir="$HOME/Library/Developer/Xcode/UserData/Provisioning Profiles"
mkdir -p "$profile_dir"
profile_path="$profile_dir/$profile_uuid.mobileprovision"
cp "$work_dir/profile.mobileprovision" "$profile_path"

keychain_password=$(openssl rand -hex 24)
security create-keychain -p "$keychain_password" "$keychain"
security unlock-keychain -p "$keychain_password" "$keychain"
security set-keychain-settings -lut 1800 "$keychain"
security import "$work_dir/certificate.p12" -k "$keychain" -f pkcs12 \
  -P "$AADHI_IOS_CERTIFICATE_PASSWORD" -T /usr/bin/codesign
security set-key-partition-list -S apple-tool:,apple: -s -k "$keychain_password" "$keychain"
security list-keychains -d user -s "$keychain"
unset AADHI_IOS_CERTIFICATE_BASE64 AADHI_IOS_CERTIFICATE_PASSWORD AADHI_IOS_PROFILE_BASE64

xcodegen generate
xcodebuild archive -project AadhiBrowser.xcodeproj -scheme AadhiBrowser \
  -configuration Release -destination 'generic/platform=iOS' \
  -archivePath "$work_dir/AadhiBrowser.xcarchive" \
  CODE_SIGN_STYLE=Manual DEVELOPMENT_TEAM="$team" \
  CODE_SIGN_IDENTITY='Apple Distribution' PROVISIONING_PROFILE_SPECIFIER="$profile_uuid" \
  MARKETING_VERSION=0.1.0 CURRENT_PROJECT_VERSION="${GITHUB_RUN_NUMBER:-1}"
xcodebuild -exportArchive -archivePath "$work_dir/AadhiBrowser.xcarchive" \
  -exportPath "$work_dir/export" -exportOptionsPlist "$work_dir/export.plist"

ipas=("$work_dir"/export/*.ipa)
[[ ${#ipas[@]} -eq 1 && -f "${ipas[0]}" ]]
unzip -q "${ipas[0]}" -d "$work_dir/verify"
app="$work_dir/verify/Payload/AadhiBrowser.app"
codesign --verify --deep --strict "$app"
test -f "$app/embedded.mobileprovision"
cp "${ipas[0]}" AADHI-Browser.ipa
