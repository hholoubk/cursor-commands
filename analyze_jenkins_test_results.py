#!/usr/bin/env python3
"""
Script to download Jenkins test result XML, clean it using remove_system_out.py,
and generate a comprehensive table with test group statistics.

Usage:
    python3 analyze_jenkins_test_results.py <job_name> <build_number> [artifact_path]
    python3 analyze_jenkins_test_results.py --url <xml_url>
    python3 analyze_jenkins_test_results.py --file <local_xml_file>
"""

import sys
import os
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path
from collections import defaultdict
import argparse
import tempfile
import requests
import re
import shutil
from typing import Dict, Optional


def download_file(url: str, output_path: str, auth: Optional[tuple] = None) -> bool:
    """Download a file from URL to output_path."""
    try:
        print(f"Downloading from: {url}")
        response = requests.get(url, auth=auth, stream=True, timeout=300)
        response.raise_for_status()
        
        total_size = int(response.headers.get('content-length', 0))
        downloaded = 0
        
        with open(output_path, 'wb') as f:
            for chunk in response.iter_content(chunk_size=8192):
                if chunk:
                    f.write(chunk)
                    downloaded += len(chunk)
                    if total_size > 0:
                        percent = (downloaded / total_size) * 100
                        print(f"\rProgress: {downloaded:,} / {total_size:,} bytes ({percent:.1f}%)", end='', flush=True)
        
        print()  # New line after progress
        print(f"Downloaded to: {output_path}")
        return True
    except Exception as e:
        print(f"Error downloading file: {e}")
        return False


def clean_xml_with_remove_system_out(input_file: str, output_file: Optional[str] = None) -> Optional[str]:
    """Use remove_system_out.py to clean the XML file."""
    script_path = Path(__file__).parent / "remove_system_out.py"
    
    if not script_path.exists():
        print(f"Warning: remove_system_out.py not found at {script_path}")
        return input_file
    
    if output_file is None:
        output_file = str(Path(input_file).with_suffix('.cleaned.xml'))
    
    print(f"\nCleaning XML with remove_system_out.py...")
    
    try:
        result = subprocess.run(
            [sys.executable, str(script_path), input_file, output_file],
            capture_output=True,
            text=True,
            check=True
        )
        # Only show important output
        for line in result.stdout.split('\n'):
            if 'File size comparison' in line or 'Successfully created' in line or 'Reduction:' in line:
                print(line)
        return output_file
    except subprocess.CalledProcessError as e:
        print(f"Error running remove_system_out.py: {e.stderr}")
        print("Continuing with original file...")
        return input_file
    except Exception as e:
        print(f"Error: {e}")
        print("Continuing with original file...")
        return input_file


def get_test_group(test_name: str, classname: str = "") -> str:
    """Extract test group from test name."""
    # Remove "rhel." prefix from classname if present
    clean_classname = classname.replace('rhel.', '') if classname.startswith('rhel.') else classname
    
    # Build full test identifier
    if clean_classname and test_name:
        full_name = f"{clean_classname}.{test_name}" if clean_classname != test_name.split('.')[0] else test_name
    else:
        full_name = test_name or clean_classname
    
    parts = full_name.split('.')
    
    # Group by first 2-3 parts (e.g., "virsh.migrate_option_mix" or "virsh.migrate.there")
    if len(parts) >= 1:
        if parts[0] == 'virsh' and len(parts) >= 2:
            if len(parts) >= 3 and parts[1] == 'migrate' and parts[2].startswith('there'):
                return '.'.join(parts[:3])  # virsh.migrate.there
            else:
                return '.'.join(parts[:2])  # virsh.migrate_option_mix, virsh.migrate_vm, etc.
        elif parts[0].startswith('migrate') or parts[0].startswith('migration'):
            if len(parts) >= 2:
                return '.'.join(parts[:2])  # migration.migration_with_memory
            else:
                return parts[0]
        elif 'migrate' in parts[0].lower() or 'migration' in parts[0].lower():
            return parts[0]
        else:
            return parts[0] if parts else "unknown"
    
    return full_name if full_name else "unknown"


def parse_test_result(testcase) -> Dict:
    """Parse a testcase element and return result information."""
    name = testcase.get('name', '')
    classname = testcase.get('classname', '')
    time = float(testcase.get('time', 0))
    
    # Determine result
    result = 'PASS'
    if testcase.find('error') is not None:
        result = 'ERROR'
    elif testcase.find('failure') is not None:
        result = 'FAIL'
    elif testcase.find('skipped') is not None:
        result = 'SKIP'
    
    return {
        'name': name,
        'classname': classname,
        'result': result,
        'time': time
    }


