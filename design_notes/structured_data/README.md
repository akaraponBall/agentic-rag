# Structured data ingestion and retrieval

**Status** · Discussion draft

The local pilot imports CSVs into a per-user SQLite catalog. The agent uses the
catalog to find accessible datasets, inspect their schemas, and run typed
queries. A separate recovery command can retrieve the exact CSV bytes for an
authorized version. The production proposal below covers object storage for
the originals.

[Open the presentation SVG](csv_workflow.svg)

![CSV workflow from startup import to a cited rainfall total](csv_workflow.svg)

Open the [interactive SVG walkthrough](csv_walkthrough.svg) as a standalone
file in a browser. Use the **Ingestion** and **Retrieval** buttons to switch
flows, then select any step or use **Back** and **Next**. The walkthrough uses
the repository's Thai rainfall sample. If your Markdown viewer shows a static
preview, download the SVG and open it directly in your browser.

<details>
<summary>Preview the walkthrough</summary>

![The ingestion walkthrough showing the source CSV step](csv_walkthrough.svg)

</details>

## How ingestion works today

```mermaid
flowchart TD
    Source[CSV directory] --> Scan[Scan at CLI startup]
    Scan --> Read[Read bytes and compute SHA-256]
    Read --> Version[Derive dataset and version IDs]
    Version --> Known{Version already imported?}
    Known -->|Yes| Current[Set the current-version pointer]
    Known -->|No| Parse[Parse records and infer column types]
    Parse --> Store[Store original bytes, metadata, and queryable rows]
    Store --> Current
    Store -.-> Aliases[Optional background generation of Thai and English search terms]
```

The OS user ID, source directory, and relative path identify a logical file.
The importer derives its version UUID from the file ID and the SHA-256 of the
exact source bytes. Reimporting identical bytes for that file reuses the stored
version. For a new version, the catalog writes the snapshot, query table, and
enrichment job and updates the current-version pointer in one transaction. An
interrupted import rolls back that file's changes. [CLI startup](../../agent_with_tools/cli.py) · [Catalog publication](../../agent_with_tools/structured/catalog.py)

Once the CLI finds at least one accessible dataset, it registers the CSV tools
and adds their guidance to the shared system prompt. Optional alias generation
runs in the background and only uses the filename and column metadata.
[Agent and tool instructions](../../agent_with_tools/prompts.py) · [Enrichment worker](../../agent_with_tools/structured/enrichment.py)

## SQLite entity relationships

```mermaid
erDiagram
    direction LR
    files ||--o{ access : "grants access"
    files ||..o{ versions : "has history"
    files |o..o| versions : "selects current"
    versions ||--o{ enrichments : "has enrichment"
    versions ||..|| versionRows : "names table"

    files {
        TEXT id PK
        TEXT path
        TEXT principal
        TEXT current_version FK
    }
    access {
        TEXT file_id PK, FK
        TEXT principal PK
    }
    versions {
        TEXT id PK
        TEXT file_id FK
        TEXT checksum "Unique with file_id"
        BLOB original
        TEXT columns "Ordered JSON metadata"
        INTEGER row_count
    }
    enrichments {
        TEXT version PK, FK
        TEXT revision PK
        INTEGER attempts
        TEXT terms
        INTEGER tokens
    }
    versionRows["v_UUID (one table per version)"] {
        INTEGER source_record PK
        TEXT_or_NUMERIC c1_to_cN "One column per CSV position"
    }
```

The **selects current** relationship shows how the importer uses the schema.
`files.current_version` references `versions.id`, and the importer sets it to
a version belonging to the same file. **Names table** is an application
convention. `table(version)` derives the physical table name from the version
UUID, so the row table has no foreign key to `versions`. [Catalog schema](../../agent_with_tools/structured/migrations/001_catalog.sql) · [Table naming and publication](../../agent_with_tools/structured/catalog.py)

| Table | Why it has its own place |
| --- | --- |
| `files` | The path has one logical identity and a current pointer. An upload with changed bytes can move that pointer while older versions keep their identities. |
| `access` | A file-level grant applies across its versions. Revoking the grant leaves snapshots intact, and re-importing the same path preserves that revocation. |
| `versions` | The checksum, exact bytes, and schema describe one immutable snapshot. The row count and header mapping stay tied to the data that produced the citation. |
| `enrichments` | Generated aliases and retry state can change or be regenerated under a new enrichment revision independently of the snapshot. Search can use the source metadata while this work runs. |
| `v_<version UUID hex>` | Each imported version has a typed SQL table with its own width and column affinities. A changed header layout can get a new table without rewriting the older version's rows. |

This split lets the catalog update the current pointer, revoke access, and retry
enrichment independently. The row tables give SQLite a conventional schema for
filters and aggregates. The cost is one physical table per retained version
and a metadata lookup to interpret column names. [Catalog implementation](../../agent_with_tools/structured/catalog.py) · [Enrichment worker](../../agent_with_tools/structured/enrichment.py)

## How retrieval works today

```mermaid
flowchart LR
    Question[User asks a tabular question] --> Search[Search accessible datasets]
    Search --> Inspect[Inspect candidate versions and column metadata]
    Inspect --> Query[Submit a structured query by version and column ID]
    Query --> SQL[Validate and run read-only SQL]
    SQL --> Answer[Return rows or aggregates with a citation]
    Recovery[Recovery CLI with a version UUID] --> Access[Check file access]
    Access --> Original[Return the original bytes for that version]
```

