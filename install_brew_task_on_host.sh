#!/bin/bash
#
# Run install_brew_task.sh on a remote host via run_commands_on_host.py.
#
# Usage:
#   ./install_brew_task_on_host.sh <hostname> <task-id> [script-options]
#
# Hostname may be short (e.g. ampere-one-x-07) for known lab patterns,
# or a full FQDN. Short names are expanded automatically.
#
# Examples:
#   ./install_brew_task_on_host.sh ampere-one-x-07 71161629
#   ./install_brew_task_on_host.sh ampere-one-x-07 71161629 --filter qemu
#   ./install_brew_task_on_host.sh ampere-one-x-07.khw.eng.bos2.dc.redhat.com 71161629
#

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

usage() {
    cat <<'EOF'
Usage: install_brew_task_on_host.sh <hostname> <task-id> [script-options]

Hostname: short name (ampere-one-x-07) or full FQDN — both work for known hosts.

Script options are passed to install_brew_task.sh, for example:
  --arch aarch64
  --filter qemu
  --download-only
  --no-restart-libvirtd
  --no-include-noarch
EOF
}

expand_hostname() {
    local host="$1"
    if [[ "$host" =~ \. ]]; then
        printf '%s' "$host"
        return
    fi
    case "$host" in
        ampere-one*|ampere-one-x-*)
            printf '%s.khw.eng.bos2.dc.redhat.com' "$host"
            ;;
        ampere-mtsnow-*)
            printf '%s.khw.eng.rdu2.dc.redhat.com' "$host"
            ;;
        nvidia-grace-*)
            printf '%s.khw.eng.rdu2.dc.redhat.com' "$host"
            ;;
        *)
            echo "ERROR: Hostname '$host' has no domain and no known pattern." >&2
            echo "Use the full FQDN, e.g. ampere-one-x-07.khw.eng.bos2.dc.redhat.com" >&2
            return 1
            ;;
    esac
}

if [[ $# -lt 2 ]]; then
    usage
    exit 1
fi

INPUT_HOST="$1"
HOSTNAME="$(expand_hostname "$INPUT_HOST")" || exit 1
TASK_ID="$2"
shift 2

if [[ "$INPUT_HOST" != "$HOSTNAME" ]]; then
    echo "Using host: ${HOSTNAME}"
fi

SCRIPT_ARGS=("$TASK_ID" "$@")
SCRIPT_ARGS_B64="$(printf '%s\0' "${SCRIPT_ARGS[@]}" | base64 -w0)"

exec python3 run_commands_on_host.py "$HOSTNAME" install_brew_task \
    "SCRIPT_ARGS_B64=${SCRIPT_ARGS_B64}"
