#!/bin/bash

# Create log file
SETUP_LOG="/tmp/kar_setup_$(date +%Y%m%d_%H%M%S).log"

echo "Setting up KAR (KVM Automated Runner) environment for qemu-kvm tier1 testing"
echo "Log file: $SETUP_LOG"
echo ""

# Run setup in background with nohup
nohup bash -c "
echo '=== KAR Setup Started at $(date) ==='
echo 'Downloading Red Hat IT Root CA certificate...'
curl -L https://certs.corp.redhat.com/certs/Current-IT-Root-CAs.pem -o /etc/pki/ca-trust/source/anchors/RH-IT-Root-CA.crt
echo 'Updating CA trust...'
update-ca-trust extract
echo 'Cloning KAR repository and bootstrapping...'
cd /home && git clone https://gitlab.cee.redhat.com/kvm-qe/kar.git && cd kar && ./Bootstrap.sh --develop --verbose --venv
echo 'Upgrading pip in KAR virtualenv (if available)...'
[ -f /home/kar/workspace/bin/python3 ] && /home/kar/workspace/bin/python3 -m pip install --upgrade pip || echo 'Note: pip upgrade skipped (workspace not ready or already up-to-date)'
echo '=== KAR setup completed at $(date) ==='
" > "$SETUP_LOG" 2>&1 &
SETUP_PID=$!

echo "KAR setup started on host $(hostname) with pid: $SETUP_PID with log file: $SETUP_LOG"
echo "SETUP_INFO: {\"hostname\":\"$(hostname)\",\"pid\":\"$SETUP_PID\",\"log_file\":\"$SETUP_LOG\",\"started_at\":\"$(date -Iseconds)\"}"


