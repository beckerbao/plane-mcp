# -*- coding: utf-8 -*-
"""
Plane REST API Client & Local Mock Client
=========================================
Implements communication with Plane (https://plane.so) API v1.
Includes full local mock client for offline development and dry runs.
"""

import json
import uuid
import datetime
from pathlib import Path
from typing import Dict, Any, List, Optional
import requests

from tools.plane.config import config, PROJECT_ROOT
from tools.plane.models import PlaneIssue, PlaneState, PlaneLabel, PlaneModule, PlaneCycle

class PlaneAPIError(Exception):
    """Raised when Plane API returns an error response."""
    def __init__(self, message: str, status_code: Optional[int] = None, response_body: Any = None):
        super().__init__(message)
        self.status_code = status_code
        self.response_body = response_body

class BasePlaneClient:
    """Abstract interface for Plane clients."""
    def get_me(self) -> Dict[str, Any]:
        raise NotImplementedError
    def get_workspace(self) -> Dict[str, Any]:
        raise NotImplementedError
    def get_projects(self) -> List[Dict[str, Any]]:
        raise NotImplementedError
    def get_states(self, project_id: Optional[str] = None) -> List[PlaneState]:
        raise NotImplementedError
    def create_state(self, name: str, group: str, color: str = "#a0a0a0", project_id: Optional[str] = None) -> PlaneState:
        raise NotImplementedError
    def get_labels(self, project_id: Optional[str] = None) -> List[PlaneLabel]:
        raise NotImplementedError
    def create_label(self, name: str, color: str = "#6b7280", project_id: Optional[str] = None) -> PlaneLabel:
        raise NotImplementedError
    def get_modules(self, project_id: Optional[str] = None) -> List[PlaneModule]:
        raise NotImplementedError
    def create_module(self, name: str, description: str = "", project_id: Optional[str] = None) -> PlaneModule:
        raise NotImplementedError
    def get_cycles(self, project_id: Optional[str] = None) -> List[PlaneCycle]:
        raise NotImplementedError
    def create_cycle(self, name: str, start_date: Optional[str] = None, end_date: Optional[str] = None, project_id: Optional[str] = None) -> PlaneCycle:
        raise NotImplementedError
    def get_issues(self, project_id: Optional[str] = None, **filters) -> List[PlaneIssue]:
        raise NotImplementedError
    def get_issue(self, issue_id: str, project_id: Optional[str] = None) -> Optional[PlaneIssue]:
        raise NotImplementedError
    def create_issue(self, issue_data: Dict[str, Any], project_id: Optional[str] = None) -> PlaneIssue:
        raise NotImplementedError
    def update_issue(self, issue_id: str, update_data: Dict[str, Any], project_id: Optional[str] = None) -> PlaneIssue:
        raise NotImplementedError
    def delete_issue(self, issue_id: str, project_id: Optional[str] = None) -> bool:
        raise NotImplementedError
    def add_comment(self, issue_id: str, comment_html: str, project_id: Optional[str] = None) -> Dict[str, Any]:
        raise NotImplementedError
    def add_issue_to_module(self, module_id: str, issue_id: str, project_id: Optional[str] = None) -> bool:
        raise NotImplementedError
    def add_issue_to_cycle(self, cycle_id: str, issue_id: str, project_id: Optional[str] = None) -> bool:
        raise NotImplementedError

