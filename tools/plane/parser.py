# -*- coding: utf-8 -*-
"""
Delivery Plan Markdown Parser
=============================
Parses a Markdown delivery plan into structured objects for Plane.
"""

import re
from pathlib import Path
from typing import List, Dict, Any, Optional
from tools.plane.models import DeliveryTask, PlaneModule, PlaneCycle
from tools.plane.config import config

def clean_md(text: str) -> str:
    """Remove markdown bold, italic, inline code backticks, etc."""
    if not text:
        return ""
    text = re.sub(r'\*\*(.*?)\*\*', r'\1', text)
    text = re.sub(r'\*(.*?)\*', r'\1', text)
    text = re.sub(r'`(.*?)`', r'\1', text)
    return text.strip()

def parse_modules(content: str) -> List[PlaneModule]:
    """Parse a Modules table, if supplied."""
    modules = []
    in_section = False
    for line in content.splitlines():
        if re.fullmatch(r"#{2,6}\s+(?:[\d.]+\s+)?(?:Danh mục\s+)?Modules", line.strip(), re.I):
            in_section = True
            continue
        if in_section and line.lstrip().startswith("##"):
            break
        if in_section and line.startswith("|") and "MOD-" in line:
            cols = [clean_md(c) for c in line.split("|")[1:-1]]
            if len(cols) >= 3:
                mod_id = cols[0].strip()
                name = cols[1].strip()
                desc = cols[2].strip()
                modules.append(PlaneModule(id=mod_id, name=name, description=desc))

    return modules

def parse_cycles(content: str) -> List[PlaneCycle]:
    """Parse a Cycles table, if supplied."""
    cycles = []
    in_section = False
    for line in content.splitlines():
        if re.fullmatch(r"#{2,6}\s+(?:[\d.]+\s+)?(?:Danh mục\s+(?:\d+\s+)?)?Cycles", line.strip(), re.I):
            in_section = True
            continue
        if in_section and line.lstrip().startswith("##"):
            break
        if in_section and line.startswith("|") and "CYC-" in line:
            cols = [clean_md(c) for c in line.split("|")[1:-1]]
            if len(cols) >= 3:
                cyc_id = cols[0].strip()
                name = cols[1].strip()
                date_range = cols[2].strip()
                # Dates in the source table use day/month/year.
                dates = re.findall(r'(\d{2}/\d{2}/\d{4})', date_range)
                start_date = dates[0] if len(dates) >= 1 else None
                end_date = dates[1] if len(dates) >= 2 else None
                cycles.append(PlaneCycle(id=cyc_id, name=name, start_date=start_date, end_date=end_date))

    return cycles

def parse_daily_schedule(content: str) -> Dict[str, Dict[str, Any]]:
    """Parse the optional Task Schedule table."""
    schedule = {}
    in_section = False
    for line in content.splitlines():
        if re.fullmatch(r"#{2,6}\s+(?:[\d.]+\s+)?Task Schedule", line.strip(), re.I):
            in_section = True
            continue
        if in_section and line.lstrip().startswith("##"):
            break
        if in_section and line.startswith("|") and ("TASK-" in line or "EPIC-" in line):
            cols = [clean_md(c) for c in line.split("|")[1:-1]]
            if len(cols) >= 8:
                date_val = cols[0].strip()
                slot_val = cols[2].strip()
                session_code = cols[3].strip()
                session_name = cols[4].strip()
                raw_tid = cols[5].strip()
                task_id = re.split(r'<br\s*/?>', raw_tid, flags=re.IGNORECASE)[0].strip()
                venue_val = cols[6].strip()
                focus_val = cols[7].strip()
                schedule[task_id] = {
                    "session_date": date_val,
                    "session_slot": slot_val,
                    "session_code": session_code,
                    "session_name": session_name,
                    "venue": venue_val,
                    "focus_topic": focus_val,
                }
    return schedule