Search uses paths, original headers, units, and optional Thai and English terms.
The agent inspects the schema before selecting columns for a query. The query
compiler validates the requested IDs and binds filter values as SQL parameters.
The citation records the dataset version, checksum, original headers for the
columns used, and the query. Raw projections include one-based CSV record
numbers. A quoted multiline field belongs to one record. [Agent tools](../../agent_with_tools/structured/tools.py) · [Query compiler](../../agent_with_tools/structured/query.py)

Search, inspection, and SQL queries operate on accessible current versions in
the CLI's startup scan. The recovery command can also read an authorized older
version, including after the source path is removed. [Catalog access and recovery](../../agent_with_tools/structured/catalog.py) · [Recovery command](../../agent_with_tools/structured/original.py)

### How the agent reaches the right table

1. `search_csv` returns candidate paths and version UUIDs from the current
   startup scan. `inspect_csv` returns the header-to-ID map for the chosen
   version. For the rainfall CSV, `c2` is `จังหวัด` (province) and `c4` is
   `ปริมาณฝนมิลลิเมตร` (rainfall in millimetres).
2. For `query_csv`, the backend checks that the requested UUID matches an
   accessible current version of a scanned file. It joins `files.current_version`
   to `versions.id` and checks the caller's file grant in `access`. A failed
   lookup ends the query before it reaches a row table.
3. The backend derives the table name by prefixing `v_` to the UUID's 32 hex
   digits. For example, `4afbe92e-7c65-575b-9d12-e2f40e377efe` maps to
   `v_4afbe92e7c65575b9d12e2f40e377efe`. The example UUID depends on the
   import's source root and principal. The agent supplies the UUID and the
   structured query. The backend selects the SQL table.
4. For total rainfall in Songkhla, the agent sends the query below to
   `query_csv` using the version returned by `search_csv`. The compiler binds
   the filter value and includes the matching record count. The tool returns
   `{"m1":"98.5","matched_records":6}` with the path, version, checksum, query,
   and header labels in the citation. The answer is
   **98.5 mm across six sample records**. The first matching reading is data
   record 3 with `c4 = 12.4`.

   ```json
   {
     "select": ["SUM(c4)"],
     "where": [{"column": "c2", "op": "=", "value": "สงขลา"}]
   }
   ```

[Version authorization](../../agent_with_tools/structured/catalog.py) · [SQL compilation](../../agent_with_tools/structured/query.py) · [Rainfall sample](../../structured_data/ตัวอย่างปริมาณฝนรายวัน.csv)

## Why these storage choices were made

**Positional column IDs.** SQLite supports quoted Thai headers. Positional IDs
also handle duplicate or empty headers and names that collide with internal
fields such as `source_record`. In the rainfall sample, `c2` maps to `จังหวัด`.
The original label remains available for discovery and citations. Someone
inspecting SQLite directly needs the mapping in `versions.columns`.
[Column metadata](../../agent_with_tools/structured/parser.py) · [Rainfall sample](../../structured_data/ตัวอย่างปริมาณฝนรายวัน.csv)

For example, the header row `day,day,,source_record` maps to `c1` through
`c4` in order. The two `day` fields are independently selectable, the blank
header retains its own position, and the CSV's `source_record` field can
coexist with the app's record-number column. The IDs describe positions within
a version. If a new CSV reorders columns, the agent inspects the new version's
mapping before querying it. [Parser](../../agent_with_tools/structured/parser.py) · [Duplicate-header test](../../tests/test_structured.py)

**Parsed rows and original bytes.** The query table supports filtering and
aggregations. Importing turns empty fields into SQL `NULL` and can store a
value spelled `68.0` as `68`. It also discards the original file's encoding,
quoting, and line endings. The BLOB supports byte-for-byte recovery and gives the
local pilot a single transaction for publishing both representations. The cost
is storing both representations for every retained version.
[Import code](../../agent_with_tools/structured/catalog.py) · [Recovery test](../../tests/test_structured.py)

## Production proposal

If production object storage retains the exact bytes of each recoverable CSV
version, use it as the source of the original and keep an object reference with
the catalog version. The reference should resolve to an immutable key or to a
specific storage version, such as a bucket, key, and object version ID in
MinIO. A reusable path alone could resolve to a newer upload than the one
named in the citation. Keep the SHA-256 for verification and the positional
IDs and parsed rows for querying.

The backend should confirm that the exact object is readable before publishing
the corresponding catalog version. A recovery operation can take the catalog
version UUID, check the caller's access, resolve the stored reference, and
deliver the file. The agent can call that operation if conversational retrieval
is needed. The backend holds the storage credentials and chooses the object.

## Questions for review

- Which storage service does production use, and how does it identify and retain exact object versions?
- How long do past citations need to resolve to the original CSV? Do users also need to rerun SQL queries against those older versions?
- Where should recovery be available? Options include a download action, an agent tool, and an operator command.

[Runtime architecture](../runtime-architecture%20%28text%20based%20document%20only%29.svg) · [Article workflow](../articles/README.md)
