-- MailShield scan history
-- Works as is in both SQLite (local) and PostgreSQL (Amazon RDS).
-- Applied automatically by history_manager.py; safe to run more than once.

CREATE TABLE IF NOT EXISTS scan_history (
    id        TEXT PRIMARY KEY,            -- uuid hex, or legacy-N for imported records
    timestamp TEXT NOT NULL,               -- ISO 8601 with time zone
    action    TEXT NOT NULL,
    source    TEXT NOT NULL DEFAULT 'file',-- file or gmail
    filename  TEXT NOT NULL,               -- file name, or the subject for Gmail
    summary   TEXT NOT NULL,
    level     TEXT,                        -- low / medium / high, NULL if nothing was found
    results   TEXT NOT NULL                -- JSON list of evaluated checks
);

CREATE INDEX IF NOT EXISTS idx_scan_history_timestamp
    ON scan_history (timestamp);
