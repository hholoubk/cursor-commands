#!/usr/bin/env python3
"""
Script to provision a host via Beaker by generating XML and submitting the job.

Supports three scenarios:
1. Provision exact host with exact RHEL version
2. Provision exact host with latest RHEL-X.Y
3. Provision exact host with RHEL-X.Y that has specific kernel version
"""

import sys
import subprocess
import re
import xml.etree.ElementTree as ET
from pathlib import Path
import tempfile
import os

# Import functions from find_kernel_version.py
sys.path.insert(0, str(Path(__file__).parent))
from find_kernel_version import get_beaker_distros, get_distro_name, find_first_release_distro


def get_latest_distro(rhel_version, use_bkr_command=True):
    """
    Find the latest distro for a given RHEL version (e.g., "10.1").
    
    Args:
        rhel_version: RHEL version like "10.1" or "9.6"
        use_bkr_command: If True, use bkr-distros-list command (more reliable)
        
    Returns:
        Distro name (e.g., "RHEL-10.1-updates-20251120.0") or None
    """
    if use_bkr_command:
        # Try using bkr-distros-list command (more reliable)
        try:
            major_version = rhel_version.split('.')[0]
            family = f"RedHatEnterpriseLinux{major_version}"
            
            result = subprocess.run(
                ['bkr', 'distros-list', '--family', family, '--name', f'RHEL-{rhel_version}%', 
                 '--format', 'json', '--limit', '50'],
                capture_output=True,
                text=True,
                timeout=60
            )
            
            if result.returncode == 0:
                import json
                distros = json.loads(result.stdout)
                
                # Filter out development distros (.d.) and sort by name (newest first)
                release_distros = [d for d in distros if '.d.' not in d.get('name', '')]
                if release_distros:
                    # Sort by name descending (newest first)
                    release_distros.sort(key=lambda x: x.get('name', ''), reverse=True)
                    return release_distros[0]['name']
        except (subprocess.TimeoutExpired, FileNotFoundError, json.JSONDecodeError, KeyError) as e:
            print(f"WARNING: bkr-distros-list failed, falling back to web scraping: {e}", file=sys.stderr)
        except Exception as e:
            print(f"WARNING: Error using bkr-distros-list, falling back to web scraping: {e}", file=sys.stderr)
    
    # Fallback to web scraping method
    search_term = f"RHEL-{rhel_version}"
    distro_links = get_beaker_distros(search_term)
    
    if not distro_links:
        print(f"ERROR: No distros found for {search_term}", file=sys.stderr)
        return None
    
    # Get the first release distro (newest first)
    for distro_url in distro_links:
        distro_name = get_distro_name(distro_url)
        if distro_name and '.d.' not in distro_name:
            return distro_name
    
    print(f"ERROR: No release distros found for {search_term}", file=sys.stderr)
    return None


def find_distro_with_kernel(rhel_version, kernel_version):
    """
    Find a distro with a specific kernel version.
    
    Args:
        rhel_version: RHEL version like "9.6"
        kernel_version: Kernel version like "5.14.0-636"
        
    Returns:
        Distro name or None
    """
    # Use the find_kernel_version.py script
    script_path = Path(__file__).parent / "find_kernel_version.py"
    search_term = f"RHEL-{rhel_version}"
    
    try:
        result = subprocess.run(
            [sys.executable, str(script_path), search_term, kernel_version],
            capture_output=True,
            text=True,
            timeout=300
        )
        
        if result.returncode == 0:
            # Output format: "distro_name:kernel_version"
            output = result.stdout.strip()
            if ':' in output:
                distro_name = output.split(':')[0]
                return distro_name
            else:
                # Just distro name
                return output
        else:
            print(f"ERROR: Failed to find distro with kernel {kernel_version}", file=sys.stderr)
            print(result.stderr, file=sys.stderr)
            return None
    except subprocess.TimeoutExpired:
        print(f"ERROR: Timeout while searching for kernel {kernel_version}", file=sys.stderr)
        return None
    except Exception as e:
        print(f"ERROR: Exception while searching for kernel: {e}", file=sys.stderr)
        return None


def extract_rhel_family_and_variant(distro_name):
    """
    Extract RHEL family and variant from distro name.
    
    Args:
        distro_name: Distro name like "RHEL-10.1-updates-20251120.0"
        
    Returns:
        Tuple (family, variant) like ("RedHatEnterpriseLinux10", "BaseOS")
    """
    # Extract major version
    match = re.search(r'RHEL-(\d+)\.', distro_name)
    if match:
        major_version = match.group(1)
        family = f"RedHatEnterpriseLinux{major_version}"
    else:
        # Default fallback
        family = "RedHatEnterpriseLinux10"
    
    # Variant is typically BaseOS
    variant = "BaseOS"
    
    return family, variant