def analyze_xml(xml_file: str) -> Dict[str, Dict[str, int]]:
    """Parse XML and return statistics grouped by test group."""
    print(f"\nAnalyzing XML file: {xml_file}")
    
    try:
        tree = ET.parse(xml_file)
        root = tree.getroot()
        
        testcases = root.findall('.//testcase')
        print(f"Found {len(testcases)} test cases")
        
        # Group statistics
        group_stats = defaultdict(lambda: {
            'run': 0,
            'pass': 0,
            'fail': 0,
            'error': 0,
            'skip': 0,
            'total_time': 0.0
        })
        
        # Process each testcase
        for testcase in testcases:
            test_info = parse_test_result(testcase)
            group = get_test_group(test_info['name'], test_info['classname'])
            
            group_stats[group]['run'] += 1
            group_stats[group]['total_time'] += test_info['time']
            
            result = test_info['result']
            if result == 'PASS':
                group_stats[group]['pass'] += 1
            elif result == 'FAIL':
                group_stats[group]['fail'] += 1
            elif result == 'ERROR':
                group_stats[group]['error'] += 1
            elif result == 'SKIP':
                group_stats[group]['skip'] += 1
        
        return dict(group_stats)
    
    except ET.ParseError as e:
        print(f"Error parsing XML file: {e}")
        return {}
    except Exception as e:
        print(f"Error analyzing file: {e}")
        import traceback
        traceback.print_exc()
        return {}


def print_statistics_table(stats: Dict[str, Dict[str, int]]):
    """Print a formatted table with test statistics."""
    if not stats:
        print("No statistics to display.")
        return
    
    sorted_groups = sorted(stats.keys())
    
    # Calculate totals
    totals = {
        'run': 0,
        'pass': 0,
        'fail': 0,
        'error': 0,
        'skip': 0,
        'total_time': 0.0
    }
    
    for group_stats in stats.values():
        for key in totals:
            totals[key] += group_stats.get(key, 0)
    
    # Print header
    print("\n" + "=" * 120)
    print("TEST GROUP STATISTICS")
    print("=" * 120)
    print(f"{'Test Group':<50} {'Run':>6} {'Pass':>6} {'Fail':>6} {'Error':>6} {'Skip':>6} {'Time (s)':>10} {'Pass %':>8}")
    print("-" * 120)
    
    # Print each group
    for group in sorted_groups:
        group_stats = stats[group]
        run = group_stats['run']
        pass_count = group_stats['pass']
        fail = group_stats['fail']
        error = group_stats['error']
        skip = group_stats['skip']
        total_time = group_stats['total_time']
        
        pass_pct = (pass_count / run * 100) if run > 0 else 0
        display_name = group[:48] + ".." if len(group) > 50 else group
        
        print(f"{display_name:<50} {run:>6} {pass_count:>6} {fail:>6} {error:>6} {skip:>6} {total_time:>10.1f} {pass_pct:>7.1f}%")
    
    # Print totals
    print("-" * 120)
    total_pass_pct = (totals['pass'] / totals['run'] * 100) if totals['run'] > 0 else 0
    print(f"{'TOTAL':<50} {totals['run']:>6} {totals['pass']:>6} {totals['fail']:>6} {totals['error']:>6} {totals['skip']:>6} {totals['total_time']:>10.1f} {total_pass_pct:>7.1f}%")
    print("=" * 120)
    
    # Print summary
    executed = totals['run'] - totals['skip']
    failures_including_errors = totals['fail'] + totals['error']
    
    print(f"\nSummary:")
    print(f"  Total tests: {totals['run']}")
    print(f"  Executed: {executed}")
    print(f"  Passed: {totals['pass']} ({total_pass_pct:.1f}%)")
    print(f"  Failed: {totals['fail']}")
    print(f"  Errors: {totals['error']}")
    print(f"  Failed (including errors): {failures_including_errors}")
    print(f"  Skipped: {totals['skip']}")
    print(f"  Total execution time: {totals['total_time']:.1f} seconds ({totals['total_time']/60:.1f} minutes)")


def get_jenkins_results_dir() -> Path:
    """Get or create the jenkins_results directory."""
    script_dir = Path(__file__).parent
    results_dir = script_dir / "jenkins_results"
    results_dir.mkdir(exist_ok=True)
    return results_dir


def sanitize_filename(name: str) -> str:
    """Sanitize a string to be used as a filename."""
    # Replace invalid filename characters with underscores
    sanitized = re.sub(r'[<>:"/\\|?*]', '_', name)
    # Remove any leading/trailing dots or spaces
    sanitized = sanitized.strip('. ')
    return sanitized


def get_saved_xml_path(job_name: str, build_number: int) -> Path:
    """Get the path for saved cleaned XML file."""
    results_dir = get_jenkins_results_dir()
    sanitized_job = sanitize_filename(job_name)
    filename = f"{sanitized_job}_build_{build_number}.xml"
    return results_dir / filename


