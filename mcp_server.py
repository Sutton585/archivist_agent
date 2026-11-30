#!/usr/bin/env python3
"""
mcp_server.py - Native Model Context Protocol (MCP) server for Data Curator.
Supports multi-drive intake under /targets/<name>, anchors records to partition UUID + relative_path,
tracks migration execution status (pending, in_progress, checksum_verified, completed),
enforces Privacy Shielding for sensitive folders, and scrubs errors via a Privacy Redaction Pipeline.
"""

import sys
import os
import json
import hashlib
import subprocess
import urllib.request
import urllib.error
from datetime import datetime
from pathlib import Path

# Import local migrator
sys.path.append(str(Path(__file__).parent / "scripts"))
try:
    from migrator import run_migration
except ImportError:
    run_migration = None

PB_DEFAULT_URL = os.environ.get("POCKETBASE_URL", "http://localhost:8090")
PRIVATE_LOG_PATH = os.environ.get("DATA_CURATOR_PRIVATE_LOG", os.path.expanduser("~/.data-curator/private_shield_errors.log"))

def pb_request(endpoint, method="GET", payload=None):
    url = f"{PB_DEFAULT_URL.rstrip('/')}{endpoint}"
    data = json.dumps(payload).encode('utf-8') if payload else None
    headers = {'Content-Type': 'application/json'}
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req) as resp:
            return json.loads(resp.read().decode('utf-8'))
    except urllib.error.HTTPError as e:
        return {"error": e.read().decode('utf-8'), "status": e.code}
    except Exception as e:
        return {"error": str(e)}

def get_drive_uuid_and_info(target_path):
    resolved = Path(target_path).resolve()
    info = {"path": str(resolved), "uuid": None, "filesystem": "unknown", "label": resolved.name}
    if sys.platform.startswith("linux"):
        try:
            cmd = ["findmnt", "-n", "-o", "UUID,FSTYPE,LABEL", "-T", str(resolved)]
            out = subprocess.check_output(cmd, text=True).strip()
            if out:
                parts = out.split()
                if len(parts) >= 1 and parts[0] != "":
                    info["uuid"] = parts[0]
                if len(parts) >= 2:
                    info["filesystem"] = parts[1]
                if len(parts) >= 3:
                    info["label"] = parts[2]
        except Exception:
            pass

    try:
        statvfs = os.statvfs(str(resolved))
        info["total_gb"] = round((statvfs.f_frsize * statvfs.f_blocks) / (1024**3), 2)
        info["available_gb"] = round((statvfs.f_frsize * statvfs.f_bavail) / (1024**3), 2)
    except Exception:
        pass

    if not info["uuid"]:
        info["uuid"] = f"synthetic-{hash(str(resolved)) & 0xffffffff:x}"
    return info

# --- Tool Implementations ---

def tool_record_dialog(speaker, topic, content, extracted_rules=None):
    payload = {
        "speaker": speaker,
        "topic": topic,
        "content": content,
        "extracted_rules": extracted_rules or {},
        "timestamp": datetime.utcnow().isoformat() + "Z"
    }
    return pb_request("/api/collections/dialogs/records", method="POST", payload=payload)

def tool_add_privacy_rule(pattern, match_type="folder_contains", reason="User privacy directive"):
    payload = {
        "pattern": pattern.strip().lower(),
        "match_type": match_type,
        "reason": reason
    }
    return pb_request("/api/collections/privacy_rules/records", method="POST", payload=payload)

def tool_list_privacy_rules():
    return pb_request("/api/collections/privacy_rules/records")

