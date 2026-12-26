"""Comprehensive PostgreSQL 16 DBRE regression tests for all 4 critical invariants."""

import hashlib
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import IntegrityError, ProgrammingError
from sqlalchemy.orm import Session, sessionmaker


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
            "u": f"u_{t}",
            "e": f"u_{t}@example.test",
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
            "superseded_by_id, superseded_at, correction_reason, "
            "refurb_code, vehicle_id, started_at, completed_at, facility_code, status, created_at"
            ") VALUES ("
            ":id, :id, 1, true, NULL, NULL, NULL, :code, :vid, :st, NULL, 'FAC-1', 'COMPLETED', :ts"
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
            "superseded_by_id, superseded_at, correction_reason, "
            "refurb_record_id, part_id, vendor_id, part_category, serial_no, batch_no, "
            "installed_at, removed_at, removal_reason, created_at"
            ") VALUES ("
            ":id, :id, 1, true, NULL, NULL, NULL, :rr, :pid, NULL, :cat, "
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
    source_event_id: str | None = None,
    category: str = "BRAKE",
) -> tuple[uuid.UUID, str]:
    cid = _uid()
    t = _tag()
    evt = source_event_id or f"evt-{t}"
    session.execute(
        text(
            "INSERT INTO public.warranty_claims ("
            "id, logical_claim_id, record_version, is_current, "
            "superseded_by_id, superseded_at, correction_reason, "
            "claim_code, source_event_id, payload_hash, vehicle_id, refurb_record_id, "
            "failure_occurred_at, reported_at, failure_category, "
            "symptom_summary, status, created_at"
            ") VALUES ("
            ":id, :id, 1, true, NULL, NULL, NULL, :cc, :evt, :ph, :vid, NULL, "
            ":fat, :rep, :cat, 'Noise', 'OPEN', :ts"
            ")"
        ),
        {
            "id": cid,
            "cc": f"CLM-{t}",
            "evt": evt,
            "ph": _sha(evt),
            "vid": vehicle_id,
            "fat": failure_at,
            "rep": failure_at + timedelta(hours=1),
            "cat": category,
            "ts": datetime.now(UTC),
        },
    )
    session.commit()
    return cid, evt


# ---------------------------------------------------------------------------
# 1. Version-chain integrity tests (all 3 tables + migrator guard + races)
# ---------------------------------------------------------------------------


