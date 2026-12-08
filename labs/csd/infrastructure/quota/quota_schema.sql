-- Disposable CSD database only. Fixed policy: 16 admissions per identity/window.
-- The window and identity are trusted synthetic fixtures, never public input.
CREATE TABLE csd_quota_counter (
    tenant_id uuid NOT NULL,
    window_start timestamptz NOT NULL,
    admitted integer NOT NULL CHECK (admitted BETWEEN 1 AND 16),
    PRIMARY KEY (tenant_id, window_start)
);