class PlaneClient(BasePlaneClient):
    """Production HTTP Client for Plane.so API v1."""
    def __init__(self, api_key: Optional[str] = None, base_url: Optional[str] = None,
                 workspace_slug: Optional[str] = None, project_id: Optional[str] = None):
        self.api_key = api_key or config.api_key
        self.base_url = (base_url or config.base_url).rstrip('/')
        self.workspace_slug = workspace_slug or config.workspace_slug
        self.project_id = project_id or config.project_id

        if not self.api_key:
            raise ValueError("Plane API Key is required for live client. Set PLANE_API_KEY or use MockPlaneClient.")

        self.session = requests.Session()
        self.session.headers.update({
            "x-api-key": self.api_key,
            "Content-Type": "application/json",
            "User-Agent": "Plane-MCP-Toolkit/1.0"
        })

    def _url(self, path: str) -> str:
        clean_path = path.lstrip('/')
        return f"{self.base_url}/api/v1/{clean_path}"

    def _resolve_project_id(self, project_id: Optional[str] = None) -> str:
        pid = project_id or self.project_id
        if not pid:
            return ""
        # If pid is already a UUID (has hyphens and length >= 32)
        if "-" in pid and len(pid) >= 32:
            return pid

        # Check cache
        if hasattr(self, "_project_id_cache") and pid in self._project_id_cache:
            return self._project_id_cache[pid]

        if not hasattr(self, "_project_id_cache"):
            self._project_id_cache = {}

        try:
            projects = self.get_projects()
            for p in projects:
                p_id = str(p.get("id"))
                p_ident = str(p.get("identifier", "")).strip()
                p_name = str(p.get("name", "")).strip()
                self._project_id_cache[p_id] = p_id
                if p_ident:
                    self._project_id_cache[p_ident] = p_id
                    self._project_id_cache[p_ident.upper()] = p_id
                    self._project_id_cache[p_ident.lower()] = p_id
                if p_name:
                    self._project_id_cache[p_name] = p_id
        except Exception:
            pass

        return self._project_id_cache.get(pid, self._project_id_cache.get(pid.upper(), pid))

    def _proj_url(self, subpath: str, project_id: Optional[str] = None) -> str:
        resolved_pid = self._resolve_project_id(project_id)
        return self._url(f"workspaces/{self.workspace_slug}/projects/{resolved_pid}/{subpath.lstrip('/')}")

    def _request(self, method: str, url: str, **kwargs) -> Any:
        import time
        max_retries = 5
        for attempt in range(max_retries):
            try:
                resp = self.session.request(method, url, timeout=30, **kwargs)
                if resp.status_code == 429:
                    retry_after = 2
                    try:
                        retry_after = int(resp.headers.get("Retry-After", 2))
                    except Exception:
                        pass
                    wait_time = max(retry_after, (attempt + 1) * 2)
                    time.sleep(wait_time)
                    continue

                if resp.status_code >= 400:
                    try:
                        err_json = resp.json()
                    except Exception:
                        err_json = resp.text
                    raise PlaneAPIError(
                        f"Plane API error {resp.status_code} on {method} {url}: {err_json}",
                        status_code=resp.status_code,
                        response_body=err_json
                    )
                if resp.status_code == 204 or not resp.content:
                    return {}
                return resp.json()
            except requests.exceptions.RequestException as e:
                if attempt == max_retries - 1:
                    raise PlaneAPIError(f"Network error connecting to Plane: {e}")
                time.sleep((attempt + 1) * 2)
        raise PlaneAPIError(f"Max retries exceeded for {method} {url}")

    def get_me(self) -> Dict[str, Any]:
        return self._request("GET", self._url("users/me/"))

    def get_workspace(self) -> Dict[str, Any]:
        try:
            return self._request("GET", self._url(f"workspaces/{self.workspace_slug}/"))
        except PlaneAPIError:
            return {
                "slug": self.workspace_slug,
                "name": f"Workspace '{self.workspace_slug}'"
            }

    def get_projects(self) -> List[Dict[str, Any]]:
        data = self._request("GET", self._url(f"workspaces/{self.workspace_slug}/projects/"))
        return data.get("results", data) if isinstance(data, dict) else data

    def get_states(self, project_id: Optional[str] = None) -> List[PlaneState]:
        data = self._request("GET", self._proj_url("states/", project_id))
        results = data.get("results", data) if isinstance(data, dict) else data
        states = []
        for s in results:
            states.append(PlaneState(
                id=str(s.get("id")),
                name=s.get("name", ""),
                group=s.get("group", "unstarted"),
                color=s.get("color", "#a0a0a0"),
                sequence=s.get("sequence", 0)
            ))
        return states

    def create_state(self, name: str, group: str, color: str = "#a0a0a0", project_id: Optional[str] = None) -> PlaneState:
        payload = {"name": name, "group": group, "color": color}
        res = self._request("POST", self._proj_url("states/", project_id), json=payload)
        return PlaneState(id=str(res.get("id")), name=res.get("name"), group=res.get("group"), color=res.get("color", color))

    def get_labels(self, project_id: Optional[str] = None) -> List[PlaneLabel]:
        data = self._request("GET", self._proj_url("labels/", project_id))
        results = data.get("results", data) if isinstance(data, dict) else data
        return [PlaneLabel(id=str(l.get("id")), name=l.get("name", ""), color=l.get("color", "#6b7280")) for l in results]

    def create_label(self, name: str, color: str = "#6b7280", project_id: Optional[str] = None) -> PlaneLabel:
        payload = {"name": name, "color": color}
        res = self._request("POST", self._proj_url("labels/", project_id), json=payload)
        return PlaneLabel(id=str(res.get("id")), name=res.get("name"), color=res.get("color", color))

    def get_modules(self, project_id: Optional[str] = None) -> List[PlaneModule]:
        data = self._request("GET", self._proj_url("modules/", project_id))
        results = data.get("results", data) if isinstance(data, dict) else data
        return [PlaneModule(id=str(m.get("id")), name=m.get("name", ""), description=m.get("description", ""), status=m.get("status", "planned")) for m in results]

    def create_module(self, name: str, description: str = "", project_id: Optional[str] = None) -> PlaneModule:
        payload = {"name": name, "description": description}
        res = self._request("POST", self._proj_url("modules/", project_id), json=payload)
        return PlaneModule(id=str(res.get("id")), name=res.get("name"), description=res.get("description", description))

    def get_cycles(self, project_id: Optional[str] = None) -> List[PlaneCycle]:
        data = self._request("GET", self._proj_url("cycles/", project_id))
        results = data.get("results", data) if isinstance(data, dict) else data
        return [PlaneCycle(id=str(c.get("id")), name=c.get("name", ""), start_date=c.get("start_date"), end_date=c.get("end_date")) for c in results]

    def create_cycle(self, name: str, start_date: Optional[str] = None, end_date: Optional[str] = None, project_id: Optional[str] = None) -> PlaneCycle:
        payload = {"name": name, "start_date": start_date, "end_date": end_date}
        res = self._request("POST", self._proj_url("cycles/", project_id), json=payload)
        return PlaneCycle(id=str(res.get("id")), name=res.get("name"), start_date=res.get("start_date"), end_date=res.get("end_date"))

    def get_issues(self, project_id: Optional[str] = None, **filters) -> List[PlaneIssue]:
        data = self._request("GET", self._proj_url("issues/", project_id), params=filters)
        results = data.get("results", data) if isinstance(data, dict) else data

        states_map = {}
        try:
            for s in self.get_states(project_id):
                states_map[s.id] = s.name
        except Exception:
            pass

        issues = []
        for i in results:
            st_id = str(i.get("state") or i.get("state_id") or "")
            st_name = states_map.get(st_id, "Todo")

            cf = i.get("custom_fields") or {}
            if "work_item_id" not in cf and i.get("name", "").startswith("["):
                end_bracket = i.get("name", "").find("]")
                if end_bracket != -1:
                    cf["work_item_id"] = i.get("name", "")[1:end_bracket].strip()

            issues.append(PlaneIssue(
                id=str(i.get("id")),
                name=i.get("name", ""),
                sequence_id=i.get("sequence_id", 0),
                description_html=i.get("description_html", ""),
                state_id=st_id if st_id else None,
                state_name=st_name,
                priority=i.get("priority", "none"),
                assignees=[str(a) for a in i.get("assignees", [])],
                labels=[str(l) for l in i.get("labels", [])],
                parent_id=str(i.get("parent")) if i.get("parent") else None,
                start_date=i.get("start_date"),
                target_date=i.get("target_date"),
                custom_fields=cf,
                created_at=i.get("created_at"),
                updated_at=i.get("updated_at"),
            ))
        return issues

    def get_issue(self, issue_id: str, project_id: Optional[str] = None) -> Optional[PlaneIssue]:
        # Check mapping cache if available
        mapping_file = PROJECT_ROOT / "tools" / "plane" / "plane_task_mapping.json"
        if mapping_file.is_file():
            try:
                with open(mapping_file, "r", encoding="utf-8") as f:
                    map_data = json.load(f)
                    for m in map_data.get("mappings", []):
                        clean_target = issue_id.strip()
                        if clean_target.upper() in (m["work_item_id"].upper(), m["plane_key"].upper(), str(m["plane_sequence_id"])):
                            target_uuid = m["plane_id"]
                            if target_uuid != issue_id:
                                return self.get_issue(target_uuid, project_id)
            except Exception:
                pass

        if "-" in issue_id and len(issue_id) >= 32:
            try:
                i = self._request("GET", self._proj_url(f"issues/{issue_id}/", project_id))
                st_id = str(i.get("state") or i.get("state_id") or "")
                st_name = "Todo"
                try:
                    for s in self.get_states(project_id):
                        if s.id == st_id:
                            st_name = s.name
                            break
                except Exception:
                    pass

                cf = i.get("custom_fields") or {}
                if "work_item_id" not in cf and i.get("name", "").startswith("["):
                    end_bracket = i.get("name", "").find("]")
                    if end_bracket != -1:
                        cf["work_item_id"] = i.get("name", "")[1:end_bracket].strip()

                return PlaneIssue(
                    id=str(i.get("id")),
                    name=i.get("name", ""),
                    sequence_id=i.get("sequence_id", 0),
                    description_html=i.get("description_html", ""),
                    state_id=st_id if st_id else None,
                    state_name=st_name,
                    priority=i.get("priority", "none"),
                    assignees=[str(a) for a in i.get("assignees", [])],
                    labels=[str(l) for l in i.get("labels", [])],
                    parent_id=str(i.get("parent")) if i.get("parent") else None,
                    start_date=i.get("start_date"),
                    target_date=i.get("target_date"),
                    custom_fields=cf,
                    created_at=i.get("created_at"),
                    updated_at=i.get("updated_at"),
                )
            except PlaneAPIError as e:
                if e.status_code != 404:
                    raise

        # Search among issues in project
        for issue in self.get_issues(project_id):
            if issue.id == issue_id:
                return issue
            if issue.custom_fields.get("work_item_id") == issue_id:
                return issue
            if f"[{issue_id}]" in issue.name:
                return issue
            if str(issue.sequence_id) == issue_id or f"-{issue.sequence_id}" in issue_id:
                return issue
        return None

    def create_issue(self, issue_data: Dict[str, Any], project_id: Optional[str] = None) -> PlaneIssue:
        payload = dict(issue_data)
        if "state_id" in payload:
            if "state" not in payload:
                payload["state"] = payload["state_id"]
            payload.pop("state_id", None)
        if "parent_id" in payload:
            if "parent" not in payload:
                payload["parent"] = payload["parent_id"]
            payload.pop("parent_id", None)
        # Strip fields not accepted by Plane IssueSerializer
        for extra in ["state_name", "module_id", "cycle_id", "custom_fields", "work_item_id", "item_type"]:
            payload.pop(extra, None)

        res = self._request("POST", self._proj_url("issues/", project_id), json=payload)
        st_id = str(res.get("state") or res.get("state_id") or "")
        return PlaneIssue(
            id=str(res.get("id")),
            name=res.get("name", ""),
            sequence_id=res.get("sequence_id", 0),
            description_html=res.get("description_html", ""),
            state_id=st_id if st_id else None,
            priority=res.get("priority", "none"),
            assignees=[str(a) for a in res.get("assignees", [])],
            labels=[str(l) for l in res.get("labels", [])],
            parent_id=str(res.get("parent")) if res.get("parent") else None,
            start_date=res.get("start_date"),
            target_date=res.get("target_date"),
        )

    def update_issue(self, issue_id: str, update_data: Dict[str, Any], project_id: Optional[str] = None) -> PlaneIssue:
        actual_id = issue_id
        if not (len(issue_id) == 36 and issue_id.count("-") == 4):
            found = self.get_issue(issue_id, project_id)
            if found:
                actual_id = found.id

        payload = dict(update_data)
        if "state_id" in payload:
            if "state" not in payload:
                payload["state"] = payload["state_id"]
            payload.pop("state_id", None)
        if "parent_id" in payload:
            if "parent" not in payload:
                payload["parent"] = payload["parent_id"]
            payload.pop("parent_id", None)
        # Strip fields not accepted by Plane IssueSerializer
        for extra in ["state_name", "module_id", "cycle_id", "custom_fields", "work_item_id", "item_type"]:
            payload.pop(extra, None)

        res = self._request("PATCH", self._proj_url(f"issues/{actual_id}/", project_id), json=payload)
        st_id = str(res.get("state") or res.get("state_id") or "")
        return PlaneIssue(
            id=str(res.get("id")),
            name=res.get("name", ""),
            sequence_id=res.get("sequence_id", 0),
            description_html=res.get("description_html", ""),
            state_id=st_id if st_id else None,
            priority=res.get("priority", "none"),
            assignees=[str(a) for a in res.get("assignees", [])],
            labels=[str(l) for l in res.get("labels", [])],
            parent_id=str(res.get("parent")) if res.get("parent") else None,
            start_date=res.get("start_date"),
            target_date=res.get("target_date"),
        )

    def delete_issue(self, issue_id: str, project_id: Optional[str] = None) -> bool:
        self._request("DELETE", self._proj_url(f"issues/{issue_id}/", project_id))
        return True

    def add_comment(self, issue_id: str, comment_html: str, project_id: Optional[str] = None) -> Dict[str, Any]:
        return self._request("POST", self._proj_url(f"issues/{issue_id}/comments/", project_id), json={"comment_html": comment_html})

    def add_issue_to_module(self, module_id: str, issue_id: str, project_id: Optional[str] = None) -> bool:
        self._request("POST", self._proj_url(f"modules/{module_id}/module-issues/", project_id), json={"issues": [issue_id]})
        return True

    def add_issue_to_cycle(self, cycle_id: str, issue_id: str, project_id: Optional[str] = None) -> bool:
        self._request("POST", self._proj_url(f"cycles/{cycle_id}/cycle-issues/", project_id), json={"issues": [issue_id]})
        return True


