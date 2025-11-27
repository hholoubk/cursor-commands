#!/usr/bin/env python3
"""
Script to remove <system-out> content from XML test result files and extract
test results (PASS/ERROR/FAIL/SKIP) from the system-out logs to update the XML structure.
"""

import sys
import os
import re
import xml.etree.ElementTree as ET
from pathlib import Path


def extract_test_result_from_system_out(system_out_text):
    """
    Extract test result information from system-out content.
    
    Returns:
        dict with keys: test_name, result, error_message, time
        or None if no result found
    """
    if not system_out_text:
        return None
    
    lines = system_out_text.split('\n')
    
    # Pattern to match test name: "  (1/1) type_specific.io-github-autotest-libvirt.migration.xml_update.negative.update_interface_mtu:"
    # Format: "2025-11-14 06:35:13,000 avocado.app human            L0129 DEBUG|  (1/1) type_specific.io-github-autotest-libvirt.migration.xml_update.negative.update_interface_mtu:"
    # The colon at the end might be followed by STARTED or nothing
    test_name_pattern = r'^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2},\d{3} .*? DEBUG\|  \(1/1\) (type_specific\.io-github-autotest-libvirt\.[^:\s]+)'
    
    # Pattern to match result: "ERROR: message (time s)" or "PASS (time s)" or "FAIL: message (time s)"
    # Format: "2025-11-14 06:35:13,000 avocado.app human            L0136 DEBUG| ERROR: Could not verify DHCP lease: ... (484.72 s)"
    # Format: "2025-11-14 06:37:42,908 avocado.app human            L0136 DEBUG| PASS (143.86 s)"
    result_patterns = [
        r'^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2},\d{3} .*? DEBUG\| (ERROR): (.+?) \((\d+\.\d+) s\)',
        r'^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2},\d{3} .*? DEBUG\| (FAIL): (.+?) \((\d+\.\d+) s\)',
        r'^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2},\d{3} .*? DEBUG\| (PASS) \((\d+\.\d+) s\)',
        r'^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2},\d{3} .*? DEBUG\| (SKIP): (.+?) \((\d+\.\d+) s\)',
        r'^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2},\d{3} .*? DEBUG\| (WARN): (.+?) \((\d+\.\d+) s\)',
        r'^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2},\d{3} .*? DEBUG\| (CANCEL): (.+?) \((\d+\.\d+) s\)',
        r'^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2},\d{3} .*? DEBUG\| (INTERRUPT): (.+?) \((\d+\.\d+) s\)',
    ]
    
    test_name = None
    result = None
    error_message = None
    time = None
    
    for i, line in enumerate(lines):
        # Look for test name line (prefer lines without "STARTED" as they're closer to results)
        match = re.search(test_name_pattern, line)
        if match:
            # Check if this line doesn't have STARTED (it's the result line, not the start line)
            if 'STARTED' not in line:
                test_name = match.group(1)
                # Look for result in the same line or next few lines
                search_lines = [line] + lines[i + 1:min(i + 5, len(lines))]
                for result_line in search_lines:
                    for pattern in result_patterns:
                        result_match = re.search(pattern, result_line)
                        if result_match:
                            result = result_match.group(1)
                            groups = result_match.groups()
                            # PASS has format: "PASS (time s)" - 2 groups total
                            # ERROR/FAIL have format: "ERROR: message (time s)" - 3 groups total
                            if len(groups) == 2:
                                # PASS format: group(1) = PASS, group(2) = time
                                time = groups[1]
                            elif len(groups) >= 3:
                                # ERROR/FAIL format: group(1) = ERROR/FAIL, group(2) = message, group(3) = time
                                error_message = groups[1]
                                time = groups[2]
                            break
                    if result:
                        break
                if result:
                    break
    
    if test_name and result:
        return {
            'test_name': test_name,
            'result': result,
            'error_message': error_message,
            'time': time
        }
    
    return None


def normalize_test_name_for_matching(system_out_name, testcase_name, testcase_classname):
    """
    Normalize test names for matching.
    
    System-out format: type_specific.io-github-autotest-libvirt.migration.xml_update.negative.update_interface_mtu
    XML format: classname="rhel.migration", name="xml_update.negative.update_interface_mtu"
    
    We match by checking if classname + "." + name matches the end of system-out name
    """
    # Remove "type_specific.io-github-autotest-libvirt." prefix
    normalized_system_out = system_out_name.replace('type_specific.io-github-autotest-libvirt.', '')
    
    # Build expected name from XML
    if testcase_classname:
        # Remove "rhel." prefix if present for matching
        classname_for_match = testcase_classname.replace('rhel.', '') if testcase_classname.startswith('rhel.') else testcase_classname
        expected_name = f"{classname_for_match}.{testcase_name}"
    else:
        expected_name = testcase_name
    
    # Match if system-out name ends with expected name or equals it
    return normalized_system_out.endswith(expected_name) or normalized_system_out == expected_name


