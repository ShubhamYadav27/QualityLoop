"""PostgreSQL 16 integration tests for privileges, CHECKs, FKs, temporal matrix, and functions."""

import hashlib
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import IntegrityError, ProgrammingError
from sqlalchemy.orm import Session


def _uid() -> uuid.UUID:
    return uuid.uuid4()


def _tag() -> str:
    return uuid.uuid4().hex[:8].upper()


def _sha(label: str) -> str:
    return hashlib.sha256(label.encode("utf-8")).hexdigest()


def _seed_user(session: Session, role: str) -> uuid.UUID:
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
            "u": f"user_{t}",
            "e": f"user_{t}@example.test",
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
        {"id": vid, "vc": f"VEH-{t}", "ts": datetime.now(UTC)},
    )
    session.commit()
    return vid


def _seed_part(session: Session, category: str = "BRAKE") -> uuid.UUID:
    pid = _uid()
    t = _tag()
    session.execute(
        text(
            "INSERT INTO public.parts "
            "(id, part_sku, name, part_category, compatible_makes_models, created_at) "
            "VALUES (:id, :sku, :name, :cat, :compat, :ts)"
        ),
        {
            "id": pid,
            "sku": f"SKU-{t}",
            "name": f"Part {t}",
            "cat": category,
            "compat": '[{"make": "Honda", "model": "Activa"}]',
            "ts": datetime.now(UTC),
        },
    )
    session.commit()
    return pid


def _seed_refurb(session: Session, vehicle_id: uuid.UUID, started_at: datetime) -> uuid.UUID:
    rid = _uid()
    t = _tag()
    session.execute(
        text(
            "INSERT INTO public.refurb_records ("
            "id, logical_refurb_id, record_version, is_current, "
            "superseded_by_id, correction_reason, "
            "refurb_code, vehicle_id, started_at, completed_at, facility_code, status, created_at"
            ") VALUES ("
            ":id, :id, 1, true, NULL, NULL, :code, :vid, :st, NULL, 'FAC-1', 'COMPLETED', :ts"
            ")"
        ),
        {
            "id": rid,
            "code": f"REF-{t}",
            "vid": vehicle_id,
            "st": started_at,
            "ts": datetime.now(UTC),
        },
    )
    session.commit()
    return rid


def _seed_refurb_part(
    session: Session,
    refurb_id: uuid.UUID,
    part_id: uuid.UUID,
    installed_at: datetime,
    removed_at: datetime | None = None,
    category: str = "BRAKE",
    serial_no: str | None = None,
) -> uuid.UUID:
    rpid = _uid()
    session.execute(
        text(
            "INSERT INTO public.refurb_parts ("
            "id, logical_part_install_id, record_version, is_current, "
            "superseded_by_id, correction_reason, "
            "refurb_record_id, part_id, vendor_id, part_category, serial_no, batch_no, "
            "installed_at, removed_at, removal_reason, created_at"
            ") VALUES ("
            ":id, :id, 1, true, NULL, NULL, :rr, :pid, NULL, :cat, "
            ":sn, NULL, :inst, :rem, NULL, :ts"
            ")"
        ),
        {
            "id": rpid,
            "rr": refurb_id,
            "pid": part_id,
            "cat": category,
            "sn": serial_no,
            "inst": installed_at,
            "rem": removed_at,
            "ts": datetime.now(UTC),
        },
    )
    session.commit()
    return rpid


