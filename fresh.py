"""Notices a code update while the server keeps running.

Streamlit Cloud puts new files over the old ones and does not restart Python. If nobody has the
page open at that moment, the new ``streamlit_app.py`` meets the old modules in memory and the
import fails. So the page asks here first, and old modules are loaded again.
"""

import hashlib
import importlib
import os
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).parent
OURS = ("hosted", "core", "apps", "attacks", "payrekha")
# Its counters are registered once for each process, so it has to start again with our code.
SHARED = ("prometheus_client",)


def code_version(root: Path = ROOT) -> str:
    seen = hashlib.sha256()
    for package in OURS:
        for folder, inside, files in os.walk(root / package):
            inside[:] = sorted(set(inside) - {"node_modules", "dist", "__pycache__"})
            for name in sorted(files):
                if name.endswith((".py", ".css", ".json")):
                    file = os.stat(os.path.join(folder, name))
                    seen.update(f"{folder}/{name} {file.st_mtime_ns} {file.st_size}".encode())
    return seen.hexdigest()


def forget_old_code(root: Path = ROOT) -> str:
    """Drop our modules if their files changed. Returns the version of the code on disk."""
    # This file can be loaded again too, so the lock has to live somewhere that stays.
    lock = sys.__dict__.setdefault("_payrekha_lock", threading.Lock())
    with lock:
        version = code_version(root)
        loaded = sys.modules.get("hosted")
        if loaded is not None and getattr(loaded, "VERSION", None) != version:
            for name in list(sys.modules):
                if name.partition(".")[0] in OURS + SHARED:
                    del sys.modules[name]
            importlib.invalidate_caches()
        importlib.import_module("hosted").__dict__["VERSION"] = version
    return version
