# Data Curator

A universal, human-in-the-loop framework for auditing, categorizing, deduplicating, and reorganizing messy, multi-terabyte storage volumes across heterogeneous drives into a clean, verified target schema.

---

## 1. Core Architecture

```
                                      Human User
                                          │
                     (Chat: memories, context, privacy directives)
                                          │
                                          ▼
                                   AI Coding Agent
                            (Antigravity / MCP Client)
                                          │
                   ┌──────────────────────┴──────────────────────┐
                   │                                             │
      (Mirrors Dialogs & Citations)               (Inspects, Scans & Remaps)
                   ▼                                             ▼
       ┌────────────────────────┐                   ┌────────────────────────┐
       │      PocketBase        │                   │     Storage Targets    │
       │  (Embedded SQLite DB)  │◄──(crawler.py)────│  (/targets/<name>...)  │
       │                        │                   └────────────────────────┘
       │  • dialogs             │                                │
       │  • privacy_rules       │                                │
       │  • storage_drives      │                                │
       │  • labels (taxonomies) │                                ▼
       │  • directories         │                   (migrator.py / dry-run)
       │  • files               │                                │
       │  • migration_plans     │                                ▼
       └────────────────────────┘                   ┌────────────────────────┐
                   ▲                                │ Clean Organized Media  │
                   │                                │ (Target Drive Schema)  │
       ┌────────────────────────┐                   └────────────────────────┘
       │     Data Curator MCP   │
       │   (mcp_server.py)      │
       └────────────────────────┘
```

---

## 2. Key Capabilities

### A. The Three-State Progression Model
Every drive, directory, and proposed action progresses through three deterministic phases:
1. **Initial / Discovered State:** Raw hardware fingerprinting (partition UUID, filesystem), `initial_path` logging, directory size calculations, and sample content extraction.
2. **Deliberation & Proposal State:** Human memories and directives recorded to `dialogs`; AI proposes labels (`proposed_labels`), assigns a confidence score (0.0–1.0), and formulates an `ai_rationale`.
3. **Confirmed Desired State:** The user explicitly approves labels (`confirmed_labels`) and validates the target schema; `proposed_path` is programmatically generated and executed via a verified dry-run.

### B. Multi-Target Intake & Hardware Anchoring
- **Mount Pattern:** Mount any number of source or target drives under `/targets/<drive_name>` in `docker-compose.yml`.
- **Hardware Anchoring:** Transient mount points (`/dev/sda`, `/Volumes/Untitled`) are never used as primary keys. Directory records are anchored by `[drive_uuid + relative_path]`. If a drive is moved to another port or machine, the system identifies it by UUID and avoids duplicate cataloging.

### C. Zero-Leak Privacy Shield
- **Proactive Boundary:** Before crawling, users can designate keywords or paths (e.g. `taxes`, `personal`, `medical`) as shielded.
- **Opaque Black Box:** When the crawler encounters a shielded folder, recursion stops immediately. No filenames, extensions, or previews are ever read or sent to an LLM. Only the aggregate byte size is recorded for capacity planning.
- **Privacy Scrubber:** If transfer errors occur during migration of shielded data, filenames in the error stream are automatically tokenized (`[SHIELDED_ITEM_8f12a3bc].ext`) before logging. Raw unmasked errors are saved strictly to a local, user-only file (`~/.data-curator/private_shield_errors.log`).

### D. Durable Conversational Mirroring
Every conversational turn (both human guidance and agent proposals) is mirrored into the `dialogs` collection. Any categorization decision MUST link the corresponding `dialog_id` into the record's `citation_ledger`, creating an immutable audit trail.

---

## 3. Directory Layout

```text
projects/data-curator/
├── docker-compose.yml              # PocketBase service definition
├── mcp_server.py                   # Native Model Context Protocol (MCP) server
├── pb_migrations/
│   └── 1700000000_schema.js        # Schema for dialogs, labels, drives, directories
├── .agents/
│   └── skills/
│       └── data-curator/
│           └── SKILL.md            # Agent operational protocol and skill definition
├── scripts/
│   ├── crawler.py                  # Scans storage, samples contents, respects privacy shield
│   ├── pb_dialog.py                # Fast CLI tool for two-way conversation mirroring
│   ├── remapper.py                 # Maps initial_path -> proposed_path based on schema
│   └── migrator.py                 # Execution engine with character sanitization & privacy scrubber
└── README.md
```

---

## 4. Quick Start

### 1. Configure Target Drives & Start Services
In `docker-compose.yml`, mount your active storage volumes into `/targets/<name>`:
```yaml
volumes:
  - ./pb_data:/pb/pb_data
  - ./pb_migrations:/pb/pb_migrations
  - /path/to/source_drive_1:/targets/source_drive_1
  - /path/to/source_drive_2:/targets/source_drive_2
  - /path/to/target_storage:/targets/target_storage
```

Start PocketBase:
```bash
docker compose up -d
```
- PocketBase Admin UI: `http://localhost:8090/_/` (Create admin user on first visit).

### 2. Connect the MCP Server
Add the native Python MCP server to your AI agent configuration (e.g., Claude Desktop, Antigravity, or VS Code):
```json
{
  "mcpServers": {
    "data-curator": {
      "command": "python3",
      "args": ["/absolute/path/to/projects/data-curator/mcp_server.py"],
      "env": {
        "POCKETBASE_URL": "http://localhost:8090"
      }
    }
  }
}
```

### 3. Core Workflow

1. **Privacy Shield Intake:**
   Register off-limits patterns:
   ```bash
   python3 scripts/crawler.py --path /targets/source_drive_1 --shield-keywords "taxes,private,medical"
   ```
2. **Inspect Targets:**
   Agent calls `inspect_targets()` to identify drive UUIDs, filesystems, and available capacities.
3. **Conversational Curation:**
   As you discuss folder contents with the agent, turns are recorded to `dialogs`. The agent proposes labels citing specific dialog IDs.
4. **User Confirmation:**
   Promote reviewed proposals from `proposed_labels` to `confirmed_labels`.
5. **Schema Remapping:**
   Once the target directory blueprint is agreed upon, generate destination paths:
   ```bash
   python3 scripts/remapper.py --target-mount /targets/target_storage
   ```
6. **Verified Execution:**
   Simulate with dry-run verification first, then execute with checksums and automatic character sanitization.
