"""PostgreSQL 16 integration tests for Migration 0005 (M4 traceability hardening)."""

from __future__ import annotations

import hashlib
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, text
from sqlalchemy.exc import IntegrityError, ProgrammingError
from sqlalchemy.orm import Session

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _uid() -> uuid.UUID:
    return uuid.uuid4()


def _tag() -> str:
    return uuid.uuid4().hex[:8].upper()


def _sha(label: str) -> str:
    return hashlib.sha256(label.encode("utf-8")).hexdigest()


def _seed_user(session: Session, role: str = "ANALYST") -> uuid.UUID:
    uid = _uid()
    t = _tag()
    session.execute(
        text(
            "INSERT INTO public.users "
            "(id, username, email, password_hash, role, is_active, created_at) "
            "VALUES (:id, :u, :e, :h, :r, true, :ts)"
        ),
        {
            "id": uid,
            "u": f"m4u_{t}",
            "e": f"m4u_{t}@example.test",
            "h": "$argon2id$v=19$m=65536,t=3,p=4$test$hash",
            "r": role,
            "ts": datetime.now(UTC),
        },
    )
    session.commit()
    return uid


def _seed_vehicle(session: Session) -> uuid.UUID:
    vid = _uid()
    t = _tag()
    session.execute(
        text(
            "INSERT INTO public.vehicles (id, vehicle_code, make, model, model_year, created_at) "
            "VALUES (:id, :vc, 'Honda', 'Activa', 2023, :ts)"
        ),
        {"id": vid, "vc": f"M4V-{t}", "ts": datetime.now(UTC)},
    )
    session.commit()
    return vid


def _seed_refurb(session: Session, vehicle_id: uuid.UUID, started_at: datetime) -> uuid.UUID:
    rid = _uid()
    t = _tag()
    session.execute(
        text(
            "INSERT INTO public.refurb_records ("
            "id, logical_refurb_id, record_version, is_current, "
            "superseded_by_id, superseded_at, correction_reason, "
            "refurb_code, vehicle_id, started_at, completed_at, facility_code, status, created_at"
            ") VALUES ("
            ":id, :id, 1, true, NULL, NULL, NULL, :code, :vid, :st, NULL, 'FAC-1', 'COMPLETED', :ts"
            ")"
        ),
        {
            "id": rid,
            "code": f"M4R-{t}",
            "vid": vehicle_id,
            "st": started_at,
            "ts": datetime.now(UTC),
        },
    )
    session.commit()
    return rid


def _seed_claim(
    session: Session,
    vehicle_id: uuid.UUID,
    failure_at: datetime,
    *,
    refurb_record_id: uuid.UUID | None = None,
    status: str = "OPEN",
    category: str = "BRAKE",
) -> uuid.UUID:
    cid = _uid()
    t = _tag()
    evt = f"evt-m4-{t}"
    session.execute(
        text(
            "INSERT INTO public.warranty_claims ("
            "id, logical_claim_id, record_version, is_current, "
            "superseded_by_id, superseded_at, correction_reason, "
            "claim_code, source_event_id, payload_hash, vehicle_id, refurb_record_id, "
            "failure_occurred_at, reported_at, failure_category, "
            "symptom_summary, status, created_at"
            ") VALUES ("
            ":id, :id, 1, true, NULL, NULL, NULL, :cc, :evt, :ph, :vid, :rr, "
            ":fat, :rep, :cat, 'Brake vibration', :st, :ts"
            ")"
        ),
        {
            "id": cid,
            "cc": f"M4C-{t}",
            "evt": evt,
            "ph": _sha(evt),
            "vid": vehicle_id,
            "rr": refurb_record_id,
            "fat": failure_at,
            "rep": failure_at + timedelta(hours=1),
            "cat": category,
            "st": status,
            "ts": datetime.now(UTC),
        },
    )
    session.commit()
    return cid


