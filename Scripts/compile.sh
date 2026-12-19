#!/usr/bin/env bash
set -euo pipefail
source_dir=${1:?source directory is required}
log_dir=${2:?log directory is required}
mkdir -p "$log_dir"
source_dir=$(cd "$source_dir" && pwd)
log_dir=$(cd "$log_dir" && pwd)
cd "$source_dir"
jobs=${BUILD_JOBS:-$(nproc)}
[[ "$jobs" =~ ^[1-9][0-9]*$ ]] || { echo 'Invalid BUILD_JOBS' >&2; exit 1; }
rm -f -- .build-complete.json
identity=$(<.build-identity.json)
rm -rf -- bin/targets
make download -j"$jobs" 2>&1 | tee "$log_dir/download.log"
# Diagnostic branch only: keep going past failures and list every package that failed.
parallel_time_log="$log_dir/build-time-parallel.tsv"
if ! BUILD_TIME_LOG="$parallel_time_log" make -k -j"$jobs" 2>&1 | tee "$log_dir/build.log"; then
  grep -E "ERROR: package/.* failed to build" "$log_dir/build.log" | sort -u > "$log_dir/failed-packages.txt" || true
  echo "Packages that failed to build:"
  cat "$log_dir/failed-packages.txt"
  exit 1
fi
printf '%s\n' "$identity" > .build-complete.json