class MockPlaneClient(BasePlaneClient):
    """
    Offline Mock Plane Client.
    Persists data locally in .plane_mock_db.json for testing, demonstration,
    and agent workflows without needing live Plane credentials.
    """
    def __init__(self, db_path: Optional[Path] = None):
        self.db_path = db_path or config.mock_db_path
        self._data: Dict[str, Any] = self._load()

    def _load(self) -> Dict[str, Any]:
        if self.db_path.is_file():
            try:
                with open(self.db_path, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass
        return self._bootstrap_mock_data()

    def _save(self):
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.db_path, "w", encoding="utf-8") as f:
            json.dump(self._data, f, indent=2, ensure_ascii=False)

    def _bootstrap_mock_data(self) -> Dict[str, Any]:
        return {
            "workspace": {
                "name": "Demo Workspace",
                "slug": config.workspace_slug,
                "id": str(uuid.uuid4())
            },
            "projects": [
                {
                    "id": config.project_id,
                    "identifier": "DEMO",
                    "name": config.project_name,
                    "description": "Synthetic offline project"
                }
            ],
            "states": [
                {"id": "state-backlog", "name": "Backlog", "group": "backlog", "color": "#9ca3af", "sequence": 1},
                {"id": "state-todo", "name": "Todo", "group": "unstarted", "color": "#3b82f6", "sequence": 2},
                {"id": "state-inprogress", "name": "In Progress", "group": "started", "color": "#f59e0b", "sequence": 3},
                {"id": "state-inreview", "name": "In Review", "group": "started", "color": "#8b5cf6", "sequence": 4},
                {"id": "state-blocked", "name": "Blocked", "group": "unstarted", "color": "#ef4444", "sequence": 5},
                {"id": "state-done", "name": "Done", "group": "completed", "color": "#10b981", "sequence": 6},
                {"id": "state-canceled", "name": "Canceled", "group": "cancelled", "color": "#6b7280", "sequence": 7},
            ],
            "labels": [],
            "modules": [],
            "cycles": [],
            "issues": [],
            "comments": {},
            "module_issues": {},
            "cycle_issues": {}
        }

    def get_me(self) -> Dict[str, Any]:
        return {"id": "usr-local-agent", "email": "agent@example.invalid", "first_name": "Demo", "last_name": "Agent"}

    def get_workspace(self) -> Dict[str, Any]:
        return self._data["workspace"]

    def get_projects(self) -> List[Dict[str, Any]]:
        return self._data["projects"]

    def get_states(self, project_id: Optional[str] = None) -> List[PlaneState]:
        return [PlaneState(**s) for s in self._data["states"]]

    def create_state(self, name: str, group: str, color: str = "#a0a0a0", project_id: Optional[str] = None) -> PlaneState:
        s_id = f"state-{name.lower().replace(' ', '-')}"
        st = PlaneState(id=s_id, name=name, group=group, color=color, sequence=len(self._data["states"]) + 1)
        self._data["states"].append(st.__dict__)
        self._save()
        return st

    def get_labels(self, project_id: Optional[str] = None) -> List[PlaneLabel]:
        return [PlaneLabel(**l) for l in self._data["labels"]]

    def create_label(self, name: str, color: str = "#6b7280", project_id: Optional[str] = None) -> PlaneLabel:
        for existing in self._data["labels"]:
            if existing["name"] == name:
                return PlaneLabel(**existing)
        lbl = PlaneLabel(id=f"lbl-{uuid.uuid4().hex[:8]}", name=name, color=color)
        self._data["labels"].append(lbl.__dict__)
        self._save()
        return lbl

    def get_modules(self, project_id: Optional[str] = None) -> List[PlaneModule]:
        return [PlaneModule(**m) for m in self._data["modules"]]

    def create_module(self, name: str, description: str = "", project_id: Optional[str] = None) -> PlaneModule:
        for m in self._data["modules"]:
            if m["name"] == name:
                return PlaneModule(**m)
        mod = PlaneModule(id=f"mod-{uuid.uuid4().hex[:8]}", name=name, description=description)
        self._data["modules"].append(mod.__dict__)
        self._save()
        return mod

    def get_cycles(self, project_id: Optional[str] = None) -> List[PlaneCycle]:
        return [PlaneCycle(**c) for c in self._data["cycles"]]

    def create_cycle(self, name: str, start_date: Optional[str] = None, end_date: Optional[str] = None, project_id: Optional[str] = None) -> PlaneCycle:
        for c in self._data["cycles"]:
            if c["name"] == name:
                return PlaneCycle(**c)
        cyc = PlaneCycle(id=f"cyc-{uuid.uuid4().hex[:8]}", name=name, start_date=start_date, end_date=end_date)
        self._data["cycles"].append(cyc.__dict__)
        self._save()
        return cyc

    def get_issues(self, project_id: Optional[str] = None, **filters) -> List[PlaneIssue]:
        res = []
        for i_data in self._data["issues"]:
            # Apply basic filters
            if filters.get("state_id") and i_data.get("state_id") != filters["state_id"]:
                continue
            if filters.get("parent") and i_data.get("parent_id") != filters["parent"]:
                continue
            if filters.get("cycle") and i_data.get("cycle_id") != filters["cycle"]:
                continue
            if filters.get("module") and i_data.get("module_id") != filters["module"]:
                continue
            res.append(PlaneIssue(**i_data))
        return res

    def get_issue(self, issue_id: str, project_id: Optional[str] = None) -> Optional[PlaneIssue]:
        for i_data in self._data["issues"]:
            if i_data["id"] == issue_id or i_data.get("custom_fields", {}).get("work_item_id") == issue_id:
                return PlaneIssue(**i_data)
        return None

    def create_issue(self, issue_data: Dict[str, Any], project_id: Optional[str] = None) -> PlaneIssue:
        seq = len(self._data["issues"]) + 1
        now = datetime.datetime.now().isoformat()
        issue_id = issue_data.get("id") or f"issue-{uuid.uuid4().hex[:8]}"
        obj = {
            "id": issue_id,
            "name": issue_data.get("name", ""),
            "sequence_id": seq,
            "description_html": issue_data.get("description_html", ""),
            "state_id": issue_data.get("state_id", "state-todo"),
            "state_name": issue_data.get("state_name", "Todo"),
            "priority": issue_data.get("priority", "medium"),
            "assignees": issue_data.get("assignees", []),
            "labels": issue_data.get("labels", []),
            "parent_id": issue_data.get("parent"),
            "cycle_id": issue_data.get("cycle_id"),
            "module_id": issue_data.get("module_id"),
            "start_date": issue_data.get("start_date"),
            "target_date": issue_data.get("target_date"),
            "custom_fields": issue_data.get("custom_fields", {}),
            "created_at": now,
            "updated_at": now,
        }
        self._data["issues"].append(obj)
        self._save()
        return PlaneIssue(**obj)

    def update_issue(self, issue_id: str, update_data: Dict[str, Any], project_id: Optional[str] = None) -> PlaneIssue:
        for idx, i_data in enumerate(self._data["issues"]):
            if i_data["id"] == issue_id or i_data.get("custom_fields", {}).get("work_item_id") == issue_id:
                i_data.update(update_data)
                i_data["updated_at"] = datetime.datetime.now().isoformat()
                self._save()
                return PlaneIssue(**i_data)
        raise PlaneAPIError(f"Issue {issue_id} not found", status_code=404)

    def delete_issue(self, issue_id: str, project_id: Optional[str] = None) -> bool:
        self._data["issues"] = [i for i in self._data["issues"] if i["id"] != issue_id and i.get("custom_fields", {}).get("work_item_id") != issue_id]
        self._save()
        return True

    def add_comment(self, issue_id: str, comment_html: str, project_id: Optional[str] = None) -> Dict[str, Any]:
        if issue_id not in self._data["comments"]:
            self._data["comments"][issue_id] = []
        comment = {
            "id": f"comment-{uuid.uuid4().hex[:8]}",
            "comment_html": comment_html,
            "created_at": datetime.datetime.now().isoformat()
        }
        self._data["comments"][issue_id].append(comment)
        self._save()
        return comment

    def add_issue_to_module(self, module_id: str, issue_id: str, project_id: Optional[str] = None) -> bool:
        if module_id not in self._data["module_issues"]:
            self._data["module_issues"][module_id] = []
        if issue_id not in self._data["module_issues"][module_id]:
            self._data["module_issues"][module_id].append(issue_id)
            self._save()
        return True

    def add_issue_to_cycle(self, cycle_id: str, issue_id: str, project_id: Optional[str] = None) -> bool:
        if cycle_id not in self._data["cycle_issues"]:
            self._data["cycle_issues"][cycle_id] = []
        if issue_id not in self._data["cycle_issues"][cycle_id]:
            self._data["cycle_issues"][cycle_id].append(issue_id)
            self._save()
        return True


def get_plane_client(force_mock: bool = False) -> BasePlaneClient:
    """Factory to return either real PlaneClient or MockPlaneClient."""
    if force_mock or config.mock_mode or not config.api_key:
        return MockPlaneClient()
    try:
        return PlaneClient()
    except Exception:
        return MockPlaneClient()