def _seed_service_event(
    session: Session,
    claim_id: uuid.UUID,
    occurred_at: datetime,
    *,
    event_type: str = "INSPECTION",
) -> uuid.UUID:
    se_id = _uid()
    session.execute(
        text(
            "INSERT INTO public.service_events ("
            "id, warranty_claim_id, event_code, event_type, "
            "occurred_at, odometer_km, notes, created_at"
            ") VALUES (:id, :cid, :code, :etype, :ts, 12500, 'Verified', :ts)"
        ),
        {
            "id": se_id,
            "cid": claim_id,
            "code": f"M4SE-{_tag()}",
            "etype": event_type,
            "ts": occurred_at,
        },
    )
    session.commit()
    return se_id


def _seed_claim_evidence(
    session: Session,
    claim_id: uuid.UUID,
    observed_at: datetime,
    *,
    service_event_id: uuid.UUID | None = None,
    evidence_type: str = "TECHNICIAN_NOTE",
    target_part_category: str | None = "BRAKE",
) -> uuid.UUID:
    ce_id = _uid()
    session.execute(
        text(
            "INSERT INTO public.claim_evidence ("
            "id, warranty_claim_id, service_event_id, evidence_type, "
            "target_part_category, summary, observed_at, metadata_json"
            ") VALUES (:id, :cid, :se, :etype, :cat, 'Pad wear observed', :ts, '{}'::jsonb)"
        ),
        {
            "id": ce_id,
            "cid": claim_id,
            "se": service_event_id,
            "etype": evidence_type,
            "cat": target_part_category,
            "ts": observed_at,
        },
    )
    session.commit()
    return ce_id


