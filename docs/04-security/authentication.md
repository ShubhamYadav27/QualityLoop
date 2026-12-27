# Authentication Architecture

Verified in [app/core/security.py](../../app/core/security.py), [app/services/auth_service.py](../../app/services/auth_service.py), [app/core/config.py](../../app/core/config.py), and [tests/unit/test_security.py](../../tests/unit/test_security.py).

## 1. Password Security (`IMPLEMENTED` / `TESTED`)

- **Algorithm**: Argon2id via `argon2.PasswordHasher(type=Type.ID)`.
- **Constant-Time Verification**: `verify_password()` delegates to `_PASSWORD_HASHER.verify()` and catches `(VerifyMismatchError, InvalidHashError, VerificationError)` returning `False` without crashing on malformed hashes (`TESTED`).
- **Timing Mitigation**: Unknown-identifier logins invoke `verify_dummy_password(password)` against an initialized Argon2id dummy hash (`_DUMMY_PASSWORD_HASH`) to reduce user-enumeration timing leakage (`IMPLEMENTED` / `TESTED`).
- **Identifier Normalization**: `normalize_identifier(value)` (`strip().lower()`) is applied identically on user creation (`UserCreateRequest`) and login (`LoginRequest`, `authenticate_user`).
- **Password Policy (`validate_password_policy`)**: `12`–`128` characters, no `\x00` null bytes, must include uppercase, lowercase, digit, and non-whitespace special symbol (`TESTED`).
- **Credential Hygiene**: `UserResponse` and `AuthenticatedUserResponse` omit `password_hash`, `_user_audit_snapshot` excludes `password_hash`, and `AuditService` rejects credential keys.

## 2. HS256 JWT Issuance & Strict Verification (`IMPLEMENTED` / `TESTED`)

- **Configuration Guards**: `Settings.jwt_algorithm` is typed `Literal["HS256"]`; `Settings.jwt_secret_key` requires `>= 32` characters (`staging`/`production` reject known placeholder substrings). Expiration defaults to `30` minutes (`5..1440`).
- **Algorithm Pinning**: `decode_access_token()` passes `algorithms=[settings.jwt_algorithm]` (`["HS256"]`), preventing `alg=none` or RS/HS algorithm confusion.
- **Required Claims Validation**:
  - Signature (`verify_signature=True`)
  - Expiration (`exp`, `verify_exp=True`)
  - Issued-at (`iat`) and Not-before (`nbf`, `verify_nbf=True`)
  - Issuer (`iss == settings.jwt_issuer`, `verify_iss=True`)
  - Audience (`aud == settings.jwt_audience`, `verify_aud=True`)
  - Subject (`sub`): non-empty string parseable as valid `uuid.UUID`
  - Token Type (`token_type == "access"`)
  - Timestamp type guard rejecting boolean or non-finite numeric claims (`TESTED` in `test_jwt_rejects_boolean_timestamp_claims`).

## 3. Database-Backed Session Resolution (`get_current_user`)

Every authenticated endpoint depends on `get_current_user` ([app/api/dependencies.py](../../app/api/dependencies.py#L22-L62)):
1. Extracts `Bearer` token (`401` if missing/blank/wrong scheme).
2. Validates JWT via `decode_access_token()` (`401` on `InvalidTokenError`).
3. Queries `public.users WHERE id = claims.sub` (`401` if deleted/non-existent).
4. Verifies `user.is_active` (`403` if deactivated—stale JWTs issued before deactivation are rejected immediately, `TESTED`).
