# -*- coding: utf-8 -*-
"""甲路径：夹具升正漏湿度 → 整笔回滚升正，正式与边表零改，三面同拒同码。

收口四项：
1. 升正条数不增（正式行零改）；
2. 拒因在同条件详情（同条件列表同码）；
3. 湿度边空（温度边也不许单写冒充）；
4. 同预挂双升正只一路（争用测见 test_cure_th_race.py）。
"""
from __future__ import annotations

import json


def _mk_field(fields_svc, field_no, pool_no, site_c):
    return fields_svc.create_item(
        {"field_no": field_no, "pool_no": pool_no, "site_c": site_c, "status": "未齐", "note": "夹具"},
        "tester",
    )


def test_alpha_missing_humidity_rolls_back(fresh_db):
    from db import connect
    from services import breaks_svc, cure_gate, fields_svc, pools_svc

    # 夹具：同条件预挂一条（温度在、湿度未写），标养池预挂一条
    item = _mk_field(fields_svc, "FIEL-A1", "POOL-A1", 21.5)
    pools_svc.create_item(
        {"pool_no": "POOL-A1", "demold_no": "DEMO-A1", "pool_c": 20.0, "status": "待入"}, "tester")
    before = fields_svc.summarize()["by_status"].get("正式", 0)

    # 升正写口：夹具漏湿度
    res = fields_svc.promote("FIEL-A1", 21.5, None, "tester")
    assert res["ok"] is False
    assert res["code"] == cure_gate.ENV_HUMIDITY_MISSING

    # 收口一：升正条数不增；甲路径整笔回滚，正式与边表零改
    assert fields_svc.summarize()["by_status"].get("正式", 0) == before
    assert fields_svc.get_item(item["id"])["status"] == "未齐"
    with connect() as conn:
        n_edges = conn.execute(
            "SELECT COUNT(*) AS c FROM field_env_edge WHERE field_no='FIEL-A1'").fetchone()["c"]
    assert n_edges == 0  # 湿度边空，温度边也不许单写

    # 收口三：环境附页跨表联查——湿度边空，同码
    annex = cure_gate.env_annex("FIEL-A1")
    assert annex["humidity_rh"] is None
    assert annex["env_complete"] is False
    assert annex["ok"] is False
    assert annex["code"] == cure_gate.ENV_HUMIDITY_MISSING
    assert annex["reconciled"] is True  # 账实同源：拒笔在册、边表零改

    # 收口二：拒因在同条件详情（同条件列表同拒同码）
    listed = {r["field_no"]: r for r in fields_svc.list_items()}
    assert listed["FIEL-A1"]["promote_reject_code"] == cure_gate.ENV_HUMIDITY_MISSING
    assert "湿度" in (listed["FIEL-A1"]["promote_reject_reason"] or "")

    # 第三面：破型待办同码，读环境为空，不得可开压
    todo = breaks_svc.todo()
    blocked = {b["field_no"]: b for b in todo["blocked"]}
    assert blocked["FIEL-A1"]["code"] == cure_gate.ENV_HUMIDITY_MISSING
    assert blocked["FIEL-A1"]["humidity_rh"] is None  # 抗压破型读环境为空
    assert "FIEL-A1" not in {p["field_no"] for p in todo["pressable"]}

    # 标养仍见预挂：拒笔不得惊动邻工序
    pool = [p for p in pools_svc.list_items() if p["pool_no"] == "POOL-A1"][0]
    assert pool["status"] == "待入"


def test_alpha_three_views_same_code_over_http(fresh_db):
    """三面（同条件列表 / 环境附页 / 破型待办）必须同拒同码，HTTP 层同码。"""
    import http_core
    from auth import login
    from services import cure_gate, fields_svc
    from session_util import COOKIE

    _mk_field(fields_svc, "FIEL-A2", "POOL-A2", 20.0)
    tok = login("dispatcher", "conccure")
    cookies = {COOKIE: tok}

    st, body, *_ = http_core.handle(
        "POST", "/api/fields/promote", {"field_no": "FIEL-A2", "temp_c": 20.0}, cookies, {})
    assert st == 409
    assert json.loads(body)["code"] == cure_gate.ENV_HUMIDITY_MISSING

    st, body, *_ = http_core.handle("GET", "/api/fields", None, cookies, {})
    assert st == 200
    items = {r["field_no"]: r for r in json.loads(body)["items"]}
    assert items["FIEL-A2"]["promote_reject_code"] == cure_gate.ENV_HUMIDITY_MISSING

    st, body, *_ = http_core.handle("GET", "/api/gate/env-annex?field_no=FIEL-A2", None, cookies, {})
    assert st == 200
    assert json.loads(body)["code"] == cure_gate.ENV_HUMIDITY_MISSING

    st, body, *_ = http_core.handle("GET", "/api/breaks/todo", None, cookies, {})
    assert st == 200
    blocked = {b["field_no"]: b for b in json.loads(body)["blocked"]}
    assert blocked["FIEL-A2"]["code"] == cure_gate.ENV_HUMIDITY_MISSING
