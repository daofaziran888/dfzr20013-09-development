#!/usr/bin/env python3
"""王家候补转正验收的进程内自检（仅用标准库 + 应用服务，无需起 HTTP）。

运行：
    cd backend && .venv/bin/python tests/check_wang_flow.py
覆盖任务书的全部硬性核对点：
  1. 王家第三人补报撞上 8 桌两席退回、9 桌一空席后的候补转正；
  2. 临时占位接待周敏不能代表王家接受拆桌；其他户联系人同样被拦；
  3. 家庭联系人王建国 / 正式接待林岚可以接受；
  4. 落桌通知可发，通知内实际桌号为 8 桌、9 桌；重发幂等且找得到上次结果；
  5. 同一宾客重复回复不新增落桌位；
  6. 家庭确认人数 == 宾客状态 == 席位 == 后厨锁定餐数（王家 3 份，8 桌 2 / 9 桌 1）；
  7. 交班待办能恢复未办完申请，办完后清空。
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_ROOT))

_TMP_FD, _TMP_NAME = tempfile.mkstemp(prefix="wang-flow-", suffix=".sqlite3")
os.close(_TMP_FD)
_TMP_DB = Path(_TMP_NAME)
os.environ["WORKBENCH_DB"] = str(_TMP_DB)

from app.services.seating import seating_service as svc  # noqa: E402

FAILURES: list[str] = []
CHECKS = 0


def check(label: str, condition: bool, detail: str = "") -> None:
    global CHECKS
    CHECKS += 1
    mark = "PASS" if condition else "FAIL"
    print(f"[{mark}] {label}" + (f"  -- {detail}" if detail and not condition else ""))
    if not condition:
        FAILURES.append(f"{label} {detail}")


def table_state(table_no: int) -> dict:
    return next(t for t in svc.tables_view() if t["table_no"] == table_no)


def family(fid: str) -> dict:
    return svc._family_view(svc._agg(), svc._find_family(svc._agg(), fid))  # noqa: SLF001


def run_scenario(acceptor: dict, run_name: str) -> None:
    print(f"\n================ 场景轮次：{run_name}（接受方={acceptor['name']}/{acceptor['role']}） ================")
    svc.reset_scenario()

    # --- 初始快照核对 ---
    w = family("F-WANG")
    check("初始：王家状态为答复中", w["status"] == "答复中", w["status"])
    third = next(m for m in w["members"] if m["guest_id"] == "G-WANG-3")
    check("初始：王小满为待回复", third["status"] == "待回复" and third["reply"] == "pending")
    t8 = table_state(8)
    t9 = table_state(9)
    check("初始：8桌有2席退回", t8["counts"].get("returned") == 2, str(t8["counts"]))
    check("初始：8桌退回席是7、8号",
          [s["seat_no"] for s in t8["seats"] if s["state"] == "returned"] == [7, 8])
    check("初始：9桌有1席空着", t9["counts"].get("free") == 1, str(t9["counts"]))
    check("初始：9桌空席是10号",
          [s["seat_no"] for s in t9["seats"] if s["state"] == "free"] == [10])
    check("初始一致性通过", svc.consistency()["consistent"], str(svc.consistency()["errors"]))

    # --- 交班待办：王家是未办完申请 ---
    handover = svc.handover()
    wang_pending = next((p for p in handover["pending"] if p["family_id"] == "F-WANG"), None)
    check("交班待办包含未办完的王家申请", wang_pending is not None)

    # --- 第三人迟到补报 ---
    reply = svc.submit_reply("F-WANG", {
        "guest_id": "G-WANG-3", "attending": True,
        "actor_id": "STF-LIN", "operator": "林岚", "role": "接待",
    })
    check("第三人补报受理成功", reply["ok"], reply.get("message", ""))
    w = family("F-WANG")
    check("补报后家庭状态流转为等席", w["status"] == "等席", w["status"])
    check("补报后答复进度 3/3", w["replied_count"] == 3, str(w["replied_count"]))
    third = next(m for m in w["members"] if m["guest_id"] == "G-WANG-3")
    check("第三人个体状态为候补中（未占餐）", third["status"] == "候补中" and third["seat"] is None)

    # --- 同一宾客重复回复：幂等，不新增席位 ---
    dup = svc.submit_reply("F-WANG", {
        "guest_id": "G-WANG-1", "attending": True,
        "actor_id": "G-WANG-1", "operator": "王建国", "role": "家庭联系人",
    })
    check("王建国重复回复返回 duplicate", dup["ok"] and dup.get("duplicate") is True, dup.get("message", ""))
    check("重复回复新增落桌位为0", dup.get("seat_allocations_added") == 0)
    w = family("F-WANG")
    check("重复回复后王家仍无回执/席位", not w["receipt_no"] and all(m["seat"] is None for m in w["members"]))

    # --- 候补转正生成拆桌方案（先不接受） ---
    convert = svc.convert_waitlist("F-WANG", {
        "actor_id": "STF-LIN", "operator": "林岚", "role": "接待",
    })
    check("候补转正方案生成成功", convert["ok"] and convert.get("converted") is True, convert.get("message", ""))
    plan = convert["plan"]
    check("方案判定为拆桌", plan["split"] is True)
    check("方案实际桌号为 [8, 9]", [i["table_no"] for i in plan["items"]] == [8, 9],
          str([i["table_no"] for i in plan["items"]]))
    line8 = next(i for i in plan["items"] if i["table_no"] == 8)
    line9 = next(i for i in plan["items"] if i["table_no"] == 9)
    check("8桌方案=2席(7,8)且为王建国、王雅琴",
          line8["seat_nos"] == [7, 8] and line8["member_names"] == ["王建国", "王雅琴"], str(line8))
    check("9桌方案=1席(10)且为王小满",
          line9["seat_nos"] == [10] and line9["member_names"] == ["王小满"], str(line9))
    w = family("F-WANG")
    check("方案待接受时家庭状态为拆桌待确认", w["status"] == "拆桌待确认", w["status"])
    t8, t9 = table_state(8), table_state(9)
    check("方案阶段席位为 proposed 而非 allocated（未确认不占餐）",
          all(s["state"] == "proposed" for s in t8["seats"] if s["seat_no"] in (7, 8))
          and all(s["state"] == "proposed" for s in t9["seats"] if s["seat_no"] == 10))
    check("方案阶段一致性仍通过", svc.consistency()["consistent"], str(svc.consistency()["errors"]))

    # --- 无权办理人尝试接受：临时占位接待周敏 ---
    denied_temp = svc.accept_arrangement("F-WANG", {
        "actor_id": "STF-ZHOU", "operator": "周敏", "role": "接待",
    })
    check("临时占位接待周敏接受拆桌被拒",
          (not denied_temp["ok"]) and denied_temp.get("code") == "ARRANGEMENT_FORBIDDEN",
          denied_temp.get("message", ""))
    check("拒绝原因点明不能代表另一户王家", "临时占位" in denied_temp.get("message", "") and "王家" in denied_temp.get("message", ""))
    w = family("F-WANG")
    check("被拒后方案仍待确认、未生成回执", w["status"] == "拆桌待确认" and not w["receipt_no"])

    # --- 其他户联系人赵一鸣也不能代表王家 ---
    denied_other = svc.accept_arrangement("F-WANG", {
        "actor_id": "G-ZHAO-1", "operator": "赵一鸣", "role": "家庭联系人",
    })
    check("赵家联系人不能代表王家确认", not denied_other["ok"]
          and denied_other.get("code") == "ARRANGEMENT_FORBIDDEN", denied_other.get("message", ""))

    # --- 有权办理人接受 ---
    accept = svc.accept_arrangement("F-WANG", acceptor)
    check(f"{acceptor['name']}接受拆桌成功", accept["ok"], accept.get("message", ""))
    receipt = accept.get("receipt") or family("F-WANG")["receipt"]
    check("回执已锁定且餐数=3", receipt["locked"] is True and receipt["meal_count"] == 3, str(receipt.get("meal_count")))
    check("回执关联实际桌号 [8,9]", [l["table_no"] for l in receipt["tables"]] == [8, 9])
    check("回执8桌2份/9桌1份",
          {l["table_no"]: l["meal_count"] for l in receipt["tables"]} == {8: 2, 9: 1})
    w = family("F-WANG")
    check("接受后家庭状态为已落桌", w["status"] == "已落桌", w["status"])
    seated = {m["name"]: m for m in w["members"]}
    check("王建国已落8桌7号", seated["王建国"]["status"] == "已落桌" and seated["王建国"]["seat"] == {"table_no": 8, "seat_no": 7})
    check("王雅琴已落8桌8号", seated["王雅琴"]["seat"] == {"table_no": 8, "seat_no": 8})
    check("王小满已落9桌10号", seated["王小满"]["status"] == "已落桌" and seated["王小满"]["seat"] == {"table_no": 9, "seat_no": 10})
    t8, t9 = table_state(8), table_state(9)
    check("8桌7/8号已分配给王家",
          all(s["state"] == "allocated" and s["family_id"] == "F-WANG" for s in t8["seats"] if s["seat_no"] in (7, 8)))
    check("9桌10号已分配给王家",
          t9["seats"][9]["state"] == "allocated" and t9["seats"][9]["family_id"] == "F-WANG")
    check("锁定后一致性通过（人数/状态/席位/餐数一致）",
          svc.consistency()["consistent"], str(svc.consistency()["errors"]))

    # --- 接待发落桌通知 ---
    notice = svc.send_notice("F-WANG", {"actor_id": "STF-LIN", "operator": "林岚", "role": "接待"})
    check("接待可以发送落桌通知", notice["ok"], notice.get("message", ""))
    n = notice["notice"]
    check("通知内实际桌号为 8、9", n["tables"] == [8, 9], str(n["tables"]))
    check("通知文案包含8桌与9桌及三位成员",
          "8桌" in n["content"] and "9桌" in n["content"] and "王建国" in n["content"]
          and "王雅琴" in n["content"] and "王小满" in n["content"], n["content"])
    check("通知锁定餐数=3", n["meal_count"] == 3)
    w = family("F-WANG")
    check("发通知后家庭状态为已通知", w["status"] == "已通知" and w["notice_no"] == n["notice_no"])

    # --- 重发：找回上次结果，幂等 ---
    again = svc.send_notice("F-WANG", {"actor_id": "STF-LIN", "operator": "林岚", "role": "接待", "resend": True})
    check("重发返回 resent=True", again["ok"] and again.get("resent") is True, again.get("message", ""))
    check("重发复用同一通知号", again["notice"]["notice_no"] == n["notice_no"])
    wang_notices = [x for x in svc._agg()["notices"] if x["family_id"] == "F-WANG"]  # noqa: SLF001
    check("王家只有一条通知记录（重发不新建）", len(wang_notices) == 1, str(len(wang_notices)))
    w = family("F-WANG")
    check("家庭详情找得到上次办理结果", w["last_result"] is not None and w["last_result"]["action"] in ("发送落桌通知", "重发落桌通知"))

    # --- 后厨确认餐数 ---
    kitchen = svc.kitchen_confirm({"family_id": "F-WANG", "actor_id": "STF-KITCHEN", "operator": "老陈", "role": "后厨"})
    check("后厨确认王家餐数成功", kitchen["ok"], kitchen.get("message", ""))
    kw = kitchen["kitchen"]
    wang_receipt = next(r for r in kw["by_receipt"] if r["family_id"] == "F-WANG")
    check("后厨口径王家餐数=3", wang_receipt["meal_count"] == 3, str(wang_receipt))
    check("后厨按桌口径 8桌=2、9桌=1", kw["by_table"] == {"8": 2, "9": 1}, str(kw["by_table"]))
    global_kitchen = svc.kitchen_summary()
    check("全场锁定回执餐数合计=100（10桌满席，含王家补位3席）",
          global_kitchen["total_meal_count"] == 100, str(global_kitchen["total_meal_count"]))
    check("全场按桌 8桌=10、9桌=10",
          global_kitchen["by_table"].get("8") == 10 and global_kitchen["by_table"].get("9") == 10,
          str(global_kitchen["by_table"]))

    # --- 交班待办清空 ---
    handover_after = svc.handover()
    check("办完后交班待办不再包含王家",
          all(p["family_id"] != "F-WANG" for p in handover_after["pending"]),
          str([p["family_id"] for p in handover_after["pending"]]))
    check("最终一致性通过", svc.consistency()["consistent"], str(svc.consistency()["errors"]))


def main() -> int:
    # 轮次 A：联系人接受拆桌（含临时接待/外户联系人被拒）
    run_scenario({"actor_id": "G-WANG-1", "name": "王建国", "role": "家庭联系人"}, "A-联系人接受")
    # 轮次 B：重置后由正式接待林岚在转正时一次性接受（auto_accept），再走通知/后厨
    svc.reset_scenario()
    svc.submit_reply("F-WANG", {"guest_id": "G-WANG-3", "attending": True,
                                "actor_id": "STF-LIN", "operator": "林岚", "role": "接待"})
    conv = svc.convert_waitlist("F-WANG", {"actor_id": "STF-LIN", "operator": "林岚",
                                           "role": "接待", "auto_accept": True})
    check("轮次B：正式接待一键转正并接受成功", conv["ok"] and conv.get("receipt", {}).get("meal_count") == 3,
          conv.get("message", ""))
    notice = svc.send_notice("F-WANG", {"actor_id": "STF-LIN", "operator": "林岚", "role": "接待"})
    check("轮次B：通知桌号 [8,9]", notice["notice"]["tables"] == [8, 9])
    kitchen = svc.kitchen_confirm({"family_id": "F-WANG", "actor_id": "STF-KITCHEN",
                                  "operator": "老陈", "role": "后厨"})
    check("轮次B：后厨王家餐数 3（8桌2/9桌1）",
          kitchen["kitchen"]["by_table"] == {"8": 2, "9": 1}, str(kitchen["kitchen"]["by_table"]))
    check("轮次B：最终一致性通过", svc.consistency()["consistent"], str(svc.consistency()["errors"]))

    print(f"\n共 {CHECKS} 项核对，失败 {len(FAILURES)} 项。")
    _TMP_DB.unlink(missing_ok=True)
    if FAILURES:
        print("失败项：")
        for item in FAILURES:
            print(" -", item)
        return 1
    print("全部验收核对通过 ✅")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