def _seed_claim(
    session: Session,
    vehicle_id: uuid.UUID,
    failure_at: datetime,
    category: str = "BRAKE",
) -> uuid.UUID:
    cid = _uid()
    t = _tag()
    session.execute(
        text(
            "INSERT INTO public.warranty_claims ("
            "id, logical_claim_id, record_version, is_current, "
            "superseded_by_id, correction_reason, "
            "claim_code, source_event_id, payload_hash, vehicle_id, refurb_record_id, "
            "failure_occurred_at, reported_at, failure_category, "
            "symptom_summary, status, created_at"
            ") VALUES ("
            ":id, :id, 1, true, NULL, NULL, :cc, :evt, :ph, :vid, NULL, "
            ":fat, :rep, :cat, 'Noise', 'OPEN', :ts"
            ")"
        ),
        {
            "id": cid,
            "cc": f"CLM-{t}",
            "evt": f"evt-{t}",
            "ph": _sha(t),
            "vid": vehicle_id,
            "fat": failure_at,
            "rep": failure_at + timedelta(hours=1),
            "cat": category,
            "ts": datetime.now(UTC),
        },
    )
    session.commit()
    return cid


def test_role_and_privilege_boundaries(app_session: Session, migrator_engine: Engine) -> None:
    # 1. vutto_app cannot CREATE tables in public or qc_internal
    with pytest.raises(ProgrammingError):
        app_session.execute(text("CREATE TABLE public.rogue_tbl (id int)"))
    app_session.rollback()

    with pytest.raises(ProgrammingError):
        app_session.execute(text("CREATE TABLE qc_internal.rogue_tbl (id int)"))
    app_session.rollback()

    # 2. vutto_app cannot insert directly into qc_rule_approvals
    with pytest.raises(ProgrammingError):
        app_session.execute(
            text(
                "INSERT INTO public.qc_rule_approvals "
                "(id, rule_version_id, reviewer_id, decision, decision_reason, decided_at) "
                "VALUES (:id, :vid, :rid, 'APPROVED', 'bypass', :ts)"
            ),
            {"id": _uid(), "vid": _uid(), "rid": _uid(), "ts": datetime.now(UTC)},
        )
    app_session.rollback()

    # 3. vutto_app cannot UPDATE or DELETE audit_logs
    with pytest.raises(ProgrammingError):
        app_session.execute(text("DELETE FROM public.audit_logs"))
    app_session.rollback()

    # 4. public pseudo-role cannot execute qc_internal or source correction functions
    with migrator_engine.connect() as conn:
        qc_pub = conn.execute(
            text(
                "SELECT has_function_privilege('public', "
                "'qc_internal.qc_decide_rule_version("
                "uuid,uuid,uuid,text,text,boolean,boolean)', 'EXECUTE')"
            )
        ).scalar_one()
        assert qc_pub is False

        src_pub = conn.execute(
            text(
                "SELECT has_function_privilege('public', "
                "'public.correct_refurb_part("
                "uuid,uuid,text,timestamptz,timestamptz,boolean,text,"
                "varchar,varchar,boolean,varchar,boolean,uuid)', 'EXECUTE')"
            )
        ).scalar_one()
        assert src_pub is False

        app_trunc = conn.execute(
            text("SELECT has_table_privilege('vutto_app', 'public.audit_logs', 'TRUNCATE')")
        ).scalar_one()
        assert app_trunc is False


