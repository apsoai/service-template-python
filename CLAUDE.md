# CLAUDE.md

Read `AGENTS.md` at the repository root. It holds the full operating contract for this Python Apso service.

Key rules:

- **Do not edit `app/autogen/`.** When `entities` is non-empty, `apso generate` overwrites generated files and removes stale files under `app/autogen/` that carry `"Generated with Apso"`. Empty `entities` skips stale cleanup. Put product code in `app/extensions/`.
- **`.apsorc` is the source of truth.** Change `.apsorc` and run `apso generate` instead of hand-writing models, routers, schemas, services, or migrations.
- **Keep `scopeBy` accurate.** Generated routes enforce `scopeBy`; custom code in `app/extensions/` is tracked in open `apsoai/cli#156` and must enforce tenant access explicitly.

Full rules: <https://docs.apso.ai/agents/rules>

When the Apso MCP server is connected, read `apso://current-schema` and `apso://schema-guide` before you propose schema changes, and prefer its tools over shell commands.
