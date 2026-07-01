#!/bin/bash
#
# Download and install RPMs from a Red Hat Brew (brewhub) buildArch task.
#
# Uses the brew CLI from brewkoji (brew download-task).
# Run on the target host or via install_brew_task_on_host.sh.
#
# Usage:
#   ./install_brew_task.sh <task-id> [options]
#   TASK_ID=71161629 ARCH=aarch64 ./install_brew_task.sh
#
# Examples:
#   ./install_brew_task.sh 71161629
#   ./install_brew_task.sh 71161629 --arch aarch64 --filter qemu
#   ./install_brew_task.sh 71161629 --download-only
#   ./install_brew_task.sh 71161629 --no-restart-libvirtd
#

set -euo pipefail

# When invoked via install_brew_task_on_host.sh, args arrive base64-encoded.
if [[ -n "${SCRIPT_ARGS_B64:-}" ]]; then
    mapfile -d '' -t _decoded_args < <(printf '%s' "$SCRIPT_ARGS_B64" | base64 -d)
    set -- "${_decoded_args[@]}"
    TASK_ID=""
fi

ARCH="${ARCH:-aarch64}"
WORKDIR="${WORKDIR:-}"
RPM_FILTER="${RPM_FILTER:-}"
DOWNLOAD_ONLY=false
RESTART_LIBVIRT=true
INCLUDE_NOARCH=true

usage() {
    cat <<'EOF'
Usage: install_brew_task.sh <task-id> [options]

Options:
  --arch ARCH             Target arch RPMs to download (default: aarch64)
  --no-include-noarch     Skip noarch RPMs from the same task
  --filter PATTERN        Only RPMs whose filename matches PATTERN (grep -E)
  --workdir DIR           Download directory (default: /tmp/brew-<task-id>)
  --download-only         Download RPMs but do not install
  --no-restart-libvirtd   Skip libvirt daemon restart after install
  -h, --help              Show this help

Environment variables (override defaults / used by remote wrapper):
  TASK_ID, ARCH, WORKDIR, RPM_FILTER
  DOWNLOAD_ONLY=true, RESTART_LIBVIRT=false, INCLUDE_NOARCH=false
EOF
}

log() {
    printf '[%s] %s\n' "$(date '+%F %T')" "$*"
}

die() {
    log "ERROR: $*"
    exit 1
}

require_cmd() {
    command -v "$1" >/dev/null 2>&1 || die "Required command not found: $1"
}

parse_bool_env() {
    local name="$1"
    local value="${!name:-}"
    case "${value,,}" in
        1|true|yes) return 0 ;;
        0|false|no) return 1 ;;
        *) return 1 ;;
    esac
}

TASK_ID="${TASK_ID:-}"

while [[ $# -gt 0 ]]; do
    case "$1" in
        -h|--help)
            usage
            exit 0
            ;;
        --arch)
            [[ $# -ge 2 ]] || die "Missing value for --arch"
            ARCH="$2"
            shift 2
            ;;
        --include-noarch)
            INCLUDE_NOARCH=true
            shift
            ;;
        --no-include-noarch)
            INCLUDE_NOARCH=false
            shift
            ;;
        --filter)
            [[ $# -ge 2 ]] || die "Missing value for --filter"
            RPM_FILTER="$2"
            shift 2
            ;;
        --workdir)
            [[ $# -ge 2 ]] || die "Missing value for --workdir"
            WORKDIR="$2"
            shift 2
            ;;
        --download-only)
            DOWNLOAD_ONLY=true
            shift
            ;;
        --no-restart-libvirtd)
            RESTART_LIBVIRT=false
            shift
            ;;
        -*)
            die "Unknown option: $1"
            ;;
        *)
            if [[ -z "$TASK_ID" ]]; then
                TASK_ID="$1"
            else
                die "Unexpected argument: $1"
            fi
            shift
            ;;
    esac
done

