# -*- coding: utf-8 -*-
"""
Plane Integration Command Line Interface (CLI)
==============================================
CLI for browsing Plane work items and syncing Markdown delivery plans.
"""

import sys
from pathlib import Path
root_dir = str(Path(__file__).resolve().parent.parent.parent)
if root_dir not in sys.path:
    sys.path.insert(0, root_dir)


import sys
import json
import argparse
from typing import List, Optional

from tools.plane.config import config
from tools.plane.client import get_plane_client, PlaneClient, MockPlaneClient
from tools.plane.parser import parse_delivery_plan
from tools.plane.sync import SyncEngine
from tools.plane.task_logger import scaffold_task_log, push_log_to_plane_comment

def format_row(cols: List[str], widths: List[int]) -> str:
    parts = []
    for col, width in zip(cols, widths):
        s = str(col)
        if len(s) > width:
            s = s[:width - 3] + "..."
        parts.append(s.ljust(width))
    return " | ".join(parts)

def cmd_status(args):
    client = get_plane_client()
    mode = "MOCK (Offline)" if isinstance(client, MockPlaneClient) else "LIVE (Plane API)"
    print("=" * 65)
    print("✈️  PLANE INTEGRATION STATUS")
    print("=" * 65)
    print(f"Mode:            {mode}")
    print(f"Base URL:        {config.base_url}")
    print(f"Workspace Slug:  {config.workspace_slug}")
    print(f"Project ID:      {config.project_id}")

    try:
        ws = client.get_workspace()
        print(f"Workspace Name:  {ws.get('name', 'N/A')}")
        states = client.get_states()
        print(f"Configured States: {[s.name for s in states]}")
        issues = client.get_issues()
        print(f"Current Issues:  {len(issues)}")
        from collections import Counter
        counts = Counter(i.state_name for i in issues)
        summary_str = " | ".join(f"{cnt} {st}" for st, cnt in counts.most_common())
        print(f"Summary:         {summary_str if summary_str else 'No issues'}")
    except Exception as e:
        print(f"Error fetching status: {e}")
    print("=" * 65)

def cmd_parse(args):
    res = parse_delivery_plan()
    stats = res["stats"]
    print("=" * 65)
    print("📋 DELIVERY PLAN MARKDOWN PARSING SUMMARY")
    print("=" * 65)
    print(f"Total Work Items:  {stats['total_work_items']}")
    print(f"Epics:             {stats['total_epics']}")
    print(f"Tasks:             {stats['total_tasks']}")
    print(f"Unique Labels:     {stats['total_labels']}")
    print("\nCycles Breakdown:")
    for cyc, cnt in stats["by_cycle"].items():
        print(f"  • {cyc}: {cnt} items")
    print("\nModules Breakdown:")
    for mod_id, cnt in stats["by_module"].items():
        print(f"  • {mod_id}: {cnt} items")
    print("=" * 65)

def cmd_sync(args):
    client = get_plane_client()
    engine = SyncEngine(client)
    dry_run = args.dry_run
    print(f"🔄 Starting Sync to Plane (Dry Run: {dry_run})...")
    res = engine.sync_all(dry_run=dry_run)
    print("\nSync Results:")
    print(f"  • Modules: {res['modules_created']}")
    print(f"  • Cycles:  {res['cycles_created']}")
    print(f"  • Labels:  {res['labels_created']}")
    print(f"  • Epics:   {res['epics_upserted']}")
    print(f"  • Tasks:   {res['tasks_upserted']}")
    for d in res["details"]:
        print(f"  ℹ️  {d}")
    print("✅ Sync completed successfully.")

