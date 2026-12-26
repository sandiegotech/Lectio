#!/bin/bash
# Build the App Store package: app/build/export/Lectio.ipa, signed by the SDIT team.
#
#   tools/appstore_build.sh            build and export
#   tools/appstore_build.sh --upload   build, export and send to App Store Connect
#
# Why it is three steps and not one `xcodebuild archive`: automatic signing asks for a
# development profile at archive time, and a team with no registered device cannot have
# one. So the archive is built unsigned, the entitlements are attached with an ad hoc
# signature, and the export re-signs with the team's distribution certificate and App
# Store profile, which need no device. Once a device is registered on the team, a plain
# signed archive works too, and this script still does.
#
# Version and build number come from app/project.yml (MARKETING_VERSION,
# CURRENT_PROJECT_VERSION). Raise the build number for every upload.
set -euo pipefail

TEAM="926H9QR62L"                      # San Diego Institute of Technology. Lectio only.
BUNDLE="org.sandiegotech.Lectio"
# SDIT's App Store Connect API key ("Lectio uploads", App Manager). Xcode's own sign-in
# signs but cannot upload for this team, and an App Manager key uploads but cannot use
# cloud signing. So Xcode's sign-in signs the package and the key sends it.
# The .p8 is not in the repo. RNWM94QCM4 in the same folder is personal: never use it here.
KEY_ID="YRP7562FQ5"
KEY_ISSUER="9b59b4f7-d91b-428e-b41d-7f334cf79eac"
KEY_FILE="$HOME/.appstoreconnect/private_keys/AuthKey_$KEY_ID.p8"
[ -f "$KEY_FILE" ] || { echo "missing $KEY_FILE"; exit 1; }
HERE="$(cd "$(dirname "$0")/.." && pwd)"
APP="$HERE/app"
ARCHIVE="$APP/build/Lectio.xcarchive"
OUT="$APP/build/export"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

cd "$APP"
grep -q "DEVELOPMENT_TEAM: \"$TEAM\"" project.yml || { echo "project.yml is not on team $TEAM"; exit 1; }
xcodegen generate >/dev/null

echo "→ Archiving"
rm -rf "$ARCHIVE" "$OUT"
xcodebuild -project Lectio.xcodeproj -scheme Lectio -configuration Release \
  -destination 'generic/platform=iOS' -archivePath "$ARCHIVE" \
  CODE_SIGNING_ALLOWED=NO CODE_SIGNING_REQUIRED=NO archive >"$TMP/archive.log" 2>&1 \
  || { grep -E 'error:' "$TMP/archive.log"; exit 1; }

# The entitlements the signed app must carry. Keep in step with app/Lectio.entitlements.
cat >"$TMP/entitlements.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>application-identifier</key><string>$TEAM.$BUNDLE</string>
<key>com.apple.developer.team-identifier</key><string>$TEAM</string>
<key>com.apple.developer.ubiquity-kvstore-identifier</key><string>$TEAM.$BUNDLE</string>
</dict></plist>
EOF
codesign -s - --force --entitlements "$TMP/entitlements.plist" "$ARCHIVE/Products/Applications/Lectio.app"

DEST="export"
cat >"$TMP/export.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>method</key><string>app-store-connect</string>
<key>destination</key><string>$DEST</string>
<key>teamID</key><string>$TEAM</string>
<key>signingStyle</key><string>automatic</string>
<key>manageAppVersionAndBuildNumber</key><false/>
</dict></plist>
EOF

echo "→ Signing for the App Store"
xcodebuild -exportArchive -archivePath "$ARCHIVE" -exportPath "$OUT" \
  -exportOptionsPlist "$TMP/export.plist" -allowProvisioningUpdates >"$TMP/export.log" 2>&1 \
  || { grep -E 'error' "$TMP/export.log"; exit 1; }

unzip -q "$OUT/Lectio.ipa" -d "$TMP/ipa"
SIGNED="$TMP/ipa/Payload/Lectio.app"
codesign --verify --deep --strict "$SIGNED"
# Captured first: under pipefail, `codesign | grep -q` fails when grep exits early.
SIGNATURE="$(codesign -dvv "$SIGNED" 2>&1)"
ENTITLEMENTS="$(codesign -d --entitlements :- "$SIGNED" 2>/dev/null)"
grep -q "TeamIdentifier=$TEAM" <<<"$SIGNATURE" || { echo "signed by the wrong team"; exit 1; }
grep -q "ubiquity-kvstore-identifier" <<<"$ENTITLEMENTS" \
  || { echo "the iCloud entitlement is missing from the signed app"; exit 1; }
echo "Signed: $OUT/Lectio.ipa ($(du -h "$OUT/Lectio.ipa" | cut -f1)), team $TEAM, iCloud entitlement present"

if [ "${1:-}" = "--upload" ]; then
  echo "→ Uploading to App Store Connect"
  xcrun altool --upload-app -f "$OUT/Lectio.ipa" -t ios \
    --apiKey "$KEY_ID" --apiIssuer "$KEY_ISSUER" >"$TMP/upload.log" 2>&1 \
    || { cat "$TMP/upload.log"; exit 1; }
  echo "Done: uploaded to App Store Connect"
fi
