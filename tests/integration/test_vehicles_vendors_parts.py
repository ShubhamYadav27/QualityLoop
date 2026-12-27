"""PostgreSQL 16 integration tests for Milestone 3 Vehicles, Registrations, Vendors, and Parts."""

from __future__ import annotations

import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from itertools import pairwise

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select, text
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings
from app.core.roles import UserRole
from app.core.security import create_access_token, hash_password
from app.db.session import get_db
from app.main import create_app
from app.models.audit import AuditLog
from app.models.auth import User
from app.models.vehicles import Vehicle, VehicleRegistrationHistory
from app.schemas.vehicles import VehicleRegistrationCreateRequest
from app.services.audit_service import AuditService
from app.services.pg_errors import ConcurrentConflictError, UnauthorizedWriteActorError
from app.services.vehicle_service import VehicleService


def _tag() -> str:
    return uuid.uuid4().hex[:8].upper()


def _test_client(
    app_engine: Engine, *, raise_server_exceptions: bool = True
) -> TestClient:
    app = create_app()
    factory = sessionmaker(
        bind=app_engine, autoflush=False, autocommit=False, expire_on_commit=False
    )

    def _override_db() -> object:
        db = factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_db
    return TestClient(app, raise_server_exceptions=raise_server_exceptions)


def _seed_user(
    session: Session,
    *,
    role: UserRole,
    is_active: bool = True,
    password: str = "StrongPass!2026",
) -> tuple[uuid.UUID, str]:
    uid = uuid.uuid4()
    t = _tag().lower()
    username = f"m3_{role.value.lower()}_{t}"
    session.add(
        User(
            id=uid,
            username=username,
            email=f"{username}@example.test",
            password_hash=hash_password(password),
            role=role.value,
            is_active=is_active,
        )
    )
    session.commit()
    return uid, username


def _token_for(user_id: uuid.UUID, settings: Settings | None = None) -> dict[str, str]:
    cfg = settings or get_settings()
    tok, _ = create_access_token(subject=user_id, settings=cfg)
    return {"Authorization": f"Bearer {tok}"}


def test_vehicle_crud_filters_uniqueness_and_no_patch(
    app_engine: Engine,
    app_session: Session,
) -> None:
    analyst_id, _ = _seed_user(app_session, role=UserRole.ANALYST)
    hdr = _token_for(analyst_id)
    client = _test_client(app_engine)

    t1 = _tag()
    t2 = _tag()

    # Reject initial registration or unexpected fields on vehicle create
    bad_reg_resp = client.post(
        "/api/v1/vehicles",
        headers=hdr,
        json={"vehicle_code": f"VEH-{t1}", "registration_no": "KA01AB1234"},
    )
    assert bad_reg_resp.status_code == 422

    # Reject model_year < 1980
    bad_year_resp = client.post(
        "/api/v1/vehicles",
        headers=hdr,
        json={"vehicle_code": f"VEH-{t1}", "model_year": 1975},
    )
    assert bad_year_resp.status_code == 422

    # Valid creation with lowercase/hyphenated VIN & vehicle_code -> normalized server-side
    v1_resp = client.post(
        "/api/v1/vehicles",
        headers=hdr,
        json={
            "vehicle_code": f" veh-{t1.lower()} ",
            "vin_or_chassis_no": f" vin-{t1.lower()} 99 ",
            "make": " Honda ",
            "model": " Activa 6G ",
            "model_year": 2023,
            "reason": "Intake vehicle creation",
        },
    )
    assert v1_resp.status_code == 201, v1_resp.text
    v1 = v1_resp.json()
    assert v1["vehicle_code"] == f"VEH-{t1}"
    assert v1["vin_or_chassis_no"] == f"vin-{t1.lower()} 99"
    assert v1["vin_or_chassis_normalized"] == f"VIN{t1}99"
    assert v1["current_registration_no"] is None
    assert v1["current_registration_normalized"] is None
    assert v1["make"] == "Honda"
    assert v1["model"] == "Activa 6G"

    # Duplicate vehicle_code (different casing/whitespace) -> 409
    dup_code = client.post(
        "/api/v1/vehicles",
        headers=hdr,
        json={"vehicle_code": f"veh-{t1.lower()}"},
    )
    assert dup_code.status_code == 409

    # Duplicate normalized VIN -> 409
    dup_vin = client.post(
        "/api/v1/vehicles",
        headers=hdr,
        json={
            "vehicle_code": f"VEH-{t2}",
            "vin_or_chassis_no": f"VIN{t1}-99",
        },
    )
    assert dup_vin.status_code == 409

    # Second vehicle without VIN
    v2_resp = client.post(
        "/api/v1/vehicles",
        headers=hdr,
        json={"vehicle_code": f"VEH-{t2}", "make": "TVS", "model": "Jupiter", "model_year": 2024},
    )
    assert v2_resp.status_code == 201
    v2 = v2_resp.json()

    # Get by ID and 404 on unknown
    assert client.get(f"/api/v1/vehicles/{v1['id']}", headers=hdr).status_code == 200
    assert client.get(f"/api/v1/vehicles/{uuid.uuid4()}", headers=hdr).status_code == 404

    # List pagination, deterministic (created_at DESC, id DESC) ordering, and normalized filters
    list_all = client.get("/api/v1/vehicles?limit=10&offset=0", headers=hdr)
    assert list_all.status_code == 200
    assert list_all.json()["limit"] == 10
    assert list_all.json()["total"] >= 2
    list_items = list_all.json()["items"]
    sort_keys = [(item["created_at"], item["id"]) for item in list_items]
    assert sort_keys == sorted(sort_keys, reverse=True)

    by_vin = client.get(
        f"/api/v1/vehicles?vin_or_chassis_no=vin-{t1.lower()}-99",
        headers=hdr,
    )
    assert by_vin.status_code == 200
    assert [item["id"] for item in by_vin.json()["items"]] == [v1["id"]]

    # Invalid filter string returns 422 cleanly
    assert client.get("/api/v1/vehicles?registration_no=!!!", headers=hdr).status_code == 422

    # Vehicle PATCH explicitly not exposed
    patch_resp = client.patch(
        f"/api/v1/vehicles/{v1['id']}",
        headers=hdr,
        json={"make": "Yamaha"},
    )
    assert patch_resp.status_code == 405

    # Verify audit event for v1 creation and zero audit events for v2 duplicate attempt
    audits = app_session.execute(
        select(AuditLog).where(
            AuditLog.entity_type == "vehicle",
            AuditLog.entity_id.in_([uuid.UUID(v1["id"]), uuid.UUID(v2["id"])]),
        )
    ).scalars().all()
    assert len(audits) == 2
    assert all(a.action == "VEHICLE_CREATED" and a.actor_user_id == analyst_id for a in audits)


