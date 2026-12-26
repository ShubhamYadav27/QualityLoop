"""Enforce refurb_parts removal consistency and vehicle_registration_history immutability.

Revision ID: 0004_m3_integrity_hardening
Revises: 0003_milestone1_insert_guards
Create Date: 2026-12-26 22:30:00+05:30
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0004_m3_integrity_hardening"
down_revision: str | Sequence[str] | None = "0003_milestone1_insert_guards"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        DO $$
        DECLARE
            v_bad_count bigint;
        BEGIN
            SELECT COUNT(*)
            INTO v_bad_count
            FROM public.refurb_parts
            WHERE NOT (
                (removed_at IS NULL AND removal_reason IS NULL)
                OR (
                    removed_at IS NOT NULL
                    AND removal_reason IS NOT NULL
                    AND removal_reason ~ '[^[:space:]]'::text
                )
            );

            IF v_bad_count > 0 THEN
                RAISE EXCEPTION
                    'Cannot add ck_refurb_parts_removal_consistency: % existing row(s) in public.refurb_parts violate removal consistency',
                    v_bad_count
                    USING ERRCODE = '23514';
            END IF;
        END;
        $$;

        ALTER TABLE public.refurb_parts
            ADD CONSTRAINT ck_refurb_parts_removal_consistency CHECK (
                (removed_at IS NULL AND removal_reason IS NULL)
                OR (
                    removed_at IS NOT NULL
                    AND removal_reason IS NOT NULL
                    AND removal_reason ~ '[^[:space:]]'::text
                )
            );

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
            v_next_installed_at timestamptz;
            v_next_removed_at timestamptz;
            v_next_removal_reason text;
        BEGIN
            IF p_reason IS NULL OR p_reason !~ '[^[:space:]]' THEN
                RAISE EXCEPTION 'Non-blank correction_reason is required' USING ERRCODE = '22023';
            END IF;

            IF p_removal_reason IS NOT NULL AND p_removal_reason !~ '[^[:space:]]' THEN
                RAISE EXCEPTION 'removal_reason cannot be blank' USING ERRCODE = '22023';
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

            v_target_rr_id := COALESCE(
                p_refurb_record_id,
                (SELECT refurb_record_id FROM public.refurb_parts WHERE id = p_part_install_id)
            );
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

            v_next_installed_at := COALESCE(p_installed_at, v_old.installed_at);
            v_next_removed_at := CASE WHEN p_set_removed_at THEN p_removed_at ELSE v_old.removed_at END;

            IF v_next_removed_at IS NULL THEN
                IF p_removal_reason IS NOT NULL THEN
                    RAISE EXCEPTION 'removal_reason requires a non-NULL removed_at timestamp'
                        USING ERRCODE = '22023';
                END IF;
                v_next_removal_reason := NULL;
            ELSE
                IF v_next_removed_at < v_next_installed_at THEN
                    RAISE EXCEPTION 'removed_at (%) cannot precede installed_at (%)',
                        v_next_removed_at, v_next_installed_at
                        USING ERRCODE = '23514';
                END IF;
                v_next_removal_reason := COALESCE(p_removal_reason, v_old.removal_reason);
                IF v_next_removal_reason IS NULL OR v_next_removal_reason !~ '[^[:space:]]' THEN
                    RAISE EXCEPTION 'Non-blank removal_reason is required when removed_at is set'
                        USING ERRCODE = '22023';
                END IF;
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
                v_next_installed_at,
                v_next_removed_at,
                v_next_removal_reason,
                v_now
            );

            INSERT INTO public.audit_logs (
                id, actor_user_id, actor_role, action, entity_type, entity_id,
                reason, before_state, after_state, created_at
            ) VALUES (
                gen_random_uuid(), p_actor_id, v_actor_role, 'REFURB_PART_CORRECTED',
                'refurb_part', v_new_id, p_reason,
                jsonb_build_object(
                    'superseded_id', v_old.id,
                    'record_version', v_old.record_version,
                    'removed_at', v_old.removed_at,
                    'removal_reason', v_old.removal_reason
                ),
                jsonb_build_object(
                    'current_id', v_new_id,
                    'record_version', v_old.record_version + 1,
                    'superseded_at', v_now,
                    'removed_at', v_next_removed_at,
                    'removal_reason', v_next_removal_reason
                ),
                v_now
            );

            RETURN v_new_id;
        END;
        $$;

        ALTER FUNCTION public.correct_refurb_part(
            uuid, uuid, text, timestamptz, timestamptz, boolean, text,
            varchar, varchar, boolean, varchar, boolean, uuid
        ) OWNER TO vutto_migrator;

        REVOKE ALL ON FUNCTION public.correct_refurb_part(
            uuid, uuid, text, timestamptz, timestamptz, boolean, text,
            varchar, varchar, boolean, varchar, boolean, uuid
        ) FROM PUBLIC;

        GRANT EXECUTE ON FUNCTION public.correct_refurb_part(
            uuid, uuid, text, timestamptz, timestamptz, boolean, text,
            varchar, varchar, boolean, varchar, boolean, uuid
        ) TO vutto_app;

        CREATE OR REPLACE FUNCTION public.fn_guard_vehicle_registration_history_update()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $$
        BEGIN
            IF OLD.is_current IS NOT TRUE THEN
                RAISE EXCEPTION 'Closed vehicle_registration_history row % is immutable', OLD.id
                    USING ERRCODE = '42501';
            END IF;

            IF NEW.id IS DISTINCT FROM OLD.id
               OR NEW.vehicle_id IS DISTINCT FROM OLD.vehicle_id
               OR NEW.registration_no IS DISTINCT FROM OLD.registration_no
               OR NEW.registration_no_normalized IS DISTINCT FROM OLD.registration_no_normalized
               OR NEW.effective_from IS DISTINCT FROM OLD.effective_from
               OR NEW.change_reason IS DISTINCT FROM OLD.change_reason
               OR NEW.recorded_by IS DISTINCT FROM OLD.recorded_by
               OR NEW.recorded_at IS DISTINCT FROM OLD.recorded_at THEN
                RAISE EXCEPTION 'Immutable columns on vehicle_registration_history row % cannot be modified', OLD.id
                    USING ERRCODE = '42501';
            END IF;

            IF NEW.is_current IS NOT FALSE THEN
                RAISE EXCEPTION 'Only active-to-closed transition (is_current=false) is permitted on vehicle_registration_history row %', OLD.id
                    USING ERRCODE = '42501';
            END IF;

            IF NEW.effective_to IS NULL OR NEW.effective_to < OLD.effective_from THEN
                RAISE EXCEPTION 'Closing vehicle_registration_history row % requires effective_to IS NOT NULL and effective_to >= effective_from', OLD.id
                    USING ERRCODE = '23514';
            END IF;

            RETURN NEW;
        END;
        $$;

        ALTER FUNCTION public.fn_guard_vehicle_registration_history_update() OWNER TO vutto_migrator;
        REVOKE ALL ON FUNCTION public.fn_guard_vehicle_registration_history_update() FROM PUBLIC;

        CREATE OR REPLACE FUNCTION public.fn_guard_vehicle_registration_history_insert()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $$
        BEGIN
            IF current_user <> 'vutto_migrator' THEN
                IF NEW.is_current IS NOT TRUE OR NEW.effective_to IS NOT NULL THEN
                    RAISE EXCEPTION 'Direct INSERT by % into vehicle_registration_history must create an active row (is_current=true, effective_to=NULL)',
                        current_user USING ERRCODE = '42501';
                END IF;
            END IF;

            RETURN NEW;
        END;
        $$;

        ALTER FUNCTION public.fn_guard_vehicle_registration_history_insert() OWNER TO vutto_migrator;
        REVOKE ALL ON FUNCTION public.fn_guard_vehicle_registration_history_insert() FROM PUBLIC;

        CREATE TRIGGER trg_vehicle_registration_history_guard_update
            BEFORE UPDATE ON public.vehicle_registration_history
            FOR EACH ROW EXECUTE FUNCTION public.fn_guard_vehicle_registration_history_update();

        CREATE TRIGGER trg_vehicle_registration_history_guard_insert
            BEFORE INSERT ON public.vehicle_registration_history
            FOR EACH ROW EXECUTE FUNCTION public.fn_guard_vehicle_registration_history_insert();
        """
    )


