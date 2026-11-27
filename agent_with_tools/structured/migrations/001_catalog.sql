CREATE SCHEMA IF NOT EXISTS rag_csv;
CREATE TABLE IF NOT EXISTS rag_csv.files (
    id uuid PRIMARY KEY, path text NOT NULL, principal text NOT NULL,
    current_version uuid
);
CREATE TABLE IF NOT EXISTS rag_csv.access (
    file_id uuid REFERENCES rag_csv.files, principal text NOT NULL,
    PRIMARY KEY (file_id, principal)
);
CREATE TABLE IF NOT EXISTS rag_csv.versions (
    id uuid PRIMARY KEY, file_id uuid NOT NULL REFERENCES rag_csv.files,
    checksum text NOT NULL, original bytea NOT NULL,
    status text NOT NULL CHECK (status IN ('pending','published','failed')),
    columns jsonb, row_count bigint, UNIQUE(file_id,checksum)
);
CREATE TABLE IF NOT EXISTS rag_csv.enrichments (
    version uuid REFERENCES rag_csv.versions, revision text,
    attempts integer NOT NULL DEFAULT 0, terms jsonb, tokens integer,
    PRIMARY KEY(version, revision)
);
GRANT USAGE ON SCHEMA rag_csv TO rag_csv_reader;
GRANT SELECT ON rag_csv.files, rag_csv.access, rag_csv.enrichments TO rag_csv_reader;
GRANT SELECT(id,file_id,checksum,status,columns,row_count,original) ON rag_csv.versions TO rag_csv_reader;
