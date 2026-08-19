#!/bin/bash

# Validate required parameters
if [ -z "${RHEL_VERSION}" ]; then
    echo 'ERROR: RHEL_VERSION is required but not provided (e.g., RHEL-10.3)'
    exit 1
fi

# Set defaults
PAGE_SIZE=${PAGE_SIZE:-4k}
NETDST=${NETDST:-virbr0}
CATEGORY=${CATEGORY:-tier1_test_aarch64}

# Build guestname: RHEL.VERSION..page_PAGESIZE
# Example: RHEL.10.3..page_64k
# Remove RHEL- prefix if present
VERSION_ONLY="${RHEL_VERSION#RHEL-}"
GUESTNAME="RHEL.${VERSION_ONLY}..page_${PAGE_SIZE}"

# customsparams:
# - unset  → default page-size filter used by tier1: 'only qemu_build.host_PAGESIZE'
# - empty  → no base customsparams (unless EXCLUDE adds some)
# - set    → pass through (e.g. tpms= workaround); use \n between lines
# Example: CUSTOMSPARAMS='tpms=\nno netperf'
if [ -z "${CUSTOMSPARAMS+x}" ]; then
    CUSTOMSPARAMS="only qemu_build.host_${PAGE_SIZE}"
fi

# Optional EXCLUDE: comma/space-separated avocado names to skip via "no <name>"
# Example: EXCLUDE=netperf  → appends "no netperf"
# Matches variant names containing that token (netperf_stress_test, under_netperf, ...)
if [ -n "${EXCLUDE}" ]; then
    for item in ${EXCLUDE//,/ }; do
        [ -z "${item}" ] && continue
        if [ -n "${CUSTOMSPARAMS}" ]; then
            CUSTOMSPARAMS="${CUSTOMSPARAMS}\nno ${item}"
        else
            CUSTOMSPARAMS="no ${item}"
        fi
    done
fi

# Build hostname: RHEL-VERSION
# Example: RHEL-10.3
HOSTNAME="${RHEL_VERSION}"

# KAR may live under /var/qemu-kvm/kar (x-07 style) or /home/kar (x-08 style)
if [ -d /var/qemu-kvm/kar ]; then
    KAR_DIR=/var/qemu-kvm/kar
elif [ -d /home/kar ]; then
    KAR_DIR=/home/kar
else
    echo 'ERROR: KAR directory not found at /var/qemu-kvm/kar or /home/kar'
    exit 1
fi
if [ ! -f "${KAR_DIR}/workspace/bin/activate" ]; then
    echo "ERROR: KAR virtualenv not found at ${KAR_DIR}/workspace/bin/activate"
    exit 1
fi
if [ ! -f "${KAR_DIR}/ConfigTest.py" ]; then
    echo "ERROR: ConfigTest.py not found at ${KAR_DIR}/ConfigTest.py"
    exit 1
fi

# Create log file
TEST_LOG="/tmp/config_test_$(date +%Y%m%d_%H%M%S).log"

# Build the command
TEST_CMD="python3 ConfigTest.py --mem=8192 --vcpu=4 --category=${CATEGORY} --hostname=${HOSTNAME} --guestname=${GUESTNAME} --debug --netdst=${NETDST}"
if [ -n "${CUSTOMSPARAMS}" ]; then
    TEST_CMD="${TEST_CMD} --customsparams='${CUSTOMSPARAMS}'"
fi

# Run the command in background with nohup
nohup bash -c "cd ${KAR_DIR} && source ${KAR_DIR}/workspace/bin/activate && ${TEST_CMD}" > "$TEST_LOG" 2>&1 &
TEST_PID=$!

echo "ConfigTest started on host $(hostname) with pid: $TEST_PID with log file: $TEST_LOG"
echo "KAR_DIR: ${KAR_DIR}"
echo "Command: ${TEST_CMD}"
echo "TEST_INFO: {\"hostname\":\"$(hostname)\",\"pid\":\"$TEST_PID\",\"log_file\":\"$TEST_LOG\",\"rhel_version\":\"${RHEL_VERSION}\",\"page_size\":\"${PAGE_SIZE}\",\"category\":\"${CATEGORY}\",\"netdst\":\"${NETDST}\",\"guestname\":\"${GUESTNAME}\",\"customsparams\":\"${CUSTOMSPARAMS}\",\"exclude\":\"${EXCLUDE:-}\",\"kar_dir\":\"${KAR_DIR}\",\"started_at\":\"$(date -Iseconds)\"}"
