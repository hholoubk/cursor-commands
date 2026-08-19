#!/bin/bash

if [ -z "${TEST_ID}" ]; then
    echo 'ERROR: TEST_ID is required but not provided'
    exit 1
fi

USERNAME=${USERNAME:-hholoubk}

if [ -n "${PAGE_SIZE}" ]; then
    UPLOAD_DIR="${USERNAME}/${TEST_ID}/${PAGE_SIZE}/"
else
    UPLOAD_DIR="${USERNAME}/${TEST_ID}/"
fi

UPLOAD_LOG="/tmp/qemu_kvm_upload_$(date +%Y%m%d_%H%M%S).log"

if [ -n "${JOB_ID}" ]; then
    OPTIONS=" -s ${JOB_ID}"
else
    OPTIONS=""
fi

# Prefer the new location; fall back to the legacy path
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

if [ ! -f "${KAR_DIR}/import2nfs.py" ]; then
    echo "ERROR: import2nfs.py not found at ${KAR_DIR}/import2nfs.py"
    exit 1
fi

echo "Using KAR directory: ${KAR_DIR}"

nohup bash -c "cd ${KAR_DIR} && source ${KAR_DIR}/workspace/bin/activate && python3 import2nfs.py -d $UPLOAD_DIR$OPTIONS" > "$UPLOAD_LOG" 2>&1 &
UPLOAD_PID=$!

echo "Qemu-kvm results upload started on host $(hostname) with pid: $UPLOAD_PID with log file: $UPLOAD_LOG"
echo "UPLOAD_INFO: {\"hostname\":\"$(hostname)\",\"pid\":\"$UPLOAD_PID\",\"log_file\":\"$UPLOAD_LOG\",\"test_id\":\"${TEST_ID}\",\"upload_dir\":\"$UPLOAD_DIR\",\"username\":\"$USERNAME\",\"page_size\":\"${PAGE_SIZE:-}\",\"job_id\":\"${JOB_ID:-}\",\"kar_dir\":\"$KAR_DIR\",\"started_at\":\"$(date -Iseconds)\"}"
