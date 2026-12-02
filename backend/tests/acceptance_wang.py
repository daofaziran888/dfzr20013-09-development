#!/usr/bin/env python3
"""王家候补转正场景的 HTTP 验收脚本（仅用标准库）。

用法：
    # 先启动后端（见 tests/run_acceptance.sh，或手动 ./run.sh）
    python3 tests/acceptance_wang.py                # 默认 http://127.0.0.1:8000
    BASE_URL=http://127.0.0.1:8000 python3 tests/acceptance_wang.py

脚本会先调用 /api/seating/reset 把场景重置为种子状态，然后按任务书验收主线驱动：
  王家第三人补报 -> 重复回复幂等 -> 候补转正撞上 8 桌两席退回/9 桌一空席
  -> 临时接待周敏被拒 -> 联系人王建国接受拆桌 -> 接待林岚发落桌通知
  -> 重发找回上次结果 -> 后厨确认餐数 -> 一致性核对。
最后分别打印三个验收问题的结论：能否发通知、通知在哪几桌、后厨餐数。
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from typing import Any

BASE_URL = os.environ.get("BASE_URL", "http://127.0.0.1:8000").rstrip("/")

FAILURES: list[str] = []
CHECKS = 0
LAST_NOTICE: dict[str, Any] | None = None
LAST_KITCHEN: dict[str, Any] | None = None


def check(label: str, condition: bool, detail: str = "") -> None:
    global CHECKS
    CHECKS += 1
    print(f"[{'PASS' if condition else 'FAIL'}] {label}" + (f"  -- {detail}" if detail and not condition else ""))
    if not condition:
        FAILURES.append(f"{label}: {detail}")


def call(method: str, path: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
    url = f"{BASE_URL}{path}"
    data = None
    headers = {"Content-Type": "application/json"}
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            raw = resp.read().decode("utf-8")
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return {"ok": False, "http_status": exc.code, "message": raw[:300]}
    except urllib.error.URLError as exc:
        raise SystemExit(f"无法连接后端 {url}：{exc.reason}。请先启动服务（backend/run.sh）。")


def main() -> int:
    global LAST_NOTICE, LAST_KITCHEN

    health = call("GET", "/api/health")
    check("后端健康检查", health.get("ok") is True, str(health))

    reset = call("POST", "/api/seating/reset", {})
    check("场景重置成功", reset.get("ok") is True, str(reset)[:300])

    state = call("GET", "/api/seating/state")
    wang = next(f for f in state["families"] if f["id"] == "F-WANG")
    t8 = next(t for t in state["tables"] if t["table_no"] == 8)
    t9 = next(t for t in state["tables"] if t["table_no"] == 9)
    check("种子：王家答复中(2/3)", wang["status"] == "答复中" and wang["replied_count"] == 2, wang["status"])
    check("种子：8桌退回2席[7,8]",
          t8["counts"].get("returned") == 2
          and [s["seat_no"] for s in t8["seats"] if s["state"] == "returned"] == [7, 8],
          str(t8["counts"]))
    check("种子：9桌空1席[10]",
          t9["counts"].get("free") == 1
          and [s["seat_no"] for s in t9["seats"] if s["state"] == "free"] == [10],
          str(t9["counts"]))
    check("种子一致性", state["consistency"]["consistent"], str(state["consistency"]["errors"]))
    check("交班待办含王家",
          any(p["family_id"] == "F-WANG" for p in state["handover"]["pending"]))

    # 1) 王家第三人迟到补报
    reply = call("POST", "/api/seating/families/F-WANG/replies", {
        "guest_id": "G-WANG-3", "attending": True,
        "actor_id": "STF-LIN", "operator": "林岚", "role": "接待",
    })
    check("第三人补报受理", reply.get("ok") is True, reply.get("message", ""))
    check("补报后王家等席 3/3",
          reply["family"]["status"] == "等席" and reply["family"]["replied_count"] == 3,
          reply["family"].get("status", ""))

    # 2) 同一宾客重复回复不占第二个落桌位
    dup = call("POST", "/api/seating/families/F-WANG/replies", {
        "guest_id": "G-WANG-1", "attending": True,
        "actor_id": "G-WANG-1", "operator": "王建国", "role": "家庭联系人",
    })
    check("重复回复幂等(duplicate=true, 新增0席)",
          dup.get("ok") and dup.get("duplicate") is True and dup.get("seat_allocations_added") == 0,
          str(dup)[:300])

    # 3) 候补转正：第三人回复撞上两席退回 + 9桌空席
    convert = call("POST", "/api/seating/families/F-WANG/waitlist/convert", {
        "actor_id": "STF-LIN", "operator": "林岚", "role": "接待",
    })
    check("候补转正方案生成", convert.get("ok") and convert.get("converted") is True,
          convert.get("message", ""))
    plan = convert.get("plan", {})
    check("方案为拆桌且桌号=[8,9]",
          plan.get("split") is True and [i["table_no"] for i in plan.get("items", [])] == [8, 9],
          str(plan.get("items")))
    check("方案席位 8桌[7,8]=王建国/王雅琴；9桌[10]=王小满",
          [i for i in plan["items"] if i["table_no"] == 8][0]["seat_nos"] == [7, 8]
          and [i for i in plan["items"] if i["table_no"] == 9][0]["seat_nos"] == [10])

    # 4) 临时占位接待周敏试图代表王家接受拆桌 -> 必须拒绝
    denied = call("POST", "/api/seating/families/F-WANG/arrangement/accept", {
        "actor_id": "STF-ZHOU", "operator": "周敏", "role": "接待",
    })
    check("临时占位接待周敏确认王家被拒",
          denied.get("ok") is False and denied.get("code") == "ARRANGEMENT_FORBIDDEN",
          str(denied)[:300])
    check("拒绝信息说明不能代表另一户王家",
          "临时占位" in denied.get("message", "") and "王家" in denied.get("message", ""),
          denied.get("message", ""))

    # 5) 王家联系人王建国接受拆桌
    accept = call("POST", "/api/seating/families/F-WANG/arrangement/accept", {
        "actor_id": "G-WANG-1", "operator": "王建国", "role": "家庭联系人",
    })
    check("家庭联系人接受拆桌成功", accept.get("ok") is True, accept.get("message", ""))
    receipt = accept.get("receipt", {})
    check("回执锁定餐数=3 且桌号[8,9]",
          receipt.get("locked") is True and receipt.get("meal_count") == 3
          and [l["table_no"] for l in receipt.get("tables", [])] == [8, 9],
          str(receipt)[:300])

    # 6) 验收核对一：接待能否发落桌通知
    notice_resp = call("POST", "/api/seating/families/F-WANG/notice/send", {
        "actor_id": "STF-LIN", "operator": "林岚", "role": "接待",
    })
    can_send = notice_resp.get("ok") is True
    check("【验收1】接待可以发送落桌通知", can_send, notice_resp.get("message", ""))
    LAST_NOTICE = notice_resp.get("notice")

    # 7) 验收核对二：通知里实际在哪几桌
    tables_in_notice = LAST_NOTICE.get("tables") if LAST_NOTICE else None
    check("【验收2】通知实际桌号为 [8, 9]", tables_in_notice == [8, 9], str(tables_in_notice))
    content = LAST_NOTICE.get("content", "") if LAST_NOTICE else ""
    check("通知文案写明 8桌2席与9桌1席及三位成员",
          "8桌" in content and "9桌" in content and "王建国" in content
          and "王雅琴" in content and "王小满" in content, content)

    # 8) 接待重发：找得到上次办理结果，且不产生第二个落桌位/第二条通知
    resend = call("POST", "/api/seating/families/F-WANG/notice/send", {
        "actor_id": "STF-LIN", "operator": "林岚", "role": "接待", "resend": True,
    })
    check("重发返回同一通知(resent=true, 同通知号)",
          resend.get("ok") and resend.get("resent") is True
          and resend["notice"]["notice_no"] == LAST_NOTICE["notice_no"], str(resend)[:300])
    detail = call("GET", f"/api/seating/families/F-WANG")
    check("家庭详情可找回上次办理结果",
          detail.get("last_result") is not None and detail.get("notice", {}).get("notice_no") == LAST_NOTICE["notice_no"])
    receipts = call("GET", "/api/seating/receipts")
    wang_receipts = [r for r in receipts["items"] if r["family_id"] == "F-WANG"]
    check("王家只有一张锁定回执", len(wang_receipts) == 1, str(len(wang_receipts)))

    # 9) 验收核对三：后厨确认的餐数
    kitchen = call("POST", "/api/seating/kitchen/confirm", {
        "family_id": "F-WANG", "actor_id": "STF-KITCHEN", "operator": "老陈", "role": "后厨",
    })
    check("后厨确认成功", kitchen.get("ok") is True, kitchen.get("message", ""))
    LAST_KITCHEN = kitchen.get("kitchen")
    wang_k = next((r for r in LAST_KITCHEN["by_receipt"] if r["family_id"] == "F-WANG"), None)
    check("【验收3】后厨确认王家餐数=3", wang_k and wang_k["meal_count"] == 3, str(wang_k))
    check("后厨分桌餐数 8桌=2、9桌=1",
          LAST_KITCHEN["by_table"] == {"8": 2, "9": 1}, str(LAST_KITCHEN["by_table"]))

    # 10) 最终一致性与交班恢复
    final_state = call("GET", "/api/seating/state")
    check("最终一致性：家庭人数/宾客状态/席位/回执餐数一致",
          final_state["consistency"]["consistent"], str(final_state["consistency"]["errors"]))
    handover = call("GET", "/api/seating/handover")
    check("办完后交班待办不再有王家",
          all(p["family_id"] != "F-WANG" for p in handover["pending"]),
          str([p["family_id"] for p in handover["pending"]]))

    print("\n" + "=" * 72)
    print("验收三问结论：")
    print(f"  1) 接待能否发落桌通知：{'能 ✅' if can_send else '不能 ❌'}（{notice_resp.get('message','')}）")
    print(f"  2) 通知里实际桌号：{tables_in_notice}（8桌2席=王建国/王雅琴；9桌1席=王小满）")
    print(f"  3) 后厨确认王家餐数：{wang_k['meal_count'] if wang_k else '?'} 份"
          f"（分桌 {LAST_KITCHEN['by_table'] if LAST_KITCHEN else '?'}）")
    print("=" * 72)
    print(f"HTTP 验收核对 {CHECKS} 项，失败 {len(FAILURES)} 项。")
    if FAILURES:
        for item in FAILURES:
            print(" -", item)
        return 1
    print("HTTP 验收全部通过 ✅")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
