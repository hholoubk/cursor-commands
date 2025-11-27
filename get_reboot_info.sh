#!/bin/bash
#
# Wrapper script for get_reboot_info command
# This script can be added to allow lists for automated execution
#
# Usage:
#   ./get_reboot_info.sh <full_hostname>
#
# Example:
#   ./get_reboot_info.sh ampere-one-x-08.khw.eng.bos2.dc.redhat.com
#

set -e

# Get script directory
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

# Check arguments
if [ $# -ne 1 ]; then
    echo "Usage: $0 <full_hostname>"
    echo ""
    echo "Example:"
    echo "  $0 ampere-one-x-08.khw.eng.bos2.dc.redhat.com"
    exit 1
fi

HOSTNAME="$1"

# Validate that hostname contains a domain (has a dot)
if [[ ! "$HOSTNAME" =~ \. ]]; then
    echo "ERROR: Hostname must include full domain (e.g., hostname.example.com)"
    exit 1
fi

# Run the Python script with get_reboot_info command group
exec python3 run_commands_on_host.py "$HOSTNAME" get_reboot_info

