# How the logs and the move-override CSVs of the note were made (16 bridges, ~25 min in all). Outputs go
# to runs/rival-fight/ (gitignored); the override CSVs were then copied here.
#   bash notes/2026-12-05-rival-fight/run.sh
set -euo pipefail
R=$(cd "$(dirname "$0")/../.." && pwd); H=$R/notes/2026-12-05-rival-fight; O=$R/runs/rival-fight; N=16
mkdir -p "$O"; cd "$R"
env --default-signal=INT scripts/start_server.sh $N > "$O/bridges.log" 2>&1 & bpid=$!
timeout 240 bash -c "until [ \$(ss -ltn | grep -cE ':77(0[0-9]|1[0-5]) ') -ge $N ]; do sleep 3; done"
for t in old:20261204-100000 p01:20261204-192409 p05:20261205-014255; do
  uv run python "$H/log_rival.py" "runs/${t#*:}/model.zip" "$O/${t%%:*}-argmax.npz" --num-envs $N
  uv run python "$H/log_rival.py" "runs/${t#*:}/model.zip" "$O/${t%%:*}-t1.npz" --sample --num-envs $N
done
uv run python "$H/override.py" runs/20261204-100000/model.zip "$O/old-override-all.csv" --num-envs $N
uv run python "$H/override.py" runs/20261204-100000/model.zip "$O/old-override-w8.csv" --waves 8 --num-envs $N
kill -INT "$bpid"; wait "$bpid" || true
