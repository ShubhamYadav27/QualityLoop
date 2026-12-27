"""Harden warranty claim lifecycle, refurbishment association, and append-only evidence/events.

Revision ID: 0005_m4_traceability_hardening
Revises: 0004_m3_integrity_hardening
Create Date: 2026-12-27 20:40:00+05:30
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0005_m4_traceability_hardening"
down_revision: str | Sequence[str] | None = "0004_m3_integrity_hardening"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # ------------------------------------------------------------------
    # 1. Pre-migration data validation (fail loudly; never rewrite rows)
    # ------------------------------------------------------------------
    op.execute(
        """
        DO $$
        DECLARE
            v_bad_ids text;
        BEGIN
            SELECT string_agg(id::text, ', ' ORDER BY id)
            INTO v_bad_ids
            FROM public.service_events
            WHERE event_type !~ '^[A-Z0-9_]+$'
               OR event_type ~ '[[:space:][:cntrl:]]';
            IF v_bad_ids IS NOT NULL THEN
                RAISE EXCEPTION
                    'Cannot add ck_service_events_event_type_norm; invalid service_events ids: %',
                    v_bad_ids USING ERRCODE = '23514';
            END IF;

            SELECT string_agg(id::text, ', ' ORDER BY id)
            INTO v_bad_ids
            FROM public.claim_evidence
            WHERE evidence_type !~ '^[A-Z0-9_]+$'
               OR evidence_type ~ '[[:space:][:cntrl:]]';
            IF v_bad_ids IS NOT NULL THEN
                RAISE EXCEPTION
                    'Cannot add ck_claim_evidence_evidence_type_norm; invalid claim_evidence ids: %',
                    v_bad_ids USING ERRCODE = '23514';
            END IF;

            SELECT string_agg(id::text, ', ' ORDER BY id)
            INTO v_bad_ids
            FROM public.claim_evidence
            WHERE target_part_category IS NOT NULL
              AND (
                  target_part_category !~ '^[A-Z0-9_]+$'
                  OR target_part_category ~ '[[:space:][:cntrl:]]'
              );
            IF v_bad_ids IS NOT NULL THEN
                RAISE EXCEPTION
                    'Cannot add ck_claim_evidence_part_category_norm; invalid claim_evidence ids: %',
                    v_bad_ids USING ERRCODE = '23514';
            END IF;

            SELECT string_agg(id::text, ', ' ORDER BY id)
            INTO v_bad_ids
            FROM public.warranty_claims
            WHERE record_version = 1
              AND status <> 'OPEN';
            IF v_bad_ids IS NOT NULL THEN
                RAISE EXCEPTION
                    'Pre-migration check failed: initial v1 warranty_claims must have status OPEN; ids: %',
                    v_bad_ids USING ERRCODE = '23514';
            END IF;

            SELECT string_agg(wc.id::text, ', ' ORDER BY wc.id)
            INTO v_bad_ids
            FROM public.warranty_claims wc
            JOIN public.refurb_records rr ON rr.id = wc.refurb_record_id
            WHERE wc.refurb_record_id IS NOT NULL
              AND rr.vehicle_id IS DISTINCT FROM wc.vehicle_id;
            IF v_bad_ids IS NOT NULL THEN
                RAISE EXCEPTION
                    'Pre-migration check failed: warranty_claims reference wrong-vehicle refurb_records; ids: %',
                    v_bad_ids USING ERRCODE = '23514';
            END IF;
        END $$;
        """
    )

    # ------------------------------------------------------------------
    # 2. Enforce normalized uppercase codes on service_events & claim_evidence
    # ------------------------------------------------------------------
    op.execute(
        """
        ALTER TABLE public.service_events
            ADD CONSTRAINT ck_service_events_event_type_norm CHECK (
                event_type ~ '^[A-Z0-9_]+$'
                AND event_type !~ '[[:space:][:cntrl:]]'
            );

        ALTER TABLE public.claim_evidence
            ADD CONSTRAINT ck_claim_evidence_evidence_type_norm CHECK (
                evidence_type ~ '^[A-Z0-9_]+$'
                AND evidence_type !~ '[[:space:][:cntrl:]]'
            );

        ALTER TABLE public.claim_evidence
            ADD CONSTRAINT ck_claim_evidence_part_category_norm CHECK (
                target_part_category IS NULL
                OR (
                    target_part_category ~ '^[A-Z0-9_]+$'
                    AND target_part_category !~ '[[:space:][:cntrl:]]'
                )
            );
        """
    )

    # ------------------------------------------------------------------
    # 3. Make service_events & claim_evidence append-only (triggers + revoke UPDATE)
    # ------------------------------------------------------------------
    op.execute(
        """
        REVOKE UPDATE ON TABLE public.service_events FROM vutto_app, PUBLIC;
        REVOKE UPDATE ON TABLE public.claim_evidence FROM vutto_app, PUBLIC;

        CREATE TRIGGER trg_service_events_immutable
            BEFORE UPDATE OR DELETE ON public.service_events
            FOR EACH ROW EXECUTE FUNCTION public.fn_prevent_update_or_delete();

        CREATE TRIGGER trg_service_events_no_truncate
            BEFORE TRUNCATE ON public.service_events
            FOR EACH STATEMENT EXECUTE FUNCTION public.fn_prevent_truncate();

        CREATE TRIGGER trg_claim_evidence_immutable
            BEFORE UPDATE OR DELETE ON public.claim_evidence
            FOR EACH ROW EXECUTE FUNCTION public.fn_prevent_update_or_delete();

        CREATE TRIGGER trg_claim_evidence_no_truncate
            BEFORE TRUNCATE ON public.claim_evidence
            FOR EACH STATEMENT EXECUTE FUNCTION public.fn_prevent_truncate();
        """
    )

    # ------------------------------------------------------------------
    # 4. Harden warranty_claims INSERT guard (initial OPEN + refurb consistency)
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
            v_prev_refurb_record_id uuid;
            v_existing_logical_id uuid;
            v_refurb_vehicle_id uuid;
            v_refurb_current boolean;
            v_lock_k1 integer;
            v_lock_k2 integer;
            v_max_cutoff timestamptz;
        BEGIN
            -- Unconditional across ALL roles, including vutto_migrator:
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
                -- Vehicle-level lock protocol for candidate-set-changing INSERT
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
                    IF NEW.status <> 'OPEN' THEN
                        RAISE EXCEPTION 'Initial warranty_claims v1 row % must start with status OPEN', NEW.id
                            USING ERRCODE = '23514';
                    END IF;
                ELSE
                    SELECT is_current, superseded_by_id, superseded_at, source_event_id, payload_hash, refurb_record_id
                    INTO v_prev_is_current, v_prev_superseded_by, v_prev_superseded_at,
                         v_prev_source_event_id, v_prev_payload_hash, v_prev_refurb_record_id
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

                IF NEW.refurb_record_id IS NOT NULL THEN
                    -- Canonical lock order before checking/locking refurb_records: vehicles -> refurb_records
                    PERFORM 1 FROM public.vehicles WHERE id = NEW.vehicle_id FOR KEY SHARE;
                    IF NOT FOUND THEN
                        RAISE EXCEPTION 'Vehicle % not found for warranty_claim %',
                            NEW.vehicle_id, NEW.id
                            USING ERRCODE = '23503', CONSTRAINT = 'fk_warranty_claims_vehicle_id';
                    END IF;

                    SELECT vehicle_id, is_current
                    INTO v_refurb_vehicle_id, v_refurb_current
                    FROM public.refurb_records
                    WHERE id = NEW.refurb_record_id;

                    IF NOT FOUND THEN
                        RAISE EXCEPTION 'Refurbishment record % not found', NEW.refurb_record_id
                            USING ERRCODE = '23503', CONSTRAINT = 'fk_warranty_claims_refurb_record_id';
                    END IF;

                    IF v_refurb_vehicle_id IS DISTINCT FROM NEW.vehicle_id THEN
                        RAISE EXCEPTION 'Warranty claim vehicle_id % does not match refurb_record % vehicle_id %',
                            NEW.vehicle_id, NEW.refurb_record_id, v_refurb_vehicle_id
                            USING ERRCODE = '23514';
                    END IF;

                    IF (NEW.record_version = 1 OR NEW.refurb_record_id IS DISTINCT FROM v_prev_refurb_record_id)
                       AND v_refurb_current IS NOT TRUE THEN
                        RAISE EXCEPTION 'Warranty claim % cannot reference superseded refurb_record %',
                            NEW.id, NEW.refurb_record_id
                            USING ERRCODE = '23514';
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

    # ------------------------------------------------------------------
    # 5. Harden public.correct_warranty_claim(...) lifecycle & audit state
    # ------------------------------------------------------------------
    op.execute(
        """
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
            v_next_refurb_record_id uuid;
            v_rr_vehicle_id uuid;
            v_rr_current boolean;
            v_next_failure_occurred_at timestamptz;
            v_next_failure_category varchar(64);
            v_next_symptom_summary text;
            v_next_status varchar(24);
            v_new_id uuid := gen_random_uuid();
            v_now timestamptz;
            v_max_cutoff timestamptz;
            v_lock_vid uuid;
        BEGIN
            IF p_reason IS NULL OR p_reason !~ '[^[:space:]]' THEN
                RAISE EXCEPTION 'Non-blank correction_reason is required' USING ERRCODE = '22023';
            END IF;

            SELECT role, is_active INTO v_actor_role, v_actor_active
            FROM public.users
            WHERE id = p_actor_id
            FOR SHARE;
            IF NOT FOUND OR v_actor_active IS NOT TRUE OR v_actor_role NOT IN ('ADMIN', 'ANALYST') THEN
                RAISE EXCEPTION 'Unauthorized or inactive source-correction actor %', p_actor_id USING ERRCODE = '42501';
            END IF;

            SELECT vehicle_id INTO v_old_vehicle_id FROM public.warranty_claims WHERE id = p_claim_id;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'warranty_claims % not found', p_claim_id USING ERRCODE = 'P0002';
            END IF;
            v_new_vehicle_id := COALESCE(p_vehicle_id, v_old_vehicle_id);

            -- Canonical lock order: vehicles (ascending UUID) -> warranty_claims -> refurb_records
            FOR v_lock_vid IN
                SELECT id FROM public.vehicles WHERE id IN (v_old_vehicle_id, v_new_vehicle_id) ORDER BY id FOR UPDATE
            LOOP
                NULL;
            END LOOP;

            IF p_vehicle_id IS NOT NULL THEN
                PERFORM 1 FROM public.vehicles WHERE id = p_vehicle_id;
                IF NOT FOUND THEN
                    RAISE EXCEPTION 'Vehicle % not found', p_vehicle_id
                        USING ERRCODE = '23503', CONSTRAINT = 'fk_warranty_claims_vehicle_id';
                END IF;
            END IF;

            SELECT * INTO v_old FROM public.warranty_claims WHERE id = p_claim_id FOR UPDATE;
            IF v_old.is_current IS NOT TRUE THEN
                RAISE EXCEPTION 'warranty_claims % already superseded', p_claim_id USING ERRCODE = 'P0003';
            END IF;

            -- Enforce lifecycle state machine: OPEN -> UNDER_REVIEW -> CLOSED (no-op status allowed)
            v_next_status := COALESCE(p_status, v_old.status);
            IF v_next_status NOT IN ('OPEN', 'UNDER_REVIEW', 'CLOSED') THEN
                RAISE EXCEPTION 'Invalid warranty claim status %', v_next_status USING ERRCODE = '23514';
            END IF;
            IF v_next_status <> v_old.status THEN
                IF NOT (
                    (v_old.status = 'OPEN' AND v_next_status = 'UNDER_REVIEW')
                    OR (v_old.status = 'UNDER_REVIEW' AND v_next_status = 'CLOSED')
                ) THEN
                    RAISE EXCEPTION 'Invalid warranty claim status transition from % to %',
                        v_old.status, v_next_status USING ERRCODE = '23514';
                END IF;
            END IF;

            -- Protect logical claim lineage against vehicle reassignment after any attribution assessment
            IF v_new_vehicle_id IS DISTINCT FROM v_old.vehicle_id THEN
                IF EXISTS (
                    SELECT 1
                    FROM public.claim_attribution_assessments caa
                    JOIN public.warranty_claims wc ON wc.id = caa.warranty_claim_id
                    WHERE wc.logical_claim_id = v_old.logical_claim_id
                ) THEN
                    RAISE EXCEPTION 'Cannot change vehicle_id on logical claim % after attribution assessment exists',
                        v_old.logical_claim_id USING ERRCODE = '23514';
                END IF;
            END IF;

            -- Validate refurbishment association when supplied or retained across vehicle change
            v_next_refurb_record_id := COALESCE(p_refurb_record_id, v_old.refurb_record_id);
            IF p_refurb_record_id IS NOT NULL THEN
                SELECT vehicle_id, is_current
                INTO v_rr_vehicle_id, v_rr_current
                FROM public.refurb_records
                WHERE id = p_refurb_record_id
                FOR SHARE;

                IF NOT FOUND THEN
                    RAISE EXCEPTION 'Referenced refurb_record % not found', p_refurb_record_id
                        USING ERRCODE = '23503', CONSTRAINT = 'fk_warranty_claims_refurb_record_id';
                END IF;
                IF v_rr_current IS NOT TRUE THEN
                    RAISE EXCEPTION 'Referenced refurb_record % is superseded', p_refurb_record_id
                        USING ERRCODE = '23514';
                END IF;
                IF v_rr_vehicle_id IS DISTINCT FROM v_new_vehicle_id THEN
                    RAISE EXCEPTION 'Referenced refurb_record % vehicle_id % does not match claim vehicle_id %',
                        p_refurb_record_id, v_rr_vehicle_id, v_new_vehicle_id USING ERRCODE = '23514';
                END IF;
            ELSIF v_next_refurb_record_id IS NOT NULL THEN
                SELECT vehicle_id
                INTO v_rr_vehicle_id
                FROM public.refurb_records
                WHERE id = v_next_refurb_record_id
                FOR SHARE;

                IF NOT FOUND OR v_rr_vehicle_id IS DISTINCT FROM v_new_vehicle_id THEN
                    RAISE EXCEPTION 'Inherited refurb_record % vehicle_id % does not match claim vehicle_id %',
                        v_next_refurb_record_id, v_rr_vehicle_id, v_new_vehicle_id USING ERRCODE = '23514';
                END IF;
            END IF;

            v_next_failure_occurred_at := COALESCE(p_failure_occurred_at, v_old.failure_occurred_at);
            v_next_failure_category := COALESCE(p_failure_category, v_old.failure_category);
            v_next_symptom_summary := COALESCE(p_symptom_summary, v_old.symptom_summary);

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
                v_new_vehicle_id, v_next_refurb_record_id,
                v_next_failure_occurred_at,
                v_old.reported_at,
                v_next_failure_category,
                v_next_symptom_summary,
                v_next_status,
                v_now
            );

            INSERT INTO public.audit_logs (
                id, actor_user_id, actor_role, action, entity_type, entity_id,
                reason, before_state, after_state, created_at
            ) VALUES (
                gen_random_uuid(), p_actor_id, v_actor_role, 'WARRANTY_CLAIM_CORRECTED',
                'warranty_claim', v_new_id, p_reason,
                jsonb_build_object(
                    'superseded_id', v_old.id,
                    'logical_claim_id', v_old.logical_claim_id,
                    'record_version', v_old.record_version,
                    'status', v_old.status,
                    'vehicle_id', v_old.vehicle_id,
                    'refurb_record_id', v_old.refurb_record_id,
                    'failure_category', v_old.failure_category,
                    'failure_occurred_at', v_old.failure_occurred_at
                ),
                jsonb_build_object(
                    'current_id', v_new_id,
                    'logical_claim_id', v_old.logical_claim_id,
                    'record_version', v_old.record_version + 1,
                    'superseded_at', v_now,
                    'status', v_next_status,
                    'vehicle_id', v_new_vehicle_id,
                    'refurb_record_id', v_next_refurb_record_id,
                    'failure_category', v_next_failure_category,
                    'failure_occurred_at', v_next_failure_occurred_at
                ),
                v_now
            );

            RETURN v_new_id;
        END;
        $$;

        ALTER FUNCTION public.correct_warranty_claim(
            uuid, uuid, text, uuid, uuid, timestamptz, varchar, text, varchar
        ) OWNER TO vutto_migrator;

        REVOKE ALL ON FUNCTION public.correct_warranty_claim(
            uuid, uuid, text, uuid, uuid, timestamptz, varchar, text, varchar
        ) FROM PUBLIC;

        GRANT EXECUTE ON FUNCTION public.correct_warranty_claim(
            uuid, uuid, text, uuid, uuid, timestamptz, varchar, text, varchar
        ) TO vutto_app;
        """
    )


def downgrade() -> None:
    op.execute(
        """
        DROP TRIGGER IF EXISTS trg_claim_evidence_no_truncate ON public.claim_evidence;
        DROP TRIGGER IF EXISTS trg_claim_evidence_immutable ON public.claim_evidence;
        DROP TRIGGER IF EXISTS trg_service_events_no_truncate ON public.service_events;
        DROP TRIGGER IF EXISTS trg_service_events_immutable ON public.service_events;

        ALTER TABLE public.claim_evidence
            DROP CONSTRAINT IF EXISTS ck_claim_evidence_part_category_norm;
        ALTER TABLE public.claim_evidence
            DROP CONSTRAINT IF EXISTS ck_claim_evidence_evidence_type_norm;
        ALTER TABLE public.service_events
            DROP CONSTRAINT IF EXISTS ck_service_events_event_type_norm;

        GRANT UPDATE ON TABLE public.service_events TO vutto_app;
        GRANT UPDATE ON TABLE public.claim_evidence TO vutto_app;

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

        ALTER FUNCTION public.correct_warranty_claim(
            uuid, uuid, text, uuid, uuid, timestamptz, varchar, text, varchar
        ) OWNER TO vutto_migrator;

        REVOKE ALL ON FUNCTION public.correct_warranty_claim(
            uuid, uuid, text, uuid, uuid, timestamptz, varchar, text, varchar
        ) FROM PUBLIC;

        GRANT EXECUTE ON FUNCTION public.correct_warranty_claim(
            uuid, uuid, text, uuid, uuid, timestamptz, varchar, text, varchar
        ) TO vutto_app;
        """
    )
