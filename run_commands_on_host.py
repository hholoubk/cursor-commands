#!/usr/bin/env python3
"""
Simple Command Runner for a Single Host
Takes a config file (JSON) and hostname, runs commands from config on that host.
Supports command groups for different purposes (e.g., prep_for_jenkins, maintenance).

Usage:
    python3 run_commands_on_host.py <config_file.json> <hostname> [group_name]
    
Examples:
    # Run default commands (backward compatible)
    python3 run_commands_on_host.py commands_config.json myhost.example.com
    
    # Run specific command group
    python3 run_commands_on_host.py commands_config.json myhost.example.com prep_for_jenkins
    
    # List available groups
    python3 run_commands_on_host.py commands_config.json myhost.example.com --list
"""

import sys
import json
import subprocess
import logging
import os
import base64
from datetime import datetime

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('host_commands.log', mode='a'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)


def load_config(config_file):
    """Load configuration from JSON file."""
    try:
        with open(config_file, 'r') as f:
            config = json.load(f)
        logger.info(f"Loaded configuration from {config_file}")
        return config
    except FileNotFoundError:
        logger.error(f"Config file not found: {config_file}")
        return None
    except json.JSONDecodeError as e:
        logger.error(f"Invalid JSON in config file: {e}")
        return None
    except Exception as e:
        logger.error(f"Error loading config file: {e}")
        return None


def process_script_file_reference(command, script_dir=None):
    """
    Process command that references a script file.
    Syntax: @script:filename.sh or @script:path/to/script.sh
    
    Returns a list of commands that will copy and execute the script.
    """
    if not command.startswith('@script:'):
        return [command]  # Not a script reference, return as-is
    
    # Extract script path
    script_path = command[8:].strip()  # Remove '@script:' prefix
    
    # If script_dir is provided and path is relative, make it absolute
    if script_dir and not os.path.isabs(script_path):
        script_path = os.path.join(script_dir, script_path)
    
    # Resolve to absolute path
    script_path = os.path.abspath(script_path)
    
    if not os.path.exists(script_path):
        logger.error(f"Script file not found: {script_path}")
        return [f"echo 'ERROR: Script file not found: {script_path}'"]
    
    # Read script content
    try:
        with open(script_path, 'r') as f:
            script_content = f.read()
        
        # Base64 encode the script
        script_b64 = base64.b64encode(script_content.encode()).decode()
        
        # Generate remote script path
        script_name = os.path.basename(script_path)
        remote_script_path = f"/tmp/{script_name}"
        
        # Return commands to decode, write, and execute the script
        # Environment variables should be inherited from parent shell since they're exported
        return [
            f"echo 'Copying and executing script: {script_name}'",
            f"echo '{script_b64}' | base64 -d > {remote_script_path}",
            f"chmod +x {remote_script_path}",
            f"bash {remote_script_path}",
            f"rm -f {remote_script_path} 2>/dev/null || true"
        ]
    except Exception as e:
        logger.error(f"Error reading script file {script_path}: {e}")
        return [f"echo 'ERROR: Failed to read script file: {e}'"]


def expand_commands_with_scripts(commands, script_dir=None):
    """
    Expand commands that reference script files.
    Returns a new list of commands with script references expanded.
    """
    expanded_commands = []
    for cmd in commands:
        if cmd.startswith('@script:'):
            expanded_commands.extend(process_script_file_reference(cmd, script_dir))
        else:
            expanded_commands.append(cmd)
    return expanded_commands


def get_command_groups(config, config_file_path=None):
    """Get available command groups from config."""
    groups = {}
    
    # Determine script directory (directory of config file)
    script_dir = None
    if config_file_path:
        script_dir = os.path.dirname(os.path.abspath(config_file_path))
    
    # Check for command groups
    if 'command_groups' in config and isinstance(config['command_groups'], dict):
        for group_name, commands in config['command_groups'].items():
            # Expand any script file references
            groups[group_name] = expand_commands_with_scripts(commands, script_dir)
    
    # Check for legacy 'commands' (backward compatibility)
    if 'commands' in config:
        groups['default'] = expand_commands_with_scripts(config['commands'], script_dir)
    
    return groups