def test_migration_0005_append_only_privileges_and_catalog(
    app_session: Session, migrator_engine: Engine
) -> None:
    """Verify service_events & claim_evidence append-only triggers and zero UPDATE grants."""
    t_fail = datetime.now(UTC) - timedelta(days=1)
    vid = _seed_vehicle(app_session)
    cid = _seed_claim(app_session, vid, t_fail)

    se_id = _seed_service_event(app_session, cid, t_fail, event_type="DIAG_STEP_1")
    ce_id = _seed_claim_evidence(
        app_session,
        cid,
        t_fail,
        service_event_id=se_id,
        evidence_type="SERIAL_CAPTURE",
        target_part_category=None,
    )

    # SELECT permitted as vutto_app
    se_row = app_session.execute(
        text("SELECT event_type FROM public.service_events WHERE id = :id"), {"id": se_id}
    ).scalar_one()
    ce_row = app_session.execute(
        text(
            "SELECT evidence_type, target_part_category FROM public.claim_evidence WHERE id = :id"
        ),
        {"id": ce_id},
    ).fetchone()
    assert se_row == "DIAG_STEP_1"
    assert ce_row == ("SERIAL_CAPTURE", None)

    # Direct UPDATE / DELETE / TRUNCATE / DISABLE TRIGGER rejected for vutto_app (42501)
    for bad_sql, params in (
        ("UPDATE public.service_events SET notes = 'tampered' WHERE id = :id", {"id": se_id}),
        ("DELETE FROM public.service_events WHERE id = :id", {"id": se_id}),
        ("TRUNCATE TABLE public.service_events", {}),
        ("ALTER TABLE public.service_events DISABLE TRIGGER trg_service_events_immutable", {}),
        ("UPDATE public.claim_evidence SET summary = 'tampered' WHERE id = :id", {"id": ce_id}),
        ("DELETE FROM public.claim_evidence WHERE id = :id", {"id": ce_id}),
        ("TRUNCATE TABLE public.claim_evidence", {}),
        ("ALTER TABLE public.claim_evidence DISABLE TRIGGER trg_claim_evidence_immutable", {}),
    ):
        with pytest.raises(ProgrammingError) as exc_info:
            app_session.execute(text(bad_sql), params)
        assert getattr(exc_info.value.orig, "sqlstate", None) == "42501"
        app_session.rollback()

    # Even vutto_migrator triggers enforce append-only DML on service_events & claim_evidence
    with migrator_engine.connect() as mconn:
        for mig_sql, params in (
            ("UPDATE public.service_events SET notes = 'rewrite' WHERE id = :id", {"id": se_id}),
            ("DELETE FROM public.service_events WHERE id = :id", {"id": se_id}),
            ("UPDATE public.claim_evidence SET summary = 'rewrite' WHERE id = :id", {"id": ce_id}),
            ("DELETE FROM public.claim_evidence WHERE id = :id", {"id": ce_id}),
        ):
            with pytest.raises(ProgrammingError) as exc_mig:
                mconn.execute(text(mig_sql), params)
            assert getattr(exc_mig.value.orig, "sqlstate", None) == "42501"
            mconn.rollback()

        # Table-level privileges for vutto_app: only INSERT & SELECT (no UPDATE/DELETE/TRUNCATE)
        for tbl in ("service_events", "claim_evidence"):
            tbl_privs = {
                row[0]
                for row in mconn.execute(
                    text(
                        "SELECT privilege_type FROM information_schema.role_table_grants "
                        "WHERE table_schema = 'public' AND table_name = :tbl "
                        "AND grantee IN ('vutto_app', 'PUBLIC')"
                    ),
                    {"tbl": tbl},
                ).fetchall()
            }
            assert tbl_privs == {"INSERT", "SELECT"}

            col_update_privs = mconn.execute(
                text(
                    "SELECT count(*) FROM information_schema.column_privileges "
                    "WHERE table_schema = 'public' AND table_name = :tbl "
                    "AND grantee IN ('vutto_app', 'PUBLIC') AND privilege_type = 'UPDATE'"
                ),
                {"tbl": tbl},
            ).scalar_one()
            assert col_update_privs == 0

            trgs = [
                tuple(row)
                for row in mconn.execute(
                    text(
                        "SELECT tgname, tgenabled FROM pg_trigger "
                        "WHERE tgrelid = (:rel)::regclass AND NOT tgisinternal "
                        "ORDER BY tgname"
                    ),
                    {"rel": f"public.{tbl}"},
                ).fetchall()
            ]
            assert trgs == [
                (f"trg_{tbl}_immutable", "O"),
                (f"trg_{tbl}_no_truncate", "O"),
            ]

        # Function owner, SECURITY DEFINER/INVOKER, search_path, and ACLs
        procs = [
            tuple(row)
            for row in mconn.execute(
                text(
                    "SELECT p.proname, pg_get_userbyid(p.proowner), p.prosecdef, p.proconfig, "
                    "has_function_privilege('vutto_app', p.oid, 'EXECUTE'), "
                    "has_function_privilege('public', p.oid, 'EXECUTE') "
                    "FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
                    "WHERE n.nspname = 'public' AND p.proname IN "
                    "('correct_warranty_claim', 'fn_guard_versioned_source_insert') "
                    "ORDER BY p.proname"
                )
            ).fetchall()
        ]
        assert procs == [
            (
                "correct_warranty_claim",
                "vutto_migrator",
                True,
                ["search_path=pg_catalog, public"],
                True,
                False,
            ),
            (
                "fn_guard_versioned_source_insert",
                "vutto_migrator",
                False,
                ["search_path=pg_catalog, public"],
                False,
                False,
            ),
        ]


