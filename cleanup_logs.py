#!/usr/bin/env python3
"""
Script to clean up old log files.
Keeps only the most recent N log files and removes older ones.
Supports multiple log patterns (beaker_jobs*.log, host_logs/*.log, etc.)
"""

import os
import glob
import logging
from datetime import datetime

def get_script_dir():
    """Get the directory where this script is located."""
    return os.path.dirname(os.path.abspath(__file__))

def find_log_files():
    """Find all log files in the script's directory and subdirectories."""
    script_dir = get_script_dir()
    log_patterns = [
        "beaker_jobs*.log",
        "host_logs/*.log",
        "host_commands.log",
        "*.log"
    ]
    
    log_files = []
    for pattern in log_patterns:
        # Search in script directory
        full_pattern = os.path.join(script_dir, pattern)
        found = glob.glob(full_pattern)
        log_files.extend(found)
    
    # Remove duplicates and filter out non-existent files
    log_files = list(set([f for f in log_files if os.path.isfile(f)]))
    return log_files

def cleanup_logs(keep_count=10):
    """Clean up old log files, keeping only the most recent ones."""
    log_files = find_log_files()
    
    if len(log_files) <= keep_count:
        print(f"Found {len(log_files)} log files, keeping all (limit: {keep_count})")
        return
    
    # Sort by modification time (newest first)
    log_files.sort(key=os.path.getmtime, reverse=True)
    
    # Keep the most recent files
    files_to_keep = log_files[:keep_count]
    files_to_remove = log_files[keep_count:]
    
    print(f"Found {len(log_files)} log files")
    print(f"Keeping {len(files_to_keep)} most recent files")
    print(f"Removing {len(files_to_remove)} older files")
    
    for file_path in files_to_remove:
        try:
            os.remove(file_path)
            print(f"Removed: {file_path}")
        except Exception as e:
            print(f"Error removing {file_path}: {e}")
    
    print("Cleanup completed")

def list_logs():
    """List all log files with their modification times."""
    log_files = find_log_files()
    
    if not log_files:
        print("No log files found")
        return
    
    # Sort by modification time (newest first)
    log_files.sort(key=os.path.getmtime, reverse=True)
    
    print(f"Found {len(log_files)} log files:")
    print("-" * 60)
    print(f"{'Filename':<35} {'Size':<10} {'Modified':<20}")
    print("-" * 60)
    
    for file_path in log_files:
        stat = os.stat(file_path)
        size = stat.st_size
        modified = datetime.fromtimestamp(stat.st_mtime).strftime('%Y-%m-%d %H:%M:%S')
        filename = os.path.basename(file_path)
        print(f"{filename:<35} {size:<10} {modified:<20}")

def main():
    """Main function."""
    import sys
    
    if len(sys.argv) > 1:
        if sys.argv[1] == "list":
            list_logs()
        elif sys.argv[1] == "cleanup":
            keep_count = int(sys.argv[2]) if len(sys.argv) > 2 else 10
            cleanup_logs(keep_count)
        else:
            print("Usage: python3 cleanup_logs.py [list|cleanup [keep_count]]")
    else:
        print("Log Cleanup Tool")
        print("===============")
        print("Usage:")
        print("  python3 cleanup_logs.py list                    - List all log files")
        print("  python3 cleanup_logs.py cleanup [keep_count]    - Clean up old logs (default: keep 10)")
        print()
        list_logs()

if __name__ == "__main__":
    main()
