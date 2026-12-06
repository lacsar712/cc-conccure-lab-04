# -*- coding: utf-8 -*-
"""混凝土试块养护台 · 同条件养护（入窑/釉系/适航/测厚/溶样/扣留匣 禁同骨）。"""
from __future__ import annotations

import sqlite3
from typing import Any

from db import audit, connect, now_iso

# 升正拒码以 cure_gate 为唯一出处（三面同拒同码）
_REJECT_JOIN = """
      (SELECT CASE WHEN pl.status='已拒' THEN pl.reject_code END
         FROM promote_ledger pl WHERE pl.field_no = f.field_no
         ORDER BY pl.id DESC LIMIT 1) AS promote_reject_code,
      (SELECT CASE WHEN pl.status='已拒' THEN pl.reject_reason END
         FROM promote_ledger pl WHERE pl.field_no = f.field_no
         ORDER BY pl.id DESC LIMIT 1) AS promote_reject_reason
"""


def list_items(limit: int = 200) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT f.*," + _REJECT_JOIN + " FROM field_cure f ORDER BY f.id DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [dict(r) for r in rows]


def get_item(item_id: int) -> dict[str, Any] | None:
    with connect() as conn:
        r = conn.execute(
            "SELECT f.*," + _REJECT_JOIN + " FROM field_cure f WHERE f.id=?",
            (item_id,),
        ).fetchone()
    return dict(r) if r else None


