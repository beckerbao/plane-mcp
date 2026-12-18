# -*- coding: utf-8 -*-
"""
Delivery Plan Synchronization Engine
====================================
Synchronizes markdown tasks, epics, modules, cycles, and labels to Plane.
"""

from pathlib import Path
from typing import Dict, Any, List, Optional
from tools.plane.client import BasePlaneClient, get_plane_client
from tools.plane.parser import parse_delivery_plan
from tools.plane.models import DeliveryTask, PlaneIssue

STATE_ALIASES = {
    "done": "hoàn tất",
    "completed": "hoàn tất",
    "hoàn tất": "hoàn tất",
    "in progress": "đang làm",
    "in-progress": "đang làm",
    "đang làm": "đang làm",
    "blocked": "bị chặn",
    "bị chặn": "bị chặn",
    "todo": "chưa làm",
    "chưa làm": "chưa làm",
    "backlog": "backlog",
    "waiting workshop": "chờ workshop",
    "chờ workshop": "chờ workshop",
    "waiting decision": "chờ quyết định",
    "chờ quyết định": "chờ quyết định",
    "waiting input": "chờ đầu vào",
    "chờ đầu vào": "chờ đầu vào",
    "cancelled": "hủy bỏ",
    "hủy bỏ": "hủy bỏ",
}

def determine_state_name(task: DeliveryTask) -> str:
    """Infer Plane state from task definition of done or labels."""
    dod = task.dod.upper()
    lbls = " ".join(task.labels).lower()

    if "status:completed" in lbls or "ĐÃ HOÀN THÀNH" in dod or "HOÀN TẤT" in dod:
        return "Hoàn tất"
    elif "status:blocked" in lbls or "BỊ CHẶN" in dod or "BLOCKED" in dod:
        return "Bị chặn"
    elif "status:waiting-input" in lbls or "CHỜ ĐẦU VÀO" in dod:
        return "Chờ đầu vào"
    elif "status:waiting-decision" in lbls or "CHỜ QUYẾT ĐỊNH" in dod:
        return "Chờ quyết định"
    elif "status:waiting-workshop" in lbls or "CHỜ WORKSHOP" in dod:
        return "Chờ Workshop"
    elif "status:in-progress" in lbls or "ĐANG TRIỂN KHAI" in dod or "ĐANG SOẠN" in dod or "ĐANG CHUẨN BỊ" in dod or "ĐANG THEO DÕI" in dod:
        return "Đang làm"
    elif "status:in-review" in lbls or "ĐANG REVIEW" in dod or "ĐANG THẨM ĐỊNH" in dod:
        return "Đang làm"
    elif "status:cancelled" in lbls or "HỦY BỎ" in dod:
        return "Hủy bỏ"
    return "Chưa làm"

