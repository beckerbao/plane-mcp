# Plane MCP Toolkit

Browse Plane work items through MCP or the CLI and optionally synchronize
a Markdown delivery plan. The repository includes a synthetic example for
offline testing.

## Quick start (offline)

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
PLANE_MOCK_MODE=true .venv/bin/python -m tools.plane.cli status
PLANE_MOCK_MODE=true .venv/bin/python -m tools.plane.cli parse
```

For an MCP client use `mcp_config.snippet.json`, replacing both absolute paths.
The config has mock mode enabled so it won't touch Plane. To connect to a real
project, copy `.env.example` to `.env`, supply the host, workspace, project ID and
token, and remove the mock override from the client config. Never add the token
to Git. Test status and listing first. Update, comment and sync operations can
change real Plane data in live mode. To parse/sync an actual plan, set
`DELIVERY_PLAN_PATH` to its absolute path. Do not sync the synthetic example to a
real workspace.

Keep credentials, issue exports, generated mappings and task logs out of Git.
Use the optional Modules and Cycles tables to define those records explicitly;
the toolkit does not create fallback project schedules.