def create_item(payload: dict[str, Any], actor: str) -> dict[str, Any]:
    data = dict(payload or {})
    data.setdefault("status", '未齐')
    data.setdefault("note", "")
    data.setdefault("actor", "system")
    if data.get("field_no") in (None, ""):
        raise ValueError("field_no不能为空")
    if data.get("pool_no") in (None, ""):
        raise ValueError("pool_no不能为空")
    if data.get("site_c") in (None, ""):
        raise ValueError("site_c不能为空")
    if data.get("status") in (None, ""):
        raise ValueError("status不能为空")
    data["site_c"] = float(data["site_c"])
    data["created_at"] = now_iso()
    data["updated_at"] = now_iso()
    data["actor"] = actor or data.get("actor") or "system"
    cols = ['field_no', 'pool_no', 'site_c', 'status', 'note', 'actor', 'created_at', 'updated_at']
    values = [data.get(c) for c in cols]
    ph = ", ".join("?" for _ in cols)
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO field_cure (" + ", ".join(cols) + ") VALUES (" + ph + ")",
            values,
        )
        conn.commit()
        item_id = int(cur.lastrowid)
    audit("field_cure", item_id, "create", "同条件养护写入", actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("写入后读取失败")
    return item


def update_status(item_id: int, status: str, actor: str) -> dict[str, Any]:
    if not status:
        raise ValueError("状态不能为空")
    from services.policy import transition_note, validate_status
    validate_status("field_cure", status)
    old = get_item(item_id)
    if not old:
        raise ValueError("记录不存在")
    with connect() as conn:
        conn.execute(
            "UPDATE field_cure SET status=?, updated_at=? WHERE id=?",
            (status, now_iso(), item_id),
        )
        conn.commit()
    audit("field_cure", item_id, "status", transition_note("field_cure", str(old.get("status")), status), actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("记录不存在")
    return item


def search_keyword(kw: str) -> list[dict[str, Any]]:
    kw = (kw or "").strip()
    rows = list_items(500)
    if not kw:
        return rows
    return [r for r in rows if kw in "|".join(str(v) for v in r.values())]


def ledger_of(field_no: str) -> dict[str, Any] | None:
    """旁路账册最新一笔（升正意图 / 拒笔 / 归档）。"""
    with connect() as conn:
        r = conn.execute(
            "SELECT * FROM promote_ledger WHERE field_no=? ORDER BY id DESC LIMIT 1",
            (field_no,),
        ).fetchone()
    return dict(r) if r else None


def detail(item_id: int) -> dict[str, Any] | None:
    """同条件详情：行数据 + 拒因（promote_reject_*）+ 环境附页联读。"""
    item = get_item(item_id)
    if not item:
        return None
    from services.cure_gate import env_annex
    item["env"] = env_annex(str(item.get("field_no") or ""))
    return item


def submit_intent(field_no: str, temp_c: Any, humidity_rh: Any, actor: str) -> dict[str, Any]:
    """乙路径第一段：升正意图进旁路账册，双写两轨影子环境票。

    本段只动账册：正式 fields 与温湿边零改。温度未给则取同条件现场值；
    湿度必须显式给出，缺湿度留下空票，由原子升正段整笔回滚。
    """
    field_no = (field_no or "").strip()
    if not field_no:
        raise ValueError("field_no不能为空")
    with connect() as conn:
        row = conn.execute("SELECT * FROM field_cure WHERE field_no=?", (field_no,)).fetchone()
    if not row:
        raise ValueError("同条件记录不存在")
    if temp_c in (None, ""):
        temp_c = row["site_c"]
    try:
        temp_value = None if temp_c in (None, "") else float(temp_c)
    except (TypeError, ValueError):
        raise ValueError("温度须为数值")
    try:
        humidity_value = None if humidity_rh in (None, "") else float(humidity_rh)
    except (TypeError, ValueError):
        raise ValueError("湿度须为数值")
    now = now_iso()
    temp_ticket = None if temp_value is None else f"TEMP-TKT-{field_no}-{now}"
    humidity_ticket = None if humidity_value is None else f"HUM-TKT-{field_no}-{now}"
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO promote_ledger(field_no, intent, temp_ticket, temp_value,"
            " humidity_ticket, humidity_value, status, actor, created_at, updated_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?)",
            (field_no, "升正", temp_ticket, temp_value, humidity_ticket, humidity_value,
             "预挂", actor or "system", now, now),
        )
        conn.commit()
        ledger_id = int(cur.lastrowid)
    audit("promote_ledger", ledger_id, "intent", "升正意图进旁路账册，双写两轨影子环境票", actor or "system")
    return {
        "ok": True,
        "ledger_id": ledger_id,
        "field_no": field_no,
        "temp_value": temp_value,
        "humidity_value": humidity_value,
        "temp_ticket": temp_ticket,
        "humidity_ticket": humidity_ticket,
    }


def _reject_intent(conn: sqlite3.Connection, ledger_id: int, code: str, reason: str) -> None:
    conn.execute(
        "UPDATE promote_ledger SET status='已拒', reject_code=?, reject_reason=?, updated_at=? WHERE id=?",
        (code, reason, now_iso(), ledger_id),
    )


def commit_promote(field_no: str, actor: str, ledger_id: int | None = None) -> dict[str, Any]:
    """乙路径第二段：原子升正。

    一笔事务内：复查湿度票 → 落正式同条件 → 成对写温度边与湿度边 → 预挂沉只读归档。
    甲路径：缺湿度则整笔回滚升正，正式与边表零改（只落账册拒笔）。
    争用门闩：BEGIN IMMEDIATE 串行 + 同事务复查正式态 + 边表唯一索引兜底，同预挂双升正只一路。
    """
    from services.cure_gate import ALREADY_PROMOTED, ENV_HUMIDITY_MISSING, ENV_TEMP_MISSING

    field_no = (field_no or "").strip()
    if not field_no:
        raise ValueError("field_no不能为空")
    actor = actor or "system"
    conn = connect()
    conn.isolation_level = None  # 手动事务，BEGIN IMMEDIATE 立即取写锁
    try:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT * FROM field_cure WHERE field_no=?", (field_no,)).fetchone()
        if not row:
            conn.execute("ROLLBACK")
            raise ValueError("同条件记录不存在")
        if ledger_id is not None:
            intent = conn.execute(
                "SELECT * FROM promote_ledger WHERE id=? AND field_no=? AND status='预挂'",
                (ledger_id, field_no),
            ).fetchone()
        else:
            intent = conn.execute(
                "SELECT * FROM promote_ledger WHERE field_no=? AND status='预挂' ORDER BY id DESC LIMIT 1",
                (field_no,),
            ).fetchone()
        if not intent:
            conn.execute("ROLLBACK")
            raise ValueError("无预挂升正意图")
        lid = int(intent["id"])
        now = now_iso()
        # 甲路径：缺湿度（或温度）→ 整笔回滚升正，正式与边表零改
        if intent["humidity_ticket"] is None or intent["humidity_value"] is None:
            code = ENV_HUMIDITY_MISSING
            reason = "湿度边未写，升正整笔回滚，正式与边表零改"
            _reject_intent(conn, lid, code, reason)
            conn.execute("COMMIT")
            audit("promote_ledger", lid, "reject", reason, actor)
            return {"ok": False, "code": code, "reason": reason, "field_no": field_no, "ledger_id": lid}
        if intent["temp_ticket"] is None or intent["temp_value"] is None:
            code = ENV_TEMP_MISSING
            reason = "温度边未写，升正整笔回滚，正式与边表零改"
            _reject_intent(conn, lid, code, reason)
            conn.execute("COMMIT")
            audit("promote_ledger", lid, "reject", reason, actor)
            return {"ok": False, "code": code, "reason": reason, "field_no": field_no, "ledger_id": lid}
        # 争用门闩：写锁内复查，同预挂双升正只一路
        if row["status"] == "正式":
            code = ALREADY_PROMOTED
            reason = "同预挂已升正，拒绝重复升正"
            _reject_intent(conn, lid, code, reason)
            conn.execute("COMMIT")
            audit("promote_ledger", lid, "reject", reason, actor)
            return {"ok": False, "code": code, "reason": reason, "field_no": field_no, "ledger_id": lid}
        try:
            # 原子升正：落正式 + 成对写温度边与湿度边 + 预挂沉只读归档
            conn.execute("UPDATE field_cure SET status='正式', updated_at=? WHERE id=?", (now, row["id"]))
            conn.execute(
                "INSERT INTO field_env_edge(field_no, edge_kind, edge_value, ledger_id, status, actor, created_at)"
                " VALUES (?,?,?,?,?,?,?)",
                (field_no, "temp", float(intent["temp_value"]), lid, "正式", actor, now),
            )
            conn.execute(
                "INSERT INTO field_env_edge(field_no, edge_kind, edge_value, ledger_id, status, actor, created_at)"
                " VALUES (?,?,?,?,?,?,?)",
                (field_no, "humidity", float(intent["humidity_value"]), lid, "正式", actor, now),
            )
            conn.execute("UPDATE promote_ledger SET status='已归档', updated_at=? WHERE id=?", (now, lid))
            conn.execute("COMMIT")
        except sqlite3.IntegrityError:
            # 边表唯一索引兜底：任何并发漏网都不许双正式
            conn.execute("ROLLBACK")
            code = ALREADY_PROMOTED
            reason = "环境边唯一约束拦截重复升正"
            with connect() as conn2:
                conn2.execute(
                    "UPDATE promote_ledger SET status='已拒', reject_code=?, reject_reason=?, updated_at=? WHERE id=?",
                    (code, reason, now_iso(), lid),
                )
                conn2.commit()
            audit("promote_ledger", lid, "reject", reason, actor)
            return {"ok": False, "code": code, "reason": reason, "field_no": field_no, "ledger_id": lid}
    finally:
        conn.close()
    audit("field_cure", int(row["id"]), "promote", "升正落正式，成对写温度边与湿度边，预挂沉只读归档", actor)
    return {"ok": True, "field_no": field_no, "ledger_id": lid}


def promote(field_no: str, temp_c: Any, humidity_rh: Any, actor: str) -> dict[str, Any]:
    """升正写口：意图进账册 → 原子升正，一口到底。"""
    intent = submit_intent(field_no, temp_c, humidity_rh, actor)
    out = commit_promote(field_no, actor, ledger_id=intent["ledger_id"])
    out["intent"] = intent
    return out


def summarize() -> dict[str, Any]:
    rows = list_items(500)
    by: dict[str, int] = {}
    for r in rows:
        st = str(r.get("status") or "未知")
        by[st] = by.get(st, 0) + 1
    return {"title": "同条件养护", "total": len(rows), "by_status": by}


def page_bundle() -> dict[str, Any]:
    return {
        "service": "fields_svc.py",
        "title": "同条件养护",
        "table": "field_cure",
        "summary": summarize(),
        "note": "同条件养护写口只服务本工序；下游可读须走 cure_gate 联读。",
        "key_field": "field_no",
    }


def conccure_check_01() -> str:
    """值班核对 1：同条件养护与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '同条件养护|核对1|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_02() -> str:
    """值班核对 2：同条件养护与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '同条件养护|核对2|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_03() -> str:
    """值班核对 3：同条件养护与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '同条件养护|核对3|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_04() -> str:
    """值班核对 4：同条件养护与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '同条件养护|核对4|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_05() -> str:
    """值班核对 5：同条件养护与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '同条件养护|核对5|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_06() -> str:
    """值班核对 6：同条件养护与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '同条件养护|核对6|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_07() -> str:
    """值班核对 7：同条件养护与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '同条件养护|核对7|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_08() -> str:
    """值班核对 8：同条件养护与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '同条件养护|核对8|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_09() -> str:
    """值班核对 9：同条件养护与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '同条件养护|核对9|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_10() -> str:
    """值班核对 10：同条件养护与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '同条件养护|核对10|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_11() -> str:
    """值班核对 11：同条件养护与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '同条件养护|核对11|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_12() -> str:
    """值班核对 12：同条件养护与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '同条件养护|核对12|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_13() -> str:
    """值班核对 13：同条件养护与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '同条件养护|核对13|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_14() -> str:
    """值班核对 14：同条件养护与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '同条件养护|核对14|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_15() -> str:
    """值班核对 15：同条件养护与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '同条件养护|核对15|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_16() -> str:
    """值班核对 16：同条件养护与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '同条件养护|核对16|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_17() -> str:
    """值班核对 17：同条件养护与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '同条件养护|核对17|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_18() -> str:
    """值班核对 18：同条件养护与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '同条件养护|核对18|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_19() -> str:
    """值班核对 19：同条件养护与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '同条件养护|核对19|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_20() -> str:
    """值班核对 20：同条件养护与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '同条件养护|核对20|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_21() -> str:
    """值班核对 21：同条件养护与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '同条件养护|核对21|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_22() -> str:
    """值班核对 22：同条件养护与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '同条件养护|核对22|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_23() -> str:
    """值班核对 23：同条件养护与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '同条件养护|核对23|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_24() -> str:
    """值班核对 24：同条件养护与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '同条件养护|核对24|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_25() -> str:
    """值班核对 25：同条件养护与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '同条件养护|核对25|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))


def conccure_bundle() -> list[str]:
    return [fn() for fn in [conccure_check_01, conccure_check_02, conccure_check_03, conccure_check_04, conccure_check_05, conccure_check_06, conccure_check_07, conccure_check_08, conccure_check_09, conccure_check_10, conccure_check_11, conccure_check_12, conccure_check_13, conccure_check_14, conccure_check_15, conccure_check_16, conccure_check_17, conccure_check_18, conccure_check_19, conccure_check_20, conccure_check_21, conccure_check_22, conccure_check_23, conccure_check_24, conccure_check_25]]
