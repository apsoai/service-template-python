# AGENTS.md

Guidance for AI coding agents working in this repository.

This is an **Apso** service: a FastAPI + SQLAlchemy backend generated from a declarative schema.
The full rules are at <https://docs.apso.ai/agents/rules>. The essentials are below. Read them
before writing any backend code.

## The contract

`.apsorc` at the project root is the source of truth for entities, fields, relationships, auth,
tenant scope, and indexes. To change the backend, change `.apsorc` and regenerate. Do not
hand-write what the generator produces.

## Hard rules

1. **Never edit anything under `app/autogen/`.** It is overwritten on every
   `apso generate`. Models, routers, schemas, and services all live there.
2. **Put product code in `app/extensions/`.**
3. **Define each relationship exactly once** in the top-level `relationships` array. Apso
   generates the inverse side; defining both produces duplicate properties. Use
   `"bi_directional": true` if you need the inverse.
4. **Never invent `.apsorc` syntax.** Every valid key is documented at the link above. If a key
   is not documented, it does not exist, so say so instead of guessing.
5. **Scope tenant-owned entities with `scopeBy`.** Generated services
   enforce `scopeBy` when auth is configured: every generated query is scoped to the caller's
   tenant and creates set the tenant for you (CLI 0.57.0 or later). Code in `app/extensions/`
   that queries the database itself is not scoped for you, so it checks tenant access by hand
   and the pull request says so. Say out loud which entities are intentionally global.
6. **State destructive migration and deployment risk before acting.** `apso deploy` pushes code
   and runs migrations against a real database.

## The loop

```bash
# edit .apsorc
apso schema validate
apso generate            # writes app/autogen/
apso doctor
```

Database and runtime:

```bash
apso migrate             # writes the migration and tests it on a local copy of the database
alembic upgrade head     # applies it to your local database
apso dev                 # local dev server
apso dev --docker        # the docker compose stack
apso deploy              # pushes code and applies migrations to the deployed database
```

Alembic runs the migrations; generated versions land under `alembic/versions/`. Locally you apply
them with `alembic upgrade head`. `apso deploy` applies them to the deployed database.

## Layout

```
app/
  autogen/            GENERATED, never edit
    models/  routers/  schemas/  services/
  extensions/
    middleware/
  main.py
alembic/
.apsorc               the schema contract
```

`rootFolder` is `app` and `autogenFolder` is `autogen` in this template.

## Overriding a generated route

`"http": false` on an entity does nothing in this template. It does not suppress the
router. FastAPI matches routes in registration order, so to override a generated route, register
your own `APIRouter` before `autogen_router` in `app/main.py`.

## Traps

- `enum` fields require a `values` array.
- Entity names that derive to SQL reserved words (`Order`, then `order`) need an explicit
  `"table"` value on the entity.
- Index every `ManyToOne` you intend to filter by: `"index": true` on the relationship.
- Entity names are PascalCase and singular in `.apsorc` (`ProjectMember`); generated Python module
  filenames are lowercased. Do not rename the generated files.

## MCP

If the Apso MCP server is connected (`apso mcp serve`), prefer its tools over shelling out:
`design_schema`, `validate_schema`, `scaffold_api`, `setup_auth`, `start_dev_server`,
`deploy_api`, `diagnose` and `report_issue`. It also registers granular schema tools such as
`get_schema`, `add_entity` and `add_field`. Read `apso://current-schema` before proposing changes.

## Before you finish

Validate passes, the app imports and starts, `apso doctor` is clean, one real product workflow was
exercised end to end, every tenant-owned entity is scoped, and nothing under `app/autogen/` was
modified.
