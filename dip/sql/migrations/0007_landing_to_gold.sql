-- 16.4: the landing-to-gold SLO (docs/slos.md). received_at is when the intake processed a
-- file, not when it landed, and nothing recorded when its rows reached gold:
--   landed_at  the landing object's LastModified (dip/intake.py, ObjectStore.modified)
--   gold_at    set after the feed DAG's dbt build succeeds (dip/warehouse.py, mark_gold)
-- Both NULL on files recorded before this migration: they are left out of the SLO.
ALTER TABLE ops.intake_file ADD COLUMN IF NOT EXISTS landed_at timestamptz;
ALTER TABLE ops.intake_file ADD COLUMN IF NOT EXISTS gold_at timestamptz;

-- The metrics exporter reads the two times (dip_slo_gold_files, the p95 gauge), nothing
-- else new. A grant_* function, so dip.migrations.reapply_grants applies it again on every
-- deploy (a dip_metrics login created after this migration still gets it).
CREATE OR REPLACE FUNCTION ops.grant_metrics_slo() RETURNS void
LANGUAGE plpgsql AS $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'dip_metrics') THEN
        GRANT SELECT (landed_at, gold_at) ON ops.intake_file TO dip_metrics;
    END IF;
END
$$;

SELECT ops.grant_metrics_slo();
