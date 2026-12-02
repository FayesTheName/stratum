#!/usr/bin/env python3
"""Start Stratum:  python3 run.py   (Python 3.9+, no third-party packages required)."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from server.app import main

if __name__ == "__main__":
    main()
