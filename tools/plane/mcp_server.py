# -*- coding: utf-8 -*-
"""
Plane Model Context Protocol (MCP) Server
=========================================
Stdio JSON-RPC 2.0 server for MCP clients.
Allows AI coding agents to interact natively with Plane.
"""

import sys
from pathlib import Path
root_dir = str(Path(__file__).resolve().parent.parent.parent)
if root_dir not in sys.path:
    sys.path.insert(0, root_dir)


import sys
import json
import logging
from typing import Dict, Any, List

from tools.plane.client import get_plane_client, MockPlaneClient
from tools.plane.config import config
from tools.plane.parser import parse_delivery_plan
from tools.plane.sync import SyncEngine
from tools.plane.task_logger import scaffold_task_log, push_log_to_plane_comment

# Configure logging to stderr (stdout is reserved for JSON-RPC messages)
logging.basicConfig(level=logging.INFO, format="[Plane-MCP] %(asctime)s - %(levelname)s - %(message)s", stream=sys.stderr)

TOOLS_DEFINITIONS = [
    {
        "name": "plane_status",
        "description": "Check connection status, workspace info, project settings, and issue counts for Plane.",
        "inputSchema": {
            "type": "object",
            "properties": {},
            "additionalProperties": False
        }
    },
    {
        "name": "plane_parse_delivery_plan",
        "description": "Parse the configured Markdown delivery plan and summarize epics, tasks, modules, and cycles.",
        "inputSchema": {
            "type": "object",
            "properties": {},
            "additionalProperties": False
        }
    },
    {
        "name": "plane_sync_delivery_plan",
        "description": "Synchronize all modules, cycles, labels, epics, and tasks from markdown delivery plan to Plane.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "dry_run": {
                    "type": "boolean",
                    "description": "If true, simulates the sync without modifying Plane (default false)."
                }
            },
            "additionalProperties": False
        }
    },
    {
        "name": "plane_list_issues",
        "description": "Query and filter issues/tasks in Plane by cycle, module, state, entity, or search keyword.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "cycle": {"type": "string", "description": "Filter by Cycle name, e.g. 'Cycle 01'"},
                "module": {"type": "string", "description": "Filter by Module ID, e.g. 'MOD-01', 'MOD-03'"},
                "state": {"type": "string", "description": "Filter by State name: 'Todo', 'In Progress', 'Done', 'Blocked', 'In Review'"},
                "entity": {"type": "string", "description": "Filter by an entity label value"},
                "category": {"type": "string", "description": "Filter by a category value"},
                "search": {"type": "string", "description": "Keyword to search in task name or ID"},
                "limit": {"type": "integer", "description": "Maximum number of issues to return (default 30)"}
            },
            "additionalProperties": False
        }
    },
    {
        "name": "plane_get_issue",
        "description": "Get detailed attributes, DoD, dates, parent epic, and assignee of a specific task in Plane.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "task_id": {
                    "type": "string",
                    "description": "Work Item ID (e.g. 'TASK-DEMO-001') or Plane issue UUID"
                }
            },
            "required": ["task_id"],
            "additionalProperties": False
        }
    },
    {
        "name": "plane_update_issue",
        "description": "Update an issue's status, priority, or append a progress comment note in Plane.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "task_id": {"type": "string", "description": "Work Item ID or Plane issue UUID"},
                "state": {"type": "string", "description": "New state: 'Todo', 'In Progress', 'Done', 'Blocked'"},
                "priority": {"type": "string", "enum": ["urgent", "high", "medium", "low", "none"], "description": "Priority level"},
                "note": {"type": "string", "description": "Progress note or comment to attach to issue"}
            },
            "required": ["task_id"],
            "additionalProperties": False
        }
    },
    {
        "name": "plane_add_comment",
        "description": "Add an activity or progress update comment to an issue in Plane.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "task_id": {"type": "string", "description": "Work Item ID or Plane issue UUID"},
                "comment": {"type": "string", "description": "Comment text or HTML to add"}
            },
            "required": ["task_id", "comment"],
            "additionalProperties": False
        }
    }
]