def cmd_list(args):
    client = get_plane_client()
    issues = client.get_issues()

    # Apply filters
    filtered = []
    for i in issues:
        cf = i.custom_fields
        if args.cycle:
            cyc = cf.get("cycle", "")
            if args.cycle.lower() not in cyc.lower():
                continue
        if args.module:
            mod = cf.get("module", "")
            if args.module.lower() not in mod.lower():
                continue
        if args.state:
            if args.state.lower() != i.state_name.lower():
                continue
        if args.entity:
            assignee = cf.get("assignee", "")
            labels_str = " ".join(i.labels)
            if args.entity.lower() not in assignee.lower() and f"entity:{args.entity.lower()}" not in labels_str.lower():
                continue
        if args.category:
            cat = cf.get("category", "")
            if args.category.lower() not in cat.lower():
                continue
        if args.search:
            s = args.search.lower()
            if s not in i.name.lower() and s not in cf.get("work_item_id", "").lower():
                continue
        filtered.append(i)

    if args.format == "json":
        out = [i.to_dict() for i in filtered[:args.limit]]
        print(json.dumps(out, indent=2, ensure_ascii=False))
        return

    widths = [20, 45, 12, 12, 10, 15]
    headers = ["Task ID", "Title", "State", "Category", "Module", "Assignee"]
    print("-" * 125)
    print(format_row(headers, widths))
    print("-" * 125)

    for i in filtered[:args.limit]:
        cf = i.custom_fields
        proj_ident = config.project_id if not "-" in config.project_id else "TASK"
        w_id = cf.get("work_item_id") or (f"{proj_ident}-{i.sequence_id}" if i.sequence_id else i.id[:18])
        # Strip [ID] prefix from name if present
        title = i.name
        if title.startswith(f"[{w_id}]"):
            title = title[len(w_id) + 2:].strip()
        cat = cf.get("category", "").split(".")[0].strip() if "." in cf.get("category", "") else cf.get("category", "")
        mod = cf.get("module", "")
        assignee = cf.get("assignee", "")
        print(format_row([w_id, title, i.state_name, cat, mod, assignee], widths))

    print("-" * 125)
    print(f"Showing {min(len(filtered), args.limit)} of {len(filtered)} matching issues (Total in Plane: {len(issues)})")

def cmd_get(args):
    client = get_plane_client()
    task_id = args.task_id
    issue = client.get_issue(task_id)
    if not issue:
        print(f"❌ Issue '{task_id}' not found in Plane.")
        sys.exit(1)

    cf = issue.custom_fields
    print("=" * 65)
    print(f"📌 ISSUE DETAILS: {issue.name}")
    print("=" * 65)
    print(f"Work Item ID:    {cf.get('work_item_id', issue.id)}")
    print(f"Type:            {cf.get('item_type', 'Task')}")
    print(f"Parent Epic:     {cf.get('parent_epic', 'None')}")
    print(f"State:           {issue.state_name}")
    print(f"Priority:        {issue.priority.upper()}")
    print(f"Category:        {cf.get('category', 'N/A')}")
    print(f"Assignee:        {cf.get('assignee', 'N/A')}")
    print(f"Module:          {cf.get('module', 'N/A')}")
    print(f"Cycle:           {cf.get('cycle', 'N/A')}")
    print(f"Due Date:        {issue.target_date or 'N/A'}")
    if cf.get("session_date"):
        print(f"Session Date:    {cf.get('session_date')} ({cf.get('session_slot', 'N/A')})")
        print(f"Venue:           {cf.get('venue', 'N/A')}")
    print("\nDefinition of Done (DoD):")
    print(f"  {cf.get('dod', 'N/A')}")
    print("=" * 65)