def test_null_safe_evidence_check_constraints_and_source_event_whitespace(
    app_session: Session,
) -> None:
    vid = _seed_vehicle(app_session)
    now = datetime.now(UTC)

    # Tab/whitespace source_event_id rejected by CHECK
    with pytest.raises(IntegrityError):
        app_session.execute(
            text(
                "INSERT INTO public.warranty_claims ("
                "id, logical_claim_id, record_version, is_current, claim_code, "
                "source_event_id, payload_hash, vehicle_id, failure_occurred_at, "
                "reported_at, failure_category, symptom_summary, status, created_at"
                ") VALUES ("
                ":id, :id, 1, true, :cc, E'\\t\\n', :ph, :vid, :t1, :t2, "
                "'BRAKE', 'x', 'OPEN', :t1)"
            ),
            {
                "id": _uid(),
                "cc": f"CLM-{_tag()}",
                "ph": _sha("x"),
                "vid": vid,
                "t1": now,
                "t2": now,
            },
        )
    app_session.rollback()

    pid = _seed_part(app_session)
    rid = _seed_refurb(app_session, vid, now - timedelta(days=10))
    rpid = _seed_refurb_part(app_session, rid, pid, now - timedelta(days=9))
    cid = _seed_claim(app_session, vid, now)
    aid = _uid()
    app_session.execute(
        text(
            "INSERT INTO public.claim_attribution_assessments ("
            "id, warranty_claim_id, overall_status, candidate_evaluation_complete, "
            "evaluated_parts_count, eligible_candidates_count, competing_candidates_count, "
            "requires_human_review, evidence_summary, causal_disclaimer, evaluated_at"
            ") VALUES ("
            ":aid, :cid, 'ATTRIBUTED_NEEDS_REVIEW', true, 1, 1, 0, true, 's', 'd', :ts)"
        ),
        {"aid": aid, "cid": cid, "ts": now},
    )

    # CATEGORY_EVIDENCE with NULL confidence and requires_human_review=false must fail CHECK
    with pytest.raises(IntegrityError):
        app_session.execute(
            text(
                "INSERT INTO public.claim_part_links ("
                "id, assessment_id, warranty_claim_id, refurb_part_id, attribution_status, "
                "confidence_level, evidence_strength, compatibility_status, "
                "is_competing_candidate, vendor_identified, requires_human_review, "
                "matching_criteria, explanation"
                ") VALUES ("
                ":id, :aid, :cid, :rpid, 'NO_MATCH', NULL, 'CATEGORY_EVIDENCE', 'MATCHED', "
                "false, false, false, '{}'::jsonb, 'x')"
            ),
            {"id": _uid(), "aid": aid, "cid": cid, "rpid": rpid},
        )
    app_session.rollback()


