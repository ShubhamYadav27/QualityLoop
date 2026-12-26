"""Enforce version-chain integrity, historical idempotency, vehicle locks, and replay cutoff.

Revision ID: 0002_milestone1_dbre_invariants
Revises: 0001_initial_schema
Create Date: 2026-12-26 17:02:00+05:30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_milestone1_dbre_invariants"
down_revision: str | Sequence[str] | None = "0001_initial_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # ------------------------------------------------------------------
    # 1. Pre-migration data-integrity audit (fail loudly; no silent repair)
    # ------------------------------------------------------------------
    op.execute(
        """
        DO $$
        BEGIN
            -- Verify no duplicate non-null superseded_by_id or broken logical chains
            IF EXISTS (
                SELECT 1 FROM public.refurb_records
                WHERE superseded_by_id IS NOT NULL
                GROUP BY superseded_by_id HAVING COUNT(*) > 1
            ) THEN
                RAISE EXCEPTION 'Pre-migration check failed: duplicate superseded_by_id in refurb_records';
            END IF;

            IF EXISTS (
                SELECT 1 FROM public.refurb_parts
                WHERE superseded_by_id IS NOT NULL
                GROUP BY superseded_by_id HAVING COUNT(*) > 1
            ) THEN
                RAISE EXCEPTION 'Pre-migration check failed: duplicate superseded_by_id in refurb_parts';
            END IF;

            IF EXISTS (
                SELECT 1 FROM public.warranty_claims
                WHERE superseded_by_id IS NOT NULL
                GROUP BY superseded_by_id HAVING COUNT(*) > 1
            ) THEN
                RAISE EXCEPTION 'Pre-migration check failed: duplicate superseded_by_id in warranty_claims';
            END IF;

            IF EXISTS (
                SELECT 1
                FROM public.refurb_records old_r
                LEFT JOIN public.refurb_records nxt_r ON nxt_r.id = old_r.superseded_by_id
                WHERE old_r.is_current = false
                  AND (
                      nxt_r.id IS NULL
                      OR nxt_r.logical_refurb_id <> old_r.logical_refurb_id
                      OR nxt_r.record_version <> old_r.record_version + 1
                  )
            ) THEN
                RAISE EXCEPTION 'Pre-migration check failed: broken version chain in refurb_records';
            END IF;

            IF EXISTS (
                SELECT 1
                FROM public.refurb_parts old_p
                LEFT JOIN public.refurb_parts nxt_p ON nxt_p.id = old_p.superseded_by_id
                WHERE old_p.is_current = false
                  AND (
                      nxt_p.id IS NULL
                      OR nxt_p.logical_part_install_id <> old_p.logical_part_install_id
                      OR nxt_p.record_version <> old_p.record_version + 1
                  )
            ) THEN
                RAISE EXCEPTION 'Pre-migration check failed: broken version chain in refurb_parts';
            END IF;

            IF EXISTS (
                SELECT 1
                FROM public.warranty_claims old_c
                LEFT JOIN public.warranty_claims nxt_c ON nxt_c.id = old_c.superseded_by_id
                WHERE old_c.is_current = false
                  AND (
                      nxt_c.id IS NULL
                      OR nxt_c.logical_claim_id <> old_c.logical_claim_id
                      OR nxt_c.record_version <> old_c.record_version + 1
                  )
            ) THEN
                RAISE EXCEPTION 'Pre-migration check failed: broken version chain in warranty_claims';
            END IF;

            IF EXISTS (
                SELECT 1
                FROM public.warranty_claims
                GROUP BY source_event_id
                HAVING COUNT(DISTINCT logical_claim_id) > 1
            ) THEN
                RAISE EXCEPTION 'Pre-migration check failed: source_event_id mapped to multiple logical_claim_ids';
            END IF;
        END $$;
        """
    )

    # ------------------------------------------------------------------
    # 2. Add DB-authoritative validity/cutoff columns & defaults
    # ------------------------------------------------------------------
    for tbl in ("refurb_records", "refurb_parts", "warranty_claims"):
        op.add_column(tbl, sa.Column("superseded_at", sa.DateTime(timezone=True), nullable=True))
        op.execute(f"ALTER TABLE public.{tbl} ALTER COLUMN created_at SET DEFAULT clock_timestamp();")

    op.add_column(
        "claim_attribution_assessments",
        sa.Column(
            "source_cutoff_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("clock_timestamp()"),
        ),
    )
    op.execute(
        "ALTER TABLE public.claim_attribution_assessments ALTER COLUMN evaluated_at SET DEFAULT clock_timestamp();"
    )

    # Deterministic backfill of superseded_at ONLY for valid 0001 superseded rows (when present)
    op.execute(
        """
        DROP TRIGGER IF EXISTS trg_refurb_records_dml_guard ON public.refurb_records;
        DROP TRIGGER IF EXISTS trg_refurb_parts_dml_guard ON public.refurb_parts;
        DROP TRIGGER IF EXISTS trg_warranty_claims_dml_guard ON public.warranty_claims;

        UPDATE public.refurb_records old_r
        SET superseded_at = nxt_r.created_at
        FROM public.refurb_records nxt_r
        WHERE old_r.is_current = false AND old_r.superseded_at IS NULL AND nxt_r.id = old_r.superseded_by_id;

        UPDATE public.refurb_parts old_p
        SET superseded_at = nxt_p.created_at
        FROM public.refurb_parts nxt_p
        WHERE old_p.is_current = false AND old_p.superseded_at IS NULL AND nxt_p.id = old_p.superseded_by_id;

        UPDATE public.warranty_claims old_c
        SET superseded_at = nxt_c.created_at
        FROM public.warranty_claims nxt_c
        WHERE old_c.is_current = false AND old_c.superseded_at IS NULL AND nxt_c.id = old_c.superseded_by_id;
        """
    )

    # ------------------------------------------------------------------
    # 3. Strengthen version-chain candidate keys, unique constraints & composite FKs
    # ------------------------------------------------------------------
    for tbl, logical_col in (
        ("refurb_records", "logical_refurb_id"),
        ("refurb_parts", "logical_part_install_id"),
        ("warranty_claims", "logical_claim_id"),
    ):
        op.drop_constraint(f"ck_{tbl}_current_superseded_pair", tbl, type_="check")
        op.drop_constraint(f"fk_{tbl}_superseded_by", tbl, type_="foreignkey")

        op.create_unique_constraint(f"uq_{tbl}_id_logical", tbl, ["id", logical_col])
        op.create_unique_constraint(f"uq_{tbl}_superseded_by_id", tbl, ["superseded_by_id"])
        op.create_check_constraint(
            f"ck_{tbl}_current_superseded_pair",
            tbl,
            "(is_current = true AND superseded_by_id IS NULL AND superseded_at IS NULL) "
            "OR (is_current = false AND superseded_by_id IS NOT NULL AND superseded_at IS NOT NULL)",
        )
        op.create_foreign_key(
            f"fk_{tbl}_superseded_by_same_logical",
            tbl,
            tbl,
            ["superseded_by_id", logical_col],
            ["id", logical_col],
            ondelete="RESTRICT",
            deferrable=True,
            initially="DEFERRED",
        )

    # ------------------------------------------------------------------
    # 4. Unconditional version-chain, historical idempotency, & vehicle lock triggers
    # ------------------------------------------------------------------
    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.fn_guard_versioned_source_insert()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_vehicle_id uuid;
            v_parent_current boolean;
            v_prev_is_current boolean;
            v_prev_superseded_by uuid;
            v_prev_superseded_at timestamptz;
            v_prev_source_event_id varchar(128);
            v_prev_payload_hash varchar(64);
            v_existing_logical_id uuid;
            v_lock_k1 integer;
            v_lock_k2 integer;
            v_max_cutoff timestamptz;
        BEGIN
            -- Direct runtime INSERTs (vutto_app) may only create initial v1 with DB-assigned timestamp
            IF current_user <> 'vutto_migrator' THEN
                IF NEW.record_version <> 1
                   OR NEW.is_current IS NOT TRUE
                   OR NEW.superseded_by_id IS NOT NULL
                   OR NEW.superseded_at IS NOT NULL
                   OR NEW.correction_reason IS NOT NULL THEN
                    RAISE EXCEPTION 'Direct INSERT into % must create record_version=1, is_current=true', TG_TABLE_NAME
                        USING ERRCODE = '42501';
                END IF;
                NEW.created_at := clock_timestamp();
            END IF;

            IF TG_TABLE_NAME = 'refurb_records' THEN
                -- Vehicle-level lock protocol for candidate-set-changing INSERT (FOR NO KEY UPDATE conflicts with FOR SHARE)
                PERFORM 1 FROM public.vehicles WHERE id = NEW.vehicle_id FOR NO KEY UPDATE;

                IF current_user <> 'vutto_migrator' THEN
                    SELECT COALESCE(MAX(caa.source_cutoff_at), '-infinity'::timestamptz)
                    INTO v_max_cutoff
                    FROM public.claim_attribution_assessments caa
                    JOIN public.warranty_claims wc ON wc.id = caa.warranty_claim_id
                    WHERE wc.vehicle_id = NEW.vehicle_id;
                    IF v_max_cutoff > '-infinity'::timestamptz THEN
                        NEW.created_at := GREATEST(NEW.created_at, v_max_cutoff + interval '1 microsecond');
                    END IF;
                END IF;

                IF NEW.record_version = 1 THEN
                    IF NEW.logical_refurb_id <> NEW.id
                       OR NEW.is_current IS NOT TRUE
                       OR NEW.superseded_by_id IS NOT NULL
                       OR NEW.superseded_at IS NOT NULL
                       OR NEW.correction_reason IS NOT NULL THEN
                        RAISE EXCEPTION 'Invalid initial refurb_records v1 row %', NEW.id USING ERRCODE = '23514';
                    END IF;
                ELSE
                    SELECT is_current, superseded_by_id, superseded_at
                    INTO v_prev_is_current, v_prev_superseded_by, v_prev_superseded_at
                    FROM public.refurb_records
                    WHERE logical_refurb_id = NEW.logical_refurb_id
                      AND record_version = NEW.record_version - 1;

                    IF NOT FOUND
                       OR v_prev_is_current IS NOT FALSE
                       OR v_prev_superseded_by IS DISTINCT FROM NEW.id
                       OR v_prev_superseded_at IS NULL
                       OR NEW.created_at < v_prev_superseded_at THEN
                        RAISE EXCEPTION 'Invalid successor refurb_records v% for logical %',
                            NEW.record_version, NEW.logical_refurb_id USING ERRCODE = '23514';
                    END IF;
                END IF;

            ELSIF TG_TABLE_NAME = 'refurb_parts' THEN
                SELECT vehicle_id, is_current INTO v_vehicle_id, v_parent_current
                FROM public.refurb_records
                WHERE id = NEW.refurb_record_id;
                IF NOT FOUND THEN
                    RAISE EXCEPTION 'Parent refurb_record % not found', NEW.refurb_record_id USING ERRCODE = '23503';
                END IF;

                -- Vehicle-level lock protocol BEFORE FK checks
                PERFORM 1 FROM public.vehicles WHERE id = v_vehicle_id FOR NO KEY UPDATE;

                IF current_user <> 'vutto_migrator' THEN
                    SELECT COALESCE(MAX(caa.source_cutoff_at), '-infinity'::timestamptz)
                    INTO v_max_cutoff
                    FROM public.claim_attribution_assessments caa
                    JOIN public.warranty_claims wc ON wc.id = caa.warranty_claim_id
                    WHERE wc.vehicle_id = v_vehicle_id;
                    IF v_max_cutoff > '-infinity'::timestamptz THEN
                        NEW.created_at := GREATEST(NEW.created_at, v_max_cutoff + interval '1 microsecond');
                    END IF;
                END IF;

                IF NEW.is_current AND v_parent_current IS NOT TRUE THEN
                    RAISE EXCEPTION 'Current refurb_part cannot attach to superseded refurb_record %', NEW.refurb_record_id
                        USING ERRCODE = '23514';
                END IF;

                IF NEW.record_version = 1 THEN
                    IF NEW.logical_part_install_id <> NEW.id
                       OR NEW.is_current IS NOT TRUE
                       OR NEW.superseded_by_id IS NOT NULL
                       OR NEW.superseded_at IS NOT NULL
                       OR NEW.correction_reason IS NOT NULL THEN
                        RAISE EXCEPTION 'Invalid initial refurb_parts v1 row %', NEW.id USING ERRCODE = '23514';
                    END IF;
                ELSE
                    SELECT is_current, superseded_by_id, superseded_at
                    INTO v_prev_is_current, v_prev_superseded_by, v_prev_superseded_at
                    FROM public.refurb_parts
                    WHERE logical_part_install_id = NEW.logical_part_install_id
                      AND record_version = NEW.record_version - 1;

                    IF NOT FOUND
                       OR v_prev_is_current IS NOT FALSE
                       OR v_prev_superseded_by IS DISTINCT FROM NEW.id
                       OR v_prev_superseded_at IS NULL
                       OR NEW.created_at < v_prev_superseded_at THEN
                        RAISE EXCEPTION 'Invalid successor refurb_parts v% for logical %',
                            NEW.record_version, NEW.logical_part_install_id USING ERRCODE = '23514';
                    END IF;
                END IF;

            ELSIF TG_TABLE_NAME = 'warranty_claims' THEN
                -- Two-key 64-bit SipHash advisory lock protocol for historical source_event_id uniqueness
                v_lock_k1 := (hashtextextended(NEW.source_event_id, 1) & 2147483647)::integer;
                v_lock_k2 := (hashtextextended(NEW.source_event_id, 2) & 2147483647)::integer;
                PERFORM pg_advisory_xact_lock(v_lock_k1, v_lock_k2);

                SELECT logical_claim_id INTO v_existing_logical_id
                FROM public.warranty_claims
                WHERE source_event_id = NEW.source_event_id
                LIMIT 1;

                IF FOUND AND (NEW.record_version = 1 OR v_existing_logical_id <> NEW.logical_claim_id) THEN
                    RAISE EXCEPTION 'source_event_id % already bound to logical_claim_id %',
                        NEW.source_event_id, v_existing_logical_id
                        USING ERRCODE = '23505', CONSTRAINT = 'ix_warranty_claims_current_source_event_unique';
                END IF;

                IF NEW.record_version = 1 THEN
                    IF NEW.logical_claim_id <> NEW.id
                       OR NEW.is_current IS NOT TRUE
                       OR NEW.superseded_by_id IS NOT NULL
                       OR NEW.superseded_at IS NOT NULL
                       OR NEW.correction_reason IS NOT NULL THEN
                        RAISE EXCEPTION 'Invalid initial warranty_claims v1 row %', NEW.id USING ERRCODE = '23514';
                    END IF;
                ELSE
                    SELECT is_current, superseded_by_id, superseded_at, source_event_id, payload_hash
                    INTO v_prev_is_current, v_prev_superseded_by, v_prev_superseded_at,
                         v_prev_source_event_id, v_prev_payload_hash
                    FROM public.warranty_claims
                    WHERE logical_claim_id = NEW.logical_claim_id
                      AND record_version = NEW.record_version - 1;

                    IF NOT FOUND
                       OR v_prev_is_current IS NOT FALSE
                       OR v_prev_superseded_by IS DISTINCT FROM NEW.id
                       OR v_prev_superseded_at IS NULL
                       OR NEW.created_at < v_prev_superseded_at THEN
                        RAISE EXCEPTION 'Invalid successor warranty_claims v% for logical %',
                            NEW.record_version, NEW.logical_claim_id USING ERRCODE = '23514';
                    END IF;

                    IF NEW.source_event_id <> v_prev_source_event_id
                       OR NEW.payload_hash <> v_prev_payload_hash THEN
                        RAISE EXCEPTION 'Successor warranty_claims v% cannot alter source_event_id or payload_hash',
                            NEW.record_version USING ERRCODE = '42501';
                    END IF;
                END IF;
            END IF;

            RETURN NEW;
        END;
        $$;

        CREATE OR REPLACE FUNCTION public.fn_guard_versioned_source_dml()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION 'DELETE prohibited on historical source table %', TG_TABLE_NAME
                    USING ERRCODE = '42501';
            END IF;

            IF current_user <> 'vutto_migrator' THEN
                RAISE EXCEPTION 'Direct UPDATE prohibited on %; use controlled correction function', TG_TABLE_NAME
                    USING ERRCODE = '42501';
            END IF;

            IF OLD.is_current IS FALSE THEN
                RAISE EXCEPTION 'Superseded source row % in % is immutable', OLD.id, TG_TABLE_NAME
                    USING ERRCODE = '42501';
            END IF;

            IF NEW.is_current IS NOT FALSE OR NEW.superseded_by_id IS NULL OR NEW.superseded_at IS NULL THEN
                RAISE EXCEPTION 'Only supersession (is_current=false, superseded_by_id, superseded_at) is permitted on %',
                    TG_TABLE_NAME USING ERRCODE = '42501';
            END IF;

            IF NEW.superseded_at < OLD.created_at THEN
                RAISE EXCEPTION 'superseded_at cannot precede created_at on % %', TG_TABLE_NAME, OLD.id
                    USING ERRCODE = '23514';
            END IF;

            IF TG_TABLE_NAME = 'refurb_parts' THEN
                IF NEW.id <> OLD.id OR NEW.logical_part_install_id <> OLD.logical_part_install_id
                   OR NEW.record_version <> OLD.record_version
                   OR NEW.refurb_record_id <> OLD.refurb_record_id OR NEW.part_id <> OLD.part_id
                   OR NEW.vendor_id IS DISTINCT FROM OLD.vendor_id
                   OR NEW.part_category <> OLD.part_category
                   OR NEW.serial_no IS DISTINCT FROM OLD.serial_no
                   OR NEW.batch_no IS DISTINCT FROM OLD.batch_no
                   OR NEW.installed_at <> OLD.installed_at
                   OR NEW.removed_at IS DISTINCT FROM OLD.removed_at
                   OR NEW.removal_reason IS DISTINCT FROM OLD.removal_reason
                   OR NEW.correction_reason IS DISTINCT FROM OLD.correction_reason
                   OR NEW.created_at <> OLD.created_at THEN
                    RAISE EXCEPTION 'Source facts on superseded refurb_parts row % cannot be modified', OLD.id
                        USING ERRCODE = '42501';
                END IF;
            ELSIF TG_TABLE_NAME = 'refurb_records' THEN
                IF NEW.id <> OLD.id OR NEW.logical_refurb_id <> OLD.logical_refurb_id
                   OR NEW.record_version <> OLD.record_version
                   OR NEW.refurb_code <> OLD.refurb_code OR NEW.vehicle_id <> OLD.vehicle_id
                   OR NEW.started_at <> OLD.started_at
                   OR NEW.completed_at IS DISTINCT FROM OLD.completed_at
                   OR NEW.facility_code <> OLD.facility_code OR NEW.status <> OLD.status
                   OR NEW.correction_reason IS DISTINCT FROM OLD.correction_reason
                   OR NEW.created_at <> OLD.created_at THEN
                    RAISE EXCEPTION 'Source facts on superseded refurb_records row % cannot be modified', OLD.id
                        USING ERRCODE = '42501';
                END IF;
            ELSIF TG_TABLE_NAME = 'warranty_claims' THEN
                IF NEW.id <> OLD.id OR NEW.logical_claim_id <> OLD.logical_claim_id
                   OR NEW.record_version <> OLD.record_version
                   OR NEW.claim_code <> OLD.claim_code OR NEW.source_event_id <> OLD.source_event_id
                   OR NEW.payload_hash <> OLD.payload_hash OR NEW.vehicle_id <> OLD.vehicle_id
                   OR NEW.refurb_record_id IS DISTINCT FROM OLD.refurb_record_id
                   OR NEW.failure_occurred_at <> OLD.failure_occurred_at
                   OR NEW.reported_at <> OLD.reported_at
                   OR NEW.failure_category <> OLD.failure_category
                   OR NEW.symptom_summary <> OLD.symptom_summary OR NEW.status <> OLD.status
                   OR NEW.correction_reason IS DISTINCT FROM OLD.correction_reason
                   OR NEW.created_at <> OLD.created_at THEN
                    RAISE EXCEPTION 'Source facts on superseded warranty_claims row % cannot be modified', OLD.id
                        USING ERRCODE = '42501';
                END IF;
            END IF;

            RETURN NEW;
        END;
        $$;

        -- Deferred chain verification on UPDATE (unconditional for ALL roles including vutto_migrator)
        CREATE OR REPLACE FUNCTION public.fn_verify_source_supersession_chain()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_valid boolean := false;
        BEGIN
            IF NEW.is_current IS FALSE THEN
                IF TG_TABLE_NAME = 'refurb_records' THEN
                    SELECT EXISTS (
                        SELECT 1 FROM public.refurb_records nxt
                        WHERE nxt.id = NEW.superseded_by_id
                          AND nxt.logical_refurb_id = NEW.logical_refurb_id
                          AND nxt.record_version = NEW.record_version + 1
                          AND nxt.created_at >= NEW.superseded_at
                    ) INTO v_valid;
                ELSIF TG_TABLE_NAME = 'refurb_parts' THEN
                    SELECT EXISTS (
                        SELECT 1 FROM public.refurb_parts nxt
                        WHERE nxt.id = NEW.superseded_by_id
                          AND nxt.logical_part_install_id = NEW.logical_part_install_id
                          AND nxt.record_version = NEW.record_version + 1
                          AND nxt.created_at >= NEW.superseded_at
                    ) INTO v_valid;
                ELSIF TG_TABLE_NAME = 'warranty_claims' THEN
                    SELECT EXISTS (
                        SELECT 1 FROM public.warranty_claims nxt
                        WHERE nxt.id = NEW.superseded_by_id
                          AND nxt.logical_claim_id = NEW.logical_claim_id
                          AND nxt.record_version = NEW.record_version + 1
                          AND nxt.source_event_id = NEW.source_event_id
                          AND nxt.payload_hash = NEW.payload_hash
                          AND nxt.created_at >= NEW.superseded_at
                    ) INTO v_valid;
                END IF;

                IF v_valid IS NOT TRUE THEN
                    RAISE EXCEPTION 'Invalid supersession edge on % row % (expected consecutive successor)',
                        TG_TABLE_NAME, NEW.id USING ERRCODE = '23514';
                END IF;
            END IF;
            RETURN NULL;
        END;
        $$;

        CREATE TRIGGER trg_refurb_records_dml_guard
            BEFORE UPDATE OR DELETE ON public.refurb_records
            FOR EACH ROW EXECUTE FUNCTION public.fn_guard_versioned_source_dml();
        CREATE TRIGGER trg_refurb_parts_dml_guard
            BEFORE UPDATE OR DELETE ON public.refurb_parts
            FOR EACH ROW EXECUTE FUNCTION public.fn_guard_versioned_source_dml();
        CREATE TRIGGER trg_warranty_claims_dml_guard
            BEFORE UPDATE OR DELETE ON public.warranty_claims
            FOR EACH ROW EXECUTE FUNCTION public.fn_guard_versioned_source_dml();

        CREATE CONSTRAINT TRIGGER trg_refurb_records_verify_chain
            AFTER UPDATE ON public.refurb_records
            DEFERRABLE INITIALLY DEFERRED
            FOR EACH ROW EXECUTE FUNCTION public.fn_verify_source_supersession_chain();
        CREATE CONSTRAINT TRIGGER trg_refurb_parts_verify_chain
            AFTER UPDATE ON public.refurb_parts
            DEFERRABLE INITIALLY DEFERRED
            FOR EACH ROW EXECUTE FUNCTION public.fn_verify_source_supersession_chain();
        CREATE CONSTRAINT TRIGGER trg_warranty_claims_verify_chain
            AFTER UPDATE ON public.warranty_claims
            DEFERRABLE INITIALLY DEFERRED
            FOR EACH ROW EXECUTE FUNCTION public.fn_verify_source_supersession_chain();
        """
    )

    # ------------------------------------------------------------------
    # 5. Update SECURITY DEFINER correction functions to stamp superseded_at
    # ------------------------------------------------------------------
    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.correct_refurb_part(
            p_part_install_id uuid,
            p_actor_id uuid,
            p_reason text,
            p_installed_at timestamptz DEFAULT NULL,
            p_removed_at timestamptz DEFAULT NULL,
            p_set_removed_at boolean DEFAULT false,
            p_removal_reason text DEFAULT NULL,
            p_part_category varchar DEFAULT NULL,
            p_serial_no varchar DEFAULT NULL,
            p_set_serial_no boolean DEFAULT false,
            p_batch_no varchar DEFAULT NULL,
            p_set_batch_no boolean DEFAULT false,
            p_refurb_record_id uuid DEFAULT NULL
        )
        RETURNS uuid
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_actor_role varchar(24);
            v_actor_active boolean;
            v_old public.refurb_parts%ROWTYPE;
            v_old_vehicle_id uuid;
            v_target_rr_id uuid;
            v_new_vehicle_id uuid;
            v_target_rr_current boolean;
            v_new_id uuid := gen_random_uuid();
            v_now timestamptz;
            v_max_cutoff timestamptz;
            v_lock_vid uuid;
        BEGIN
            IF p_reason IS NULL OR p_reason !~ '[^[:space:]]' THEN
                RAISE EXCEPTION 'Non-blank correction_reason is required' USING ERRCODE = '22023';
            END IF;

            SELECT role, is_active INTO v_actor_role, v_actor_active
            FROM public.users WHERE id = p_actor_id;
            IF NOT FOUND OR v_actor_active IS NOT TRUE OR v_actor_role NOT IN ('ADMIN', 'ANALYST') THEN
                RAISE EXCEPTION 'Unauthorized or inactive source-correction actor %', p_actor_id USING ERRCODE = '42501';
            END IF;

            SELECT rr.vehicle_id INTO v_old_vehicle_id
            FROM public.refurb_parts rp
            JOIN public.refurb_records rr ON rr.id = rp.refurb_record_id
            WHERE rp.id = p_part_install_id;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'refurb_parts % not found', p_part_install_id USING ERRCODE = 'P0002';
            END IF;

            v_target_rr_id := COALESCE(p_refurb_record_id, (SELECT refurb_record_id FROM public.refurb_parts WHERE id = p_part_install_id));
            SELECT vehicle_id, is_current INTO v_new_vehicle_id, v_target_rr_current
            FROM public.refurb_records WHERE id = v_target_rr_id;
            IF NOT FOUND OR v_target_rr_current IS NOT TRUE THEN
                RAISE EXCEPTION 'Target refurb_record % missing or superseded', v_target_rr_id USING ERRCODE = '23514';
            END IF;

            -- Canonical lock order: vehicles (ascending UUID) -> refurb_parts
            FOR v_lock_vid IN
                SELECT id FROM public.vehicles WHERE id IN (v_old_vehicle_id, v_new_vehicle_id) ORDER BY id FOR UPDATE
            LOOP
                NULL;
            END LOOP;

            SELECT * INTO v_old FROM public.refurb_parts WHERE id = p_part_install_id FOR UPDATE;
            IF v_old.is_current IS NOT TRUE THEN
                RAISE EXCEPTION 'refurb_parts % already superseded', p_part_install_id USING ERRCODE = 'P0003';
            END IF;

            SELECT COALESCE(MAX(caa.source_cutoff_at), '-infinity'::timestamptz) INTO v_max_cutoff
            FROM public.claim_attribution_assessments caa
            JOIN public.warranty_claims wc ON wc.id = caa.warranty_claim_id
            WHERE wc.vehicle_id IN (v_old_vehicle_id, v_new_vehicle_id);

            v_now := GREATEST(clock_timestamp(), v_old.created_at);
            IF v_max_cutoff > '-infinity'::timestamptz THEN
                v_now := GREATEST(v_now, v_max_cutoff + interval '1 microsecond');
            END IF;

            UPDATE public.refurb_parts
            SET is_current = false, superseded_by_id = v_new_id, superseded_at = v_now
            WHERE id = v_old.id;

            INSERT INTO public.refurb_parts (
                id, logical_part_install_id, record_version, is_current, superseded_by_id, superseded_at,
                correction_reason, refurb_record_id, part_id, vendor_id, part_category, serial_no, batch_no,
                installed_at, removed_at, removal_reason, created_at
            ) VALUES (
                v_new_id, v_old.logical_part_install_id, v_old.record_version + 1, true, NULL, NULL,
                p_reason, v_target_rr_id, v_old.part_id, v_old.vendor_id,
                COALESCE(p_part_category, v_old.part_category),
                CASE WHEN p_set_serial_no THEN p_serial_no ELSE v_old.serial_no END,
                CASE WHEN p_set_batch_no THEN p_batch_no ELSE v_old.batch_no END,
                COALESCE(p_installed_at, v_old.installed_at),
                CASE WHEN p_set_removed_at THEN p_removed_at ELSE v_old.removed_at END,
                COALESCE(p_removal_reason, v_old.removal_reason),
                v_now
            );

            INSERT INTO public.audit_logs (
                id, actor_user_id, actor_role, action, entity_type, entity_id,
                reason, before_state, after_state, created_at
            ) VALUES (
                gen_random_uuid(), p_actor_id, v_actor_role, 'REFURB_PART_CORRECTED',
                'refurb_part', v_new_id, p_reason,
                jsonb_build_object('superseded_id', v_old.id, 'record_version', v_old.record_version, 'removed_at', v_old.removed_at),
                jsonb_build_object('current_id', v_new_id, 'record_version', v_old.record_version + 1, 'superseded_at', v_now, 'removed_at', CASE WHEN p_set_removed_at THEN p_removed_at ELSE v_old.removed_at END),
                v_now
            );

            RETURN v_new_id;
        END;
        $$;

        CREATE OR REPLACE FUNCTION public.correct_refurb_record(
            p_refurb_record_id uuid,
            p_actor_id uuid,
            p_reason text,
            p_vehicle_id uuid DEFAULT NULL,
            p_started_at timestamptz DEFAULT NULL,
            p_completed_at timestamptz DEFAULT NULL,
            p_set_completed_at boolean DEFAULT false,
            p_facility_code varchar DEFAULT NULL,
            p_status varchar DEFAULT NULL
        )
        RETURNS uuid
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_actor_role varchar(24);
            v_actor_active boolean;
            v_old public.refurb_records%ROWTYPE;
            v_old_vehicle_id uuid;
            v_new_vehicle_id uuid;
            v_new_id uuid := gen_random_uuid();
            v_now timestamptz;
            v_max_cutoff timestamptz;
            v_lock_vid uuid;
            v_part public.refurb_parts%ROWTYPE;
            v_new_part_id uuid;
            v_part_now timestamptz;
        BEGIN
            IF p_reason IS NULL OR p_reason !~ '[^[:space:]]' THEN
                RAISE EXCEPTION 'Non-blank correction_reason is required' USING ERRCODE = '22023';
            END IF;

            SELECT role, is_active INTO v_actor_role, v_actor_active
            FROM public.users WHERE id = p_actor_id;
            IF NOT FOUND OR v_actor_active IS NOT TRUE OR v_actor_role NOT IN ('ADMIN', 'ANALYST') THEN
                RAISE EXCEPTION 'Unauthorized or inactive source-correction actor %', p_actor_id USING ERRCODE = '42501';
            END IF;

            SELECT vehicle_id INTO v_old_vehicle_id FROM public.refurb_records WHERE id = p_refurb_record_id;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'refurb_records % not found', p_refurb_record_id USING ERRCODE = 'P0002';
            END IF;
            v_new_vehicle_id := COALESCE(p_vehicle_id, v_old_vehicle_id);

            FOR v_lock_vid IN
                SELECT id FROM public.vehicles WHERE id IN (v_old_vehicle_id, v_new_vehicle_id) ORDER BY id FOR UPDATE
            LOOP
                NULL;
            END LOOP;

            SELECT * INTO v_old FROM public.refurb_records WHERE id = p_refurb_record_id FOR UPDATE;
            IF v_old.is_current IS NOT TRUE THEN
                RAISE EXCEPTION 'refurb_records % already superseded', p_refurb_record_id USING ERRCODE = 'P0003';
            END IF;

            SELECT COALESCE(MAX(caa.source_cutoff_at), '-infinity'::timestamptz) INTO v_max_cutoff
            FROM public.claim_attribution_assessments caa
            JOIN public.warranty_claims wc ON wc.id = caa.warranty_claim_id
            WHERE wc.vehicle_id IN (v_old_vehicle_id, v_new_vehicle_id);

            v_now := GREATEST(clock_timestamp(), v_old.created_at);
            IF v_max_cutoff > '-infinity'::timestamptz THEN
                v_now := GREATEST(v_now, v_max_cutoff + interval '1 microsecond');
            END IF;

            UPDATE public.refurb_records
            SET is_current = false, superseded_by_id = v_new_id, superseded_at = v_now
            WHERE id = v_old.id;

            INSERT INTO public.refurb_records (
                id, logical_refurb_id, record_version, is_current, superseded_by_id, superseded_at,
                correction_reason, refurb_code, vehicle_id, started_at, completed_at, facility_code, status, created_at
            ) VALUES (
                v_new_id, v_old.logical_refurb_id, v_old.record_version + 1, true, NULL, NULL,
                p_reason, v_old.refurb_code, v_new_vehicle_id,
                COALESCE(p_started_at, v_old.started_at),
                CASE WHEN p_set_completed_at THEN p_completed_at ELSE v_old.completed_at END,
                COALESCE(p_facility_code, v_old.facility_code),
                COALESCE(p_status, v_old.status),
                v_now
            );

            FOR v_part IN
                SELECT * FROM public.refurb_parts
                WHERE refurb_record_id = v_old.id AND is_current = true
                ORDER BY id
                FOR UPDATE
            LOOP
                v_new_part_id := gen_random_uuid();
                v_part_now := GREATEST(v_now, v_part.created_at);

                UPDATE public.refurb_parts
                SET is_current = false, superseded_by_id = v_new_part_id, superseded_at = v_part_now
                WHERE id = v_part.id;

                INSERT INTO public.refurb_parts (
                    id, logical_part_install_id, record_version, is_current, superseded_by_id, superseded_at,
                    correction_reason, refurb_record_id, part_id, vendor_id, part_category, serial_no, batch_no,
                    installed_at, removed_at, removal_reason, created_at
                ) VALUES (
                    v_new_part_id, v_part.logical_part_install_id, v_part.record_version + 1, true, NULL, NULL,
                    'Parent refurb_record superseded by ' || v_new_id::text,
                    v_new_id, v_part.part_id, v_part.vendor_id, v_part.part_category, v_part.serial_no, v_part.batch_no,
                    v_part.installed_at, v_part.removed_at, v_part.removal_reason, v_part_now
                );
            END LOOP;

            INSERT INTO public.audit_logs (
                id, actor_user_id, actor_role, action, entity_type, entity_id,
                reason, before_state, after_state, created_at
            ) VALUES (
                gen_random_uuid(), p_actor_id, v_actor_role, 'REFURB_RECORD_CORRECTED',
                'refurb_record', v_new_id, p_reason,
                jsonb_build_object('superseded_id', v_old.id, 'vehicle_id', v_old.vehicle_id),
                jsonb_build_object('current_id', v_new_id, 'vehicle_id', v_new_vehicle_id, 'superseded_at', v_now),
                v_now
            );

            RETURN v_new_id;
        END;
        $$;

        CREATE OR REPLACE FUNCTION public.correct_warranty_claim(
            p_claim_id uuid,
            p_actor_id uuid,
            p_reason text,
            p_vehicle_id uuid DEFAULT NULL,
            p_refurb_record_id uuid DEFAULT NULL,
            p_failure_occurred_at timestamptz DEFAULT NULL,
            p_failure_category varchar DEFAULT NULL,
            p_symptom_summary text DEFAULT NULL,
            p_status varchar DEFAULT NULL
        )
        RETURNS uuid
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_actor_role varchar(24);
            v_actor_active boolean;
            v_old public.warranty_claims%ROWTYPE;
            v_old_vehicle_id uuid;
            v_new_vehicle_id uuid;
            v_new_id uuid := gen_random_uuid();
            v_now timestamptz;
            v_max_cutoff timestamptz;
            v_lock_vid uuid;
        BEGIN
            IF p_reason IS NULL OR p_reason !~ '[^[:space:]]' THEN
                RAISE EXCEPTION 'Non-blank correction_reason is required' USING ERRCODE = '22023';
            END IF;

            SELECT role, is_active INTO v_actor_role, v_actor_active
            FROM public.users WHERE id = p_actor_id;
            IF NOT FOUND OR v_actor_active IS NOT TRUE OR v_actor_role NOT IN ('ADMIN', 'ANALYST') THEN
                RAISE EXCEPTION 'Unauthorized or inactive source-correction actor %', p_actor_id USING ERRCODE = '42501';
            END IF;

            SELECT vehicle_id INTO v_old_vehicle_id FROM public.warranty_claims WHERE id = p_claim_id;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'warranty_claims % not found', p_claim_id USING ERRCODE = 'P0002';
            END IF;
            v_new_vehicle_id := COALESCE(p_vehicle_id, v_old_vehicle_id);

            FOR v_lock_vid IN
                SELECT id FROM public.vehicles WHERE id IN (v_old_vehicle_id, v_new_vehicle_id) ORDER BY id FOR UPDATE
            LOOP
                NULL;
            END LOOP;

            SELECT * INTO v_old FROM public.warranty_claims WHERE id = p_claim_id FOR UPDATE;
            IF v_old.is_current IS NOT TRUE THEN
                RAISE EXCEPTION 'warranty_claims % already superseded', p_claim_id USING ERRCODE = 'P0003';
            END IF;

            SELECT COALESCE(MAX(caa.source_cutoff_at), '-infinity'::timestamptz) INTO v_max_cutoff
            FROM public.claim_attribution_assessments caa
            JOIN public.warranty_claims wc ON wc.id = caa.warranty_claim_id
            WHERE wc.vehicle_id IN (v_old_vehicle_id, v_new_vehicle_id);

            v_now := GREATEST(clock_timestamp(), v_old.created_at);
            IF v_max_cutoff > '-infinity'::timestamptz THEN
                v_now := GREATEST(v_now, v_max_cutoff + interval '1 microsecond');
            END IF;

            UPDATE public.warranty_claims
            SET is_current = false, superseded_by_id = v_new_id, superseded_at = v_now
            WHERE id = v_old.id;

            INSERT INTO public.warranty_claims (
                id, logical_claim_id, record_version, is_current, superseded_by_id, superseded_at,
                correction_reason, claim_code, source_event_id, payload_hash, vehicle_id, refurb_record_id,
                failure_occurred_at, reported_at, failure_category, symptom_summary, status, created_at
            ) VALUES (
                v_new_id, v_old.logical_claim_id, v_old.record_version + 1, true, NULL, NULL,
                p_reason, v_old.claim_code, v_old.source_event_id, v_old.payload_hash,
                v_new_vehicle_id, COALESCE(p_refurb_record_id, v_old.refurb_record_id),
                COALESCE(p_failure_occurred_at, v_old.failure_occurred_at),
                v_old.reported_at,
                COALESCE(p_failure_category, v_old.failure_category),
                COALESCE(p_symptom_summary, v_old.symptom_summary),
                COALESCE(p_status, v_old.status),
                v_now
            );

            INSERT INTO public.audit_logs (
                id, actor_user_id, actor_role, action, entity_type, entity_id,
                reason, before_state, after_state, created_at
            ) VALUES (
                gen_random_uuid(), p_actor_id, v_actor_role, 'WARRANTY_CLAIM_CORRECTED',
                'warranty_claim', v_new_id, p_reason,
                jsonb_build_object('superseded_id', v_old.id, 'failure_occurred_at', v_old.failure_occurred_at),
                jsonb_build_object('current_id', v_new_id, 'superseded_at', v_now, 'failure_occurred_at', COALESCE(p_failure_occurred_at, v_old.failure_occurred_at)),
                v_now
            );

            RETURN v_new_id;
        END;
        $$;
        """
    )

    # ------------------------------------------------------------------
    # 6. Assessment lock/cutoff guard + replay-safe fn_verify_assessment_by_id
    # ------------------------------------------------------------------
    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.fn_lock_vehicle_for_assessment(p_vehicle_id uuid)
        RETURNS void
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $$
        BEGIN
            PERFORM 1 FROM public.vehicles WHERE id = p_vehicle_id FOR SHARE;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'Vehicle % not found', p_vehicle_id USING ERRCODE = '23503';
            END IF;
        END;
        $$;

        CREATE OR REPLACE FUNCTION public.fn_guard_assessment_insert()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_vehicle_id uuid;
            v_max_src_ts timestamptz;
            v_now timestamptz;
        BEGIN
            SELECT vehicle_id INTO v_vehicle_id
            FROM public.warranty_claims
            WHERE id = NEW.warranty_claim_id;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'Warranty claim % not found', NEW.warranty_claim_id USING ERRCODE = '23503';
            END IF;

            -- Lock parent vehicle FOR SHARE before assigning DB cutoff timestamp
            PERFORM 1 FROM public.vehicles WHERE id = v_vehicle_id FOR SHARE;

            SELECT GREATEST(
                COALESCE((
                    SELECT MAX(rp.created_at)
                    FROM public.refurb_parts rp
                    JOIN public.refurb_records rr ON rr.id = rp.refurb_record_id
                    WHERE rr.vehicle_id = v_vehicle_id
                ), '-infinity'::timestamptz),
                COALESCE((
                    SELECT MAX(rr.created_at)
                    FROM public.refurb_records rr
                    WHERE rr.vehicle_id = v_vehicle_id
                ), '-infinity'::timestamptz)
            ) INTO v_max_src_ts;

            v_now := GREATEST(clock_timestamp(), v_max_src_ts);
            NEW.source_cutoff_at := v_now;
            NEW.evaluated_at := v_now;
            RETURN NEW;
        END;
        $$;

        CREATE TRIGGER trg_assessments_insert_guard
            BEFORE INSERT ON public.claim_attribution_assessments
            FOR EACH ROW EXECUTE FUNCTION public.fn_guard_assessment_insert();

        CREATE OR REPLACE FUNCTION public.fn_get_assessment_source_parts(p_assessment_id uuid)
        RETURNS TABLE(refurb_part_id uuid)
        LANGUAGE sql
        STABLE
        SET search_path = pg_catalog, public
        AS $$
            SELECT rp.id
            FROM public.claim_attribution_assessments caa
            JOIN public.warranty_claims wc ON wc.id = caa.warranty_claim_id
            JOIN public.refurb_records rr ON rr.vehicle_id = wc.vehicle_id
            JOIN public.refurb_parts rp ON rp.refurb_record_id = rr.id
            WHERE caa.id = p_assessment_id
              AND rp.created_at <= caa.source_cutoff_at
              AND (rp.superseded_at IS NULL OR rp.superseded_at > caa.source_cutoff_at)
              AND rr.created_at <= caa.source_cutoff_at
              AND (rr.superseded_at IS NULL OR rr.superseded_at > caa.source_cutoff_at);
        $$;

        CREATE OR REPLACE FUNCTION public.fn_verify_assessment_by_id(p_assessment_id uuid)
        RETURNS void
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_assessment public.claim_attribution_assessments%ROWTYPE;
            v_claim public.warranty_claims%ROWTYPE;
            v_total_links integer;
            v_eligible_links integer;
            v_competing_links integer;
            v_high_links integer;
        BEGIN
            SELECT * INTO v_assessment
            FROM public.claim_attribution_assessments
            WHERE id = p_assessment_id;

            IF NOT FOUND THEN
                RAISE EXCEPTION 'Assessment % missing during verification', p_assessment_id
                    USING ERRCODE = '23514';
            END IF;

            SELECT * INTO v_claim
            FROM public.warranty_claims
            WHERE id = v_assessment.warranty_claim_id;

            IF v_claim.failure_occurred_at IS NULL THEN
                RAISE EXCEPTION 'Claim % failure_occurred_at cannot be NULL', v_claim.id USING ERRCODE = '23514';
            END IF;

            -- Direction 2: every link must be in the exact source set valid at source_cutoff_at (and same vehicle)
            IF EXISTS (
                SELECT 1
                FROM public.claim_part_links cpl
                WHERE cpl.assessment_id = p_assessment_id
                  AND NOT EXISTS (
                      SELECT 1
                      FROM public.refurb_parts rp
                      JOIN public.refurb_records rr ON rr.id = rp.refurb_record_id
                      WHERE rp.id = cpl.refurb_part_id
                        AND rr.vehicle_id = v_claim.vehicle_id
                        AND rp.created_at <= v_assessment.source_cutoff_at
                        AND (rp.superseded_at IS NULL OR rp.superseded_at > v_assessment.source_cutoff_at)
                        AND rr.created_at <= v_assessment.source_cutoff_at
                        AND (rr.superseded_at IS NULL OR rr.superseded_at > v_assessment.source_cutoff_at)
                  )
            ) THEN
                RAISE EXCEPTION 'Assessment % links part outside vehicle % source boundary at %',
                    p_assessment_id, v_claim.vehicle_id, v_assessment.source_cutoff_at USING ERRCODE = '23514';
            END IF;

            -- Direction 1: every source part valid on claim vehicle at source_cutoff_at must be in claim_part_links
            IF EXISTS (
                SELECT 1
                FROM public.refurb_parts rp
                JOIN public.refurb_records rr ON rr.id = rp.refurb_record_id
                WHERE rr.vehicle_id = v_claim.vehicle_id
                  AND rp.created_at <= v_assessment.source_cutoff_at
                  AND (rp.superseded_at IS NULL OR rp.superseded_at > v_assessment.source_cutoff_at)
                  AND rr.created_at <= v_assessment.source_cutoff_at
                  AND (rr.superseded_at IS NULL OR rr.superseded_at > v_assessment.source_cutoff_at)
                  AND NOT EXISTS (
                      SELECT 1
                      FROM public.claim_part_links cpl
                      WHERE cpl.assessment_id = p_assessment_id
                        AND cpl.refurb_part_id = rp.id
                  )
            ) THEN
                RAISE EXCEPTION 'Incomplete assessment %: missing vehicle refurb_part valid at cutoff %',
                    p_assessment_id, v_assessment.source_cutoff_at USING ERRCODE = '23514';
            END IF;

            -- Exhaustive temporal status matrix against exact persisted source version [installed_at, removed_at]
            IF EXISTS (
                SELECT 1
                FROM public.claim_part_links cpl
                JOIN public.refurb_parts rp ON rp.id = cpl.refurb_part_id
                WHERE cpl.assessment_id = p_assessment_id
                  AND rp.installed_at IS NULL
            ) THEN
                RAISE EXCEPTION 'Temporal violation in assessment %: installed_at cannot be NULL',
                    p_assessment_id USING ERRCODE = '23514';
            END IF;

            IF EXISTS (
                SELECT 1
                FROM public.claim_part_links cpl
                JOIN public.refurb_parts rp ON rp.id = cpl.refurb_part_id
                WHERE cpl.assessment_id = p_assessment_id
                  AND (
                      rp.installed_at <= v_claim.failure_occurred_at
                      AND (rp.removed_at IS NULL OR v_claim.failure_occurred_at <= rp.removed_at)
                  )
                  AND cpl.attribution_status = 'EXCLUDED_TEMPORAL'
            ) THEN
                RAISE EXCEPTION 'Temporal violation in assessment %: eligible part marked EXCLUDED_TEMPORAL',
                    p_assessment_id USING ERRCODE = '23514';
            END IF;

            IF EXISTS (
                SELECT 1
                FROM public.claim_part_links cpl
                JOIN public.refurb_parts rp ON rp.id = cpl.refurb_part_id
                WHERE cpl.assessment_id = p_assessment_id
                  AND NOT (
                      rp.installed_at <= v_claim.failure_occurred_at
                      AND (rp.removed_at IS NULL OR v_claim.failure_occurred_at <= rp.removed_at)
                  )
                  AND cpl.attribution_status <> 'EXCLUDED_TEMPORAL'
            ) THEN
                RAISE EXCEPTION 'Temporal violation in assessment %: ineligible part must be EXCLUDED_TEMPORAL',
                    p_assessment_id USING ERRCODE = '23514';
            END IF;

            SELECT
                COUNT(*),
                COUNT(*) FILTER (WHERE attribution_status IN ('CANDIDATE', 'AMBIGUOUS')),
                COUNT(*) FILTER (WHERE is_competing_candidate = true),
                COUNT(*) FILTER (
                    WHERE attribution_status = 'CANDIDATE'
                      AND confidence_level = 'HIGH'
                      AND evidence_strength IN ('SERIAL_EXACT', 'PART_SKU_EXACT')
                      AND compatibility_status = 'MATCHED'
                      AND is_competing_candidate = false
                      AND requires_human_review = false
                )
            INTO v_total_links, v_eligible_links, v_competing_links, v_high_links
            FROM public.claim_part_links
            WHERE assessment_id = p_assessment_id;

            IF v_assessment.evaluated_parts_count <> v_total_links
               OR v_assessment.eligible_candidates_count <> v_eligible_links
               OR v_assessment.competing_candidates_count <> v_competing_links THEN
                RAISE EXCEPTION 'Assessment % counts do not match persisted claim_part_links', p_assessment_id
                    USING ERRCODE = '23514';
            END IF;

            IF v_total_links = 0 AND (
                v_assessment.overall_status <> 'INSUFFICIENT_EVIDENCE'
                OR v_assessment.requires_human_review IS NOT TRUE
            ) THEN
                RAISE EXCEPTION 'Zero-part assessment % must be INSUFFICIENT_EVIDENCE with review required', p_assessment_id
                    USING ERRCODE = '23514';
            END IF;

            IF v_assessment.overall_status = 'ATTRIBUTED_HIGH' THEN
                IF v_assessment.candidate_evaluation_complete IS NOT TRUE
                   OR v_assessment.requires_human_review IS NOT FALSE
                   OR v_eligible_links <> 1
                   OR v_high_links <> 1
                   OR v_competing_links <> 0 THEN
                    RAISE EXCEPTION 'ATTRIBUTED_HIGH invariant violated on assessment %', p_assessment_id
                        USING ERRCODE = '23514';
                END IF;
            END IF;
        END;
        $$;

        REVOKE ALL ON FUNCTION public.fn_verify_source_supersession_chain() FROM PUBLIC;
        REVOKE ALL ON FUNCTION public.fn_guard_assessment_insert() FROM PUBLIC;
        REVOKE ALL ON FUNCTION public.fn_lock_vehicle_for_assessment(uuid) FROM PUBLIC;
        REVOKE ALL ON FUNCTION public.fn_get_assessment_source_parts(uuid) FROM PUBLIC;

        GRANT EXECUTE ON FUNCTION public.fn_lock_vehicle_for_assessment(uuid) TO vutto_app;
        GRANT EXECUTE ON FUNCTION public.fn_get_assessment_source_parts(uuid) TO vutto_app;
        GRANT EXECUTE ON FUNCTION public.fn_verify_assessment_by_id(uuid) TO vutto_app;
        """
    )


