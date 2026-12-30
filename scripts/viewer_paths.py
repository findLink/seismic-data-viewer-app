"""Resolve bundled data without depending on the process working directory."""
from pathlib import Path
import sys


def bundle_root():
    return Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parents[1]))


def notices_path():
    root = bundle_root()
    return root / 'legal/THIRD_PARTY_NOTICES.txt' if getattr(sys, 'frozen', False) else root / 'THIRD_PARTY_NOTICES.txt'


def asset_path(name):
    root = bundle_root()
    return root / 'assets' / name if getattr(sys, 'frozen', False) else root / 'release/assets' / name
