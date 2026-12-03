CREATE TABLE j1939_external_reports (
 report_id TEXT PRIMARY KEY,
 session_id TEXT NOT NULL REFERENCES j1939_engine_sessions(session_id),
 source TEXT NOT NULL,
 registered_at_utc TEXT NOT NULL,
 reported_start_utc TEXT,
 start_precision TEXT NOT NULL CHECK(start_precision IN ('unknown','approximate','exact')),
 previous_hours REAL NOT NULL CHECK(previous_hours >= 0),
 posterior_hours REAL NOT NULL CHECK(posterior_hours >= previous_hours),
 previous_at_utc TEXT,
 posterior_at_utc TEXT,
 responsible TEXT,
 note TEXT
);
CREATE INDEX idx_j1939_external_reports_session ON j1939_external_reports(session_id,registered_at_utc);
CREATE TRIGGER j1939_external_reports_no_update BEFORE UPDATE ON j1939_external_reports BEGIN
 SELECT RAISE(ABORT, 'external reports are append-only');
END;
CREATE TRIGGER j1939_external_reports_no_delete BEFORE DELETE ON j1939_external_reports BEGIN
 SELECT RAISE(ABORT, 'external reports are append-only');
END;
