"""PostgreSQL 16 integration tests for Milestone 2 Auth, RBAC, User Lifecycle & Audit."""

from __future__ import annotations

import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.exc import ProgrammingError, StatementError
from sqlalchemy.orm import Session, sessionmaker

from app.cli import BootstrapError, bootstrap_local_admin
from app.core.config import Settings, get_settings
from app.core.roles import UserRole
from app.core.security import create_access_token, hash_password
from app.db.session import get_db
from app.main import create_app
from app.models.auth import User
from app.schemas.users import UserCreateRequest, UserUpdateRequest
from app.services.audit_service import AuditService
from app.services.user_service import AdminSafetyError, UnauthorizedActorError, UserService


def _tag() -> str:
    return uuid.uuid4().hex[:8].lower()


def _test_client(app_engine: Engine, settings_override: Settings | None = None) -> TestClient:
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
    if settings_override is not None:
        app.dependency_overrides[get_settings] = lambda: settings_override
    return TestClient(app)


def _auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _login(client: TestClient, identifier: str, password: str) -> str:
    resp = client.post(
        "/api/v1/auth/login",
        json={"identifier": identifier, "password": password},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["token_type"] == "bearer"
    assert isinstance(body["expires_in"], int) and body["expires_in"] > 0
    return str(body["access_token"])


def _seed_direct_user(
    session: Session,
    *,
    role: UserRole,
    is_active: bool = True,
    password: str = "StrongPass!2026",
) -> tuple[uuid.UUID, str, str]:
    uid = uuid.uuid4()
    t = _tag()
    username = f"{role.value.lower()}_{t}"
    email = f"{username}@example.test"
    session.add(
        User(
            id=uid,
            username=username,
            email=email,
            password_hash=hash_password(password),
            role=role.value,
            is_active=is_active,
        )
    )
    session.commit()
    return uid, username, email


def test_01_bootstrap_local_admin_and_overwrite_protection(
    app_engine: Engine,
    app_session: Session,
) -> None:
    settings = get_settings()
    prod_settings = settings.model_copy(
        update={
            "app_env": "production",
            "database_url": "postgresql+psycopg://vutto_app:realpass@localhost:5432/vutto_qualityloop_test",
            "jwt_secret_key": "real-production-secret-key-at-least-32-chars",
        }
    )
    with pytest.raises(BootstrapError):
        bootstrap_local_admin(
            app_session,
            username="prod_admin",
            email="prod_admin@example.test",
            password="BootstrapPass!2026",
            settings=prod_settings,
        )

    local_settings = settings.model_copy(update={"app_env": "local"})
    # Concurrent bootstrap race on an empty DB: advisory lock permits exactly 1 ADMIN
    barrier = threading.Barrier(2)
    factory = sessionmaker(
        bind=app_engine, autoflush=False, autocommit=False, expire_on_commit=False
    )
    boot_ids: list[uuid.UUID] = []

    def _run_bootstrap(idx: int) -> str:
        s = factory()
        try:
            barrier.wait(timeout=5)
            created = bootstrap_local_admin(
                s,
                username=f"Boot_Admin_{idx}_{_tag()}",
                email=f"Boot_Admin_{idx}_{_tag()}@Example.TEST",
                password="BootstrapPass!2026",
                settings=local_settings,
            )
            assert created.username == created.username.lower()
            assert created.email == created.email.lower()
            boot_ids.append(created.id)
            return "BOOTSTRAPPED"
        except BootstrapError:
            s.rollback()
            return "REJECTED_EXISTS"
        finally:
            s.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = sorted(
            [f.result() for f in (pool.submit(_run_bootstrap, 1), pool.submit(_run_bootstrap, 2))]
        )

    assert outcomes == ["BOOTSTRAPPED", "REJECTED_EXISTS"]
    assert len(boot_ids) == 1
    admin_id = boot_ids[0]

    # Refuses to overwrite or create another admin once an ADMIN exists
    with pytest.raises(BootstrapError):
        bootstrap_local_admin(
            app_session,
            username=f"second_boot_{_tag()}",
            email=f"second_boot_{_tag()}@example.test",
            password="BootstrapPass!2026",
            settings=local_settings,
        )

    # Initial bootstrap action recorded in audit_logs with NULL actor_user_id and SYSTEM_BOOTSTRAP
    audit_row = app_session.execute(
        text(
            "SELECT actor_user_id, actor_role, action, entity_type, entity_id, after_state "
            "FROM public.audit_logs WHERE entity_id = :eid ORDER BY created_at DESC LIMIT 1"
        ),
        {"eid": admin_id},
    ).fetchone()
    assert audit_row is not None
    assert audit_row[0] is None
    assert audit_row[1] == "SYSTEM_BOOTSTRAP"
    assert audit_row[2] == "USER_CREATED"
    assert audit_row[3] == "user"
    assert "password_hash" not in str(audit_row[5])


def test_login_me_and_token_validation_against_real_postgres(
    app_engine: Engine,
    app_session: Session,
) -> None:
    password = "ValidUserPass!2026"
    uid, username, email = _seed_direct_user(
        app_session, role=UserRole.ANALYST, is_active=True, password=password
    )
    _, inactive_username, _ = _seed_direct_user(
        app_session, role=UserRole.ANALYST, is_active=False, password=password
    )
    client = _test_client(app_engine)
    settings = get_settings()

    # Login by normalized username and normalized email
    tok_user = _login(client, f"  {username.upper()}  ", password)
    tok_email = _login(client, f" {email.upper()} ", password)

    me_resp = client.get("/api/v1/auth/me", headers=_auth_header(tok_user))
    assert me_resp.status_code == 200
    me_body = me_resp.json()
    assert me_body["id"] == str(uid)
    assert me_body["username"] == username
    assert me_body["role"] == "ANALYST"
    assert me_body["is_active"] is True
    assert "password_hash" not in me_body

    assert client.get("/api/v1/auth/me", headers=_auth_header(tok_email)).status_code == 200

    # Invalid credentials (wrong password and unknown user) -> 401 with WWW-Authenticate
    for bad_id, bad_pw in ((username, "WrongPass!2026"), ("nonexistent_user", password)):
        bad_resp = client.post(
            "/api/v1/auth/login",
            json={"identifier": bad_id, "password": bad_pw},
        )
        assert bad_resp.status_code == 401
        assert bad_resp.headers.get("www-authenticate") == "Bearer"

    # Inactive account login -> 403
    inactive_resp = client.post(
        "/api/v1/auth/login",
        json={"identifier": inactive_username, "password": password},
    )
    assert inactive_resp.status_code == 403

    # Missing, tampered, expired, wrong-claims, unknown-sub JWTs -> 401
    expired_tok, _ = create_access_token(
        uid,
        settings,
        now=datetime.now(UTC) - timedelta(minutes=settings.jwt_access_token_expire_minutes + 5),
    )
    tampered_tok = tok_user[:-2] + ("AA" if tok_user[-2:] != "AA" else "BB")
    wrong_iss_tok = jwt.encode(
        {
            "sub": str(uid),
            "iss": "rogue-issuer",
            "aud": settings.jwt_audience,
            "iat": int(datetime.now(UTC).timestamp()),
            "nbf": int(datetime.now(UTC).timestamp()),
            "exp": int((datetime.now(UTC) + timedelta(minutes=10)).timestamp()),
            "token_type": "access",
        },
        settings.jwt_secret_key.get_secret_value(),
        algorithm="HS256",
    )
    missing_user_tok, _ = create_access_token(uuid.uuid4(), settings)

    for bad_headers in (
        {},
        {"Authorization": "Basic abcdef"},
        _auth_header(tampered_tok),
        _auth_header(expired_tok),
        _auth_header(wrong_iss_tok),
        _auth_header(missing_user_tok),
    ):
        r = client.get("/api/v1/auth/me", headers=bad_headers)
        assert r.status_code == 401
        assert r.headers.get("www-authenticate") == "Bearer"


def test_db_backed_rbac_stale_jwt_user_lifecycle_and_audit_logs(
    app_engine: Engine,
    app_session: Session,
) -> None:
    password = "RoleTestPass!2026"
    _, admin_un, _ = _seed_direct_user(app_session, role=UserRole.ADMIN, password=password)
    _, qc_un, _ = _seed_direct_user(app_session, role=UserRole.QC_REVIEWER, password=password)
    _, ro_un, _ = _seed_direct_user(app_session, role=UserRole.READ_ONLY, password=password)

    client = _test_client(app_engine)
    admin_tok = _login(client, admin_un, password)
    qc_tok = _login(client, qc_un, password)
    ro_tok = _login(client, ro_un, password)

    # Create a second ADMIN through API -> verify 201 and normalized username/email + audit
    new_admin_un = f"admin2_{_tag()}"
    create_resp = client.post(
        "/api/v1/users",
        headers=_auth_header(admin_tok),
        json={
            "username": f"  {new_admin_un.upper()} ",
            "email": f"  {new_admin_un.upper()}@Example.TEST ",
            "password": "StrongAdminPass!2026",
            "role": "ADMIN",
            "reason": "Provision second admin",
        },
    )
    assert create_resp.status_code == 201
    created = create_resp.json()
    new_admin_id = uuid.UUID(created["id"])
    assert created["username"] == new_admin_un
    assert "password_hash" not in created

    # Duplicate normalized username/email -> 409 Conflict without exposing raw DB details
    dup_resp = client.post(
        "/api/v1/users",
        headers=_auth_header(admin_tok),
        json={
            "username": new_admin_un.upper(),
            "email": f"other_{_tag()}@example.test",
            "password": "StrongAdminPass!2026",
            "role": "ANALYST",
        },
    )
    assert dup_resp.status_code == 409
    assert "duplicate key" not in dup_resp.text.lower()

    # Non-ADMIN roles rejected from /api/v1/users -> 403
    for non_admin_tok in (qc_tok, ro_tok):
        assert client.get("/api/v1/users", headers=_auth_header(non_admin_tok)).status_code == 403
        assert (
            client.post(
                "/api/v1/users",
                headers=_auth_header(non_admin_tok),
                json={
                    "username": f"u_{_tag()}",
                    "email": f"u_{_tag()}@example.test",
                    "password": "StrongAdminPass!2026",
                    "role": "READ_ONLY",
                },
            ).status_code
            == 403
        )

    # Mint JWT for new_admin BEFORE demotion -> verify access -> demote -> stale JWT denied
    new_admin_tok = _login(client, new_admin_un, "StrongAdminPass!2026")
    assert client.get("/api/v1/users", headers=_auth_header(new_admin_tok)).status_code == 200

    demote_resp = client.patch(
        f"/api/v1/users/{new_admin_id}",
        headers=_auth_header(admin_tok),
        json={"role": "ANALYST", "reason": "Rotation to analyst role"},
    )
    assert demote_resp.status_code == 200
    assert demote_resp.json()["role"] == "ANALYST"

    # Stale ADMIN JWT immediately reflects DB-backed ANALYST role
    assert client.get("/api/v1/users", headers=_auth_header(new_admin_tok)).status_code == 403
    me_after_demote = client.get("/api/v1/auth/me", headers=_auth_header(new_admin_tok))
    assert me_after_demote.status_code == 200
    assert me_after_demote.json()["role"] == "ANALYST"

    # Deactivate user -> stale JWT immediately rejected (403) on /auth/me and /audit-logs
    deact_resp = client.patch(
        f"/api/v1/users/{new_admin_id}",
        headers=_auth_header(admin_tok),
        json={"is_active": False, "reason": "Account offboarded"},
    )
    assert deact_resp.status_code == 200
    assert deact_resp.json()["is_active"] is False
    assert client.get("/api/v1/auth/me", headers=_auth_header(new_admin_tok)).status_code == 403
    assert client.get("/api/v1/audit-logs", headers=_auth_header(new_admin_tok)).status_code == 403

    # Audit-log RBAC: ADMIN, ANALYST (reactivated/active), QC_REVIEWER allowed; READ_ONLY denied
    _, active_analyst_un, _ = _seed_direct_user(
        app_session, role=UserRole.ANALYST, password=password
    )
    active_analyst_tok = _login(client, active_analyst_un, password)

    for allowed_tok in (admin_tok, active_analyst_tok, qc_tok):
        audit_resp = client.get(
            "/api/v1/audit-logs",
            headers=_auth_header(allowed_tok),
            params={"entity_type": "user", "entity_id": str(new_admin_id), "limit": 20},
        )
        assert audit_resp.status_code == 200
        body = audit_resp.json()
        assert body["total"] == 3
        actions = {item["action"] for item in body["items"]}
        assert actions == {"USER_CREATED", "USER_ROLE_CHANGED", "USER_DEACTIVATED"}
        for item in body["items"]:
            assert "password_hash" not in str(item)

    assert client.get("/api/v1/audit-logs", headers=_auth_header(ro_tok)).status_code == 403


def test_actor_spoofing_unchanged_patch_and_rollback_atomicity(
    app_engine: Engine,
    app_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    password = "SpoofTestPass!2026"
    admin_id, admin_un, _ = _seed_direct_user(app_session, role=UserRole.ADMIN, password=password)
    target_id, _, _ = _seed_direct_user(app_session, role=UserRole.READ_ONLY, password=password)
    client = _test_client(app_engine)
    admin_tok = _login(client, admin_un, password)

    # Extra actor fields in body rejected (422)
    spoof_resp = client.patch(
        f"/api/v1/users/{target_id}",
        headers=_auth_header(admin_tok),
        json={
            "role": "ANALYST",
            "reason": "Spoof attempt",
            "actor_user_id": str(target_id),
        },
    )
    assert spoof_resp.status_code == 422

    # Untrusted X-Actor-Id header ignored -> audit uses verified DB admin_id
    hdr_resp = client.patch(
        f"/api/v1/users/{target_id}",
        headers={**_auth_header(admin_tok), "X-Actor-Id": str(target_id)},
        json={"role": "ANALYST", "reason": "Promoted cleanly"},
    )
    assert hdr_resp.status_code == 200

    # No-op unchanged state must NOT create an extra audit row
    noop_resp = client.patch(
        f"/api/v1/users/{target_id}",
        headers=_auth_header(admin_tok),
        json={"role": "ANALYST", "reason": "Unchanged state"},
    )
    assert noop_resp.status_code == 200

    audit_rows = app_session.execute(
        text(
            "SELECT actor_user_id, actor_role, action, before_state, after_state "
            "FROM public.audit_logs WHERE entity_id = :eid"
        ),
        {"eid": target_id},
    ).fetchall()
    assert len(audit_rows) == 1
    assert audit_rows[0][0] == admin_id
    assert audit_rows[0][1] == "ADMIN"
    assert audit_rows[0][2] == "USER_ROLE_CHANGED"
    assert audit_rows[0][3]["role"] == "READ_ONLY"
    assert audit_rows[0][4]["role"] == "ANALYST"

    # Rollback atomicity: fail inside AuditService.record_event -> User mutation rolls back too
    def _boom(*_args: Any, **_kwargs: Any) -> Any:
        raise RuntimeError("Injected audit persistence failure")

    monkeypatch.setattr(AuditService, "record_event", _boom)
    admin_row = app_session.get(User, admin_id)
    assert admin_row is not None

    with pytest.raises(RuntimeError):
        UserService.update_user_lifecycle(
            app_session,
            target_user_id=target_id,
            payload=UserUpdateRequest(role=UserRole.QC_REVIEWER, reason="Should roll back"),
            actor=admin_row,
        )

    app_session.expire_all()
    target_after = app_session.get(User, target_id)
    assert target_after is not None
    assert target_after.role == "ANALYST"

    # Verify vutto_app cannot mutate or delete audit_logs
    with pytest.raises(ProgrammingError):
        app_session.execute(text("DELETE FROM public.audit_logs"))
    app_session.rollback()
    with pytest.raises(ProgrammingError):
        app_session.execute(text("UPDATE public.audit_logs SET reason = 'tampered'"))
    app_session.rollback()


def test_last_admin_self_lockout_and_concurrent_race_protection(
    app_engine: Engine,
    app_session: Session,
) -> None:
    password = "AdminRacePass!2026"
    # Isolate active admins for this test so count is deterministic
    app_session.execute(
        text("UPDATE public.users SET is_active = false WHERE role = 'ADMIN' AND is_active = true")
    )
    app_session.commit()

    admin1_id, admin1_un, _ = _seed_direct_user(app_session, role=UserRole.ADMIN, password=password)
    admin2_id, admin2_un, _ = _seed_direct_user(app_session, role=UserRole.ADMIN, password=password)
    client = _test_client(app_engine)
    admin1_tok = _login(client, admin1_un, password)
    admin2_tok = _login(client, admin2_un, password)

    # Self-lockout blocked even while 2 active admins exist
    self_resp = client.patch(
        f"/api/v1/users/{admin1_id}",
        headers=_auth_header(admin1_tok),
        json={"is_active": False, "reason": "Self deactivation attempt"},
    )
    assert self_resp.status_code == 409

    # Concurrent cross-deactivation between the ONLY 2 active admins:
    # Locking ORDER BY id FOR UPDATE ensures exactly 1 commits and 1 fails (never 0 admins!)
    barrier = threading.Barrier(2)
    factory = sessionmaker(
        bind=app_engine, autoflush=False, autocommit=False, expire_on_commit=False
    )

    def _attempt_deactivate(actor_id: uuid.UUID, target_id: uuid.UUID) -> str:
        s = factory()
        try:
            actor = s.get(User, actor_id)
            assert actor is not None
            barrier.wait(timeout=5)
            UserService.update_user_lifecycle(
                s,
                target_user_id=target_id,
                payload=UserUpdateRequest(is_active=False, reason="Concurrent offboarding"),
                actor=actor,
            )
            return "COMMITTED"
        except AdminSafetyError:
            s.rollback()
            return "BLOCKED_LAST_ADMIN"
        except UnauthorizedActorError:
            s.rollback()
            return "BLOCKED_UNAUTHORIZED_ACTOR"
        finally:
            s.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_attempt_deactivate, admin1_id, admin2_id)
        f2 = pool.submit(_attempt_deactivate, admin2_id, admin1_id)
        outcomes = sorted([f1.result(), f2.result()])

    assert outcomes in (
        ["BLOCKED_LAST_ADMIN", "COMMITTED"],
        ["BLOCKED_UNAUTHORIZED_ACTOR", "COMMITTED"],
    )

    active_admins = list(
        app_session.execute(
            text("SELECT id FROM public.users WHERE role = 'ADMIN' AND is_active = true")
        ).fetchall()
    )
    assert len(active_admins) == 1
    survivor_id = active_admins[0][0]
    survivor_tok = admin1_tok if survivor_id == admin1_id else admin2_tok

    # Last active admin cannot demote themselves either, nor can a newly promoted service call
    assert (
        client.patch(
            f"/api/v1/users/{survivor_id}",
            headers=_auth_header(survivor_tok),
            json={"role": "ANALYST", "reason": "Self demote"},
        ).status_code
        == 409
    )

    # Also test create_user duplicate via service layer directly for completeness
    survivor_user = app_session.get(User, survivor_id)
    assert survivor_user is not None
    created = UserService.create_user(
        app_session,
        payload=UserCreateRequest(
            username=f"svc_user_{_tag()}",
            email=f"svc_user_{_tag()}@example.test",
            password="ServicePass!2026",
            role=UserRole.ANALYST,
        ),
        actor=survivor_user,
    )
    assert created.role == "ANALYST"


def test_actor_toctou_rejected_when_demoted_or_deactivated_before_lock(
    app_engine: Engine,
    app_session: Session,
) -> None:
    """Actor re-verification under FOR UPDATE rejects actors demoted/deactivated after auth."""
    admin_a_id, _, _ = _seed_direct_user(app_session, role=UserRole.ADMIN)
    admin_b_id, _, _ = _seed_direct_user(app_session, role=UserRole.ADMIN)
    target_id, _, _ = _seed_direct_user(app_session, role=UserRole.READ_ONLY)

    factory = sessionmaker(
        bind=app_engine, autoflush=False, autocommit=False, expire_on_commit=False
    )
    s_stale = factory()
    s_other = factory()
    try:
        # 1. Request A resolves actor_b as active ADMIN before lock acquisition
        stale_actor_b = s_stale.get(User, admin_b_id)
        assert stale_actor_b is not None
        assert stale_actor_b.role == "ADMIN"

        # 2. Competing admin_a demotes admin_b to ANALYST and commits before Request A locks
        actor_a = s_other.get(User, admin_a_id)
        assert actor_a is not None
        UserService.update_user_lifecycle(
            s_other,
            target_user_id=admin_b_id,
            payload=UserUpdateRequest(role=UserRole.ANALYST, reason="Demoted mid-flight"),
            actor=actor_a,
        )

        # 3. Stale actor_b fails locked re-verification inside update_user_lifecycle
        with pytest.raises(UnauthorizedActorError):
            UserService.update_user_lifecycle(
                s_stale,
                target_user_id=target_id,
                payload=UserUpdateRequest(role=UserRole.ANALYST, reason="Should fail TOCTOU"),
                actor=stale_actor_b,
            )
    finally:
        s_stale.close()
        s_other.close()

    app_session.expire_all()
    target_row = app_session.get(User, target_id)
    assert target_row is not None
    assert target_row.role == "READ_ONLY"
    audit_count = app_session.execute(
        text("SELECT COUNT(*) FROM public.audit_logs WHERE entity_id = :eid"),
        {"eid": target_id},
    ).scalar_one()
    assert audit_count == 0


def test_create_user_actor_toctou_rejected_when_demoted_or_deactivated_before_lock(
    app_engine: Engine,
    app_session: Session,
) -> None:
    """UserService.create_user revalidates locked actor and rejects demoted/inactive admins."""
    super_admin_id, _, _ = _seed_direct_user(app_session, role=UserRole.ADMIN)
    demoted_admin_id, _, _ = _seed_direct_user(app_session, role=UserRole.ADMIN)
    deactivated_admin_id, _, _ = _seed_direct_user(app_session, role=UserRole.ADMIN)

    factory = sessionmaker(
        bind=app_engine, autoflush=False, autocommit=False, expire_on_commit=False
    )
    s_stale_demoted = factory()
    s_stale_deactivated = factory()
    s_other = factory()
    blocked_username_1 = f"toctou_blocked_1_{_tag()}"
    blocked_username_2 = f"toctou_blocked_2_{_tag()}"
    try:
        stale_demoted = s_stale_demoted.get(User, demoted_admin_id)
        stale_deactivated = s_stale_deactivated.get(User, deactivated_admin_id)
        super_admin = s_other.get(User, super_admin_id)
        assert stale_demoted is not None
        assert stale_deactivated is not None
        assert super_admin is not None

        # Competing admin demotes one actor and deactivates the other before create_user locks
        UserService.update_user_lifecycle(
            s_other,
            target_user_id=demoted_admin_id,
            payload=UserUpdateRequest(role=UserRole.ANALYST, reason="Demoted mid-flight"),
            actor=super_admin,
        )
        UserService.update_user_lifecycle(
            s_other,
            target_user_id=deactivated_admin_id,
            payload=UserUpdateRequest(is_active=False, reason="Deactivated mid-flight"),
            actor=super_admin,
        )

        # Both stale actors fail locked FOR SHARE revalidation inside create_user
        with pytest.raises(UnauthorizedActorError):
            UserService.create_user(
                s_stale_demoted,
                payload=UserCreateRequest(
                    username=blocked_username_1,
                    email=f"{blocked_username_1}@example.test",
                    password="BlockedPass!2026",
                    role=UserRole.READ_ONLY,
                ),
                actor=stale_demoted,
            )

        with pytest.raises(UnauthorizedActorError):
            UserService.create_user(
                s_stale_deactivated,
                payload=UserCreateRequest(
                    username=blocked_username_2,
                    email=f"{blocked_username_2}@example.test",
                    password="BlockedPass!2026",
                    role=UserRole.READ_ONLY,
                ),
                actor=stale_deactivated,
            )
    finally:
        s_stale_demoted.close()
        s_stale_deactivated.close()
        s_other.close()

    # Neither users nor USER_CREATED audit rows were persisted
    for uname in (blocked_username_1, blocked_username_2):
        assert (
            app_session.execute(
                text("SELECT COUNT(*) FROM public.users WHERE username = :un"),
                {"un": uname},
            ).scalar_one()
            == 0
        )
    actor_audit_count = app_session.execute(
        text(
            "SELECT COUNT(*) FROM public.audit_logs "
            "WHERE action = 'USER_CREATED' AND actor_user_id IN (:a1, :a2)"
        ),
        {"a1": demoted_admin_id, "a2": deactivated_admin_id},
    ).scalar_one()
    assert actor_audit_count == 0


def test_audit_sanitizer_jsonb_tuple_and_unsupported_object_persistence(
    app_session: Session,
) -> None:
    """Verify sanitized tuples persist as JSONB arrays and non-JSON leaves fail loudly."""
    actor_id, _, _ = _seed_direct_user(app_session, role=UserRole.ADMIN)
    actor = app_session.get(User, actor_id)
    assert actor is not None

    entity_ok = uuid.uuid4()
    AuditService.record_event(
        app_session,
        actor=actor,
        action="TEST_JSONB_TUPLE",
        entity_type="test_entity",
        entity_id=entity_ok,
        reason="Sanitizer JSONB verification",
        after_state={
            "tags": ["a", {"nested_tuple": (1, 2, {"safe": True})}],
            "token_count": 4,
        },
    )
    app_session.commit()

    persisted = app_session.execute(
        text("SELECT after_state FROM public.audit_logs WHERE entity_id = :eid"),
        {"eid": entity_ok},
    ).scalar_one()
    assert persisted == {
        "tags": ["a", {"nested_tuple": [1, 2, {"safe": True}]}],
        "token_count": 4,
    }

    # Unsupported non-JSON leaf object fails at persistence rather than silently stringifying
    entity_bad = uuid.uuid4()

    class _OpaqueObj:
        pass

    with pytest.raises((StatementError, TypeError)):
        AuditService.record_event(
            app_session,
            actor=actor,
            action="TEST_BAD_JSON",
            entity_type="test_entity",
            entity_id=entity_bad,
            reason="Should fail JSON serialization",
            after_state={"opaque": _OpaqueObj()},
        )
    app_session.rollback()

    assert (
        app_session.execute(
            text("SELECT COUNT(*) FROM public.audit_logs WHERE entity_id = :eid"),
            {"eid": entity_bad},
        ).scalar_one()
        == 0
    )
