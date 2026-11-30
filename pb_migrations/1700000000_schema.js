/// <reference path="../pb_data/types.d.ts" />
migrate((app) => {
  // 1. DIALOGS COLLECTION (Ledger of Human Input & Agent Explanations)
  const dialogs = new Collection({
    name: "dialogs",
    type: "base",
    schema: [
      { name: "speaker", type: "select", options: { values: ["user", "agent"] }, required: true },
      { name: "topic", type: "text", required: true },
      { name: "content", type: "text", required: true },
      { name: "extracted_rules", type: "json" },
      { name: "timestamp", type: "date" }
    ],
    listRule: "",
    viewRule: "",
    createRule: "",
    updateRule: "",
    deleteRule: ""
  });
  app.save(dialogs);

  // 2. PRIVACY RULES COLLECTION (Off-Limits Patterns & Shielded Paths)
  const privacyRules = new Collection({
    name: "privacy_rules",
    type: "base",
    schema: [
      { name: "pattern", type: "text", required: true, unique: true },
      { name: "match_type", type: "select", options: { values: ["folder_contains", "path_exact", "regex"] }, required: true },
      { name: "reason", type: "text" },
      { name: "dialog_id", type: "relation", options: { collectionId: dialogs.id, cascadeDelete: false } }
    ],
    listRule: "",
    viewRule: "",
    createRule: "",
    updateRule: "",
    deleteRule: ""
  });
  app.save(privacyRules);

  // 3. LABELS COLLECTION (Taxonomy for Classification)
  const labels = new Collection({
    name: "labels",
    type: "base",
    schema: [
      { name: "name", type: "text", required: true, unique: true },
      { name: "description", type: "text" },
      { name: "action_type", type: "select", options: { values: ["retain", "discard", "archive", "staging", "review", "shielded"] }, required: true },
      { name: "target_subpath_template", type: "text" }
    ],
    listRule: "",
    viewRule: "",
    createRule: "",
    updateRule: "",
    deleteRule: ""
  });
  app.save(labels);

  // 4. STORAGE DRIVES COLLECTION (Anchored by Immutable Partition UUID)
  const storageDrives = new Collection({
    name: "storage_drives",
    type: "base",
    schema: [
      { name: "uuid", type: "text", required: true, unique: true },
      { name: "name", type: "text", required: true },
      { name: "filesystem", type: "text" },
      { name: "total_gb", type: "number" },
      { name: "available_gb", type: "number" },
      { name: "last_seen_mount", type: "text" },
      { name: "status", type: "select", options: { values: ["online", "offline", "warning", "read_only"] } }
    ],
    listRule: "",
    viewRule: "",
    createRule: "",
    updateRule: "",
    deleteRule: ""
  });
  app.save(storageDrives);

  // 5. DIRECTORIES COLLECTION (Core Catalog, Relpaths, Privacy Shields & Migration)
  const directories = new Collection({
    name: "directories",
    type: "base",
    schema: [
      { name: "drive_uuid", type: "text", required: true },
      { name: "relative_path", type: "text", required: true },
      { name: "initial_path", type: "text" },
      { name: "current_mount_hint", type: "text" },
      { name: "size_bytes", type: "number" },
      { name: "size_human", type: "text" },
      { name: "file_count", type: "number" },
      
      // Privacy Shield Flag:
      { name: "privacy_shielded", type: "bool" },
      { name: "sample_contents", type: "json" },
      
      { name: "proposed_labels", type: "relation", options: { collectionId: labels.id, cascadeDelete: false } },
      { name: "confirmed_labels", type: "relation", options: { collectionId: labels.id, cascadeDelete: false } },
      { name: "citation_ledger", type: "relation", options: { collectionId: dialogs.id, cascadeDelete: false } },
      { name: "ai_rationale", type: "text" },
      { name: "confidence", type: "number" },
      { name: "status", type: "select", options: { values: ["scanned", "proposed", "confirmed", "schema_mapped", "migrated", "skipped"] }, required: true },
      { name: "proposed_path", type: "text" },
      
      // Execution & Migration State Tracking:
      { name: "operation_type", type: "select", options: { values: ["none", "copy", "move", "rename"] } },
      { name: "migration_status", type: "select", options: { values: ["unprocessed", "pending", "in_progress", "copied", "checksum_verified", "completed", "failed"] } },
      { name: "source_checksum", type: "text" },
      { name: "destination_checksum", type: "text" },
      { name: "execution_timestamp", type: "date" },
      { name: "error_log", type: "text" }
    ],
    indexes: [
      "CREATE UNIQUE INDEX `idx_uuid_relpath` ON `directories` (`drive_uuid`, `relative_path`)"
    ],
    listRule: "",
    viewRule: "",
    createRule: "",
    updateRule: "",
    deleteRule: ""
  });
  app.save(directories);

  // 6. FILES COLLECTION (Detailed Item Level Tracking & Deduplication)
  const files = new Collection({
    name: "files",
    type: "base",
    schema: [
      { name: "drive_uuid", type: "text", required: true },
      { name: "relative_path", type: "text", required: true },
      { name: "filename", type: "text", required: true },
      { name: "extension", type: "text" },
      { name: "size_bytes", type: "number" },
      { name: "directory_id", type: "relation", options: { collectionId: directories.id, cascadeDelete: true } },
      { name: "sha256", type: "text" },
      { name: "is_duplicate", type: "bool" },
      { name: "is_corrupted", type: "bool" },
      { name: "proposed_path", type: "text" },
      { name: "migration_status", type: "select", options: { values: ["unprocessed", "pending", "in_progress", "copied", "checksum_verified", "completed", "failed"] } }
    ],
    listRule: "",
    viewRule: "",
    createRule: "",
    updateRule: "",
    deleteRule: ""
  });
  app.save(files);

  // 7. MIGRATION PLANS (Target Reorganization Schemas)
  const migrationPlans = new Collection({
    name: "migration_plans",
    type: "base",
    schema: [
      { name: "name", type: "text", required: true },
      { name: "target_drive_uuid", type: "text" },
      { name: "schema_rules", type: "json" },
      { name: "status", type: "select", options: { values: ["draft", "proposed", "approved", "executing", "completed"] }, required: true }
    ],
    listRule: "",
    viewRule: "",
    createRule: "",
    updateRule: "",
    deleteRule: ""
  });
  app.save(migrationPlans);

}, (app) => {
  const collections = ["migration_plans", "files", "directories", "storage_drives", "labels", "privacy_rules", "dialogs"];
  for (const name of collections) {
    const col = app.findCollectionByNameOrId(name);
    if (col) app.delete(col);
  }
});
