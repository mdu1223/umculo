#!/bin/bash
# Build Umculo for iPhone (GitHub does it when ios/ changes: .github/workflows/app.yml; or any Mac with Xcode): a simulator build to test, and an unsigned .ipa that AltStore or
# Sideloadly signs with your Apple ID when it installs it. Usage: bash build.sh   (in this folder)
set -euo pipefail
cd "$(dirname "$0")"
"${XCODEGEN:-$(command -v xcodegen || echo "$HOME/apps/xcodegen/bin/xcodegen")}" generate --quiet
rm -rf build && mkdir -p build
xcodebuild -project Umculo.xcodeproj -scheme Umculo -configuration Debug -sdk iphonesimulator -derivedDataPath build/sim \
  -quiet CODE_SIGN_IDENTITY=- CODE_SIGNING_REQUIRED=NO build
xcodebuild -project Umculo.xcodeproj -scheme Umculo -configuration Release -sdk iphoneos -derivedDataPath build/dev \
  -quiet CODE_SIGNING_ALLOWED=NO CODE_SIGNING_REQUIRED=NO CODE_SIGN_IDENTITY="" build
mkdir -p build/ipa/Payload && cp -R build/dev/Build/Products/Release-iphoneos/Umculo.app build/ipa/Payload/
(cd build/ipa && zip -qry ../Umculo.ipa Payload)
ls -la build/Umculo.ipa