def downgrade() -> None:
    op.execute(
        """
        DROP TRIGGER IF EXISTS trg_vehicle_registration_history_guard_insert
            ON public.vehicle_registration_history;
        DROP TRIGGER IF EXISTS trg_vehicle_registration_history_guard_update
            ON public.vehicle_registration_history;

        DROP FUNCTION IF EXISTS public.fn_guard_vehicle_registration_history_insert();
        DROP FUNCTION IF EXISTS public.fn_guard_vehicle_registration_history_update();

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

        ALTER FUNCTION public.correct_refurb_part(
            uuid, uuid, text, timestamptz, timestamptz, boolean, text,
            varchar, varchar, boolean, varchar, boolean, uuid
        ) OWNER TO vutto_migrator;

        REVOKE ALL ON FUNCTION public.correct_refurb_part(
            uuid, uuid, text, timestamptz, timestamptz, boolean, text,
            varchar, varchar, boolean, varchar, boolean, uuid
        ) FROM PUBLIC;

        GRANT EXECUTE ON FUNCTION public.correct_refurb_part(
            uuid, uuid, text, timestamptz, timestamptz, boolean, text,
            varchar, varchar, boolean, varchar, boolean, uuid
        ) TO vutto_app;

        ALTER TABLE public.refurb_parts
            DROP CONSTRAINT IF EXISTS ck_refurb_parts_removal_consistency;
        """
    )
