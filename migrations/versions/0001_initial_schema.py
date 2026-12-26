"""Initial 21-table Vutto QualityLoop schema, DBRE triggers, qc_internal, and role grants.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-26 16:40:00+05:30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001_initial_schema"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # ------------------------------------------------------------------
    # 1. Private schema qc_internal + schema/default-privilege hardening
    # ------------------------------------------------------------------
    op.execute(
        """
        CREATE SCHEMA IF NOT EXISTS qc_internal AUTHORIZATION vutto_migrator;

        REVOKE ALL ON SCHEMA qc_internal FROM PUBLIC;
        REVOKE ALL ON SCHEMA qc_internal FROM vutto_app;
        GRANT USAGE ON SCHEMA qc_internal TO vutto_app;

        REVOKE ALL ON SCHEMA public FROM PUBLIC;
        REVOKE CREATE ON SCHEMA public FROM PUBLIC;
        REVOKE CREATE ON SCHEMA public FROM vutto_app;
        GRANT USAGE ON SCHEMA public TO vutto_app;
        GRANT ALL ON SCHEMA public TO vutto_migrator;

        ALTER DEFAULT PRIVILEGES FOR ROLE vutto_migrator IN SCHEMA public
            REVOKE ALL ON TABLES FROM PUBLIC;
        ALTER DEFAULT PRIVILEGES FOR ROLE vutto_migrator IN SCHEMA public
            REVOKE ALL ON FUNCTIONS FROM PUBLIC;
        ALTER DEFAULT PRIVILEGES FOR ROLE vutto_migrator IN SCHEMA public
            GRANT SELECT ON TABLES TO vutto_app;
        ALTER DEFAULT PRIVILEGES FOR ROLE vutto_migrator IN SCHEMA public
            GRANT USAGE, SELECT ON SEQUENCES TO vutto_app;

        ALTER DEFAULT PRIVILEGES FOR ROLE vutto_migrator IN SCHEMA qc_internal
            REVOKE ALL ON TABLES FROM PUBLIC;
        ALTER DEFAULT PRIVILEGES FOR ROLE vutto_migrator IN SCHEMA qc_internal
            REVOKE ALL ON FUNCTIONS FROM PUBLIC;
        ALTER DEFAULT PRIVILEGES FOR ROLE vutto_migrator IN SCHEMA qc_internal
            REVOKE ALL ON TABLES FROM vutto_app;
        ALTER DEFAULT PRIVILEGES FOR ROLE vutto_migrator IN SCHEMA qc_internal
            REVOKE ALL ON FUNCTIONS FROM vutto_app;
        """
    )

    # ------------------------------------------------------------------
    # 2. Create all 21 approved tables
    # ------------------------------------------------------------------
    # 1. users
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("username", sa.String(length=64), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("role", sa.String(length=24), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "role IN ('ADMIN', 'ANALYST', 'QC_REVIEWER', 'READ_ONLY')",
            name="ck_users_role_valid",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_users"),
        sa.UniqueConstraint("email", name="uq_users_email"),
        sa.UniqueConstraint("username", name="uq_users_username"),
    )

    # 2. audit_logs
    op.create_table(
        "audit_logs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), nullable=True),
        sa.Column("actor_role", sa.String(length=32), nullable=False),
        sa.Column("action", sa.String(length=64), nullable=False),
        sa.Column("entity_type", sa.String(length=64), nullable=False),
        sa.Column("entity_id", sa.Uuid(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("before_state", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("after_state", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["actor_user_id"],
            ["users.id"],
            name="fk_audit_logs_actor_user_id",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_audit_logs"),
    )
    op.create_index(
        "ix_audit_logs_entity_created",
        "audit_logs",
        ["entity_type", "entity_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_audit_logs_actor_created",
        "audit_logs",
        ["actor_user_id", "created_at"],
        unique=False,
    )

    # 3. vehicles
    op.create_table(
        "vehicles",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("vehicle_code", sa.String(length=40), nullable=False),
        sa.Column("vin_or_chassis_no", sa.String(length=64), nullable=True),
        sa.Column("vin_or_chassis_normalized", sa.String(length=64), nullable=True),
        sa.Column("current_registration_no", sa.String(length=32), nullable=True),
        sa.Column("current_registration_normalized", sa.String(length=32), nullable=True),
        sa.Column("make", sa.String(length=64), nullable=True),
        sa.Column("model", sa.String(length=64), nullable=True),
        sa.Column("model_year", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("model_year IS NULL OR model_year >= 1980", name="ck_vehicles_model_year"),
        sa.PrimaryKeyConstraint("id", name="pk_vehicles"),
        sa.UniqueConstraint("vehicle_code", name="uq_vehicles_vehicle_code"),
    )
    op.create_index(
        "ix_vehicles_vin_normalized_unique",
        "vehicles",
        ["vin_or_chassis_normalized"],
        unique=True,
        postgresql_where=sa.text("vin_or_chassis_normalized IS NOT NULL"),
    )
    op.create_index(
        "ix_vehicles_curr_reg_normalized_unique",
        "vehicles",
        ["current_registration_normalized"],
        unique=True,
        postgresql_where=sa.text("current_registration_normalized IS NOT NULL"),
    )

    # 4. vehicle_registration_history
    op.create_table(
        "vehicle_registration_history",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("vehicle_id", sa.Uuid(), nullable=False),
        sa.Column("registration_no", sa.String(length=32), nullable=False),
        sa.Column("registration_no_normalized", sa.String(length=32), nullable=False),
        sa.Column("is_current", sa.Boolean(), nullable=False),
        sa.Column("effective_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("effective_to", sa.DateTime(timezone=True), nullable=True),
        sa.Column("change_reason", sa.Text(), nullable=True),
        sa.Column("recorded_by", sa.Uuid(), nullable=True),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "(is_current = true AND effective_to IS NULL) "
            "OR (is_current = false AND effective_to IS NOT NULL AND effective_to >= effective_from)",
            name="ck_veh_reg_hist_effective_window",
        ),
        sa.ForeignKeyConstraint(
            ["recorded_by"],
            ["users.id"],
            name="fk_veh_reg_hist_recorded_by",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["vehicle_id"],
            ["vehicles.id"],
            name="fk_veh_reg_hist_vehicle_id",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_vehicle_registration_history"),
    )
    op.create_index(
        "ix_veh_reg_hist_one_current_per_vehicle",
        "vehicle_registration_history",
        ["vehicle_id"],
        unique=True,
        postgresql_where=sa.text("is_current = true"),
    )
    op.create_index(
        "ix_veh_reg_hist_unique_active_plate",
        "vehicle_registration_history",
        ["registration_no_normalized"],
        unique=True,
        postgresql_where=sa.text("is_current = true"),
    )
    op.create_index(
        "ix_veh_reg_hist_plate_lookup",
        "vehicle_registration_history",
        ["registration_no_normalized", "effective_from"],
        unique=False,
    )

    # 5. vendors
    op.create_table(
        "vendors",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("vendor_code", sa.String(length=40), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("status IN ('ACTIVE', 'INACTIVE')", name="ck_vendors_status"),
        sa.PrimaryKeyConstraint("id", name="pk_vendors"),
        sa.UniqueConstraint("vendor_code", name="uq_vendors_vendor_code"),
    )

    # 6. parts
    op.create_table(
        "parts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("part_sku", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("part_category", sa.String(length=64), nullable=False),
        sa.Column("compatible_makes_models", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_parts"),
        sa.UniqueConstraint("part_sku", name="uq_parts_part_sku"),
    )
    op.create_index("ix_parts_part_category", "parts", ["part_category"], unique=False)

    # 7. refurb_records
    op.create_table(
        "refurb_records",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("logical_refurb_id", sa.Uuid(), nullable=False),
        sa.Column("record_version", sa.Integer(), nullable=False),
        sa.Column("is_current", sa.Boolean(), nullable=False),
        sa.Column("superseded_by_id", sa.Uuid(), nullable=True),
        sa.Column("correction_reason", sa.Text(), nullable=True),
        sa.Column("refurb_code", sa.String(length=40), nullable=False),
        sa.Column("vehicle_id", sa.Uuid(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("facility_code", sa.String(length=40), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("record_version >= 1", name="ck_refurb_records_version_pos"),
        sa.CheckConstraint(
            "superseded_by_id IS NULL OR superseded_by_id <> id",
            name="ck_refurb_records_no_self_supersede",
        ),
        sa.CheckConstraint(
            "(is_current = true AND superseded_by_id IS NULL) "
            "OR (is_current = false AND superseded_by_id IS NOT NULL)",
            name="ck_refurb_records_current_superseded_pair",
        ),
        sa.CheckConstraint(
            "(record_version = 1 AND correction_reason IS NULL) "
            "OR (record_version >= 2 AND correction_reason IS NOT NULL "
            "AND correction_reason ~ '[^[:space:]]')",
            name="ck_refurb_records_correction_reason",
        ),
        sa.CheckConstraint(
            "completed_at IS NULL OR completed_at >= started_at",
            name="ck_refurb_records_completed_after_started",
        ),
        sa.CheckConstraint(
            "status IN ('IN_PROGRESS', 'COMPLETED', 'CANCELLED')",
            name="ck_refurb_records_status",
        ),
        sa.ForeignKeyConstraint(
            ["superseded_by_id"],
            ["refurb_records.id"],
            name="fk_refurb_records_superseded_by",
            ondelete="RESTRICT",
            deferrable=True,
            initially="DEFERRED",
        ),
        sa.ForeignKeyConstraint(
            ["vehicle_id"],
            ["vehicles.id"],
            name="fk_refurb_records_vehicle_id",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_refurb_records"),
        sa.UniqueConstraint(
            "logical_refurb_id", "record_version", name="uq_refurb_records_logical_version"
        ),
    )
    op.create_index(
        "ix_refurb_records_one_current_per_logical",
        "refurb_records",
        ["logical_refurb_id"],
        unique=True,
        postgresql_where=sa.text("is_current = true"),
    )
    op.create_index(
        "ix_refurb_records_current_code_unique",
        "refurb_records",
        ["refurb_code"],
        unique=True,
        postgresql_where=sa.text("is_current = true"),
    )
    op.create_index(
        "ix_refurb_records_vehicle_started",
        "refurb_records",
        ["vehicle_id", "started_at"],
        unique=False,
    )

    # 8. refurb_parts
    op.create_table(
        "refurb_parts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("logical_part_install_id", sa.Uuid(), nullable=False),
        sa.Column("record_version", sa.Integer(), nullable=False),
        sa.Column("is_current", sa.Boolean(), nullable=False),
        sa.Column("superseded_by_id", sa.Uuid(), nullable=True),
        sa.Column("correction_reason", sa.Text(), nullable=True),
        sa.Column("refurb_record_id", sa.Uuid(), nullable=False),
        sa.Column("part_id", sa.Uuid(), nullable=False),
        sa.Column("vendor_id", sa.Uuid(), nullable=True),
        sa.Column("part_category", sa.String(length=64), nullable=False),
        sa.Column("serial_no", sa.String(length=100), nullable=True),
        sa.Column("batch_no", sa.String(length=100), nullable=True),
        sa.Column("installed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("removed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("removal_reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("record_version >= 1", name="ck_refurb_parts_version_pos"),
        sa.CheckConstraint(
            "superseded_by_id IS NULL OR superseded_by_id <> id",
            name="ck_refurb_parts_no_self_supersede",
        ),
        sa.CheckConstraint(
            "(is_current = true AND superseded_by_id IS NULL) "
            "OR (is_current = false AND superseded_by_id IS NOT NULL)",
            name="ck_refurb_parts_current_superseded_pair",
        ),
        sa.CheckConstraint(
            "(record_version = 1 AND correction_reason IS NULL) "
            "OR (record_version >= 2 AND correction_reason IS NOT NULL "
            "AND correction_reason ~ '[^[:space:]]')",
            name="ck_refurb_parts_correction_reason",
        ),
        sa.CheckConstraint(
            "removed_at IS NULL OR removed_at >= installed_at",
            name="ck_refurb_parts_removed_after_installed",
        ),
        sa.CheckConstraint(
            "serial_no IS NULL OR (length(btrim(serial_no)) > 0 "
            "AND serial_no = upper(btrim(serial_no)) AND serial_no !~ '[[:cntrl:]]')",
            name="ck_refurb_parts_serial_norm",
        ),
        sa.CheckConstraint(
            "batch_no IS NULL OR (length(btrim(batch_no)) > 0 "
            "AND batch_no = upper(btrim(batch_no)) AND batch_no !~ '[[:cntrl:]]')",
            name="ck_refurb_parts_batch_norm",
        ),
        sa.ForeignKeyConstraint(
            ["part_id"], ["parts.id"], name="fk_refurb_parts_part_id", ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["refurb_record_id"],
            ["refurb_records.id"],
            name="fk_refurb_parts_refurb_record_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["superseded_by_id"],
            ["refurb_parts.id"],
            name="fk_refurb_parts_superseded_by",
            ondelete="RESTRICT",
            deferrable=True,
            initially="DEFERRED",
        ),
        sa.ForeignKeyConstraint(
            ["vendor_id"], ["vendors.id"], name="fk_refurb_parts_vendor_id", ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_refurb_parts"),
        sa.UniqueConstraint(
            "logical_part_install_id", "record_version", name="uq_refurb_parts_logical_version"
        ),
    )
    op.create_index(
        "ix_refurb_parts_one_current_per_logical",
        "refurb_parts",
        ["logical_part_install_id"],
        unique=True,
        postgresql_where=sa.text("is_current = true"),
    )
    op.create_index(
        "ix_refurb_parts_active_serial_unique",
        "refurb_parts",
        ["part_id", "serial_no"],
        unique=True,
        postgresql_where=sa.text(
            "serial_no IS NOT NULL AND removed_at IS NULL AND is_current = true"
        ),
    )
    op.create_index(
        "ix_refurb_parts_serial_no",
        "refurb_parts",
        ["serial_no"],
        unique=False,
        postgresql_where=sa.text("serial_no IS NOT NULL"),
    )
    op.create_index(
        "ix_refurb_parts_batch_no",
        "refurb_parts",
        ["batch_no"],
        unique=False,
        postgresql_where=sa.text("batch_no IS NOT NULL"),
    )
    op.create_index(
        "ix_refurb_parts_refurb_category",
        "refurb_parts",
        ["refurb_record_id", "part_category"],
        unique=False,
    )
    op.create_index(
        "ix_refurb_parts_part_vendor",
        "refurb_parts",
        ["part_id", "vendor_id"],
        unique=False,
    )

    # 9. warranty_claims
    op.create_table(
        "warranty_claims",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("logical_claim_id", sa.Uuid(), nullable=False),
        sa.Column("record_version", sa.Integer(), nullable=False),
        sa.Column("is_current", sa.Boolean(), nullable=False),
        sa.Column("superseded_by_id", sa.Uuid(), nullable=True),
        sa.Column("correction_reason", sa.Text(), nullable=True),
        sa.Column("claim_code", sa.String(length=40), nullable=False),
        sa.Column("source_event_id", sa.String(length=128), nullable=False),
        sa.Column("payload_hash", sa.String(length=64), nullable=False),
        sa.Column("vehicle_id", sa.Uuid(), nullable=False),
        sa.Column("refurb_record_id", sa.Uuid(), nullable=True),
        sa.Column("failure_occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reported_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("failure_category", sa.String(length=64), nullable=False),
        sa.Column("symptom_summary", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("record_version >= 1", name="ck_warranty_claims_version_pos"),
        sa.CheckConstraint(
            "superseded_by_id IS NULL OR superseded_by_id <> id",
            name="ck_warranty_claims_no_self_supersede",
        ),
        sa.CheckConstraint(
            "(is_current = true AND superseded_by_id IS NULL) "
            "OR (is_current = false AND superseded_by_id IS NOT NULL)",
            name="ck_warranty_claims_current_superseded_pair",
        ),
        sa.CheckConstraint(
            "(record_version = 1 AND correction_reason IS NULL) "
            "OR (record_version >= 2 AND correction_reason IS NOT NULL "
            "AND correction_reason ~ '[^[:space:]]')",
            name="ck_warranty_claims_correction_reason",
        ),
        sa.CheckConstraint(
            "length(source_event_id) BETWEEN 1 AND 128 AND source_event_id !~ '[[:space:]]'",
            name="ck_warranty_claims_source_event_no_ws",
        ),
        sa.CheckConstraint(
            "reported_at >= failure_occurred_at",
            name="ck_warranty_claims_reported_after_failure",
        ),
        sa.CheckConstraint(
            "status IN ('OPEN', 'UNDER_REVIEW', 'CLOSED')",
            name="ck_warranty_claims_status",
        ),
        sa.ForeignKeyConstraint(
            ["refurb_record_id"],
            ["refurb_records.id"],
            name="fk_warranty_claims_refurb_record_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["superseded_by_id"],
            ["warranty_claims.id"],
            name="fk_warranty_claims_superseded_by",
            ondelete="RESTRICT",
            deferrable=True,
            initially="DEFERRED",
        ),
        sa.ForeignKeyConstraint(
            ["vehicle_id"],
            ["vehicles.id"],
            name="fk_warranty_claims_vehicle_id",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_warranty_claims"),
        sa.UniqueConstraint(
            "logical_claim_id", "record_version", name="uq_warranty_claims_logical_version"
        ),
    )
    op.create_index(
        "ix_warranty_claims_one_current_per_logical",
        "warranty_claims",
        ["logical_claim_id"],
        unique=True,
        postgresql_where=sa.text("is_current = true"),
    )
    op.create_index(
        "ix_warranty_claims_current_source_event_unique",
        "warranty_claims",
        ["source_event_id"],
        unique=True,
        postgresql_where=sa.text("is_current = true"),
    )
    op.create_index(
        "ix_warranty_claims_current_claim_code_unique",
        "warranty_claims",
        ["claim_code"],
        unique=True,
        postgresql_where=sa.text("is_current = true"),
    )
    op.create_index(
        "ix_warranty_claims_vehicle_failure",
        "warranty_claims",
        ["vehicle_id", "failure_occurred_at"],
        unique=False,
    )
    op.create_index(
        "ix_warranty_claims_category_failure",
        "warranty_claims",
        ["failure_category", "failure_occurred_at"],
        unique=False,
    )

    # 10. service_events
    op.create_table(
        "service_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("warranty_claim_id", sa.Uuid(), nullable=False),
        sa.Column("event_code", sa.String(length=40), nullable=False),
        sa.Column("event_type", sa.String(length=40), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("odometer_km", sa.Integer(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "odometer_km IS NULL OR odometer_km >= 0",
            name="ck_service_events_odometer_nonneg",
        ),
        sa.ForeignKeyConstraint(
            ["warranty_claim_id"],
            ["warranty_claims.id"],
            name="fk_service_events_warranty_claim_id",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_service_events"),
        sa.UniqueConstraint("event_code", name="uq_service_events_event_code"),
        sa.UniqueConstraint("id", "warranty_claim_id", name="uq_service_events_id_claim"),
    )
    op.create_index(
        "ix_service_events_claim_occurred",
        "service_events",
        ["warranty_claim_id", "occurred_at"],
        unique=False,
    )

    # 11. claim_evidence
    op.create_table(
        "claim_evidence",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("warranty_claim_id", sa.Uuid(), nullable=False),
        sa.Column("service_event_id", sa.Uuid(), nullable=True),
        sa.Column("evidence_type", sa.String(length=40), nullable=False),
        sa.Column("target_part_category", sa.String(length=64), nullable=True),
        sa.Column("target_part_sku", sa.String(length=64), nullable=True),
        sa.Column("target_serial_no", sa.String(length=100), nullable=True),
        sa.Column("target_batch_no", sa.String(length=100), nullable=True),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("metadata_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.CheckConstraint(
            "target_serial_no IS NULL OR (length(btrim(target_serial_no)) > 0 "
            "AND target_serial_no = upper(btrim(target_serial_no)) "
            "AND target_serial_no !~ '[[:cntrl:]]')",
            name="ck_claim_evidence_serial_norm",
        ),
        sa.CheckConstraint(
            "target_batch_no IS NULL OR (length(btrim(target_batch_no)) > 0 "
            "AND target_batch_no = upper(btrim(target_batch_no)) "
            "AND target_batch_no !~ '[[:cntrl:]]')",
            name="ck_claim_evidence_batch_norm",
        ),
        sa.CheckConstraint(
            "target_part_sku IS NULL OR (length(btrim(target_part_sku)) > 0 "
            "AND target_part_sku = upper(btrim(target_part_sku)) "
            "AND target_part_sku !~ '[[:cntrl:]]')",
            name="ck_claim_evidence_sku_norm",
        ),
        sa.ForeignKeyConstraint(
            ["service_event_id", "warranty_claim_id"],
            ["service_events.id", "service_events.warranty_claim_id"],
            name="fk_claim_evidence_service_event_claim",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["warranty_claim_id"],
            ["warranty_claims.id"],
            name="fk_claim_evidence_claim",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_claim_evidence"),
    )
    op.create_index(
        "ix_claim_evidence_claim_type",
        "claim_evidence",
        ["warranty_claim_id", "evidence_type"],
        unique=False,
    )
    op.create_index(
        "ix_claim_evidence_target_serial_no",
        "claim_evidence",
        ["target_serial_no"],
        unique=False,
        postgresql_where=sa.text("target_serial_no IS NOT NULL"),
    )
    op.create_index(
        "ix_claim_evidence_target_batch_no",
        "claim_evidence",
        ["target_batch_no"],
        unique=False,
        postgresql_where=sa.text("target_batch_no IS NOT NULL"),
    )

    # 12. claim_attribution_assessments
    op.create_table(
        "claim_attribution_assessments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("warranty_claim_id", sa.Uuid(), nullable=False),
        sa.Column("overall_status", sa.String(length=32), nullable=False),
        sa.Column("candidate_evaluation_complete", sa.Boolean(), nullable=False),
        sa.Column("evaluated_parts_count", sa.Integer(), nullable=False),
        sa.Column("eligible_candidates_count", sa.Integer(), nullable=False),
        sa.Column("competing_candidates_count", sa.Integer(), nullable=False),
        sa.Column("requires_human_review", sa.Boolean(), nullable=False),
        sa.Column("evidence_summary", sa.Text(), nullable=False),
        sa.Column("causal_disclaimer", sa.Text(), nullable=False),
        sa.Column("evaluated_by", sa.Uuid(), nullable=True),
        sa.Column("evaluated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "overall_status IN ('ATTRIBUTED_HIGH', 'ATTRIBUTED_NEEDS_REVIEW', "
            "'AMBIGUOUS', 'NO_MATCH', 'INSUFFICIENT_EVIDENCE')",
            name="ck_assessments_overall_status",
        ),
        sa.CheckConstraint(
            "evaluated_parts_count >= 0 AND eligible_candidates_count >= 0 "
            "AND competing_candidates_count >= 0",
            name="ck_assessments_counts_nonneg",
        ),
        sa.CheckConstraint(
            "overall_status <> 'ATTRIBUTED_HIGH' OR ("
            "candidate_evaluation_complete = true "
            "AND eligible_candidates_count = 1 "
            "AND competing_candidates_count = 0 "
            "AND requires_human_review = false)",
            name="ck_assessments_high_prereq",
        ),
        sa.ForeignKeyConstraint(
            ["evaluated_by"],
            ["users.id"],
            name="fk_assessments_evaluated_by",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["warranty_claim_id"],
            ["warranty_claims.id"],
            name="fk_assessments_warranty_claim_id",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_claim_attribution_assessments"),
        sa.UniqueConstraint(
            "id", "warranty_claim_id", name="uq_claim_attribution_assessments_id_claim"
        ),
    )
    op.create_index(
        "ix_assessments_claim_evaluated_at",
        "claim_attribution_assessments",
        ["warranty_claim_id", "evaluated_at"],
        unique=False,
    )

    # 13. claim_part_links
    op.create_table(
        "claim_part_links",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("assessment_id", sa.Uuid(), nullable=False),
        sa.Column("warranty_claim_id", sa.Uuid(), nullable=False),
        sa.Column("refurb_part_id", sa.Uuid(), nullable=False),
        sa.Column("attribution_status", sa.String(length=32), nullable=False),
        sa.Column("confidence_level", sa.String(length=16), nullable=True),
        sa.Column("evidence_strength", sa.String(length=24), nullable=False),
        sa.Column("compatibility_status", sa.String(length=16), nullable=False),
        sa.Column("is_competing_candidate", sa.Boolean(), nullable=False),
        sa.Column("vendor_identified", sa.Boolean(), nullable=False),
        sa.Column("requires_human_review", sa.Boolean(), nullable=False),
        sa.Column("matching_criteria", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.CheckConstraint(
            "attribution_status IN ('CANDIDATE', 'AMBIGUOUS', 'EXCLUDED_TEMPORAL', "
            "'NO_MATCH', 'INSUFFICIENT_EVIDENCE')",
            name="ck_claim_part_links_attribution_status",
        ),
        sa.CheckConstraint(
            "evidence_strength IN ('SERIAL_EXACT', 'PART_SKU_EXACT', 'BATCH_EXACT', "
            "'CATEGORY_EVIDENCE', 'NONE')",
            name="ck_claim_part_links_evidence_strength",
        ),
        sa.CheckConstraint(
            "compatibility_status IN ('MATCHED', 'INCOMPATIBLE', 'UNKNOWN')",
            name="ck_claim_part_links_compatibility_status",
        ),
        sa.CheckConstraint(
            "(attribution_status IN ('CANDIDATE', 'AMBIGUOUS') "
            "AND confidence_level IS NOT NULL "
            "AND confidence_level IN ('HIGH', 'MEDIUM', 'LOW')) "
            "OR (attribution_status IN ('EXCLUDED_TEMPORAL', 'NO_MATCH', 'INSUFFICIENT_EVIDENCE') "
            "AND confidence_level IS NULL)",
            name="ck_claim_part_links_status_confidence",
        ),
        sa.CheckConstraint(
            "evidence_strength NOT IN ('CATEGORY_EVIDENCE', 'BATCH_EXACT') "
            "OR (requires_human_review = true AND confidence_level IS DISTINCT FROM 'HIGH')",
            name="ck_claim_part_links_category_batch_always_review",
        ),
        sa.CheckConstraint(
            "evidence_strength <> 'NONE' OR ("
            "confidence_level IS DISTINCT FROM 'HIGH' "
            "AND confidence_level IS DISTINCT FROM 'MEDIUM' "
            "AND (attribution_status IN ('EXCLUDED_TEMPORAL', 'NO_MATCH', 'INSUFFICIENT_EVIDENCE') "
            "OR (confidence_level = 'LOW' AND requires_human_review = true)))",
            name="ck_claim_part_links_none_policy",
        ),
        sa.CheckConstraint(
            "attribution_status NOT IN ('AMBIGUOUS', 'NO_MATCH', 'INSUFFICIENT_EVIDENCE') "
            "OR requires_human_review = true",
            name="ck_claim_part_links_non_excluded_review",
        ),
        sa.CheckConstraint(
            "compatibility_status <> 'UNKNOWN' OR ("
            "confidence_level IS DISTINCT FROM 'HIGH' "
            "AND (attribution_status IN ('EXCLUDED_TEMPORAL', 'NO_MATCH', 'INSUFFICIENT_EVIDENCE') "
            "OR requires_human_review = true))",
            name="ck_claim_part_links_unknown_compat_policy",
        ),
        sa.CheckConstraint(
            "compatibility_status <> 'INCOMPATIBLE' OR ("
            "confidence_level IS DISTINCT FROM 'HIGH' "
            "AND confidence_level IS DISTINCT FROM 'MEDIUM' "
            "AND (attribution_status IN ('EXCLUDED_TEMPORAL', 'NO_MATCH', 'INSUFFICIENT_EVIDENCE') "
            "OR (confidence_level = 'LOW' AND requires_human_review = true)))",
            name="ck_claim_part_links_incompatible_policy",
        ),
        sa.CheckConstraint(
            "confidence_level IS DISTINCT FROM 'HIGH' OR ("
            "attribution_status = 'CANDIDATE' "
            "AND evidence_strength IN ('SERIAL_EXACT', 'PART_SKU_EXACT') "
            "AND compatibility_status = 'MATCHED' "
            "AND is_competing_candidate = false "
            "AND requires_human_review = false)",
            name="ck_claim_part_links_high_requirements",
        ),
        sa.ForeignKeyConstraint(
            ["assessment_id", "warranty_claim_id"],
            ["claim_attribution_assessments.id", "claim_attribution_assessments.warranty_claim_id"],
            name="fk_claim_part_links_assessment_claim",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["refurb_part_id"],
            ["refurb_parts.id"],
            name="fk_claim_part_links_refurb_part",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["warranty_claim_id"],
            ["warranty_claims.id"],
            name="fk_claim_part_links_claim",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_claim_part_links"),
        sa.UniqueConstraint(
            "assessment_id", "refurb_part_id", name="uq_claim_part_links_assessment_part"
        ),
        sa.UniqueConstraint("id", "warranty_claim_id", name="uq_claim_part_links_id_claim"),
    )
    op.create_index(
        "ix_claim_part_links_claim_status",
        "claim_part_links",
        ["warranty_claim_id", "attribution_status"],
        unique=False,
    )

    # 14. failure_patterns
    op.create_table(
        "failure_patterns",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("pattern_code", sa.String(length=40), nullable=False),
        sa.Column("pattern_key", sa.String(length=255), nullable=False),
        sa.Column("failure_category", sa.String(length=64), nullable=False),
        sa.Column("part_category", sa.String(length=64), nullable=False),
        sa.Column("vehicle_make", sa.String(length=64), nullable=True),
        sa.Column("vehicle_model", sa.String(length=64), nullable=True),
        sa.Column("grouping_criteria", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_failure_patterns"),
        sa.UniqueConstraint("pattern_code", name="uq_failure_patterns_pattern_code"),
        sa.UniqueConstraint("pattern_key", name="uq_failure_patterns_pattern_key"),
    )

    # 15. pattern_detection_runs
    op.create_table(
        "pattern_detection_runs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("run_code", sa.String(length=40), nullable=False),
        sa.Column("window_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("window_end", sa.DateTime(timezone=True), nullable=False),
        sa.Column("min_distinct_vehicles", sa.Integer(), nullable=False),
        sa.Column("min_total_claims", sa.Integer(), nullable=False),
        sa.Column("grouping_strategy", sa.String(length=64), nullable=False),
        sa.Column("executed_by", sa.Uuid(), nullable=True),
        sa.Column("executed_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("window_end >= window_start", name="ck_pattern_runs_window"),
        sa.CheckConstraint("min_distinct_vehicles >= 1", name="ck_pattern_runs_min_distinct_vehicles"),
        sa.CheckConstraint("min_total_claims >= 1", name="ck_pattern_runs_min_total_claims"),
        sa.ForeignKeyConstraint(
            ["executed_by"],
            ["users.id"],
            name="fk_pattern_runs_executed_by",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_pattern_detection_runs"),
        sa.UniqueConstraint("run_code", name="uq_pattern_detection_runs_run_code"),
    )

    # 16. failure_pattern_snapshots
    op.create_table(
        "failure_pattern_snapshots",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("detection_run_id", sa.Uuid(), nullable=False),
        sa.Column("failure_pattern_id", sa.Uuid(), nullable=False),
        sa.Column("distinct_vehicle_count", sa.Integer(), nullable=False),
        sa.Column("total_claim_count", sa.Integer(), nullable=False),
        sa.Column("sample_status", sa.String(length=32), nullable=False),
        sa.Column("window_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("window_end", sa.DateTime(timezone=True), nullable=False),
        sa.Column("detected_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "sample_status IN ('INSUFFICIENT_SAMPLE', 'RECURRING_PATTERN_OBSERVED')",
            name="ck_pattern_snapshots_sample_status",
        ),
        sa.CheckConstraint(
            "distinct_vehicle_count >= 0 AND total_claim_count >= distinct_vehicle_count",
            name="ck_pattern_snapshots_counts",
        ),
        sa.ForeignKeyConstraint(
            ["detection_run_id"],
            ["pattern_detection_runs.id"],
            name="fk_pattern_snapshots_run_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["failure_pattern_id"],
            ["failure_patterns.id"],
            name="fk_pattern_snapshots_pattern_id",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_failure_pattern_snapshots"),
        sa.UniqueConstraint(
            "detection_run_id",
            "failure_pattern_id",
            name="uq_pattern_snapshots_run_pattern",
        ),
    )
    op.create_index(
        "ix_pattern_snapshots_pattern_detected",
        "failure_pattern_snapshots",
        ["failure_pattern_id", "detected_at"],
        unique=False,
    )

    # 17. pattern_evidence
    op.create_table(
        "pattern_evidence",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("pattern_snapshot_id", sa.Uuid(), nullable=False),
        sa.Column("warranty_claim_id", sa.Uuid(), nullable=False),
        sa.Column("claim_part_link_id", sa.Uuid(), nullable=True),
        sa.Column("snapshot_note", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(
            ["claim_part_link_id", "warranty_claim_id"],
            ["claim_part_links.id", "claim_part_links.warranty_claim_id"],
            name="fk_pattern_evidence_link_claim",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["pattern_snapshot_id"],
            ["failure_pattern_snapshots.id"],
            name="fk_pattern_evidence_snapshot_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["warranty_claim_id"],
            ["warranty_claims.id"],
            name="fk_pattern_evidence_claim_id",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_pattern_evidence"),
    )
    op.create_index(
        "ix_pattern_evidence_snapshot_claim_link_unique",
        "pattern_evidence",
        ["pattern_snapshot_id", "warranty_claim_id", "claim_part_link_id"],
        unique=True,
        postgresql_where=sa.text("claim_part_link_id IS NOT NULL"),
    )
    op.create_index(
        "ix_pattern_evidence_snapshot_claim_nolink_unique",
        "pattern_evidence",
        ["pattern_snapshot_id", "warranty_claim_id"],
        unique=True,
        postgresql_where=sa.text("claim_part_link_id IS NULL"),
    )

    # 18. cost_entries
    op.create_table(
        "cost_entries",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("warranty_claim_id", sa.Uuid(), nullable=False),
        sa.Column("service_event_id", sa.Uuid(), nullable=True),
        sa.Column("cost_type", sa.String(length=40), nullable=False),
        sa.Column("cost_status", sa.String(length=24), nullable=False),
        sa.Column("amount_inr", sa.Numeric(precision=12, scale=2), nullable=True),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.CheckConstraint("currency = 'INR'", name="ck_cost_entries_currency_inr"),
        sa.CheckConstraint(
            "cost_status IN ('KNOWN', 'MISSING', 'PENDING_ASSESSMENT')",
            name="ck_cost_entries_cost_status",
        ),
        sa.CheckConstraint(
            "(cost_status = 'KNOWN' AND amount_inr IS NOT NULL AND amount_inr >= 0) "
            "OR (cost_status IN ('MISSING', 'PENDING_ASSESSMENT') AND amount_inr IS NULL)",
            name="ck_cost_entries_status_amount",
        ),
        sa.ForeignKeyConstraint(
            ["service_event_id"],
            ["service_events.id"],
            name="fk_cost_entries_service_event_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["warranty_claim_id"],
            ["warranty_claims.id"],
            name="fk_cost_entries_claim_id",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_cost_entries"),
    )
    op.create_index(
        "ix_cost_entries_claim_status",
        "cost_entries",
        ["warranty_claim_id", "cost_status"],
        unique=False,
    )

    # 19. qc_prevention_rules (circular composite FK added after qc_rule_versions)
    op.create_table(
        "qc_prevention_rules",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("rule_code", sa.String(length=40), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("target_part_category", sa.String(length=64), nullable=False),
        sa.Column("target_failure_category", sa.String(length=64), nullable=False),
        sa.Column("current_active_version_id", sa.Uuid(), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name="fk_qc_prevention_rules_created_by",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_qc_prevention_rules"),
        sa.UniqueConstraint("rule_code", name="uq_qc_prevention_rules_rule_code"),
    )

    # 20. qc_rule_versions
    op.create_table(
        "qc_rule_versions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("rule_id", sa.Uuid(), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("check_instruction", sa.Text(), nullable=False),
        sa.Column("evidence_snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("effective_from", sa.DateTime(timezone=True), nullable=True),
        sa.Column("effective_to", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("version_number >= 1", name="ck_qc_rule_versions_number_pos"),
        sa.CheckConstraint(
            "status IN ('PENDING_REVIEW', 'APPROVED', 'REJECTED', 'RETIRED')",
            name="ck_qc_rule_versions_status",
        ),
        sa.CheckConstraint(
            "effective_to IS NULL OR effective_from IS NULL OR effective_to > effective_from",
            name="ck_qc_rule_versions_effective_window",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name="fk_qc_rule_versions_created_by",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["rule_id"],
            ["qc_prevention_rules.id"],
            name="fk_qc_rule_versions_rule_id",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_qc_rule_versions"),
        sa.UniqueConstraint("id", "rule_id", name="uq_qc_rule_versions_id_rule"),
        sa.UniqueConstraint("rule_id", "version_number", name="uq_qc_rule_versions_rule_version"),
    )
    op.create_index(
        "ix_qc_rule_versions_status_effective",
        "qc_rule_versions",
        ["status", "effective_from", "effective_to"],
        unique=False,
    )

    # 21. qc_rule_approvals
    op.create_table(
        "qc_rule_approvals",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("rule_version_id", sa.Uuid(), nullable=False),
        sa.Column("reviewer_id", sa.Uuid(), nullable=False),
        sa.Column("decision", sa.String(length=24), nullable=False),
        sa.Column("decision_reason", sa.Text(), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "decision IN ('APPROVED', 'REJECTED', 'RETIRED')",
            name="ck_qc_rule_approvals_decision",
        ),
        sa.ForeignKeyConstraint(
            ["reviewer_id"],
            ["users.id"],
            name="fk_qc_rule_approvals_reviewer_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["rule_version_id"],
            ["qc_rule_versions.id"],
            name="fk_qc_rule_approvals_version_id",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_qc_rule_approvals"),
    )
    op.create_index(
        "ix_qc_rule_approvals_version_decided",
        "qc_rule_approvals",
        ["rule_version_id", "decided_at"],
        unique=False,
    )

    # ------------------------------------------------------------------
    # 3. Add circular composite FK on qc_prevention_rules (use_alter=True)
    # ------------------------------------------------------------------
    op.create_foreign_key(
        "fk_qc_prevention_rules_active_version_same_rule",
        "qc_prevention_rules",
        "qc_rule_versions",
        ["current_active_version_id", "id"],
        ["id", "rule_id"],
        ondelete="RESTRICT",
    )

    # ------------------------------------------------------------------
    # 4. Append-only, source-versioning, temporal/assessment, & QC triggers
    # ------------------------------------------------------------------
    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.fn_prevent_update_or_delete()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $$
        BEGIN
            RAISE EXCEPTION 'Table % is append-only; % operations are prohibited', TG_TABLE_NAME, TG_OP
                USING ERRCODE = '42501';
        END;
        $$;

        CREATE OR REPLACE FUNCTION public.fn_prevent_truncate()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $$
        BEGIN
            RAISE EXCEPTION 'Table % is append-only; TRUNCATE is prohibited', TG_TABLE_NAME
                USING ERRCODE = '42501';
        END;
        $$;
        """
    )

    for tbl in (
        "audit_logs",
        "claim_attribution_assessments",
        "claim_part_links",
        "pattern_detection_runs",
        "failure_pattern_snapshots",
        "pattern_evidence",
        "qc_rule_approvals",
    ):
        op.execute(
            f"""
            CREATE TRIGGER trg_{tbl}_immutable
                BEFORE UPDATE OR DELETE ON public.{tbl}
                FOR EACH ROW EXECUTE FUNCTION public.fn_prevent_update_or_delete();
            CREATE TRIGGER trg_{tbl}_no_truncate
                BEFORE TRUNCATE ON public.{tbl}
                FOR EACH STATEMENT EXECUTE FUNCTION public.fn_prevent_truncate();
            """
        )

    # Source-version guard functions & triggers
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
                FROM public.refurb_records
                WHERE id = NEW.refurb_record_id;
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

        CREATE OR REPLACE FUNCTION public.fn_audit_part_added_after_assessment()
        RETURNS trigger
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_vehicle_id uuid;
        BEGIN
            IF NEW.record_version = 1 THEN
                SELECT rr.vehicle_id INTO v_vehicle_id
                FROM public.refurb_records rr
                WHERE rr.id = NEW.refurb_record_id;

                IF EXISTS (
                    SELECT 1
                    FROM public.claim_attribution_assessments caa
                    JOIN public.warranty_claims wc ON wc.id = caa.warranty_claim_id
                    WHERE wc.vehicle_id = v_vehicle_id
                ) THEN
                    INSERT INTO public.audit_logs (
                        id, actor_user_id, actor_role, action, entity_type, entity_id,
                        reason, before_state, after_state, created_at
                    ) VALUES (
                        gen_random_uuid(),
                        NULL,
                        session_user,
                        'PART_ADDED_AFTER_ASSESSMENT',
                        'refurb_part',
                        NEW.id,
                        'Part installation added to vehicle with existing committed assessment history',
                        NULL,
                        jsonb_build_object(
                            'vehicle_id', v_vehicle_id,
                            'refurb_record_id', NEW.refurb_record_id,
                            'part_id', NEW.part_id
                        ),
                        clock_timestamp()
                    );
                END IF;
            END IF;
            RETURN NEW;
        END;
        $$;
        """
    )

    for src_tbl in ("refurb_records", "refurb_parts", "warranty_claims"):
        op.execute(
            f"""
            CREATE TRIGGER trg_{src_tbl}_insert_guard
                BEFORE INSERT ON public.{src_tbl}
                FOR EACH ROW EXECUTE FUNCTION public.fn_guard_versioned_source_insert();
            CREATE TRIGGER trg_{src_tbl}_dml_guard
                BEFORE UPDATE OR DELETE ON public.{src_tbl}
                FOR EACH ROW EXECUTE FUNCTION public.fn_guard_versioned_source_dml();
            CREATE TRIGGER trg_{src_tbl}_no_truncate
                BEFORE TRUNCATE ON public.{src_tbl}
                FOR EACH STATEMENT EXECUTE FUNCTION public.fn_prevent_truncate();
            """
        )

    op.execute(
        """
        CREATE TRIGGER trg_refurb_parts_post_assessment_audit
            AFTER INSERT ON public.refurb_parts
            FOR EACH ROW EXECUTE FUNCTION public.fn_audit_part_added_after_assessment();
        """
    )

    # Deferred assessment commit-time verification (set equality, same-vehicle, temporal matrix, ATTRIBUTED_HIGH)
    op.execute(
        """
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
                RAISE EXCEPTION 'Assessment % missing during deferred verification', p_assessment_id
                    USING ERRCODE = '23514';
            END IF;

            SELECT * INTO v_claim
            FROM public.warranty_claims
            WHERE id = v_assessment.warranty_claim_id;

            -- Direction 2: every link must reference a refurb_part owned by the claim's vehicle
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
                  )
            ) THEN
                RAISE EXCEPTION 'Assessment % references refurb_part not belonging to claim vehicle %',
                    p_assessment_id, v_claim.vehicle_id USING ERRCODE = '23514';
            END IF;

            -- Direction 1: every current refurbishment part on claim's vehicle must appear in claim_part_links
            IF EXISTS (
                SELECT 1
                FROM public.refurb_parts rp
                JOIN public.refurb_records rr ON rr.id = rp.refurb_record_id
                WHERE rr.vehicle_id = v_claim.vehicle_id
                  AND rr.is_current = true
                  AND rp.is_current = true
                  AND NOT EXISTS (
                      SELECT 1
                      FROM public.claim_part_links cpl
                      WHERE cpl.assessment_id = p_assessment_id
                        AND cpl.refurb_part_id = rp.id
                  )
            ) THEN
                RAISE EXCEPTION 'Incomplete assessment %: current vehicle refurb_parts omitted from claim_part_links',
                    p_assessment_id USING ERRCODE = '23514';
            END IF;

            -- Reject mixing superseded refurb_parts when current versions exist
            IF EXISTS (
                SELECT 1
                FROM public.claim_part_links cpl
                JOIN public.refurb_parts rp ON rp.id = cpl.refurb_part_id
                JOIN public.refurb_records rr ON rr.id = rp.refurb_record_id
                WHERE cpl.assessment_id = p_assessment_id
                  AND (rp.is_current = false OR rr.is_current = false)
                  AND EXISTS (
                      SELECT 1
                      FROM public.refurb_parts rp_curr
                      JOIN public.refurb_records rr_curr ON rr_curr.id = rp_curr.refurb_record_id
                      WHERE rr_curr.vehicle_id = v_claim.vehicle_id
                        AND rr_curr.is_current = true
                        AND rp_curr.is_current = true
                        AND rp_curr.logical_part_install_id = rp.logical_part_install_id
                  )
            ) THEN
                RAISE EXCEPTION 'Assessment % mixes superseded refurb_part versions', p_assessment_id
                    USING ERRCODE = '23514';
            END IF;

            -- Exhaustive temporal status matrix against persisted UTC TIMESTAMPTZ [installed_at, removed_at]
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

            -- Aggregate checks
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

        CREATE OR REPLACE FUNCTION public.fn_verify_assessment_commit()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $$
        BEGIN
            PERFORM public.fn_verify_assessment_by_id(NEW.id);
            RETURN NULL;
        END;
        $$;

        CREATE OR REPLACE FUNCTION public.fn_verify_assessment_commit_from_link()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $$
        BEGIN
            PERFORM public.fn_verify_assessment_by_id(COALESCE(NEW.assessment_id, OLD.assessment_id));
            RETURN NULL;
        END;
        $$;

        CREATE CONSTRAINT TRIGGER trg_assessments_verify_commit
            AFTER INSERT OR UPDATE ON public.claim_attribution_assessments
            DEFERRABLE INITIALLY DEFERRED
            FOR EACH ROW EXECUTE FUNCTION public.fn_verify_assessment_commit();

        CREATE CONSTRAINT TRIGGER trg_links_verify_assessment_commit
            AFTER INSERT OR UPDATE OR DELETE ON public.claim_part_links
            DEFERRABLE INITIALLY DEFERRED
            FOR EACH ROW EXECUTE FUNCTION public.fn_verify_assessment_commit_from_link();
        """
    )

    # QC initial-insert & non-inverting lifecycle triggers
    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.fn_guard_qc_rules_initial_insert()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $$
        BEGIN
            IF NEW.current_active_version_id IS NOT NULL THEN
                RAISE EXCEPTION 'New qc_prevention_rules row must start with current_active_version_id IS NULL'
                    USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END;
        $$;

        CREATE OR REPLACE FUNCTION public.fn_guard_qc_versions_initial_insert()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $$
        BEGIN
            IF NEW.status <> 'PENDING_REVIEW' THEN
                RAISE EXCEPTION 'New qc_rule_versions row must start in PENDING_REVIEW'
                    USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END;
        $$;

        CREATE OR REPLACE FUNCTION public.fn_guard_active_qc_version()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_status varchar(24);
            v_rule_id uuid;
        BEGIN
            IF NEW.current_active_version_id IS NOT NULL THEN
                SELECT status, rule_id INTO v_status, v_rule_id
                FROM public.qc_rule_versions
                WHERE id = NEW.current_active_version_id
                FOR SHARE;

                IF NOT FOUND OR v_rule_id <> NEW.id OR v_status <> 'APPROVED' THEN
                    RAISE EXCEPTION 'Active QC version % must belong to rule % and have status APPROVED',
                        NEW.current_active_version_id, NEW.id USING ERRCODE = '23514';
                END IF;
            END IF;
            RETURN NEW;
        END;
        $$;

        CREATE OR REPLACE FUNCTION public.fn_guard_qc_rule_version_mutation()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_active_id uuid;
        BEGIN
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION 'DELETE prohibited on qc_rule_versions' USING ERRCODE = '42501';
            END IF;

            IF OLD.status IN ('REJECTED', 'RETIRED') THEN
                RAISE EXCEPTION 'QC rule version % in terminal status % is immutable', OLD.id, OLD.status
                    USING ERRCODE = '42501';
            END IF;

            IF OLD.status = 'APPROVED' THEN
                IF NEW.status <> 'RETIRED'
                   OR NEW.id <> OLD.id OR NEW.rule_id <> OLD.rule_id
                   OR NEW.version_number <> OLD.version_number
                   OR NEW.check_instruction <> OLD.check_instruction
                   OR NEW.evidence_snapshot <> OLD.evidence_snapshot
                   OR NEW.effective_from IS DISTINCT FROM OLD.effective_from
                   OR NEW.created_by <> OLD.created_by OR NEW.created_at <> OLD.created_at THEN
                    RAISE EXCEPTION 'Approved QC rule version % cannot be modified except APPROVED -> RETIRED', OLD.id
                        USING ERRCODE = '42501';
                END IF;

                -- Plain SELECT (no reverse lock acquisition on parent qc_prevention_rules)
                SELECT current_active_version_id INTO v_active_id
                FROM public.qc_prevention_rules
                WHERE id = OLD.rule_id;

                IF v_active_id = OLD.id THEN
                    RAISE EXCEPTION 'Cannot retire active QC rule version % while referenced by rule %',
                        OLD.id, OLD.rule_id USING ERRCODE = '23503';
                END IF;
            ELSIF OLD.status = 'PENDING_REVIEW' THEN
                IF NEW.id <> OLD.id OR NEW.rule_id <> OLD.rule_id
                   OR NEW.version_number <> OLD.version_number
                   OR NEW.created_by <> OLD.created_by OR NEW.created_at <> OLD.created_at
                   OR NEW.status NOT IN ('PENDING_REVIEW', 'APPROVED', 'REJECTED') THEN
                    RAISE EXCEPTION 'Invalid PENDING_REVIEW transition on QC version %', OLD.id
                        USING ERRCODE = '42501';
                END IF;
            END IF;

            RETURN NEW;
        END;
        $$;

        CREATE TRIGGER trg_qc_rules_initial_insert
            BEFORE INSERT ON public.qc_prevention_rules
            FOR EACH ROW EXECUTE FUNCTION public.fn_guard_qc_rules_initial_insert();
        CREATE TRIGGER trg_qc_prevention_rules_active_version
            BEFORE INSERT OR UPDATE OF current_active_version_id ON public.qc_prevention_rules
            FOR EACH ROW EXECUTE FUNCTION public.fn_guard_active_qc_version();
        CREATE TRIGGER trg_qc_rules_no_truncate
            BEFORE TRUNCATE ON public.qc_prevention_rules
            FOR EACH STATEMENT EXECUTE FUNCTION public.fn_prevent_truncate();

        CREATE TRIGGER trg_qc_versions_initial_insert
            BEFORE INSERT ON public.qc_rule_versions
            FOR EACH ROW EXECUTE FUNCTION public.fn_guard_qc_versions_initial_insert();
        CREATE TRIGGER trg_qc_rule_versions_guard
            BEFORE UPDATE OR DELETE ON public.qc_rule_versions
            FOR EACH ROW EXECUTE FUNCTION public.fn_guard_qc_rule_version_mutation();
        CREATE TRIGGER trg_qc_versions_no_truncate
            BEFORE TRUNCATE ON public.qc_rule_versions
            FOR EACH STATEMENT EXECUTE FUNCTION public.fn_prevent_truncate();
        """
    )

    # ------------------------------------------------------------------
    # 5. Controlled SECURITY DEFINER functions (qc_internal & source corrections)
    # ------------------------------------------------------------------
    op.execute(
        """
        CREATE OR REPLACE FUNCTION qc_internal.qc_decide_rule_version(
            p_rule_id uuid,
            p_version_id uuid,
            p_reviewer_id uuid,
            p_decision text,
            p_reason text,
            p_activate boolean DEFAULT false,
            p_retire_previous_active boolean DEFAULT false
        )
        RETURNS void
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog, qc_internal
        AS $$
        DECLARE
            v_actor_role varchar(24);
            v_actor_active boolean;
            v_old_active_id uuid;
            v_ver_status varchar(24);
            v_now timestamptz := clock_timestamp();
            v_lock_id uuid;
        BEGIN
            IF p_reason IS NULL OR p_reason !~ '[^[:space:]]' THEN
                RAISE EXCEPTION 'Non-blank decision_reason is required' USING ERRCODE = '22023';
            END IF;
            IF p_decision NOT IN ('APPROVED', 'REJECTED') THEN
                RAISE EXCEPTION 'Decision must be APPROVED or REJECTED' USING ERRCODE = '22023';
            END IF;
            IF p_decision = 'REJECTED' AND p_activate THEN
                RAISE EXCEPTION 'Rejected version cannot be activated' USING ERRCODE = '22023';
            END IF;

            SELECT role, is_active INTO v_actor_role, v_actor_active
            FROM public.users WHERE id = p_reviewer_id;
            IF NOT FOUND OR v_actor_active IS NOT TRUE OR v_actor_role NOT IN ('ADMIN', 'QC_REVIEWER') THEN
                RAISE EXCEPTION 'Unauthorized or inactive QC reviewer %', p_reviewer_id USING ERRCODE = '42501';
            END IF;

            -- Step 1: Parent rule lock FIRST
            SELECT current_active_version_id INTO v_old_active_id
            FROM public.qc_prevention_rules
            WHERE id = p_rule_id
            FOR UPDATE;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'QC rule % not found', p_rule_id USING ERRCODE = 'P0002';
            END IF;

            -- Step 2: Child version locks in deterministic UUID order
            FOR v_lock_id IN
                SELECT id FROM public.qc_rule_versions
                WHERE rule_id = p_rule_id
                  AND id IN (p_version_id, v_old_active_id)
                ORDER BY id
                FOR UPDATE
            LOOP
                NULL;
            END LOOP;

            SELECT status INTO v_ver_status
            FROM public.qc_rule_versions
            WHERE id = p_version_id AND rule_id = p_rule_id;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'QC rule version % not found on rule %', p_version_id, p_rule_id
                    USING ERRCODE = 'P0002';
            END IF;
            IF v_ver_status <> 'PENDING_REVIEW' THEN
                RAISE EXCEPTION 'QC version % already decided (status=%)', p_version_id, v_ver_status
                    USING ERRCODE = 'P0003';
            END IF;

            UPDATE public.qc_rule_versions
            SET status = p_decision
            WHERE id = p_version_id;

            INSERT INTO public.qc_rule_approvals (
                id, rule_version_id, reviewer_id, decision, decision_reason, decided_at
            ) VALUES (
                gen_random_uuid(), p_version_id, p_reviewer_id, p_decision, p_reason, v_now
            );

            IF p_decision = 'APPROVED' AND p_activate THEN
                UPDATE public.qc_prevention_rules
                SET current_active_version_id = p_version_id
                WHERE id = p_rule_id;

                IF p_retire_previous_active AND v_old_active_id IS NOT NULL AND v_old_active_id <> p_version_id THEN
                    UPDATE public.qc_rule_versions
                    SET status = 'RETIRED', effective_to = COALESCE(effective_to, v_now)
                    WHERE id = v_old_active_id;

                    INSERT INTO public.qc_rule_approvals (
                        id, rule_version_id, reviewer_id, decision, decision_reason, decided_at
                    ) VALUES (
                        gen_random_uuid(), v_old_active_id, p_reviewer_id, 'RETIRED',
                        'Superseded by activation of version ' || p_version_id::text, v_now
                    );
                END IF;
            END IF;

            INSERT INTO public.audit_logs (
                id, actor_user_id, actor_role, action, entity_type, entity_id,
                reason, before_state, after_state, created_at
            ) VALUES (
                gen_random_uuid(), p_reviewer_id, v_actor_role,
                'QC_VERSION_' || p_decision, 'qc_rule_version', p_version_id,
                p_reason,
                jsonb_build_object('status', v_ver_status, 'active_version_id', v_old_active_id),
                jsonb_build_object('status', p_decision, 'activated', p_activate),
                v_now
            );
        END;
        $$;

        CREATE OR REPLACE FUNCTION qc_internal.qc_activate_approved_version(
            p_rule_id uuid,
            p_version_id uuid,
            p_actor_id uuid,
            p_reason text,
            p_retire_previous_active boolean DEFAULT false
        )
        RETURNS void
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog, qc_internal
        AS $$
        DECLARE
            v_actor_role varchar(24);
            v_actor_active boolean;
            v_old_active_id uuid;
            v_ver_status varchar(24);
            v_now timestamptz := clock_timestamp();
            v_lock_id uuid;
        BEGIN
            IF p_reason IS NULL OR p_reason !~ '[^[:space:]]' THEN
                RAISE EXCEPTION 'Non-blank reason is required' USING ERRCODE = '22023';
            END IF;

            SELECT role, is_active INTO v_actor_role, v_actor_active
            FROM public.users WHERE id = p_actor_id;
            IF NOT FOUND OR v_actor_active IS NOT TRUE OR v_actor_role NOT IN ('ADMIN', 'QC_REVIEWER') THEN
                RAISE EXCEPTION 'Unauthorized or inactive QC actor %', p_actor_id USING ERRCODE = '42501';
            END IF;

            SELECT current_active_version_id INTO v_old_active_id
            FROM public.qc_prevention_rules WHERE id = p_rule_id FOR UPDATE;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'QC rule % not found', p_rule_id USING ERRCODE = 'P0002';
            END IF;

            FOR v_lock_id IN
                SELECT id FROM public.qc_rule_versions
                WHERE rule_id = p_rule_id AND id IN (p_version_id, v_old_active_id)
                ORDER BY id FOR UPDATE
            LOOP
                NULL;
            END LOOP;

            SELECT status INTO v_ver_status
            FROM public.qc_rule_versions WHERE id = p_version_id AND rule_id = p_rule_id;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'QC version % not found on rule %', p_version_id, p_rule_id USING ERRCODE = 'P0002';
            END IF;
            IF v_ver_status <> 'APPROVED' THEN
                RAISE EXCEPTION 'Only APPROVED QC version can be activated (status=%)', v_ver_status
                    USING ERRCODE = 'P0003';
            END IF;

            UPDATE public.qc_prevention_rules
            SET current_active_version_id = p_version_id
            WHERE id = p_rule_id;

            IF p_retire_previous_active AND v_old_active_id IS NOT NULL AND v_old_active_id <> p_version_id THEN
                UPDATE public.qc_rule_versions
                SET status = 'RETIRED', effective_to = COALESCE(effective_to, v_now)
                WHERE id = v_old_active_id;

                INSERT INTO public.qc_rule_approvals (
                    id, rule_version_id, reviewer_id, decision, decision_reason, decided_at
                ) VALUES (
                    gen_random_uuid(), v_old_active_id, p_actor_id, 'RETIRED', p_reason, v_now
                );
            END IF;

            INSERT INTO public.audit_logs (
                id, actor_user_id, actor_role, action, entity_type, entity_id,
                reason, before_state, after_state, created_at
            ) VALUES (
                gen_random_uuid(), p_actor_id, v_actor_role, 'QC_VERSION_ACTIVATED',
                'qc_prevention_rule', p_rule_id, p_reason,
                jsonb_build_object('current_active_version_id', v_old_active_id),
                jsonb_build_object('current_active_version_id', p_version_id), v_now
            );
        END;
        $$;

        CREATE OR REPLACE FUNCTION qc_internal.qc_deactivate_active_version(
            p_rule_id uuid,
            p_actor_id uuid,
            p_reason text,
            p_retire_active boolean DEFAULT false
        )
        RETURNS void
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog, qc_internal
        AS $$
        DECLARE
            v_actor_role varchar(24);
            v_actor_active boolean;
            v_old_active_id uuid;
            v_now timestamptz := clock_timestamp();
        BEGIN
            IF p_reason IS NULL OR p_reason !~ '[^[:space:]]' THEN
                RAISE EXCEPTION 'Non-blank reason is required' USING ERRCODE = '22023';
            END IF;

            SELECT role, is_active INTO v_actor_role, v_actor_active
            FROM public.users WHERE id = p_actor_id;
            IF NOT FOUND OR v_actor_active IS NOT TRUE OR v_actor_role NOT IN ('ADMIN', 'QC_REVIEWER') THEN
                RAISE EXCEPTION 'Unauthorized or inactive QC actor %', p_actor_id USING ERRCODE = '42501';
            END IF;

            SELECT current_active_version_id INTO v_old_active_id
            FROM public.qc_prevention_rules WHERE id = p_rule_id FOR UPDATE;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'QC rule % not found', p_rule_id USING ERRCODE = 'P0002';
            END IF;
            IF v_old_active_id IS NULL THEN
                RAISE EXCEPTION 'QC rule % has no active version', p_rule_id USING ERRCODE = 'P0003';
            END IF;

            PERFORM 1 FROM public.qc_rule_versions WHERE id = v_old_active_id FOR UPDATE;

            -- Clear pointer BEFORE optional retirement
            UPDATE public.qc_prevention_rules
            SET current_active_version_id = NULL
            WHERE id = p_rule_id;

            IF p_retire_active THEN
                UPDATE public.qc_rule_versions
                SET status = 'RETIRED', effective_to = COALESCE(effective_to, v_now)
                WHERE id = v_old_active_id;

                INSERT INTO public.qc_rule_approvals (
                    id, rule_version_id, reviewer_id, decision, decision_reason, decided_at
                ) VALUES (
                    gen_random_uuid(), v_old_active_id, p_actor_id, 'RETIRED', p_reason, v_now
                );
            END IF;

            INSERT INTO public.audit_logs (
                id, actor_user_id, actor_role, action, entity_type, entity_id,
                reason, before_state, after_state, created_at
            ) VALUES (
                gen_random_uuid(), p_actor_id, v_actor_role, 'QC_RULE_DEACTIVATED',
                'qc_prevention_rule', p_rule_id, p_reason,
                jsonb_build_object('current_active_version_id', v_old_active_id),
                jsonb_build_object('current_active_version_id', NULL, 'retired', p_retire_active),
                v_now
            );
        END;
        $$;

        CREATE OR REPLACE FUNCTION qc_internal.qc_retire_version(
            p_rule_id uuid,
            p_version_id uuid,
            p_reviewer_id uuid,
            p_reason text
        )
        RETURNS void
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog, qc_internal
        AS $$
        DECLARE
            v_actor_role varchar(24);
            v_actor_active boolean;
            v_active_id uuid;
            v_ver_status varchar(24);
            v_now timestamptz := clock_timestamp();
        BEGIN
            IF p_reason IS NULL OR p_reason !~ '[^[:space:]]' THEN
                RAISE EXCEPTION 'Non-blank reason is required' USING ERRCODE = '22023';
            END IF;

            SELECT role, is_active INTO v_actor_role, v_actor_active
            FROM public.users WHERE id = p_reviewer_id;
            IF NOT FOUND OR v_actor_active IS NOT TRUE OR v_actor_role NOT IN ('ADMIN', 'QC_REVIEWER') THEN
                RAISE EXCEPTION 'Unauthorized or inactive QC reviewer %', p_reviewer_id USING ERRCODE = '42501';
            END IF;

            SELECT current_active_version_id INTO v_active_id
            FROM public.qc_prevention_rules WHERE id = p_rule_id FOR UPDATE;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'QC rule % not found', p_rule_id USING ERRCODE = 'P0002';
            END IF;

            SELECT status INTO v_ver_status
            FROM public.qc_rule_versions
            WHERE id = p_version_id AND rule_id = p_rule_id
            FOR UPDATE;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'QC version % not found on rule %', p_version_id, p_rule_id USING ERRCODE = 'P0002';
            END IF;

            IF v_active_id = p_version_id THEN
                RAISE EXCEPTION 'Cannot retire active QC version % while referenced; deactivate first', p_version_id
                    USING ERRCODE = '23503';
            END IF;
            IF v_ver_status <> 'APPROVED' THEN
                RAISE EXCEPTION 'Only APPROVED non-active version can be retired (status=%)', v_ver_status
                    USING ERRCODE = 'P0003';
            END IF;

            UPDATE public.qc_rule_versions
            SET status = 'RETIRED', effective_to = COALESCE(effective_to, v_now)
            WHERE id = p_version_id;

            INSERT INTO public.qc_rule_approvals (
                id, rule_version_id, reviewer_id, decision, decision_reason, decided_at
            ) VALUES (
                gen_random_uuid(), p_version_id, p_reviewer_id, 'RETIRED', p_reason, v_now
            );

            INSERT INTO public.audit_logs (
                id, actor_user_id, actor_role, action, entity_type, entity_id,
                reason, before_state, after_state, created_at
            ) VALUES (
                gen_random_uuid(), p_reviewer_id, v_actor_role, 'QC_VERSION_RETIRED',
                'qc_rule_version', p_version_id, p_reason,
                jsonb_build_object('status', v_ver_status),
                jsonb_build_object('status', 'RETIRED'), v_now
            );
        END;
        $$;

        -- Source-version correction functions (SECURITY DEFINER owned by vutto_migrator)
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
            v_now timestamptz := clock_timestamp();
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

            UPDATE public.refurb_parts
            SET is_current = false, superseded_by_id = v_new_id
            WHERE id = v_old.id;

            INSERT INTO public.refurb_parts (
                id, logical_part_install_id, record_version, is_current, superseded_by_id, correction_reason,
                refurb_record_id, part_id, vendor_id, part_category, serial_no, batch_no,
                installed_at, removed_at, removal_reason, created_at
            ) VALUES (
                v_new_id, v_old.logical_part_install_id, v_old.record_version + 1, true, NULL, p_reason,
                v_target_rr_id, v_old.part_id, v_old.vendor_id,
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
                jsonb_build_object('current_id', v_new_id, 'record_version', v_old.record_version + 1, 'removed_at', CASE WHEN p_set_removed_at THEN p_removed_at ELSE v_old.removed_at END),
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
            v_now timestamptz := clock_timestamp();
            v_lock_vid uuid;
            v_part public.refurb_parts%ROWTYPE;
            v_new_part_id uuid;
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

            UPDATE public.refurb_records
            SET is_current = false, superseded_by_id = v_new_id
            WHERE id = v_old.id;

            INSERT INTO public.refurb_records (
                id, logical_refurb_id, record_version, is_current, superseded_by_id, correction_reason,
                refurb_code, vehicle_id, started_at, completed_at, facility_code, status, created_at
            ) VALUES (
                v_new_id, v_old.logical_refurb_id, v_old.record_version + 1, true, NULL, p_reason,
                v_old.refurb_code, v_new_vehicle_id,
                COALESCE(p_started_at, v_old.started_at),
                CASE WHEN p_set_completed_at THEN p_completed_at ELSE v_old.completed_at END,
                COALESCE(p_facility_code, v_old.facility_code),
                COALESCE(p_status, v_old.status),
                v_now
            );

            -- Atomically re-anchor current child refurb_parts onto the new current refurb_record version
            FOR v_part IN
                SELECT * FROM public.refurb_parts
                WHERE refurb_record_id = v_old.id AND is_current = true
                ORDER BY id
                FOR UPDATE
            LOOP
                v_new_part_id := gen_random_uuid();
                UPDATE public.refurb_parts
                SET is_current = false, superseded_by_id = v_new_part_id
                WHERE id = v_part.id;

                INSERT INTO public.refurb_parts (
                    id, logical_part_install_id, record_version, is_current, superseded_by_id, correction_reason,
                    refurb_record_id, part_id, vendor_id, part_category, serial_no, batch_no,
                    installed_at, removed_at, removal_reason, created_at
                ) VALUES (
                    v_new_part_id, v_part.logical_part_install_id, v_part.record_version + 1, true, NULL,
                    'Parent refurb_record superseded by ' || v_new_id::text,
                    v_new_id, v_part.part_id, v_part.vendor_id, v_part.part_category, v_part.serial_no, v_part.batch_no,
                    v_part.installed_at, v_part.removed_at, v_part.removal_reason, v_now
                );
            END LOOP;

            INSERT INTO public.audit_logs (
                id, actor_user_id, actor_role, action, entity_type, entity_id,
                reason, before_state, after_state, created_at
            ) VALUES (
                gen_random_uuid(), p_actor_id, v_actor_role, 'REFURB_RECORD_CORRECTED',
                'refurb_record', v_new_id, p_reason,
                jsonb_build_object('superseded_id', v_old.id, 'vehicle_id', v_old.vehicle_id),
                jsonb_build_object('current_id', v_new_id, 'vehicle_id', v_new_vehicle_id),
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
            v_now timestamptz := clock_timestamp();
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

            UPDATE public.warranty_claims
            SET is_current = false, superseded_by_id = v_new_id
            WHERE id = v_old.id;

            INSERT INTO public.warranty_claims (
                id, logical_claim_id, record_version, is_current, superseded_by_id, correction_reason,
                claim_code, source_event_id, payload_hash, vehicle_id, refurb_record_id,
                failure_occurred_at, reported_at, failure_category, symptom_summary, status, created_at
            ) VALUES (
                v_new_id, v_old.logical_claim_id, v_old.record_version + 1, true, NULL, p_reason,
                v_old.claim_code, v_old.source_event_id, v_old.payload_hash,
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
                jsonb_build_object('current_id', v_new_id, 'failure_occurred_at', COALESCE(p_failure_occurred_at, v_old.failure_occurred_at)),
                v_now
            );

            RETURN v_new_id;
        END;
        $$;
        """
    )

    # ------------------------------------------------------------------
    # 6. Explicit least-privilege table and function grants for vutto_app
    # ------------------------------------------------------------------
    op.execute(
        """
        -- Revoke all from PUBLIC on all functions
        REVOKE ALL ON ALL FUNCTIONS IN SCHEMA public FROM PUBLIC;
        REVOKE ALL ON ALL FUNCTIONS IN SCHEMA qc_internal FROM PUBLIC;

        -- Explicit table privileges for vutto_app (never DELETE, never TRUNCATE)
        REVOKE ALL ON ALL TABLES IN SCHEMA public FROM PUBLIC;
        REVOKE ALL ON ALL TABLES IN SCHEMA public FROM vutto_app;

        -- Mutable business tables (SELECT, INSERT, UPDATE)
        GRANT SELECT, INSERT, UPDATE ON TABLE
            public.users,
            public.vehicles,
            public.vehicle_registration_history,
            public.vendors,
            public.parts,
            public.service_events,
            public.claim_evidence,
            public.failure_patterns,
            public.cost_entries
        TO vutto_app;

        -- Versioned source & QC lifecycle tables (SELECT, INSERT only; updates via SECURITY DEFINER)
        GRANT SELECT, INSERT ON TABLE
            public.refurb_records,
            public.refurb_parts,
            public.warranty_claims,
            public.qc_prevention_rules,
            public.qc_rule_versions
        TO vutto_app;

        -- Append-only tables (SELECT, INSERT only)
        GRANT SELECT, INSERT ON TABLE
            public.audit_logs,
            public.claim_attribution_assessments,
            public.claim_part_links,
            public.pattern_detection_runs,
            public.failure_pattern_snapshots,
            public.pattern_evidence
        TO vutto_app;

        -- qc_rule_approvals: SELECT only for vutto_app (inserted solely by qc_internal functions)
        GRANT SELECT ON TABLE public.qc_rule_approvals TO vutto_app;

        -- Sequences
        GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO vutto_app;

        -- Ownership & explicit EXECUTE grants on controlled SECURITY DEFINER functions
        ALTER FUNCTION qc_internal.qc_decide_rule_version(uuid, uuid, uuid, text, text, boolean, boolean) OWNER TO vutto_migrator;
        ALTER FUNCTION qc_internal.qc_activate_approved_version(uuid, uuid, uuid, text, boolean) OWNER TO vutto_migrator;
        ALTER FUNCTION qc_internal.qc_deactivate_active_version(uuid, uuid, text, boolean) OWNER TO vutto_migrator;
        ALTER FUNCTION qc_internal.qc_retire_version(uuid, uuid, uuid, text) OWNER TO vutto_migrator;

        GRANT EXECUTE ON FUNCTION qc_internal.qc_decide_rule_version(uuid, uuid, uuid, text, text, boolean, boolean) TO vutto_app;
        GRANT EXECUTE ON FUNCTION qc_internal.qc_activate_approved_version(uuid, uuid, uuid, text, boolean) TO vutto_app;
        GRANT EXECUTE ON FUNCTION qc_internal.qc_deactivate_active_version(uuid, uuid, text, boolean) TO vutto_app;
        GRANT EXECUTE ON FUNCTION qc_internal.qc_retire_version(uuid, uuid, uuid, text) TO vutto_app;

        ALTER FUNCTION public.correct_refurb_part(uuid, uuid, text, timestamptz, timestamptz, boolean, text, varchar, varchar, boolean, varchar, boolean, uuid) OWNER TO vutto_migrator;
        ALTER FUNCTION public.correct_refurb_record(uuid, uuid, text, uuid, timestamptz, timestamptz, boolean, varchar, varchar) OWNER TO vutto_migrator;
        ALTER FUNCTION public.correct_warranty_claim(uuid, uuid, text, uuid, uuid, timestamptz, varchar, text, varchar) OWNER TO vutto_migrator;

        GRANT EXECUTE ON FUNCTION public.correct_refurb_part(uuid, uuid, text, timestamptz, timestamptz, boolean, text, varchar, varchar, boolean, varchar, boolean, uuid) TO vutto_app;
        GRANT EXECUTE ON FUNCTION public.correct_refurb_record(uuid, uuid, text, uuid, timestamptz, timestamptz, boolean, varchar, varchar) TO vutto_app;
        GRANT EXECUTE ON FUNCTION public.correct_warranty_claim(uuid, uuid, text, uuid, uuid, timestamptz, varchar, text, varchar) TO vutto_app;
        GRANT EXECUTE ON FUNCTION public.fn_verify_assessment_by_id(uuid) TO vutto_app;
        """
    )


