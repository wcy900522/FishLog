#!/usr/bin/env bash
# Run ONE maintenance/test process tree within host cgroup limits.
set -euo pipefail
if (( $# == 0 )); then
    echo "Usage: bash scripts/limited-task.sh COMMAND [ARG ...]" >&2
    exit 2
fi
if [[ ! -f /sys/fs/cgroup/cgroup.controllers || ! -b /dev/vda ]]; then
    echo "Requires this host's cgroup v2 and /dev/vda; refusing unlimited execution." >&2
    exit 1
fi
command_path=$(command -v -- "$1")
shift
# Fixed service name rejects overlapping jobs, including after client disconnects.
# The system manager kills the whole process tree on timeout or memory exhaustion.
# env must be passed explicitly: limited-task.sh env BASE=... node ...
exec systemd-run --unit=fishlog-maintenance --collect --wait --pipe \
    --expand-environment=no \
    --service-type=exec \
    --working-directory="$PWD" \
    --property=CPUQuota=50% \
    --property=MemoryHigh=448M \
    --property=MemoryMax=512M \
    --property=MemorySwapMax=0 \
    --property=OOMPolicy=kill \
    --property=TasksMax=128 \
    --property=IOReadBandwidthMax='/dev/vda 8M' \
    --property=IOWriteBandwidthMax='/dev/vda 2M' \
    --property=Nice=10 \
    --property=IOSchedulingClass=idle \
    --property=RuntimeMaxSec=300 \
    --property=TimeoutStopSec=10 \
    --property=KillMode=control-group \
    -- "$command_path" "$@"
