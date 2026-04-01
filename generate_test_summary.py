#!/usr/bin/env python3
"""
Script to generate a JSON summary from cleaned Jenkins test result XML files.

Usage:
    python3 generate_test_summary.py <job_name> <build_number>
    python3 generate_test_summary.py --file <xml_file_path>
"""

import sys
import os
import json
import xml.etree.ElementTree as ET
from pathlib import Path
from collections import defaultdict
from datetime import datetime
import argparse
import re
from typing import Dict, List, Optional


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
    """Parse a testcase element and return detailed result information."""
    name = testcase.get('name', '')
    classname = testcase.get('classname', '')
    time = float(testcase.get('time', 0))
    
    # Determine result
    result = 'PASS'
    error_msg = None
    failure_msg = None
    skip_reason = None
    
    error_elem = testcase.find('error')
    if error_elem is not None:
        result = 'ERROR'
        error_msg = error_elem.get('message', '')
        error_text = error_elem.text or ''
        if error_text:
            error_msg = f"{error_msg}\n{error_text}" if error_msg else error_text
    
    failure_elem = testcase.find('failure')
    if failure_elem is not None:
        result = 'FAIL'
        failure_msg = failure_elem.get('message', '')
        failure_text = failure_elem.text or ''
        if failure_text:
            failure_msg = f"{failure_msg}\n{failure_text}" if failure_msg else failure_text
    
    skipped_elem = testcase.find('skipped')
    if skipped_elem is not None:
        result = 'SKIP'
        skip_reason = skipped_elem.get('message', '')
        skip_text = skipped_elem.text or ''
        if skip_text:
            skip_reason = f"{skip_reason}\n{skip_text}" if skip_reason else skip_text
    
    return {
        'name': name,
        'classname': classname,
        'full_name': f"{classname}.{name}" if classname and name else (name or classname),
        'result': result,
        'time': time,
        'error_message': error_msg,
        'failure_message': failure_msg,
        'skip_reason': skip_reason
    }