def test_migration_0005_event_and_evidence_check_constraints(app_session: Session) -> None:
    """Verify normalized uppercase CHECK constraints and nullable target_part_category."""
    t_fail = datetime.now(UTC) - timedelta(days=1)
    vid = _seed_vehicle(app_session)
    cid = _seed_claim(app_session, vid, t_fail)

    for bad_code in ("", "   ", "inspection", "BRAKE-1", "BRAKE 1", "BRAKE\n"):
        with pytest.raises(IntegrityError) as exc_se:
            _seed_service_event(app_session, cid, t_fail, event_type=bad_code)
        assert getattr(exc_se.value.orig, "sqlstate", None) == "23514"
        app_session.rollback()

        with pytest.raises(IntegrityError) as exc_ce:
            _seed_claim_evidence(app_session, cid, t_fail, evidence_type=bad_code)
        assert getattr(exc_ce.value.orig, "sqlstate", None) == "23514"
        app_session.rollback()

        with pytest.raises(IntegrityError) as exc_cat:
            _seed_claim_evidence(
                app_session, cid, t_fail, evidence_type="NOTE", target_part_category=bad_code
            )
        assert getattr(exc_cat.value.orig, "sqlstate", None) == "23514"
        app_session.rollback()

    se_ok = _seed_service_event(app_session, cid, t_fail, event_type="ROAD_TEST_01")
    ce_ok = _seed_claim_evidence(
        app_session,
        cid,
        t_fail,
        service_event_id=se_ok,
        evidence_type="PART_TAG_2",
        target_part_category="BRAKE_SYSTEM_1",
    )
    assert se_ok is not None
    assert ce_ok is not None


