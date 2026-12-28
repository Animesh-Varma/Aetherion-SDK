#!/usr/bin/env bash
set -euo pipefail

WORKSPACE="${GITHUB_WORKSPACE:?GITHUB_WORKSPACE is required}"
APP_DIR="$WORKSPACE/aetherion-app"
RUNNER_TMP="${RUNNER_TEMP:-/tmp}"
SERIAL="${ANDROID_SERIAL:-emulator-5554}"
CREDS_FILE="$RUNNER_TMP/verify_creds.json"
INSTRUMENT_LOG="$RUNNER_TMP/instrumentation.log"
REMOTE_TMP="/data/local/tmp/aetherion_verify_creds.json"
RESULT_FILE="$WORKSPACE/verification-result.json"
PKG="dev.animeshvarma.aetherion"
TEST_PKG="dev.animeshvarma.aetherion.test"
export ANDROID_SERIAL="$SERIAL"

cleanup() {
  adb -s "$SERIAL" shell "run-as $PKG rm -f files/verification_credentials.json files/verification_result.json" >/dev/null 2>&1 || true
  adb -s "$SERIAL" shell rm -f "$REMOTE_TMP" >/dev/null 2>&1 || true
  rm -f "$CREDS_FILE" "$INSTRUMENT_LOG"
}
trap cleanup EXIT

ADB=(adb -s "$SERIAL")
"${ADB[@]}" install -r "$APP_DIR/app/build/outputs/apk/debug/app-debug.apk"
"${ADB[@]}" install -r "$APP_DIR/app/build/outputs/apk/androidTest/debug/app-debug-androidTest.apk"

umask 077
python3 - "$CREDS_FILE" <<'PY'
import json
import os
import pathlib
import sys

pathlib.Path(sys.argv[1]).write_text(
    json.dumps(
        {
            "username": os.environ["AETHERION_TEST_USERNAME"],
            "password": os.environ["AETHERION_TEST_PASSWORD"],
        }
    ),
    encoding="utf-8",
)
PY
chmod 600 "$CREDS_FILE"
"${ADB[@]}" push "$CREDS_FILE" "$REMOTE_TMP" >/dev/null
rm -f "$CREDS_FILE"
"${ADB[@]}" shell chmod 644 "$REMOTE_TMP"
"${ADB[@]}" shell "run-as $PKG mkdir -p files"
"${ADB[@]}" shell "run-as $PKG sh -c 'cat $REMOTE_TMP > files/verification_credentials.json'"
"${ADB[@]}" shell rm -f "$REMOTE_TMP"
"${ADB[@]}" shell "run-as $PKG rm -f files/verification_result.json" >/dev/null 2>&1 || true
rm -f "$RESULT_FILE"

INSTRUMENT_STATUS=0
"${ADB[@]}" shell am instrument -w \
  -e class dev.animeshvarma.aetherion.verification.DailyVerificationTest \
  "$TEST_PKG/androidx.test.runner.AndroidJUnitRunner" > "$INSTRUMENT_LOG" 2>&1 || INSTRUMENT_STATUS=$?
cat "$INSTRUMENT_LOG"
"${ADB[@]}" exec-out run-as "$PKG" cat files/verification_result.json > "$RESULT_FILE" || true
if [ "$INSTRUMENT_STATUS" -ne 0 ] || [ ! -s "$RESULT_FILE" ]; then
  echo "Verification harness failed or produced no result (exit $INSTRUMENT_STATUS)." >&2
  exit 1
fi