def test_version_chain_valid_corrections_and_dml_protection(
    app_session: Session, migrator_engine: Engine
) -> None:
    analyst = _seed_user(app_session, "ANALYST")
    t0 = datetime.now(UTC) - timedelta(days=10)
    t_fail = datetime.now(UTC) - timedelta(days=2)

    vid1 = _seed_vehicle(app_session)
    vid2 = _seed_vehicle(app_session)
    pid = _seed_part(app_session)
    rr1 = _seed_refurb(app_session, vid1, t0)
    rp1 = _seed_refurb_part(app_session, rr1, pid, t0, serial_no=f"SER-{_tag()}")
    c1, evt1 = _seed_claim(app_session, vid1, t_fail)

    # Valid v1 -> v2 on refurb_records cascades active refurb_parts onto rr2
    rr2 = app_session.execute(
        text(
            "SELECT public.correct_refurb_record("
            ":rr, :actor, 'Corrected vehicle assignment', :vid2, NULL, NULL, false, NULL, NULL)"
        ),
        {"rr": rr1, "actor": analyst, "vid2": vid2},
    ).scalar_one()
    app_session.commit()

    rr1_state = app_session.execute(
        text(
            "SELECT is_current, superseded_by_id, superseded_at, vehicle_id "
            "FROM public.refurb_records WHERE id = :id"
        ),
        {"id": rr1},
    ).fetchone()
    assert rr1_state is not None
    assert rr1_state[0] is False
    assert rr1_state[1] == rr2
    assert rr1_state[2] is not None
    assert rr1_state[3] == vid1

    rp_new = app_session.execute(
        text(
            "SELECT id, record_version, refurb_record_id "
            "FROM public.refurb_parts WHERE logical_part_install_id = :lid AND is_current = true"
        ),
        {"lid": rp1},
    ).fetchone()
    assert rp_new is not None
    assert rp_new[1] == 2
    assert rp_new[2] == rr2

    # Valid v1 -> v2 on warranty_claims
    c2 = app_session.execute(
        text(
            "SELECT public.correct_warranty_claim("
            ":cid, :actor, 'Corrected failure time', NULL, NULL, :fat, NULL, NULL, NULL)"
        ),
        {"cid": c1, "actor": analyst, "fat": t_fail - timedelta(hours=3)},
    ).scalar_one()
    app_session.commit()

    c2_row = app_session.execute(
        text(
            "SELECT logical_claim_id, record_version, source_event_id "
            "FROM public.warranty_claims WHERE id = :id"
        ),
        {"id": c2},
    ).fetchone()
    assert c2_row is not None
    assert c2_row[0] == c1
    assert c2_row[1] == 2
    assert c2_row[2] == evt1

    # Direct vutto_app UPDATE / DELETE / v2 INSERT rejected
    for bad_sql, params in (
        ("UPDATE public.refurb_records SET facility_code = 'X' WHERE id = :id", {"id": rr2}),
        ("DELETE FROM public.refurb_parts WHERE id = :id", {"id": rp_new[0]}),
        ("UPDATE public.warranty_claims SET failure_category = 'X' WHERE id = :id", {"id": c2}),
    ):
        with pytest.raises(ProgrammingError):
            app_session.execute(text(bad_sql), params)
        app_session.rollback()

    with pytest.raises(ProgrammingError):
        app_session.execute(
            text(
                "INSERT INTO public.refurb_records ("
                "id, logical_refurb_id, record_version, is_current, "
                "refurb_code, vehicle_id, started_at, facility_code, status, created_at"
                ") VALUES (:id, :lid, 2, true, :code, :vid, :ts, 'F', 'OPEN', :ts)"
            ),
            {"id": _uid(), "lid": rr1, "code": f"R-{_tag()}", "vid": vid2, "ts": t0},
        )
    app_session.rollback()

    # Even vutto_migrator cannot skip versions, alter logical ID, duplicate successor, or cycle
    with migrator_engine.connect() as mconn:
        # Skipped version 2 -> 4 on refurb_parts
        with pytest.raises(IntegrityError):
            mconn.execute(
                text(
                    "INSERT INTO public.refurb_parts ("
                    "id, logical_part_install_id, record_version, is_current, correction_reason, "
                    "refurb_record_id, part_id, part_category, installed_at, created_at"
                    ") VALUES (:id, :lid, 4, true, 'skip', :rr, :pid, 'BRAKE', :ts, :ts)"
                ),
                {"id": _uid(), "lid": rp1, "rr": rr2, "pid": pid, "ts": datetime.now(UTC)},
            )
        mconn.rollback()

        # Wrong logical identity on v3
        with pytest.raises(IntegrityError):
            mconn.execute(
                text(
                    "INSERT INTO public.warranty_claims ("
                    "id, logical_claim_id, record_version, is_current, correction_reason, "
                    "claim_code, source_event_id, payload_hash, vehicle_id, "
                    "failure_occurred_at, reported_at, failure_category, "
                    "symptom_summary, status, created_at"
                    ") VALUES (:id, :wrong_lid, 3, true, 'bad', :cc, :evt, :ph, :vid, "
                    ":ts, :ts, 'BRAKE', 'x', 'OPEN', :ts)"
                ),
                {
                    "id": _uid(),
                    "wrong_lid": _uid(),
                    "cc": f"C-{_tag()}",
                    "evt": f"evt-{_tag()}",
                    "ph": _sha("z"),
                    "vid": vid1,
                    "ts": datetime.now(UTC),
                },
            )
        mconn.rollback()

        # Cycle attempt: point current c2.superseded_by_id back to c1 (caught at COMMIT)
        mconn.execute(
            text(
                "UPDATE public.warranty_claims "
                "SET is_current = false, superseded_by_id = :c1, superseded_at = :ts "
                "WHERE id = :c2"
            ),
            {"c1": c1, "c2": c2, "ts": datetime.now(UTC)},
        )
        with pytest.raises(IntegrityError):
            mconn.commit()
        mconn.rollback()

        # Business-field mutation on c2 alongside supersession rejected by DML trigger
        with pytest.raises(ProgrammingError):
            mconn.execute(
                text(
                    "UPDATE public.warranty_claims "
                    "SET is_current = false, superseded_by_id = :nxt, superseded_at = :ts, "
                    "failure_category = 'TAMPERED' WHERE id = :c2"
                ),
                {"nxt": _uid(), "c2": c2, "ts": datetime.now(UTC)},
            )
        mconn.rollback()


def test_concurrent_correction_race_no_branching(app_engine: Engine, app_session: Session) -> None:
    analyst = _seed_user(app_session, "ANALYST")
    t0 = datetime.now(UTC) - timedelta(days=5)
    vid = _seed_vehicle(app_session)
    pid = _seed_part(app_session)
    rr = _seed_refurb(app_session, vid, t0)
    rp1 = _seed_refurb_part(app_session, rr, pid, t0)

    barrier = threading.Barrier(2)
    factory = sessionmaker(bind=app_engine, autoflush=False, autocommit=False)

    def _worker(idx: int) -> str:
        s = factory()
        try:
            barrier.wait(timeout=5)
            s.execute(
                text(
                    "SELECT public.correct_refurb_part("
                    ":rp, :actor, :reason, NULL, :rem, true)"
                ),
                {
                    "rp": rp1,
                    "actor": analyst,
                    "reason": f"Concurrent {idx}",
                    "rem": t0 + timedelta(days=idx + 1),
                },
            )
            s.commit()
            return "COMMITTED"
        except ProgrammingError:
            s.rollback()
            return "REJECTED_SUPERSEDED"
        finally:
            s.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = sorted([f.result() for f in (pool.submit(_worker, 1), pool.submit(_worker, 2))])

    assert outcomes == ["COMMITTED", "REJECTED_SUPERSEDED"]
    cnt = app_session.execute(
        text(
            "SELECT COUNT(*) FROM public.refurb_parts "
            "WHERE logical_part_install_id = :lid AND is_current = true"
        ),
        {"lid": rp1},
    ).scalar_one()
    assert cnt == 1


# ---------------------------------------------------------------------------
# 2. Historical source-event idempotency tests
# ---------------------------------------------------------------------------


