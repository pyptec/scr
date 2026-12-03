CREATE TABLE j1939_signal_observations (
 gateway_id TEXT NOT NULL, equipment_id TEXT NOT NULL,
 minute_utc TEXT NOT NULL, timestamp_utc TEXT NOT NULL,
 batch_id TEXT NOT NULL, evidence_ref TEXT NOT NULL,
 PRIMARY KEY (gateway_id,equipment_id,minute_utc)
);
CREATE INDEX idx_j1939_signal_observations_time ON j1939_signal_observations(gateway_id,equipment_id,timestamp_utc);
