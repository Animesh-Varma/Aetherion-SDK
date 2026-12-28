#!/usr/bin/env bash
set -euo pipefail

WORKSPACE="${GITHUB_WORKSPACE:?GITHUB_WORKSPACE is required}"
APP_DIR="$WORKSPACE/aetherion-app"
RUNNER_TMP="${RUNNER_TEMP:-/tmp}"
SERIAL="emulator-5554"
CREDS_FILE="$RUNNER_TMP/verify_creds.json"
INSTRUMENT_LOG="$RUNNER_TMP/instrumentation.log"
EMULATOR_LOG="$RUNNER_TMP/emulator.log"
REMOTE_TMP="/data/local/tmp/aetherion_verify_creds.json"
RESULT_FILE="$WORKSPACE/verification-result.json"
PKG="dev.animeshvarma.aetherion"
TEST_PKG="dev.animeshvarma.aetherion.test"
ANDROID_HOME="${ANDROID_HOME:-${ANDROID_SDK_ROOT:-/usr/local/lib/android/sdk}}"
EMULATOR="$ANDROID_HOME/emulator/emulator"
AVD_NAME="aetherion_verify"
API_LEVEL="33"
SYSTEM_IMAGE="system-images;android-${API_LEVEL};google_apis;x86_64"

export ANDROID_SERIAL="$SERIAL"
export ANDROID_I_WANT_MY_TCG="${ANDROID_I_WANT_MY_TCG:-yes}"
export ANDROID_AVD_HOME="${ANDROID_AVD_HOME:-$HOME/.android/avd}"
ADB=(adb -s "$SERIAL")
EMULATOR_PID=""

cleanup() {
  "${ADB[@]}" shell "run-as $PKG rm -f files/verification_credentials.json files/verification_result.json" >/dev/null 2>&1 || true
  "${ADB[@]}" shell rm -f "$REMOTE_TMP" >/dev/null 2>&1 || true
  "${ADB[@]}" emu kill >/dev/null 2>&1 || true
  if [ -n "$EMULATOR_PID" ]; then
    kill "$EMULATOR_PID" >/dev/null 2>&1 || true
  fi
  rm -f "$CREDS_FILE" "$INSTRUMENT_LOG"
}
trap cleanup EXIT

if [ ! -x "$EMULATOR" ]; then
  echo "Android emulator binary not found at $EMULATOR" >&2
  exit 1
fi
AVDMANAGER="$(find "$ANDROID_HOME/cmdline-tools" -maxdepth 3 -type f -name avdmanager 2>/dev/null | sort -V | tail -n 1)"
if [ -z "$AVDMANAGER" ]; then
  echo "avdmanager not found under $ANDROID_HOME" >&2
  exit 1
fi

mkdir -p "$ANDROID_AVD_HOME"
echo no | "$AVDMANAGER" create avd --force -n "$AVD_NAME" \
  --package "$SYSTEM_IMAGE" --device pixel_5 >/dev/null
if [ ! -f "$ANDROID_AVD_HOME/$AVD_NAME.avd/config.ini" ]; then
  echo "AVD creation did not produce $ANDROID_AVD_HOME/$AVD_NAME.avd/config.ini" >&2
  exit 1
fi
printf 'hw.cpu.ncore=2\n' >> "$ANDROID_AVD_HOME/$AVD_NAME.avd/config.ini"

echo "Starting Android emulator ($SYSTEM_IMAGE) with software TCG..."
"$EMULATOR" -port 5554 -avd "$AVD_NAME" \
  -no-window -gpu swiftshader_indirect -no-snapshot -noaudio -no-boot-anim \
  -accel off > "$EMULATOR_LOG" 2>&1 &
EMULATOR_PID=$!

BOOT_TIMEOUT=1800
BOOT_START=$SECONDS
BOOTED=0
while [ $((SECONDS - BOOT_START)) -lt "$BOOT_TIMEOUT" ]; do
  if ! kill -0 "$EMULATOR_PID" >/dev/null 2>&1; then
    echo "Emulator exited before booting." >&2
    tail -80 "$EMULATOR_LOG" >&2 || true
    exit 1
  fi
  boot=$(adb -s "$SERIAL" shell getprop sys.boot_completed 2>/dev/null | tr -d '\r' || true)
  if [ "$boot" = "1" ]; then
    BOOTED=1
    break
  fi
  sleep 5
done
if [ "$BOOTED" -ne 1 ]; then
  echo "Timed out waiting for the emulator to boot." >&2
  tail -80 "$EMULATOR_LOG" >&2 || true
  exit 1
fi
echo "Emulator booted in $((SECONDS - BOOT_START))s; waiting for system services..."

# Under software TCG the system takes a little longer after sys.boot_completed
# before package/settings services are responsive. Wait for consecutive probes.
STABLE=0
for _ in $(seq 1 120); do
  if adb -s "$SERIAL" shell pm path android >/dev/null 2>&1 \
    && adb -s "$SERIAL" shell settings get global window_animation_scale >/dev/null 2>&1; then
    STABLE=$((STABLE + 1))
  else
    STABLE=0
  fi
  if [ "$STABLE" -ge 2 ]; then
    break
  fi
  sleep 5
done
if [ "$STABLE" -lt 2 ]; then
  echo "Emulator system services did not settle." >&2
  tail -80 "$EMULATOR_LOG" >&2 || true
  exit 1
fi
sleep 10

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
