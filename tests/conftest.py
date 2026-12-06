# -*- coding: utf-8 -*-
"""测试公共夹具：每用例一座独立库。"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))


@pytest.fixture()
def fresh_db(tmp_path, monkeypatch):
    """CONCCURE_DATA 指到 tmp_path，并同步 db 模块常量（模块级缓存在 import 时定型）。"""
    monkeypatch.setenv("CONCCURE_DATA", str(tmp_path))
    import db
    monkeypatch.setattr(db, "DATA", tmp_path)
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "conccure.sqlite3")
    from seed import seed_data
    seed_data()
    return tmp_path