def generate_job_xml(hostname, distro_name, reservetime=352800, kernel_64k=False):
    """
    Generate Beaker job XML for provisioning a host.
    
    Args:
        hostname: Full hostname (e.g., "ampere-one-x-08.khw.eng.bos2.dc.redhat.com")
        distro_name: Distro name (e.g., "RHEL-10.1-updates-20251120.0")
        reservetime: Reservation time in seconds (default: 352800 = ~4 days)
        kernel_64k: If True, install and configure 64k kernel (default: False)
        
    Returns:
        XML string
    """
    family, variant = extract_rhel_family_and_variant(distro_name)
    
    # Create XML structure
    job = ET.Element("job", retention_tag="scratch")
    whiteboard = ET.SubElement(job, "whiteboard")
    whiteboard.text = f"{distro_name} {hostname}"
    
    recipe_set = ET.SubElement(job, "recipeSet", priority="High")
    recipe = ET.SubElement(recipe_set, "recipe", 
                          whiteboard="", role="RECIPE_MEMBERS", 
                          ks_meta="", kernel_options="", kernel_options_post="")
    
    ET.SubElement(recipe, "autopick", random="false")
    ET.SubElement(recipe, "watchdog", panic="ignore")
    ET.SubElement(recipe, "packages")
    
    # Add kickstart appends for 64k kernel if requested
    ks_appends = ET.SubElement(recipe, "ks_appends")
    if kernel_64k:
        ks_append = ET.SubElement(ks_appends, "ks_append")
        # Based on working Jenkins job XML
        ks_append.text = """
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
grubby --set-default=$k \\
       --update-kernel=$k \\
       --args="crashkernel=2G-:640M"
%end
"""
    
    ET.SubElement(recipe, "repos")
    
    distro_requires = ET.SubElement(recipe, "distroRequires")
    and_elem = ET.SubElement(distro_requires, "and")
    
    ET.SubElement(and_elem, "distro_family", op="=", value=family)
    ET.SubElement(and_elem, "distro_variant", op="=", value=variant)
    ET.SubElement(and_elem, "distro_name", op="=", value=distro_name)
    ET.SubElement(and_elem, "distro_arch", op="=", value="aarch64")
    
    ET.SubElement(recipe, "hostRequires", force=hostname)
    ET.SubElement(recipe, "partitions")
    
    check_install = ET.SubElement(recipe, "task", name="/distribution/check-install", role="STANDALONE")
    reservesys = ET.SubElement(recipe, "task", name="/distribution/reservesys", role="STANDALONE")
    params = ET.SubElement(reservesys, "params")
    ET.SubElement(params, "param", name="RESERVETIME", value=str(reservetime))
    
    # Convert to string with proper formatting
    # Use minidom for better formatting
    from xml.dom import minidom
    xml_str = ET.tostring(job, encoding='unicode')
    dom = minidom.parseString(xml_str)
    formatted_xml = dom.toprettyxml(indent="  ")
    
    # Remove the default XML declaration and empty line
    lines = formatted_xml.split('\n')
    # Skip the first line (default declaration) and empty line after it
    if lines[0].startswith('<?xml'):
        # Remove XML declaration line
        lines = lines[1:]
        # Remove empty line if present
        if lines and not lines[0].strip():
            lines = lines[1:]
    
    # Remove trailing empty lines
    while lines and not lines[-1].strip():
        lines.pop()
    
    # Build final XML with proper declaration
    final_xml = '<?xml version="1.0"?>\n' + '\n'.join(lines)
    
    return final_xml