def list_command_groups(config_file):
    """List available command groups in config file."""
    config = load_config(config_file)
    if not config:
        return
    
    groups = get_command_groups(config, config_file)
    
    print(f"\nAvailable command groups in {config_file}:")
    print("=" * 60)
    for group_name, commands in groups.items():
        print(f"\n  {group_name}:")
        print(f"    Commands ({len(commands)}):")
        for i, cmd in enumerate(commands, 1):
            # Truncate long commands
            cmd_display = cmd if len(cmd) <= 70 else cmd[:67] + "..."
            print(f"      {i}. {cmd_display}")
    print("=" * 60)
    print(f"\nTotal groups: {len(groups)}")


def download_remote_log(hostname, remote_log_path, local_log_path, ssh_user='root', ssh_options=None):
    """Download log file from remote host using scp."""
    if ssh_options is None:
        ssh_options = [
            "-o", "StrictHostKeyChecking=no",
            "-o", "ConnectTimeout=30",
            "-o", "BatchMode=yes",
            "-o", "PasswordAuthentication=no"
        ]
    
    try:
        # Create scp command
        scp_cmd = ['scp'] + ssh_options + [f"{ssh_user}@{hostname}:{remote_log_path}", local_log_path]
        
        logger.info(f"Downloading log file from {hostname}:{remote_log_path}")
        result = subprocess.run(scp_cmd, capture_output=True, text=True, timeout=30)
        
        if result.returncode == 0:
            logger.info(f"Successfully downloaded log to {local_log_path}")
            return True
        else:
            logger.warning(f"Failed to download log file: {result.stderr}")
            return False
    except Exception as e:
        logger.warning(f"Error downloading log file: {e}")
        return False