def cmd_update(args):
    client = get_plane_client()
    task_id = args.task_id
    issue = client.get_issue(task_id)
    if not issue:
        print(f"❌ Issue '{task_id}' not found in Plane.")
        sys.exit(1)

    updates = {}
    if args.state:
        states = {s.name.lower(): s for s in client.get_states()}
        state_aliases = {
            "done": "hoàn tất",
            "completed": "hoàn tất",
            "in progress": "đang làm",
            "in-progress": "đang làm",
            "blocked": "bị chặn",
            "todo": "chưa làm",
            "backlog": "backlog",
            "waiting workshop": "chờ workshop",
            "waiting decision": "chờ quyết định",
            "waiting input": "chờ đầu vào",
            "cancelled": "hủy bỏ",
        }
        target_name = state_aliases.get(args.state.lower(), args.state.lower())
        target = states.get(target_name)
        if target:
            updates["state_id"] = target.id
            updates["state_name"] = target.name
        else:
            print(f"⚠️ State '{args.state}' not found. Available: {[s.name for s in client.get_states()]}")
            sys.exit(1)

    if args.priority:
        updates["priority"] = args.priority.lower()

    if updates:
        client.update_issue(issue.id, updates)
        print(f"✅ Updated {task_id}: {updates}")

    if args.note:
        client.add_comment(issue.id, f"<p>{args.note}</p>")
        print(f"💬 Added comment note to {task_id}")

def cmd_scaffold_log(args):
    client = get_plane_client()
    task_id = args.task_id
    try:
        p = scaffold_task_log(task_id, client)
        print(f"✅ Scaffolded log file at: {p}")
    except Exception as e:
        print(f"❌ Error scaffolding log: {e}")
        sys.exit(1)

def main():
    parser = argparse.ArgumentParser(
        description="Plane Integration Toolkit",
        formatter_class=argparse.RawDescriptionHelpFormatter
    )
    subparsers = parser.add_subparsers(dest="command", help="Available commands")

    # status
    p_status = subparsers.add_parser("status", help="Check Plane connection & project status")
    p_status.set_defaults(func=cmd_status)

    # parse
    p_parse = subparsers.add_parser("parse", help="Parse and summarize delivery plan markdown")
    p_parse.set_defaults(func=cmd_parse)

    # sync
    p_sync = subparsers.add_parser("sync", help="Synchronize delivery plan to Plane")
    p_sync.add_argument("--dry-run", action="store_true", help="Simulate sync without modifying Plane")
    p_sync.set_defaults(func=cmd_sync)

    # list
    p_list = subparsers.add_parser("list", help="List and query issues in Plane")
    p_list.add_argument("--cycle", type=str, help="Filter by cycle (e.g. 'Cycle 01')")
    p_list.add_argument("--module", type=str, help="Filter by module (e.g. 'MOD-03')")
    p_list.add_argument("--state", type=str, help="Filter by state ('Todo', 'Done', 'Blocked', 'In Progress')")
    p_list.add_argument("--entity", type=str, help="Filter by an entity label value")
    p_list.add_argument("--category", type=str, help="Filter by category ('EVD', 'VAL', 'DEC', 'TECH')")
    p_list.add_argument("--search", type=str, help="Search term in title or ID")
    p_list.add_argument("--limit", type=int, default=30, help="Max results (default: 30)")
    p_list.add_argument("--format", choices=["table", "json"], default="table", help="Output format")
    p_list.set_defaults(func=cmd_list)

    # get
    p_get = subparsers.add_parser("get", help="Get full details of a specific issue")
    p_get.add_argument("task_id", help="Work Item ID (e.g. 'TASK-DEMO-001') or issue UUID")
    p_get.set_defaults(func=cmd_get)

    # update
    p_update = subparsers.add_parser("update", help="Update issue state, priority, or add note")
    p_update.add_argument("task_id", help="Work Item ID or UUID")
    p_update.add_argument("--state", help="New state ('Todo', 'In Progress', 'Done', 'Blocked')")
    p_update.add_argument("--priority", choices=["urgent", "high", "medium", "low", "none"], help="Priority")
    p_update.add_argument("--note", help="Comment note to append")
    p_update.set_defaults(func=cmd_update)

    # scaffold-log
    p_scaffold = subparsers.add_parser("scaffold-log", help="Generate LOGS/tasks/TASK-<ID>.md template")
    p_scaffold.add_argument("task_id", help="Work Item ID")
    p_scaffold.set_defaults(func=cmd_scaffold_log)

    args = parser.parse_args()
    if not args.command:
        parser.print_help()
        sys.exit(0)

    args.func(args)

if __name__ == "__main__":
    main()
