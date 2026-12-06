# -*- coding: utf-8 -*-
"""联读门闩 · 混凝土试块养护台。"""
from __future__ import annotations
from typing import Any
from db import connect

# 三面同拒同码：同条件列表 / 环境附页 / 破型待办共用同一套拒码
ENV_HUMIDITY_MISSING = "ENV_HUMIDITY_MISSING"  # 湿度边未写，升正整笔回滚
ENV_TEMP_MISSING = "ENV_TEMP_MISSING"          # 温度边缺失（账实不符兜底）
ALREADY_PROMOTED = "ALREADY_PROMOTED"          # 同预挂双升正，只一路进正式


def snapshot(ref: str = "") -> dict[str, Any]:
    with connect() as conn:
        packs = {
        "casts": conn.execute("SELECT * FROM cast_batch ORDER BY id DESC LIMIT 8").fetchall(),
        "demolds": conn.execute("SELECT * FROM demold_mark ORDER BY id DESC LIMIT 8").fetchall(),
        "pools": conn.execute("SELECT * FROM std_pool ORDER BY id DESC LIMIT 8").fetchall(),
        "fields": conn.execute("SELECT * FROM field_cure ORDER BY id DESC LIMIT 8").fetchall(),
        "breaks": conn.execute("SELECT * FROM break_test ORDER BY id DESC LIMIT 8").fetchall(),
        "grades": conn.execute("SELECT * FROM strength_grade ORDER BY id DESC LIMIT 8").fetchall(),
        "ages": conn.execute("SELECT * FROM age_ledger ORDER BY id DESC LIMIT 8").fetchall(),
        "reports": conn.execute("SELECT * FROM report_issue ORDER BY id DESC LIMIT 8").fetchall(),
        }
    out = {k: [dict(r) for r in rows] for k, rows in packs.items()}
    checks = []
    for k, rows in out.items():
        ok = bool(rows)
        checks.append({
            "title": k,
            "ok": ok,
            "detail": ("已有记录" if ok else "尚无记录") + (f" · 引用={ref}" if ref else ""),
        })
    from services.rules import rules_bundle
    return {
        "ref": ref,
        "pages": out,
        "rules": rules_bundle(),
        "readiness": {
            "summary_zh": "联读齐套概览（基线占位，功能题再钉门闩）",
            "checks": checks,
        },
    }


def triage() -> dict[str, Any]:
    items = []
    snap = snapshot()
    for c in snap["readiness"]["checks"]:
        if not c["ok"]:
            items.append({"kind": "缺册", "ref": c["title"], "text": c["detail"]})
    from services.rules import all_rule_entries
    for e in all_rule_entries():
        if e.get("status") in {"草稿", "试焙", "试煮", "试凝", "试拆", "试配", "失败"}:
            items.append({"kind": "规则提示", "ref": e["slug"], "text": e["hint"]})
    return {"count": len(items), "items": items}


def board() -> dict[str, Any]:
    t = triage()
    from services.rules import rules_bundle
    return {"title": '混凝土试块养护台', "triage": t, "chain": '试块浇筑 → 拆模编号 → 标养入池 → 同条件养护 → 抗压破型 → 强度评定 → 龄期台账 → 报告签发', "rules": rules_bundle()}


def env_complete_set() -> dict[str, dict[str, Any]]:
    """温湿齐套集合：环境边跨表联查的唯一读引用（账实同源，禁两套读引用并写）。

    温度边、湿度边必须成对齐全才算环境齐套；温度单边不得冒充环境齐套。
    """
    with connect() as conn:
        rows = conn.execute(
            """
            SELECT f.field_no AS field_no, f.status AS field_status,
                   MAX(CASE WHEN e.edge_kind='temp' THEN e.edge_value END) AS temp_c,
                   MAX(CASE WHEN e.edge_kind='humidity' THEN e.edge_value END) AS humidity_rh
            FROM field_cure f
            LEFT JOIN field_env_edge e ON e.field_no = f.field_no
            GROUP BY f.field_no, f.status
            """
        ).fetchall()
    out: dict[str, dict[str, Any]] = {}
    for r in rows:
        d = dict(r)
        d["env_complete"] = d["temp_c"] is not None and d["humidity_rh"] is not None
        out[d["field_no"]] = d
    return out


def env_annex(field_no: str) -> dict[str, Any]:
    """环境附页：跨表联查 + 旁路账册双写对账（账实同源）。"""
    field_no = (field_no or "").strip()
    with connect() as conn:
        f = conn.execute("SELECT * FROM field_cure WHERE field_no=?", (field_no,)).fetchone()
        edges = conn.execute(
            "SELECT edge_kind, edge_value, ledger_id FROM field_env_edge WHERE field_no=?",
            (field_no,),
        ).fetchall()
        led = conn.execute(
            "SELECT * FROM promote_ledger WHERE field_no=? ORDER BY id DESC LIMIT 1",
            (field_no,),
        ).fetchone()
        arch = conn.execute(
            "SELECT * FROM promote_ledger WHERE field_no=? AND status='已归档' ORDER BY id DESC LIMIT 1",
            (field_no,),
        ).fetchone()
    if not f:
        return {"field_no": field_no, "found": False, "ok": False, "code": "FIELD_MISSING",
                "reason": "同条件记录不存在"}
    have = {e["edge_kind"]: e["edge_value"] for e in edges}
    ledger_ids = {e["ledger_id"] for e in edges}
    env_complete = "temp" in have and "humidity" in have
    official = f["status"] == "正式"
    code = None
    reason = None
    if not env_complete:
        if "humidity" not in have:
            code, reason = ENV_HUMIDITY_MISSING, "湿度边未写，环境不齐套"
        else:
            code, reason = ENV_TEMP_MISSING, "温度边缺失，环境不齐套"
    ledger = dict(led) if led else None
    # 双写对账（账实同源）：归档账 ↔ 边表成对且同出一账；拒笔/预挂不落边表。
    # 争用下一归档一拒时，拒笔只是输家留痕，不破坏账实同源。
    if edges:
        reconciled = (
            arch is not None
            and official
            and env_complete
            and ledger_ids == {arch["id"]}
        )
    else:
        reconciled = arch is None
    return {
        "field_no": field_no,
        "found": True,
        "field_status": f["status"],
        "official": official,
        "temp_c": have.get("temp"),
        "humidity_rh": have.get("humidity"),
        "env_complete": env_complete,
        "ok": official and env_complete,
        "code": code,
        "reason": reason,
        "ledger": ledger,
        "reconciled": reconciled,
    }