def test_migration_0005_claim_lifecycle_audit_and_child_lineage(app_session: Session) -> None:
    """Verify OPEN -> UNDER_REVIEW -> CLOSED, blocked skips/reopens, and atomic audit logs."""
    analyst = _seed_user(app_session, "ANALYST")
    t0 = datetime.now(UTC) - timedelta(days=5)
    t_fail = datetime.now(UTC) - timedelta(days=2)
    vid = _seed_vehicle(app_session)
    rr_v1 = _seed_refurb(app_session, vid, t0)

    # New claim v1 cannot start in UNDER_REVIEW or CLOSED directly
    for bad_status in ("UNDER_REVIEW", "CLOSED"):
        with pytest.raises(IntegrityError) as exc_v1:
            _seed_claim(app_session, vid, t_fail, refurb_record_id=rr_v1, status=bad_status)
        assert getattr(exc_v1.value.orig, "sqlstate", None) == "23514"
        app_session.rollback()

    c1 = _seed_claim(app_session, vid, t_fail, refurb_record_id=rr_v1, status="OPEN")
    se_v1 = _seed_service_event(app_session, c1, t_fail, event_type="INSPECTION")
    ce_v1 = _seed_claim_evidence(
        app_session, c1, t_fail, service_event_id=se_v1, evidence_type="TECHNICIAN_NOTE"
    )

    # OPEN -> CLOSED must fail with zero new versions and zero audit logs
    audit_before_skip = app_session.execute(
        text("SELECT count(*) FROM public.audit_logs")
    ).scalar_one()
    with pytest.raises(IntegrityError) as exc_skip:
        app_session.execute(
            text(
                "SELECT public.correct_warranty_claim("
                ":cid, :actor, 'Skip review', NULL, NULL, NULL, NULL, NULL, 'CLOSED')"
            ),
            {"cid": c1, "actor": analyst},
        )
    assert getattr(exc_skip.value.orig, "sqlstate", None) == "23514"
    app_session.rollback()
    assert (
        app_session.execute(
            text("SELECT count(*) FROM public.warranty_claims WHERE logical_claim_id = :lid"),
            {"lid": c1},
        ).scalar_one()
        == 1
    )
    assert (
        app_session.execute(text("SELECT count(*) FROM public.audit_logs")).scalar_one()
        == audit_before_skip
    )

    # OPEN -> UNDER_REVIEW succeeds
    c2 = app_session.execute(
        text(
            "SELECT public.correct_warranty_claim("
            ":cid, :actor, 'Start review', NULL, NULL, NULL, 'ELECTRICAL', NULL, 'UNDER_REVIEW')"
        ),
        {"cid": c1, "actor": analyst},
    ).scalar_one()
    app_session.commit()

    # UNDER_REVIEW -> OPEN must fail
    with pytest.raises(IntegrityError) as exc_back:
        app_session.execute(
            text(
                "SELECT public.correct_warranty_claim("
                ":cid, :actor, 'Revert', NULL, NULL, NULL, NULL, NULL, 'OPEN')"
            ),
            {"cid": c2, "actor": analyst},
        )
    assert getattr(exc_back.value.orig, "sqlstate", None) == "23514"
    app_session.rollback()

    # Later supersession of rr_v1 -> rr_v2 must NOT break status transition with refurb=NULL
    rr_v2 = app_session.execute(
        text(
            "SELECT public.correct_refurb_record("
            ":rr, :actor, 'Facility code note', NULL, NULL, NULL, false, 'FAC-2', NULL)"
        ),
        {"rr": rr_v1, "actor": analyst},
    ).scalar_one()
    app_session.commit()
    assert rr_v2 != rr_v1

    # UNDER_REVIEW -> CLOSED succeeds while keeping historical rr_v1 FK intact
    c3 = app_session.execute(
        text(
            "SELECT public.correct_warranty_claim("
            ":cid, :actor, 'Close claim', NULL, NULL, NULL, NULL, 'Confirmed closed', 'CLOSED')"
        ),
        {"cid": c2, "actor": analyst},
    ).scalar_one()
    app_session.commit()

    # CLOSED -> OPEN and CLOSED -> UNDER_REVIEW both fail with no extra version/audit row
    audit_before_reopen = app_session.execute(
        text("SELECT count(*) FROM public.audit_logs")
    ).scalar_one()
    for reopen_target in ("OPEN", "UNDER_REVIEW"):
        with pytest.raises(IntegrityError) as exc_reopen:
            app_session.execute(
                text(
                    "SELECT public.correct_warranty_claim("
                    ":cid, :actor, 'Attempt reopen', NULL, NULL, NULL, NULL, NULL, :st)"
                ),
                {"cid": c3, "actor": analyst, "st": reopen_target},
            )
        assert getattr(exc_reopen.value.orig, "sqlstate", None) == "23514"
        app_session.rollback()
    assert (
        app_session.execute(text("SELECT count(*) FROM public.audit_logs")).scalar_one()
        == audit_before_reopen
    )

    # Same-status correction (p_status=NULL) remains valid while CLOSED
    c4 = app_session.execute(
        text(
            "SELECT public.correct_warranty_claim("
            ":cid, :actor, 'Clarify note without status change', "
            "NULL, NULL, NULL, NULL, 'Finalized', NULL)"
        ),
        {"cid": c3, "actor": analyst},
    ).scalar_one()
    app_session.commit()

    versions = [
        tuple(row)
        for row in app_session.execute(
            text(
                "SELECT id, record_version, is_current, status FROM public.warranty_claims "
                "WHERE logical_claim_id = :lid ORDER BY record_version"
            ),
            {"lid": c1},
        ).fetchall()
    ]
    assert versions == [
        (c1, 1, False, "OPEN"),
        (c2, 2, False, "UNDER_REVIEW"),
        (c3, 3, False, "CLOSED"),
        (c4, 4, True, "CLOSED"),
    ]

    # Child rows remain attached to c1 and discoverable across logical_claim_id lineage
    events_via_lineage = (
        app_session.execute(
            text(
                "SELECT se.id FROM public.service_events se "
                "JOIN public.warranty_claims wc ON wc.id = se.warranty_claim_id "
                "WHERE wc.logical_claim_id = :lid"
            ),
            {"lid": c1},
        )
        .scalars()
        .all()
    )
    evidence_via_lineage = (
        app_session.execute(
            text(
                "SELECT ce.id FROM public.claim_evidence ce "
                "JOIN public.warranty_claims wc ON wc.id = ce.warranty_claim_id "
                "WHERE wc.logical_claim_id = :lid"
            ),
            {"lid": c1},
        )
        .scalars()
        .all()
    )
    assert events_via_lineage == [se_v1]
    assert evidence_via_lineage == [ce_v1]

    # Audit log for c2 contains explicit before/after status, vehicle, refurb, category, ts
    audit_row = app_session.execute(
        text(
            "SELECT before_state, after_state FROM public.audit_logs "
            "WHERE entity_type = 'warranty_claim' AND entity_id = :cid"
        ),
        {"cid": c2},
    ).fetchone()
    assert audit_row is not None
    before_state, after_state = audit_row
    for state in (before_state, after_state):
        for key in (
            "status",
            "vehicle_id",
            "refurb_record_id",
            "failure_category",
            "failure_occurred_at",
            "logical_claim_id",
            "record_version",
        ):
            assert key in state
    assert before_state["status"] == "OPEN"
    assert after_state["status"] == "UNDER_REVIEW"
    assert before_state["failure_category"] == "BRAKE"
    assert after_state["failure_category"] == "ELECTRICAL"
    assert before_state["vehicle_id"] == str(vid)
    assert after_state["vehicle_id"] == str(vid)
    assert before_state["refurb_record_id"] == str(rr_v1)
    assert after_state["refurb_record_id"] == str(rr_v1)