def analyze_xml_to_summary(xml_file: str, job_name: str, build_number: int) -> Dict:
    """Parse XML and return comprehensive summary as dictionary."""
    try:
        tree = ET.parse(xml_file)
        root = tree.getroot()
        
        testcases = root.findall('.//testcase')
        
        # Overall statistics
        totals = {
            'run': 0,
            'pass': 0,
            'fail': 0,
            'error': 0,
            'skip': 0,
            'total_time': 0.0
        }
        
        # Group statistics
        group_stats = defaultdict(lambda: {
            'run': 0,
            'pass': 0,
            'fail': 0,
            'error': 0,
            'skip': 0,
            'total_time': 0.0,
            'tests': []
        })
        
        # Individual test details (only failures/errors)
        failed_tests = []
        error_tests = []
        passed_test_names = []
        
        # Process each testcase
        for testcase in testcases:
            test_info = parse_test_result(testcase)
            group = get_test_group(test_info['name'], test_info['classname'])
            
            # Update totals
            totals['run'] += 1
            totals['total_time'] += test_info['time']
            
            result = test_info['result']
            if result == 'PASS':
                totals['pass'] += 1
                group_stats[group]['pass'] += 1
                # Store passed test name
                passed_test_names.append(test_info['full_name'])
            elif result == 'FAIL':
                totals['fail'] += 1
                group_stats[group]['fail'] += 1
                # Store simplified failed test info
                failed_tests.append({
                    'full_name': test_info['full_name'],
                    'result': result,
                    'failure_message': test_info.get('failure_message', '')
                })
            elif result == 'ERROR':
                totals['error'] += 1
                group_stats[group]['error'] += 1
                # Store simplified error test info
                error_tests.append({
                    'full_name': test_info['full_name'],
                    'result': result,
                    'error_message': test_info.get('error_message', '')
                })
            elif result == 'SKIP':
                totals['skip'] += 1
                group_stats[group]['skip'] += 1
            
            # Update group stats
            group_stats[group]['run'] += 1
            group_stats[group]['total_time'] += test_info['time']
        
        # Calculate percentages
        executed = totals['run'] - totals['skip']
        pass_pct = (totals['pass'] / executed * 100) if executed > 0 else 0
        
        # Extract packages, hosts, and environment info from properties
        packages = {}
        hosts = {}
        environment = {}
        resource_product = None
        resource_version = None
        
        properties_elem = root.find('.//properties')
        if properties_elem is not None:
            for prop in properties_elem.findall('property'):
                name = prop.get('name', '')
                value = prop.get('value', '')
                
                # Extract packages (only installed ones, skip "not installed")
                if name.startswith('package-'):
                    pkg_name = name.replace('package-', '')
                    # Only include if package is installed (not "not installed")
                    if value and value.lower() != 'not installed':
                        packages[pkg_name] = value
                
                # Extract hosts
                if name in ['param-resource_hostname', 'env-CI_RESOURCE_HOSTNAME', 'env-RESOURCE_HOSTNAME']:
                    if value:
                        hosts['resource_hostname'] = value
                elif name in ['param-worker_hostname', 'env-CI_WORKER_HOSTNAME', 'env-WORKER_HOSTNAME']:
                    if value:
                        hosts['worker_hostname'] = value
                elif name == 'env-HOSTNAME':
                    if value:
                        hosts['hostname'] = value
                elif name == 'param-hosts':
                    if value:
                        # Parse the defaultdict string representation to extract the actual dict
                        # Format: "defaultdict(<class 'list'>, {'worker': ['10.6.8.61'], 'resource': ['10.6.8.24']})"
                        # Extract the dictionary part using regex
                        match = re.search(r"\{.*\}", value)
                        if match:
                            try:
                                # Use eval to parse the dict string (safe here as it's from our own XML)
                                hosts_dict = eval(match.group(0))
                                hosts['hosts_info'] = hosts_dict
                            except:
                                # Fallback: keep as string if parsing fails
                                hosts['hosts_info'] = value
                        else:
                            hosts['hosts_info'] = value
                
                # Extract kernel versions (separate for worker and resource in cross-migration)
                if name == 'package-kernel':
                    if value and value.lower() != 'not installed':
                        # This is typically the worker kernel
                        hosts['worker_kernel'] = value
                elif name in ['param-resource_custom_kernel_version', 'env-CI_RESOURCE_CUSTOM_KERNEL_VERSION']:
                    if value:
                        # Resource kernel version
                        hosts['resource_kernel'] = value
                
                # Extract image mode (Package/Image mode)
                if name in ['param-image_mode', 'env-PROVISION_IMAGE_MODE', 'image_mode']:
                    if value:
                        # False = Package Mode, True = Image Mode
                        is_image_mode = str(value).lower() in ['true', '1', 'yes']
                        environment['image_mode'] = is_image_mode
                        environment['mode'] = 'Image Mode' if is_image_mode else 'Package Mode'
                
                # Extract host distros (separate for worker and resource in cross-migration)
                if name == 'env-HOST_DISTRO':
                    if value:
                        # This is the worker host distro
                        hosts['worker_distro'] = value
                        # Also store in environment for backward compatibility
                        environment['host_distro'] = value
                elif name in ['param-resource_version', 'env-PROVISION_RESOURCE_VERSION', 'env-CI_RESOURCE_VERSION', 'env-RESOURCE_VERSION']:
                    if value:
                        # Resource version - store for later construction of distro
                        resource_version = value
                        hosts['resource_version'] = value
                elif name in ['param-resource_product', 'env-PROVISION_RESOURCE_PRODUCT']:
                    if value:
                        # Resource product - store for later construction of distro
                        resource_product = value
                
                # Extract guest distro
                if name == 'param-distro':
                    if value:
                        environment['guest_distro'] = value
                
                # Try to find resource distro from other properties
                # Look for resource-specific distro information
                if 'resource' in name.lower() and 'distro' in name.lower():
                    if value:
                        hosts['resource_distro'] = value
            
            # Construct resource distro from product and version if we have both but no explicit distro
            if 'resource_distro' not in hosts and resource_product and resource_version:
                # Construct basic distro string (e.g., "RHEL-10.1")
                hosts['resource_distro'] = f"{resource_product}-{resource_version}"
        
        # Build summary (simplified format)
        summary = {
            'metadata': {
                'job_name': job_name,
                'build_number': build_number,
                'generated_at': datetime.now().isoformat(),
                'source_file': xml_file
            },
            'summary': {
                'total_tests': totals['run'],
                'executed': executed,
                'passed': totals['pass'],
                'failed': totals['fail'],
                'errors': totals['error'],
                'skipped': totals['skip'],
                'failed_including_errors': totals['fail'] + totals['error'],
                'pass_percentage': round(pass_pct, 2),
                'total_execution_time_seconds': round(totals['total_time'], 2),
                'total_execution_time_minutes': round(totals['total_time'] / 60, 2)
            },
            'failed_tests': failed_tests,
            'error_tests': error_tests,
            'passed_test_names': passed_test_names
        }
        
        # Add packages, hosts, and environment if found
        if packages:
            summary['packages'] = packages
        if hosts:
            summary['hosts'] = hosts
        if environment:
            summary['environment'] = environment
        
        return summary
    
    except ET.ParseError as e:
        print(f"Error parsing XML file: {e}")
        return {}
    except Exception as e:
        print(f"Error analyzing file: {e}")
        import traceback
        traceback.print_exc()
        return {}