def test_registration_lifecycle_monotonicity_noop_and_cache_parity(
    app_engine: Engine,
    app_session: Session,
) -> None:
    admin_id, _ = _seed_user(app_session, role=UserRole.ADMIN)
    hdr = _token_for(admin_id)
    client = _test_client(app_engine)

    t = _tag()
    veh = client.post(
        "/api/v1/vehicles", headers=hdr, json={"vehicle_code": f"VEH-{t}"}
    ).json()
    vid = uuid.UUID(veh["id"])

    # Missing or blank reason rejected (422)
    assert (
        client.post(
            f"/api/v1/vehicles/{vid}/registrations",
            headers=hdr,
            json={"registration_no": f"KA-01-{t[:4]}"},
        ).status_code
        == 422
    )
    assert (
        client.post(
            f"/api/v1/vehicles/{vid}/registrations",
            headers=hdr,
            json={"registration_no": f"KA-01-{t[:4]}", "reason": "   "},
        ).status_code
        == 422
    )
    # Client cannot supply effective_from / normalized plate
    assert (
        client.post(
            f"/api/v1/vehicles/{vid}/registrations",
            headers=hdr,
            json={
                "registration_no": f"KA-01-{t[:4]}",
                "reason": "Backdate",
                "effective_from": "2020-01-01T00:00:00Z",
            },
        ).status_code
        == 422
    )

    # Unknown vehicle -> 404 safely
    assert (
        client.post(
            f"/api/v1/vehicles/{uuid.uuid4()}/registrations",
            headers=hdr,
            json={"registration_no": f"KA-01-{t[:4]}", "reason": "Missing"},
        ).status_code
        == 404
    )

    # 1. Initial registration assignment
    raw_plate_1 = f" ka-01 {t[:4].lower()} "
    norm_plate_1 = f"KA01{t[:4]}"
    r1 = client.post(
        f"/api/v1/vehicles/{vid}/registrations",
        headers=hdr,
        json={"registration_no": raw_plate_1, "reason": "Initial RTO plate"},
    )
    assert r1.status_code == 201, r1.text
    r1_body = r1.json()
    assert r1_body["registration_no"] == f"ka-01 {t[:4].lower()}"
    assert r1_body["registration_no_normalized"] == norm_plate_1
    assert r1_body["is_current"] is True
    assert r1_body["effective_to"] is None
    assert r1_body["recorded_by"] == str(admin_id)

    # 2. Same-vehicle same-active-plate no-op conflict -> 409, zero new history/audit rows
    noop_resp = client.post(
        f"/api/v1/vehicles/{vid}/registrations",
        headers=hdr,
        json={"registration_no": f"KA 01-{t[:4]}", "reason": "Duplicate same plate"},
    )
    assert noop_resp.status_code == 409

    hist_count = app_session.execute(
        text("SELECT count(*) FROM public.vehicle_registration_history WHERE vehicle_id = :vid"),
        {"vid": vid},
    ).scalar_one()
    assert hist_count == 1
    reg_audits_before = app_session.execute(
        select(AuditLog).where(
            AuditLog.entity_type == "vehicle_registration",
            AuditLog.entity_id == uuid.UUID(r1_body["id"]),
        )
    ).scalars().all()
    assert len(reg_audits_before) == 1
    assert reg_audits_before[0].action == "VEHICLE_REGISTRATION_ASSIGNED"

    # 3. Rapid consecutive replacements -> strict PostgreSQL monotonic effective_from ordering
    # Seed a synthetic replacement test also verifying GREATEST(clock_timestamp(), prev + 1us)
    # by running 5 immediate replacements back-to-back.
    created_ids = [uuid.UUID(r1_body["id"])]
    prev_ts = datetime.fromisoformat(r1_body["effective_from"])
    for idx in range(1, 6):
        next_plate = f"MH-0{idx}-{t[:4]}"
        rep = client.post(
            f"/api/v1/vehicles/{vid}/registrations",
            headers=hdr,
            json={"registration_no": next_plate, "reason": f"Transfer #{idx}"},
        )
        assert rep.status_code == 201, rep.text
        rep_body = rep.json()
        cur_ts = datetime.fromisoformat(rep_body["effective_from"])
        assert cur_ts > prev_ts
        prev_ts = cur_ts
        created_ids.append(uuid.UUID(rep_body["id"]))

    # Verify history chain and vehicle cache parity
    hist_resp = client.get(f"/api/v1/vehicles/{vid}/registrations", headers=hdr)
    assert hist_resp.status_code == 200
    hist_items = hist_resp.json()["items"]
    assert hist_resp.json()["total"] == 6
    assert hist_items[0]["is_current"] is True
    assert hist_items[0]["effective_to"] is None
    assert hist_items[0]["registration_no_normalized"] == f"MH05{t[:4]}"
    assert all(
        item["is_current"] is False and item["effective_to"] is not None
        for item in hist_items[1:]
    )
    for newer, older in pairwise(hist_items):
        assert datetime.fromisoformat(newer["effective_from"]) > datetime.fromisoformat(
            older["effective_from"]
        )
        assert datetime.fromisoformat(older["effective_to"]) == datetime.fromisoformat(
            newer["effective_from"]
        )

    veh_after = client.get(f"/api/v1/vehicles/{vid}", headers=hdr).json()
    assert veh_after["current_registration_no"] == f"MH-05-{t[:4]}"
    assert veh_after["current_registration_normalized"] == f"MH05{t[:4]}"

    # Verify GREATEST(..., prev + 1us) even when previous effective_from is ahead of clock
    app_session.expire_all()
    future_veh = client.post(
        "/api/v1/vehicles", headers=hdr, json={"vehicle_code": f"VEH-FUT-{t[:4]}"}
    ).json()
    fvid = uuid.UUID(future_veh["id"])
    future_ts = datetime.now(UTC) + timedelta(seconds=30)
    app_session.execute(
        text(
            "INSERT INTO public.vehicle_registration_history ("
            "id, vehicle_id, registration_no, registration_no_normalized, "
            "is_current, effective_from, effective_to, change_reason, recorded_by, recorded_at"
            ") VALUES ("
            ":id, :vid, :raw, :norm, true, :efrom, NULL, 'Future edge', :actor, :efrom)"
        ),
        {
            "id": uuid.uuid4(),
            "vid": fvid,
            "raw": f"DL-01-{t[:4]}",
            "norm": f"DL01{t[:4]}",
            "efrom": future_ts,
            "actor": admin_id,
        },
    )
    app_session.execute(
        text(
            "UPDATE public.vehicles SET current_registration_no = :raw, "
            "current_registration_normalized = :norm WHERE id = :vid"
        ),
        {"raw": f"DL-01-{t[:4]}", "norm": f"DL01{t[:4]}", "vid": fvid},
    )
    app_session.commit()

    bump_resp = client.post(
        f"/api/v1/vehicles/{fvid}/registrations",
        headers=hdr,
        json={"registration_no": f"DL-02-{t[:4]}", "reason": "Strict monotonic bump"},
    )
    assert bump_resp.status_code == 201, bump_resp.text
    assert datetime.fromisoformat(bump_resp.json()["effective_from"]) >= (
        future_ts + timedelta(microseconds=1)
    )