def handle_tool_call(name: str, arguments: Dict[str, Any]) -> str:
    client = get_plane_client()

    if name == "plane_status":
        mode = "MOCK (Offline Mode)" if isinstance(client, MockPlaneClient) else "LIVE (Connected to Plane API)"
        ws = client.get_workspace()
        states = client.get_states()
        issues = client.get_issues()
        from collections import Counter
        counts = dict(Counter(i.state_name for i in issues))

        return json.dumps({
            "mode": mode,
            "base_url": config.base_url,
            "workspace_slug": config.workspace_slug,
            "workspace_name": ws.get("name", "N/A"),
            "project_id": config.project_id,
            "states": [s.name for s in states],
            "total_issues": len(issues),
            "counts": counts
        }, indent=2, ensure_ascii=False)

    elif name == "plane_parse_delivery_plan":
        parsed = parse_delivery_plan()
        return json.dumps(parsed["stats"], indent=2, ensure_ascii=False)

    elif name == "plane_sync_delivery_plan":
        dry_run = arguments.get("dry_run", False)
        engine = SyncEngine(client)
        res = engine.sync_all(dry_run=dry_run)
        return json.dumps(res, indent=2, ensure_ascii=False)

    elif name == "plane_list_issues":
        issues = client.get_issues()
        cycle_f = arguments.get("cycle")
        module_f = arguments.get("module")
        state_f = arguments.get("state")
        entity_f = arguments.get("entity")
        category_f = arguments.get("category")
        search_f = arguments.get("search")
        limit = arguments.get("limit", 30)

        filtered = []
        for i in issues:
            cf = i.custom_fields
            if cycle_f and cycle_f.lower() not in cf.get("cycle", "").lower():
                continue
            if module_f and module_f.lower() not in cf.get("module", "").lower():
                continue
            if state_f and state_f.lower() != i.state_name.lower():
                continue
            if entity_f:
                assignee = cf.get("assignee", "")
                lbls = " ".join(i.labels)
                if entity_f.lower() not in assignee.lower() and f"entity:{entity_f.lower()}" not in lbls.lower():
                    continue
            if category_f and category_f.lower() not in cf.get("category", "").lower():
                continue
            if search_f:
                s = search_f.lower()
                if s not in i.name.lower() and s not in cf.get("work_item_id", "").lower():
                    continue

            filtered.append({
                "work_item_id": cf.get("work_item_id", i.id),
                "title": i.name,
                "state": i.state_name,
                "priority": i.priority,
                "category": cf.get("category", "N/A"),
                "module": cf.get("module", "N/A"),
                "cycle": cf.get("cycle", "N/A"),
                "assignee": cf.get("assignee", "N/A"),
                "due_date": i.target_date or "N/A"
            })

        return json.dumps({
            "total_matches": len(filtered),
            "showing": min(len(filtered), limit),
            "issues": filtered[:limit]
        }, indent=2, ensure_ascii=False)

    elif name == "plane_get_issue":
        task_id = arguments["task_id"]
        issue = client.get_issue(task_id)
        if not issue:
            return json.dumps({"error": f"Task '{task_id}' not found in Plane."})

        cf = issue.custom_fields
        return json.dumps({
            "work_item_id": cf.get("work_item_id", issue.id),
            "plane_id": issue.id,
            "title": issue.name,
            "type": cf.get("item_type", "Task"),
            "parent_epic": cf.get("parent_epic", "None"),
            "state": issue.state_name,
            "priority": issue.priority,
            "category": cf.get("category", "N/A"),
            "assignee": cf.get("assignee", "N/A"),
            "module": cf.get("module", "N/A"),
            "cycle": cf.get("cycle", "N/A"),
            "due_date": issue.target_date or "N/A",
            "session_date": cf.get("session_date"),
            "session_slot": cf.get("session_slot"),
            "venue": cf.get("venue"),
            "definition_of_done": cf.get("dod", "N/A"),
        }, indent=2, ensure_ascii=False)

    elif name == "plane_update_issue":
        task_id = arguments["task_id"]
        issue = client.get_issue(task_id)
        if not issue:
            return json.dumps({"error": f"Task '{task_id}' not found."})

        updates = {}
        if "state" in arguments:
            states = {s.name.lower(): s for s in client.get_states()}
            st = states.get(arguments["state"].lower())
            if st:
                updates["state_id"] = st.id
                updates["state_name"] = st.name
            else:
                return json.dumps({"error": f"Invalid state '{arguments['state']}'."})

        if "priority" in arguments:
            updates["priority"] = arguments["priority"].lower()

        if updates:
            client.update_issue(issue.id, updates)

        if "note" in arguments:
            client.add_comment(issue.id, f"<p>{arguments['note']}</p>")

        return json.dumps({"success": True, "task_id": task_id, "updated": updates}, indent=2)

    elif name == "plane_add_comment":
        task_id = arguments["task_id"]
        comment = arguments["comment"]
        issue = client.get_issue(task_id)
        if not issue:
            return json.dumps({"error": f"Task '{task_id}' not found."})

        res = client.add_comment(issue.id, f"<p>{comment}</p>")
        return json.dumps({"success": True, "task_id": task_id, "comment_id": res.get("id")})

    else:
        return json.dumps({"error": f"Unknown tool '{name}'."})


def run_stdio_server():
    """Main JSON-RPC stdio loop."""
    logging.info("Starting Plane MCP Server...")
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError as e:
            logging.error(f"Invalid JSON received: {e}")
            continue

        req_id = req.get("id")
        method = req.get("method")
        params = req.get("params", {})

        if method == "initialize":
            resp = {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {
                        "tools": {}
                    },
                    "serverInfo": {
                        "name": "plane-tool",
                        "version": "1.0.0"
                    }
                }
            }
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()

        elif method == "notifications/initialized":
            pass

        elif method == "tools/list":
            resp = {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "tools": TOOLS_DEFINITIONS
                }
            }
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()

        elif method == "tools/call":
            tool_name = params.get("name")
            tool_args = params.get("arguments", {})
            try:
                result_text = handle_tool_call(tool_name, tool_args)
                resp = {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [
                            {
                                "type": "text",
                                "text": result_text
                            }
                        ]
                    }
                }
            except Exception as e:
                logging.exception(f"Error handling tool call {tool_name}")
                resp = {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "isError": True,
                    "result": {
                        "content": [
                            {
                                "type": "text",
                                "text": f"Error executing tool {tool_name}: {e}"
                            }
                        ]
                    }
                }
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()

        elif req_id is not None:
            # Unknown method with ID
            resp = {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {
                    "code": -32601,
                    "message": f"Method '{method}' not found"
                }
            }
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()

if __name__ == "__main__":
    run_stdio_server()