parse_bool_env DOWNLOAD_ONLY && DOWNLOAD_ONLY=true
if [[ -n "${RESTART_LIBVIRT+x}" ]]; then
    parse_bool_env RESTART_LIBVIRT && RESTART_LIBVIRT=true || RESTART_LIBVIRT=false
fi
if [[ -n "${INCLUDE_NOARCH+x}" ]]; then
    parse_bool_env INCLUDE_NOARCH && INCLUDE_NOARCH=true || INCLUDE_NOARCH=false
fi

[[ -n "$TASK_ID" ]] || { usage; die "Task ID is required"; }
[[ "$TASK_ID" =~ ^[0-9]+$ ]] || die "Task ID must be numeric: $TASK_ID"

if [[ -z "$WORKDIR" ]]; then
    WORKDIR="/tmp/brew-${TASK_ID}"
fi

require_cmd dnf

log "Brew task ID: ${TASK_ID}"
log "Architecture: ${ARCH}"
log "Workdir: ${WORKDIR}"
log "Include noarch: ${INCLUDE_NOARCH}"
[[ -n "$RPM_FILTER" ]] && log "RPM filter: ${RPM_FILTER}"

if ! command -v brew >/dev/null 2>&1; then
    log "Installing brewkoji (provides brew command)"
    dnf install -y brewkoji
fi
require_cmd brew

mkdir -p "$WORKDIR"
cd "$WORKDIR"
rm -f ./*.rpm 2>/dev/null || true

log "Downloading ${ARCH} RPMs"
brew download-task --arch="${ARCH}" "${TASK_ID}"

if $INCLUDE_NOARCH; then
    log "Downloading noarch RPMs"
    brew download-task --arch=noarch "${TASK_ID}" || true
fi

mapfile -t RPM_FILES < <(find "$WORKDIR" -maxdepth 1 -name '*.rpm' -printf '%f\n' | sort)
if [[ ${#RPM_FILES[@]} -eq 0 ]]; then
    die "No RPMs downloaded for task ${TASK_ID} (arch=${ARCH}). Check task ID and arch."
fi

if [[ -n "$RPM_FILTER" ]]; then
    FILTERED=()
    for rpm in "${RPM_FILES[@]}"; do
        if [[ "$rpm" =~ ${RPM_FILTER} ]]; then
            FILTERED+=("$rpm")
        fi
    done
    RPM_FILES=("${FILTERED[@]}")
fi

if [[ ${#RPM_FILES[@]} -eq 0 ]]; then
    die "No RPMs matched filter '${RPM_FILTER}' for task ${TASK_ID}"
fi

log "RPMs to install (${#RPM_FILES[@]}):"
for rpm in "${RPM_FILES[@]}"; do
    log "  ${rpm}"
done

if $DOWNLOAD_ONLY; then
    log "Download complete (--download-only). RPMs in ${WORKDIR}"
    exit 0
fi

log "Installing RPMs from ${WORKDIR}"
dnf install -y "${RPM_FILES[@]/#/${WORKDIR}/}"

if command -v qemu-kvm >/dev/null 2>&1 || [[ -x /usr/libexec/qemu-kvm ]]; then
    log "Installed qemu-kvm version:"
    /usr/libexec/qemu-kvm --version 2>/dev/null || qemu-kvm --version 2>/dev/null || true
fi

if $RESTART_LIBVIRT; then
    if systemctl list-unit-files virtqemud.service &>/dev/null \
            && systemctl is-enabled virtqemud.service &>/dev/null; then
        log "Restarting modular libvirt daemons"
        systemctl restart virtqemud virtnetworkd virtstoraged \
            virtnodedevd virtsecretd virtinterfaced virtproxyd 2>/dev/null \
            || systemctl restart virtqemud
    elif systemctl is-active --quiet libvirtd 2>/dev/null \
            || systemctl list-unit-files libvirtd.service &>/dev/null; then
        log "Restarting libvirtd"
        systemctl restart libvirtd
    else
        log "No libvirt service found to restart (skipped)"
    fi
fi

log "Done. Installed from Brew task ${TASK_ID} into ${WORKDIR}"