def test_unique_index_conflict_paths_and_unrelated_23505_separation(
    app_engine: Engine,
    app_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    analyst_id, _ = _seed_user(app_session, role=UserRole.ANALYST)
    hdr = _token_for(analyst_id)
    client = _test_client(app_engine, raise_server_exceptions=False)
    t = _tag()

    # Path 1: ix_veh_reg_hist_unique_active_plate (vehicle A active row blocks vehicle B)
    v_a = client.post("/api/v1/vehicles", headers=hdr, json={"vehicle_code": f"VA-{t}"}).json()
    v_b = client.post("/api/v1/vehicles", headers=hdr, json={"vehicle_code": f"VB-{t}"}).json()
    plate_a = f"KA-09-{t[:4]}"
    assert (
        client.post(
            f"/api/v1/vehicles/{v_a['id']}/registrations",
            headers=hdr,
            json={"registration_no": plate_a, "reason": "Assign A"},
        ).status_code
        == 201
    )

    dup_hist = client.post(
        f"/api/v1/vehicles/{v_b['id']}/registrations",
        headers=hdr,
        json={"registration_no": f" ka 09 {t[:4].lower()} ", "reason": "Collide active hist"},
    )
    assert dup_hist.status_code == 409
    assert client.get(f"/api/v1/vehicles/{v_b['id']}", headers=hdr).json()[
        "current_registration_normalized"
    ] is None

    # Path 2: ix_vehicles_curr_reg_normalized_unique (cache collision without active history row)
    # Seed v_c directly with current_registration_normalized on vehicles (no history row)
    v_c_id = uuid.uuid4()
    plate_c_raw = f"TN-07-{t[:4]}"
    plate_c_norm = f"TN07{t[:4]}"
    app_session.execute(
        text(
            "INSERT INTO public.vehicles ("
            "id, vehicle_code, current_registration_no, current_registration_normalized, created_at"
            ") VALUES (:id, :vc, :raw, :norm, :ts)"
        ),
        {
            "id": v_c_id,
            "vc": f"VC-{t}",
            "raw": plate_c_raw,
            "norm": plate_c_norm,
            "ts": datetime.now(UTC),
        },
    )
    app_session.commit()

    # v_b passes history insert, then hits ix_vehicles_curr_reg_normalized_unique on cache update
    dup_cache = client.post(
        f"/api/v1/vehicles/{v_b['id']}/registrations",
        headers=hdr,
        json={"registration_no": plate_c_raw, "reason": "Collide cache index"},
    )
    assert dup_cache.status_code == 409
    # Verify flushed history row for v_b rolled back cleanly!
    vb_hist = app_session.execute(
        text("SELECT count(*) FROM public.vehicle_registration_history WHERE vehicle_id = :vid"),
        {"vid": uuid.UUID(v_b["id"])},
    ).scalar_one()
    assert vb_hist == 0

    # Verify unrelated 23505 is NOT mapped to 409 by VehicleService.assign_or_replace_registration
    class _FakeDiag:
        constraint_name = "uq_unrelated_other_constraint"

    class _FakeOrigError(Exception):
        sqlstate = "23505"
        diag = _FakeDiag()

    def _raise_unrelated(*_args: object, **_kwargs: object) -> None:
        raise IntegrityError("INSERT ...", {}, _FakeOrigError())

    monkeypatch.setattr(AuditService, "record_event", _raise_unrelated)
    unrelated_resp = client.post(
        f"/api/v1/vehicles/{v_b['id']}/registrations",
        headers=hdr,
        json={"registration_no": f"GJ-01-{t[:4]}", "reason": "Trigger unrelated 23505"},
    )
    assert unrelated_resp.status_code == 500
    assert "INSERT" not in unrelated_resp.text
    assert (
        app_session.execute(
            text(
                "SELECT count(*) FROM public.vehicle_registration_history WHERE vehicle_id = :vid"
            ),
            {"vid": uuid.UUID(v_b["id"])},
        ).scalar_one()
        == 0
    )


def test_deadlock_40p01_and_audit_failure_rollback(
    app_engine: Engine,
    app_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    analyst_id, _ = _seed_user(app_session, role=UserRole.ANALYST)
    hdr = _token_for(analyst_id)
    client = _test_client(app_engine, raise_server_exceptions=False)
    t = _tag()

    veh = client.post("/api/v1/vehicles", headers=hdr, json={"vehicle_code": f"VRB-{t}"}).json()
    vid = uuid.UUID(veh["id"])
    assert (
        client.post(
            f"/api/v1/vehicles/{vid}/registrations",
            headers=hdr,
            json={"registration_no": f"RJ-01-{t[:4]}", "reason": "Initial"},
        ).status_code
        == 201
    )

    # 1. Forced AuditService failure rolls back close, insert, and cache update atomically
    def _boom(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("Forced audit failure")

    monkeypatch.setattr(AuditService, "record_event", _boom)
    fail_resp = client.post(
        f"/api/v1/vehicles/{vid}/registrations",
        headers=hdr,
        json={"registration_no": f"RJ-02-{t[:4]}", "reason": "Should rollback"},
    )
    assert fail_resp.status_code == 500

    monkeypatch.undo()
    cur_veh = client.get(f"/api/v1/vehicles/{vid}", headers=hdr).json()
    assert cur_veh["current_registration_normalized"] == f"RJ01{t[:4]}"
    hist = client.get(f"/api/v1/vehicles/{vid}/registrations", headers=hdr).json()
    assert hist["total"] == 1

    # 2. Simulated PostgreSQL SQLSTATE 40P01 deadlock rolls back cleanly & keeps session usable
    class _DeadlockOrigError(Exception):
        sqlstate = "40P01"
        diag = None

    def _raise_deadlock(*_args: object, **_kwargs: object) -> None:
        raise OperationalError("deadlock detected", {}, _DeadlockOrigError())

    monkeypatch.setattr(AuditService, "record_event", _raise_deadlock)
    actor_obj = app_session.execute(select(User).where(User.id == analyst_id)).scalar_one()
    with pytest.raises(ConcurrentConflictError):
        VehicleService.assign_or_replace_registration(
            app_session,
            vehicle_id=vid,
            payload=VehicleRegistrationCreateRequest(
                registration_no=f"RJ-03-{t[:4]}", reason="Deadlock path"
            ),
            actor=actor_obj,
        )
    monkeypatch.undo()
    # Session must NOT be in an aborted state and cache must remain unchanged
    assert app_session.execute(text("SELECT 1")).scalar_one() == 1
    assert (
        app_session.execute(
            select(Vehicle.current_registration_normalized).where(Vehicle.id == vid)
        ).scalar_one()
        == f"RJ01{t[:4]}"
    )


def test_concurrent_same_vehicle_and_cross_vehicle_registration_races(
    app_engine: Engine,
    app_session: Session,
) -> None:
    analyst_id, _ = _seed_user(app_session, role=UserRole.ANALYST)
    actor = app_session.execute(select(User).where(User.id == analyst_id)).scalar_one()
    hdr = _token_for(analyst_id)
    client = _test_client(app_engine)
    t = _tag()

    v_same = uuid.UUID(
        client.post("/api/v1/vehicles", headers=hdr, json={"vehicle_code": f"CS-{t}"}).json()["id"]
    )
    v_x1 = uuid.UUID(
        client.post("/api/v1/vehicles", headers=hdr, json={"vehicle_code": f"CX1-{t}"}).json()["id"]
    )
    v_x2 = uuid.UUID(
        client.post("/api/v1/vehicles", headers=hdr, json={"vehicle_code": f"CX2-{t}"}).json()["id"]
    )

    factory = sessionmaker(
        bind=app_engine, autoflush=False, autocommit=False, expire_on_commit=False
    )

    # A. Concurrent same-vehicle replacements serialize under Vehicle FOR UPDATE lock
    b1 = threading.Barrier(2)

    def _same_worker(idx: int) -> str:
        s = factory()
        try:
            b1.wait(timeout=5)
            VehicleService.assign_or_replace_registration(
                s,
                vehicle_id=v_same,
                payload=VehicleRegistrationCreateRequest(
                    registration_no=f"AP-0{idx}-{t[:4]}",
                    reason=f"Concurrent same {idx}",
                ),
                actor=actor,
            )
            return "CREATED"
        finally:
            s.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        same_outcomes = [
            f.result() for f in (pool.submit(_same_worker, 1), pool.submit(_same_worker, 2))
        ]
    assert same_outcomes == ["CREATED", "CREATED"]

    same_rows = app_session.execute(
        select(VehicleRegistrationHistory)
        .where(VehicleRegistrationHistory.vehicle_id == v_same)
        .order_by(VehicleRegistrationHistory.effective_from.asc())
    ).scalars().all()
    assert len(same_rows) == 2
    assert same_rows[0].is_current is False
    assert same_rows[0].effective_to == same_rows[1].effective_from
    assert same_rows[1].is_current is True and same_rows[1].effective_to is None
    assert (
        app_session.execute(
            select(Vehicle.current_registration_normalized).where(Vehicle.id == v_same)
        ).scalar_one()
        == same_rows[1].registration_no_normalized
    )

    # B. Concurrent cross-vehicle same-plate race -> exactly one 201 Created and one 409 Conflict
    b2 = threading.Barrier(2)
    shared_plate = f"HR-26-{t[:4]}"

    def _cross_worker(target_vid: uuid.UUID) -> int:
        c = _test_client(app_engine)
        b2.wait(timeout=5)
        r = c.post(
            f"/api/v1/vehicles/{target_vid}/registrations",
            headers=hdr,
            json={"registration_no": shared_plate, "reason": "Race plate"},
        )
        return int(r.status_code)

    with ThreadPoolExecutor(max_workers=2) as pool:
        cross_statuses = sorted(
            [
                f.result()
                for f in (pool.submit(_cross_worker, v_x1), pool.submit(_cross_worker, v_x2))
            ]
        )
    assert cross_statuses == [201, 409]


def test_vendors_and_parts_crud_immutability_and_audit(
    app_engine: Engine,
    app_session: Session,
) -> None:
    admin_id, _ = _seed_user(app_session, role=UserRole.ADMIN)
    hdr = _token_for(admin_id)
    client = _test_client(app_engine)
    t = _tag()

    # Vendors: create, dup 409, get, list, patch, immutable vendor_code
    vnd_resp = client.post(
        "/api/v1/vendors",
        headers=hdr,
        json={"vendor_code": f" vnd-{t.lower()} ", "name": " Bosch Auto ", "status": "ACTIVE"},
    )
    assert vnd_resp.status_code == 201
    vnd = vnd_resp.json()
    assert vnd["vendor_code"] == f"VND-{t}"
    assert vnd["name"] == "Bosch Auto"
    assert vnd["status"] == "ACTIVE"

    assert (
        client.post(
            "/api/v1/vendors",
            headers=hdr,
            json={"vendor_code": f"VND-{t}", "name": "Dup", "status": "ACTIVE"},
        ).status_code
        == 409
    )
    assert (
        client.post(
            "/api/v1/vendors",
            headers=hdr,
            json={"vendor_code": f"VND2-{t}", "name": "Bad", "status": "SUSPENDED"},
        ).status_code
        == 422
    )
    assert client.get(f"/api/v1/vendors/{vnd['id']}", headers=hdr).status_code == 200
    assert client.get(f"/api/v1/vendors/{uuid.uuid4()}", headers=hdr).status_code == 404
    vnd_filtered = client.get(
        f"/api/v1/vendors?status=ACTIVE&vendor_code=vnd-{t.lower()}", headers=hdr
    )
    assert vnd_filtered.json()["total"] == 1

    # Immutable vendor_code rejected on PATCH
    assert (
        client.patch(
            f"/api/v1/vendors/{vnd['id']}",
            headers=hdr,
            json={"vendor_code": "NEW", "reason": "Try mutate"},
        ).status_code
        == 422
    )
    upd_vnd = client.patch(
        f"/api/v1/vendors/{vnd['id']}",
        headers=hdr,
        json={"name": "Bosch India", "status": "INACTIVE", "reason": "Deactivated supplier"},
    )
    assert upd_vnd.status_code == 200
    assert upd_vnd.json()["name"] == "Bosch India"
    assert upd_vnd.json()["status"] == "INACTIVE"

    # Unchanged PATCH writes no extra audit row
    noop_vnd = client.patch(
        f"/api/v1/vendors/{vnd['id']}",
        headers=hdr,
        json={"status": "INACTIVE", "reason": "No-op"},
    )
    assert noop_vnd.status_code == 200
    vnd_audits = (
        app_session.execute(
            select(AuditLog)
            .where(AuditLog.entity_id == uuid.UUID(vnd["id"]))
            .order_by(AuditLog.created_at.asc())
        )
        .scalars()
        .all()
    )
    assert [a.action for a in vnd_audits] == ["VENDOR_CREATED", "VENDOR_UPDATED"]

    # Parts: create (no vendor_id!), dup SKU 409, strict compatible_makes_models, patch & clear
    assert (
        client.post(
            "/api/v1/parts",
            headers=hdr,
            json={
                "part_sku": f"SKU-{t}",
                "name": "Brake Pad",
                "part_category": "BRAKE",
                "vendor_id": vnd["id"],
            },
        ).status_code
        == 422
    )
    for bad_compat in (
        [{"make": "Honda"}],
        [{"make": "Honda", "model": "   "}],
        [{"make": "Honda", "model": "Activa", "extra": 1}],
    ):
        assert (
            client.post(
                "/api/v1/parts",
                headers=hdr,
                json={
                    "part_sku": f"SKU-{t}",
                    "name": "Brake Pad",
                    "part_category": "BRAKE",
                    "compatible_makes_models": bad_compat,
                },
            ).status_code
            == 422
        )

    part_resp = client.post(
        "/api/v1/parts",
        headers=hdr,
        json={
            "part_sku": f" sku-{t.lower()} ",
            "name": " Front Brake Pad ",
            "part_category": " brake ",
            "compatible_makes_models": [{"make": " Honda ", "model": " Activa "}],
        },
    )
    assert part_resp.status_code == 201
    part = part_resp.json()
    assert part["part_sku"] == f"SKU-{t}"
    assert part["part_category"] == "BRAKE"
    assert part["compatible_makes_models"] == [{"make": "Honda", "model": "Activa"}]

    assert (
        client.post(
            "/api/v1/parts",
            headers=hdr,
            json={"part_sku": f"SKU-{t}", "name": "Dup", "part_category": "BRAKE"},
        ).status_code
        == 409
    )
    assert client.get(f"/api/v1/parts/{part['id']}", headers=hdr).status_code == 200
    assert client.get(f"/api/v1/parts/{uuid.uuid4()}", headers=hdr).status_code == 404
    parts_filtered = client.get(
        f"/api/v1/parts?part_category=brake&part_sku=sku-{t.lower()}", headers=hdr
    )
    assert parts_filtered.json()["total"] == 1

    # Immutable SKU/category rejected on PATCH
    assert (
        client.patch(
            f"/api/v1/parts/{part['id']}",
            headers=hdr,
            json={"part_sku": "OTHER", "reason": "Try"},
        ).status_code
        == 422
    )
    assert (
        client.patch(
            f"/api/v1/parts/{part['id']}",
            headers=hdr,
            json={"part_category": "OTHER", "reason": "Try"},
        ).status_code
        == 422
    )

    # Updating only name keeps compatible_makes_models intact
    p_name = client.patch(
        f"/api/v1/parts/{part['id']}",
        headers=hdr,
        json={"name": "Front Brake Pad V2", "reason": "Catalog rename"},
    )
    assert p_name.status_code == 200
    assert p_name.json()["compatible_makes_models"] == [{"make": "Honda", "model": "Activa"}]

    # Explicitly setting compatible_makes_models to null clears it cleanly
    p_clear = client.patch(
        f"/api/v1/parts/{part['id']}",
        headers=hdr,
        json={"compatible_makes_models": None, "reason": "Unverified compatibility"},
    )
    assert p_clear.status_code == 200
    assert p_clear.json()["compatible_makes_models"] is None

    part_audits = (
        app_session.execute(
            select(AuditLog)
            .where(AuditLog.entity_id == uuid.UUID(part["id"]))
            .order_by(AuditLog.created_at.asc())
        )
        .scalars()
        .all()
    )
    assert [a.action for a in part_audits] == ["PART_CREATED", "PART_UPDATED", "PART_UPDATED"]


def test_m3_four_role_authorization_matrix_and_actor_toctou(
    app_engine: Engine,
    app_session: Session,
) -> None:
    admin_id, _ = _seed_user(app_session, role=UserRole.ADMIN)
    analyst_id, _ = _seed_user(app_session, role=UserRole.ANALYST)
    reviewer_id, _ = _seed_user(app_session, role=UserRole.QC_REVIEWER)
    readonly_id, _ = _seed_user(app_session, role=UserRole.READ_ONLY)
    client = _test_client(app_engine)
    t = _tag()

    # Seed one vehicle, vendor, and part as ADMIN
    adm_hdr = _token_for(admin_id)
    vid = client.post(
        "/api/v1/vehicles", headers=adm_hdr, json={"vehicle_code": f"AUTH-V-{t}"}
    ).json()["id"]
    vnd_id = client.post(
        "/api/v1/vendors",
        headers=adm_hdr,
        json={"vendor_code": f"AUTH-S-{t}", "name": "Supplier"},
    ).json()["id"]
    part_id = client.post(
        "/api/v1/parts",
        headers=adm_hdr,
        json={"part_sku": f"AUTH-P-{t}", "name": "Part", "part_category": "ENGINE"},
    ).json()["id"]

    # Unauthenticated -> 401 across all endpoints
    for method, path, body in (
        ("GET", "/api/v1/vehicles", None),
        ("GET", f"/api/v1/vehicles/{vid}", None),
        ("GET", f"/api/v1/vehicles/{vid}/registrations", None),
        ("POST", "/api/v1/vehicles", {"vehicle_code": f"UNAUTH-{t}"}),
        (
            "POST",
            f"/api/v1/vehicles/{vid}/registrations",
            {"registration_no": "KA01U1", "reason": "x"},
        ),
        ("GET", "/api/v1/vendors", None),
        ("GET", f"/api/v1/vendors/{vnd_id}", None),
        ("POST", "/api/v1/vendors", {"vendor_code": f"U-{t}", "name": "x"}),
        ("PATCH", f"/api/v1/vendors/{vnd_id}", {"name": "x", "reason": "x"}),
        ("GET", "/api/v1/parts", None),
        ("GET", f"/api/v1/parts/{part_id}", None),
        ("POST", "/api/v1/parts", {"part_sku": f"U-{t}", "name": "x", "part_category": "BRAKE"}),
        ("PATCH", f"/api/v1/parts/{part_id}", {"name": "x", "reason": "x"}),
    ):
        resp = client.request(method, path, json=body)
        assert resp.status_code == 401, (method, path, resp.status_code)

    # Reads allowed for all 4 roles; writes allowed only for ADMIN & ANALYST
    role_headers: dict[UserRole, dict[str, str]] = {
        UserRole.ADMIN: _token_for(admin_id),
        UserRole.ANALYST: _token_for(analyst_id),
        UserRole.QC_REVIEWER: _token_for(reviewer_id),
        UserRole.READ_ONLY: _token_for(readonly_id),
    }

    for role, hdr in role_headers.items():
        for get_path in (
            "/api/v1/vehicles",
            f"/api/v1/vehicles/{vid}",
            f"/api/v1/vehicles/{vid}/registrations",
            "/api/v1/vendors",
            f"/api/v1/vendors/{vnd_id}",
            "/api/v1/parts",
            f"/api/v1/parts/{part_id}",
        ):
            assert client.get(get_path, headers=hdr).status_code == 200, (role, get_path)

        rt = _tag()[:4]
        expected_write = 201 if role in (UserRole.ADMIN, UserRole.ANALYST) else 403
        expected_patch = 200 if role in (UserRole.ADMIN, UserRole.ANALYST) else 403

        assert (
            client.post(
                "/api/v1/vehicles", headers=hdr, json={"vehicle_code": f"M-{role.value}-{rt}"}
            ).status_code
            == expected_write
        )
        assert (
            client.post(
                f"/api/v1/vehicles/{vid}/registrations",
                headers=hdr,
                json={"registration_no": f"KA-{rt}", "reason": f"By {role.value}"},
            ).status_code
            == expected_write
        )
        assert (
            client.post(
                "/api/v1/vendors",
                headers=hdr,
                json={"vendor_code": f"S-{role.value}-{rt}", "name": "Sup"},
            ).status_code
            == expected_write
        )
        assert (
            client.patch(
                f"/api/v1/vendors/{vnd_id}",
                headers=hdr,
                json={"name": f"Sup-{rt}", "reason": f"By {role.value}"},
            ).status_code
            == expected_patch
        )
        assert (
            client.post(
                "/api/v1/parts",
                headers=hdr,
                json={
                    "part_sku": f"P-{role.value}-{rt}",
                    "name": "Part",
                    "part_category": "BRAKE",
                },
            ).status_code
            == expected_write
        )
        assert (
            client.patch(
                f"/api/v1/parts/{part_id}",
                headers=hdr,
                json={"name": f"Part-{rt}", "reason": f"By {role.value}"},
            ).status_code
            == expected_patch
        )

    # Actor demotion & TOCTOU protection: stale ANALYST demoted to READ_ONLY rejected cleanly
    stale_analyst = app_session.execute(select(User).where(User.id == analyst_id)).scalar_one()
    app_session.execute(
        text("UPDATE public.users SET role = 'READ_ONLY' WHERE id = :id"),
        {"id": analyst_id},
    )
    app_session.commit()

    # 1) Endpoint-level DB-backed RBAC rejects immediately (403)
    assert (
        client.post(
            "/api/v1/vehicles",
            headers=role_headers[UserRole.ANALYST],
            json={"vehicle_code": f"STALE-{t}"},
        ).status_code
        == 403
    )

    # 2) Service-level actor revalidation rejects TOCTOU demotion even if auth ran earlier
    with pytest.raises(UnauthorizedWriteActorError):
        VehicleService.assign_or_replace_registration(
            app_session,
            vehicle_id=uuid.UUID(vid),
            payload=VehicleRegistrationCreateRequest(
                registration_no="KA01TOCTOU", reason="Should fail actor lock"
            ),
            actor=stale_analyst,
        )
    app_session.rollback()

    # Deactivated user rejected across reads and writes
    app_session.execute(
        text("UPDATE public.users SET is_active = false WHERE id = :id"),
        {"id": readonly_id},
    )
    app_session.commit()
    ro_resp = client.get("/api/v1/vehicles", headers=role_headers[UserRole.READ_ONLY])
    assert ro_resp.status_code == 403

    # 3) Concurrent two-session actor-lock TOCTOU check:
    # Session A locks actor row FOR UPDATE and demotes active_analyst -> READ_ONLY;
    # Session B calling assign_or_replace_registration blocks on actor FOR SHARE and fails 403
    # without acquiring Vehicle FOR UPDATE or modifying vehicle_registration_history.
    live_analyst_id, _ = _seed_user(app_session, role=UserRole.ANALYST)
    live_actor = app_session.execute(select(User).where(User.id == live_analyst_id)).scalar_one()
    factory = sessionmaker(
        bind=app_engine, autoflush=False, autocommit=False, expire_on_commit=False
    )
    s_demote = factory()
    s_write = factory()
    try:
        s_demote.execute(
            text("SELECT id FROM public.users WHERE id = :id FOR UPDATE"),
            {"id": live_analyst_id},
        )
        write_done = threading.Event()
        write_errors: list[Exception] = []

        def _blocked_reg_write() -> None:
            try:
                VehicleService.assign_or_replace_registration(
                    s_write,
                    vehicle_id=uuid.UUID(vid),
                    payload=VehicleRegistrationCreateRequest(
                        registration_no=f"KA-99-{t[:4]}",
                        reason="Blocked behind actor lock",
                    ),
                    actor=live_actor,
                )
            except Exception as exc:  # noqa: BLE001
                write_errors.append(exc)
            finally:
                write_done.set()

        worker = threading.Thread(target=_blocked_reg_write)
        worker.start()
        # Wait briefly so s_write reaches SELECT ... FROM users FOR SHARE before s_demote commits
        write_done.wait(timeout=0.15)
        assert not write_done.is_set()

        s_demote.execute(
            text("UPDATE public.users SET role = 'READ_ONLY' WHERE id = :id"),
            {"id": live_analyst_id},
        )
        s_demote.commit()
        worker.join(timeout=5)
        assert write_done.is_set()
        assert len(write_errors) == 1
        assert isinstance(write_errors[0], UnauthorizedWriteActorError)
    finally:
        s_demote.close()
        s_write.close()
