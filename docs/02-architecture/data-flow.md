# Key Runtime & Database Data Flows

## 1. Authentication & Authorization Flow (`IMPLEMENTED`)

```mermaid
flowchart TD
    Req["Incoming Request"] --> HasHeader{"Bearer header present?"}
    HasHeader -- "No" --> E401A["401 Unauthorized"]
    HasHeader -- "Yes" --> VerifyJWT["PyJWT decode HS256 (require exp/iat/nbf/iss/aud/sub/token_type=access)"]
    VerifyJWT -- "InvalidTokenError" --> E401B["401 Unauthorized"]
    VerifyJWT -- "Valid Claims" --> LookupDB["SELECT User WHERE id = claims.sub"]
    LookupDB -- "Not found" --> E401C["401 Unauthorized"]
    LookupDB -- "is_active = false" --> E403A["403 Forbidden"]
    LookupDB -- "Active User" --> RoleCheck{"require_roles(allowed)?"}
    RoleCheck -- "Role not in allowed" --> E403B["403 Forbidden"]
    RoleCheck -- "Authorized" --> RouteHandler["Execute Router + Service"]
```

## 2. Audit Event Transaction Flow (`IMPLEMENTED`)

```mermaid
sequenceDiagram
    participant Svc as Business Service
    participant DB as PostgreSQL Transaction
    participant Aud as AuditService.record_event

    Svc->>DB: Lock actor row FOR SHARE & verify active/role
    Svc->>DB: Mutate domain table(s) + db.flush()
    Svc->>Aud: record_event(db, actor, action, entity_type, entity_id, before, after)
    Aud->>Aud: _sanitize_audit_payload (recursive secret key check)
    Aud->>DB: db.add(AuditLog) + db.flush() (does NOT commit)
    alt Validation / DB Constraint / Deadlock Error
        Svc->>DB: db.rollback() -> Entity & AuditLog both rolled back
    else Success
        Svc->>DB: db.commit() -> Entity & AuditLog persisted atomically
    end
```

## 3. Vehicle Registration Assignment / Replacement Flow (`IMPLEMENTED`)

Verified in [app/services/vehicle_service.py](../../app/services/vehicle_service.py):

```mermaid
sequenceDiagram
    participant R as POST /api/v1/vehicles/{id}/registrations
    participant VS as VehicleService
    participant PG as PostgreSQL 16 (vutto_app)

    R->>VS: assign_or_replace_registration(db, vehicle_id, payload, actor)
    VS->>PG: SELECT users WHERE id = actor.id FOR SHARE (verify ADMIN/ANALYST + active)
    VS->>PG: SELECT vehicles WHERE id = vehicle_id FOR UPDATE (404 if missing)
    VS->>PG: SELECT vehicle_registration_history WHERE vehicle_id AND is_current = true
    VS->>VS: parse_registration_no() -> check no-op same-plate conflict (409 rollback)
    alt Active registration exists
        VS->>PG: SELECT GREATEST(clock_timestamp(), active.effective_from + 1us)
        VS->>PG: UPDATE active row SET is_current=false, effective_to=ts + flush()
        Note over PG: Trigger trg_vehicle_registration_history_guard_update validates closed fields
    else Initial registration
        VS->>PG: SELECT clock_timestamp()
    end
    VS->>PG: INSERT new active VehicleRegistrationHistory + UPDATE vehicles cache + flush()
    Note over PG: Trigger trg_vehicle_registration_history_guard_insert enforces is_current=true, effective_to=NULL
    VS->>PG: AuditService.record_event(...) + COMMIT (maps active-plate 23505 / 40P01 -> 409)
```

## 4. Versioned Source Correction Flow (`DATABASE-ENFORCED` via `public.correct_*`)

Verified in [0002](../../migrations/versions/0002_milestone1_dbre_invariants.py), [0004](../../migrations/versions/0004_milestone3_integrity_hardening.py), and [0005](../../migrations/versions/0005_m4_traceability_hardening.py):

```mermaid
sequenceDiagram
    participant Caller as Authorized Caller (or future M4 Service)
    participant Fn as SECURITY DEFINER public.correct_warranty_claim
    participant PG as PostgreSQL Tables & Triggers

    Caller->>Fn: SELECT public.correct_warranty_claim(claim_id, actor_id, reason, ...)
    Fn->>PG: Verify non-blank reason (22023) & SELECT users FOR SHARE (ADMIN/ANALYST, active -> 42501)
    Fn->>PG: Lock vehicles (old_vid, new_vid ORDER BY id) FOR UPDATE
    Fn->>PG: Lock warranty_claims WHERE id = claim_id FOR UPDATE (check is_current -> P0003)
    Fn->>Fn: Validate OPEN -> UNDER_REVIEW -> CLOSED state machine (23514)
    Fn->>PG: Check no claim_attribution_assessments on logical_claim_id if vehicle changes (23514)
    Fn->>PG: Lock refurb_records FOR SHARE -> verify exists (23503), current, same-vehicle (23514)
    Fn->>PG: Compute monotonic timestamp > MAX(source_cutoff_at)
    Fn->>PG: UPDATE old row is_current=false, superseded_by_id=v_new, superseded_at=v_now
    Fn->>PG: INSERT v_new row (record_version + 1) -> BEFORE INSERT trigger runs
    Fn->>PG: INSERT atomic audit_logs row (WARRANTY_CLAIM_CORRECTED with before/after states)
    Note over PG: At COMMIT, DEFERRABLE fk_*_superseded_by_same_logical & AFTER UPDATE chain triggers verify consistency
    Fn-->>Caller: Return v_new_id
```