def test_cross_claim_composite_fks_and_deferred_temporal_set_verification(
    app_session: Session,
) -> None:
    t0 = datetime.now(UTC) - timedelta(days=10)
    t_fail = datetime.now(UTC) - timedelta(days=2)

    vid1 = _seed_vehicle(app_session)
    vid2 = _seed_vehicle(app_session)
    pid = _seed_part(app_session)
    rr1 = _seed_refurb(app_session, vid1, t0)
    rr2 = _seed_refurb(app_session, vid2, t0)
    rp_v1 = _seed_refurb_part(
        app_session, rr1, pid, t0, removed_at=None, serial_no=f"SER-{_tag()}"
    )
    rp_v2 = _seed_refurb_part(
        app_session, rr2, pid, t0, removed_at=None, serial_no=f"SER-{_tag()}"
    )

    claim1 = _seed_claim(app_session, vid1, t_fail)
    claim2 = _seed_claim(app_session, vid2, t_fail)

    se1 = _uid()
    app_session.execute(
        text(
            "INSERT INTO public.service_events "
            "(id, warranty_claim_id, event_code, event_type, occurred_at, notes, created_at) "
            "VALUES (:id, :cid, :ec, 'INSPECTION', :ts, 'ok', :ts)"
        ),
        {"id": se1, "cid": claim1, "ec": f"SE-{_tag()}", "ts": t_fail},
    )
    app_session.commit()

    # Cross-claim service_event_id on claim_evidence must fail composite FK
    with pytest.raises(IntegrityError):
        app_session.execute(
            text(
                "INSERT INTO public.claim_evidence "
                "(id, warranty_claim_id, service_event_id, evidence_type, "
                "summary, observed_at, metadata_json) "
                "VALUES (:id, :cid2, :se1, 'INSPECTION', 'cross', :ts, '{}'::jsonb)"
            ),
            {"id": _uid(), "cid2": claim2, "se1": se1, "ts": t_fail},
        )
    app_session.rollback()

    # Cross-vehicle refurb_part_id rejected by deferred trigger at COMMIT
    bad_aid = _uid()
    app_session.execute(
        text(
            "INSERT INTO public.claim_attribution_assessments ("
            "id, warranty_claim_id, overall_status, candidate_evaluation_complete, "
            "evaluated_parts_count, eligible_candidates_count, competing_candidates_count, "
            "requires_human_review, evidence_summary, causal_disclaimer, evaluated_at"
            ") VALUES ("
            ":aid, :cid, 'ATTRIBUTED_NEEDS_REVIEW', true, 1, 1, 0, true, 's', 'd', :ts)"
        ),
        {"aid": bad_aid, "cid": claim1, "ts": t_fail},
    )
    app_session.execute(
        text(
            "INSERT INTO public.claim_part_links ("
            "id, assessment_id, warranty_claim_id, refurb_part_id, attribution_status, "
            "confidence_level, evidence_strength, compatibility_status, "
            "is_competing_candidate, vendor_identified, requires_human_review, "
            "matching_criteria, explanation"
            ") VALUES ("
            ":id, :aid, :cid, :rp, 'CANDIDATE', 'MEDIUM', 'CATEGORY_EVIDENCE', 'MATCHED', "
            "false, false, true, '{}'::jsonb, 'cross-vehicle')"
        ),
        {"id": _uid(), "aid": bad_aid, "cid": claim1, "rp": rp_v2},
    )
    with pytest.raises(IntegrityError):
        app_session.commit()
    app_session.rollback()

    # Eligible part marked EXCLUDED_TEMPORAL rejected by deferred trigger at COMMIT
    bad_temp_aid = _uid()
    app_session.execute(
        text(
            "INSERT INTO public.claim_attribution_assessments ("
            "id, warranty_claim_id, overall_status, candidate_evaluation_complete, "
            "evaluated_parts_count, eligible_candidates_count, competing_candidates_count, "
            "requires_human_review, evidence_summary, causal_disclaimer, evaluated_at"
            ") VALUES (:aid, :cid, 'NO_MATCH', true, 1, 0, 0, true, 's', 'd', :ts)"
        ),
        {"aid": bad_temp_aid, "cid": claim1, "ts": t_fail},
    )
    app_session.execute(
        text(
            "INSERT INTO public.claim_part_links ("
            "id, assessment_id, warranty_claim_id, refurb_part_id, attribution_status, "
            "confidence_level, evidence_strength, compatibility_status, "
            "is_competing_candidate, vendor_identified, requires_human_review, "
            "matching_criteria, explanation"
            ") VALUES ("
            ":id, :aid, :cid, :rp, 'EXCLUDED_TEMPORAL', NULL, 'NONE', 'MATCHED', "
            "false, false, false, '{}'::jsonb, 'wrong')"
        ),
        {"id": _uid(), "aid": bad_temp_aid, "cid": claim1, "rp": rp_v1},
    )
    with pytest.raises(IntegrityError):
        app_session.commit()
    app_session.rollback()

    # Valid ATTRIBUTED_HIGH commit succeeds when all invariants hold
    good_aid = _uid()
    app_session.execute(
        text(
            "INSERT INTO public.claim_attribution_assessments ("
            "id, warranty_claim_id, overall_status, candidate_evaluation_complete, "
            "evaluated_parts_count, eligible_candidates_count, competing_candidates_count, "
            "requires_human_review, evidence_summary, causal_disclaimer, evaluated_at"
            ") VALUES ("
            ":aid, :cid, 'ATTRIBUTED_HIGH', true, 1, 1, 0, false, "
            "'serial exact', 'non-causal', :ts)"
        ),
        {"aid": good_aid, "cid": claim1, "ts": t_fail},
    )
    app_session.execute(
        text(
            "INSERT INTO public.claim_part_links ("
            "id, assessment_id, warranty_claim_id, refurb_part_id, attribution_status, "
            "confidence_level, evidence_strength, compatibility_status, "
            "is_competing_candidate, vendor_identified, requires_human_review, "
            "matching_criteria, explanation"
            ") VALUES ("
            ":id, :aid, :cid, :rp, 'CANDIDATE', 'HIGH', 'SERIAL_EXACT', 'MATCHED', "
            "false, false, false, '{}'::jsonb, 'serial match')"
        ),
        {"id": _uid(), "aid": good_aid, "cid": claim1, "rp": rp_v1},
    )
    app_session.commit()