def run_commands_on_host(config_file, hostname, group_name=None, extra_params=None):
    """
    Run commands from config file on specified host.
    Creates a log file on remote host, downloads it back, and includes summary.
    
    Args:
        config_file (str): Path to JSON config file
        hostname (str): Hostname or FQDN to connect to
        group_name (str): Optional command group name to run
        extra_params (dict): Optional dictionary of environment variables to pass to commands
    """
    # Load configuration
    config = load_config(config_file)
    if not config:
        return False
    
    # Get command groups (pass config file path for script resolution)
    config_file_abs = os.path.abspath(config_file)
    groups = get_command_groups(config, config_file_abs)
    
    # Determine which commands to run
    if group_name:
        if group_name not in groups:
            logger.error(f"Command group '{group_name}' not found in config")
            print(f"\nERROR: Command group '{group_name}' not found!")
            print("\nAvailable groups:")
            for name in groups.keys():
                print(f"  - {name}")
            return False
        commands = groups[group_name]
        logger.info(f"Using command group: {group_name}")
    elif 'commands' in config:
        # Backward compatibility: use 'commands' if no group specified
        commands = config['commands']
        logger.info("Using default commands (legacy format)")
    elif groups:
        # If only groups exist, use the first one
        group_name = list(groups.keys())[0]
        commands = groups[group_name]
        logger.info(f"No group specified, using first available: {group_name}")
    else:
        logger.error("No commands found in config file")
        print("ERROR: No commands found in config file")
        return False
    
    # Extract SSH settings from config
    ssh_user = config.get('ssh_user', 'root')
    ssh_options = config.get('ssh_options', [
        "-o", "StrictHostKeyChecking=no",
        "-o", "ConnectTimeout=30",
        "-o", "BatchMode=yes",
        "-o", "PasswordAuthentication=no"
    ])
    timeout = config.get('timeout', 300)
    
    # Check for per-group timeout override
    group_timeouts = config.get('group_timeouts', {})
    if group_name and group_name in group_timeouts:
        timeout = group_timeouts[group_name]
        logger.info(f"Using group-specific timeout: {timeout}s for group '{group_name}'")
    
    if not commands:
        logger.error("No commands found in selected group")
        return False
    
    logger.info(f"Running {len(commands)} commands on {hostname}")
    logger.info(f"Commands: {commands}")
    
    # Generate timestamp-based log filename
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    safe_hostname = hostname.replace('.', '_').replace(':', '_')
    group_suffix = f"_{group_name}" if group_name else ""
    remote_log_filename = f"/tmp/host_prep_{safe_hostname}{group_suffix}_{timestamp}.log"
    
    # Create local logs directory
    local_logs_dir = "host_logs"
    os.makedirs(local_logs_dir, exist_ok=True)
    local_log_path = os.path.join(local_logs_dir, os.path.basename(remote_log_filename))
    
    # Create SSH command
    ssh_cmd = ['ssh'] + ssh_options + [f"{ssh_user}@{hostname}"]
    
    # Create command string that writes to log file and captures output
    # We'll use a bash script that runs commands and writes summary
    log_dir = os.path.dirname(remote_log_filename)
    
    # Create a bash script that runs commands and logs everything
    group_display = group_name if group_name else 'default'
    
    # Build environment variable exports if extra_params provided
    # Also check for default_username in config and set USERNAME if not provided
    env_exports = ""
    env_display = ""
    
    # Initialize extra_params if None
    if extra_params is None:
        extra_params = {}
    
    # Set default username from config if USERNAME not explicitly provided
    default_username = config.get('default_username')
    if default_username and 'USERNAME' not in extra_params:
        extra_params['USERNAME'] = default_username
        logger.info(f"Using default username from config: {default_username}")
    
    if extra_params:
        for key, value in extra_params.items():
            env_exports += f'export {key}="{value}"\n'
            env_display += f'    echo "  {key}={value}"\n'
    
    bash_script = f'''
set +e  # Don't exit on error, we want to continue and log everything
mkdir -p {log_dir}
exec > >(tee -a {remote_log_filename}) 2>&1

{env_exports}
echo "=========================================="
echo "Host Preparation Log"
echo "=========================================="
echo "Hostname: {hostname}"
echo "Group: {group_display}"
echo "Timestamp: $(date '+%Y-%m-%d %H:%M:%S')"
echo "Commands to execute: {len(commands)}"
{env_display if env_display else ''}
echo "=========================================="
echo ""

# Track overall success
OVERALL_SUCCESS=0
FAILED_COMMANDS=0

# Run commands
'''
    
    # Add each command to the script
    for i, cmd in enumerate(commands, 1):
        bash_script += f'''
echo ""
echo ">>> Command {i}/{len(commands)}: {cmd}"
echo "----------------------------------------"
{cmd}
CMD_EXIT_CODE=$?
echo "Exit code: $CMD_EXIT_CODE"
if [ $CMD_EXIT_CODE -ne 0 ]; then
    echo "WARNING: Command failed with exit code $CMD_EXIT_CODE"
    OVERALL_SUCCESS=1
    FAILED_COMMANDS=$((FAILED_COMMANDS + 1))
fi
'''
    
    # Add summary section
    bash_script += f'''
echo ""
echo "=========================================="
echo "Summary"
echo "=========================================="
echo "Hostname: {hostname}"
echo "Group: {group_display}"
echo "Completion time: $(date '+%Y-%m-%d %H:%M:%S')"
echo "Total commands executed: {len(commands)}"
echo "Failed commands: $FAILED_COMMANDS"
echo "Log file: {remote_log_filename}"
LOG_SIZE=$(stat -f%z {remote_log_filename} 2>/dev/null || stat -c%s {remote_log_filename} 2>/dev/null || echo "unknown")
echo "Log file size: $LOG_SIZE bytes"
if [ $OVERALL_SUCCESS -eq 0 ]; then
    echo "Final status: SUCCESS"
else
    echo "Final status: FAILED (some commands failed)"
fi
echo "=========================================="

# Exit with overall status
exit $OVERALL_SUCCESS
'''
    
    # Base64 encode the script to pass it through SSH
    script_b64 = base64.b64encode(bash_script.encode()).decode()
    
    # Command to decode and execute the script
    command_string = f'echo {script_b64} | base64 -d | bash'
    
    logger.info(f"Executing commands on {hostname}, logging to {remote_log_filename}")
    
    try:
        result = subprocess.run(
            ssh_cmd + [command_string],
            capture_output=True,
            text=True,
            timeout=timeout
        )
        
        # Extract exit code from the last command (we'll need to check the log)
        # For now, use subprocess result
        final_exit_code = result.returncode
        
        # Download the log file
        log_downloaded = download_remote_log(hostname, remote_log_filename, local_log_path, ssh_user, ssh_options)
        
        # Print results
        print(f"\n{'='*80}")
        print(f"HOST: {hostname}")
        if group_name:
            print(f"GROUP: {group_name}")
        print(f"STATUS: {'SUCCESS' if final_exit_code == 0 else 'FAILED'}")
        print(f"EXIT CODE: {final_exit_code}")
        print(f"{'='*80}")
        
        # Show output summary
        if result.stdout:
            output_lines = result.stdout.split('\n')
            print(f"\nOUTPUT (showing last 20 lines, full output in log file):")
            print("-" * 80)
            for line in output_lines[-20:]:
                print(line)
            print("-" * 80)
        
        if result.stderr and final_exit_code != 0:
            print(f"\nERROR:")
            print(result.stderr)
        
        # Display log file info
        if log_downloaded and os.path.exists(local_log_path):
            log_size = os.path.getsize(local_log_path)
            print(f"\n{'='*80}")
            print(f"LOG FILE INFO:")
            print(f"  Remote: {remote_log_filename}")
            print(f"  Local:  {local_log_path}")
            print(f"  Size:   {log_size} bytes")
            print(f"{'='*80}")
            print(f"\nFull output saved to: {local_log_path}")
        else:
            print(f"\nWARNING: Could not download log file from remote host")
            print(f"Remote log location: {remote_log_filename}")
            if result.stdout:
                print(f"\nLast output captured:")
                print(result.stdout[-500:] if len(result.stdout) > 500 else result.stdout)
        
        if final_exit_code == 0:
            logger.info(f"Successfully executed commands on {hostname}")
            return True
        else:
            logger.error(f"Failed to execute commands on {hostname}")
            return False
            
    except subprocess.TimeoutExpired:
        logger.error(f"Timeout while executing commands on {hostname} (timeout: {timeout}s)")
        print(f"\nERROR: Command timed out after {timeout} seconds")
        return False
    except Exception as e:
        logger.error(f"Error executing commands on {hostname}: {e}")
        print(f"\nERROR: {e}")
        return False