def tool_inspect_targets(targets_root="/targets"):
    root = Path(targets_root).resolve()
    if not root.exists():
        return {"error": f"Targets root directory '{targets_root}' does not exist."}

    discovered = []
    with os.scandir(root) as it:
        for entry in it:
            if entry.is_dir(follow_symlinks=False):
                info = get_drive_uuid_and_info(entry.path)
                existing = pb_request(f"/api/collections/storage_drives/records?filter=(uuid='{info['uuid']}')")
                items = existing.get("items", []) if isinstance(existing, dict) else []
                
                status_note = "new_drive_discovered"
                if items:
                    prior = items[0]
                    if prior.get("last_seen_mount") != str(entry.path):
                        status_note = f"remounted (previously at {prior.get('last_seen_mount')})"
                    else:
                        status_note = "known_drive_online"

                payload = {
                    "uuid": info["uuid"],
                    "name": info["label"],
                    "filesystem": info["filesystem"],
                    "total_gb": info.get("total_gb", 0),
                    "available_gb": info.get("available_gb", 0),
                    "last_seen_mount": str(entry.path),
                    "status": "online"
                }
                
                if items:
                    rec_id = items[0]["id"]
                    pb_request(f"/api/collections/storage_drives/records/{rec_id}", method="PATCH", payload=payload)
                else:
                    pb_request("/api/collections/storage_drives/records", method="POST", payload=payload)

                discovered.append({
                    "mount": str(entry.path),
                    "uuid": info["uuid"],
                    "label": info["label"],
                    "filesystem": info["filesystem"],
                    "available_gb": info.get("available_gb", 0),
                    "sync_status": status_note
                })

    return {"targets_found": len(discovered), "drives": discovered}

def tool_propose_labels(directory_id, proposed_labels, confidence, rationale, dialog_id=None):
    payload = {
        "proposed_labels": proposed_labels,
        "confidence": float(confidence),
        "ai_rationale": rationale,
        "status": "proposed"
    }
    if dialog_id:
        payload["citation_ledger+"] = [dialog_id]
    return pb_request(f"/api/collections/directories/records/{directory_id}", method="PATCH", payload=payload)

def tool_confirm_labels(directory_id, confirmed_labels, operation_type="copy"):
    payload = {
        "confirmed_labels": confirmed_labels,
        "status": "confirmed",
        "operation_type": operation_type,
        "migration_status": "pending"
    }
    return pb_request(f"/api/collections/directories/records/{directory_id}", method="PATCH", payload=payload)

def tool_remap_paths(target_mount_point):
    script_path = Path(__file__).parent / "scripts" / "remapper.py"
    try:
        out = subprocess.check_output([
            sys.executable, str(script_path),
            "--target-mount", target_mount_point,
            "--pb-url", PB_DEFAULT_URL
        ], text=True)
        return {"output": out}
    except subprocess.CalledProcessError as e:
        return {"error": str(e), "output": e.output}

def tool_execute_migration(directory_id, dry_run=True):
    rec = pb_request(f"/api/collections/directories/records/{directory_id}")
    if "error" in rec:
        return rec

    src = rec.get("initial_path")
    dst = rec.get("proposed_path")
    is_shielded = rec.get("privacy_shielded", False)

    if not src or not dst:
        return {"error": "Record missing initial_path or proposed_path."}

    if not run_migration:
        return {"error": "migrator module not found in scripts."}

    if dry_run:
        return run_migration(src, dst, is_shielded=is_shielded, dry_run=True)

    # Live execution with privacy protection
    pb_request(f"/api/collections/directories/records/{directory_id}", method="PATCH", payload={"migration_status": "in_progress"})
    
    result = run_migration(
        src, dst,
        is_shielded=is_shielded,
        private_log_path=PRIVATE_LOG_PATH,
        dry_run=False
    )

    if result.get("success"):
        pb_request(f"/api/collections/directories/records/{directory_id}", method="PATCH", payload={
            "migration_status": "completed",
            "execution_timestamp": datetime.utcnow().isoformat() + "Z"
        })
    else:
        pb_request(f"/api/collections/directories/records/{directory_id}", method="PATCH", payload={
            "migration_status": "failed",
            "error_log": result.get("output", "Execution failed")
        })

    return result

# --- MCP Tool Specifications ---

