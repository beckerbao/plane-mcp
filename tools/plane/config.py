# -*- coding: utf-8 -*-
"""
Plane Tool Configuration
========================
Loads configuration from environment variables or .env files.
"""

import os
from pathlib import Path
from dataclasses import dataclass

# Resolve from the repository, not from the MCP client's working directory.
PROJECT_ROOT = Path(__file__).resolve().parents[2]

def load_env_file(env_path: Path):
    if not env_path.is_file():
        return
    with open(env_path, 'r', encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith('#') or '=' not in line:
                continue
            key, val = line.split('=', 1)
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = val

# Load .env from tools/plane/.env then root .env
load_env_file(PROJECT_ROOT / 'tools' / 'plane' / '.env')
load_env_file(PROJECT_ROOT / '.env')

@dataclass
class PlaneConfig:
    api_key: str = os.getenv('PLANE_API_KEY', '')
    base_url: str = os.getenv('PLANE_BASE_URL', 'https://api.plane.so').rstrip('/')
    workspace_slug: str = os.getenv('PLANE_WORKSPACE_SLUG', 'demo-workspace')
    project_id: str = os.getenv('PLANE_PROJECT_ID', 'demo-project')
    project_name: str = os.getenv('PLANE_PROJECT_NAME', 'Plane MCP Demo')
    mock_mode: bool = os.getenv('PLANE_MOCK_MODE', '').lower() in ('1', 'true', 'yes') or not bool(os.getenv('PLANE_API_KEY'))
    delivery_plan_path: Path = Path(os.getenv('DELIVERY_PLAN_PATH', str(PROJECT_ROOT / 'examples' / 'delivery-plan.md')))
    mock_db_path: Path = PROJECT_ROOT / 'tools' / 'plane' / '.plane_mock_db.json'

config = PlaneConfig()
