# -*- coding: utf-8 -*-
"""争用失败测：同预挂双会话双请求并发升正，只一路进正式，不得双正式。

温湿成对、并发双请求、双会话：两个 dispatcher 会话同时点升正，
升正条数只能 +1，温度边/湿度边各一条，账册一归档一拒。
"""
from __future__ import annotations

import json
import threading


def test_race_double_promote_single_official(fresh_db):
    import http_core
    from auth import login
    from db import connect
    from services import cure_gate, fields_svc
    from session_util import COOKIE

    fields_svc.create_item(
        {"field_no": "FIEL-R1", "pool_no": "POOL-R1", "site_c": 20.5, "status": "未齐"}, "tester")

    tok1 = login("dispatcher", "conccure")  # 会话一
    tok2 = login("dispatcher", "conccure")  # 会话二
    barrier = threading.Barrier(2)
    results = []

    def fire(tok):
        barrier.wait()
        st, body, *_ = http_core.handle(
            "POST", "/api/fields/promote",
            {"field_no": "FIEL-R1", "temp_c": 20.5, "humidity_rh": 58.0},
            {COOKIE: tok}, {})
        results.append((st, json.loads(body)))

    threads = [threading.Thread(target=fire, args=(t,)) for t in (tok1, tok2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    # 同预挂双升正只一路：一成一拒
    oks = [r for r in results if r[0] == 200]
    rejects = [r for r in results if r[0] == 409]
    assert len(oks) == 1, f"应只一路升正，实际响应={results}"
    assert len(rejects) == 1, f"另一路必须同码拒绝，实际响应={results}"
    assert rejects[0][1]["code"] == cure_gate.ALREADY_PROMOTED

    # 不得双正式：正式行一条、温度边/湿度边各一条
    item = [r for r in fields_svc.list_items() if r["field_no"] == "FIEL-R1"][0]
    assert item["status"] == "正式"
    with connect() as conn:
        edges = conn.execute(
            "SELECT edge_kind, COUNT(*) AS c FROM field_env_edge"
            " WHERE field_no='FIEL-R1' GROUP BY edge_kind").fetchall()
        ledger = conn.execute(
            "SELECT status, COUNT(*) AS c FROM promote_ledger"
            " WHERE field_no='FIEL-R1' GROUP BY status").fetchall()
    assert {e["edge_kind"]: e["c"] for e in edges} == {"temp": 1, "humidity": 1}
    counts = {row["status"]: row["c"] for row in ledger}
    assert counts.get("已归档") == 1  # 赢的一路沉只读归档
    assert counts.get("已拒") == 1    # 输的一路同码落账

    # 账实同源：归档账 ↔ 成对边
    annex = cure_gate.env_annex("FIEL-R1")
    assert annex["ok"] is True
    assert annex["reconciled"] is True