def download_from_jenkins(job_name: str, build_number: int, artifact_path: str = "result_rhel.xml") -> Optional[str]:
    """Download artifact from Jenkins by constructing the URL from job name and build number."""
    jenkins_url = os.environ.get('JENKINS_URL', 'https://libvirt-rhos-jenkins-product.hosted.upshift.rdu2.redhat.com')
    jenkins_url = jenkins_url.rstrip('/')
    
    from urllib.parse import quote
    download_url = f"{jenkins_url}/job/{quote(job_name, safe='')}/{build_number}/artifact/{quote(artifact_path, safe='')}"
    
    temp_file = tempfile.NamedTemporaryFile(delete=False, suffix='.xml')
    temp_file.close()
    
    print(f"Downloading from Jenkins...")
    print(f"  Job: {job_name}")
    print(f"  Build: {build_number}")
    print(f"  Artifact: {artifact_path}")
    
    username = os.environ.get('JENKINS_USERNAME')
    password = os.environ.get('JENKINS_PASSWORD') or os.environ.get('JENKINS_TOKEN')
    auth = (username, password) if username and password else None
    
    if download_file(download_url, temp_file.name, auth):
        return temp_file.name
    
    return None


def main():
    parser = argparse.ArgumentParser(
        description='Download and analyze Jenkins test result XML files',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Download from Jenkins job (simplest)
  python3 analyze_jenkins_test_results.py libvirt-RHEL-10.2-runtest-aarch64-function-migration 1
  
  # Download specific artifact
  python3 analyze_jenkins_test_results.py libvirt-RHEL-10.2-runtest-aarch64-function-migration 1 result_rhel.xml
  
  # Use direct URL
  python3 analyze_jenkins_test_results.py --url https://jenkins.example.com/job/.../result_rhel.xml
  
  # Use local file
  python3 analyze_jenkins_test_results.py --file result_rhel.xml
  
  # Skip cleaning step
  python3 analyze_jenkins_test_results.py --file result_rhel.xml --no-clean
        """
    )
    
    parser.add_argument('job_name', nargs='?', help='Jenkins job name')
    parser.add_argument('build_number', nargs='?', type=int, help='Build number')
    parser.add_argument('artifact_path', nargs='?', default='result_rhel.xml', help='Artifact path (default: result_rhel.xml)')
    
    parser.add_argument('--url', help='Direct URL to XML file')
    parser.add_argument('--file', help='Local XML file path')
    parser.add_argument('--no-clean', action='store_true', help='Skip cleaning with remove_system_out.py')
    
    args = parser.parse_args()
    
    xml_file = None
    temp_files = []
    
    try:
        # Determine input source
        if args.file:
            xml_file = args.file
            if not os.path.exists(xml_file):
                print(f"Error: File not found: {xml_file}")
                sys.exit(1)
        elif args.url:
            temp_file = tempfile.NamedTemporaryFile(delete=False, suffix='.xml')
            temp_file.close()
            temp_files.append(temp_file.name)
            
            if download_file(args.url, temp_file.name):
                xml_file = temp_file.name
            else:
                print("Error: Failed to download from URL")
                sys.exit(1)
        elif args.job_name and args.build_number:
            # Check if we have a saved cleaned XML file
            saved_xml_path = get_saved_xml_path(args.job_name, args.build_number)
            
            if saved_xml_path.exists() and not args.no_clean:
                print(f"\nUsing saved cleaned XML file: {saved_xml_path}")
                xml_file = str(saved_xml_path)
            else:
                # Download from Jenkins
                downloaded = download_from_jenkins(args.job_name, args.build_number, args.artifact_path)
                if downloaded:
                    xml_file = downloaded
                    temp_files.append(downloaded)
                else:
                    print("Error: Failed to download from Jenkins")
                    sys.exit(1)
                
                # Clean XML if requested
                if not args.no_clean:
                    cleaned_file = clean_xml_with_remove_system_out(xml_file)
                    if cleaned_file and cleaned_file != xml_file:
                        # Save the cleaned file to jenkins_results directory
                        saved_xml_path.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(cleaned_file, saved_xml_path)
                        print(f"\nSaved cleaned XML to: {saved_xml_path}")
                        xml_file = str(saved_xml_path)
                        # Clean up temp cleaned file
                        if cleaned_file.startswith(tempfile.gettempdir()):
                            temp_files.append(cleaned_file)
        else:
            parser.print_help()
            sys.exit(1)
        
        # Clean XML if requested (for --file and --url cases, when no job_name/build_number)
        if not args.no_clean and not (args.job_name and args.build_number):
            if args.file or args.url:
                cleaned_file = clean_xml_with_remove_system_out(xml_file)
                if cleaned_file and cleaned_file != xml_file:
                    xml_file = cleaned_file
                    if cleaned_file.startswith(tempfile.gettempdir()):
                        temp_files.append(cleaned_file)
        
        # Analyze and print statistics
        stats = analyze_xml(xml_file)
        print_statistics_table(stats)
    
    finally:
        # Clean up temp files
        for temp_file in temp_files:
            try:
                if os.path.exists(temp_file):
                    os.unlink(temp_file)
            except Exception:
                pass


if __name__ == "__main__":
    main()

