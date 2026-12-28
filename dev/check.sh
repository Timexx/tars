#!/bin/sh
# Every check that needs no running Home Assistant, in parts at the same time. Takes about two minutes.
# With "all" as well: the real test instances. With "homes" only those, one after the other.
cd "$(dirname "$0")/.." || exit 1
out=$(mktemp -d)
python=.local/venv-ha/bin/python
cases=tests/takeover/test_cases.py
# a fresh computer: Home Assistant and the packages of the interface
if [ ! -x $python ]; then
  python3 -c 'import sys; sys.path.insert(0, "dev"); import run; run.ensure_venv()' || exit 1
fi
[ -d frontend/node_modules ] || (cd frontend && npm ci) || exit 1
if [ "$1" = homes ]; then
  exec $python -m pytest tests/dev -q -W ignore -p no:cacheprovider
fi
some="test_reading and not (safety or targets or triggers or steps)"
more="test_reading and (safety or targets or triggers or steps)"

# With few cores more parts at once only make every one of them slower, until they run into their limits.
at_once=$(($(getconf _NPROCESSORS_ONLN) * 3 / 2))
# A place is a file that only one can make. With `mkdir` two could get the same one at the same moment on some computers.
turn() {
  while :; do
    for slot in $(seq $at_once); do
      (set -C && : >"$out/slot-$slot") 2>/dev/null && return
    done
    sleep 0.3
  done
}
part() {
  name=$1
  shift
  turn
  "$@" >"$out/$name" 2>&1
  code=$?
  rm "$out/slot-$slot"
  if [ $code = 0 ]; then
    echo "ok      $name: $(grep -E 'passed|clean' "$out/$name" | tail -1)"
  else
    echo "FAILED  $name"
    # when Python itself crashes, it says at the very beginning which test that was
    grep -A 300 "^Fatal Python error" "$out/$name" | grep -E "^Fatal|hread 0x|/(tests|custom_components|recorder)/" | head -40
    tail -40 "$out/$name"
    touch "$out/failed"
  fi
}
tests() {
  name=$1
  shift
  part "$name" $python -m pytest -q -W ignore -p no:cacheprovider "$@"
}

# every file belongs to exactly one part, and a new one to `layers` until it gets a better place
apart="takeover test_day test_messages test_feature test_evening_plan test_hue test_guests test_cameras_eye test_cameras_views"
layers=$(ls tests/tars/test_*.py | grep -v $(printf ' -e %s' $apart))
tests layers $layers &
tests messages tests/tars/test_messages.py &
tests hue tests/tars/test_hue.py &
tests guests tests/tars/test_guests_*.py &
quiet=$(ls tests/tars/test_feature_*.py tests/tars/test_evening_plan.py | grep -v -e wake -e climate -e guard -e simulation -e timer -e camera)
tests features-1 $quiet &
tests features-2 tests/tars/test_feature_wake.py tests/tars/test_feature_climate.py tests/tars/test_feature_timer.py &
tests features-3 tests/tars/test_feature_guard.py tests/tars/test_feature_simulation.py &
films="recorder or crash or sound or grows or deleted"
tests cameras-1 tests/tars/test_feature_camera_film.py -k "$films" &
tests cameras-2 tests/tars/test_feature_camera_film.py -k "not ($films)" &
tests cameras-3 $(ls tests/tars/test_feature_camera*.py | grep -v film) &
tests cameras-4 tests/tars/test_cameras_views.py &
# a real stream takes as long as it takes, so these mostly wait
slow="begins_with or not_there_yet"
more_slow="somebody_else or two_recordings or longer"
tests stream-1 tests/tars/test_cameras_eye.py -k "$slow" &
tests stream-2 tests/tars/test_cameras_eye.py -k "$more_slow" &
tests stream-3 tests/tars/test_cameras_eye.py -k "not ($slow or $more_slow)" &
tests day tests/tars/test_day.py tests/release &
tests reading tests/tars/test_takeover_read.py tests/tars/test_takeover_past.py tests/tars/test_takeover_decide.py tests/privacy &
tests switching tests/tars/test_takeover_switch.py &
tests cases-1 $cases -k "$some" &
tests cases-2 $cases -k "$more" &
tests cases-3 $cases -k "not test_reading" &
part types sh -c "cd frontend && npx tsc --noEmit" &
part page sh -c "cd frontend && npx vitest run --testTimeout=120000" &
# the private blocklist is only on the computer of the maker
part privacy python3 tools/privacy/check.py tree ${CI:+--public-only} &
wait
if [ "$1" = all ]; then
  for file in tests/dev/test_*.py; do
    tests "$(basename "$file" .py)" "$file" &
  done
  wait
fi
if [ -e "$out/failed" ]; then
  echo "details in $out"
  exit 1
fi
rm -r "$out"