def test_migration_0005_refurb_consistency_and_attribution_vehicle_lock(
    app_session: Session,
) -> None:
    """Verify refurb association checks (INSERT + correct) and vehicle lock after attribution."""
    analyst = _seed_user(app_session, "ANALYST")
    t0 = datetime.now(UTC) - timedelta(days=5)
    t_fail = datetime.now(UTC) - timedelta(days=1)

    vid1 = _seed_vehicle(app_session)
    vid2 = _seed_vehicle(app_session)
    rr1_v1 = _seed_refurb(app_session, vid1, t0)
    rr2_v1 = _seed_refurb(app_session, vid2, t0)

    # Supersede rr1_v1 -> rr1_v2
    rr1_v2 = app_session.execute(
        text(
            "SELECT public.correct_refurb_record("
            ":rr, :actor, 'Update facility', NULL, NULL, NULL, false, 'FAC-2', NULL)"
        ),
        {"rr": rr1_v1, "actor": analyst},
    ).scalar_one()
    app_session.commit()

    # 1. Direct v1 INSERT with superseded refurb_record rejected
    with pytest.raises(IntegrityError) as exc_sup_ins:
        _seed_claim(app_session, vid1, t_fail, refurb_record_id=rr1_v1)
    assert getattr(exc_sup_ins.value.orig, "sqlstate", None) == "23514"
    app_session.rollback()

    # 2. Direct v1 INSERT with another vehicle's refurb_record rejected
    with pytest.raises(IntegrityError) as exc_oth_ins:
        _seed_claim(app_session, vid1, t_fail, refurb_record_id=rr2_v1)
    assert getattr(exc_oth_ins.value.orig, "sqlstate", None) == "23514"
    app_session.rollback()

    # 3. Direct v1 INSERT with current same-vehicle refurb_record succeeds
    c1 = _seed_claim(app_session, vid1, t_fail, refurb_record_id=rr1_v2)

    # 4. correct_warranty_claim rejects superseded or wrong-vehicle refurb_record_id
    with pytest.raises(IntegrityError) as exc_sup_corr:
        app_session.execute(
            text(
                "SELECT public.correct_warranty_claim("
                ":cid, :actor, 'Bad superseded refurb', NULL, :rr, NULL, NULL, NULL, NULL)"
            ),
            {"cid": c1, "actor": analyst, "rr": rr1_v1},
        )
    assert getattr(exc_sup_corr.value.orig, "sqlstate", None) == "23514"
    app_session.rollback()

    with pytest.raises(IntegrityError) as exc_oth_corr:
        app_session.execute(
            text(
                "SELECT public.correct_warranty_claim("
                ":cid, :actor, 'Bad other-vehicle refurb', NULL, :rr, NULL, NULL, NULL, NULL)"
            ),
            {"cid": c1, "actor": analyst, "rr": rr2_v1},
        )
    assert getattr(exc_oth_corr.value.orig, "sqlstate", None) == "23514"
    app_session.rollback()

    # Changing vehicle_id without updating inherited refurb_record_id rejected
    with pytest.raises(IntegrityError) as exc_orphan_rr:
        app_session.execute(
            text(
                "SELECT public.correct_warranty_claim("
                ":cid, :actor, 'Reassign without refurb', :vid2, NULL, NULL, NULL, NULL, NULL)"
            ),
            {"cid": c1, "actor": analyst, "vid2": vid2},
        )
    assert getattr(exc_orphan_rr.value.orig, "sqlstate", None) == "23514"
    app_session.rollback()

    # 5. Before any assessment exists, changing vehicle_id WITH matching refurb_record_id succeeds
    c2 = app_session.execute(
        text(
            "SELECT public.correct_warranty_claim("
            ":cid, :actor, 'Reassign before attribution', :vid2, :rr2, NULL, NULL, NULL, NULL)"
        ),
        {"cid": c1, "actor": analyst, "vid2": vid2, "rr2": rr2_v1},
    ).scalar_one()
    app_session.commit()

    # 6. Record attribution assessment on c2 (vehicle vid2), then transition c2 -> c3 (UNDER_REVIEW)
    #    so the assessment sits on historical version c2 while c3 is current.
    app_session.execute(
        text(
            "INSERT INTO public.claim_attribution_assessments ("
            "id, warranty_claim_id, overall_status, candidate_evaluation_complete, "
            "evaluated_parts_count, eligible_candidates_count, competing_candidates_count, "
            "requires_human_review, evidence_summary, causal_disclaimer, evaluated_at"
            ") VALUES ("
            ":aid, :cid, 'INSUFFICIENT_EVIDENCE', true, 0, 0, 0, true, "
            "'No parts', 'Non-causal summary', :ts)"
        ),
        {"aid": _uid(), "cid": c2, "ts": datetime.now(UTC)},
    )
    app_session.commit()

    c3 = app_session.execute(
        text(
            "SELECT public.correct_warranty_claim("
            ":cid, :actor, 'Begin review after assessment', "
            "NULL, NULL, NULL, NULL, NULL, 'UNDER_REVIEW')"
        ),
        {"cid": c2, "actor": analyst},
    ).scalar_one()
    app_session.commit()

    # Changing vehicle_id on c3 must be rejected because c2 (same logical_claim_id) has assessment
    with pytest.raises(IntegrityError) as exc_attr_veh:
        app_session.execute(
            text(
                "SELECT public.correct_warranty_claim("
                ":cid, :actor, 'Try changing vehicle post-assessment', "
                ":vid1, :rr1, NULL, NULL, NULL, NULL)"
            ),
            {"cid": c3, "actor": analyst, "vid1": vid1, "rr1": rr1_v2},
        )
    assert getattr(exc_attr_veh.value.orig, "sqlstate", None) == "23514"
    app_session.rollback()

    current_vid = app_session.execute(
        text(
            "SELECT vehicle_id FROM public.warranty_claims "
            "WHERE logical_claim_id = :lid AND is_current = true"
        ),
        {"lid": c1},
    ).scalar_one()
    assert current_vid == vid2


