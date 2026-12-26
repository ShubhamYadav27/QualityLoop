"""Enforce unconditional DB-assigned v1 source timestamps and initial-current state on INSERT.

Revision ID: 0003_milestone1_insert_guards
Revises: 0002_milestone1_dbre_invariants
Create Date: 2026-12-26 17:15:00+05:30
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0003_milestone1_insert_guards"
down_revision: str | Sequence[str] | None = "0002_milestone1_dbre_invariants"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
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
            -- Fix C (unconditional across ALL roles, including vutto_migrator):
            -- Every newly inserted versioned source row must start current with
            -- NULL supersession pointers so direct INSERTs cannot construct
            -- superseded rows or 2-row cycles bypassing AFTER UPDATE triggers.
            IF NEW.is_current IS NOT TRUE
               OR NEW.superseded_by_id IS NOT NULL
               OR NEW.superseded_at IS NOT NULL THEN
                RAISE EXCEPTION 'Inserted % row must start with is_current=true, superseded_by_id=NULL, superseded_at=NULL',
                    TG_TABLE_NAME USING ERRCODE = '23514';
            END IF;

            -- Direct runtime INSERTs (vutto_app) may only create initial v1 without correction_reason
            IF current_user <> 'vutto_migrator' THEN
                IF NEW.record_version <> 1
                   OR NEW.correction_reason IS NOT NULL THEN
                    RAISE EXCEPTION 'Direct INSERT into % must create record_version=1, is_current=true', TG_TABLE_NAME
                        USING ERRCODE = '42501';
                END IF;
                IF TG_TABLE_NAME = 'warranty_claims' THEN
                    NEW.created_at := clock_timestamp();
                END IF;
            END IF;

            IF TG_TABLE_NAME = 'refurb_records' THEN
                -- Vehicle-level lock protocol for candidate-set-changing INSERT (FOR NO KEY UPDATE conflicts with FOR SHARE)
                PERFORM 1 FROM public.vehicles WHERE id = NEW.vehicle_id FOR NO KEY UPDATE;

                SELECT COALESCE(MAX(caa.source_cutoff_at), '-infinity'::timestamptz)
                INTO v_max_cutoff
                FROM public.claim_attribution_assessments caa
                JOIN public.warranty_claims wc ON wc.id = caa.warranty_claim_id
                WHERE wc.vehicle_id = NEW.vehicle_id;

                IF NEW.record_version = 1 THEN
                    IF NEW.logical_refurb_id <> NEW.id
                       OR NEW.correction_reason IS NOT NULL THEN
                        RAISE EXCEPTION 'Invalid initial refurb_records v1 row %', NEW.id USING ERRCODE = '23514';
                    END IF;

                    -- Fix A (unconditional across ALL roles, including vutto_migrator):
                    -- Assign DB clock_timestamp() and advance strictly past any committed assessment cutoff.
                    NEW.created_at := clock_timestamp();
                    IF v_max_cutoff > '-infinity'::timestamptz THEN
                        NEW.created_at := GREATEST(NEW.created_at, v_max_cutoff + interval '1 microsecond');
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
                       OR NEW.created_at < v_prev_superseded_at
                       OR (v_max_cutoff > '-infinity'::timestamptz AND NEW.created_at <= v_max_cutoff) THEN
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

                SELECT COALESCE(MAX(caa.source_cutoff_at), '-infinity'::timestamptz)
                INTO v_max_cutoff
                FROM public.claim_attribution_assessments caa
                JOIN public.warranty_claims wc ON wc.id = caa.warranty_claim_id
                WHERE wc.vehicle_id = v_vehicle_id;

                IF NEW.is_current AND v_parent_current IS NOT TRUE THEN
                    RAISE EXCEPTION 'Current refurb_part cannot attach to superseded refurb_record %', NEW.refurb_record_id
                        USING ERRCODE = '23514';
                END IF;

                IF NEW.record_version = 1 THEN
                    IF NEW.logical_part_install_id <> NEW.id
                       OR NEW.correction_reason IS NOT NULL THEN
                        RAISE EXCEPTION 'Invalid initial refurb_parts v1 row %', NEW.id USING ERRCODE = '23514';
                    END IF;

                    -- Fix A (unconditional across ALL roles, including vutto_migrator):
                    -- Assign DB clock_timestamp() and advance strictly past any committed assessment cutoff.
                    NEW.created_at := clock_timestamp();
                    IF v_max_cutoff > '-infinity'::timestamptz THEN
                        NEW.created_at := GREATEST(NEW.created_at, v_max_cutoff + interval '1 microsecond');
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
                       OR NEW.created_at < v_prev_superseded_at
                       OR (v_max_cutoff > '-infinity'::timestamptz AND NEW.created_at <= v_max_cutoff) THEN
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
        ALTER FUNCTION public.fn_guard_versioned_source_insert() OWNER TO vutto_migrator;
        REVOKE ALL ON FUNCTION public.fn_guard_versioned_source_insert() FROM PUBLIC;
        """
    )


def downgrade() -> None:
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
        ALTER FUNCTION public.fn_guard_versioned_source_insert() OWNER TO vutto_migrator;
        REVOKE ALL ON FUNCTION public.fn_guard_versioned_source_insert() FROM PUBLIC;
        """
    )
