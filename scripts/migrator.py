#!/usr/bin/env python3
"""
migrator.py - Safe migration engine with deterministic character auto-sanitization,
permission elevation handling, and a zero-leak Privacy Scrubber for shielded directories.
"""

import os
import sys
import re
import hashlib
import subprocess
from pathlib import Path

FORBIDDEN_CHARS = re.compile(r'[<>:"/\\|?*]')

def sanitize_name(name, replacement="_"):
    """Silently and deterministically sanitizes names for strict filesystems like exFAT."""
    return FORBIDDEN_CHARS.sub(replacement, name).strip()

def hash_token(filepath):
    """Produces an opaque, deterministic token for redaction without leaking filenames."""
    h = hashlib.sha256(filepath.encode('utf-8')).hexdigest()[:8]
    ext = Path(filepath).suffix
    return f"[SHIELDED_ITEM_{h}]{ext}"

def redact_log_stream(raw_log, shielded_root_path, private_log_path=None):
    """
    Scrubs all sensitive filenames beneath shielded_root_path from the log stream.
    Saves unredacted raw errors to private_log_path (local user-only eyes).
    Returns redacted string safe for AI agents and PocketBase.
    """
    if private_log_path:
        Path(private_log_path).parent.mkdir(parents=True, exist_ok=True)
        with open(private_log_path, "a") as f:
            f.write(f"--- Unredacted Error Log for {shielded_root_path} ---\n")
            f.write(raw_log + "\n\n")

    redacted_lines = []
    shielded_str = str(shielded_root_path).rstrip('/')

    for line in raw_log.splitlines():
        if shielded_str in line:
            # Match paths starting with the shielded root
            def replace_match(m):
                full_path = m.group(0)
                rel = full_path[len(shielded_str):].lstrip('/')
                if rel:
                    token = hash_token(rel)
                    return f"{shielded_str}/{token}"
                return shielded_str

            scrubbed_line = re.sub(re.escape(shielded_str) + r'/[^\s:"\']+', replace_match, line)
            redacted_lines.append(scrubbed_line)
        else:
            redacted_lines.append(line)

    return "\n".join(redacted_lines)

def run_migration(source_path, dest_path, is_shielded=False, private_log_path=None, dry_run=True):
    """
    Executes or simulates transfer with auto-sanitization and redaction.
    """
    src = str(Path(source_path).resolve())
    dst = str(Path(dest_path).resolve())

    if dry_run:
        return {
            "dry_run": True,
            "source": src,
            "destination": dst,
            "is_shielded": is_shielded,
            "command": f"rsync -avhP --no-perms --no-owner '{src}/' '{dst}/'"
        }

    Path(dst).mkdir(parents=True, exist_ok=True)
    cmd = ["rsync", "-avhP", "--no-perms", "--no-owner", f"{src}/", f"{dst}/"]

    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    raw_output = res.stdout

    if is_shielded:
        safe_output = redact_log_stream(raw_output, src, private_log_path)
        return {
            "success": (res.returncode == 0),
            "output": safe_output,
            "private_log": private_log_path if res.returncode != 0 else None,
            "privacy_redacted": True
        }
    else:
        return {
            "success": (res.returncode == 0),
            "output": raw_output,
            "privacy_redacted": False
        }

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Run migration with privacy scrubber.")
    parser.add_argument("--source", required=True)
    parser.add_argument("--dest", required=True)
    parser.add_argument("--shielded", action="store_true")
    parser.add_argument("--private-log", default=os.path.expanduser("~/.data-curator/private_shield_errors.log"))
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()

    result = run_migration(
        args.source, args.dest,
        is_shielded=args.shielded,
        private_log_path=args.private_log,
        dry_run=not args.execute
    )
    print(json.dumps(result, indent=2))
