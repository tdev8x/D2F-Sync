#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
project="rbv2-test-$(date +%s)-$$"
base=(docker compose -p "$project" -f compose.yaml -f tests/compose.test.yaml)
dr=(docker compose -p "$project-dr" -f compose.yaml -f tests/compose.test.yaml -f tests/compose.recovery.yaml)
ctl=(docker compose -p "$project-ctl" -f tests/compose.control.yaml)
volume=''
cleanup(){
  if [[ "$volume" =~ ^[a-f0-9]{64}$ ]] && [[ "$(docker volume inspect --format '{{ index .Labels "backup.v2.restored" }}' "$volume")" =~ ^[a-f0-9]{32}$ ]]; then
    docker volume rm "$volume"
  fi
  "${ctl[@]}" down -v
  "${dr[@]}" down -v
  "${base[@]}" down -v
}
trap cleanup EXIT
docker build -t local/rclone-backup:2-dev .
docker run --rm --network none --tmpfs /data --tmpfs /vault --tmpfs /keys \
  -v "$PWD/tests:/tests:ro" local/rclone-backup:2-dev python3 /tests/unit.py
docker run --rm --network none --tmpfs /data --tmpfs /vault --tmpfs /keys \
  -v "$PWD/tests:/tests:ro" local/rclone-backup:2-dev python3 /tests/filesystem.py
docker run --rm --network none --tmpfs /data --tmpfs /vault --tmpfs /keys --tmpfs /rpc \
  -v "$PWD/tests:/tests:ro" local/rclone-backup:2-dev python3 /tests/restart.py
"${base[@]}" up -d web worker catalog
"${base[@]}" run --rm --no-deps test
"${dr[@]}" up -d web worker catalog web2 worker2 pg maria redis
"${dr[@]}" run --rm --no-deps test
"${ctl[@]}" up -d controller disposable
cid=$("${ctl[@]}" ps -q disposable)
cid=$(docker inspect --format '{{.Id}}' "$cid")
"${ctl[@]}" run --rm --no-deps test python3 -c "import control;control.req('pause',{'id':'fixture','ids':['$cid']})"
[[ "$(docker inspect --format '{{.State.Running}}' "$cid")" == false ]]
"${ctl[@]}" run --rm --no-deps test python3 -c "import control;control.req('release',{'id':'fixture'})"
[[ "$(docker inspect --format '{{.State.Running}}' "$cid")" == true ]]
volume=$("${ctl[@]}" run --rm --no-deps -T test python3 /tests/volume_fixture.py)
[[ "$volume" =~ ^[a-f0-9]{64}$ ]]
docker run --rm --network none -v "$volume:/check:ro" local/rclone-backup:2-dev \
  python3 -c "from pathlib import Path; assert Path('/check/evidence').read_text() == 'volume-restore-ok'"
echo 'PASS Docker stop/start and isolated volume recovery'
