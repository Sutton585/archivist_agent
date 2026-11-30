# Data Curator: Universal Agentic Storage Curation & Migration

A universal, human-in-the-loop framework for auditing, categorizing, deduplicating, and reorganizing messy, multi-terabyte heterogeneous storage drives into a clean target schema.

---

## 1. Architecture Overview

```
                                      Human User
                                          │
                     (Chat: memories, rules, directions)
                                          │
                                          ▼
                                   AI Coding Agent
                                  (Antigravity / MCP)
                                          │
                   ┌──────────────────────┴──────────────────────┐
                   │                                             │
      (Records Dialogs & Cites)                     (Runs Scans & Maps Paths)
                   ▼                                             ▼
       ┌────────────────────────┐                   ┌────────────────────────┐
       │      PocketBase        │                   │     Storage Drives     │
       │  (Embedded SQLite DB)  │◄──(crawler.py)────│ (Toph, Aang, Zuko,...) │
       │                        │                   └────────────────────────┘
       │  • dialogs             │                                │
       │  • labels (taxonomies) │                                │
       │  • storage_drives      │                                │
       │  • directories         │                                ▼
       │  • files               │                   (remapper.py / dry-run)
       │  • migration_plans     │                                │
       └────────────────────────┘                                ▼
                   ▲                                ┌────────────────────────┐
                   │                                │ Clean Organized Media  │
       ┌────────────────────────┐                   │ (Immich, Jellyfin,...) │
       │     PocketBase MCP     │                   └────────────────────────┘
       │   (Model Context API)  │
       └────────────────────────┘
```

---

## 2. Directory Structure

```text
projects/data-curator/
├── docker-compose.yml              # PocketBase + PocketBase MCP Server
├── pb_migrations/
│   └── 1700000000_schema.js        # Collections: dialogs, labels, directories, etc.
├── .agents/
│   └── skills/
│       └── data-curator/
│           └── SKILL.md            # The Agent Skill governing the interaction protocol
├── scripts/
│   ├── crawler.py                  # Scans storage, computes samples/stats, seeds PocketBase
│   └── remapper.py                 # Maps initial_path -> proposed_path & outputs dry-run
└── README.md
```

---

## 3. Quick Start

### 1. Launch PocketBase & the MCP Server
```bash
docker compose up -d
```
- Open PocketBase Admin UI: `http://localhost:8090/_/`
- Default Admin credentials can be configured in `.env` or set on first boot.

### 2. Crawl a Drive into the Catalog
```bash
python3 scripts/crawler.py --path /mnt/toph --drive toph --pb-url http://localhost:8090
```

### 3. Agent Protocol (Human-in-the-Loop)
1. **Dialog Intake:** User chats with the agent about directory contents, memories, or intentions. The agent writes to `dialogs` with an ID (e.g. `dlg_001`).
2. **Propose Labels:** Agent updates matching `directories` with `proposed_labels`, an `ai_rationale`, `confidence`, and links `dlg_001` to `citation_ledger`.
3. **User Confirmation:** User reviews and confirms. Confirmed labels move to `confirmed_labels`.
4. **Target Schema:** Agent and user agree on a migration plan based on available drive capacity.
5. **Path Remapping:**
   ```bash
   python3 scripts/remapper.py --target-mount /mnt/zuko --pb-url http://localhost:8090
   ```
   Generates a safe `migration_dry_run.sh` script (sanitizing illegal characters for FAT/exFAT filesystems).
