#!/bin/bash
#
# Download and install RPMs from a Brew build via brewweb HTTP links.
#
# Does not need Kerberos on the target host. Resolves the build from an NVR
# (e.g. qemu-kvm-10.1.0-23.el10) or a numeric task ID (via brew taskinfo).
#
# Usage:
#   ./install_brew_build.sh qemu-kvm-10.1.0-23.el10 [options]
#   ./install_brew_build.sh 71161629 --filter qemu
#
# Run on the target host or via install_brew_build_on_host.sh.
#

set -euo pipefail

if [[ -n "${SCRIPT_ARGS_B64:-}" ]]; then
    mapfile -d '' -t _decoded_args < <(printf '%s' "$SCRIPT_ARGS_B64" | base64 -d)
    set -- "${_decoded_args[@]}"
    BUILD_NVR=""
    TASK_ID=""
fi

BREWWEB="${BREWWEB:-https://brewweb.engineering.redhat.com/brew}"
ARCH="${ARCH:-aarch64}"
WORKDIR="${WORKDIR:-}"
RPM_FILTER="${RPM_FILTER:-}"
DOWNLOAD_ONLY=false
RESTART_LIBVIRT=true
INCLUDE_NOARCH=false
INCLUDE_DEBUGINFO=false
BUILD_NVR="${BUILD_NVR:-}"
TASK_ID="${TASK_ID:-}"

usage() {
    cat <<'EOF'
Usage: install_brew_build.sh <build-nvr|task-id> [options]

  build-nvr   e.g. qemu-kvm-10.1.0-23.el10
  task-id     numeric Brew task (resolved to build NVR via brew taskinfo)

Options:
  --arch ARCH             Target arch RPMs (default: aarch64)
  --include-noarch        Also download noarch RPMs
  --include-debuginfo     Also download *-debuginfo / *-debugsource RPMs
  --filter PATTERN        Only RPM filenames matching PATTERN (grep -E)
  --workdir DIR           Download directory (default: /tmp/brew-<nvr>)
  --download-only         Download RPMs but do not install
  --no-restart-libvirtd   Skip libvirt daemon restart after install
  -h, --help              Show this help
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

resolve_build_id() {
    local nvr="$1"
    local build_id
    build_id="$(
        curl -fsSL "${BREWWEB}/search?match=exact&type=build&terms=${nvr}" \
            | grep -oE 'buildinfo\?buildID=[0-9]+' \
            | head -1 \
            | sed 's/.*buildID=//'
    )"
    [[ -n "$build_id" ]] || die "Build not found on brewweb: ${nvr}"
    printf '%s' "$build_id"
}

collect_rpm_urls() {
    local build_id="$1"
    local arch="$2"
    local html
    html="$(curl -fsSL "${BREWWEB}/buildinfo?buildID=${build_id}")"
    printf '%s\n' "$html" \
        | grep -oE "href=\"https?://[^\"]+\\.${arch}\\.rpm\"" \
        | sed 's/^href="//;s/"$//' \
        | sort -u
}

restart_libvirt_services() {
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
}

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
        --include-debuginfo)
            INCLUDE_DEBUGINFO=true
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
            if [[ -z "$BUILD_NVR" && -z "$TASK_ID" ]]; then
                if [[ "$1" =~ ^[0-9]+$ ]]; then
                    TASK_ID="$1"
                else
                    BUILD_NVR="$1"
                fi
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
if [[ -n "${INCLUDE_DEBUGINFO+x}" ]]; then
    parse_bool_env INCLUDE_DEBUGINFO && INCLUDE_DEBUGINFO=true || INCLUDE_DEBUGINFO=false
fi

require_cmd curl
require_cmd dnf
require_cmd grep
require_cmd sed

if [[ -n "$TASK_ID" && -z "$BUILD_NVR" ]]; then
    if ! command -v brew >/dev/null 2>&1; then
        log "Installing brewkoji for taskinfo lookup"
        dnf install -y brewkoji
    fi
    BUILD_NVR="$(
        brew taskinfo "$TASK_ID" 2>/dev/null \
            | sed -n 's/^Build: //p' \
            | awk '{print $1}'
    )"
    [[ -n "$BUILD_NVR" ]] || die "Task ${TASK_ID} has no build (cg_import tasks need --build NVR)"
fi

[[ -n "$BUILD_NVR" ]] || { usage; die "Build NVR or task ID is required"; }

if [[ -z "$WORKDIR" ]]; then
    WORKDIR="/tmp/brew-${BUILD_NVR}"
fi

BUILD_ID="$(resolve_build_id "$BUILD_NVR")"

log "Build NVR: ${BUILD_NVR}"
log "Build ID: ${BUILD_ID}"
log "Architecture: ${ARCH}"
log "Workdir: ${WORKDIR}"
[[ -n "$RPM_FILTER" ]] && log "RPM filter: ${RPM_FILTER}"

mkdir -p "$WORKDIR"
cd "$WORKDIR"
rm -f ./*.rpm 2>/dev/null || true

mapfile -t RPM_URLS < <(collect_rpm_urls "$BUILD_ID" "$ARCH")
if $INCLUDE_NOARCH; then
    while IFS= read -r url; do
        RPM_URLS+=("$url")
    done < <(collect_rpm_urls "$BUILD_ID" "noarch")
fi

if [[ ${#RPM_URLS[@]} -eq 0 ]]; then
    die "No ${ARCH} RPMs found for ${BUILD_NVR} on brewweb"
fi

FILTERED_URLS=()
for url in "${RPM_URLS[@]}"; do
    rpm_name="$(basename "$url")"
    if ! $INCLUDE_DEBUGINFO \
            && [[ "$rpm_name" =~ -debuginfo-|-debugsource- ]]; then
        continue
    fi
    if [[ -n "$RPM_FILTER" ]] && [[ ! "$rpm_name" =~ ${RPM_FILTER} ]]; then
        continue
    fi
    FILTERED_URLS+=("$url")
done

if [[ ${#FILTERED_URLS[@]} -eq 0 ]]; then
    die "No RPMs matched filters for ${BUILD_NVR}"
fi

log "Downloading ${#FILTERED_URLS[@]} RPM(s)"
for url in "${FILTERED_URLS[@]}"; do
    log "  $(basename "$url")"
    curl -fsSLO "$url"
done

if $DOWNLOAD_ONLY; then
    log "Download complete (--download-only). RPMs in ${WORKDIR}"
    exit 0
fi

log "Installing RPMs from ${WORKDIR}"
dnf install -y ./*.rpm

if command -v qemu-kvm >/dev/null 2>&1 || [[ -x /usr/libexec/qemu-kvm ]]; then
    log "Installed qemu-kvm version:"
    /usr/libexec/qemu-kvm --version 2>/dev/null || qemu-kvm --version 2>/dev/null || true
fi
rpm -q qemu-kvm qemu-kvm-core 2>/dev/null || true

if $RESTART_LIBVIRT; then
    restart_libvirt_services
fi

log "Done. Installed ${BUILD_NVR} into ${WORKDIR}"