def update_testcase_with_result(testcase, result_info):
    """
    Update a testcase element with result information.
    
    Args:
        testcase: XML testcase element
        result_info: dict with result, error_message, time
    """
    result = result_info.get('result')
    error_message = result_info.get('error_message')
    time = result_info.get('time')
    
    # Remove existing result elements
    for elem in list(testcase):
        if elem.tag in ('error', 'failure', 'skipped'):
            testcase.remove(elem)
    
    # Update time attribute if available
    if time:
        testcase.set('time', time)
    
    # Add appropriate result element
    if result == 'ERROR':
        error_elem = ET.SubElement(testcase, 'error')
        error_elem.set('type', 'error')
        if error_message:
            error_elem.set('message', error_message)
            error_elem.text = error_message
    elif result == 'FAIL':
        failure_elem = ET.SubElement(testcase, 'failure')
        failure_elem.set('type', 'failure')
        if error_message:
            failure_elem.set('message', error_message)
            failure_elem.text = error_message
    elif result == 'SKIP':
        skipped_elem = ET.SubElement(testcase, 'skipped')
        skipped_elem.set('type', 'skipped')
        if error_message:
            skipped_elem.set('message', error_message)
    # PASS, WARN, CANCEL, INTERRUPT don't need special elements - they're just successful or informational


def remove_system_out(input_file, output_file=None):
    """
    Remove all <system-out> elements from an XML file and extract test results
    from them to update the XML structure.
    
    Args:
        input_file: Path to input XML file
        output_file: Path to output XML file (default: input_file with '_no_system_out' suffix)
    """
    if not os.path.exists(input_file):
        print(f"Error: File not found: {input_file}")
        return False
    
    if output_file is None:
        # Create output filename by inserting '_no_system_out' before .xml extension
        input_path = Path(input_file)
        output_file = str(input_path.parent / f"{input_path.stem}_no_system_out{input_path.suffix}")
    
    print(f"Reading XML file: {input_file}")
    
    try:
        # Parse the XML file
        tree = ET.parse(input_file)
        root = tree.getroot()
        
        # Get all testcases
        testcases = root.findall('.//testcase')
        print(f"Found {len(testcases)} test cases")
        
        # Build a mapping of testcase to their system-out elements
        testcase_to_system_out = {}
        for testcase in testcases:
            system_out = testcase.find('system-out')
            if system_out is not None and system_out.text:
                testcase_to_system_out[testcase] = system_out.text
        
        print(f"Found {len(testcase_to_system_out)} test cases with system-out content")
        
        # Extract results from system-out and update testcases
        results_extracted = 0
        results_updated = 0
        
        for testcase, system_out_text in testcase_to_system_out.items():
            result_info = extract_test_result_from_system_out(system_out_text)
            if result_info:
                results_extracted += 1
                testcase_name = testcase.get('name', '')
                testcase_classname = testcase.get('classname', '')
                
                # Match test name
                if normalize_test_name_for_matching(
                    result_info['test_name'],
                    testcase_name,
                    testcase_classname
                ):
                    update_testcase_with_result(testcase, result_info)
                    results_updated += 1
                    status_msg = f"{result_info['result']}"
                    if result_info.get('error_message'):
                        status_msg += f" - {result_info['error_message'][:60]}"
                    print(f"  Updated: {testcase_classname}.{testcase_name} -> {status_msg}")
                else:
                    print(f"  Warning: Could not match system-out test '{result_info['test_name']}' to testcase '{testcase_classname}.{testcase_name}'")
        
        print(f"\nExtracted {results_extracted} results from system-out")
        print(f"Updated {results_updated} test cases with results")
        
        # Remove all system-out elements
        def remove_system_out_recursive(element):
            """Recursively remove system-out elements."""
            for child in list(element):
                if child.tag == 'system-out':
                    element.remove(child)
                else:
                    remove_system_out_recursive(child)
        
        remove_system_out_recursive(root)
        print(f"Removed all <system-out> elements")
        
        # Write the modified XML to output file
        print(f"Writing modified XML to: {output_file}")
        tree.write(output_file, encoding='utf-8', xml_declaration=True)
        
        # Get file sizes for comparison
        input_size = os.path.getsize(input_file)
        output_size = os.path.getsize(output_file)
        reduction = input_size - output_size
        reduction_pct = (reduction / input_size * 100) if input_size > 0 else 0
        
        print(f"\nFile size comparison:")
        print(f"  Original: {input_size:,} bytes ({input_size / 1024 / 1024:.2f} MB)")
        print(f"  Modified: {output_size:,} bytes ({output_size / 1024 / 1024:.2f} MB)")
        print(f"  Reduction: {reduction:,} bytes ({reduction / 1024 / 1024:.2f} MB, {reduction_pct:.1f}%)")
        print(f"\nSuccessfully created: {output_file}")
        
        return True
        
    except ET.ParseError as e:
        print(f"Error parsing XML file: {e}")
        return False
    except Exception as e:
        print(f"Error processing file: {e}")
        import traceback
        traceback.print_exc()
        return False


def main():
    """Main function."""
    if len(sys.argv) < 2:
        print("Usage: python3 remove_system_out.py <input_xml_file> [output_xml_file]")
        print("\nExample:")
        print("  python3 remove_system_out.py result_rhel.xml")
        print("  python3 remove_system_out.py result_rhel.xml result_rhel_cleaned.xml")
        sys.exit(1)
    
    input_file = sys.argv[1]
    output_file = sys.argv[2] if len(sys.argv) > 2 else None
    
    success = remove_system_out(input_file, output_file)
    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()
