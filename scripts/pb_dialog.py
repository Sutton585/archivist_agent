#!/usr/bin/env python3
"""
pb_dialog.py - Fast CLI tool for agents to mirror conversation turns into PocketBase `dialogs`.
Logs both human directives and agent rationales as durable Markdown records.
"""

import sys
import json
import argparse
from datetime import datetime
import urllib.request
import urllib.error

def record_dialog(pb_url, speaker, topic, content, extracted_rules=None, auth_token=None):
    url = f"{pb_url.rstrip('/')}/api/collections/dialogs/records"
    payload = {
        "speaker": speaker,
        "topic": topic,
        "content": content,
        "extracted_rules": extracted_rules or {},
        "timestamp": datetime.utcnow().isoformat() + "Z"
    }

    data = json.dumps(payload).encode('utf-8')
    req = urllib.request.Request(url, data=data, headers={'Content-Type': 'application/json'})
    if auth_token:
        req.add_header('Authorization', auth_token)

    try:
        with urllib.request.urlopen(req) as resp:
            record = json.loads(resp.read().decode('utf-8'))
            print(f"[+] Dialog recorded successfully. ID: {record.get('id')}")
            return record.get('id')
    except urllib.error.HTTPError as e:
        print(f"[-] Failed to record dialog: {e.read().decode('utf-8')}", file=sys.stderr)
        return None

def main():
    parser = argparse.ArgumentParser(description="Record a conversational turn to PocketBase dialogs collection.")
    parser.add_argument("--speaker", required=True, choices=["user", "agent"], help="Speaker identity")
    parser.add_argument("--topic", required=True, help="Short summary of discussion topic")
    parser.add_argument("--content", required=True, help="Full text / Markdown content")
    parser.add_argument("--rules", default=None, help="Optional JSON string of extracted rules")
    parser.add_argument("--pb-url", default="http://localhost:8090", help="PocketBase URL")
    parser.add_argument("--auth", default=None, help="PocketBase Auth Token")
    args = parser.parse_args()

    rules_dict = {}
    if args.rules:
        try:
            rules_dict = json.loads(args.rules)
        except json.JSONDecodeError:
            print("[-] Warning: Failed to parse --rules JSON, saving as empty.", file=sys.stderr)

    record_dialog(args.pb_url, args.speaker, args.topic, args.content, rules_dict, args.auth)

if __name__ == "__main__":
    main()
