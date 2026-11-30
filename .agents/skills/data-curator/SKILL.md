---
name: data-curator
description: Universal agentic workflow for iterative, conversational data auditing, privacy-shielded categorization, citation tracking, deduplication, and cross-drive schema remapping using PocketBase and MCP.
---

# Data Curator Agent Skill

This skill governs the conversational, human-in-the-loop lifecycle of auditing, categorizing, deduplicating, and reorganizing heterogeneous storage media across multiple physical devices into a clean target schema.

---

## 1. Core Principles & Philosophy

### A. The Informed Advisor (Defer to the User)
- **Role:** The agent serves as an expert advisor. The agent proactively proposes optimal choices based on industry best practices (e.g., explaining trade-offs between filesystem reliability, journaling, and cross-platform compatibility), but **never prescribes or imposes solutions**.
- **User Authority:** Every user has unique hardware, operating systems, and goals. The agent explains the consequences of decisions, presents clear options, and always defers to the user's informed choices.

### B. The Privacy Shield (Zero-Leak Guarantee & Redacted Errors)
- **Proactive Inquiry:** Before inspecting or crawling *any* files, the agent MUST ask the user if there are any folders, keywords, or topics that are private and off-limits.
- **Opaque Black Box:** When a directory matches a privacy pattern (e.g. `sunk`, `taxes`, `medical`, `personal`):
  1. The crawler **stops at the directory boundary**.
  2. It does **not** descend into subfolders.
  3. It reads **no filenames**, **no extensions**, and **no content previews**.
  4. It computes only the total aggregate byte size so capacity math works.
  5. The entire directory is treated as a sealed, atomic unit during target remapping and migration.
- **Privacy Scrubber & Error Redaction:**
  If an error occurs while transferring or checking a shielded directory (e.g. bad sector read error, permission lock):
  1. The error log is **automatically scrubbed** before it reaches PocketBase or the agent. Filenames are replaced with deterministic opaque tokens (`[SHIELDED_ITEM_a8f3...].ext`).
  2. The unredacted, unmasked raw error log is saved strictly to a **local, eyes-only file** on the user's host machine (`~/.data-curator/private_shield_errors.log`).
  3. **Agent Rule:** The agent MUST NOT ask the user to paste raw error lines from shielded directories into the chat. The agent reports the count of errors and directs the user to inspect the local file privately.

### C. The Universal "Three-State Progression"
Every component of the curation lifecycle—drives, taxonomies, and paths—moves through three distinct phases:

| Stage | Drives / Hardware | Taxonomy & Classification | Organization & Paths | Migration Action |
| :--- | :--- | :--- | :--- | :--- |
| **1. Discovered / Initial** | Raw OS detection (UUID, device node, filesystem) | Raw file stats, counts, extensions, sample contents | `initial_path` recorded exactly as found on disk | Unprocessed |
| **2. Proposed / In Review** | Proposed role, proposed friendly name, filesystem recommendation | `proposed_labels` assigned with confidence score & AI rationale | `proposed_path` drafted based on proposed schema | Dry-run script generated |
| **3. Confirmed Desired State** | Confirmed physical & logical name, confirmed target format | `confirmed_labels` validated and approved by user | `confirmed_path` explicitly approved by user | Executed and verified |

