# ADR-001: Modular Monolith with Synchronous SQLAlchemy & PostgreSQL 16

- **Status**: Documented from existing implementation (`M1`, commit `5a371d4`)

## Context
Vutto QualityLoop requires strict ACID transactions across versioned source tables, row-level locks (`FOR UPDATE` / `FOR SHARE`), database triggers, and atomic audit persistence.

## Decision
Adopt a **Modular Monolith** built with FastAPI, synchronous SQLAlchemy 2.x + `psycopg[binary]` (`autoflush=False, autocommit=False, expire_on_commit=False`), Alembic (`transaction_per_migration=True`), and PostgreSQL 16 as the sole authoritative persistence engine—explicitly excluding microservices, Redis, Celery, Kafka, or Kubernetes.

## Consequences
- **Positive**: Single transaction boundary across business writes and `AuditService.record_event`, trivial deterministic row locking (`SELECT ... FOR UPDATE`), zero distributed eventual-consistency bugs.
- **Trade-off**: All services scale as a single FastAPI deployable and share one synchronous connection pool.

## References
- [app/db/session.py](../../app/db/session.py), [app/main.py](../../app/main.py), [docker-compose.yml](../../docker-compose.yml)
