CREATE TABLE IF NOT EXISTS files (
    id TEXT PRIMARY KEY, path TEXT NOT NULL, principal TEXT NOT NULL,
    current_version TEXT REFERENCES versions(id)
);
CREATE TABLE IF NOT EXISTS access (
    file_id TEXT NOT NULL REFERENCES files(id), principal TEXT NOT NULL,
    PRIMARY KEY (file_id, principal)
);
CREATE TABLE IF NOT EXISTS versions (
    id TEXT PRIMARY KEY, file_id TEXT NOT NULL REFERENCES files(id),
    checksum TEXT NOT NULL, original BLOB NOT NULL,
    columns TEXT NOT NULL, row_count INTEGER NOT NULL, UNIQUE(file_id, checksum)
);
CREATE TABLE IF NOT EXISTS enrichments (
    version TEXT NOT NULL REFERENCES versions(id), revision TEXT NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0, terms TEXT, tokens INTEGER,
    PRIMARY KEY (version, revision)
);
