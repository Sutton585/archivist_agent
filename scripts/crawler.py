#!/usr/bin/env python3
"""
crawler.py - Scans a storage target and populates PocketBase `directories` collection.
Supports Privacy Shielding: completely skips inspecting files in folders matching privacy rules.
Anchors records by [drive_uuid + relative_path] so records remain durable across mount shifts.
"""

import os
import sys
import json
import argparse
import subprocess
from pathlib import Path
from collections import Counter
import urllib.request
import urllib.error

def format_size(size_bytes):
    for unit in ['B', 'KB', 'MB', 'GB', 'TB']:
        if size_bytes < 1024.0:
            return f"{size_bytes:.2f} {unit}"
        size_bytes /= 1024.0
    return f"{size_bytes:.2f} PB"

def get_drive_uuid(target_path):
    resolved = Path(target_path).resolve()
    if sys.platform.startswith("linux"):
        try:
            cmd = ["findmnt", "-n", "-o", "UUID", "-T", str(resolved)]
            out = subprocess.check_output(cmd, text=True).strip()
            if out:
                return out
        except Exception:
            pass
    return f"vol-{hash(str(resolved)) & 0xffffffff:x}"

def fetch_privacy_rules(pb_url, auth_token=None):
    url = f"{pb_url.rstrip('/')}/api/collections/privacy_rules/records"
    req = urllib.request.Request(url, headers={'Content-Type': 'application/json'})
    if auth_token:
        req.add_header('Authorization', auth_token)
    try:
        with urllib.request.urlopen(req) as resp:
            data = json.loads(resp.read().decode('utf-8'))
            return [r.get("pattern", "").lower() for r in data.get("items", []) if r.get("pattern")]
    except Exception:
        return []

def calculate_opaque_size(dir_path):
    """Calculates total size of shielded folder without reading or logging filenames."""
    total = 0
    try:
        for root, _, files in os.walk(dir_path):
            for f in files:
                try:
                    total += os.path.getsize(os.path.join(root, f))
                except OSError:
                    pass
    except OSError:
        pass
    return total

def inspect_directory(dir_path, sample_limit=5):
    total_size = 0
    file_count = 0
    extensions = Counter()
    all_files = []
    immediate_subdirs = []

    try:
        with os.scandir(dir_path) as it:
            for entry in it:
                try:
                    if entry.is_dir(follow_symlinks=False):
                        if not entry.name.startswith('.'):
                            immediate_subdirs.append(entry.name)
                    elif entry.is_file(follow_symlinks=False):
                        stat = entry.stat()
                        total_size += stat.st_size
                        file_count += 1
                        ext = Path(entry.name).suffix.lower() or 'no_ext'
                        extensions[ext] += 1
                        all_files.append({"name": entry.name, "size_bytes": stat.st_size})
                except (PermissionError, FileNotFoundError):
                    continue
    except (PermissionError, FileNotFoundError):
        return None

    all_files.sort(key=lambda x: x["size_bytes"], reverse=True)
    largest_files = [
        {"name": f["name"], "size": format_size(f["size_bytes"])}
        for f in all_files[:sample_limit]
    ]

    return {
        "size_bytes": total_size,
        "size_human": format_size(total_size),
        "file_count": file_count,
        "sample_contents": {
            "top_extensions": dict(extensions.most_common(10)),
            "largest_files": largest_files,
            "subdirs": immediate_subdirs[:10]
        }
    }

def push_to_pocketbase(pb_url, payload, auth_token=None):
    url = f"{pb_url.rstrip('/')}/api/collections/directories/records"
    data = json.dumps(payload).encode('utf-8')
    req = urllib.request.Request(url, data=data, headers={'Content-Type': 'application/json'})
    if auth_token:
        req.add_header('Authorization', auth_token)

    try:
        with urllib.request.urlopen(req) as resp:
            return json.loads(resp.read().decode('utf-8'))
    except urllib.error.HTTPError as e:
        print(f"Failed to post {payload.get('relative_path')}: {e.read().decode('utf-8')}", file=sys.stderr)
        return None

def main():
    parser = argparse.ArgumentParser(description="Crawl storage drive and index into PocketBase.")
    parser.add_argument("--path", required=True, help="Target path to crawl (e.g. /targets/aang)")
    parser.add_argument("--uuid", default=None, help="Optional manual partition UUID override")
    parser.add_argument("--shield-keywords", default="", help="Comma-separated list of off-limits privacy keywords")
    parser.add_argument("--pb-url", default="http://localhost:8090", help="PocketBase base URL")
    parser.add_argument("--auth", default=None, help="PocketBase admin/user auth token")
    parser.add_argument("--max-depth", type=int, default=3, help="Max directory depth to index")
    args = parser.parse_args()

    root_path = Path(args.path).resolve()
    drive_uuid = args.uuid or get_drive_uuid(root_path)
    
    # Collect privacy shield patterns (CLI + PocketBase database rules)
    shield_patterns = [p.strip().lower() for p in args.shield_keywords.split(",") if p.strip()]
    db_rules = fetch_privacy_rules(args.pb_url, args.auth)
    shield_patterns.extend(db_rules)
    if shield_patterns:
        print(f"[*] Privacy Shield active for patterns: {shield_patterns}")

    print(f"[*] Crawling target {root_path} (Partition UUID: {drive_uuid}) up to depth {args.max_depth}...")

    indexed = 0
    for root, dirs, _ in os.walk(root_path):
        current_rel = Path(root).relative_to(root_path)
        current_depth = len(current_rel.parts)
        folder_name = Path(root).name.lower()

        # Check Privacy Shield
        is_shielded = any(pat in folder_name for pat in shield_patterns)
        if is_shielded:
            dirs.clear() # STOP recursion! Do not inspect subfolders!
            opaque_bytes = calculate_opaque_size(root)
            relative_path_str = "/" + str(current_rel).lstrip("./")

            payload = {
                "drive_uuid": drive_uuid,
                "relative_path": relative_path_str,
                "initial_path": str(root),
                "current_mount_hint": str(root_path),
                "size_bytes": opaque_bytes,
                "size_human": format_size(opaque_bytes),
                "file_count": 0, # Hidden
                "privacy_shielded": True,
                "sample_contents": {"status": "SHIELDED", "reason": "Matched user privacy directive. Zero filenames read."},
                "status": "confirmed"
            }
            push_to_pocketbase(args.pb_url, payload, args.auth)
            indexed += 1
            print(f"[!] Shielded private folder (no files inspected): {relative_path_str} ({format_size(opaque_bytes)})")
            continue

        if current_depth > args.max_depth:
            dirs.clear()
            continue

        info = inspect_directory(root)
        if not info or info["file_count"] == 0:
            continue

        relative_path_str = "/" + str(current_rel).lstrip("./")
        if relative_path_str == "/.":
            relative_path_str = "/"

        payload = {
            "drive_uuid": drive_uuid,
            "relative_path": relative_path_str,
            "initial_path": str(root),
            "current_mount_hint": str(root_path),
            "size_bytes": info["size_bytes"],
            "size_human": info["size_human"],
            "file_count": info["file_count"],
            "privacy_shielded": False,
            "sample_contents": info["sample_contents"],
            "status": "scanned"
        }

        res = push_to_pocketbase(args.pb_url, payload, args.auth)
        if res:
            indexed += 1
            if indexed % 25 == 0:
                print(f"[*] Indexed {indexed} directories...")

    print(f"[+] Complete. Total directories indexed for UUID {drive_uuid}: {indexed}")

if __name__ == "__main__":
    main()
