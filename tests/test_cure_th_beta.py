# -*- coding: utf-8 -*-
"""乙路径：升正意图进旁路账册、双写两轨影子环境票；原子升正后破型改读温湿齐套集合。

- 意图阶段：正式 fields 与温湿边零改；
- 原子升正：落正式、成对写温度边与湿度边、预挂沉只读归档；
- 失败测乙：无湿度升正不得被破型页刷成可开压假绿；温度单边不得冒充环境齐套。
"""
from __future__ import annotations


def test_beta_intent_then_atomic_promote(fresh_db):
    from db import connect
    from services import breaks_svc, cure_gate, fields_svc

    item = fields_svc.create_item(
        {"field_no": "FIEL-B1", "pool_no": "POOL-B1", "site_c": 22.0, "status": "未齐"}, "tester")

    # 乙路径·第一段：升正意图进旁路账册，双写两轨影子环境票
    intent = fields_svc.submit_intent("FIEL-B1", 22.0, 65.0, "tester")
    assert intent["ok"] is True
    ledger = fields_svc.ledger_of("FIEL-B1")
    assert ledger["status"] == "预挂"
    assert ledger["temp_ticket"]  # 温度轨影子环境票
    assert ledger["humidity_ticket"]  # 湿度轨影子环境票
    assert ledger["temp_value"] == 22.0
    assert ledger["humidity_value"] == 65.0

    # 意图阶段：正式 fields 与温湿边零改
    assert fields_svc.get_item(item["id"])["status"] == "未齐"
    with connect() as conn:
        n = conn.execute(
            "SELECT COUNT(*) AS c FROM field_env_edge WHERE field_no='FIEL-B1'").fetchone()["c"]
    assert n == 0
    assert "FIEL-B1" not in {p["field_no"] for p in breaks_svc.todo()["pressable"]}

    # 乙路径·第二段：原子升正——落正式、成对写温度边与湿度边、预挂沉只读归档
    res = fields_svc.commit_promote("FIEL-B1", "tester")
    assert res["ok"] is True
    assert fields_svc.get_item(item["id"])["status"] == "正式"
    ledger = fields_svc.ledger_of("FIEL-B1")
    assert ledger["status"] == "已归档"

    # 环境附页：温湿齐套，账实同源（账册归档 ⟺ 边表成对且同出一账）
    annex = cure_gate.env_annex("FIEL-B1")
    assert annex["temp_c"] == 22.0
    assert annex["humidity_rh"] == 65.0
    assert annex["env_complete"] is True
    assert annex["ok"] is True
    assert annex["code"] is None
    assert annex["reconciled"] is True

    # 破型改读温湿齐套集合：可开压
    todo = breaks_svc.todo()
    assert "FIEL-B1" in {p["field_no"] for p in todo["pressable"]}

    # 归档只读：同预挂再升正只一路，重复升正同码拒绝
    again = fields_svc.promote("FIEL-B1", 22.0, 65.0, "tester")
    assert again["ok"] is False
    assert again["code"] == cure_gate.ALREADY_PROMOTED


def test_beta_no_humidity_never_false_green(fresh_db):
    """失败测乙：无湿度升正不得被破型页刷成可开压假绿；温度单边不得冒充环境齐套。"""
    from db import connect, now_iso
    from services import breaks_svc, cure_gate, fields_svc

    # 现场一：升正漏湿度 → 拒
    fields_svc.create_item(
        {"field_no": "FIEL-B2", "pool_no": "POOL-B2", "site_c": 23.0, "status": "未齐"}, "tester")
    res = fields_svc.promote("FIEL-B2", 23.0, None, "tester")
    assert res["ok"] is False

    # 现场二：旧写口硬翻正式 + 半修只写温度边（失败测甲现场：正式行在而湿度空）
    b3 = fields_svc.create_item(
        {"field_no": "FIEL-B3", "pool_no": "POOL-B3", "site_c": 19.0, "status": "未齐"}, "tester")
    fields_svc.update_status(b3["id"], "正式", "tester")
    with connect() as conn:
        conn.execute(
            "INSERT INTO field_env_edge(field_no, edge_kind, edge_value, ledger_id, status, actor, created_at)"
            " VALUES ('FIEL-B3', 'temp', 19.0, NULL, '正式', 'tester', ?)", (now_iso(),))
        conn.commit()

    todo = breaks_svc.todo()
    pressable = {p["field_no"] for p in todo["pressable"]}
    blocked = {b["field_no"]: b for b in todo["blocked"]}
    # 假绿禁止：两处现场都不得可开压
    assert "FIEL-B2" not in pressable
    assert "FIEL-B3" not in pressable  # 温度单边 ≠ 环境齐套
    assert blocked["FIEL-B2"]["code"] == cure_gate.ENV_HUMIDITY_MISSING
    assert blocked["FIEL-B3"]["code"] == cure_gate.ENV_HUMIDITY_MISSING

    # 环境附页：正式行在而湿度空 → 同码拒
    annex = cure_gate.env_annex("FIEL-B3")
    assert annex["official"] is True
    assert annex["humidity_rh"] is None
    assert annex["env_complete"] is False
    assert annex["ok"] is False
    assert annex["code"] == cure_gate.ENV_HUMIDITY_MISSING
