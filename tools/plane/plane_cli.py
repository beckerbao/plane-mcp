#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import sys
from pathlib import Path
root_dir = str(Path(__file__).resolve().parent.parent.parent)
if root_dir not in sys.path:
    sys.path.insert(0, root_dir)

from tools.plane.cli import main

if __name__ == "__main__":
    main()