def test_historical_source_event_idempotency_and_concurrency(
    app_engine: Engine, app_session: Session, migrator_engine: Engine
) -> None:
    analyst = _seed_user(app_session, "ANALYST")
    t_fail = datetime.now(UTC) - timedelta(days=1)
    vid = _seed_vehicle(app_session)
    evt = f"evt-hist-{_tag()}"
    c1, _ = _seed_claim(app_session, vid, t_fail, source_event_id=evt)

    # Correct claim -> c1 is_current=false, c2 is_current=true retaining evt
    c2 = app_session.execute(
        text(
            "SELECT public.correct_warranty_claim("
            ":cid, :actor, 'Retain source_event_id', NULL, NULL, :fat, NULL, NULL, NULL)"
        ),
        {"cid": c1, "actor": analyst, "fat": t_fail - timedelta(hours=1)},
    ).scalar_one()
    app_session.commit()

    # Another logical claim cannot reuse evt
    with pytest.raises(IntegrityError):
        _seed_claim(app_session, vid, t_fail, source_event_id=evt)
    app_session.rollback()

    # Attempting to alter source_event_id across versions blocked even for vutto_migrator
    with migrator_engine.connect() as mconn:
        c3_id = _uid()
        mconn.execute(
            text(
                "UPDATE public.warranty_claims "
                "SET is_current = false, superseded_by_id = :c3, superseded_at = :ts "
                "WHERE id = :c2"
            ),
            {"c3": c3_id, "c2": c2, "ts": datetime.now(UTC) + timedelta(seconds=1)},
        )
        with pytest.raises(ProgrammingError):
            mconn.execute(
                text(
                    "INSERT INTO public.warranty_claims ("
                    "id, logical_claim_id, record_version, is_current, correction_reason, "
                    "claim_code, source_event_id, payload_hash, vehicle_id, "
                    "failure_occurred_at, reported_at, failure_category, "
                    "symptom_summary, status, created_at"
                    ") VALUES (:c3, :lid, 3, true, 'alter evt', :cc, :other_evt, :ph, :vid, "
                    ":fat, :rep, 'BRAKE', 'x', 'OPEN', :ts)"
                ),
                {
                    "c3": c3_id,
                    "lid": c1,
                    "cc": f"CLM-{_tag()}",
                    "other_evt": f"evt-altered-{_tag()}",
                    "ph": _sha(evt),
                    "vid": vid,
                    "fat": t_fail,
                    "rep": t_fail + timedelta(hours=1),
                    "ts": datetime.now(UTC) + timedelta(seconds=1),
                },
            )
        mconn.rollback()

    # Concurrent duplicate source_event_id insertion: exactly 1 succeeds, 1 hits 23505
    race_evt = f"evt-race-{_tag()}"
    barrier = threading.Barrier(2)
    factory = sessionmaker(bind=app_engine, autoflush=False, autocommit=False)

    def _insert_claim(idx: int) -> str:
        s = factory()
        try:
            barrier.wait(timeout=5)
            cid = _uid()
            s.execute(
                text(
                    "INSERT INTO public.warranty_claims ("
                    "id, logical_claim_id, record_version, is_current, "
                    "claim_code, source_event_id, payload_hash, vehicle_id, "
                    "failure_occurred_at, reported_at, failure_category, "
                    "symptom_summary, status, created_at"
                    ") VALUES ("
                    ":id, :id, 1, true, :cc, :evt, :ph, :vid, :fat, :rep, 'BRAKE', 'x', 'OPEN', :ts"
                    ")"
                ),
                {
                    "id": cid,
                    "cc": f"CLM-R{idx}-{_tag()}",
                    "evt": race_evt,
                    "ph": _sha(f"{race_evt}-{idx}"),
                    "vid": vid,
                    "fat": t_fail,
                    "rep": t_fail + timedelta(hours=1),
                    "ts": datetime.now(UTC),
                },
            )
            s.commit()
            return "INSERTED"
        except IntegrityError as exc:
            s.rollback()
            diag = getattr(exc.orig, "diag", None)
            assert getattr(exc.orig, "sqlstate", None) == "23505"
            assert getattr(diag, "constraint_name", None) == (
                "ix_warranty_claims_current_source_event_unique"
            )
            return "UNIQUE_VIOLATION"
        finally:
            s.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = sorted(
            [f.result() for f in (pool.submit(_insert_claim, 1), pool.submit(_insert_claim, 2))]
        )
    assert results == ["INSERTED", "UNIQUE_VIOLATION"]


# ---------------------------------------------------------------------------
# 3. Vehicle-level locking & independent-connection concurrency tests
# ---------------------------------------------------------------------------


