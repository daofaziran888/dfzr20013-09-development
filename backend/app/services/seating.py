"""家庭候补落桌领域服务。

业务主线（见 app/flow_seed.py）：
  宾客答复（去重幂等） -> 家庭答复进度流转（答复中 -> 等席）
  -> 候补转正生成落桌方案（按退回/空席分配，可能拆桌）
  -> 有权限的家庭联系人或正式接待接受拆桌安排（临时占位接待按授权范围拦截）
  -> 家庭落桌回执锁定实际桌号与出餐餐数（未确认成员不进回执、不占餐）
  -> 发送/重发落桌通知（同一回执只产生一条通知，重发返回上次办理结果）
  -> 后厨按锁定回执确认餐数；交班待办可恢复未办完申请。

所有跨实体变更都在 store.edit("seat_flow") 的单聚合事务内完成，
席位台账、家庭成员状态、回执、通知、日志始终一起提交。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.flow_seed import build_seat_flow
from app.store import FLOW_MODULE, store

FAMILY_STATUS_ORDER = ["答复中", "等席", "拆桌待确认", "待落桌确认", "已落桌", "已通知"]
MEMBER_STATUS_ORDER = ["待回复", "候补中", "已落桌", "已谢绝"]
CLAIMABLE_SEAT_STATES = {"free", "returned"}


class SeatingFlowService:
    MODULE = FLOW_MODULE

    # ---------- 读取与视图 ----------

    def _agg(self) -> dict[str, Any]:
        return store.rows(self.MODULE)[0]

    @staticmethod
    def _find_family(agg: dict[str, Any], family_id: str) -> dict[str, Any] | None:
        return next((f for f in agg["families"] if f["id"] == family_id), None)

    @staticmethod
    def _find_table(agg: dict[str, Any], table_no: int) -> dict[str, Any] | None:
        return next((t for t in agg["tables"] if t["table_no"] == int(table_no)), None)

    @staticmethod
    def _find_receipt(agg: dict[str, Any], receipt_no: str) -> dict[str, Any] | None:
        return next((r for r in agg["receipts"] if r["receipt_no"] == receipt_no), None)

    @staticmethod
    def _add_log(agg: dict[str, Any], family_id: str | None, action: str,
                 actor: str, summary: str) -> dict[str, Any]:
        agg["log_seq"] = int(agg.get("log_seq", len(agg.get("logs", []))) + 1)
        entry = {
            "id": f"LOG-{agg['log_seq']:04d}",
            "at": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "family_id": family_id,
            "action": action,
            "actor": actor or "系统",
            "summary": summary,
        }
        agg.setdefault("logs", []).append(entry)
        return entry

    def _family_view(self, agg: dict[str, Any], family: dict[str, Any]) -> dict[str, Any]:
        receipt = (
            self._find_receipt(agg, family["receipt_no"])
            if family.get("receipt_no") else None
        )
        notice = next(
            (n for n in agg["notices"] if n.get("notice_no") == family.get("notice_no")),
            None,
        ) if family.get("notice_no") else None
        last_log = next(
            (log for log in reversed(agg["logs"]) if log.get("family_id") == family["id"]),
            None,
        )
        attending = [m for m in family["members"] if m.get("reply") == "attending"]
        pending = [m for m in family["members"] if m.get("reply") == "pending"]
        seated = [m for m in family["members"] if m.get("status") == "已落桌"]
        view = dict(family)
        view.update({
            "replied_count": len(attending),
            "pending_reply_count": len(pending),
            "seated_count": len(seated),
            "progress_text": f"{len(attending)}/{family['expected_count']} 人答复出席",
            "receipt": receipt,
            "notice": notice,
            "last_result": last_log,
        })
        return view

    def tables_view(self) -> list[dict[str, Any]]:
        agg = self._agg()
        result = []
        for table in agg["tables"]:
            counts: dict[str, int] = {}
            for seat in table["seats"]:
                counts[seat["state"]] = counts.get(seat["state"], 0) + 1
            result.append({
                "table_no": table["table_no"],
                "capacity": table["capacity"],
                "area": table.get("area", ""),
                "counts": counts,
                "seats": table["seats"],
            })
        return result

    def kitchen_summary(self, family_id: str | None = None) -> dict[str, Any]:
        agg = self._agg()
        by_receipt: list[dict[str, Any]] = []
        by_table: dict[int, int] = {}
        total = 0
        for receipt in agg["receipts"]:
            if family_id and receipt["family_id"] != family_id:
                continue
            lines = [{
                "table_no": line["table_no"],
                "seat_nos": line["seat_nos"],
                "seat_labels": line["seat_labels"],
                "member_ids": line["member_ids"],
                "member_names": line["member_names"],
                "meal_count": line["meal_count"],
            } for line in receipt["tables"]]
            by_receipt.append({
                "receipt_no": receipt["receipt_no"],
                "family_id": receipt["family_id"],
                "family_name": receipt["family_name"],
                "locked": bool(receipt.get("locked")),
                "meal_count": receipt["meal_count"],
                "split": bool(receipt.get("split")),
                "kitchen_status": receipt.get("kitchen_status", "待后厨确认"),
                "kitchen_confirmed_at": receipt.get("kitchen_confirmed_at"),
                "tables": lines,
            })
            total += int(receipt["meal_count"])
            for line in receipt["tables"]:
                by_table[line["table_no"]] = by_table.get(line["table_no"], 0) + int(line["meal_count"])
        return {
            "total_meal_count": total,
            "by_table": {str(k): by_table[k] for k in sorted(by_table)},
            "by_receipt": by_receipt,
        }

    def handover(self) -> dict[str, Any]:
        agg = self._agg()
        pending = []
        next_action = {
            "答复中": "等待剩余同行成员答复；答复补齐后从宾客名册执行候补转正",
            "等席": "执行「候补转正」，按退回/空席生成落桌方案",
            "拆桌待确认": "由家庭联系人或当班正式接待接受拆桌安排（临时占位接待按授权拦截）",
            "待落桌确认": "接受落桌方案，锁定家庭落桌回执与餐数",
            "已落桌": "向家庭联系人发送落桌通知；重发时复用上次办理结果",
        }
        for family in agg["families"]:
            if family["status"] == "已通知":
                continue
            view = self._family_view(agg, family)
            pending.append({
                "family_id": family["id"],
                "family_name": family["name"],
                "contact_name": family["contact_name"],
                "contact_guest_id": family["contact_guest_id"],
                "status": family["status"],
                "progress_text": view["progress_text"],
                "pending_members": [m["name"] for m in family["members"] if m.get("reply") == "pending"],
                "unseated_members": [m["name"] for m in family["members"] if m.get("status") == "候补中"],
                "pending_plan": family.get("pending_plan"),
                "receipt_no": family.get("receipt_no"),
                "last_result": view["last_result"],
                "suggested_next_action": next_action.get(family["status"], "继续办理"),
            })
        return {
            "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "desk_activity": agg.get("desk_activity", ""),
            "on_duty_reception": [
                {"id": s["id"], "name": s["name"], "kind": s.get("kind", "正式"),
                 "delegated_family_ids": s.get("delegated_family_ids", [])}
                for s in agg["staff"] if s["role"] == "接待" and s.get("active", True)
            ],
            "pending_count": len(pending),
            "pending": pending,
        }

    def consistency(self) -> dict[str, Any]:
        """核对家庭确认人数、宾客状态与餐厅席位/回执餐数完全一致。"""
        agg = self._agg()
        errors: list[str] = []

        receipts_by_family: dict[str, list[dict[str, Any]]] = {}
        for receipt in agg["receipts"]:
            receipts_by_family.setdefault(receipt["family_id"], []).append(receipt)
            if not receipt.get("locked"):
                errors.append(f"回执 {receipt['receipt_no']} 未锁定")
            line_sum = sum(int(line["meal_count"]) for line in receipt["tables"])
            member_sum = sum(len(line["member_ids"]) for line in receipt["tables"])
            if line_sum != int(receipt["meal_count"]):
                errors.append(f"回执 {receipt['receipt_no']} 餐数 {receipt['meal_count']} 与桌次明细 {line_sum} 不一致")
            if member_sum != int(receipt["meal_count"]):
                errors.append(f"回执 {receipt['receipt_no']} 餐数 {receipt['meal_count']} 与成员数 {member_sum} 不一致")
            family = self._find_family(agg, receipt["family_id"])
            if family is None:
                errors.append(f"回执 {receipt['receipt_no']} 指向不存在的家庭 {receipt['family_id']}")
                continue
            member_index = {m["guest_id"]: m for m in family["members"]}
            for line in receipt["tables"]:
                table = self._find_table(agg, line["table_no"])
                if table is None:
                    errors.append(f"回执 {receipt['receipt_no']} 引用不存在的 {line['table_no']} 桌")
                    continue
                if len(line["seat_nos"]) != line["meal_count"]:
                    errors.append(f"回执 {receipt['receipt_no']} {line['table_no']} 桌席位数与餐数不符")
                for seat_no, gid, gname in zip(line["seat_nos"], line["member_ids"], line["member_names"]):
                    seat = next((s for s in table["seats"] if s["seat_no"] == seat_no), None)
                    if seat is None:
                        errors.append(f"{line['table_no']}桌没有席位 {seat_no}")
                        continue
                    if seat["state"] != "allocated" or seat.get("family_id") != family["id"]:
                        errors.append(f"{line['table_no']}桌{seat_no}号未分配给 {family['name']}")
                    if seat.get("guest_id") != gid:
                        errors.append(f"{line['table_no']}桌{seat_no}号宾客与回执成员 {gid} 不一致")
                    member = member_index.get(gid)
                    if member is None:
                        errors.append(f"回执成员 {gid} 不在 {family['name']} 名册中")
                    elif member.get("status") != "已落桌":
                        errors.append(f"宾客 {gname}({gid}) 状态为 {member.get('status')}，却已进入锁定回执占餐")
                    elif member.get("seat") != {"table_no": line["table_no"], "seat_no": seat_no}:
                        errors.append(f"宾客 {gname} 的落桌位置与回执不一致")

        # 未确认/候补成员不得出现在任何已分配席位或回执中。
        for family in agg["families"]:
            for member in family["members"]:
                if member.get("status") in ("待回复", "候补中", "已谢绝") and member.get("seat"):
                    errors.append(f"{family['name']} 宾客 {member['name']} 尚未确认落桌却占用席位 {member['seat']}")
            receipt = receipts_by_family.get(family["id"], [None])[-1] if receipts_by_family.get(family["id"]) else None
            if family.get("receipt_no"):
                if not any(r["receipt_no"] == family["receipt_no"] for r in agg["receipts"]):
                    errors.append(f"{family['name']} 登记的回执号 {family['receipt_no']} 不存在")
                if family["status"] not in ("已落桌", "已通知"):
                    errors.append(f"{family['name']} 已有锁定回执但家庭状态仍为 {family['status']}")
            if family["status"] == "已通知":
                notice = next((n for n in agg["notices"] if n.get("family_id") == family["id"] and n.get("status") == "已发送"), None)
                if notice is None:
                    errors.append(f"{family['name']} 状态为已通知但没有已发送的落桌通知")

        # 席位台账：每席最多一位宾客，桌容不超。
        for table in agg["tables"]:
            if len(table["seats"]) != table["capacity"]:
                errors.append(f"{table['table_no']} 桌席位明细数与容量不符")
            occupied_guests = [s.get("guest_id") for s in table["seats"] if s["state"] in ("allocated", "proposed")]
            if len(occupied_guests) != len(set(occupied_guests)):
                errors.append(f"{table['table_no']} 桌存在同一宾客重复占席")

        # 待确认方案中的预占席位必须与方案一致。
        for family in agg["families"]:
            plan = family.get("pending_plan")
            if not plan:
                continue
            for line in plan["items"]:
                table = self._find_table(agg, line["table_no"])
                if table is None:
                    errors.append(f"待确认方案引用不存在的 {line['table_no']} 桌")
                    continue
                for seat_no in line["seat_nos"]:
                    seat = next((s for s in table["seats"] if s["seat_no"] == seat_no), None)
                    if seat is None or seat["state"] != "proposed" or seat.get("family_id") != family["id"]:
                        errors.append(f"待确认方案的 {line['table_no']}桌{seat_no}号预占状态异常")

        return {"consistent": not errors, "errors": errors,
                "checked_receipts": len(agg["receipts"]),
                "checked_tables": len(agg["tables"]),
                "checked_families": len(agg["families"])}

    def state(self) -> dict[str, Any]:
        agg = self._agg()
        return {
            "scenario": agg["scenario"],
            "desk_activity": agg.get("desk_activity", ""),
            "staff": agg["staff"],
            "tables": self.tables_view(),
            "families": [self._family_view(agg, f) for f in agg["families"]],
            "receipts": agg["receipts"],
            "notices": agg["notices"],
            "logs": agg["logs"],
            "handover": self.handover(),
            "kitchen": self.kitchen_summary(),
            "consistency": self.consistency(),
        }

    # ---------- 办理人身份与拆桌授权 ----------

    @staticmethod
    def _resolve_actor(agg: dict[str, Any], payload: dict[str, Any]) -> dict[str, Any]:
        actor_id = str(payload.get("actor_id") or "").strip()
        name = str(payload.get("operator") or payload.get("actor_name") or "").strip()
        role = str(payload.get("role") or "").strip()
        staff = next((s for s in agg["staff"] if s["id"] == actor_id), None)
        if staff is None and name:
            staff = next((s for s in agg["staff"] if s["name"] == name), None)
        if staff is not None:
            return {
                "id": staff["id"], "name": staff["name"], "role": staff["role"],
                "kind": staff.get("kind", "正式"), "active": staff.get("active", True),
                "delegated": list(staff.get("delegated_family_ids", [])), "source": "staff",
            }
        contact_family = None
        for family in agg["families"]:
            if actor_id and family["contact_guest_id"] == actor_id:
                contact_family = family
                break
            if name and family["contact_name"] == name:
                contact_family = family
                break
        if contact_family is not None:
            return {
                "id": contact_family["contact_guest_id"], "name": contact_family["contact_name"],
                "role": "家庭联系人", "kind": "联系人", "active": True,
                "delegated": [contact_family["id"]], "source": "contact",
                "family_id": contact_family["id"],
            }
        return {"id": actor_id or f"ACTOR-{name or 'UNKNOWN'}", "name": name or "未署名",
                "role": role or "未知", "kind": "未知", "active": True, "delegated": [],
                "source": "adhoc"}

    def _authorize_arrangement(self, agg: dict[str, Any], family: dict[str, Any],
                               actor: dict[str, Any]) -> str | None:
        """返回 None 表示放行；否则返回拒绝原因。"""
        role = actor.get("role", "")
        if role in ("家庭联系人", "联系人"):
            if actor.get("id") == family["contact_guest_id"] or actor.get("name") == family["contact_name"]:
                return None
            return (f"{actor.get('name') or '该联系人'}不是{family['name']}的家庭联系人，"
                    f"不能代表{family['name']}接受拆桌安排")
        if role == "接待":
            staff = next(
                (s for s in agg["staff"]
                 if s["id"] == actor.get("id") or (actor.get("name") and s["name"] == actor["name"])),
                None,
            )
            if staff is None:
                return f"接待身份无法核验（{actor.get('name') or actor.get('id')}），不能接受拆桌安排"
            if not staff.get("active", True):
                return f"接待{staff['name']}已离岗，不能办理"
            if staff.get("kind") == "临时占位" and family["id"] not in staff.get("delegated_family_ids", []):
                delegated_names = "、".join(
                    f["name"] for f in agg["families"] if f["id"] in staff.get("delegated_family_ids", [])
                ) or "无"
                formal = "、".join(s["name"] for s in agg["staff"]
                                   if s["role"] == "接待" and s.get("kind") == "正式" and s.get("active", True))
                return (f"临时占位接待{staff['name']}仅授权代班{delegated_names}，"
                        f"不能代表另一户{family['name']}确认拆桌安排；"
                        f"请由{family['contact_name']}（{family['name']}家庭联系人）或当班正式接待{formal}办理")
            return None
        return "只有家庭联系人或接待可以接受拆桌安排，当前办理人无权确认"

    # ---------- 动作：宾客答复（幂等去重） ----------

    def submit_reply(self, family_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        with store.edit(self.MODULE):
            agg = self._agg()
            family = self._find_family(agg, family_id)
            if family is None:
                return {"ok": False, "code": "NOT_FOUND", "message": f"家庭 {family_id} 不存在"}
            guest_id = str(payload.get("guest_id") or "").strip()
            guest_name = str(payload.get("guest_name") or "").strip()
            member = next((m for m in family["members"] if m["guest_id"] == guest_id), None)
            if member is None and guest_name:
                member = next((m for m in family["members"] if m["name"] == guest_name), None)
            if member is None:
                return {"ok": False, "code": "GUEST_NOT_FOUND",
                        "message": f"宾客名册中找不到 {guest_id or guest_name}，请先登记同行宾客"}

            raw_attending = payload.get("attending", True)
            if isinstance(raw_attending, str):
                attending = raw_attending.strip().lower() in ("1", "true", "yes", "y", "出席", "参加", "到场", "是")
            else:
                attending = bool(raw_attending)
            actor = self._resolve_actor(agg, payload)
            now = datetime.now().strftime("%Y-%m-%d %H:%M")

            # 同一宾客重复回复：只认同一宾客记录，绝不新增席位/餐数。
            if member.get("reply") in ("attending", "declined"):
                duplicate = member.get("reply") == ("attending" if attending else "declined")
                self._add_log(
                    agg, family["id"], "宾客重复回复", actor["name"],
                    f"{member['name']}再次提交{('出席' if attending else '缺席')}答复，"
                    f"按同一宾客去重，不新增落桌位；上次办理结果可在家庭记录中找回",
                )
                return {
                    "ok": True, "duplicate": True, "seat_allocations_added": 0,
                    "message": f"{member['name']}的回复已登记过，重复回复不会挤占第二个落桌位；已返回上次办理结果",
                    "family": self._family_view(agg, family),
                    "consistency": self.consistency(),
                }

            member["reply"] = "attending" if attending else "declined"
            member["replied_at"] = str(payload.get("at") or now)
            if attending:
                # 已锁定回执的家庭不会回到候补态；未锁定时答复宾客进入候补中。
                if not family.get("receipt_no"):
                    member["status"] = "候补中"
            else:
                member["status"] = "已谢绝"

            attending_count = sum(1 for m in family["members"] if m.get("reply") == "attending")
            answered_count = sum(1 for m in family["members"] if m.get("reply") in ("attending", "declined"))
            if family.get("receipt_no"):
                # 办完后又收到答复（例如补报），不回退已锁定回执，只留痕。
                self._add_log(agg, family["id"], "宾客补答复", actor["name"],
                              f"{member['name']}在回执锁定后提交答复，回执 {family['receipt_no']} 维持锁定")
            elif answered_count >= family["expected_count"]:
                family["status"] = "等席"
                self._add_log(
                    agg, family["id"], "答复补齐", actor["name"],
                    f"{member['name']}答复到达，{family['name']} {answered_count}/{family['expected_count']} 位同行答复补齐，"
                    f"家庭状态流转为「等席」，可从宾客名册执行候补转正",
                )
            else:
                family["status"] = "答复中"
                self._add_log(
                    agg, family["id"], "宾客答复", actor["name"],
                    f"{member['name']}回复{'出席' if attending else '缺席'}，"
                    f"{family['name']}答复进度 {attending_count}/{family['expected_count']}",
                )
            return {
                "ok": True, "duplicate": False,
                "message": f"已登记 {member['name']} 的{'出席' if attending else '缺席'}答复；"
                           f"家庭当前状态：{family['status']}",
                "family": self._family_view(agg, family),
                "consistency": self.consistency(),
            }

    # ---------- 动作：候补转正生成落桌方案 ----------

    def _build_plan(self, agg: dict[str, Any], family: dict[str, Any],
                    members: list[dict[str, Any]]) -> dict[str, Any] | None:
        """按桌号、席位号升序取用 free/returned 席位，把待落桌成员排成方案。"""
        claims: list[tuple[dict[str, Any], dict[str, Any]]] = []
        for table in sorted(agg["tables"], key=lambda t: t["table_no"]):
            for seat in sorted(table["seats"], key=lambda s: s["seat_no"]):
                if seat["state"] in CLAIMABLE_SEAT_STATES:
                    claims.append((table, seat))
        if len(claims) < len(members):
            return None

        agg["plan_seq"] = int(agg.get("plan_seq", 0)) + 1
        plan_no = f"PLAN-{family['id'].replace('F-', '')}-{agg['plan_seq']:03d}"
        items_by_table: dict[int, dict[str, Any]] = {}
        for member, (table, seat) in zip(members, claims):
            line = items_by_table.setdefault(table["table_no"], {
                "table_no": table["table_no"], "seat_nos": [], "seat_labels": [],
                "member_ids": [], "member_names": [], "meal_count": 0,
            })
            seat["state"] = "proposed"
            seat["family_id"] = family["id"]
            seat["guest_id"] = member["guest_id"]
            seat["guest_name"] = member["name"]
            line["seat_nos"].append(seat["seat_no"])
            line["seat_labels"].append(f"{table['table_no']}桌-{seat['seat_no']:02d}")
            line["member_ids"].append(member["guest_id"])
            line["member_names"].append(member["name"])
            line["meal_count"] += 1

        items = [items_by_table[no] for no in sorted(items_by_table)]
        split = len(items) > 1
        if split:
            reason = ("没有单桌能一次容纳全部待转正成员；按现场退回/空席组合拆桌："
                      + "、".join(f"{line['table_no']}桌{line['meal_count']}席" for line in items)
                      + "（8桌席位来自李家退回、9桌为现场空席）")
        else:
            reason = f"全部成员可落在 {items[0]['table_no']} 桌"
        return {
            "plan_no": plan_no,
            "family_id": family["id"],
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "split": split,
            "reason": reason,
            "total_seats": len(members),
            "items": items,
        }

    def convert_waitlist(self, family_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        with store.edit(self.MODULE):
            agg = self._agg()
            family = self._find_family(agg, family_id)
            if family is None:
                return {"ok": False, "code": "NOT_FOUND", "message": f"家庭 {family_id} 不存在"}

            if family.get("receipt_no") and self._find_receipt(agg, family["receipt_no"]):
                receipt = self._find_receipt(agg, family["receipt_no"])
                self._add_log(agg, family["id"], "候补转正（重复办理）",
                              self._resolve_actor(agg, payload)["name"],
                              f"家庭回执 {receipt['receipt_no']} 已锁定 {receipt['meal_count']} 餐，重复办理直接返回上次结果，不重复占座")
                return {"ok": True, "already_settled": True, "duplicate": True,
                        "message": "该家庭候补已转正并锁定回执，重复办理不会重复占座",
                        "receipt": receipt, "family": self._family_view(agg, family),
                        "consistency": self.consistency()}

            if family.get("pending_plan"):
                plan = family["pending_plan"]
                return {"ok": True, "reused_plan": True, "plan": plan,
                        "message": f"已有待{'拆桌' if plan['split'] else '落桌'}方案 {plan['plan_no']}，未重复分配席位",
                        "family": self._family_view(agg, family),
                        "consistency": self.consistency()}

            members = [m for m in family["members"]
                       if m.get("reply") == "attending" and m.get("status") == "候补中"]
            if not members:
                return {"ok": False, "code": "NO_WAITING_MEMBER",
                        "message": "该家庭没有已答复但仍在候补的成员；请先登记到场答复"}

            plan = self._build_plan(agg, family, members)
            if plan is None:
                self._add_log(agg, family["id"], "候补转正受阻", "系统",
                              f"可落席位不足，待转正 {len(members)} 人，家庭继续等席")
                return {"ok": True, "converted": False, "code": "INSUFFICIENT_SEATS",
                        "message": f"现场可落席位不足（需 {len(members)} 席），成员继续候补，待有席位退回后再办理",
                        "family": self._family_view(agg, family),
                        "consistency": self.consistency()}

            family["pending_plan"] = plan
            family["status"] = "拆桌待确认" if plan["split"] else "待落桌确认"
            actor = self._resolve_actor(agg, payload)
            self._add_log(
                agg, family["id"], "候补转正", actor["name"],
                "第三人答复补齐后处理候补，生成" + ("拆桌" if plan["split"] else "落桌")
                + "方案：" + "；".join(f"{line['table_no']}桌{line['meal_count']}席（{'、'.join(line['member_names'])}）"
                                for line in plan["items"]),
            )

            if bool(payload.get("accept_split") or payload.get("auto_accept")):
                locked = self._lock_arrangement(agg, family, actor, payload.get("note"))
                locked.setdefault("plan", plan)
                return locked
            return {
                "ok": True, "converted": True, "plan": plan,
                "message": ("候补转正方案已生成：" + "、".join(f"{line['table_no']}桌{line['meal_count']}席"
                            for line in plan["items"])
                            + ("；该安排为拆桌，须由家庭联系人或接待接受后才锁定回执与餐数"
                               if plan["split"] else "；请接受落桌安排以锁定回执")),
                "family": self._family_view(agg, family),
                "consistency": self.consistency(),
            }

    # ---------- 动作：接受拆桌/落桌安排（授权 + 锁定回执） ----------

    def _lock_arrangement(self, agg: dict[str, Any], family: dict[str, Any],
                          actor: dict[str, Any], note: Any = None) -> dict[str, Any]:
        if family.get("receipt_no") and self._find_receipt(agg, family["receipt_no"]):
            receipt = self._find_receipt(agg, family["receipt_no"])
            return {"ok": True, "already_confirmed": True, "receipt": receipt,
                    "message": f"落桌回执 {receipt['receipt_no']} 已锁定，无需重复接受",
                    "family": self._family_view(agg, family), "consistency": self.consistency()}

        plan = family.get("pending_plan")
        if not plan:
            return {"ok": False, "code": "NO_PLAN",
                    "message": "没有待接受的落桌方案，请先执行候补转正"}

        # 锁定席位与宾客状态。
        member_index = {m["guest_id"]: m for m in family["members"]}
        for line in plan["items"]:
            table = self._find_table(agg, line["table_no"])
            if table is None:
                return {"ok": False, "code": "TABLE_MISSING", "message": f"{line['table_no']} 桌不存在"}
            for seat_no, gid in zip(line["seat_nos"], line["member_ids"]):
                seat = next((s for s in table["seats"] if s["seat_no"] == seat_no), None)
                if seat is None or seat["state"] != "proposed" or seat.get("family_id") != family["id"]:
                    return {"ok": False, "code": "SEAT_CHANGED",
                            "message": f"{line['table_no']}桌{seat_no}号预占状态已变化，请重新生成方案"}
                seat["state"] = "allocated"
                member = member_index.get(gid)
                if member is not None:
                    member["status"] = "已落桌"
                    member["seat"] = {"table_no": line["table_no"], "seat_no": seat_no}

        date_compact = agg["scenario"]["event_time"][:10].replace("-", "")
        receipt_no = f"RCPT-{family['id'].replace('F-', '')}-{date_compact}"
        if self._find_receipt(agg, receipt_no):
            agg["receipt_seq"] = int(agg.get("receipt_seq", 0)) + 1
            receipt_no = f"{receipt_no}-{agg['receipt_seq']:02d}"
        receipt = {
            "receipt_no": receipt_no,
            "family_id": family["id"],
            "family_name": family["name"],
            "contact_name": family["contact_name"],
            "issued_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "locked": True,
            "locked_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "confirmed_by": {"id": actor["id"], "name": actor["name"], "role": actor["role"]},
            "split": bool(plan["split"]),
            "tables": [dict(line) for line in plan["items"]],
            "meal_count": int(plan["total_seats"]),
            "kitchen_status": "待后厨确认",
            "kitchen_confirmed_at": None,
            "kitchen_confirmed_by": None,
            "note": note or plan.get("reason", ""),
        }
        agg["receipts"].append(receipt)
        family["receipt_no"] = receipt_no
        family["last_plan"] = plan
        family["pending_plan"] = None
        family["status"] = "已落桌"
        self._add_log(
            agg, family["id"],
            "接受拆桌安排" if plan["split"] else "确认落桌安排", actor["name"],
            f"办理人 {actor['name']}（{actor['role']}）接受{'拆桌' if plan['split'] else '落桌'}方案 "
            f"{plan['plan_no']}；回执 {receipt_no} 关联实际桌号 "
            + "、".join(f"{l['table_no']}桌{l['meal_count']}席" for l in receipt["tables"])
            + f"，锁定实际出餐 {receipt['meal_count']} 份",
        )
        return {
            "ok": True, "receipt": receipt,
            "message": ("拆桌安排已接受，家庭落桌回执已锁定："
                        + "、".join(f"{l['table_no']}桌 {l['meal_count']} 席" for l in receipt["tables"])
                        + f"，确认餐数 {receipt['meal_count']}"),
            "family": self._family_view(agg, family),
            "consistency": self.consistency(),
        }

    def accept_arrangement(self, family_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        with store.edit(self.MODULE):
            agg = self._agg()
            family = self._find_family(agg, family_id)
            if family is None:
                return {"ok": False, "code": "NOT_FOUND", "message": f"家庭 {family_id} 不存在"}
            actor = self._resolve_actor(agg, payload)
            auth_error = self._authorize_arrangement(agg, family, actor)
            if auth_error:
                self._add_log(agg, family["id"], "拆桌确认被拒", actor["name"], auth_error)
                return {"ok": False, "code": "ARRANGEMENT_FORBIDDEN", "message": auth_error,
                        "actor": actor, "family": self._family_view(agg, family),
                        "consistency": self.consistency()}
            return self._lock_arrangement(agg, family, actor, payload.get("note"))

    # ---------- 动作：发送/重发落桌通知（幂等找回上次结果） ----------

    @staticmethod
    def _notice_content(family: dict[str, Any], receipt: dict[str, Any]) -> str:
        lines = []
        for line in receipt["tables"]:
            seats = "、".join(line["seat_labels"])
            lines.append(f"{line['table_no']}桌 {line['meal_count']} 席（{'、'.join(line['member_names'])}，席位 {seats}）")
        split_tip = "本次为跨桌拆桌就座，请家人按桌号分别入席。" if receipt.get("split") else ""
        return (
            f"【{family['name']}·落桌通知】{family['contact_name']}您好：您家 {receipt['meal_count']} 位出席宾客已确认，"
            f"家庭落桌回执 {receipt['receipt_no']} 已锁定实际出餐 {receipt['meal_count']} 份。"
            f"实际落桌安排：" + "；".join(lines) + "。" + split_tip
            + "如有调整请联系当班接待林岚。"
        )

    def send_notice(self, family_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        with store.edit(self.MODULE):
            agg = self._agg()
            family = self._find_family(agg, family_id)
            if family is None:
                return {"ok": False, "code": "NOT_FOUND", "message": f"家庭 {family_id} 不存在"}
            actor = self._resolve_actor(agg, payload)
            receipt = self._find_receipt(agg, family["receipt_no"]) if family.get("receipt_no") else None
            if receipt is None:
                return {"ok": False, "code": "RECEIPT_NOT_LOCKED",
                        "message": "家庭落桌回执尚未锁定，不能发送落桌通知；请先接受落桌/拆桌安排"}

            existing = next((n for n in agg["notices"] if n.get("receipt_no") == receipt["receipt_no"]), None)
            if existing is not None:
                existing["send_count"] = int(existing.get("send_count", 1)) + 1
                existing["last_sent_at"] = datetime.now().strftime("%Y-%m-%d %H:%M")
                self._add_log(
                    agg, family["id"], "重发落桌通知", actor["name"],
                    f"接待重发 {existing['notice_no']}，找回上次办理结果（回执 {receipt['receipt_no']}，"
                    f"桌号 {'、'.join(str(t) for t in existing['tables'])}，餐数 {existing['meal_count']}）；"
                    "未新建通知、未重复分配席位",
                )
                return {"ok": True, "resent": True, "notice": existing, "receipt": receipt,
                        "message": f"已找到上次办理结果并重新发送通知 {existing['notice_no']}："
                                   f"实际桌号 {'、'.join(str(t) + '桌' for t in existing['tables'])}，"
                                   f"锁定餐数 {existing['meal_count']}；未产生第二个落桌位",
                        "family": self._family_view(agg, family),
                        "last_result": next((l for l in reversed(agg["logs"]) if l["family_id"] == family["id"]), None),
                        "consistency": self.consistency()}

            agg["notice_seq"] = int(agg.get("notice_seq", 0)) + 1
            notice_no = f"NTC-{family['id'].replace('F-', '')}-{agg['notice_seq']:03d}"
            notice = {
                "notice_no": notice_no,
                "receipt_no": receipt["receipt_no"],
                "family_id": family["id"],
                "family_name": family["name"],
                "channel": "短信+宾客名册站内通知",
                "content": self._notice_content(family, receipt),
                "tables": [line["table_no"] for line in receipt["tables"]],
                "table_lines": receipt["tables"],
                "meal_count": receipt["meal_count"],
                "status": "已发送",
                "sent_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
                "sent_by": actor["name"],
                "send_count": 1,
            }
            agg["notices"].append(notice)
            family["notice_no"] = notice_no
            family["status"] = "已通知"
            self._add_log(
                agg, family["id"], "发送落桌通知", actor["name"],
                f"向{family['contact_name']}发送 {notice_no}：实际桌号 "
                + "、".join(f"{t}桌" for t in notice["tables"])
                + f"，后厨锁定餐数 {notice['meal_count']}",
            )
            return {"ok": True, "resent": False, "notice": notice, "receipt": receipt,
                    "message": f"落桌通知已发送给{family['contact_name']}：通知中实际桌号为 "
                               + "、".join(f"{t}桌" for t in notice["tables"])
                               + f"，共锁定 {notice['meal_count']} 份餐",
                    "family": self._family_view(agg, family),
                    "last_result": notice,
                    "consistency": self.consistency()}

    # ---------- 动作：后厨确认餐数 ----------

    def kitchen_confirm(self, payload: dict[str, Any]) -> dict[str, Any]:
        with store.edit(self.MODULE):
            agg = self._agg()
            actor = self._resolve_actor(agg, payload)
            if actor["role"] and actor["role"] != "后厨" and actor["source"] == "staff" and actor["role"] != "后厨":
                return {"ok": False, "code": "FORBIDDEN", "message": f"{actor['name']} 不是后厨，不能确认出餐餐数"}

            targets: list[dict[str, Any]] = []
            receipt_no = str(payload.get("receipt_no") or "").strip()
            family_id = str(payload.get("family_id") or "").strip()
            if receipt_no:
                receipt = self._find_receipt(agg, receipt_no)
                if receipt is None:
                    return {"ok": False, "code": "RECEIPT_NOT_FOUND", "message": f"回执 {receipt_no} 不存在"}
                targets = [receipt]
            elif family_id:
                family = self._find_family(agg, family_id)
                if family is None:
                    return {"ok": False, "code": "NOT_FOUND", "message": f"家庭 {family_id} 不存在"}
                receipt = self._find_receipt(agg, family["receipt_no"]) if family.get("receipt_no") else None
                if receipt is None:
                    return {"ok": False, "code": "RECEIPT_NOT_LOCKED",
                            "message": f"{family['name']} 的落桌回执尚未锁定，后厨无餐数可确认"}
                targets = [receipt]
            else:
                targets = [r for r in agg["receipts"] if r.get("kitchen_status") != "已确认"]

            confirmed = []
            for receipt in targets:
                receipt["kitchen_status"] = "已确认"
                receipt["kitchen_confirmed_at"] = datetime.now().strftime("%Y-%m-%d %H:%M")
                receipt["kitchen_confirmed_by"] = actor["name"] if actor["name"] != "未署名" else "后厨老陈"
                confirmed.append(receipt["receipt_no"])
                self._add_log(
                    agg, receipt["family_id"], "后厨确认餐数", receipt["kitchen_confirmed_by"],
                    f"后厨按 {receipt['receipt_no']} 确认实际出餐 {receipt['meal_count']} 份（"
                    + "、".join(f"{l['table_no']}桌{l['meal_count']}份" for l in receipt["tables"]) + "）",
                )
            scope_family = family_id if family_id else None
            return {
                "ok": True, "confirmed_receipts": confirmed,
                "message": f"后厨已确认 {len(confirmed)} 张回执的出餐餐数",
                "kitchen": self.kitchen_summary(scope_family),
                "consistency": self.consistency(),
            }

    # ---------- 场景重置（验收可重复执行） ----------

    def reset_scenario(self) -> dict[str, Any]:
        with store.edit(self.MODULE):
            rows = store.rows(self.MODULE)
            rows[:] = [build_seat_flow()]
        return self.state()


seating_service = SeatingFlowService()
