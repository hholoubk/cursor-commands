# QEMU-KVM Upload Results - Knowledge Base

## Overview
Command to upload QEMU-KVM test results to NFS storage using KAR (KVM Automated Runner) tools.

## Command Usage
```bash
cd /home/hholoubk/hholoubk/cursor-commands
python3 run_commands_on_host.py <hostname> qemu_kvm_upload_results TEST_ID=<test_id> [PAGE_SIZE=4k|64k] [JOB_ID=job-XXXXX] [USERNAME=username]
```

## Parameters
- **TEST_ID** (mandatory): Test identifier (e.g., `LIBVIRTARM-629`, `RHEL-129467`, or any custom ID)
- **PAGE_SIZE** (optional): Page size - `4k` or `64k`. If provided, adds to path: `username/TEST_ID/PAGE_SIZE/`
- **JOB_ID** (optional): Jenkins job ID. If provided, adds `-s job-XXXXX` flag to import2nfs.py
- **USERNAME** (optional): Defaults to `hholoubk` from config, can be overridden

## Upload Path Structure
- With PAGE_SIZE: `{USERNAME}/{TEST_ID}/{PAGE_SIZE}/`
- Without PAGE_SIZE: `{USERNAME}/{TEST_ID}/`

Example: `hholoubk/LIBVIRTARM-629/4k/`

## How It Works
1. Script validates TEST_ID is provided
2. Sets USERNAME (defaults to hholoubk)
3. Builds upload directory path based on TEST_ID and optional PAGE_SIZE
4. Creates log file: `/tmp/qemu_kvm_upload_YYYYMMDD_HHMMSS.log`
5. Detects KAR directory: prefers `/var/qemu-kvm/kar`, falls back to `/home/kar`
6. Runs in background: `cd <KAR_DIR> && source <KAR_DIR>/workspace/bin/activate && python3 import2nfs.py -d <path> [options]`
7. Returns PID and log file path

## Checking Upload Status

### 1. Check if process is running (by PID)
```bash
ssh root@<hostname> "ps aux | grep <PID> | grep -v grep"
```

### 2. Check the log file
```bash
ssh root@<hostname> "tail -f /tmp/qemu_kvm_upload_<timestamp>.log"
# Or check size
ssh root@<hostname> "ls -lh /tmp/qemu_kvm_upload_<timestamp>.log"
```

### 3. Check all import2nfs processes
```bash
ssh root@<hostname> "ps aux | grep import2nfs | grep -v grep"
```

### 4. Check recent upload log files
```bash
ssh root@<hostname> "ls -lth /tmp/qemu_kvm_upload_*.log | head -5"
```

## Upload Results Location
The `import2nfs.py` script uploads results to NFS storage. 

### NFS Server
- **Server**: `ntap-rdu2-c03-nfs-02.neta-002.prod.rdu2.dc.redhat.com:/kvmqe_logs`
- **Mount Point**: Temporarily mounted at `/tmp/LOG` during upload
- **Base Path**: `/kvmqe_logs/{USERNAME}/{TEST_ID}/[PAGE_SIZE]/`

### Results Access
After successful upload, results are available via web interface:
- **URL Format**: `http://10.73.156.40/logjump.html?target=rdu&path={USERNAME}/{TEST_ID}/[PAGE_SIZE]`
- **Example**: `http://10.73.156.40/logjump.html?target=rdu&path=hholoubk/LIBVIRTARM-629/4k`

The log file will contain the results URL when upload completes:
```
logs available at: http://10.73.156.40/logjump.html?target=rdu&path=...
```

### Verifying Upload Completion
1. Check if process is still running (if not, it completed)
2. Check log file for "import done!" message
3. Look for "logs available at:" line in log file
4. Use `check_upload_status.py` to check status and get results URL

## Notes
- Log file may be empty initially - Python script may buffer output or only write at completion
- Process runs in background with nohup, so it continues even if SSH session ends
- The script activates KAR virtualenv before running Python script
- Environment variables (TEST_ID, PAGE_SIZE, JOB_ID, USERNAME) are passed from parent shell

## Tracking Uploads

### Automatic Tracking
When an upload starts, the script outputs a line with `UPLOAD_INFO:` containing JSON with all upload details. This can be parsed and stored in the tracking file.

### Manual Tracking
After starting an upload, you can manually add it to tracking:

```bash
# The script outputs: UPLOAD_INFO: {"hostname":"...","pid":"...","log_file":"...",...}
# Copy this JSON and use check_upload_status.py to track it
```

### Checking Upload Status
Use the helper script to check status:

```bash
# Check specific upload by hostname and PID
python3 check_upload_status.py <hostname> <PID>

# Check all uploads for a hostname
python3 check_upload_status.py <hostname>

# List all tracked uploads
python3 check_upload_status.py --list

# Show tracking file location
python3 check_upload_status.py --tracking-file
```

### Tracking File
Upload information is stored in: `qemu_kvm_uploads_tracking.json`

Format:
```json
{
  "uploads": [
    {
      "hostname": "...",
      "pid": "...",
      "log_file": "...",
      "test_id": "...",
      "upload_dir": "...",
      "username": "...",
      "page_size": "...",
      "job_id": "...",
      "started_at": "...",
      "status": "running|completed"
    }
  ],
  "last_updated": "..."
}
```

## Troubleshooting
- **Empty log file**: Normal if script hasn't written output yet. Check process status.
- **Process not found**: Upload may have completed. Check log file for final output.
- **Upload failed**: Check log file for error messages.
- **Can't find upload info**: Check the command output for `UPLOAD_INFO:` line, or use `check_upload_status.py --list`