def test_vehicle_level_locks_block_concurrent_inserts_and_corrections(
    app_engine: Engine, app_session: Session
) -> None:
    analyst = _seed_user(app_session, "ANALYST")
    t0 = datetime.now(UTC) - timedelta(days=5)
    vid = _seed_vehicle(app_session)
    pid = _seed_part(app_session)
    rr = _seed_refurb(app_session, vid, t0)
    rp1 = _seed_refurb_part(app_session, rr, pid, t0)

    factory = sessionmaker(bind=app_engine, autoflush=False, autocommit=False)

    # A: Assessment holds vehicle FOR SHARE -> blocks refurb_parts INSERT, refurb_records INSERT,
    # and correct_refurb_part until assessment commits
    for label, op_sql, op_params in (
        (
            "refurb_records_insert",
            "INSERT INTO public.refurb_records ("
            "id, logical_refurb_id, record_version, is_current, "
            "refurb_code, vehicle_id, started_at, facility_code, status, created_at"
            ") VALUES (:id, :id, 1, true, :code, :vid, :ts, 'FAC-2', 'IN_PROGRESS', :ts)",
            {"id": _uid(), "code": f"REF-{_tag()}", "vid": vid, "ts": t0},
        ),
        (
            "refurb_parts_insert",
            "INSERT INTO public.refurb_parts ("
            "id, logical_part_install_id, record_version, is_current, "
            "refurb_record_id, part_id, part_category, installed_at, created_at"
            ") VALUES (:id, :id, 1, true, :rr, :pid, 'BRAKE', :ts, :ts)",
            {"id": _uid(), "rr": rr, "pid": pid, "ts": t0},
        ),
        (
            "correct_refurb_part",
            "SELECT public.correct_refurb_part(:rp, :actor, 'Concurrent fix', NULL, :rem, true)",
            {"rp": rp1, "actor": analyst, "rem": t0 + timedelta(days=1)},
        ),
    ):
        s_assess = factory()
        s_mutator = factory()
        mutator_started = threading.Event()
        mutator_finished = threading.Event()

        try:
            s_assess.execute(
                text("SELECT public.fn_lock_vehicle_for_assessment(:vid)"), {"vid": vid}
            )

            def _run_mutator(
                sess: Session = s_mutator,
                sql: str = op_sql,
                params: dict[str, object] = op_params,
                started: threading.Event = mutator_started,
                finished: threading.Event = mutator_finished,
            ) -> None:
                try:
                    started.set()
                    sess.execute(text(sql), params)
                    sess.commit()
                finally:
                    finished.set()
                    sess.close()

            t = threading.Thread(target=_run_mutator)
            t.start()
            assert mutator_started.wait(timeout=2)
            # Confirm mutator is genuinely blocked by PostgreSQL FOR SHARE lock while s_assess open
            time.sleep(0.35)
            assert not mutator_finished.is_set(), f"{label} was NOT blocked by assessment lock!"

            s_assess.commit()
            assert mutator_finished.wait(timeout=5), f"{label} did not finish after commit"
            t.join(timeout=2)
        finally:
            s_assess.close()

        # Refresh rp1 handle if correct_refurb_part superseded it
        if label == "correct_refurb_part":
            rp1 = app_session.execute(
                text(
                    "SELECT id FROM public.refurb_parts "
                    "WHERE logical_part_install_id = :lid AND is_current = true"
                ),
                {"lid": rp1},
            ).scalar_one()


# ---------------------------------------------------------------------------
# 4. Historical replay, zero-candidate replay, and temporal boundary tests
# ---------------------------------------------------------------------------