def downgrade() -> None:
    # ------------------------------------------------------------------
    # 1. Drop triggers, functions, and qc_internal schema
    # ------------------------------------------------------------------
    op.execute(
        """
        DROP TRIGGER IF EXISTS trg_qc_versions_no_truncate ON public.qc_rule_versions;
        DROP TRIGGER IF EXISTS trg_qc_rule_versions_guard ON public.qc_rule_versions;
        DROP TRIGGER IF EXISTS trg_qc_versions_initial_insert ON public.qc_rule_versions;
        DROP TRIGGER IF EXISTS trg_qc_rules_no_truncate ON public.qc_prevention_rules;
        DROP TRIGGER IF EXISTS trg_qc_prevention_rules_active_version ON public.qc_prevention_rules;
        DROP TRIGGER IF EXISTS trg_qc_rules_initial_insert ON public.qc_prevention_rules;

        DROP TRIGGER IF EXISTS trg_links_verify_assessment_commit ON public.claim_part_links;
        DROP TRIGGER IF EXISTS trg_assessments_verify_commit ON public.claim_attribution_assessments;
        DROP TRIGGER IF EXISTS trg_refurb_parts_post_assessment_audit ON public.refurb_parts;
        """
    )

    for src_tbl in ("warranty_claims", "refurb_parts", "refurb_records"):
        op.execute(
            f"""
            DROP TRIGGER IF EXISTS trg_{src_tbl}_no_truncate ON public.{src_tbl};
            DROP TRIGGER IF EXISTS trg_{src_tbl}_dml_guard ON public.{src_tbl};
            DROP TRIGGER IF EXISTS trg_{src_tbl}_insert_guard ON public.{src_tbl};
            """
        )

    for tbl in (
        "qc_rule_approvals",
        "pattern_evidence",
        "failure_pattern_snapshots",
        "pattern_detection_runs",
        "claim_part_links",
        "claim_attribution_assessments",
        "audit_logs",
    ):
        op.execute(
            f"""
            DROP TRIGGER IF EXISTS trg_{tbl}_no_truncate ON public.{tbl};
            DROP TRIGGER IF EXISTS trg_{tbl}_immutable ON public.{tbl};
            """
        )

    op.execute(
        """
        DROP FUNCTION IF EXISTS public.correct_warranty_claim(uuid, uuid, text, uuid, uuid, timestamptz, varchar, text, varchar);
        DROP FUNCTION IF EXISTS public.correct_refurb_record(uuid, uuid, text, uuid, timestamptz, timestamptz, boolean, varchar, varchar);
        DROP FUNCTION IF EXISTS public.correct_refurb_part(uuid, uuid, text, timestamptz, timestamptz, boolean, text, varchar, varchar, boolean, varchar, boolean, uuid);

        DROP SCHEMA IF EXISTS qc_internal CASCADE;

        DROP FUNCTION IF EXISTS public.fn_guard_qc_rule_version_mutation();
        DROP FUNCTION IF EXISTS public.fn_guard_active_qc_version();
        DROP FUNCTION IF EXISTS public.fn_guard_qc_versions_initial_insert();
        DROP FUNCTION IF EXISTS public.fn_guard_qc_rules_initial_insert();
        DROP FUNCTION IF EXISTS public.fn_verify_assessment_commit_from_link();
        DROP FUNCTION IF EXISTS public.fn_verify_assessment_commit();
        DROP FUNCTION IF EXISTS public.fn_verify_assessment_by_id(uuid);
        DROP FUNCTION IF EXISTS public.fn_audit_part_added_after_assessment();
        DROP FUNCTION IF EXISTS public.fn_guard_versioned_source_dml();
        DROP FUNCTION IF EXISTS public.fn_guard_versioned_source_insert();
        DROP FUNCTION IF EXISTS public.fn_prevent_truncate();
        DROP FUNCTION IF EXISTS public.fn_prevent_update_or_delete();
        """
    )

    # ------------------------------------------------------------------
    # 2. Drop circular composite FK before dropping QC tables
    # ------------------------------------------------------------------
    op.drop_constraint(
        "fk_qc_prevention_rules_active_version_same_rule",
        "qc_prevention_rules",
        type_="foreignkey",
    )

    # ------------------------------------------------------------------
    # 3. Drop all 21 tables in reverse topological order
    # ------------------------------------------------------------------
    op.drop_table("qc_rule_approvals")
    op.drop_table("qc_rule_versions")
    op.drop_table("qc_prevention_rules")
    op.drop_table("cost_entries")
    op.drop_table("pattern_evidence")
    op.drop_table("failure_pattern_snapshots")
    op.drop_table("pattern_detection_runs")
    op.drop_table("failure_patterns")
    op.drop_table("claim_part_links")
    op.drop_table("claim_attribution_assessments")
    op.drop_table("claim_evidence")
    op.drop_table("service_events")
    op.drop_table("warranty_claims")
    op.drop_table("refurb_parts")
    op.drop_table("refurb_records")
    op.drop_table("parts")
    op.drop_table("vendors")
    op.drop_table("vehicle_registration_history")
    op.drop_table("vehicles")
    op.drop_table("audit_logs")
    op.drop_table("users")
