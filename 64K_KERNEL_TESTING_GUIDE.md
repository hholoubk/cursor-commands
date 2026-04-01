# 64k Kernel Testing and Migration Workflow Guide

## Overview
This guide documents the complete workflow for testing 64k kernels on Ampere systems, including provisioning, kernel installation, and cross-version migration testing.

## ⚠️ Important: Manual Reboot Policy
**All system reboots are intentionally left as manual steps.** After kernel installation and boot configuration, you should:
1. Review the configuration to ensure correctness
2. Verify the correct kernel is set as default
3. Manually initiate the reboot when you're confident everything is ready
4. This gives you full control over when critical systems are rebooted

## Table of Contents
1. [System Provisioning](#system-provisioning)
2. [64k Kernel Installation](#64k-kernel-installation)
3. [System Preparation for Jenkins](#system-preparation-for-jenkins)
4. [Migration Test Configuration](#migration-test-configuration)
5. [Beaker Job Management](#beaker-job-management)
6. [Troubleshooting](#troubleshooting)

---

## System Provisioning

### Provision with Specific RHEL Version
```bash
cd /home/hholoubk/hholoubk/cursor-commands
python3 provision_host.py <hostname> <distro-name>

# Example:
python3 provision_host.py ampere-one-x-08.khw.eng.bos2.dc.redhat.com RHEL-10.2-20251210.0
```

### Provision with Latest RHEL Version
```bash
python3 provision_host.py <hostname> latest <rhel-version>

# Example:
python3 provision_host.py ampere-one-x-05.khw.eng.bos2.dc.redhat.com latest 9.7
```

### Provision with 64k Kernel (One-Step) ⭐ RECOMMENDED

The `--kernel-64k` flag automatically installs and configures the 64k kernel during provisioning via kickstart.

#### Basic Usage

```bash
python3 provision_host.py <hostname> latest <rhel-version> --kernel-64k

# Example for RHEL 9.6:
python3 provision_host.py ampere-one-x-06.khw.eng.bos2.dc.redhat.com latest 9.6 --kernel-64k

# Example for RHEL 10.2:
python3 provision_host.py ampere-one-x-08.khw.eng.bos2.dc.redhat.com latest 10.2 --kernel-64k

# If requested - watch job progress:
python3 provision_host.py ampere-one-x-08.khw.eng.bos2.dc.redhat.com latest 10.2 --kernel-64k --watch
```

#### Before vs After Comparison

**Before (Multi-Step - 6 commands):**
```bash
# Step 1: Provision host
python3 provision_host.py ampere-one-x-06.khw.eng.bos2.dc.redhat.com latest 9.6
# Wait ~20-30 minutes

# Step 2: Install 64k kernel
python3 run_commands_on_host.py ampere-one-x-06.khw.eng.bos2.dc.redhat.com install_kernel_64k

# Step 3: Get boot info
python3 run_commands_on_host.py ampere-one-x-06.khw.eng.bos2.dc.redhat.com get_reboot_info

# Step 4: Set boot default
python3 run_commands_on_host.py ampere-one-x-06.khw.eng.bos2.dc.redhat.com set_reboot_default \
  GRUB_INDEX=0 EFI_BOOT_ENTRY=0002

# Step 5: Reboot (Manual)
ssh root@ampere-one-x-06.khw.eng.bos2.dc.redhat.com reboot

# Step 6: Verify
python3 run_commands_on_host.py ampere-one-x-06.khw.eng.bos2.dc.redhat.com system_info
```

**After (One-Step):**
```bash
# Single command - that's it!
python3 provision_host.py ampere-one-x-06.khw.eng.bos2.dc.redhat.com latest 9.6 --kernel-64k
# Wait ~20-30 minutes - host boots directly into 64k kernel!
```

#### Implementation Details

The `--kernel-64k` flag triggers a kickstart post-installation script that:
1. Installs `kernel-64k` package from RHEL repos
2. Sets 64k kernel as default boot option using `grubby`
3. Configures crashkernel parameters (`crashkernel=2G-:640M`)
4. Updates Red Hat certificates for proper package management
5. Fixes beaker-tasks repo configuration

The generated Beaker job XML includes:
```xml
<ks_appends>
  <ks_append>
%post
# Beaker task repo could be removed anytime
echo skip_if_unavailable = 1 >> /etc/yum.repos.d/beaker-tasks.repo

# Update certificates
curl -L https://certs.corp.redhat.com/certs/Current-IT-Root-CAs.pem -o /etc/pki/ca-trust/source/anchors/RH-IT-Root-CA.crt
update-ca-trust extract
%end

%post
yum -y install kernel-64k

set -x
k=$(echo /boot/vmlinuz*64k)
grubby --set-default=$k \
       --update-kernel=$k \
       --args="crashkernel=2G-:640M"
%end
  </ks_append>
</ks_appends>
```

#### Advantages

✅ **Simplicity**: One command instead of 6+ steps  
✅ **Consistency**: Same approach used by Jenkins CI jobs  
✅ **Reliability**: No manual intervention required  
✅ **Time-saving**: No post-provision configuration needed  
✅ **Automation-friendly**: Perfect for scripts and CI/CD pipelines  
✅ **Tested**: Based on working Jenkins production configuration

#### When to Use

**Use `--kernel-64k` when:**
- Setting up hosts for 64k kernel migration testing
- Preparing hosts for Jenkins CI jobs that require 64k kernels
- Automating multi-host provisioning with 64k kernels
- Testing 64k kernel compatibility with default RHEL kernels

**Do NOT use when:**
- Testing CKI scratch builds (use manual installation method below instead)
- Need custom kernel configurations beyond the default 64k kernel
- Testing specific kernel versions from custom repos

#### Verification

After provisioning completes, verify the 64k kernel is active:
```bash
ssh root@ampere-one-x-06.khw.eng.bos2.dc.redhat.com uname -r
# Expected: 5.14.0-XXX.el9.aarch64+64k (note the +64k suffix)
```

Or use the system_info command:
```bash
python3 run_commands_on_host.py ampere-one-x-06.khw.eng.bos2.dc.redhat.com system_info
```

#### Troubleshooting --kernel-64k

If the 64k kernel is not set as default after provisioning:

1. **Check Beaker job logs** for errors during `%post` sections:
   - Go to the Beaker job URL
   - Check the recipe logs for installation errors

2. **Verify kernel-64k package availability:**
   ```bash
   ssh root@<hostname> 'dnf info kernel-64k'
   ```
   - RHEL 9.4+ and RHEL 10.0+ include kernel-64k package
   - Earlier versions do not have this package

3. **Check network connectivity** during provisioning:
   - The host needs internet access to download kernel-64k
   - Check proxy settings if behind a firewall

4. **Manual recovery** if needed:
   - Follow the "Installing Default 64k Kernel" section below
   - Use the multi-step manual process

### Check Provisioning Status
```bash
# Check specific job
bkr job-info J:<job_id>

# Watch job progress
bkr job-watch J:<job_id>
```

---

## 64k Kernel Installation

### Installing Default 64k Kernel
Use this for standard RHEL 64k kernel packages:

```bash
cd /home/hholoubk/hholoubk/cursor-commands
python3 run_commands_on_host.py <hostname> install_kernel_64k
```

**What it does:**
- Installs the default `kernel-64k` package from RHEL repos
- Gets boot information (GRUB index and EFI boot entry)
- Returns the indices needed for setting boot default

**Example:**
```bash
python3 run_commands_on_host.py ampere-one-x-05.khw.eng.bos2.dc.redhat.com install_kernel_64k
```

### Installing Custom 64k Kernel from CKI Scratch Build

For testing specific CKI scratch builds:

**Step 1: Install the kernel**
```bash
python3 run_commands_on_host.py <hostname> install_kernel \
  REPO_URL="<cki-repo-url>" \
  KERNEL_NUMBER="<kernel-version>" \
  KERNEL_TYPE="64k"
```

**Example for RHEL 10:**
```bash
python3 run_commands_on_host.py ampere-one-x-08.khw.eng.bos2.dc.redhat.com install_kernel \
  REPO_URL="https://s3.amazonaws.com/arr-cki-prod-trusted-artifacts/trusted-artifacts/2202925808/publish_aarch64/12363060201/artifacts/repo/6.12.0-170.1866_2202925736.el10.aarch64/" \
  KERNEL_NUMBER="6.12.0-170.1866_2202925736.el10" \
  KERNEL_TYPE="64k"
```

**Example for RHEL 9:**
```bash
python3 run_commands_on_host.py ampere-one-x-07.khw.eng.bos2.dc.redhat.com install_kernel \
  REPO_URL="https://s3.amazonaws.com/arr-cki-prod-trusted-artifacts/trusted-artifacts/2205722042/publish_aarch64/12380744683/artifacts/repo/5.14.0-649.7683_2205721981.el9.aarch64/" \
  KERNEL_NUMBER="5.14.0-649.7683_2205721981.el9" \
  KERNEL_TYPE="64k"
```

**Step 2: Get boot information**
```bash
python3 run_commands_on_host.py <hostname> get_reboot_info
```

This returns:
- GRUB_INDEX (usually 0 for the newest kernel)
- EFI_BOOT_ENTRY (usually 0002 or 0003)

**Step 3: Set default boot entry**
```bash
python3 run_commands_on_host.py <hostname> set_reboot_default \
  GRUB_INDEX=<index> \
  EFI_BOOT_ENTRY=<entry>

# Example:
python3 run_commands_on_host.py ampere-one-x-08.khw.eng.bos2.dc.redhat.com set_reboot_default \
  GRUB_INDEX=0 \
  EFI_BOOT_ENTRY=0002
```

**Step 4: Reboot the system (Manual Step)**
⚠️ **You should perform this step manually when ready:**
```bash
ssh root@<hostname> reboot
```

**Step 5: Verify kernel after reboot**
```bash
python3 run_commands_on_host.py <hostname> system_info
```

Look for the kernel version in the output - it should show `+64k` suffix for 64k kernels.

### Important Notes on CKI Repo URLs

CKI scratch build URLs follow this pattern:
```
https://s3.amazonaws.com/arr-cki-prod-trusted-artifacts/trusted-artifacts/<BUILD_ID>/publish_aarch64/<PIPELINE_ID>/artifacts/repo/<KERNEL_VERSION>.<ARCH>/
```

**For RHEL 10 (6.12.0 kernel):**
- Arch suffix: `.el10.aarch64`
- Example: `6.12.0-170.1866_2202925736.el10.aarch64`

**For RHEL 9 (5.14.0 kernel):**
- Arch suffix: `.el9.aarch64`
- Example: `5.14.0-649.7683_2205721981.el9.aarch64`

---

## System Preparation for Jenkins

After kernel installation and reboot, prepare the system for Jenkins jobs:

```bash
python3 run_commands_on_host.py <hostname> prep_for_jenkins
```

**What it does:**
- Installs required packages (wget, git)
- Configures git to skip SSL verification
- Downloads and runs `ci_environment_init.sh` from libvirt-storage
- Prepares the system for Jenkins agent connection

---

## Migration Test Configuration

### Understanding Jenkins Parameters

When triggering migration test jobs, you need to set specific parameters. Here's what each one means:

| Parameter | Description | Example |
|-----------|-------------|---------|
| `EXTRA_PARAMS` | JSON string with VM configuration | `"{\"CI_VM_TYPE\":\"virt-rhel9.6.0\"}"` |
| `TEARDOWN_AGENT` | Keep agent after test | `false` |
| `PROVISION_RESOURCE_VERSION` | Target/destination RHEL version | `9.7` or `10.1` |
| `PROVISION_TARGET` | Source system (where test runs) | `ampere-one-x-08.khw.eng.bos2.dc.redhat.com` |
| `PROVISION_LOCATION` | Same as PROVISION_TARGET | `ampere-one-x-08.khw.eng.bos2.dc.redhat.com` |
| `PROVISION_RESOURCE_HOST` | Destination system (migration target) | `ampere-one-x-05.khw.eng.bos2.dc.redhat.com` |
| `PROVISION_RESERVE_DAYS` | Days to reserve hosts | `4` |

### Important Constraints

#### CI_VM_TYPE Must Use Even RHEL Versions
The `CI_VM_TYPE` parameter only supports even minor versions:
- ✅ `virt-rhel9.6.0` - Correct
- ✅ `virt-rhel10.2` - Correct
- ❌ `virt-rhel9.7.0` - Not available
- ❌ `virt-rhel10.1` - Not available

**Rule:** When testing RHEL 9.7, use `virt-rhel9.6.0` in CI_VM_TYPE
**Rule:** When testing RHEL 10.1, use `virt-rhel10.0` or the closest even version

However, `PROVISION_RESOURCE_VERSION` can and should use the actual version (9.7, 10.1, etc.)

### Migration Test Examples

#### Example 1: RHEL 9.8 (scratch) → RHEL 10.1
```bash
# Source: ampere-one-x-07 (RHEL 9.8 + CKI scratch kernel)
# Target: ampere-one-x-06 (RHEL 10.1 + default 64k kernel)

Job: libvirt-RHEL-9.8-provision-aarch64-acceptance-cross_migration_ampere_one_x
Parameters:
  EXTRA_PARAMS="{\"CI_VM_TYPE\":\"virt-rhel9.8.0\"}"
  TEARDOWN_AGENT=false
  PROVISION_RESOURCE_VERSION=10.1
  PROVISION_TARGET=ampere-one-x-07.khw.eng.bos2.dc.redhat.com
  PROVISION_LOCATION=ampere-one-x-07.khw.eng.bos2.dc.redhat.com
  PROVISION_RESOURCE_HOST=ampere-one-x-06.khw.eng.bos2.dc.redhat.com
  PROVISION_RESERVE_DAYS=4
```

#### Example 2: RHEL 10.2 (scratch) → RHEL 9.7
```bash
# Source: ampere-one-x-08 (RHEL 10.2 + CKI scratch kernel)
# Target: ampere-one-x-05 (RHEL 9.7 + default 64k kernel)

Job: libvirt-RHEL-10.2-provision-aarch64-acceptance-cross_migration_ampere_one_x
Parameters:
  EXTRA_PARAMS="{\"CI_VM_TYPE\":\"virt-rhel9.6.0\"}"
  TEARDOWN_AGENT=false
  PROVISION_RESOURCE_VERSION=9.7
  PROVISION_TARGET=ampere-one-x-08.khw.eng.bos2.dc.redhat.com
  PROVISION_LOCATION=ampere-one-x-08.khw.eng.bos2.dc.redhat.com
  PROVISION_RESOURCE_HOST=ampere-one-x-05.khw.eng.bos2.dc.redhat.com
  PROVISION_RESERVE_DAYS=4
```

### Triggering Jobs with MCP Jenkins Tools

```bash
# Using MCP tool (recommended)
mcp_jenkins-mcp_trigger_job \
  job_name="<job-name>" \
  params='{"PARAM1": "value1", "PARAM2": "value2"}'
```

---

## Beaker Job Management

### Update Job Description (Whiteboard)
After provisioning or kernel installation, update the job whiteboard for better tracking:

```bash
bkr job-modify --whiteboard "New description" J:<job_id>

# Example:
bkr job-modify --whiteboard "RHEL 10.2 + 64k CKI kernel 6.12.0-170.1866_2202925736.el10 on ampere-one-x-08" J:12078354
```

### Check Job Status
```bash
# Quick status
bkr job-info J:<job_id> | grep -i status

# Full details
bkr job-info J:<job_id>

# Watch progress
bkr job-watch J:<job_id>
```

---

## Troubleshooting

### System Verification

Always verify system state before starting tests:
```bash
python3 run_commands_on_host.py <hostname> system_info
```

Check for:
- Correct OS version in `/etc/os-release`
- Correct kernel version with `+64k` suffix
- Kernel packages installed

### Common Issues

#### Issue: Wrong Kernel Installed
**Symptoms:** System shows different kernel than expected, or wrong OS version

**Solution:** Reprovision the system with correct RHEL version
```bash
python3 provision_host.py <hostname> <correct-distro>
```

#### Issue: Kernel Version Mismatch Between OS and CKI Build
**Symptoms:** Installing RHEL 10 kernel on RHEL 9 system (or vice versa)

**Solution:** 
1. Always match kernel version to OS version
2. RHEL 10 uses 6.12.0 kernels (el10)
3. RHEL 9 uses 5.14.0 kernels (el9)
4. If corrupted, reprovision the system

#### Issue: SSH Timeout After Provisioning
**Symptoms:** Cannot connect to host after Beaker job starts

**Solution:** Wait for installation to complete (check `bkr job-info`)
- "Running" status means host is being installed
- Wait for "Completed" status before attempting SSH

#### Issue: EFI Boot Entry Not Found
**Symptoms:** Boot entry 0002 or 0003 not found

**Solution:** 
1. Run `get_reboot_info` to see available entries
2. Use the correct EFI_BOOT_ENTRY number from the output
3. Common entries: 0002, 0003, 0004

### Host Recovery

If a host becomes corrupted or unstable:

1. **Reprovision with clean RHEL version**
   ```bash
   python3 provision_host.py <hostname> <distro>
   ```

2. **Update Beaker job whiteboard** for tracking
   ```bash
   bkr job-modify --whiteboard "Clean install: <distro> on <hostname>" J:<job_id>
   ```

3. **Reinstall kernel** (if needed)
   ```bash
   python3 run_commands_on_host.py <hostname> install_kernel_64k
   # or for custom kernel:
   python3 run_commands_on_host.py <hostname> install_kernel REPO_URL="..." KERNEL_NUMBER="..." KERNEL_TYPE="64k"
   ```

4. **Reboot and verify (Manual Step)**
   ⚠️ **Perform reboot manually when ready:**
   ```bash
   ssh root@<hostname> reboot
   # Wait for reboot, then:
   python3 run_commands_on_host.py <hostname> system_info
   ```

5. **Prepare for Jenkins**
   ```bash
   python3 run_commands_on_host.py <hostname> prep_for_jenkins
   ```

---

## Complete Workflow Example

Here's a complete end-to-end example for setting up and testing RHEL 10.2 with a CKI scratch kernel:

```bash
# 1. Provision the host
cd /home/hholoubk/hholoubk/cursor-commands
python3 provision_host.py ampere-one-x-08.khw.eng.bos2.dc.redhat.com RHEL-10.2-20251210.0

# 2. Wait for provisioning (get job ID from output)
bkr job-watch J:<job_id>

# 3. Install CKI scratch kernel
python3 run_commands_on_host.py ampere-one-x-08.khw.eng.bos2.dc.redhat.com install_kernel \
  REPO_URL="https://s3.amazonaws.com/arr-cki-prod-trusted-artifacts/trusted-artifacts/2202925808/publish_aarch64/12363060201/artifacts/repo/6.12.0-170.1866_2202925736.el10.aarch64/" \
  KERNEL_NUMBER="6.12.0-170.1866_2202925736.el10" \
  KERNEL_TYPE="64k"

# 4. Get boot information
python3 run_commands_on_host.py ampere-one-x-08.khw.eng.bos2.dc.redhat.com get_reboot_info

# 5. Set boot default (use indices from previous step)
python3 run_commands_on_host.py ampere-one-x-08.khw.eng.bos2.dc.redhat.com set_reboot_default \
  GRUB_INDEX=0 \
  EFI_BOOT_ENTRY=0002

# 6. Reboot (Manual Step - perform when ready)
ssh root@ampere-one-x-08.khw.eng.bos2.dc.redhat.com reboot

# 7. Wait for reboot (2-3 minutes), then verify
python3 run_commands_on_host.py ampere-one-x-08.khw.eng.bos2.dc.redhat.com system_info

# 8. Prepare for Jenkins
python3 run_commands_on_host.py ampere-one-x-08.khw.eng.bos2.dc.redhat.com prep_for_jenkins

# 9. Update Beaker job description
bkr job-modify --whiteboard "RHEL 10.2 + 64k CKI kernel 6.12.0-170.1866_2202925736.el10 on ampere-one-x-08" J:<job_id>

# 10. Trigger migration test (using MCP tools)
# (Configure parameters as needed for your test scenario)
```

---

## Quick Reference

### Command Groups Available
- `system_info` - Get system information (OS, kernel, packages)
- `install_kernel` - Install custom kernel from repo
- `install_kernel_64k` - Install default 64k kernel package
- `get_reboot_info` - Get GRUB/EFI boot information
- `set_reboot_default` - Set default boot entry
- `prep_for_jenkins` - Prepare system for Jenkins jobs

### Important Hosts
- `ampere-one-x-05.khw.eng.bos2.dc.redhat.com`
- `ampere-one-x-06.khw.eng.bos2.dc.redhat.com`
- `ampere-one-x-07.khw.eng.bos2.dc.redhat.com`
- `ampere-one-x-08.khw.eng.bos2.dc.redhat.com`

### Useful Beaker Commands
```bash
bkr job-list --mine                    # List my jobs
bkr job-info J:<job_id>                # Get job details
bkr job-watch J:<job_id>               # Watch job progress
bkr job-cancel J:<job_id>              # Cancel job
bkr job-modify --whiteboard "..." J:<job_id>  # Update description
```

---

## Related Documentation
- [README.md](README.md) - Main cursor-commands documentation
- [migration_test_fix.md](migration_test_fix.md) - Migration test configuration
- [commands_groups_config.json](commands_groups_config.json) - Command group definitions

