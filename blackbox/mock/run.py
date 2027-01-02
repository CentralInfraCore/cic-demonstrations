# SPDX-License-Identifier: CC-BY-NC-SA-4.0
"""Launcher: python3 -I mock/run.py ...  (isolated mode drops the script directory from sys.path, so it is added here on purpose)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ociprov.__main__ import main  # noqa: E402

main()