def downgrade() -> None:
    # Note: Downgrading drops 0002's superseded_at and source_cutoff_at metadata columns
    # and restores 0001's trigger/function definitions; any 0002-specific cutoff history is removed.
    op.execute(
        """
        REVOKE ALL ON FUNCTION public.fn_get_assessment_source_parts(uuid) FROM vutto_app;
        REVOKE ALL ON FUNCTION public.fn_lock_vehicle_for_assessment(uuid) FROM vutto_app;

        DROP FUNCTION IF EXISTS public.fn_get_assessment_source_parts(uuid);
        DROP TRIGGER IF EXISTS trg_assessments_insert_guard ON public.claim_attribution_assessments;
        DROP FUNCTION IF EXISTS public.fn_guard_assessment_insert();
        DROP FUNCTION IF EXISTS public.fn_lock_vehicle_for_assessment(uuid);

        DROP TRIGGER IF EXISTS trg_warranty_claims_verify_chain ON public.warranty_claims;
        DROP TRIGGER IF EXISTS trg_refurb_parts_verify_chain ON public.refurb_parts;
        DROP TRIGGER IF EXISTS trg_refurb_records_verify_chain ON public.refurb_records;
        DROP FUNCTION IF EXISTS public.fn_verify_source_supersession_chain();
        """
    )

    for tbl, _logical_col in (
        ("warranty_claims", "logical_claim_id"),
        ("refurb_parts", "logical_part_install_id"),
        ("refurb_records", "logical_refurb_id"),
    ):
        op.drop_constraint(f"fk_{tbl}_superseded_by_same_logical", tbl, type_="foreignkey")
        op.drop_constraint(f"ck_{tbl}_current_superseded_pair", tbl, type_="check")
        op.drop_constraint(f"uq_{tbl}_superseded_by_id", tbl, type_="unique")
        op.drop_constraint(f"uq_{tbl}_id_logical", tbl, type_="unique")
        op.create_check_constraint(
            f"ck_{tbl}_current_superseded_pair",
            tbl,
            "(is_current = true AND superseded_by_id IS NULL) "
            "OR (is_current = false AND superseded_by_id IS NOT NULL)",
        )
        op.create_foreign_key(
            f"fk_{tbl}_superseded_by",
            tbl,
            tbl,
            ["superseded_by_id"],
            ["id"],
            ondelete="RESTRICT",
            deferrable=True,
            initially="DEFERRED",
        )
        op.execute(f"ALTER TABLE public.{tbl} ALTER COLUMN created_at DROP DEFAULT;")
        op.drop_column(tbl, "superseded_at")

    op.execute(
        "ALTER TABLE public.claim_attribution_assessments ALTER COLUMN evaluated_at DROP DEFAULT;"
    )
    op.drop_column("claim_attribution_assessments", "source_cutoff_at")

    # Restore 0001 functions
    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.fn_guard_versioned_source_insert()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_parent_current boolean;
        BEGIN
            IF current_user <> 'vutto_migrator' THEN
                IF NEW.record_version <> 1
                   OR NEW.is_current IS NOT TRUE
                   OR NEW.superseded_by_id IS NOT NULL
                   OR NEW.correction_reason IS NOT NULL THEN
                    RAISE EXCEPTION 'Direct INSERT into % must create record_version=1, is_current=true', TG_TABLE_NAME
                        USING ERRCODE = '42501';
                END IF;
            END IF;

            IF TG_TABLE_NAME = 'refurb_parts' THEN
                IF NEW.record_version = 1 AND NEW.logical_part_install_id <> NEW.id THEN
                    RAISE EXCEPTION 'Initial refurb_parts must set logical_part_install_id = id'
                        USING ERRCODE = '23514';
                END IF;
                SELECT is_current INTO v_parent_current
                FROM public.refurb_records WHERE id = NEW.refurb_record_id;
                IF NEW.is_current AND v_parent_current IS NOT TRUE THEN
                    RAISE EXCEPTION 'Current refurb_part cannot attach to superseded refurb_record %', NEW.refurb_record_id
                        USING ERRCODE = '23514';
                END IF;
            ELSIF TG_TABLE_NAME = 'refurb_records' THEN
                IF NEW.record_version = 1 AND NEW.logical_refurb_id <> NEW.id THEN
                    RAISE EXCEPTION 'Initial refurb_records must set logical_refurb_id = id'
                        USING ERRCODE = '23514';
                END IF;
            ELSIF TG_TABLE_NAME = 'warranty_claims' THEN
                IF NEW.record_version = 1 AND NEW.logical_claim_id <> NEW.id THEN
                    RAISE EXCEPTION 'Initial warranty_claims must set logical_claim_id = id'
                        USING ERRCODE = '23514';
                END IF;
            END IF;
            RETURN NEW;
        END;
        $$;

        CREATE OR REPLACE FUNCTION public.fn_guard_versioned_source_dml()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION 'DELETE prohibited on historical source table %', TG_TABLE_NAME
                    USING ERRCODE = '42501';
            END IF;
            IF current_user <> 'vutto_migrator' THEN
                RAISE EXCEPTION 'Direct UPDATE prohibited on %; use controlled correction function', TG_TABLE_NAME
                    USING ERRCODE = '42501';
            END IF;
            IF OLD.is_current IS FALSE THEN
                RAISE EXCEPTION 'Superseded source row % in % is immutable', OLD.id, TG_TABLE_NAME
                    USING ERRCODE = '42501';
            END IF;
            IF NEW.is_current IS NOT FALSE OR NEW.superseded_by_id IS NULL THEN
                RAISE EXCEPTION 'Only supersession (is_current=false, superseded_by_id=NEW) is permitted on %', TG_TABLE_NAME
                    USING ERRCODE = '42501';
            END IF;
            RETURN NEW;
        END;
        $$;

        CREATE OR REPLACE FUNCTION public.correct_refurb_part(
            p_part_install_id uuid, p_actor_id uuid, p_reason text,
            p_installed_at timestamptz DEFAULT NULL, p_removed_at timestamptz DEFAULT NULL,
            p_set_removed_at boolean DEFAULT false, p_removal_reason text DEFAULT NULL,
            p_part_category varchar DEFAULT NULL, p_serial_no varchar DEFAULT NULL,
            p_set_serial_no boolean DEFAULT false, p_batch_no varchar DEFAULT NULL,
            p_set_batch_no boolean DEFAULT false, p_refurb_record_id uuid DEFAULT NULL
        ) RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
        DECLARE
            v_actor_role varchar(24); v_actor_active boolean;
            v_old public.refurb_parts%ROWTYPE; v_old_vehicle_id uuid;
            v_target_rr_id uuid; v_new_vehicle_id uuid; v_target_rr_current boolean;
            v_new_id uuid := gen_random_uuid(); v_now timestamptz := clock_timestamp(); v_lock_vid uuid;
        BEGIN
            SELECT role, is_active INTO v_actor_role, v_actor_active FROM public.users WHERE id = p_actor_id;
            IF NOT FOUND OR v_actor_active IS NOT TRUE OR v_actor_role NOT IN ('ADMIN', 'ANALYST') THEN
                RAISE EXCEPTION 'Unauthorized actor %', p_actor_id USING ERRCODE = '42501';
            END IF;
            SELECT rr.vehicle_id INTO v_old_vehicle_id FROM public.refurb_parts rp JOIN public.refurb_records rr ON rr.id = rp.refurb_record_id WHERE rp.id = p_part_install_id;
            v_target_rr_id := COALESCE(p_refurb_record_id, (SELECT refurb_record_id FROM public.refurb_parts WHERE id = p_part_install_id));
            SELECT vehicle_id, is_current INTO v_new_vehicle_id, v_target_rr_current FROM public.refurb_records WHERE id = v_target_rr_id;
            FOR v_lock_vid IN SELECT id FROM public.vehicles WHERE id IN (v_old_vehicle_id, v_new_vehicle_id) ORDER BY id FOR UPDATE LOOP NULL; END LOOP;
            SELECT * INTO v_old FROM public.refurb_parts WHERE id = p_part_install_id FOR UPDATE;
            UPDATE public.refurb_parts SET is_current = false, superseded_by_id = v_new_id WHERE id = v_old.id;
            INSERT INTO public.refurb_parts (
                id, logical_part_install_id, record_version, is_current, superseded_by_id, correction_reason,
                refurb_record_id, part_id, vendor_id, part_category, serial_no, batch_no,
                installed_at, removed_at, removal_reason, created_at
            ) VALUES (
                v_new_id, v_old.logical_part_install_id, v_old.record_version + 1, true, NULL, p_reason,
                v_target_rr_id, v_old.part_id, v_old.vendor_id, COALESCE(p_part_category, v_old.part_category),
                CASE WHEN p_set_serial_no THEN p_serial_no ELSE v_old.serial_no END,
                CASE WHEN p_set_batch_no THEN p_batch_no ELSE v_old.batch_no END,
                COALESCE(p_installed_at, v_old.installed_at),
                CASE WHEN p_set_removed_at THEN p_removed_at ELSE v_old.removed_at END,
                COALESCE(p_removal_reason, v_old.removal_reason), v_now
            );
            RETURN v_new_id;
        END;
        $$;

        CREATE OR REPLACE FUNCTION public.correct_refurb_record(
            p_refurb_record_id uuid, p_actor_id uuid, p_reason text,
            p_vehicle_id uuid DEFAULT NULL, p_started_at timestamptz DEFAULT NULL,
            p_completed_at timestamptz DEFAULT NULL, p_set_completed_at boolean DEFAULT false,
            p_facility_code varchar DEFAULT NULL, p_status varchar DEFAULT NULL
        ) RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
        DECLARE
            v_actor_role varchar(24); v_actor_active boolean;
            v_old public.refurb_records%ROWTYPE; v_old_vehicle_id uuid; v_new_vehicle_id uuid;
            v_new_id uuid := gen_random_uuid(); v_now timestamptz := clock_timestamp();
            v_lock_vid uuid; v_part public.refurb_parts%ROWTYPE; v_new_part_id uuid;
        BEGIN
            SELECT role, is_active INTO v_actor_role, v_actor_active FROM public.users WHERE id = p_actor_id;
            IF NOT FOUND OR v_actor_active IS NOT TRUE OR v_actor_role NOT IN ('ADMIN', 'ANALYST') THEN
                RAISE EXCEPTION 'Unauthorized actor %', p_actor_id USING ERRCODE = '42501';
            END IF;
            SELECT vehicle_id INTO v_old_vehicle_id FROM public.refurb_records WHERE id = p_refurb_record_id;
            v_new_vehicle_id := COALESCE(p_vehicle_id, v_old_vehicle_id);
            FOR v_lock_vid IN SELECT id FROM public.vehicles WHERE id IN (v_old_vehicle_id, v_new_vehicle_id) ORDER BY id FOR UPDATE LOOP NULL; END LOOP;
            SELECT * INTO v_old FROM public.refurb_records WHERE id = p_refurb_record_id FOR UPDATE;
            UPDATE public.refurb_records SET is_current = false, superseded_by_id = v_new_id WHERE id = v_old.id;
            INSERT INTO public.refurb_records (
                id, logical_refurb_id, record_version, is_current, superseded_by_id, correction_reason,
                refurb_code, vehicle_id, started_at, completed_at, facility_code, status, created_at
            ) VALUES (
                v_new_id, v_old.logical_refurb_id, v_old.record_version + 1, true, NULL, p_reason,
                v_old.refurb_code, v_new_vehicle_id, COALESCE(p_started_at, v_old.started_at),
                CASE WHEN p_set_completed_at THEN p_completed_at ELSE v_old.completed_at END,
                COALESCE(p_facility_code, v_old.facility_code), COALESCE(p_status, v_old.status), v_now
            );
            FOR v_part IN SELECT * FROM public.refurb_parts WHERE refurb_record_id = v_old.id AND is_current = true ORDER BY id FOR UPDATE LOOP
                v_new_part_id := gen_random_uuid();
                UPDATE public.refurb_parts SET is_current = false, superseded_by_id = v_new_part_id WHERE id = v_part.id;
                INSERT INTO public.refurb_parts (
                    id, logical_part_install_id, record_version, is_current, superseded_by_id, correction_reason,
                    refurb_record_id, part_id, vendor_id, part_category, serial_no, batch_no,
                    installed_at, removed_at, removal_reason, created_at
                ) VALUES (
                    v_new_part_id, v_part.logical_part_install_id, v_part.record_version + 1, true, NULL,
                    'Parent refurb_record superseded by ' || v_new_id::text, v_new_id, v_part.part_id,
                    v_part.vendor_id, v_part.part_category, v_part.serial_no, v_part.batch_no,
                    v_part.installed_at, v_part.removed_at, v_part.removal_reason, v_now
                );
            END LOOP;
            RETURN v_new_id;
        END;
        $$;

        CREATE OR REPLACE FUNCTION public.correct_warranty_claim(
            p_claim_id uuid, p_actor_id uuid, p_reason text,
            p_vehicle_id uuid DEFAULT NULL, p_refurb_record_id uuid DEFAULT NULL,
            p_failure_occurred_at timestamptz DEFAULT NULL, p_failure_category varchar DEFAULT NULL,
            p_symptom_summary text DEFAULT NULL, p_status varchar DEFAULT NULL
        ) RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
        DECLARE
            v_actor_role varchar(24); v_actor_active boolean;
            v_old public.warranty_claims%ROWTYPE; v_old_vehicle_id uuid; v_new_vehicle_id uuid;
            v_new_id uuid := gen_random_uuid(); v_now timestamptz := clock_timestamp(); v_lock_vid uuid;
        BEGIN
            SELECT role, is_active INTO v_actor_role, v_actor_active FROM public.users WHERE id = p_actor_id;
            IF NOT FOUND OR v_actor_active IS NOT TRUE OR v_actor_role NOT IN ('ADMIN', 'ANALYST') THEN
                RAISE EXCEPTION 'Unauthorized actor %', p_actor_id USING ERRCODE = '42501';
            END IF;
            SELECT vehicle_id INTO v_old_vehicle_id FROM public.warranty_claims WHERE id = p_claim_id;
            v_new_vehicle_id := COALESCE(p_vehicle_id, v_old_vehicle_id);
            FOR v_lock_vid IN SELECT id FROM public.vehicles WHERE id IN (v_old_vehicle_id, v_new_vehicle_id) ORDER BY id FOR UPDATE LOOP NULL; END LOOP;
            SELECT * INTO v_old FROM public.warranty_claims WHERE id = p_claim_id FOR UPDATE;
            UPDATE public.warranty_claims SET is_current = false, superseded_by_id = v_new_id WHERE id = v_old.id;
            INSERT INTO public.warranty_claims (
                id, logical_claim_id, record_version, is_current, superseded_by_id, correction_reason,
                claim_code, source_event_id, payload_hash, vehicle_id, refurb_record_id,
                failure_occurred_at, reported_at, failure_category, symptom_summary, status, created_at
            ) VALUES (
                v_new_id, v_old.logical_claim_id, v_old.record_version + 1, true, NULL, p_reason,
                v_old.claim_code, v_old.source_event_id, v_old.payload_hash, v_new_vehicle_id,
                COALESCE(p_refurb_record_id, v_old.refurb_record_id),
                COALESCE(p_failure_occurred_at, v_old.failure_occurred_at), v_old.reported_at,
                COALESCE(p_failure_category, v_old.failure_category),
                COALESCE(p_symptom_summary, v_old.symptom_summary), COALESCE(p_status, v_old.status), v_now
            );
            RETURN v_new_id;
        END;
        $$;

        CREATE OR REPLACE FUNCTION public.fn_verify_assessment_by_id(p_assessment_id uuid)
        RETURNS void LANGUAGE plpgsql SET search_path = pg_catalog, public AS $$
        DECLARE
            v_assessment public.claim_attribution_assessments%ROWTYPE;
            v_claim public.warranty_claims%ROWTYPE;
            v_total_links integer; v_eligible_links integer; v_competing_links integer; v_high_links integer;
        BEGIN
            SELECT * INTO v_assessment FROM public.claim_attribution_assessments WHERE id = p_assessment_id;
            IF NOT FOUND THEN RAISE EXCEPTION 'Assessment % missing', p_assessment_id USING ERRCODE = '23514'; END IF;
            SELECT * INTO v_claim FROM public.warranty_claims WHERE id = v_assessment.warranty_claim_id;
            IF EXISTS (
                SELECT 1 FROM public.claim_part_links cpl WHERE cpl.assessment_id = p_assessment_id
                  AND NOT EXISTS (SELECT 1 FROM public.refurb_parts rp JOIN public.refurb_records rr ON rr.id = rp.refurb_record_id WHERE rp.id = cpl.refurb_part_id AND rr.vehicle_id = v_claim.vehicle_id)
            ) THEN RAISE EXCEPTION 'Cross-vehicle link' USING ERRCODE = '23514'; END IF;
            IF EXISTS (
                SELECT 1 FROM public.refurb_parts rp JOIN public.refurb_records rr ON rr.id = rp.refurb_record_id
                WHERE rr.vehicle_id = v_claim.vehicle_id AND rr.is_current = true AND rp.is_current = true
                  AND NOT EXISTS (SELECT 1 FROM public.claim_part_links cpl WHERE cpl.assessment_id = p_assessment_id AND cpl.refurb_part_id = rp.id)
            ) THEN RAISE EXCEPTION 'Incomplete assessment' USING ERRCODE = '23514'; END IF;
            IF EXISTS (
                SELECT 1 FROM public.claim_part_links cpl JOIN public.refurb_parts rp ON rp.id = cpl.refurb_part_id
                WHERE cpl.assessment_id = p_assessment_id AND (rp.installed_at <= v_claim.failure_occurred_at AND (rp.removed_at IS NULL OR v_claim.failure_occurred_at <= rp.removed_at))
                  AND cpl.attribution_status = 'EXCLUDED_TEMPORAL'
            ) THEN RAISE EXCEPTION 'Temporal violation' USING ERRCODE = '23514'; END IF;
            IF EXISTS (
                SELECT 1 FROM public.claim_part_links cpl JOIN public.refurb_parts rp ON rp.id = cpl.refurb_part_id
                WHERE cpl.assessment_id = p_assessment_id AND NOT (rp.installed_at <= v_claim.failure_occurred_at AND (rp.removed_at IS NULL OR v_claim.failure_occurred_at <= rp.removed_at))
                  AND cpl.attribution_status <> 'EXCLUDED_TEMPORAL'
            ) THEN RAISE EXCEPTION 'Temporal violation' USING ERRCODE = '23514'; END IF;
            SELECT COUNT(*), COUNT(*) FILTER (WHERE attribution_status IN ('CANDIDATE', 'AMBIGUOUS')),
                   COUNT(*) FILTER (WHERE is_competing_candidate = true),
                   COUNT(*) FILTER (WHERE attribution_status = 'CANDIDATE' AND confidence_level = 'HIGH' AND evidence_strength IN ('SERIAL_EXACT', 'PART_SKU_EXACT') AND compatibility_status = 'MATCHED' AND is_competing_candidate = false AND requires_human_review = false)
            INTO v_total_links, v_eligible_links, v_competing_links, v_high_links
            FROM public.claim_part_links WHERE assessment_id = p_assessment_id;
            IF v_assessment.evaluated_parts_count <> v_total_links OR v_assessment.eligible_candidates_count <> v_eligible_links OR v_assessment.competing_candidates_count <> v_competing_links THEN
                RAISE EXCEPTION 'Count mismatch' USING ERRCODE = '23514';
            END IF;
            IF v_assessment.overall_status = 'ATTRIBUTED_HIGH' AND (v_assessment.candidate_evaluation_complete IS NOT TRUE OR v_assessment.requires_human_review IS NOT FALSE OR v_eligible_links <> 1 OR v_high_links <> 1 OR v_competing_links <> 0) THEN
                RAISE EXCEPTION 'ATTRIBUTED_HIGH violated' USING ERRCODE = '23514';
            END IF;
        END;
        $$;
        """
    )