def watch_job(job_id):
    """
    Watch a Beaker job using bkr job-watch.
    
    Args:
        job_id: Job ID (e.g., "J:11962187" or "11962187")
        
    Returns:
        Exit code from bkr job-watch
    """
    # Ensure job_id is in correct format
    if not job_id.startswith('J:'):
        job_id = f"J:{job_id}"
    
    try:
        result = subprocess.run(
            ['bkr', 'job-watch', job_id],
            timeout=None  # No timeout for watching
        )
        return result.returncode
    except FileNotFoundError:
        print(f"ERROR: 'bkr' command not found. Please install beaker-client.", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nWatching interrupted by user", file=sys.stderr)
        return 130
    except Exception as e:
        print(f"ERROR: Exception while watching job: {e}", file=sys.stderr)
        return 1


def submit_job(xml_content, watch=False):
    """
    Submit a Beaker job using bkr job-submit.
    
    Args:
        xml_content: XML content as string
        watch: If True, watch the job after submission
        
    Returns:
        Job ID (e.g., "J:11962187") or None on failure
    """
    # Write XML to temporary file
    with tempfile.NamedTemporaryFile(mode='w', suffix='.xml', delete=False) as f:
        f.write(xml_content)
        temp_xml = f.name
    
    try:
        # Submit job
        result = subprocess.run(
            ['bkr', 'job-submit', temp_xml],
            capture_output=True,
            text=True,
            timeout=60
        )
        
        if result.returncode == 0:
            # Parse output like "Submitted: ['J:11962187']"
            output = result.stdout.strip()
            match = re.search(r"J:\d+", output)
            if match:
                job_id = match.group(0)
                print(f"Submitted: {job_id}")
                
                # Watch job if requested
                if watch:
                    print(f"Watching job {job_id}...", file=sys.stderr)
                    watch_job(job_id)
                
                return job_id
            else:
                print(f"ERROR: Could not parse job ID from output: {output}", file=sys.stderr)
                return None
        else:
            print(f"ERROR: Job submission failed", file=sys.stderr)
            print(result.stderr, file=sys.stderr)
            return None
    except subprocess.TimeoutExpired:
        print(f"ERROR: Timeout while submitting job", file=sys.stderr)
        return None
    except FileNotFoundError:
        print(f"ERROR: 'bkr' command not found. Please install beaker-client.", file=sys.stderr)
        return None
    except Exception as e:
        print(f"ERROR: Exception while submitting job: {e}", file=sys.stderr)
        return None
    finally:
        # Clean up temp file
        try:
            os.unlink(temp_xml)
        except:
            pass


def main():
    """Main function."""
    if len(sys.argv) < 3:
        print("Usage:", file=sys.stderr)
        print("  Scenario 1: provision-host <hostname> <exact_distro> [--watch]", file=sys.stderr)
        print("    Example: provision-host ampere-one-x-08.khw.eng.bos2.dc.redhat.com RHEL-10.1-updates-20251120.0", file=sys.stderr)
        print("", file=sys.stderr)
        print("  Scenario 2: provision-host <hostname> latest <rhel_version> [--watch]", file=sys.stderr)
        print("    Example: provision-host ampere-one-x-08.khw.eng.bos2.dc.redhat.com latest 10.1", file=sys.stderr)
        print("", file=sys.stderr)
        print("  Scenario 3: provision-host <hostname> kernel <rhel_version> <kernel_version> [--watch]", file=sys.stderr)
        print("    Example: provision-host ampere-one-x-08.khw.eng.bos2.dc.redhat.com kernel 9.6 5.14.0-636", file=sys.stderr)
        print("", file=sys.stderr)
        print("Options:", file=sys.stderr)
        print("  --watch, -w    Watch the job after submission", file=sys.stderr)
        print("  --kernel-64k   Install and configure 64k kernel during provisioning", file=sys.stderr)
        print("  --no-bkr       Do not use bkr-distros-list (use web scraping instead)", file=sys.stderr)
        sys.exit(1)
    
    # Parse arguments
    hostname = sys.argv[1]
    scenario = sys.argv[2]
    watch = '--watch' in sys.argv or '-w' in sys.argv
    no_bkr = '--no-bkr' in sys.argv
    kernel_64k = '--kernel-64k' in sys.argv
    
    distro_name = None
    
    if scenario == "latest":
        # Scenario 2: Find latest RHEL version
        if len(sys.argv) < 4:
            print("ERROR: RHEL version required for 'latest' scenario", file=sys.stderr)
            print("Example: provision-host <hostname> latest 10.1", file=sys.stderr)
            sys.exit(1)
        rhel_version = sys.argv[3]
        print(f"Finding latest distro for RHEL-{rhel_version}...", file=sys.stderr)
        distro_name = get_latest_distro(rhel_version, use_bkr_command=not no_bkr)
        if not distro_name:
            sys.exit(1)
        print(f"Found latest distro: {distro_name}", file=sys.stderr)
    elif scenario == "kernel":
        # Scenario 3: Find distro with specific kernel
        if len(sys.argv) < 5:
            print("ERROR: RHEL version and kernel version required for 'kernel' scenario", file=sys.stderr)
            print("Example: provision-host <hostname> kernel 9.6 5.14.0-636", file=sys.stderr)
            sys.exit(1)
        rhel_version = sys.argv[3]
        kernel_version = sys.argv[4]
        print(f"Finding distro with RHEL-{rhel_version} and kernel {kernel_version}...", file=sys.stderr)
        distro_name = find_distro_with_kernel(rhel_version, kernel_version)
        if not distro_name:
            sys.exit(1)
        print(f"Found distro: {distro_name}", file=sys.stderr)
    else:
        # Scenario 1: Use exact distro name
        distro_name = scenario
    
    # Generate XML
    kernel_info = " with 64k kernel" if kernel_64k else ""
    print(f"Generating job XML for {hostname} with {distro_name}{kernel_info}...", file=sys.stderr)
    xml_content = generate_job_xml(hostname, distro_name, kernel_64k=kernel_64k)
    
    # Optionally save XML to file
    xml_file = Path(__file__).parent / f"job_{hostname.replace('.', '_')}.xml"
    with open(xml_file, 'w') as f:
        f.write(xml_content)
    print(f"XML saved to: {xml_file}", file=sys.stderr)
    
    # Submit job
    print(f"Submitting job to Beaker...", file=sys.stderr)
    job_id = submit_job(xml_content, watch=watch)
    
    if job_id:
        print(f"Job URL: https://beaker.engineering.redhat.com/jobs/{job_id}", file=sys.stderr)
        sys.exit(0)
    else:
        sys.exit(1)


if __name__ == '__main__':
    main()