TOOLS = [
    {
        "name": "record_dialog",
        "description": "Record a conversational turn (from user or agent) into PocketBase dialogs as an authoritative audit citation.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "speaker": {"type": "string", "enum": ["user", "agent"]},
                "topic": {"type": "string", "description": "Short summary of discussion topic"},
                "content": {"type": "string", "description": "Markdown content / statements"},
                "extracted_rules": {"type": "object", "description": "Optional normalized rules JSON"}
            },
            "required": ["speaker", "topic", "content"]
        }
    },
    {
        "name": "add_privacy_rule",
        "description": "Registers an off-limits keyword or pattern (e.g. 'sunk', 'taxes', 'medical'). The crawler will completely skip inspecting any files inside matching directories.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "pattern": {"type": "string", "description": "Keyword or folder name substring to shield"},
                "match_type": {"type": "string", "enum": ["folder_contains", "path_exact", "regex"], "default": "folder_contains"},
                "reason": {"type": "string", "default": "User privacy directive"}
            },
            "required": ["pattern"]
        }
    },
    {
        "name": "list_privacy_rules",
        "description": "Lists all active privacy shielding rules.",
        "inputSchema": {
            "type": "object",
            "properties": {}
        }
    },
    {
        "name": "inspect_targets",
        "description": "Inspects all mounted storage drives under a base targets folder (e.g. /targets/). Captures partition UUIDs, detects drive re-mounts or path shifts, and registers drives into PocketBase.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "targets_root": {"type": "string", "default": "/targets", "description": "Container root directory containing mounted target storage drives"}
            }
        }
    },
    {
        "name": "propose_labels",
        "description": "Propose labels for a directory with a confidence score and explanation, citing a dialog record ID.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "directory_id": {"type": "string"},
                "proposed_labels": {"type": "array", "items": {"type": "string"}},
                "confidence": {"type": "number"},
                "rationale": {"type": "string"},
                "dialog_id": {"type": "string"}
            },
            "required": ["directory_id", "proposed_labels", "confidence", "rationale"]
        }
    },
    {
        "name": "confirm_labels",
        "description": "Promotes proposed labels to confirmed status upon human approval and sets operation type (copy, move, rename).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "directory_id": {"type": "string"},
                "confirmed_labels": {"type": "array", "items": {"type": "string"}},
                "operation_type": {"type": "string", "enum": ["copy", "move", "rename"], "default": "copy"}
            },
            "required": ["directory_id", "confirmed_labels"]
        }
    },
    {
        "name": "remap_paths",
        "description": "Programmatically computes proposed_path from confirmed labels and generates a dry-run migration script.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "target_mount_point": {"type": "string", "description": "Target drive base path (e.g. /targets/zuko)"}
            },
            "required": ["target_mount_point"]
        }
    },
    {
        "name": "execute_migration",
        "description": "Executes or tests (dry_run) the actual copy/move/rename operation for a confirmed directory with automatic Privacy Redaction for shielded folders.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "directory_id": {"type": "string"},
                "dry_run": {"type": "boolean", "default": True, "description": "If true, simulates the command without touching files."}
            },
            "required": ["directory_id"]
        }
    }
]

# --- Stdio JSON-RPC Loop ---

def main():
    while True:
        line = sys.stdin.readline()
        if not line:
            break
        try:
            req = json.loads(line)
        except json.JSONDecodeError:
            continue

        req_id = req.get("id")
        method = req.get("method")
        params = req.get("params", {})

        if method == "initialize":
            res = {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "data-curator-mcp", "version": "1.0.0"}
                }
            }
        elif method == "tools/list":
            res = {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"tools": TOOLS}
            }
        elif method == "tools/call":
            tool_name = params.get("name")
            args = params.get("arguments", {})
            try:
                if tool_name == "record_dialog":
                    result = tool_record_dialog(**args)
                elif tool_name == "add_privacy_rule":
                    result = tool_add_privacy_rule(**args)
                elif tool_name == "list_privacy_rules":
                    result = tool_list_privacy_rules(**args)
                elif tool_name == "inspect_targets":
                    result = tool_inspect_targets(**args)
                elif tool_name == "propose_labels":
                    result = tool_propose_labels(**args)
                elif tool_name == "confirm_labels":
                    result = tool_confirm_labels(**args)
                elif tool_name == "remap_paths":
                    result = tool_remap_paths(**args)
                elif tool_name == "execute_migration":
                    result = tool_execute_migration(**args)
                else:
                    result = {"error": f"Unknown tool: {tool_name}"}
                res = {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {"content": [{"type": "text", "text": json.dumps(result, indent=2)}]}
                }
            except Exception as e:
                res = {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32000, "message": str(e)}
                }
        else:
            res = {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32601, "message": f"Method {method} not found"}
            }

        sys.stdout.write(json.dumps(res) + "\n")
        sys.stdout.flush()

if __name__ == "__main__":
    main()
