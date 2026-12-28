"""New files on disk replace the modules that are already in memory."""

import importlib
import os
import sys

import pytest

import fresh


@pytest.fixture
def project(tmp_path, monkeypatch):
    kept = {name: module for name, module in sys.modules.items()
            if name.partition(".")[0] in fresh.OURS + fresh.SHARED}
    for name in kept:
        monkeypatch.delitem(sys.modules, name)
    for package in fresh.OURS:
        (tmp_path / package).mkdir()
        (tmp_path / package / "__init__.py").write_text("")
    (tmp_path / "hosted" / "part.py").write_text("NAME = 'old'\n")
    monkeypatch.syspath_prepend(str(tmp_path))
    yield tmp_path
    for name in list(sys.modules):
        if name.partition(".")[0] in fresh.OURS + fresh.SHARED:
            del sys.modules[name]
    sys.modules.update(kept)


def test_changed_code_is_loaded_again(project):
    first = fresh.forget_old_code(project)
    from hosted import part
    assert part.NAME == "old"
    assert fresh.forget_old_code(project) == first
    assert sys.modules["hosted.part"] is part  # nothing changed, so nothing is loaded again

    file = project / "hosted" / "part.py"
    file.write_text("NAME = 'newer'\n")
    os.utime(file, (1, 1))
    assert fresh.forget_old_code(project) != first
    from hosted import part as again
    assert again.NAME == "newer"


def test_modules_from_before_this_check_are_dropped(project):
    importlib.import_module("hosted.part")  # an older page left no version mark
    assert "hosted.part" in sys.modules
    fresh.forget_old_code(project)
    assert "hosted.part" not in sys.modules
