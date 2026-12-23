#!/bin/sh
# Every check that needs no running Home Assistant, in parts at the same time. Takes less than a minute.
# With "all" as well: the real test instances.
cd "$(dirname "$0")/.." || exit 1
out=$(mktemp -d)
python=.local/venv-ha/bin/python
cases=tests/takeover/test_cases.py
some="test_reading and not (safety or targets or triggers or steps)"

part() {
  name=$1
  shift
  "$@" >"$out/$name" 2>&1
  code=$?
  if [ $code = 0 ]; then
    echo "ok      $name: $(grep -E 'passed|clean' "$out/$name" | tail -1)"
  else
    echo "FAILED  $name"
    tail -40 "$out/$name"
    touch "$out/failed"
  fi
}
tests() {
  name=$1
  shift
  part "$name" $python -m pytest -q -W ignore -p no:cacheprovider "$@"
}

layers=$(ls tests/tars/test_*.py | grep -v -e takeover -e test_day)
tests layers $layers &
tests day tests/tars/test_day.py &
tests reading tests/tars/test_takeover_read.py tests/tars/test_takeover_past.py tests/tars/test_takeover_decide.py tests/privacy &
tests switching tests/tars/test_takeover_switch.py &
tests cases-1 $cases -k "$some" &
tests cases-2 $cases -k "not ($some)" &
part types sh -c "cd frontend && npx tsc --noEmit" &
part page sh -c "cd frontend && npx vitest run" &
part privacy python3 tools/privacy/check.py tree &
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