def test_historical_assessment_replay_zero_candidate_and_temporal_boundaries(
    app_session: Session,
) -> None:
    analyst = _seed_user(app_session, "ANALYST")
    t0 = datetime.now(UTC) - timedelta(days=10)
    t_rem = datetime.now(UTC) - timedelta(days=5)
    t_fail = datetime.now(UTC) - timedelta(days=2)

    # 1. Create A1 with P1 (removed_at IS NULL -> eligible)
    vid1 = _seed_vehicle(app_session)
    pid = _seed_part(app_session)
    rr1 = _seed_refurb(app_session, vid1, t0)
    p1 = _seed_refurb_part(app_session, rr1, pid, t0, removed_at=None, serial_no=f"SER-{_tag()}")
    c1, _ = _seed_claim(app_session, vid1, t_fail)

    a1 = _uid()
    app_session.execute(
        text("SELECT public.fn_lock_vehicle_for_assessment(:vid)"), {"vid": vid1}
    )
    app_session.execute(
        text(
            "INSERT INTO public.claim_attribution_assessments ("
            "id, warranty_claim_id, overall_status, candidate_evaluation_complete, "
            "evaluated_parts_count, eligible_candidates_count, competing_candidates_count, "
            "requires_human_review, evidence_summary, causal_disclaimer, evaluated_at"
            ") VALUES ("
            ":aid, :cid, 'ATTRIBUTED_HIGH', true, 1, 1, 0, false, 'serial', 'non-causal', :ts)"
        ),
        {"aid": a1, "cid": c1, "ts": t_fail},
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
            "false, false, false, '{}'::jsonb, 'p1')"
        ),
        {"id": _uid(), "aid": a1, "cid": c1, "rp": p1},
    )
    app_session.commit()

    # 2. Correct P1 -> P2 (removed_at < failure_occurred_at)
    p2 = app_session.execute(
        text("SELECT public.correct_refurb_part(:rp, :actor, 'Removed earlier', NULL, :rem, true)"),
        {"rp": p1, "actor": analyst, "rem": t_rem},
    ).scalar_one()
    app_session.commit()

    # 3. Replay A1 -> still references P1 only and passes verification
    a1_parts = [
        r[0]
        for r in app_session.execute(
            text("SELECT refurb_part_id FROM public.fn_get_assessment_source_parts(:aid)"),
            {"aid": a1},
        ).fetchall()
    ]
    assert a1_parts == [p1]
    app_session.execute(text("SELECT public.fn_verify_assessment_by_id(:aid)"), {"aid": a1})

    # 4. Create A2 -> uses P2 (EXCLUDED_TEMPORAL)
    a2 = _uid()
    app_session.execute(
        text("SELECT public.fn_lock_vehicle_for_assessment(:vid)"), {"vid": vid1}
    )
    app_session.execute(
        text(
            "INSERT INTO public.claim_attribution_assessments ("
            "id, warranty_claim_id, overall_status, candidate_evaluation_complete, "
            "evaluated_parts_count, eligible_candidates_count, competing_candidates_count, "
            "requires_human_review, evidence_summary, causal_disclaimer, evaluated_at"
            ") VALUES ("
            ":aid, :cid, 'INSUFFICIENT_EVIDENCE', true, 1, 0, 0, true, "
            "'p2 excl', 'non-causal', :ts)"
        ),
        {"aid": a2, "cid": c1, "ts": datetime.now(UTC)},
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
            "false, false, false, '{}'::jsonb, 'p2')"
        ),
        {"id": _uid(), "aid": a2, "cid": c1, "rp": p2},
    )
    app_session.commit()

    # 5 & 6. Insert a brand-new candidate P_new after A1, then replay A1
    _seed_refurb_part(app_session, rr1, pid, t0, serial_no=f"SER-{_tag()}")
    a1_parts_after_insert = [
        r[0]
        for r in app_session.execute(
            text("SELECT refurb_part_id FROM public.fn_get_assessment_source_parts(:aid)"),
            {"aid": a1},
        ).fetchall()
    ]
    assert a1_parts_after_insert == [p1]
    app_session.execute(text("SELECT public.fn_verify_assessment_by_id(:aid)"), {"aid": a1})

    # 7, 8, 9. Zero-candidate assessment A0 -> insert candidate afterward -> replay A0 remains valid
    vid_zero = _seed_vehicle(app_session)
    c_zero, _ = _seed_claim(app_session, vid_zero, t_fail)
    a0 = _uid()
    app_session.execute(
        text("SELECT public.fn_lock_vehicle_for_assessment(:vid)"), {"vid": vid_zero}
    )
    app_session.execute(
        text(
            "INSERT INTO public.claim_attribution_assessments ("
            "id, warranty_claim_id, overall_status, candidate_evaluation_complete, "
            "evaluated_parts_count, eligible_candidates_count, competing_candidates_count, "
            "requires_human_review, evidence_summary, causal_disclaimer, evaluated_at"
            ") VALUES ("
            ":aid, :cid, 'INSUFFICIENT_EVIDENCE', true, 0, 0, 0, true, 'none', 'non-causal', :ts)"
        ),
        {"aid": a0, "cid": c_zero, "ts": t_fail},
    )
    app_session.commit()

    rr_zero = _seed_refurb(app_session, vid_zero, t0)
    _seed_refurb_part(app_session, rr_zero, pid, t0)

    a0_parts = app_session.execute(
        text("SELECT refurb_part_id FROM public.fn_get_assessment_source_parts(:aid)"),
        {"aid": a0},
    ).fetchall()
    assert a0_parts == []
    app_session.execute(text("SELECT public.fn_verify_assessment_by_id(:aid)"), {"aid": a0})

    # 10 & 11. Exact inclusive boundaries: installed_at == failure_at & removed_at == failure_at
    vid_b = _seed_vehicle(app_session)
    rr_b = _seed_refurb(app_session, vid_b, t_fail)
    p_low = _seed_refurb_part(
        app_session, rr_b, pid, installed_at=t_fail, removed_at=None, serial_no=f"SER-{_tag()}"
    )
    p_hi = _seed_refurb_part(
        app_session,
        rr_b,
        pid,
        installed_at=t0,
        removed_at=t_fail,
        serial_no=f"SER-{_tag()}",
    )
    c_b, _ = _seed_claim(app_session, vid_b, t_fail)
    a_b = _uid()
    app_session.execute(
        text("SELECT public.fn_lock_vehicle_for_assessment(:vid)"), {"vid": vid_b}
    )
    app_session.execute(
        text(
            "INSERT INTO public.claim_attribution_assessments ("
            "id, warranty_claim_id, overall_status, candidate_evaluation_complete, "
            "evaluated_parts_count, eligible_candidates_count, competing_candidates_count, "
            "requires_human_review, evidence_summary, causal_disclaimer, evaluated_at"
            ") VALUES ("
            ":aid, :cid, 'AMBIGUOUS', true, 2, 2, 2, true, 'boundary', 'non-causal', :ts)"
        ),
        {"aid": a_b, "cid": c_b, "ts": t_fail},
    )
    for rp_item in (p_low, p_hi):
        app_session.execute(
            text(
                "INSERT INTO public.claim_part_links ("
                "id, assessment_id, warranty_claim_id, refurb_part_id, attribution_status, "
                "confidence_level, evidence_strength, compatibility_status, "
                "is_competing_candidate, vendor_identified, requires_human_review, "
                "matching_criteria, explanation"
                ") VALUES ("
                ":id, :aid, :cid, :rp, 'AMBIGUOUS', 'LOW', 'CATEGORY_EVIDENCE', 'MATCHED', "
                "true, false, true, '{}'::jsonb, 'inclusive boundary')"
            ),
            {"id": _uid(), "aid": a_b, "cid": c_b, "rp": rp_item},
        )
    app_session.commit()

    # 12. NULL temporal timestamp rejection
    with pytest.raises(IntegrityError):
        app_session.execute(
            text(
                "INSERT INTO public.refurb_parts ("
                "id, logical_part_install_id, record_version, is_current, "
                "refurb_record_id, part_id, part_category, installed_at, created_at"
                ") VALUES (:id, :id, 1, true, :rr, :pid, 'BRAKE', NULL, :ts)"
            ),
            {"id": _uid(), "rr": rr_b, "pid": pid, "ts": t_fail},
        )
    app_session.rollback()