def test_migration_0005_downgrade_and_reupgrade_preserves_data(
    migrated_test_db: tuple[str, str],
    app_engine: Engine,
    migrator_engine: Engine,
    app_session: Session,
) -> None:
    """Verify 0005 -> 0004 downgrade and 0004 -> 0005 re-upgrade preserve data and exact schemas."""
    _, mig_url = migrated_test_db
    t_fail = datetime.now(UTC) - timedelta(days=1)
    vid = _seed_vehicle(app_session)
    cid = _seed_claim(app_session, vid, t_fail)
    se_id = _seed_service_event(app_session, cid, t_fail, event_type="PRE_DOWNGRADE_TEST")
    ce_id = _seed_claim_evidence(
        app_session, cid, t_fail, service_event_id=se_id, evidence_type="LAB_NOTE"
    )
    app_session.close()

    # Dispose pooled connections so ALTER TABLE / FUNCTION DDL acquires locks cleanly
    app_engine.dispose()
    migrator_engine.dispose()

    cfg = Config(str(PROJECT_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(PROJECT_ROOT / "migrations"))
    cfg.set_main_option("sqlalchemy.url", mig_url)

    command.downgrade(cfg, "0004_m3_integrity_hardening")
    try:
        with migrator_engine.connect() as mconn:
            rev = mconn.execute(text("SELECT version_num FROM public.alembic_version")).scalar_one()
            assert rev == "0004_m3_integrity_hardening"

            tbl_count = mconn.execute(
                text(
                    "SELECT count(*) FROM information_schema.tables "
                    "WHERE table_schema = 'public' AND table_type = 'BASE TABLE' "
                    "AND table_name <> 'alembic_version'"
                )
            ).scalar_one()
            assert tbl_count == 21

            # Seeded records survive downgrade untouched
            assert (
                mconn.execute(
                    text("SELECT event_type FROM public.service_events WHERE id = :id"),
                    {"id": se_id},
                ).scalar_one()
                == "PRE_DOWNGRADE_TEST"
            )
            assert (
                mconn.execute(
                    text("SELECT evidence_type FROM public.claim_evidence WHERE id = :id"),
                    {"id": ce_id},
                ).scalar_one()
                == "LAB_NOTE"
            )

            # 0005 triggers and constraints removed; UPDATE grants restored
            trg_count = mconn.execute(
                text(
                    "SELECT count(*) FROM pg_trigger "
                    "WHERE tgrelid IN ("
                    "'public.service_events'::regclass, "
                    "'public.claim_evidence'::regclass"
                    ") AND NOT tgisinternal"
                )
            ).scalar_one()
            assert trg_count == 0

            chk_count = mconn.execute(
                text(
                    "SELECT count(*) FROM pg_constraint WHERE conname IN ("
                    "'ck_service_events_event_type_norm', "
                    "'ck_claim_evidence_evidence_type_norm', "
                    "'ck_claim_evidence_part_category_norm')"
                )
            ).scalar_one()
            assert chk_count == 0

            for tbl in ("service_events", "claim_evidence"):
                has_upd = mconn.execute(
                    text("SELECT has_table_privilege('vutto_app', :tbl, 'UPDATE')"),
                    {"tbl": f"public.{tbl}"},
                ).scalar_one()
                assert has_upd is True

            fn_row = mconn.execute(
                text(
                    "SELECT pg_get_userbyid(proowner), prosecdef, proconfig, "
                    "has_function_privilege('vutto_app', oid, 'EXECUTE'), "
                    "has_function_privilege('public', oid, 'EXECUTE') "
                    "FROM pg_proc "
                    "WHERE oid = 'public.correct_warranty_claim("
                    "uuid,uuid,text,uuid,uuid,timestamptz,varchar,text,varchar)'::regprocedure"
                )
            ).fetchone()
            assert fn_row is not None
            fn_owner, fn_secdef, fn_cfg, app_exec, pub_exec = fn_row
            assert fn_owner == "vutto_migrator"
            assert fn_secdef is True
            assert fn_cfg == ["search_path=pg_catalog, public"]
            assert app_exec is True
            assert pub_exec is False
    finally:
        migrator_engine.dispose()
        command.upgrade(cfg, "head")

    with migrator_engine.connect() as mconn:
        rev_after = mconn.execute(
            text("SELECT version_num FROM public.alembic_version")
        ).scalar_one()
        assert rev_after == "0005_m4_traceability_hardening"

        tbl_count_after = mconn.execute(
            text(
                "SELECT count(*) FROM information_schema.tables "
                "WHERE table_schema = 'public' AND table_type = 'BASE TABLE' "
                "AND table_name <> 'alembic_version'"
            )
        ).scalar_one()
        assert tbl_count_after == 21
        assert (
            mconn.execute(
                text("SELECT event_type FROM public.service_events WHERE id = :id"),
                {"id": se_id},
            ).scalar_one()
            == "PRE_DOWNGRADE_TEST"
        )
        assert (
            mconn.execute(
                text("SELECT evidence_type FROM public.claim_evidence WHERE id = :id"),
                {"id": ce_id},
            ).scalar_one()
            == "LAB_NOTE"
        )
