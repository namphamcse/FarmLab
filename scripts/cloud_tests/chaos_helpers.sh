#!/usr/bin/env bash
# Chaos helpers for 2-VM network fault injection using Linux `tc netem`.
# Run ONLY on the VM interface connected to the private VPC/overlay network (e.g. eth1 or tailscale0).
#
# Usage:
#   ./scripts/cloud_tests/chaos_helpers.sh delay <iface> [ms=150] [jitter=40]
#   ./scripts/cloud_tests/chaos_helpers.sh loss  <iface> [percent=10]
#   ./scripts/cloud_tests/chaos_helpers.sh clear <iface>

set -euo pipefail

ACTION="${1:-}"
IFACE="${2:-}"

if [[ -z "$ACTION" || -z "$IFACE" ]]; then
  echo "Usage: $0 {delay|loss|clear} <interface> [param1] [param2]" >&2
  exit 1
fi

case "$ACTION" in
  delay)
    MS="${3:-150}"
    JITTER="${4:-40}"
    sudo tc qdisc replace dev "$IFACE" root netem delay "${MS}ms" "${JITTER}ms" distribution normal
    echo "[OK] Applied netem delay ${MS}ms +- ${JITTER}ms on $IFACE"
    ;;
  loss)
    PCT="${3:-10}"
    sudo tc qdisc replace dev "$IFACE" root netem loss "${PCT}%"
    echo "[OK] Applied netem packet loss ${PCT}% on $IFACE"
    ;;
  clear)
    sudo tc qdisc del dev "$IFACE" root 2>/dev/null || true
    echo "[OK] Cleared tc qdisc on $IFACE"
    ;;
  *)
    echo "Unknown action: $ACTION (expected delay|loss|clear)" >&2
    exit 1
    ;;
esac
