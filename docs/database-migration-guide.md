# Database Migration Guide

## Supported database

PostgreSQL 15+ (tested with PostgreSQL 18 for migration `0023`).

## Migration chain

Migrations run from `0001_initial` through `0023_project_monitoring`. C11 introduced no schema changes.

## Commands

```powershell
cd backend
python -m alembic current
python -m alembic upgrade head
python -m alembic downgrade -1
```

## Validation performed

- Migration chain through `0023_project_monitoring` executed successfully against a temporary PostgreSQL 18 cluster.
- Application test suite passes against the migrated schema.
- No destructive reset or drop was performed on development data.

## Rules

- Migrations are additive.
- Never reset or drop a real development database.
- Back up PostgreSQL before production migrations.
- Verify `alembic current` and application startup after upgrade.