def parse_delivery_tasks(content: str, daily_schedule: Dict[str, Dict[str, Any]]) -> List[DeliveryTask]:
    """Parse the work-item tables under numbered Cycle headings."""
    tasks = []
    current_cycle = "Cycle 01"
    in_cycle_table = False

    for line in content.splitlines():
        heading = re.match(r"^#{2,6}\s+(?:[\d.]+\s+)?Cycle\s+(\d+)\b", line.strip(), re.I)
        if heading:
            current_cycle = f"Cycle {int(heading.group(1)):02d}"
            in_cycle_table = True
            continue
        if line.lstrip().startswith("##"):
            in_cycle_table = False

        if in_cycle_table and line.startswith("|") and ("EPIC-" in line or "TASK-" in line):
            cols = [clean_md(c) for c in line.split("|")[1:-1]]
            if len(cols) >= 9:
                raw_wid = cols[0].strip()
                work_item_id = re.split(r'<br\s*/?>', raw_wid, flags=re.IGNORECASE)[0].strip()
                item_type = cols[1].strip()
                raw_parent = cols[2].strip()
                parent_epic = re.split(r'<br\s*/?>', raw_parent, flags=re.IGNORECASE)[0].strip()
                title = cols[3].strip()
                category = cols[4].strip()
                assignee = cols[5].strip()
                module = cols[6].strip()
                raw_labels = cols[7].strip()
                due_date = cols[8].strip()
                dod = cols[9].strip() if len(cols) > 9 else ""

                # Extract labels list
                labels = []
                for part in raw_labels.split(","):
                    lbl = clean_md(part).strip()
                    if lbl:
                        labels.append(lbl)

                # Link daily schedule if mapped
                sched_info = daily_schedule.get(work_item_id, {})

                # Extract ws-date from labels if present
                session_date = sched_info.get("session_date")
                if not session_date:
                    for l in labels:
                        if l.startswith("ws-date:"):
                            session_date = l.split(":", 1)[1].strip()

                task = DeliveryTask(
                    work_item_id=work_item_id,
                    item_type=item_type,
                    parent_epic=parent_epic,
                    title=title,
                    category=category,
                    assignee=assignee,
                    module=module,
                    labels=labels,
                    due_date=due_date,
                    dod=dod,
                    cycle=current_cycle,
                    session_date=session_date,
                    session_slot=sched_info.get("session_slot"),
                    venue=sched_info.get("venue"),
                    focus_topic=sched_info.get("focus_topic"),
                )
                tasks.append(task)
    return tasks

def parse_delivery_plan(plan_path: Optional[Path] = None) -> Dict[str, Any]:
    """Parse complete delivery plan markdown document."""
    path = plan_path or config.delivery_plan_path
    if not path.is_file():
        raise FileNotFoundError(f"Delivery plan not found at {path}")

    content = path.read_text(encoding="utf-8")
    modules = parse_modules(content)
    cycles = parse_cycles(content)
    daily_schedule = parse_daily_schedule(content)
    tasks = parse_delivery_tasks(content, daily_schedule)

    # Collect all unique labels
    all_labels = set()
    for t in tasks:
        all_labels.update(t.labels)

    # Separate epics and sub-tasks
    epics = [t for t in tasks if "Epic" in t.item_type or t.work_item_id.startswith("EPIC-")]
    sub_tasks = [t for t in tasks if t not in epics]

    # Stats
    stats = {
        "total_work_items": len(tasks),
        "total_epics": len(epics),
        "total_tasks": len(sub_tasks),
        "total_modules": len(modules),
        "total_cycles": len(cycles),
        "total_labels": len(all_labels),
        "by_cycle": {
            cycle: sum(t.cycle == cycle for t in tasks)
            for cycle in dict.fromkeys(t.cycle for t in tasks)
        },
        "by_module": {
            m.id: len([t for t in tasks if t.module == m.id]) for m in modules
        }
    }

    return {
        "modules": modules,
        "cycles": cycles,
        "tasks": tasks,
        "epics": epics,
        "sub_tasks": sub_tasks,
        "labels": sorted(list(all_labels)),
        "daily_schedule": daily_schedule,
        "stats": stats,
    }

if __name__ == "__main__":
    result = parse_delivery_plan()
    print(f"Successfully parsed Delivery Plan:")
    print(f"  Epics: {result['stats']['total_epics']}")
    print(f"  Tasks: {result['stats']['total_tasks']}")
    print(f"  Cycles: {result['stats']['by_cycle']}")
    print(f"  Modules: {result['stats']['by_module']}")