def test_source_correction_and_qc_internal_security_definer(app_session: Session) -> None:
    analyst_id = _seed_user(app_session, "ANALYST")
    reviewer_id = _seed_user(app_session, "QC_REVIEWER")
    readonly_id = _seed_user(app_session, "READ_ONLY")

    t0 = datetime.now(UTC) - timedelta(days=10)
    t_rem = datetime.now(UTC) - timedelta(days=5)
    t_fail = datetime.now(UTC) - timedelta(days=2)

    vid = _seed_vehicle(app_session)
    pid = _seed_part(app_session)
    rr = _seed_refurb(app_session, vid, t0)
    rp_v1 = _seed_refurb_part(app_session, rr, pid, t0, removed_at=None)
    cid = _seed_claim(app_session, vid, t_fail)

    a1 = _uid()
    app_session.execute(
        text(
            "INSERT INTO public.claim_attribution_assessments ("
            "id, warranty_claim_id, overall_status, candidate_evaluation_complete, "
            "evaluated_parts_count, eligible_candidates_count, competing_candidates_count, "
            "requires_human_review, evidence_summary, causal_disclaimer, evaluated_at"
            ") VALUES ("
            ":aid, :cid, 'ATTRIBUTED_HIGH', true, 1, 1, 0, false, 'serial', 'non-causal', :ts)"
        ),
        {"aid": a1, "cid": cid, "ts": t_fail},
    )
    app_session.execute(
        text(
            "INSERT INTO public.claim_part_links ("
            "id, assessment_id, warranty_claim_id, refurb_part_id, attribution_status, "
            "confidence_level, evidence_strength, compatibility_status, "
            "is_competing_candidate, vendor_identified, requires_human_review, "
            "matching_criteria, explanation"
            ") VALUES ("
            ":id, :aid, :cid, :rp, 'CANDIDATE', 'HIGH', 'PART_SKU_EXACT', 'MATCHED', "
            "false, false, false, '{}'::jsonb, 'v1')"
        ),
        {"id": _uid(), "aid": a1, "cid": cid, "rp": rp_v1},
    )
    app_session.commit()

    # Direct UPDATE by vutto_app blocked
    with pytest.raises(ProgrammingError):
        app_session.execute(
            text("UPDATE public.refurb_parts SET removed_at = :rem WHERE id = :id"),
            {"rem": t_rem, "id": rp_v1},
        )
    app_session.rollback()

    # READ_ONLY actor rejected inside SECURITY DEFINER function
    with pytest.raises(ProgrammingError):
        app_session.execute(
            text(
                "SELECT public.correct_refurb_part("
                ":rp, :actor, 'Late removal', NULL, :rem, true, 'Faulty sensor')"
            ),
            {"rp": rp_v1, "actor": readonly_id, "rem": t_rem},
        )
    app_session.rollback()

    # Authorized ANALYST executes controlled correction -> v2 created, v1 preserved
    rp_v2 = app_session.execute(
        text(
            "SELECT public.correct_refurb_part("
            ":rp, :actor, 'Workshop confirmed removal', NULL, :rem, true, 'Faulty sensor')"
        ),
        {"rp": rp_v1, "actor": analyst_id, "rem": t_rem},
    ).scalar_one()
    app_session.commit()

    v1_row = app_session.execute(
        text(
            "SELECT is_current, superseded_by_id, removed_at "
            "FROM public.refurb_parts WHERE id = :id"
        ),
        {"id": rp_v1},
    ).fetchone()
    assert v1_row is not None
    assert v1_row[0] is False
    assert v1_row[1] == rp_v2
    assert v1_row[2] is None

    # New assessment A2 evaluates v2 as EXCLUDED_TEMPORAL while A1 keeps v1
    a2 = _uid()
    app_session.execute(
        text(
            "INSERT INTO public.claim_attribution_assessments ("
            "id, warranty_claim_id, overall_status, candidate_evaluation_complete, "
            "evaluated_parts_count, eligible_candidates_count, competing_candidates_count, "
            "requires_human_review, evidence_summary, causal_disclaimer, evaluated_at"
            ") VALUES ("
            ":aid, :cid, 'INSUFFICIENT_EVIDENCE', true, 1, 0, 0, true, "
            "'excluded', 'non-causal', :ts)"
        ),
        {"aid": a2, "cid": cid, "ts": datetime.now(UTC)},
    )
    app_session.execute(
        text(
            "INSERT INTO public.claim_part_links ("
            "id, assessment_id, warranty_claim_id, refurb_part_id, attribution_status, "
            "confidence_level, evidence_strength, compatibility_status, "
            "is_competing_candidate, vendor_identified, requires_human_review, "
            "matching_criteria, explanation"
            ") VALUES ("
            ":id, :aid, :cid, :rp, 'EXCLUDED_TEMPORAL', NULL, 'NONE', 'MATCHED', "
            "false, false, false, '{}'::jsonb, 'removed before failure')"
        ),
        {"id": _uid(), "aid": a2, "cid": cid, "rp": rp_v2},
    )
    app_session.commit()

    # QC lifecycle in qc_internal
    rule_id = _uid()
    ver_id = _uid()
    app_session.execute(
        text(
            "INSERT INTO public.qc_prevention_rules ("
            "id, rule_code, title, target_part_category, target_failure_category, "
            "current_active_version_id, created_by, created_at"
            ") VALUES (:id, :rc, 'Torque check', 'BRAKE', 'BRAKE', NULL, :uid, :ts)"
        ),
        {"id": rule_id, "rc": f"QC-{_tag()}", "uid": analyst_id, "ts": datetime.now(UTC)},
    )
    app_session.execute(
        text(
            "INSERT INTO public.qc_rule_versions ("
            "id, rule_id, version_number, status, check_instruction, "
            "evidence_snapshot, created_by, created_at"
            ") VALUES (:vid, :rid, 1, 'PENDING_REVIEW', 'Verify torque', '{}'::jsonb, :uid, :ts)"
        ),
        {"vid": ver_id, "rid": rule_id, "uid": analyst_id, "ts": datetime.now(UTC)},
    )
    app_session.commit()

    # ANALYST cannot approve QC version
    with pytest.raises(ProgrammingError):
        app_session.execute(
            text(
                "SELECT qc_internal.qc_decide_rule_version("
                ":rid, :vid, :uid, 'APPROVED', 'no', true, false)"
            ),
            {"rid": rule_id, "vid": ver_id, "uid": analyst_id},
        )
    app_session.rollback()

    # QC_REVIEWER approves & activates v1
    app_session.execute(
        text(
            "SELECT qc_internal.qc_decide_rule_version("
            ":rid, :vid, :uid, 'APPROVED', 'Verified', true, false)"
        ),
        {"rid": rule_id, "vid": ver_id, "uid": reviewer_id},
    )
    app_session.commit()

    # Active version cannot be retired while referenced
    with pytest.raises(IntegrityError):
        app_session.execute(
            text("SELECT qc_internal.qc_retire_version(:rid, :vid, :uid, 'Premature')"),
            {"rid": rule_id, "vid": ver_id, "uid": reviewer_id},
        )
    app_session.rollback()

    # Deactivate + retire succeeds cleanly
    app_session.execute(
        text(
            "SELECT qc_internal.qc_deactivate_active_version("
            ":rid, :uid, 'Superseded externally', true)"
        ),
        {"rid": rule_id, "uid": reviewer_id},
    )
    app_session.commit()

    ver_status = app_session.execute(
        text("SELECT status FROM public.qc_rule_versions WHERE id = :vid"),
        {"vid": ver_id},
    ).scalar_one()
    assert ver_status == "RETIRED"