def test_migrator_v1_refurb_record_backdated_timestamp_overridden(
    app_session: Session,
    migrator_engine: Engine,
) -> None:
    """Fix A (Test A): migrator v1 refurb_records INSERT overrides backdated timestamps."""
    vid = _seed_vehicle(app_session)
    pid = _seed_part(app_session, "BRAKE")
    t0 = datetime.now(UTC) - timedelta(days=5)
    t_fail = t0 + timedelta(days=2)

    rr1 = _seed_refurb(app_session, vid, t0)
    rp1 = _seed_refurb_part(app_session, rr1, pid, t0)
    cid, _ = _seed_claim(app_session, vid, t_fail)
    app_session.commit()

    app_session.execute(
        text("SELECT public.fn_lock_vehicle_for_assessment(:vid)"),
        {"vid": vid},
    )
    a1 = _uid()
    app_session.execute(
        text(
            "INSERT INTO public.claim_attribution_assessments ("
            "id, warranty_claim_id, overall_status, candidate_evaluation_complete, "
            "evaluated_parts_count, eligible_candidates_count, competing_candidates_count, "
            "requires_human_review, evidence_summary, causal_disclaimer, evaluated_at"
            ") VALUES ("
            ":aid, :cid, 'AMBIGUOUS', true, 1, 1, 1, true, 'a1', 'non-causal', :ts)"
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
            ":id, :aid, :cid, :rp, 'CANDIDATE', 'MEDIUM', 'CATEGORY_EVIDENCE', 'MATCHED', "
            "true, false, true, '{}'::jsonb, 'rp1'"
            ")"
        ),
        {"id": _uid(), "aid": a1, "cid": cid, "rp": rp1},
    )
    app_session.commit()
    cutoff = app_session.execute(
        text("SELECT source_cutoff_at FROM public.claim_attribution_assessments WHERE id = :aid"),
        {"aid": a1},
    ).scalar_one()

    with migrator_engine.begin() as mconn:
        for supplied_ts in (cutoff - timedelta(days=1), cutoff):
            rr_late = _uid()
            mconn.execute(
                text(
                    "INSERT INTO public.refurb_records ("
                    "id, logical_refurb_id, record_version, is_current, "
                    "refurb_code, vehicle_id, started_at, facility_code, status, created_at"
                    ") VALUES (:id, :id, 1, true, :code, :vid, :started, 'FAC-1', 'COMPLETED', :ts)"
                ),
                {
                    "id": rr_late,
                    "code": f"RF-MIG-{_tag()}",
                    "vid": vid,
                    "started": t0,
                    "ts": supplied_ts,
                },
            )
            assigned_ts = mconn.execute(
                text("SELECT created_at FROM public.refurb_records WHERE id = :id"),
                {"id": rr_late},
            ).scalar_one()
            assert assigned_ts != supplied_ts
            assert assigned_ts > cutoff

            # Even a part added on the new refurb_record gets created_at > cutoff
            rp_late = _uid()
            mconn.execute(
                text(
                    "INSERT INTO public.refurb_parts ("
                    "id, logical_part_install_id, record_version, is_current, "
                    "refurb_record_id, part_id, part_category, installed_at, created_at"
                    ") VALUES (:id, :id, 1, true, :rr, :pid, 'BRAKE', :inst, :ts)"
                ),
                {
                    "id": rp_late,
                    "rr": rr_late,
                    "pid": pid,
                    "inst": t0,
                    "ts": supplied_ts,
                },
            )
            rp_assigned = mconn.execute(
                text("SELECT created_at FROM public.refurb_parts WHERE id = :id"),
                {"id": rp_late},
            ).scalar_one()
            assert rp_assigned > cutoff

    replay_ids = {
        row[0]
        for row in app_session.execute(
            text("SELECT refurb_part_id FROM public.fn_get_assessment_source_parts(:aid)"),
            {"aid": a1},
        ).fetchall()
    }
    assert replay_ids == {rp1}
    app_session.execute(text("SELECT public.fn_verify_assessment_by_id(:aid)"), {"aid": a1})