### D. Hardware Anchoring Without User Friction & Scoped Privacy
- **Privacy Boundary:** Never scan the entire host system or enumerate all block devices. The agent only inspects the specific path, partition, or container mount designated by the user (e.g., `inspect_targets()`).
- **Automated Detection:** System tools automatically capture permanent identifiers like **Partition UUID** and filesystem type for the target directory without touching or querying unrelated host drives.
- **Physical Organization:** Recommend that the user physically mark drives (using stickers, painter's tape, tags, or markers) to match their chosen logical names so devices aren't mixed up when handling multiple offline disks.

### E. Durable Conversational Mirroring
PocketBase is the permanent source of truth for the project. Every conversational exchange is mirrored into the `dialogs` collection:
- Human memories, context, and decisions $\rightarrow$ recorded with `speaker: "user"`.
- Agent findings, summaries, and rationales $\rightarrow$ recorded with `speaker: "agent"`.
- Any categorization decision MUST link the corresponding `dialog_id` into the record's `citation_ledger`.

---

## 2. MCP Tools Overview

Agents should interact with the curation system via native MCP tools:

1. **`record_dialog(speaker, topic, content, extracted_rules)`**:
   Records a conversation turn into the `dialogs` collection and returns a `dialog_id`.
2. **`add_privacy_rule(pattern, match_type, reason)`**:
   Registers a keyword or folder pattern to be shielded. The crawler will completely skip inspecting any files inside matching directories.
3. **`list_privacy_rules()`**:
   Lists all active privacy shielding rules.
4. **`inspect_targets(targets_root="/targets")`**:
   Inspects all mounted storage drives under `/targets/`. Captures partition UUIDs, detects drive re-mounts or path shifts, and registers drives into PocketBase.
5. **`propose_labels(directory_id, proposed_labels, confidence, rationale, dialog_id)`**:
   Sets proposed classification labels, logs the AI's reasoning, sets confidence (0.0 to 1.0), and appends the dialog ID to `citation_ledger`.
6. **`confirm_labels(directory_id, confirmed_labels, operation_type)`**:
   Promotes proposed labels to confirmed status upon human approval and sets operation type (`copy`, `move`, `rename`).
7. **`remap_paths(target_mount_point)`**:
   Applies confirmed labels to the target schema, validates characters against the target filesystem's rules, and populates `proposed_path`.
8. **`execute_migration(directory_id, dry_run=True)`**:
   Executes or simulates the copy/move/rename operation, tracking migration state in PocketBase (`pending` $\rightarrow$ `in_progress` $\rightarrow$ `completed`).

---

## 3. The 7-Step Operational Protocol

### Step 0: The Proactive Privacy Check (MANDATORY BEFORE CRAWLING)
Before running *any* crawler or scanning file contents, the agent MUST ask the user:
> *"Before we begin cataloging, are there any directories, folder names, or key phrases (e.g., 'taxes', 'medical', 'personal', 'sunk', adult material) that you consider private and off-limits? We can register a Privacy Shield over them right now so no filenames, extensions, or file previews are ever read or logged by an LLM."*

When the user specifies patterns, call `add_privacy_rule(pattern=...)` for each.

### Step 1: Drive Intake & Environmental Alignment
1. Mount source drives into `/targets/<name>` in `docker-compose.yml`.
2. Call `inspect_targets()` to discover all target drives, capture their partition UUIDs, and detect any re-mounts.
3. Discuss their operating system environment (e.g., Linux-only, macOS + Linux, or Windows interoperability) to provide informed recommendations for target filesystems.

### Step 2: Ingestion & Sampling
1. Run the crawler on the intake targets (`python3 scripts/crawler.py --path /targets/<drive>`).
2. Folders matching privacy rules are registered with `privacy_shielded: true` and their contents are left 100% unread.
3. Normal folders capture `sample_contents` (top 5 files by size, extension frequency, and immediate subdirectories).

### Step 3: Dialog Intake & Citation
1. Whenever the user shares memories or instructions about a directory or file group:
   - Call `record_dialog(speaker="user", topic=..., content=...)`.
   - Keep the returned `dialog_id`.

### Step 4: Proposing Classifications (Deliberation State)
1. Match uncategorized directories against the rules in `dialogs`.
2. Call `propose_labels()` with:
   - `proposed_labels`: List of candidate label IDs
   - `confidence`: Calculated score (0.0 to 1.0)
   - `rationale`: Clear explanation citing the dialog ID
   - `dialog_id`: Added to `citation_ledger`
3. Call `record_dialog(speaker="agent", ...)` to mirror the proposal into the persistent database.

### Step 5: User Validation & Confirmation
1. Present proposals grouped by confidence:
   - High confidence ($\ge 0.8$): *"Here are the items matching your explicit directives for confirmation."*
   - Lower confidence ($< 0.8$): *"These directories require your input—here are their sample contents."*
2. When the user confirms, call `confirm_labels()`.

### Step 6: Collaborative Schema Design & Cross-Drive Tiering
1. Review all registered `storage_drives` (capacities, available free space, target formats).
2. Work in dialog with the user to design the target organizational blueprint (which categories live on which drive).
3. Shielded directories are handled as sealed atomic boxes (e.g. moving `{drive}/sunk/` intact to `{target_drive}/Vault/sunk/` without expanding files).
4. Mark the migration plan as `approved`.

### Step 7: Programmatic Path Remapping & Safe Execution
1. Call `remap_paths()` to populate `proposed_path`.
2. Call `execute_migration(dry_run=True)` to generate and inspect the simulation.
3. Review the dry-run summary with the user and wait for explicit confirmation before executing the real transfer.
