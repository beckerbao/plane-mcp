# -*- coding: utf-8 -*-
"""
Plane Task Logger Bridge
========================
Bridges Plane issues with markdown logs in LOGS/tasks/TASK-<ID>.md.
"""

from pathlib import Path
from typing import Optional, Dict, Any
from tools.plane.config import PROJECT_ROOT
from tools.plane.client import BasePlaneClient, get_plane_client

LOGS_DIR = PROJECT_ROOT / "LOGS" / "tasks"

def get_log_file_path(work_item_id: str) -> Path:
    return LOGS_DIR / f"{work_item_id}.md"

def scaffold_task_log(work_item_id: str, client: Optional[BasePlaneClient] = None) -> Path:
    """Create a standardized task log file in LOGS/tasks/ if it does not exist."""
    c = client or get_plane_client()
    issue = c.get_issue(work_item_id)
    if not issue:
        raise ValueError(f"Task with ID {work_item_id} not found in Plane.")

    cf = issue.custom_fields
    title = issue.name
    category = cf.get("category", "N/A")
    assignee = cf.get("assignee", "N/A")
    parent = cf.get("parent_epic", "N/A")
    due_date = issue.target_date or "N/A"
    dod = cf.get("dod", "N/A")

    content = f"""# Nhật ký Nhiệm vụ: {title}

- **Mã nhiệm vụ trên Plane / Delivery Plan:** `{work_item_id}`
- **Parent Epic:** `{parent}`
- **Phân loại (Category):** `{category}`
- **Phụ trách (Assignee):** `{assignee}`
- **Hạn chót (Due Date):** `{due_date}`
- **Trạng thái Plane:** `{issue.state_name}`

---

## 1. Mục tiêu & Tiêu chuẩn Nghiệm thu (Definition of Done)
{dod}

---

## 2. Diễn biến Thực hiện (Execution Log)

### Cập nhật ngày: (YYYY-MM-DD)
- **Người thực hiện:** {assignee}
- **Nội dung:** Khởi tạo nhiệm vụ.
- **Tiến độ:** {issue.state_name}

---

## 3. Đầu ra & Bằng chứng Thu thập (Deliverables & bằng chứng thực tế)
- [ ] Chưa có đầu ra

---

## 4. Điểm nghẽn & Rủi ro (Blockers & Escalation)
- Không có blocker.
"""

    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    target_file = get_log_file_path(work_item_id)
    if not target_file.is_file():
        target_file.write_text(content, encoding="utf-8")
    return target_file

def push_log_to_plane_comment(work_item_id: str, note: Optional[str] = None, client: Optional[BasePlaneClient] = None) -> Dict[str, Any]:
    """Read local log file or custom note and post as an activity comment on Plane."""
    c = client or get_plane_client()
    issue = c.get_issue(work_item_id)
    if not issue:
        raise ValueError(f"Task {work_item_id} not found in Plane.")

    if note:
        comment_text = f"<p><strong>Plane MCP update:</strong> {note}</p>"
    else:
        target_file = get_log_file_path(work_item_id)
        if not target_file.is_file():
            raise FileNotFoundError(f"Log file {target_file} not found.")
        text = target_file.read_text(encoding="utf-8")
        # Include up to 15 lines as a preview
        preview = "<br>".join(text.splitlines()[:15])
        comment_text = f"<p><strong>Synced from local task log:</strong></p><pre>{preview}</pre>"

    return c.add_comment(issue.id, comment_text)
