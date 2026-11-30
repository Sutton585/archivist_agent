#!/usr/bin/env python3
"""
remapper.py - Generates proposed_path for confirmed directories based on target migration schema.
Validates path safety (stripping forbidden characters for exFAT/FAT targets) and outputs a dry-run migration script.
"""

import sys
import re
import json
import argparse
import urllib.request
import urllib.error

FORBIDDEN_CHARS_PATTERN = re.compile(r'[<>:"/\\|?*]')

def sanitize_filename(name, replacement="_"):
    return FORBIDDEN_CHARS_PATTERN.sub(replacement, name).strip()

def fetch_confirmed_directories(pb_url, auth_token=None):
    url = f"{pb_url.rstrip('/')}/api/collections/directories/records?filter=(status='confirmed')&perPage=500&expand=confirmed_labels"
    req = urllib.request.Request(url, headers={'Content-Type': 'application/json'})
    if auth_token:
        req.add_header('Authorization', auth_token)

    try:
        with urllib.request.urlopen(req) as resp:
            data = json.loads(resp.read().decode('utf-8'))
            return data.get("items", [])
    except urllib.error.HTTPError as e:
        print(f"Error fetching confirmed records: {e.read().decode('utf-8')}", file=sys.stderr)
        return []

def update_proposed_path(pb_url, record_id, proposed_path, auth_token=None):
    url = f"{pb_url.rstrip('/')}/api/collections/directories/records/{record_id}"
    payload = json.dumps({"proposed_path": proposed_path, "status": "schema_mapped"}).encode('utf-8')
    req = urllib.request.Request(url, data=payload, headers={'Content-Type': 'application/json'}, method='PATCH')
    if auth_token:
        req.add_header('Authorization', auth_token)

    try:
        with urllib.request.urlopen(req) as resp:
            return True
    except urllib.error.HTTPError as e:
        print(f"Error updating record {record_id}: {e}", file=sys.stderr)
        return False

def main():
    parser = argparse.ArgumentParser(description="Programmatically map initial_path to proposed_path based on confirmed labels.")
    parser.add_argument("--pb-url", default="http://localhost:8090", help="PocketBase URL")
    parser.add_argument("--target-mount", required=True, help="Base target mount point (e.g. /mnt/zuko or /mnt/aang)")
    parser.add_argument("--dry-run-script", default="migration_dry_run.sh", help="Path to write the shell migration script")
    parser.add_argument("--auth", default=None, help="PocketBase Auth Token")
    args = parser.parse_args()

    records = fetch_confirmed_directories(args.pb_url, args.auth)
    print(f"[*] Found {len(records)} confirmed directories ready for schema remapping.")

    commands = ["#!/bin/bash", "# Auto-generated Migration Plan", "set -e\n"]

    for rec in records:
        initial = rec["initial_path"]
        folder_name = sanitize_filename(initial.split("/")[-1])
        
        # Check expanded confirmed labels for destination template
        expanded_labels = rec.get("expand", {}).get("confirmed_labels", [])
        if expanded_labels and expanded_labels[0].get("target_subpath_template"):
            subpath = expanded_labels[0]["target_subpath_template"].strip("/")
            proposed = f"{args.target_mount.rstrip('/')}/{subpath}/{folder_name}"
        else:
            proposed = f"{args.target_mount.rstrip('/')}/Organized_Archive/{folder_name}"

        # Update PocketBase record
        update_proposed_path(args.pb_url, rec["id"], proposed, args.auth)
        
        # Add to shell script
        commands.append(f'mkdir -p "{proposed.rsplit("/", 1)[0]}"')
        commands.append(f'rsync -avhP --no-perms --no-owner "{initial}/" "{proposed}/"\n')

    with open(args.dry_run_script, "w") as f:
        f.write("\n".join(commands))

    print(f"[+] Complete. Remapped {len(records)} paths. Migration plan script written to: {args.dry_run_script}")

if __name__ == "__main__":
    main()
