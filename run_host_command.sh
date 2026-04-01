#!/bin/bash
#
# Wrapper script for run_commands_on_host.py
# This script can be added to allow lists for automated execution
#
# Usage:
#   ./run_host_command.sh <hostname> <command_group> [KEY=VALUE ...]
#
# Examples:
#   ./run_host_command.sh ampere-one-x-07 prep_for_jenkins
#   ./run_host_command.sh ampere-one-x-07 install_kernel KERNEL_NUMBER=6.12.0-157.1754_2157644458 REPO_URL=https://... KERNEL_TYPE=64k
#   ./run_host_command.sh ampere-one-x-07 get_reboot_info
#

set -e

# Get script directory
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

# Check arguments
if [ $# -lt 2 ]; then
    echo "Usage: $0 <hostname> <command_group> [KEY=VALUE ...]"
    echo ""
    echo "Examples:"
    echo "  $0 ampere-one-x-07 prep_for_jenkins"
    echo "  $0 ampere-one-x-07 install_kernel KERNEL_NUMBER=6.12.0-157.1754_2157644458 REPO_URL=https://... KERNEL_TYPE=64k"
    echo "  $0 ampere-one-x-07 get_reboot_info"
    exit 1
fi

HOSTNAME="$1"
COMMAND_GROUP="$2"
shift 2

# Handle hostname patterns if domain is not provided
if [[ ! "$HOSTNAME" =~ \. ]]; then
    # Pattern 1: ampere-one-## or ampere-one-x-##
    if [[ "$HOSTNAME" =~ ^ampere-one(-x)?-[0-9]+$ ]]; then
        HOSTNAME="${HOSTNAME}.khw.eng.bos2.dc.redhat.com"
    # Pattern 2: ampere-mtsnow-altramax-##
    elif [[ "$HOSTNAME" =~ ^ampere-mtsnow-altramax-[0-9]+$ ]]; then
        HOSTNAME="${HOSTNAME}.khw.eng.rdu2.dc.redhat.com"
    else
        echo "ERROR: Hostname '$HOSTNAME' doesn't match known patterns and has no domain."
        echo "Please provide full hostname with domain."
        exit 1
    fi
fi

# Build command arguments
ARGS=("$HOSTNAME" "$COMMAND_GROUP")

# Add any KEY=VALUE parameters
for arg in "$@"; do
    ARGS+=("$arg")
done

# Run the Python script
exec python3 run_commands_on_host.py "${ARGS[@]}"


