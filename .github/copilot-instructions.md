# Copilot instructions

This repository is an **Apso** Python (FastAPI + SQLAlchemy) service. Generated backend code comes from `.apsorc` at the repository root.

Read `AGENTS.md` at the repository root for the full operating contract. Full rules: <https://docs.apso.ai/agents/rules>.

Key rules:

- **Do not edit `app/autogen/`.** When `entities` is non-empty, `apso generate` overwrites generated files and removes stale files carrying `"Generated with Apso"`. Empty `entities` skips stale cleanup. Put custom code in `app/extensions/`.
- **`.apsorc` is the source of truth** for entities, fields, relationships, auth, tenant scope, and indexes. Edit `.apsorc` and regenerate instead of hand-writing models, routers, schemas, services, or migrations.
- **Define each relationship once.** Use `"bi_directional": false` on `ManyToOne` only for unidirectional FK-only relations. Keep self-references unidirectional.
- **Do not invent `.apsorc` syntax.** Use only keys documented at <https://docs.apso.ai/agents/rules>.
- **Enforce `scopeBy`.** Generated routes enforce `scopeBy` (closed `apsoai/cli#153`). Custom routes and direct queries in `app/extensions/` remain uncovered (open `apsoai/cli#156`), so enforce tenant access explicitly there.

Command loop:

1. Edit `.apsorc`.
2. Run `apso schema validate`, `apso generate`, and `apso doctor`.
3. Run `apso migrate`, and use `apso migrate sandbox --apply` to update the local snapshot only.
4. Run `alembic upgrade head` for your local database, start the app with `apso dev`, and deploy with `apso deploy` after reviewing migration risk.