def test_migrator_v1_refurb_part_backdated_timestamp_overridden(
    app_session: Session,
    migrator_engine: Engine,
) -> None:
    """Fix A (Test B): migrator v1 refurb_parts INSERT overrides backdated timestamps."""
    vid = _seed_vehicle(app_session)
    pid = _seed_part(app_session, "BRAKE")
    t0 = datetime.now(UTC) - timedelta(days=5)
    t_fail = t0 + timedelta(days=2)

    rr1 = _seed_refurb(app_session, vid, t0)
    rp1 = _seed_refurb_part(app_session, rr1, pid, t0)
    cid, _ = _seed_claim(app_session, vid, t_fail)
    app_session.commit()

    app_session.execute(
        text("SELECT public.fn_lock_vehicle_for_assessment(:vid)"),
        {"vid": vid},
    )
    a1 = _uid()
    app_session.execute(
        text(
            "INSERT INTO public.claim_attribution_assessments ("
            "id, warranty_claim_id, overall_status, candidate_evaluation_complete, "
            "evaluated_parts_count, eligible_candidates_count, competing_candidates_count, "
            "requires_human_review, evidence_summary, causal_disclaimer, evaluated_at"
            ") VALUES ("
            ":aid, :cid, 'AMBIGUOUS', true, 1, 1, 1, true, 'a1', 'non-causal', :ts)"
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
            ":id, :aid, :cid, :rp, 'CANDIDATE', 'MEDIUM', 'CATEGORY_EVIDENCE', 'MATCHED', "
            "true, false, true, '{}'::jsonb, 'rp1'"
            ")"
        ),
        {"id": _uid(), "aid": a1, "cid": cid, "rp": rp1},
    )
    app_session.commit()
    cutoff = app_session.execute(
        text("SELECT source_cutoff_at FROM public.claim_attribution_assessments WHERE id = :aid"),
        {"aid": a1},
    ).scalar_one()

    with migrator_engine.begin() as mconn:
        for supplied_ts in (cutoff - timedelta(hours=2), cutoff):
            rp_late = _uid()
            mconn.execute(
                text(
                    "INSERT INTO public.refurb_parts ("
                    "id, logical_part_install_id, record_version, is_current, "
                    "refurb_record_id, part_id, part_category, installed_at, created_at"
                    ") VALUES (:id, :id, 1, true, :rr, :pid, 'BRAKE', :inst, :ts)"
                ),
                {
                    "id": rp_late,
                    "rr": rr1,
                    "pid": pid,
                    "inst": t0,
                    "ts": supplied_ts,
                },
            )
            assigned_ts = mconn.execute(
                text("SELECT created_at FROM public.refurb_parts WHERE id = :id"),
                {"id": rp_late},
            ).scalar_one()
            assert assigned_ts != supplied_ts
            assert assigned_ts > cutoff

    replay_ids = {
        row[0]
        for row in app_session.execute(
            text("SELECT refurb_part_id FROM public.fn_get_assessment_source_parts(:aid)"),
            {"aid": a1},
        ).fetchall()
    }
    assert replay_ids == {rp1}
    app_session.execute(text("SELECT public.fn_verify_assessment_by_id(:aid)"), {"aid": a1})


def test_migrator_direct_insert_v2_cycle_rejected(
    app_session: Session,
    migrator_engine: Engine,
) -> None:
    """Fix C (Test C): migrator INSERT cannot forge is_current=false or cyclic v2 rows."""
    vid = _seed_vehicle(app_session)
    pid = _seed_part(app_session, "BRAKE")
    t0 = datetime.now(UTC) - timedelta(days=3)
    rr1 = _seed_refurb(app_session, vid, t0)
    rp1 = _seed_refurb_part(app_session, rr1, pid, t0)
    c1, evt1 = _seed_claim(app_session, vid, t0 + timedelta(days=1))
    app_session.commit()

    # Verify across all 3 versioned source tables that UPDATE v1 + cyclic INSERT v2 fails
    table_cases = [
        ("refurb_records", "logical_refurb_id", rr1),
        ("refurb_parts", "logical_part_install_id", rp1),
        ("warranty_claims", "logical_claim_id", c1),
    ]
    for tbl, logical_col, v1_id in table_cases:
        v2_id = _uid()
        ts_now = datetime.now(UTC) + timedelta(seconds=1)
        with migrator_engine.connect() as mconn:
            trans = mconn.begin()
            mconn.execute(
                text(
                    f"UPDATE public.{tbl} "
                    "SET is_current = false, superseded_by_id = :v2, superseded_at = :ts "
                    "WHERE id = :v1"
                ),
                {"v2": v2_id, "ts": ts_now, "v1": v1_id},
            )
            with pytest.raises(IntegrityError):
                if tbl == "refurb_records":
                    mconn.execute(
                        text(
                            "INSERT INTO public.refurb_records ("
                            "id, logical_refurb_id, record_version, is_current, "
                            "superseded_by_id, superseded_at, correction_reason, "
                            "refurb_code, vehicle_id, started_at, facility_code, status, created_at"
                            ") VALUES ("
                            ":v2, :v1, 2, false, :v1, :ts, 'cycle attempt', "
                            ":code, :vid, :t0, 'FAC-1', 'OPEN', :ts)"
                        ),
                        {
                            "v2": v2_id,
                            "v1": v1_id,
                            "ts": ts_now,
                            "code": f"RF-{_tag()}",
                            "vid": vid,
                            "t0": t0,
                        },
                    )
                elif tbl == "refurb_parts":
                    mconn.execute(
                        text(
                            "INSERT INTO public.refurb_parts ("
                            "id, logical_part_install_id, record_version, is_current, "
                            "superseded_by_id, superseded_at, correction_reason, "
                            "refurb_record_id, part_id, part_category, installed_at, created_at"
                            ") VALUES ("
                            ":v2, :v1, 2, false, :v1, :ts, 'cycle attempt', "
                            ":rr, :pid, 'BRAKE', :t0, :ts)"
                        ),
                        {"v2": v2_id, "v1": v1_id, "ts": ts_now, "rr": rr1, "pid": pid, "t0": t0},
                    )
                else:
                    mconn.execute(
                        text(
                            "INSERT INTO public.warranty_claims ("
                            "id, logical_claim_id, record_version, is_current, "
                            "superseded_by_id, superseded_at, correction_reason, "
                            "claim_code, source_event_id, payload_hash, vehicle_id, "
                            "failure_occurred_at, reported_at, failure_category, "
                            "symptom_summary, status, created_at"
                            ") VALUES ("
                            ":v2, :v1, 2, false, :v1, :ts, 'cycle attempt', "
                            ":code, :evt, :ph, :vid, :t0, :t0, 'BRAKE', 's', 'OPEN', :ts)"
                        ),
                        {
                            "v2": v2_id,
                            "v1": v1_id,
                            "ts": ts_now,
                            "code": f"CL-{_tag()}",
                            "evt": evt1,
                            "ph": _sha(evt1),
                            "vid": vid,
                            "t0": t0,
                        },
                    )
            trans.rollback()

        with migrator_engine.connect() as verify_conn:
            rows = verify_conn.execute(
                text(
                    f"SELECT id, record_version, is_current, superseded_by_id, superseded_at "
                    f"FROM public.{tbl} WHERE {logical_col} = :v1 ORDER BY record_version"
                ),
                {"v1": v1_id},
            ).fetchall()
            assert len(rows) == 1
            assert rows[0][0] == v1_id
            assert rows[0][1] == 1
            assert rows[0][2] is True
            assert rows[0][3] is None
            assert rows[0][4] is None


