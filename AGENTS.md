# AGENTS.md

Operating contract for AI coding agents in this repository.

This repository is an **Apso** service: a FastAPI + SQLAlchemy CRUD data application generated from a declarative schema. Put domain rules in the calling BFF, or explicitly inside `app/extensions/` when a service adds custom handlers. Read the full rules at <https://docs.apso.ai/agents/rules> before you change backend code.

## The contract

`.apsorc` at the repository root is the source of truth for entities, fields, relationships, auth, tenant scope, and indexes. Edit `.apsorc` only for schema changes, then run `apso generate`. Do not hand-write models, routers, schemas, services, or migrations that the generator produces.

## Hard rules

1. **Do not edit files under `app/autogen/`.** Models, routers, schemas, and services live there. When `entities` is non-empty, `apso generate` overwrites generated files and removes stale files under `app/autogen/` that carry the `"Generated with Apso"` header. Files without that header stay on disk. An empty `entities` list skips stale cleanup.
2. **Put product code in `app/extensions/`.** `apso generate` preserves `app/extensions/`.
3. **Define each relationship once** in the top-level `relationships` array. `OneToMany` and `ManyToOne` are bidirectional by default. Set `"bi_directional": false` on `ManyToOne` only to keep a foreign-key-only unidirectional relationship. Keep self-referencing relationships unidirectional.
4. **Do not invent `.apsorc` syntax.** Use only keys documented at <https://docs.apso.ai/agents/rules>. If a key is not documented, report that gap instead of guessing.
5. **Scope tenant-owned entities with `scopeBy`.** Python enforces `scopeBy` on generated routes (shipped in closed `apsoai/cli#153`):
   - Missing or invalid credentials return HTTP `401` before tenant checks.
   - Authenticated service callers with `service_id` (a valid API key) bypass tenant scoping independently of `bypassRoles`.
   - Authenticated users whose roles match configured `bypassRoles` bypass tenant scoping independently of `service_id`.
   - Authenticated callers without an exemption who lack required scope values return HTTP `403`.
   - Use the generated scope helpers in custom routes and extension queries (apsoai/cli#156). State which entities are intentionally global.
6. **Warn about destructive migration and deployment risk before you act.** Review generated migrations carefully before you run them against real data. `apso deploy` pushes code and applies migrations to the deployed database.

## Tenant scope in extensions

Use `Depends(scoped("Project"))` on custom routes for the scoped `Project` entity.
It calls `require_auth` and returns a `ScopedQuery` that applies the caller's tenant scope.
Apply the route's permission check as well.
Use `require_permission` on paths under the generated entity path, such as `/api/projects/report`.
For other paths, enforce the route's permission explicitly.

```python
from fastapi import APIRouter, Depends

from app.autogen.auth import ScopedQuery, scoped
from app.autogen.permissions import require_permission

router = APIRouter(prefix="/api/projects", dependencies=[Depends(require_permission)])


@router.get("/report")
async def project_report(projects: ScopedQuery = Depends(scoped("Project"))):
    return await projects.all()
```

For queries outside a route dependency, pass the authenticated context to
`ScopedQuery(db, auth, "Project")`. Use its `get`, `all`, and `count` methods for reads.
For writes, commit with `await projects.db.commit()` before the response.

## Command loop

Schema and code generation:

```bash
# Edit .apsorc first
apso schema validate
apso generate                  # Writes app/autogen/
apso doctor
```

Migrations, local run, and deployment:

```bash
apso migrate                   # Creates Alembic migrations and tests them in a sandbox
apso migrate sandbox --apply   # Updates the local snapshot only (not a production database)
alembic upgrade head           # Applies migrations to your local database
apso dev                       # Starts the local dev server (--docker, --build)
apso deploy                    # Pushes code and applies migrations (--env, --no-wait)
```

Generated Alembic versions land under `alembic/versions/`. `apso migrate` accepts `--baseline`, `--answer`, `--seed`, `--check`, `--accept-loss`, `--name`, `--skip-generate`, `--skip-verify`, and `--json`. Do not run `apso migrate sandbox --apply` expecting changes on a production database; it updates the local snapshot only.

## Layout

```text
app/
  autogen/            GENERATED, do not edit
    models/  routers/  schemas/  services/
  extensions/         Custom code and middleware (preserved)
    middleware/
  observability/      OpenTelemetry tracing setup
  database.py
  main.py
alembic/
  versions/           Generated Alembic migrations
scripts/
  secret-scan.sh
.apsorc               Schema contract
```

In this template, `.apsorc` sets `"rootFolder": "app"` and `"autogenFolder": "autogen"`.

## Overriding a generated route

The Python generator ignores `"http": false` on an entity. It does not suppress the generated router.

To override a generated route, register a custom `APIRouter` from `app/extensions/` before `app.include_router(autogen_router)` in `app/main.py`:

```python
from app.autogen import autogen_router  # noqa: E402

app.include_router(my_custom_router)
app.include_router(autogen_router)
```

**Protect each custom route.** Use the scope and permission checks from the section above. Earlier registration overrides matching paths and methods. Other generated endpoints stay reachable.

## Traps

- **`enum` fields require `"values"`.** Supply a non-empty `"values"` array for every `enum` field.
- **SQL reserved words need `"table"`.** Set an explicit `"table"` name on an entity when its derived snake_case name is a SQL reserved word (for example, `Order` derives to `order`).
- **Foreign key indexes are explicit.** Set `"index": true` on a `ManyToOne` relationship to create a foreign key index. DDL does not index `ManyToOne` columns automatically.
- **Use singular `PascalCase` entity names.** Name entities like `ProjectMember` in `.apsorc`. The Python generator lowercases module filenames under `app/autogen/models/`, `app/autogen/routers/`, `app/autogen/services/`, and `app/autogen/schemas/`. Do not rename generated files.

## MCP

When the Apso MCP server is connected (`apso mcp serve`), prefer its tools over shell commands:

- Tools: `design_schema`, `validate_schema`, `scaffold_api`, `setup_auth`, `start_dev_server`, `deploy_api`, `diagnose`, `report_issue`.
- Resources: read `apso://current-schema` before you propose changes, and read `apso://schema-guide` for schema conventions.

## Before you finish

- `apso schema validate` passes.
- The app imports and starts cleanly.
- `apso doctor` passes.
- One real product workflow passes end to end.
- Every tenant-owned entity sets `scopeBy`. Custom handlers in `app/extensions/` use the scope helper and their permission check.
- No files under `app/autogen/` have manual edits.

## Drift ownership

Verified against apsoai/cli v1.4.0 on 2026-12-19.
The scope helper examples use CLI commit `f0b4d35`.

Update `AGENTS.md`, `CLAUDE.md`, `.github/copilot-instructions.md`, and `tests/test_agent_guidance.py` together when `apsoai/cli` changes Python commands, MCP tools, or guard behavior.
