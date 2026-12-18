# -*- coding: utf-8 -*-
"""
Data Models for Plane Tool Integration
======================================
"""

from dataclasses import dataclass, field, asdict
from typing import Optional, List, Dict, Any

@dataclass
class PlaneState:
    id: str
    name: str
    group: str  # backlog, unstarted, started, completed, cancelled
    color: str = "#a0a0a0"
    sequence: int = 0

@dataclass
class PlaneLabel:
    id: str
    name: str
    color: str = "#6b7280"

@dataclass
class PlaneModule:
    id: str
    name: str
    description: str = ""
    status: str = "planned"

@dataclass
class PlaneCycle:
    id: str
    name: str
    start_date: Optional[str] = None
    end_date: Optional[str] = None

@dataclass
class PlaneIssue:
    id: str
    name: str
    sequence_id: int = 0
    description_html: str = ""
    state_id: Optional[str] = None
    state_name: str = "Todo"
    priority: str = "medium"  # urgent, high, medium, low, none
    assignees: List[str] = field(default_factory=list)
    labels: List[str] = field(default_factory=list)
    parent_id: Optional[str] = None
    cycle_id: Optional[str] = None
    module_id: Optional[str] = None
    start_date: Optional[str] = None
    target_date: Optional[str] = None
    custom_fields: Dict[str, Any] = field(default_factory=dict)
    created_at: Optional[str] = None
    updated_at: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

@dataclass
class DeliveryTask:
    work_item_id: str
    item_type: str  # "Epic" or "Task"
    parent_epic: str
    title: str
    category: str
    assignee: str
    module: str
    labels: List[str] = field(default_factory=list)
    due_date: str = ""
    dod: str = ""
    cycle: str = "Cycle 01"
    session_date: Optional[str] = None
    session_slot: Optional[str] = None
    venue: Optional[str] = None
    focus_topic: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
