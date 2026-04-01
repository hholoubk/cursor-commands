#!/usr/bin/env python3
"""
Script to find the kernel version of RHEL system available on Beaker server.
"""

import re
import sys
import requests
from bs4 import BeautifulSoup
from urllib.parse import urljoin, urlparse
import urllib3

# Disable SSL warnings for self-signed certificates
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)


def get_beaker_distros(search_term="RHEL-9.6"):
    """
    Download and parse Beaker server URL content to find distro links.
    
    Args:
        search_term: Search term for Beaker distros (default: RHEL-9.6)
        
    Returns:
        List of distro view URLs
    """
    url = f"https://beaker.engineering.redhat.com/distros/?simplesearch={search_term}"
    
    try:
        response = requests.get(url, timeout=30, verify=False)
        response.raise_for_status()
    except KeyboardInterrupt:
        raise  # Re-raise KeyboardInterrupt
    except requests.RequestException as e:
        print(f"Error fetching Beaker distros page: {e}", file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        print(f"Unexpected error fetching Beaker distros page: {e}", file=sys.stderr)
        sys.exit(1)
    
    soup = BeautifulSoup(response.text, 'html.parser')
    distro_links = []
    seen_urls = set()
    
    # Find all links that point to distro views
    for link in soup.find_all('a', href=True):
        href = link['href']
        # Look for links to distros/view?id=
        if '/distros/view?id=' in href:
            full_url = urljoin(url, href)
            if full_url not in seen_urls:
                distro_links.append(full_url)
                seen_urls.add(full_url)
    
    return distro_links


def find_first_release_distro(distro_links):
    """
    Find the first distro link that doesn't contain '.d.' in the distro name (development/test builds).
    
    Args:
        distro_links: List of distro view URLs
        
    Returns:
        URL of the first release distro, or None if not found
    """
    for link in distro_links:
        # Extract distro ID from URL
        distro_id_match = re.search(r'/distros/view\?id=(\d+)', link)
        if distro_id_match:
            distro_id = distro_id_match.group(1)
            # Get the distro name from the Beaker page
            distro_name = get_distro_name(link)
            if distro_name and '.d.' not in distro_name:
                print(f"Debug: Found release distro: {distro_name} (ID: {distro_id})", file=sys.stderr)
                return link
            else:
                print(f"Debug: Skipping development distro: {distro_name} (ID: {distro_id})", file=sys.stderr)
    return None


def get_distro_name(distro_url):
    """
    Get the distro name from a distro view page.
    
    Args:
        distro_url: URL to distro view page
        
    Returns:
        Distro name, or None if not found
    """
    try:
        response = requests.get(distro_url, timeout=30, verify=False)
        response.raise_for_status()
    except KeyboardInterrupt:
        raise  # Re-raise KeyboardInterrupt
    except requests.RequestException as e:
        print(f"Debug: Error fetching distro page {distro_url}: {e}", file=sys.stderr)
        return None
    except Exception as e:
        print(f"Debug: Unexpected error fetching distro page {distro_url}: {e}", file=sys.stderr)
        return None
    
    try:
        soup = BeautifulSoup(response.text, 'html.parser')
        
        # Look for the distro name in the page
        # It's usually in a table or heading
        for element in soup.find_all(['h1', 'h2', 'h3', 'td', 'th']):
            text = element.get_text().strip()
            # Match RHEL patterns with or without "updates"
            if text.startswith('RHEL-'):
                # Accept if it has "updates" or matches RHEL version pattern
                if 'updates' in text or re.match(r'RHEL-\d+\.\d+', text):
                    return text
        
        # Alternative: look for text that matches RHEL pattern (with or without updates)
        text_content = soup.get_text()
        # Try pattern with updates first
        rhel_match = re.search(r'RHEL-\d+\.\d+(?:\.\d+)?-updates-[^\s\n]+', text_content)
        if rhel_match:
            return rhel_match.group(0)
        
        # Try pattern without updates (for RHEL-10.2 style)
        rhel_match = re.search(r'RHEL-\d+\.\d+(?:\.\d+)?-[^\s\n]+(?!\.d\.)', text_content)
        if rhel_match:
            distro_name = rhel_match.group(0).strip()
            # Skip if it contains .d. (development builds)
            if '.d.' not in distro_name:
                return distro_name
        
        return None
    except Exception as e:
        print(f"Debug: Error parsing distro page: {e}", file=sys.stderr)
        return None


def find_distro_tree_url(distro_url, arch="aarch64"):
    """
    Download distro view page and find the distro tree URL for the specified architecture.
    
    Args:
        distro_url: URL to distro view page
        arch: Target architecture (default: aarch64)
        
    Returns:
        URL to distro tree page, or None if not found
    """
    try:
        response = requests.get(distro_url, timeout=30, verify=False)
        response.raise_for_status()
    except KeyboardInterrupt:
        raise  # Re-raise KeyboardInterrupt
    except requests.RequestException as e:
        print(f"Error fetching distro view page: {e}", file=sys.stderr)
        return None
    except Exception as e:
        print(f"Unexpected error fetching distro view page: {e}", file=sys.stderr)
        return None
    
    soup = BeautifulSoup(response.text, 'html.parser')
    text_content = soup.get_text()
    
    print(f"Debug: Looking for distro tree with architecture {arch}...", file=sys.stderr)
    
    # Debug: Look for any mention of BaseOS or aarch64
    lines = text_content.split('\n')
    baseos_lines = [line.strip() for line in lines if 'BaseOS' in line]
    arch_lines = [line.strip() for line in lines if arch in line]
    
    print(f"Debug: Found {len(baseos_lines)} lines with 'BaseOS'", file=sys.stderr)
    for line in baseos_lines[:3]:  # Show first 3
        print(f"Debug: BaseOS line: {line}", file=sys.stderr)
    
    print(f"Debug: Found {len(arch_lines)} lines with '{arch}'", file=sys.stderr)
    for line in arch_lines[:3]:  # Show first 3
        print(f"Debug: {arch} line: {line}", file=sys.stderr)
    
    # Look for the distro trees table
    # Find rows that contain BaseOS and aarch64 (Provision might be on a different line)
    for i, line in enumerate(lines):
        if 'BaseOS' in line and arch in line:
            print(f"Debug: Found potential distro tree row: {line.strip()}", file=sys.stderr)
            # Look for links in the surrounding context (wider range)
            for j in range(max(0, i-10), min(len(lines), i+10)):
                if 'distro_trees' in lines[j] and 'view' in lines[j]:
                    # Extract the distro tree ID from the line
                    tree_match = re.search(r'distro_trees/view\?id=(\d+)', lines[j])
                    if tree_match:
                        tree_id = tree_match.group(1)
                        tree_url = f"https://beaker.engineering.redhat.com/distro_trees/view?id={tree_id}"
                        print(f"Debug: Found distro tree URL: {tree_url}", file=sys.stderr)
                        return tree_url
    
    # Alternative: Look for any links that might be distro trees
    print("Debug: Looking for any links in HTML...", file=sys.stderr)
    all_links = []
    for link in soup.find_all('a', href=True):
        href = link['href']
        all_links.append(href)
        if 'view?id=' in href:
            print(f"Debug: Found view link: {href}", file=sys.stderr)
    
    print(f"Debug: Found {len(all_links)} total links", file=sys.stderr)
    
    # Look for patterns that might be distro trees
    for link in soup.find_all('a', href=True):
        href = link['href']
        if '/distro_trees/view?id=' in href:
            print(f"Debug: Found distro_trees link: {href}", file=sys.stderr)
            full_url = urljoin(distro_url, href)
            return full_url
        elif '/distros/' in href and 'view?id=' in href and href != distro_url:
            print(f"Debug: Found other distro link: {href}", file=sys.stderr)
    
    # Try to find any table or section that might contain distro tree information
    print("Debug: Looking for tables...", file=sys.stderr)
    tables = soup.find_all('table')
    print(f"Debug: Found {len(tables)} tables", file=sys.stderr)
    
    for i, table in enumerate(tables):
        table_text = table.get_text()
        if 'BaseOS' in table_text and arch in table_text:
            print(f"Debug: Found table {i} with BaseOS and {arch}", file=sys.stderr)
            print(f"Debug: Table text preview: {table_text[:500]}...", file=sys.stderr)
            
            # Look for links in this table
            table_links = table.find_all('a', href=True)
            print(f"Debug: Found {len(table_links)} links in table {i}", file=sys.stderr)
            
            # Find the row with aarch64 BaseOS
            rows = table.find_all('tr')
            for row in rows:
                row_text = row.get_text()
                if 'BaseOS' in row_text and arch in row_text:
                    print(f"Debug: Found matching row: {row_text.strip()}", file=sys.stderr)
                    # Look for distrotrees link in this row
                    for link in row.find_all('a', href=True):
                        href = link['href']
                        if '/distrotrees/' in href:
                            print(f"Debug: Found distrotrees link for {arch}: {href}", file=sys.stderr)
                            # Use the original href format
                            full_url = urljoin(distro_url, href)
                            print(f"Debug: Full URL: {full_url}", file=sys.stderr)
                            return full_url
            
            # Fallback: return first distrotrees link if no specific match
            for j, link in enumerate(table_links):
                href = link['href']
                if '/distrotrees/' in href:
                    print(f"Debug: Using fallback distrotrees link: {href}", file=sys.stderr)
                    full_url = urljoin(distro_url, href)
                    return full_url
    
    print("Debug: No distro tree found for aarch64 BaseOS", file=sys.stderr)
    return None


def find_repo_file_link(distro_tree_url):
    """
    Download distro tree page and find link to repo file on lab-02.rhts.eng.rdu.redhat.com.
    
    Args:
        distro_tree_url: URL to distro tree view page
        
    Returns:
        URL to repo file, or None if not found
    """
    try:
        response = requests.get(distro_tree_url, timeout=30, verify=False)
        response.raise_for_status()
    except KeyboardInterrupt:
        raise  # Re-raise KeyboardInterrupt
    except requests.RequestException as e:
        print(f"Error fetching distro tree page: {e}", file=sys.stderr)
        return None
    except Exception as e:
        print(f"Unexpected error fetching distro tree page: {e}", file=sys.stderr)
        return None
    
    soup = BeautifulSoup(response.text, 'html.parser')
    text_content = soup.get_text()
    
    print("Debug: Looking for repo file links in distro tree page...", file=sys.stderr)
    
    # Preferred lab controller
    preferred_lab = 'lab-02.rhts.eng.rdu.redhat.com'
    
    # Look for 'Download Yum Config' section
    if 'Download Yum Config' in text_content:
        print("Debug: Found 'Download Yum Config' section", file=sys.stderr)
        
        # Find the yum_config table
        yum_table = soup.find('table', class_='yum_config')
        if yum_table:
            print("Debug: Found yum_config table", file=sys.stderr)
            
            # Look for rows in the table
            rows = yum_table.find_all('tr')
            print(f"Debug: Found {len(rows)} rows in yum_config table", file=sys.stderr)
            
            # Collect all available labs for informational purposes
            available_labs = []
            preferred_lab_link = None
            
            for i, row in enumerate(rows):
                row_text = row.get_text()
                print(f"Debug: Row {i}: {row_text.strip()[:100]}...", file=sys.stderr)
                
                # Look for any lab controller in this row
                if 'lab-' in row_text and '.redhat.com' in row_text:
                    # Extract lab name from row text
                    lab_match = re.search(r'(lab-[^\s]+\.redhat\.com)', row_text)
                    if lab_match:
                        lab_name = lab_match.group(1)
                        available_labs.append(lab_name)
                
                # Check for preferred lab first
                if preferred_lab in row_text:
                    print(f"Debug: Found preferred lab {preferred_lab} in row {i}", file=sys.stderr)
                    
                    # Look for links in this row
                    links = row.find_all('a', href=True)
                    print(f"Debug: Found {len(links)} links in preferred lab row", file=sys.stderr)
                    
                    for j, link in enumerate(links):
                        href = link['href']
                        print(f"Debug: Link {j}: {href}", file=sys.stderr)
                        
                        # Check if this is a yum config link
                        if 'yum_config' in href or href.endswith('.repo'):
                            full_url = urljoin(distro_tree_url, href)
                            print(f"Debug: Found yum config link on preferred lab: {full_url}", file=sys.stderr)
                            preferred_lab_link = full_url
                            break
                    
                    if preferred_lab_link:
                        break
            
            # If we found the preferred lab, return it
            if preferred_lab_link:
                return preferred_lab_link
            
            # If preferred lab not found, inform user about available labs
            if available_labs:
                print(f"WARNING: Distro not available on preferred lab controller: {preferred_lab}", file=sys.stderr)
                print(f"Available on these lab controllers: {', '.join(set(available_labs))}", file=sys.stderr)
                print(f"You may provision this distro directly by specifying its exact name.", file=sys.stderr)
        else:
            print("Debug: No yum_config table found, trying alternative approach", file=sys.stderr)
            
            # Fallback: look for any links containing yum_config
            for link in soup.find_all('a', href=True):
                href = link['href']
                if 'yum_config' in href:
                    full_url = urljoin(distro_tree_url, href)
                    print(f"Debug: Found yum_config link (fallback): {full_url}", file=sys.stderr)
                    return full_url
    
    # Look for any .repo files in the page
    repo_pattern = r'http[s]?://[^/]*\.redhat\.com/[^\s<>"]+\.repo'
    repo_matches = re.findall(repo_pattern, text_content)
    if repo_matches:
        print(f"Debug: Found repo files: {repo_matches[:3]}", file=sys.stderr)
        # Check for preferred lab first
        for repo in repo_matches:
            if preferred_lab in repo:
                print(f"Debug: Found repo on preferred lab: {repo}", file=sys.stderr)
                return repo
        
        # If not on preferred lab, inform user
        print(f"WARNING: Repo files found but not on preferred lab ({preferred_lab})", file=sys.stderr)
        other_labs = [re.search(r'(lab-[^\s/]+\.redhat\.com)', r).group(1) 
                      for r in repo_matches if re.search(r'lab-[^\s/]+\.redhat\.com', r)]
        if other_labs:
            print(f"Available on: {', '.join(set(other_labs))}", file=sys.stderr)
    
    print("Debug: No repo file found on preferred lab controller", file=sys.stderr)
    return None


def parse_repo_file(repo_url):
    """
    Download and parse repo file to extract BaseOS baseurl.
    
    Args:
        repo_url: URL to repo file or direct baseurl
        
    Returns:
        BaseOS baseurl, or None if not found
    """
    # If the URL already looks like a baseurl (contains /compose/BaseOS/), return it directly
    if '/compose/BaseOS/' in repo_url:
        print(f"Debug: URL is already a baseurl: {repo_url}", file=sys.stderr)
        return repo_url
    
    try:
        response = requests.get(repo_url, timeout=30, verify=False)
        response.raise_for_status()
    except KeyboardInterrupt:
        raise  # Re-raise KeyboardInterrupt
    except requests.RequestException as e:
        print(f"Error fetching repo file: {e}", file=sys.stderr)
        return None
    except Exception as e:
        print(f"Unexpected error fetching repo file: {e}", file=sys.stderr)
        return None
    
    content = response.text
    
    # Find the first occurrence of [BaseOS]
    baseos_start = content.find('[BaseOS]')
    if baseos_start == -1:
        print("No [BaseOS] section found in repo file", file=sys.stderr)
        return None
    
    # Extract content starting from [BaseOS]
    baseos_content = content[baseos_start:]
    
    # Find the first baseurl after [BaseOS]
    for line in baseos_content.split('\n'):
        line = line.strip()
        if line.startswith('baseurl='):
            baseurl = line.split('=', 1)[1].strip()
            print(f"Found BaseOS baseurl: {baseurl}", file=sys.stderr)
            return baseurl
        elif line.startswith('[') and line.endswith(']') and line != '[BaseOS]':
            # Hit another section, stop looking
            break
    
    print("No baseurl found in [BaseOS] section", file=sys.stderr)
    return None


def compare_kernel_versions(version1, version2):
    """
    Compare two kernel versions.
    
    Args:
        version1: Kernel version string (e.g., "5.14.0-570.59.1.el9_6")
        version2: Kernel version string (e.g., "5.14.0-570.60.1.el9_6")
        
    Returns:
        -1 if version1 < version2
         0 if version1 == version2
         1 if version1 > version2
    """
    # Parse version strings: 5.14.0-570.59.1.el9_6
    def parse_version(v):
        parts = v.split('-')
        base_version = parts[0]  # 5.14.0
        release_parts = parts[1:] if len(parts) > 1 else []
        
        # Parse base version: 5.14.0
        base_nums = [int(x) for x in base_version.split('.')]
        
        # Parse release numbers: 570.59.1.el9_6
        release_nums = []
        for part in release_parts:
            if part.startswith('el'):
                break
            # Split by dots and parse each component until we hit 'el'
            components = part.split('.')
            for comp in components:
                if comp.startswith('el'):
                    break
                try:
                    release_nums.append(int(comp))
                except ValueError:
                    # If we can't parse this component, stop processing
                    break
            # If we encountered 'el' in any component, stop processing this part
            if any(comp.startswith('el') for comp in components):
                break
        
        return base_nums, release_nums
    
    try:
        v1_base, v1_release = parse_version(version1)
        v2_base, v2_release = parse_version(version2)
        
        # Compare base version
        for i in range(max(len(v1_base), len(v2_base))):
            v1_val = v1_base[i] if i < len(v1_base) else 0
            v2_val = v2_base[i] if i < len(v2_base) else 0
            if v1_val < v2_val:
                return -1
            elif v1_val > v2_val:
                return 1
        
        # Compare release numbers
        for i in range(max(len(v1_release), len(v2_release))):
            v1_val = v1_release[i] if i < len(v1_release) else 0
            v2_val = v2_release[i] if i < len(v2_release) else 0
            if v1_val < v2_val:
                return -1
            elif v1_val > v2_val:
                return 1
        
        return 0
    except Exception as e:
        print(f"Debug: Error comparing versions {version1} and {version2}: {e}", file=sys.stderr)
        return 0


def find_kernel_version(baseurl):
    """
    Add 'Packages' to baseurl and find kernel package version.
    
    Args:
        baseurl: BaseOS repository baseurl
        
    Returns:
        Full kernel version string (e.g., "5.14.0-570.60.1.el9_6"), or None if not found
    """
    # Add 'Packages' to baseurl
    if not baseurl.endswith('/'):
        baseurl += '/'
    packages_url = urljoin(baseurl, 'Packages')
    
    
    try:
        response = requests.get(packages_url, timeout=30, verify=False)
        if response.status_code != 200:
            print(f"Error: Packages URL returned {response.status_code}: {packages_url}", file=sys.stderr)
            return None
    except KeyboardInterrupt:
        raise  # Re-raise KeyboardInterrupt
    except requests.RequestException as e:
        print(f"Error: Error fetching {packages_url}: {e}", file=sys.stderr)
        return None
    except Exception as e:
        print(f"Unexpected error fetching {packages_url}: {e}", file=sys.stderr)
        return None
    
    soup = BeautifulSoup(response.text, 'html.parser')
    
    # Debug: Show what's in the packages directory
    all_links = soup.find_all('a', href=True)
    print(f"Debug: Found {len(all_links)} links in packages directory", file=sys.stderr)
    
    # Show first 10 links for debugging
    for i, link in enumerate(all_links[:10]):
        href = link['href']
        print(f"Debug: Link {i}: {href}", file=sys.stderr)
    
    # Look for kernel package links
    kernel_pattern = re.compile(r'kernel-\d+\.\d+\.\d+.*\.rpm')
    kernel_links = []
    
    for link in soup.find_all('a', href=True):
        href = link['href']
        # Remove leading slash if present
        if href.startswith('/'):
            href = href[1:]
        
        if kernel_pattern.match(href):
            kernel_links.append(href)
            print(f"Debug: Found kernel package: {href}", file=sys.stderr)
    
    print(f"Debug: Found {len(kernel_links)} kernel packages", file=sys.stderr)
    
    if kernel_links:
        # Use the first kernel package found
        kernel_package = kernel_links[0]
        # Extract full kernel version from package name
        # Format: kernel-5.14.0-570.60.1.el9_6.aarch64.rpm
        # Extract everything after "kernel-" and before ".aarch64" or ".rpm"
        match = re.match(r'kernel-(.+?)(?:\.aarch64|\.rpm)', kernel_package)
        if match:
            kernel_version = match.group(1)
            print(f"Debug: Extracted full kernel version: {kernel_version}", file=sys.stderr)
            return kernel_version
    
    return None


def check_distro_for_kernel(distro_url, desired_version=None):
    """
    Check a single distro for kernel version and compare if desired version is provided.
    
    Args:
        distro_url: URL to distro view page
        desired_version: Optional desired kernel version to compare against
        
    Returns:
        Tuple (kernel_version, distro_name, comparison_result) where:
        - kernel_version: Found kernel version or None
        - distro_name: Distro name or None
        - comparison_result: -1 (lower), 0 (equal), 1 (higher), or None (no comparison)
    """
    try:
        distro_id_match = re.search(r'/distros/view\?id=(\d+)', distro_url)
        if not distro_id_match:
            return None, None, None
        
        distro_id = distro_id_match.group(1)
        distro_name = get_distro_name(distro_url)
        
        if not distro_name:
            # Suppress debug message for failed distros to reduce noise
            return None, None, None
        
        if '.d.' in distro_name:
            print(f"Debug: Skipping development distro: {distro_name} (ID: {distro_id})", file=sys.stderr)
            return None, None, None
        
        print(f"Debug: Found release distro: {distro_name} (ID: {distro_id})", file=sys.stderr)
        print(f"Checking distro: {distro_name}", file=sys.stderr)
        
        # Get kernel version for this distro
        kernel_version, _ = get_kernel_version_for_distro(distro_url, distro_name)
        
        if not kernel_version:
            print(f"Debug: Could not get kernel version for {distro_name}, continuing...", file=sys.stderr)
            return None, distro_name, None
        
        print(f"Found kernel version: {kernel_version} in distro {distro_name}", file=sys.stderr)
        
        # Compare with desired version if provided
        comparison_result = None
        if desired_version:
            comparison_result = compare_kernel_versions(kernel_version, desired_version)
            if comparison_result == 0:
                print(f"Found exact match: {kernel_version} in distro {distro_name}", file=sys.stderr)
            elif comparison_result < 0:
                print(f"Version {kernel_version} is lower than desired {desired_version}", file=sys.stderr)
            else:
                print(f"Version {kernel_version} is higher than desired {desired_version}", file=sys.stderr)
        
        return kernel_version, distro_name, comparison_result
    except KeyboardInterrupt:
        raise  # Re-raise KeyboardInterrupt
    except Exception as e:
        print(f"Debug: Unexpected error checking distro {distro_url}: {e}", file=sys.stderr)
        return None, None, None


def get_kernel_version_for_distro(distro_url, distro_name=None):
    """
    Get the kernel version for a specific distro.
    
    Args:
        distro_url: URL to distro view page
        distro_name: Optional distro name (if already known)
        
    Returns:
        Tuple (kernel_version, distro_name) or (None, None) if not found
    """
    if not distro_name:
        distro_name = get_distro_name(distro_url)
        if not distro_name:
            return None, None
    
    # Find distro tree URL for aarch64 BaseOS
    distro_tree_url = find_distro_tree_url(distro_url, "aarch64")
    if not distro_tree_url:
        print(f"Debug: No distro tree found for {distro_name}", file=sys.stderr)
        return None, None
    
    # Find repo file link
    repo_url = find_repo_file_link(distro_tree_url)
    if not repo_url:
        print(f"Debug: No repo file link found for {distro_name}", file=sys.stderr)
        return None, None
    
    # Parse repo file to get baseurl
    baseurl = parse_repo_file(repo_url)
    if not baseurl:
        print(f"Debug: No BaseOS baseurl found for {distro_name}", file=sys.stderr)
        return None, None
    
    # Fix the baseurl to point to the main os directory instead of debug/tree
    if '/debug/tree' in baseurl:
        baseurl = baseurl.replace('/debug/tree', '/os')
    
    # Find kernel version
    kernel_version = find_kernel_version(baseurl)
    return kernel_version, distro_name


def main():
    """Main function to orchestrate the kernel version finding process."""
    try:
        # Parse arguments
        if len(sys.argv) < 2:
            print("Usage: find_kernel_version.py <search_term> [desired_kernel_version]", file=sys.stderr)
            print("Example: find_kernel_version.py RHEL-9.6 5.14.0-570.59.1.el9_6", file=sys.stderr)
            sys.exit(1)
        
        search_term = sys.argv[1]
        desired_version = sys.argv[2] if len(sys.argv) > 2 else None
        
        if desired_version:
            print(f"Searching for kernel version: {desired_version}", file=sys.stderr)
        
        print(f"Searching Beaker server for: {search_term}", file=sys.stderr)
        
        # Step 1: Get distro links from Beaker
        distro_links = get_beaker_distros(search_term)
        if not distro_links:
            print("No distro links found", file=sys.stderr)
            sys.exit(1)
        
        print(f"Found {len(distro_links)} distro links", file=sys.stderr)
        
        # Step 2: Check distros one by one (newest first)
        last_found_version = None
        last_found_distro = None
        release_distro_count = 0
        
        for distro_url in distro_links:
            try:
                kernel_version, distro_name, comparison = check_distro_for_kernel(distro_url, desired_version)
                
                # Skip if not a release distro or no kernel found
                if not distro_name or not kernel_version:
                    continue
                
                release_distro_count += 1
                
                # If no desired version specified, just return the first kernel found
                if not desired_version:
                    print(kernel_version)
                    return 0
                
                # Handle comparison results
                if comparison == 0:
                    # Exact match found!
                    print(f"{distro_name}:{kernel_version}")
                    return 0
                elif comparison < 0:
                    # Found version is lower than desired - stop searching
                    # Report THIS version (the lower one we just found), not last_found_version (which would be higher)
                    print(f"Desired kernel version {desired_version} not found.", file=sys.stderr)
                    print(f"Nearest lower version: {kernel_version} in distro {distro_name}", file=sys.stderr)
                    print(f"{distro_name}:{kernel_version}")
                    return 0
                else:
                    # Found version is higher than desired, continue searching older distros
                    last_found_version = kernel_version
                    last_found_distro = distro_name
                    print(f"Version {kernel_version} is higher than desired {desired_version}, checking older distros...", file=sys.stderr)
                    continue
            except KeyboardInterrupt:
                print("\nInterrupted by user", file=sys.stderr)
                if last_found_version:
                    print(f"Last found version: {last_found_version} in distro {last_found_distro}", file=sys.stderr)
                sys.exit(130)  # Standard exit code for Ctrl+C
        
        # If we've checked all distros
        if release_distro_count == 0:
            print("No release distros found (all contain .d.)", file=sys.stderr)
            sys.exit(1)
        elif last_found_version:
            print(f"Desired kernel version {desired_version} not found.", file=sys.stderr)
            print(f"All checked distros have higher versions. Lowest found: {last_found_version} in distro {last_found_distro}", file=sys.stderr)
            print(f"{last_found_distro}:{last_found_version}")
            return 0
        else:
            print("No kernel versions found in any distro", file=sys.stderr)
            sys.exit(1)
    except KeyboardInterrupt:
        print("\nInterrupted by user", file=sys.stderr)
        sys.exit(130)
    except Exception as e:
        print(f"Unexpected error: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == '__main__':
    sys.exit(main())