class SyncEngine:
    def __init__(self, client: Optional[BasePlaneClient] = None):
        self.client = client or get_plane_client()

    def sync_all(self, dry_run: bool = False) -> Dict[str, Any]:
        """
        Synchronize complete delivery plan to Plane.
        """
        parsed = parse_delivery_plan()
        modules = parsed["modules"]
        cycles = parsed["cycles"]
        epics = parsed["epics"]
        sub_tasks = parsed["sub_tasks"]
        labels = parsed["labels"]

        report = {
            "dry_run": dry_run,
            "modules_created": 0,
            "cycles_created": 0,
            "labels_created": 0,
            "epics_upserted": 0,
            "tasks_upserted": 0,
            "details": []
        }

        if dry_run:
            report["modules_created"] = len(modules)
            report["cycles_created"] = len(cycles)
            report["labels_created"] = len(labels)
            report["epics_upserted"] = len(epics)
            report["tasks_upserted"] = len(sub_tasks)
            report["details"].append(f"[Dry Run] Would create/verify {len(modules)} modules and {len(cycles)} cycles.")
            report["details"].append(f"[Dry Run] Would upsert {len(epics)} Epics and {len(sub_tasks)} Tasks.")
            return report

        # 1. Sync Modules
        existing_modules = {m.name: m for m in self.client.get_modules()}
        module_map = {}  # mod_id (e.g. MOD-01) -> plane_module_id
        for m in modules:
            found = None
            for ex_name, ex_m in existing_modules.items():
                if m.id in ex_name or m.name == ex_name:
                    found = ex_m
                    break
            if not found:
                created_mod = self.client.create_module(name=f"{m.id}: {m.name}", description=m.description)
                module_map[m.id] = created_mod.id
                report["modules_created"] += 1
            else:
                module_map[m.id] = found.id

        # 2. Sync Cycles
        existing_cycles = {c.name: c for c in self.client.get_cycles()}
        cycle_map = {}  # cyc_name (e.g. Cycle 01) -> plane_cycle_id
        for c in cycles:
            found = None
            for ex_name, ex_c in existing_cycles.items():
                if c.id in ex_name or c.name in ex_name:
                    found = ex_c
                    break
            if not found:
                created_cyc = self.client.create_cycle(name=c.name, start_date=c.start_date, end_date=c.end_date)
                cycle_map[c.id] = created_cyc.id
                cycle_map[c.name.split(":")[0].strip()] = created_cyc.id
                report["cycles_created"] += 1
            else:
                cycle_map[c.id] = found.id
                cycle_map[c.name.split(":")[0].strip()] = found.id

        # 3. Sync Labels
        existing_labels = {l.name: l for l in self.client.get_labels()}
        label_map = {}
        for l_name in labels:
            if l_name in existing_labels:
                label_map[l_name] = existing_labels[l_name].id
            else:
                # Assign distinct colors by label namespace
                color = "#6b7280"
                if l_name.startswith("entity:"):
                    color = "#2563eb"
                elif l_name.startswith("kind:"):
                    color = "#059669" if "evidence" in l_name else "#7c3aed" if "workshop" in l_name else "#0284c7"
                elif l_name.startswith("domain:"):
                    color = "#d97706"
                elif l_name.startswith("ws-date:"):
                    color = "#4f46e5"

                created_lbl = self.client.create_label(name=l_name, color=color)
                label_map[l_name] = created_lbl.id
                report["labels_created"] += 1

        # 4. Get States Map
        states = self.client.get_states()
        state_map = {s.name.lower(): s.id for s in states}

        def get_state_id(s_name: str) -> Optional[str]:
            target_key = STATE_ALIASES.get(s_name.lower(), s_name.lower())
            return state_map.get(target_key) or state_map.get("chưa làm") or state_map.get("todo") or state_map.get("backlog")

        # 5. Sync Epics first
        epic_map = {}  # epic_work_item_id -> plane_issue_id
        existing_issues = {}
        all_plane_issues = {i.id: i for i in self.client.get_issues()}
        mapping_file = Path(__file__).resolve().parent / "plane_task_mapping.json"
        if mapping_file.is_file():
            try:
                import json
                with open(mapping_file, "r", encoding="utf-8") as f:
                    m_data = json.load(f)
                    for m in m_data.get("mappings", []):
                        pid = m.get("plane_id")
                        wid = m.get("work_item_id")
                        if pid in all_plane_issues and wid:
                            existing_issues[wid] = all_plane_issues[pid]
            except Exception:
                pass
        for i in all_plane_issues.values():
            wid = i.custom_fields.get("work_item_id")
            if wid and wid not in existing_issues:
                existing_issues[wid] = i

        for ep in epics:
            state_name = determine_state_name(ep)
            state_id = get_state_id(state_name)
            mod_id = module_map.get(ep.module)
            cyc_id = cycle_map.get(ep.cycle) or cycle_map.get(ep.cycle.split(":")[0].strip())
            lbl_ids = [label_map[l] for l in ep.labels if l in label_map]

            desc = f"""<h3>{ep.title}</h3>
<p><strong>Work Item ID:</strong> <code>{ep.work_item_id}</code></p>
<p><strong>Category:</strong> {ep.category}</p>
<p><strong>Assignee:</strong> {ep.assignee}</p>
<p><strong>Due Date:</strong> {ep.due_date}</p>
<p><strong>Definition of Done:</strong></p>
<blockquote>{ep.dod}</blockquote>
"""
            issue_payload = {
                "name": f"[{ep.work_item_id}] {ep.title}",
                "description_html": desc,
                "state_id": state_id,
                "state_name": state_name,
                "priority": "high" if "EPIC" in ep.work_item_id else "medium",
                "labels": lbl_ids,
                "module_id": mod_id,
                "cycle_id": cyc_id,
                "target_date": ep.due_date,
                "custom_fields": {
                    "work_item_id": ep.work_item_id,
                    "item_type": "Epic",
                    "category": ep.category,
                    "assignee": ep.assignee,
                    "module": ep.module,
                    "cycle": ep.cycle,
                    "dod": ep.dod,
                }
            }

            if ep.work_item_id in existing_issues:
                issue = self.client.update_issue(existing_issues[ep.work_item_id].id, issue_payload)
            else:
                issue = self.client.create_issue(issue_payload)

            epic_map[ep.work_item_id] = issue.id
            if mod_id:
                self.client.add_issue_to_module(mod_id, issue.id)
            if cyc_id:
                self.client.add_issue_to_cycle(cyc_id, issue.id)
            report["epics_upserted"] += 1

        # 6. Sync Sub-Tasks
        for t in sub_tasks:
            state_name = determine_state_name(t)
            state_id = get_state_id(state_name)
            mod_id = module_map.get(t.module)
            cyc_id = cycle_map.get(t.cycle) or cycle_map.get(t.cycle.split(":")[0].strip())
            parent_id = epic_map.get(t.parent_epic)
            lbl_ids = [label_map[l] for l in t.labels if l in label_map]

            session_info = ""
            if t.session_date or t.session_slot or t.venue:
                session_info = f"""<p><strong>Session:</strong> {t.session_date or 'N/A'} ({t.session_slot or 'N/A'})</p>
<p><strong>Venue:</strong> {t.venue or 'N/A'}</p>
<p><strong>Focus:</strong> {t.focus_topic or 'N/A'}</p>"""

            desc = f"""<h3>{t.title}</h3>
<p><strong>Work Item ID:</strong> <code>{t.work_item_id}</code></p>
<p><strong>Parent Epic:</strong> <code>{t.parent_epic}</code></p>
<p><strong>Category:</strong> {t.category}</p>
<p><strong>Assignee:</strong> {t.assignee}</p>
{session_info}
<p><strong>Definition of Done:</strong></p>
<blockquote>{t.dod}</blockquote>
"""
            task_payload = {
                "name": f"[{t.work_item_id}] {t.title}",
                "description_html": desc,
                "state_id": state_id,
                "state_name": state_name,
                "priority": "urgent" if "DEC" in t.category else "medium",
                "parent": parent_id,
                "labels": lbl_ids,
                "module_id": mod_id,
                "cycle_id": cyc_id,
                "target_date": t.due_date,
                "custom_fields": {
                    "work_item_id": t.work_item_id,
                    "item_type": "Task",
                    "parent_epic": t.parent_epic,
                    "category": t.category,
                    "assignee": t.assignee,
                    "module": t.module,
                    "cycle": t.cycle,
                    "session_date": t.session_date,
                    "session_slot": t.session_slot,
                    "venue": t.venue,
                    "dod": t.dod,
                }
            }

            if t.work_item_id in existing_issues:
                issue = self.client.update_issue(existing_issues[t.work_item_id].id, task_payload)
            else:
                issue = self.client.create_issue(task_payload)

            if mod_id:
                self.client.add_issue_to_module(mod_id, issue.id)
            if cyc_id:
                self.client.add_issue_to_cycle(cyc_id, issue.id)
            report["tasks_upserted"] += 1

        report["details"].append(f"Successfully synced: {report['epics_upserted']} Epics and {report['tasks_upserted']} Tasks to Plane.")
        return report

if __name__ == "__main__":
    syncer = SyncEngine()
    print("Testing sync dry-run:")
    res = syncer.sync_all(dry_run=True)
    print(res)