def get_jenkins_results_dir() -> Path:
    """Find the jenkins_results directory."""
    script_dir = Path(__file__).parent
    
    # Check in jenkins-tracking subdirectory first (preferred location)
    jenkins_tracking_dir = script_dir / "jenkins-tracking" / "jenkins_results"
    if jenkins_tracking_dir.exists():
        return jenkins_tracking_dir
    
    # Fall back to script_dir/jenkins_results
    results_dir = script_dir / "jenkins_results"
    if results_dir.exists():
        return results_dir
    
    # If neither exists, use the jenkins-tracking location
    return jenkins_tracking_dir


def get_saved_xml_path(job_name: str, build_number: int) -> Path:
    """Get the path for saved cleaned XML file."""
    results_dir = get_jenkins_results_dir()
    sanitized_job = job_name.replace('/', '_').replace('\\', '_')
    filename = f"{sanitized_job}_build_{build_number}.xml"
    return results_dir / filename


def get_summary_path(job_name: str, build_number: int, xml_file_path: Optional[Path] = None) -> Path:
    """Get the path for summary JSON file."""
    # If xml_file_path is provided, save summary in the same directory
    if xml_file_path:
        return xml_file_path.parent / f"{xml_file_path.stem}_summary.json"
    
    # Otherwise use the jenkins_results directory
    results_dir = get_jenkins_results_dir()
    sanitized_job = job_name.replace('/', '_').replace('\\', '_')
    filename = f"{sanitized_job}_build_{build_number}_summary.json"
    return results_dir / filename


def main():
    parser = argparse.ArgumentParser(
        description='Generate JSON summary from cleaned Jenkins test result XML files',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Generate summary from saved XML file
  python3 generate_test_summary.py libvirt-RHEL-10.2-runtest-aarch64-function-migration 3
  
  # Generate summary from specific XML file
  python3 generate_test_summary.py --file jenkins_results/some_file.xml
        """
    )
    
    parser.add_argument('job_name', nargs='?', help='Jenkins job name')
    parser.add_argument('build_number', nargs='?', type=int, help='Build number')
    parser.add_argument('--file', help='Local XML file path')
    
    args = parser.parse_args()
    
    xml_file = None
    job_name = None
    build_number = None
    
    if args.file:
        xml_file = args.file
        if not os.path.exists(xml_file):
            print(f"Error: File not found: {xml_file}")
            sys.exit(1)
        # Try to extract job name and build number from filename
        filename = Path(xml_file).stem
        if '_build_' in filename:
            parts = filename.split('_build_')
            job_name = parts[0]
            try:
                build_number = int(parts[1])
            except ValueError:
                pass
    elif args.job_name and args.build_number:
        saved_xml_path = get_saved_xml_path(args.job_name, args.build_number)
        if saved_xml_path.exists():
            xml_file = str(saved_xml_path)
            job_name = args.job_name
            build_number = args.build_number
        else:
            print(f"Error: XML file not found: {saved_xml_path}")
            print("Please run analyze_jenkins_test_results.py first to download and clean the XML.")
            sys.exit(1)
    else:
        parser.print_help()
        sys.exit(1)
    
    # Generate summary
    print(f"Generating summary from: {xml_file}")
    summary = analyze_xml_to_summary(xml_file, job_name or "unknown", build_number or 0)
    
    if not summary:
        print("Error: Failed to generate summary")
        sys.exit(1)
    
    # Determine output path
    xml_file_path = Path(xml_file) if xml_file else None
    if job_name and build_number:
        output_path = get_summary_path(job_name, build_number, xml_file_path)
    else:
        # Use input filename with _summary.json suffix
        output_path = Path(xml_file).with_suffix('').with_suffix('_summary.json')
    
    # Save JSON summary
    with open(output_path, 'w') as f:
        json.dump(summary, f, indent=2)
    
    print(f"\nSummary saved to: {output_path}")
    print(f"\nSummary:")
    print(f"  Total tests: {summary['summary']['total_tests']}")
    print(f"  Passed: {summary['summary']['passed']} ({summary['summary']['pass_percentage']}%)")
    print(f"  Failed: {summary['summary']['failed']}")
    print(f"  Errors: {summary['summary']['errors']}")
    print(f"  Skipped: {summary['summary']['skipped']}")
    print(f"  Execution time: {summary['summary']['total_execution_time_minutes']:.1f} minutes")
    
    if 'failed_tests' in summary or 'error_tests' in summary:
        failed_count = len(summary.get('failed_tests', []))
        error_count = len(summary.get('error_tests', []))
        print(f"\n  Failed tests: {failed_count}")
        print(f"  Error tests: {error_count}")


if __name__ == "__main__":
    main()

