#!/bin/bash
#
# Wrapper script for set_reboot_default command
# This script can be added to allow lists for automated execution
#
# Usage:
#   ./set_reboot_default.sh <full_hostname> <GRUB_INDEX> <EFI_BOOT_ENTRY>
#
# Example:
#   ./set_reboot_default.sh ampere-one-x-08.khw.eng.bos2.dc.redhat.com 0 0002
#

set -e

# Get script directory
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

# Check arguments
if [ $# -ne 3 ]; then
    echo "Usage: $0 <full_hostname> <GRUB_INDEX> <EFI_BOOT_ENTRY>"
    echo ""
    echo "Example:"
    echo "  $0 ampere-one-x-08.khw.eng.bos2.dc.redhat.com 0 0002"
    exit 1
fi

HOSTNAME="$1"
GRUB_INDEX="$2"
EFI_BOOT_ENTRY="$3"

# Validate that hostname contains a domain (has a dot)
if [[ ! "$HOSTNAME" =~ \. ]]; then
    echo "ERROR: Hostname must include full domain (e.g., hostname.example.com)"
    exit 1
fi

# Validate GRUB_INDEX is a number
if ! [[ "$GRUB_INDEX" =~ ^[0-9]+$ ]]; then
    echo "ERROR: GRUB_INDEX must be a number"
    exit 1
fi

# Validate EFI_BOOT_ENTRY format (should be 4 hex digits)
if ! [[ "$EFI_BOOT_ENTRY" =~ ^[0-9A-Fa-f]{4}$ ]]; then
    echo "ERROR: EFI_BOOT_ENTRY must be 4 hex digits (e.g., 0002)"
    exit 1
fi

# Run the Python script with set_reboot_default command group and parameters
exec python3 run_commands_on_host.py "$HOSTNAME" set_reboot_default GRUB_INDEX="$GRUB_INDEX" EFI_BOOT_ENTRY="$EFI_BOOT_ENTRY"