def parse_hosts(hosts_string):
    """Parse comma-separated hostnames."""
    hosts = [h.strip() for h in hosts_string.split(',') if h.strip()]
    return hosts


def run_commands_on_multiple_hosts(config_file, hosts, group_name=None, extra_params=None):
    """Run commands on multiple hosts."""
    results = []
    
    print(f"\n{'='*80}")
    print(f"Running commands on {len(hosts)} host(s)")
    print(f"{'='*80}\n")
    
    for i, hostname in enumerate(hosts, 1):
        print(f"\n[{i}/{len(hosts)}] Processing host: {hostname}")
        print("-" * 80)
        
        success = run_commands_on_host(config_file, hostname, group_name, extra_params)
        results.append({
            'hostname': hostname,
            'success': success
        })
        
        # Small delay between hosts (except last one)
        if i < len(hosts):
            import time
            time.sleep(1)
    
    # Print summary
    print(f"\n{'='*80}")
    print("SUMMARY")
    print(f"{'='*80}")
    successful = sum(1 for r in results if r['success'])
    failed = len(results) - successful
    
    for result in results:
        status = "✓ SUCCESS" if result['success'] else "✗ FAILED"
        print(f"  {result['hostname']:<50} {status}")
    
    print(f"\nTotal: {len(results)} hosts")
    print(f"Successful: {successful}")
    print(f"Failed: {failed}")
    print(f"{'='*80}\n")
    
    return all(r['success'] for r in results)


