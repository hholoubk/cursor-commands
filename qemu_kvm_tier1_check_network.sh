#!/bin/bash

echo '=== Checking QEMU/KVM Tier1 Network Setup ==='
echo '--- Libvirt Services Status ---'
systemctl status virtqemud.socket --no-pager -l || echo 'virtqemud.socket not found'
systemctl status virtnetworkd.socket --no-pager -l || echo 'virtnetworkd.socket not found'
echo '--- Checking for virbr0 (libvirt default bridge) ---'
if ifconfig | grep -q virbr0; then echo '✓ virbr0 exists'; ifconfig | grep -A 5 virbr0; else echo '✗ virbr0 NOT found'; fi
echo '--- Libvirt Default Network Status ---'
virsh net-list --all 2>/dev/null || echo 'virsh command failed or libvirt not accessible'
virsh net-info default 2>/dev/null || echo 'Default network not found or not accessible'
echo '--- Checking qemu-if scripts ---'
if [ -f /etc/qemu-ifup ]; then echo '✓ /etc/qemu-ifup exists'; echo 'Content:'; cat /etc/qemu-ifup; else echo '✗ /etc/qemu-ifup NOT found'; fi
if [ -f /etc/qemu-ifdown ]; then echo '✓ /etc/qemu-ifdown exists'; echo 'Content:'; cat /etc/qemu-ifdown; else echo '✗ /etc/qemu-ifdown NOT found'; fi
echo '--- Verifying qemu-ifup bridge configuration ---'
if [ -f /etc/qemu-ifup ]; then if grep -q 'switch=virbr0' /etc/qemu-ifup; then echo '✓ qemu-ifup is configured to use virbr0'; elif grep -q 'switch=switch' /etc/qemu-ifup; then echo '⚠ qemu-ifup is configured to use custom "switch" bridge (not virbr0)'; else echo '✗ qemu-ifup bridge configuration not found or unexpected'; fi; fi
echo '--- Checking for custom "switch" bridge ---'
if ifconfig | grep -q '^switch'; then echo '✓ Custom "switch" bridge exists'; ifconfig | grep -A 5 '^switch'; else echo 'ℹ Custom "switch" bridge not found (this is OK if using virbr0)'; fi
echo '--- All Network Interfaces ---'
ifconfig -a | grep -E '^[a-z]' | awk '{print $1}' | sed 's/:$//'
echo '=== Network Setup Check Completed at $(date) ==='