def test_migrator_valid_source_correction_remains_functional(
    app_session: Session,
    migrator_engine: Engine,
) -> None:
    """Fix A + Fix C (Test D): valid vutto_migrator v1 -> v2 corrections remain functional."""
    analyst = _seed_user(app_session, "ANALYST")
    vid = _seed_vehicle(app_session)
    pid = _seed_part(app_session, "BRAKE")
    t0 = datetime.now(UTC) - timedelta(days=4)
    rr1 = _seed_refurb(app_session, vid, t0)
    rp1 = _seed_refurb_part(app_session, rr1, pid, t0)
    rr_direct = _seed_refurb(app_session, vid, t0)
    app_session.commit()

    t_rem = t0 + timedelta(days=2)
    with migrator_engine.begin() as mconn:
        # 1. Valid SECURITY DEFINER correction executed from vutto_migrator connection
        rp2 = mconn.execute(
            text(
                "SELECT public.correct_refurb_part("
                ":rp, :actor, 'Late removal', NULL, :rem, true)"
            ),
            {"rp": rp1, "actor": analyst, "rem": t_rem},
        ).scalar_one()

        rp_rows = mconn.execute(
            text(
                "SELECT id, logical_part_install_id, record_version, is_current, "
                "superseded_by_id, superseded_at "
                "FROM public.refurb_parts "
                "WHERE logical_part_install_id = :lid ORDER BY record_version"
            ),
            {"lid": rp1},
        ).fetchall()
        assert len(rp_rows) == 2
        assert rp_rows[0][0] == rp1
        assert rp_rows[0][2] == 1
        assert rp_rows[0][3] is False
        assert rp_rows[0][4] == rp2
        assert rp_rows[0][5] is not None
        assert rp_rows[1][0] == rp2
        assert rp_rows[1][1] == rp1
        assert rp_rows[1][2] == 2
        assert rp_rows[1][3] is True
        assert rp_rows[1][4] is None
        assert rp_rows[1][5] is None

        # 2. Valid direct SQL vutto_migrator v1 -> v2 supersession on refurb_records
        rr2 = _uid()
        ts_sup = datetime.now(UTC) + timedelta(seconds=1)
        mconn.execute(
            text(
                "UPDATE public.refurb_records "
                "SET is_current = false, superseded_by_id = :rr2, superseded_at = :ts "
                "WHERE id = :rr1"
            ),
            {"rr2": rr2, "ts": ts_sup, "rr1": rr_direct},
        )
        mconn.execute(
            text(
                "INSERT INTO public.refurb_records ("
                "id, logical_refurb_id, record_version, is_current, "
                "superseded_by_id, superseded_at, correction_reason, "
                "refurb_code, vehicle_id, started_at, facility_code, status, created_at"
                ") VALUES ("
                ":rr2, :rr1, 2, true, NULL, NULL, 'Valid migrator v2', "
                ":code, :vid, :t0, 'FAC-2', 'COMPLETED', :ts)"
            ),
            {
                "rr2": rr2,
                "rr1": rr_direct,
                "code": f"RF-V2-{_tag()}",
                "vid": vid,
                "t0": t0,
                "ts": ts_sup,
            },
        )

        rr_rows = mconn.execute(
            text(
                "SELECT id, logical_refurb_id, record_version, is_current, "
                "superseded_by_id, superseded_at "
                "FROM public.refurb_records "
                "WHERE logical_refurb_id = :lid ORDER BY record_version"
            ),
            {"lid": rr_direct},
        ).fetchall()
        assert len(rr_rows) == 2
        assert rr_rows[0][0] == rr_direct
        assert rr_rows[0][2] == 1
        assert rr_rows[0][3] is False
        assert rr_rows[0][4] == rr2
        assert rr_rows[0][5] is not None
        assert rr_rows[1][0] == rr2
        assert rr_rows[1][1] == rr_direct
        assert rr_rows[1][2] == 2
        assert rr_rows[1][3] is True
        assert rr_rows[1][4] is None
        assert rr_rows[1][5] is None