def main():
    """Main function."""
    if len(sys.argv) < 2:
        print("Usage: python3 run_commands_on_host.py <hostname(s)> [group_name] [config_file.json] [KEY=VALUE ...]")
        print("\nExamples:")
        print("  # Single host with default config")
        print("  python3 run_commands_on_host.py myhost.example.com prep_for_jenkins")
        print("\n  # Multiple hosts (comma-separated)")
        print("  python3 run_commands_on_host.py \"host1,host2,host3\" prep_for_jenkins")
        print("\n  # With custom config file")
        print("  python3 run_commands_on_host.py \"host1,host2\" system_info commands_groups_config.json")
        print("\n  # With parameters (for install_kernel group)")
        print("  python3 run_commands_on_host.py myhost.example.com install_kernel KERNEL_NUMBER=6.12.0-157.1754_2157644458 REPO_URL=https://s3.amazonaws.com/... KERNEL_TYPE=4k")
        print("\n  # List available groups (requires config file)")
        print("  python3 run_commands_on_host.py myhost.example.com --list commands_groups_config.json")
        sys.exit(1)
    
    # Parse arguments
    hosts_string = sys.argv[1]
    group_name = None
    config_file = "commands_groups_config.json"  # Default config file
    extra_params = {}
    
    # Parse arguments - look for config file and KEY=VALUE pairs
    args = sys.argv[2:]
    json_args = [a for a in args if a.endswith('.json')]
    list_args = [a for a in args if a == '--list']
    kv_args = [a for a in args if '=' in a and not a.endswith('.json') and a != '--list']
    
    # Find config file
    if json_args:
        config_file = json_args[0]
        args = [a for a in args if a != config_file]
    
    # Handle --list flag
    if list_args:
        group_name = '--list'
        args = [a for a in args if a != '--list']
    
    # Find group_name (first non-KV, non-json, non-list argument)
    non_kv_args = [a for a in args if '=' not in a]
    if non_kv_args:
        group_name = non_kv_args[0] if group_name != '--list' else group_name
    
    # Parse KEY=VALUE pairs
    for kv in kv_args:
        if '=' in kv:
            key, value = kv.split('=', 1)
            extra_params[key] = value
    
    # Handle --list flag
    if group_name == '--list':
        list_command_groups(config_file)
        sys.exit(0)
    
    # Parse hosts
    hosts = parse_hosts(hosts_string)
    if not hosts:
        print("ERROR: No valid hostnames provided")
        sys.exit(1)
    
    logger.info("Command Runner for Host(s)")
    logger.info("==========================")
    logger.info(f"Config file: {config_file}")
    logger.info(f"Host(s): {', '.join(hosts)}")
    if group_name:
        logger.info(f"Command group: {group_name}")
    if extra_params:
        logger.info(f"Extra parameters: {extra_params}")
    
    # Check if config file exists
    if not os.path.exists(config_file):
        print(f"ERROR: Config file not found: {config_file}")
        sys.exit(1)
    
    # Run on single or multiple hosts
    if len(hosts) == 1:
        success = run_commands_on_host(config_file, hosts[0], group_name, extra_params if extra_params else None)
    else:
        success = run_commands_on_multiple_hosts(config_file, hosts, group_name, extra_params if extra_params else None)
    
    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()

