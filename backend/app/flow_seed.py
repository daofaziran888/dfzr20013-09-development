"""家庭候补落桌演练场景的种子数据。

场景（验收主线）：
- 王家（F-WANG）共 3 位同行宾客，王建国（家庭联系人）与王雅琴先回复出席，
  第三人王小满迟到补报；
- 补报到达时，8 桌恰好有李家退回的 2 席（席位 7、8），9 桌还空 1 席（席位 10）；
- 当班正式接待林岚正在给赵家（F-ZHAO，3 桌）发落桌确认；
- 临时占位接待周敏只被授权代班赵家，不能代表王家接受拆桌安排。

候补转正时按桌号升序取用可落席位：8 桌 2 席 + 9 桌 1 席，形成跨 8/9 桌的拆桌方案，
经有权限的联系人或正式接待接受后，落桌回执锁定 3 份餐数，通知中实际桌号为 8 桌、9 桌。
"""
from __future__ import annotations

from typing import Any

EVENT_DATE = "2026-12-02"


def _seat(seat_no: int, state: str, **extra: Any) -> dict[str, Any]:
    seat: dict[str, Any] = {"seat_no": seat_no, "state": state}
    seat.update(extra)
    return seat


def _member(guest_id: str, name: str, role: str, *, reply: str, status: str,
            replied_at: str | None = None) -> dict[str, Any]:
    return {
        "guest_id": guest_id,
        "name": name,
        "role": role,
        "reply": reply,  # attending / declined / pending
        "replied_at": replied_at,
        "status": status,  # 待回复 / 候补中 / 已落桌 / 已谢绝
        "seat": None,
    }


def _receipt(receipt_no: str, family_id: str, family_name: str, contact_name: str,
             table_lines: list[dict[str, Any]], *, locked_at: str,
             confirmed_by: dict[str, str], split: bool) -> dict[str, Any]:
    meal_count = sum(int(line["meal_count"]) for line in table_lines)
    return {
        "receipt_no": receipt_no,
        "family_id": family_id,
        "family_name": family_name,
        "contact_name": contact_name,
        "issued_at": locked_at,
        "locked": True,
        "locked_at": locked_at,
        "confirmed_by": confirmed_by,
        "split": split,
        "tables": table_lines,
        "meal_count": meal_count,
        "kitchen_status": "已确认" if receipt_no == "RCPT-ZHAO-003" else "待后厨确认",
        "kitchen_confirmed_at": "2026-12-02 18:39" if receipt_no == "RCPT-ZHAO-003" else None,
        "kitchen_confirmed_by": "老陈" if receipt_no == "RCPT-ZHAO-003" else None,
    }


def _notice(notice_no: str, receipt: dict[str, Any], content: str, *,
            sent_at: str | None, status: str, sent_by: str = "林岚") -> dict[str, Any]:
    return {
        "notice_no": notice_no,
        "receipt_no": receipt["receipt_no"],
        "family_id": receipt["family_id"],
        "family_name": receipt["family_name"],
        "channel": "短信+宾客名册站内通知",
        "content": content,
        "tables": [line["table_no"] for line in receipt["tables"]],
        "meal_count": receipt["meal_count"],
        "status": status,  # 已发送 / 发送中
        "sent_at": sent_at,
        "sent_by": sent_by if status == "已发送" else None,
        "send_count": 1 if status == "已发送" else 0,
    }


def _line(table_no: int, seat_nos: list[int], members: list[tuple[str, str]]) -> dict[str, Any]:
    return {
        "table_no": table_no,
        "seat_nos": seat_nos,
        "seat_labels": [f"{table_no}桌-{no:02d}" for no in seat_nos],
        "member_ids": [gid for gid, _ in members],
        "member_names": [name for _, name in members],
        "meal_count": len(members),
    }


# 桌次占用规格：每一段 = (家庭id, 家庭名, 联系人, [(席位号, 宾客id, 姓名, 身份), ...])
# 特殊席位用 ("returned", 席位, 退回家庭id, 说明) 与 ("free", 席位) 标记。
TABLE_SPEC: dict[int, list[tuple[Any, ...]]] = {
    1: [
        ("F-WU", "吴家", "吴刚", [
            (1, "G-WU-1", "吴刚", "联系人"), (2, "G-WU-2", "郑华", "配偶"),
            (3, "G-WU-3", "吴迪", "子女"), (4, "G-WU-4", "吴敏", "亲属"),
            (5, "G-WU-5", "吴凯", "亲属")]),
        ("F-ZHENG", "郑家", "郑勇", [
            (6, "G-ZHENG-1", "郑勇", "联系人"), (7, "G-ZHENG-2", "冯雪", "配偶"),
            (8, "G-ZHENG-3", "郑浩", "子女"), (9, "G-ZHENG-4", "郑琳", "亲属"),
            (10, "G-ZHENG-5", "郑鑫", "亲属")]),
    ],
    2: [
        ("F-SUN", "孙家", "孙鹏", [
            (1, "G-SUN-1", "孙鹏", "联系人"), (2, "G-SUN-2", "李娜", "配偶"),
            (3, "G-SUN-3", "孙悦", "子女"), (4, "G-SUN-4", "孙浩", "子女")]),
        ("F-ZHOU", "周家", "周杰", [
            (5, "G-ZHOU-1", "周杰", "联系人"), (6, "G-ZHOU-2", "吴倩", "配偶"),
            (7, "G-ZHOU-3", "周彤", "子女")]),
        ("F-XU", "徐家", "徐强", [
            (8, "G-XU-1", "徐强", "联系人"), (9, "G-XU-2", "马丽", "配偶"),
            (10, "G-XU-3", "徐磊", "子女")]),
    ],
    3: [
        ("F-ZHAO", "赵家", "赵一鸣", [
            (1, "G-ZHAO-1", "赵一鸣", "联系人"), (2, "G-ZHAO-2", "孙丽", "配偶"),
            (3, "G-ZHAO-3", "赵小宇", "子女"), (4, "G-ZHAO-4", "赵桂兰", "母亲")]),
        ("F-LU", "卢家", "卢强", [
            (5, "G-LU-1", "卢强", "联系人"), (6, "G-LU-2", "蒋雯", "配偶"),
            (7, "G-LU-3", "卢杰", "子女"), (8, "G-LU-4", "卢敏", "亲属"),
            (9, "G-LU-5", "卢涛", "亲属"), (10, "G-LU-6", "卢燕", "亲属")]),
    ],
    4: [
        ("F-HU", "胡家", "胡军", [
            (1, "G-HU-1", "胡军", "联系人"), (2, "G-HU-2", "郭萍", "配偶"),
            (3, "G-HU-3", "胡静", "子女"), (4, "G-HU-4", "胡涛", "亲属"),
            (5, "G-HU-5", "胡燕", "亲属")]),
        ("F-GUO", "郭家", "郭明", [
            (6, "G-GUO-1", "郭明", "联系人"), (7, "G-GUO-2", "何欢", "配偶"),
            (8, "G-GUO-3", "郭亮", "子女"), (9, "G-GUO-4", "郭婷", "亲属"),
            (10, "G-GUO-5", "郭峰", "亲属")]),
    ],
    5: [
        ("F-LUO", "罗家", "罗成", [
            (1, "G-LUO-1", "罗成", "联系人"), (2, "G-LUO-2", "高燕", "配偶"),
            (3, "G-LUO-3", "罗宇", "子女"), (4, "G-LUO-4", "罗萱", "子女")]),
        ("F-SONG", "宋家", "宋健", [
            (5, "G-SONG-1", "宋健", "联系人"), (6, "G-SONG-2", "唐婉", "配偶"),
            (7, "G-SONG-3", "宋阳", "子女")]),
        ("F-HAN", "韩家", "韩雪", [
            (8, "G-HAN-1", "韩雪", "联系人"), (9, "G-HAN-2", "曹阳", "配偶"),
            (10, "G-HAN-3", "韩梅", "母亲")]),
    ],
    6: [
        ("F-FENG", "冯家", "冯远", [
            (1, "G-FENG-1", "冯远", "联系人"), (2, "G-FENG-2", "董洁", "配偶"),
            (3, "G-FENG-3", "冯刚", "子女"), (4, "G-FENG-4", "冯颖", "亲属"),
            (5, "G-FENG-5", "冯超", "亲属")]),
        ("F-DENG", "邓家", "邓辉", [
            (6, "G-DENG-1", "邓辉", "联系人"), (7, "G-DENG-2", "许晴", "配偶"),
            (8, "G-DENG-3", "邓丽", "子女"), (9, "G-DENG-4", "邓军", "亲属"),
            (10, "G-DENG-5", "邓雪", "亲属")]),
    ],
    7: [
        ("F-CAO", "曹家", "曹阳", [
            (1, "G-CAO-1", "曹阳", "联系人"), (2, "G-CAO-2", "谢楠", "配偶"),
            (3, "G-CAO-3", "曹磊", "子女"), (4, "G-CAO-4", "曹颖", "子女")]),
        ("F-PENG", "彭家", "彭飞", [
            (5, "G-PENG-1", "彭飞", "联系人"), (6, "G-PENG-2", "曾柔", "配偶"),
            (7, "G-PENG-3", "彭浩", "子女")]),
        ("F-TIAN", "田家", "田亮", [
            (8, "G-TIAN-1", "田亮", "联系人"), (9, "G-TIAN-2", "于娜", "配偶"),
            (10, "G-TIAN-3", "田甜", "子女")]),
    ],
    8: [
        ("F-ZHANG8", "张家", "张维", [
            (1, "G-ZHANG8-1", "张维", "联系人"), (2, "G-ZHANG8-2", "刘芳", "配偶"),
            (3, "G-ZHANG8-3", "张磊", "子女"), (4, "G-ZHANG8-4", "张敏", "亲属")]),
        ("F-LI", "李家", "李保国", [
            (5, "G-LI-1", "李保国", "联系人"), (6, "G-LI-2", "李梅", "配偶")]),
        ("returned", 7, "F-LI", "李家原报4人，两人临时缺席，退回8桌7、8两席"),
        ("returned", 8, "F-LI", "李家原报4人，两人临时缺席，退回8桌7、8两席"),
        ("F-CHEN8", "陈家", "陈涛", [
            (9, "G-CHEN8-1", "陈涛", "联系人"), (10, "G-CHEN8-2", "陈静", "配偶")]),
    ],
    9: [
        ("F-LIU9", "刘家", "刘德胜", [
            (1, "G-LIU9-1", "刘德胜", "联系人"), (2, "G-LIU9-2", "周慧", "配偶"),
            (3, "G-LIU9-3", "刘洋", "子女"), (4, "G-LIU9-4", "刘倩", "子女"),
            (5, "G-LIU9-5", "刘军", "亲属"), (6, "G-LIU9-6", "刘莹", "亲属")]),
        ("F-HE9", "何家", "何伟", [
            (7, "G-HE9-1", "何伟", "联系人"), (8, "G-HE9-2", "李丽", "配偶"),
            (9, "G-HE9-3", "何强", "子女")]),
        ("free", 10),
    ],
    10: [
        ("F-REN", "任家", "任达", [
            (1, "G-REN-1", "任达", "联系人"), (2, "G-REN-2", "姜华", "配偶"),
            (3, "G-REN-3", "任静", "子女"), (4, "G-REN-4", "任伟", "亲属"),
            (5, "G-REN-5", "任娟", "亲属")]),
        ("F-YAO", "姚家", "姚峰", [
            (6, "G-YAO-1", "姚峰", "联系人"), (7, "G-YAO-2", "沈冰", "配偶"),
            (8, "G-YAO-3", "姚迪", "子女"), (9, "G-YAO-4", "姚瑶", "亲属"),
            (10, "G-YAO-5", "姚军", "亲属")]),
    ],
}


def _build_settled_world() -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """根据桌次规格生成桌台账、已办完家庭、回执和通知。"""
    tables: list[dict[str, Any]] = []
    families: list[dict[str, Any]] = []
    receipts: list[dict[str, Any]] = []
    notices: list[dict[str, Any]] = []

    for table_no in range(1, 11):
        seats = [_seat(no, "free") for no in range(1, 11)]
        segments = TABLE_SPEC[table_no]
        # 同一桌可能有多个家庭段，按家庭聚合一行回执。
        for seg in segments:
            kind = seg[0]
            if kind == "returned":
                _, seat_no, returned_by, reason = seg
                seats[seat_no - 1] = _seat(
                    seat_no, "returned", returned_by=returned_by, return_reason=reason,
                    returned_at=f"{EVENT_DATE} 16:20")
                continue
            if kind == "free":
                _, seat_no = seg
                seats[seat_no - 1] = _seat(seat_no, "free")
                continue
            family_id, family_name, contact_name, people = seg
            line = _line(table_no, [p[0] for p in people], [(p[1], p[2]) for p in people])
            for seat_no, guest_id, guest_name, role in people:
                seats[seat_no - 1] = _seat(
                    seat_no, "allocated", family_id=family_id, guest_id=guest_id,
                    guest_name=guest_name)
            family = {
                "id": family_id,
                "code": f"FAM-{family_id.replace('F-', '')}",
                "name": family_name,
                "contact_guest_id": people[0][1],
                "contact_name": contact_name,
                "contact_phone": f"139-{1000 + (sum(ord(ch) for ch in family_id) * 37) % 9000}-{table_no:02d}00",
                "expected_count": len(people),
                "status": "已通知",
                "application_no": f"APP-{family_id.replace('F-', '')}-{EVENT_DATE.replace('-', '')}",
                "members": [
                    _member(gid, gname, role, reply="attending", status="已落桌",
                            replied_at=f"{EVENT_DATE} 09:{(table_no * 7 + i) % 60:02d}")
                    for i, (_, gid, gname, role) in enumerate(people)
                ],
                "pending_plan": None,
                "receipt_no": None,
                "notice_no": None,
                "note": "历史已办完家庭",
            }
            receipt_no = f"RCPT-{family_id.replace('F-', '')}-T{table_no:02d}"
            receipt = _receipt(
                receipt_no, family_id, family_name, contact_name, [line],
                locked_at=f"{EVENT_DATE} 17:{(table_no * 3) % 60:02d}",
                confirmed_by={"id": "STF-LIN", "name": "林岚", "role": "接待"},
                split=False)
            family["receipt_no"] = receipt_no
            # 把席位回写到成员。
            for member, (seat_no, _gid, _gname, _role) in zip(family["members"], people):
                member["seat"] = {"table_no": table_no, "seat_no": seat_no}
            content = (
                f"【{family_name}落桌通知】{contact_name}您好，您家{len(people)}位已确认出席，"
                f"实际落桌：{table_no}桌 {len(people)}席（{ '、'.join(line['member_names']) }）。"
                f"回执 {receipt_no} 已锁定出餐{len(people)}份。")
            notice_no = f"NTC-{family_id.replace('F-', '')}-T{table_no:02d}"
            sent_at = f"{EVENT_DATE} 17:{(table_no * 5 + 10) % 60:02d}"
            notice = _notice(notice_no, receipt, content, sent_at=sent_at, status="已发送")
            family["notice_no"] = notice_no
            receipts.append(receipt)
            notices.append(notice)
            families.append(family)
        tables.append({"table_no": table_no, "capacity": 10, "area": "婚宴主宴区", "seats": seats})

    # 赵家是接待“正在发确认”的另一家：通知刚刚送达，作为交班时的现场背景。
    zhao_notice = next(n for n in notices if n["family_id"] == "F-ZHAO")
    zhao_notice["sent_at"] = f"{EVENT_DATE} 18:38"
    zhao_notice["send_count"] = 1
    return tables, families, receipts, notices


def build_seat_flow() -> dict[str, Any]:
    tables, settled_families, receipts, notices = _build_settled_world()

    wang = {
        "id": "F-WANG",
        "code": "FAM-WANG",
        "name": "王家",
        "contact_guest_id": "G-WANG-1",
        "contact_name": "王建国",
        "contact_phone": "138-0008-0808",
        "expected_count": 3,
        "status": "答复中",  # 两人先回复、第三人迟到未报
        "application_no": "APP-WANG-20261202",
        "members": [
            _member("G-WANG-1", "王建国", "家庭联系人/父亲", reply="attending",
                    status="候补中", replied_at=f"{EVENT_DATE} 10:02"),
            _member("G-WANG-2", "王雅琴", "配偶", reply="attending",
                    status="候补中", replied_at=f"{EVENT_DATE} 10:15"),
            _member("G-WANG-3", "王小满", "儿子（迟到补报）", reply="pending",
                    status="待回复", replied_at=None),
        ],
        "pending_plan": None,
        "receipt_no": None,
        "notice_no": None,
        "note": "主线验收家庭：第三人补报撞上8桌两席退回与9桌一空席",
    }

    staff = [
        {"id": "STF-LIN", "name": "林岚", "role": "接待", "kind": "正式",
         "active": True, "delegated_family_ids": [],
         "note": "当班正式接待，可办理全部家庭的拆桌接受与落桌通知"},
        {"id": "STF-ZHOU", "name": "周敏", "role": "接待", "kind": "临时占位",
         "active": True, "delegated_family_ids": ["F-ZHAO"],
         "note": "临时占位接待，仅授权代班赵家签到确认，不能代表另一户（王家）确认"},
        {"id": "STF-KITCHEN", "name": "老陈", "role": "后厨", "kind": "正式",
         "active": True, "delegated_family_ids": [],
         "note": "后厨出餐负责人，按锁定回执确认餐数"},
    ]

    logs = [
        {"id": "LOG-0001", "at": f"{EVENT_DATE} 10:02", "family_id": "F-WANG",
         "action": "宾客答复", "actor": "王建国（家庭联系人）",
         "summary": "王建国回复出席，王家答复进度 1/3"},
        {"id": "LOG-0002", "at": f"{EVENT_DATE} 10:15", "family_id": "F-WANG",
         "action": "宾客答复", "actor": "王雅琴",
         "summary": "王雅琴回复出席，王家答复进度 2/3；第三人王小满尚未回复，申请保持开放"},
        {"id": "LOG-0003", "at": f"{EVENT_DATE} 16:20", "family_id": "F-LI",
         "action": "退回席位", "actor": "接待林岚",
         "summary": "李家确认实际出餐2人，退回8桌7、8两席回池"},
        {"id": "LOG-0004", "at": f"{EVENT_DATE} 17:38", "family_id": "F-ZHAO",
         "action": "后厨确认餐数", "actor": "后厨老陈",
         "summary": "后厨按 RCPT-ZHAO-T3 确认3桌4份出餐"},
        {"id": "LOG-0005", "at": f"{EVENT_DATE} 18:38", "family_id": "F-ZHAO",
         "action": "发送落桌通知", "actor": "接待林岚",
         "summary": "正在给赵家发送3桌4席落桌确认通知"},
        {"id": "LOG-0006", "at": f"{EVENT_DATE} 18:40", "family_id": "F-WANG",
         "action": "现场席位快照", "actor": "系统",
         "summary": "8桌有两席退回（7、8号），9桌还有一席空着（10号）；王家第三人补报尚未到达"},
    ]

    return {
        "scenario": {
            "key": "wang_waitlist_collision",
            "title": "王家迟到补报撞上两席退回的候补转正验收场景",
            "event_time": f"{EVENT_DATE} 18:40",
            "desk_activity": "当班正式接待林岚正在给赵家（3桌）发送落桌确认；临时占位接待周敏在签到台代班赵家。",
            "main_family_id": "F-WANG",
            "third_guest_id": "G-WANG-3",
            "collision": {
                "returned_table_no": 8,
                "returned_seat_nos": [7, 8],
                "returned_count": 2,
                "empty_table_no": 9,
                "empty_seat_nos": [10],
                "empty_count": 1,
            },
            "expected": {
                "notice_tables": [8, 9],
                "wang_locked_meal_count": 3,
                "wang_table_lines": [
                    {"table_no": 8, "meal_count": 2, "member_names": ["王建国", "王雅琴"]},
                    {"table_no": 9, "meal_count": 1, "member_names": ["王小满"]},
                ],
                "denied_actor": {"actor_id": "STF-ZHOU", "name": "周敏", "role": "接待", "kind": "临时占位"},
                "valid_actors": [
                    {"actor_id": "G-WANG-1", "name": "王建国", "role": "家庭联系人"},
                    {"actor_id": "STF-LIN", "name": "林岚", "role": "接待"},
                ],
            },
            "acceptance_checks": [
                "王家第三人补报后，接待能否完成候补转正并发落桌通知",
                "落桌通知里实际在哪几桌（应为 8 桌、9 桌拆桌）",
                "后厨按家庭落桌回执确认的王家餐数（应为 3 份）",
                "临时占位接待周敏不能代表王家接受拆桌；重复回复不占第二个落桌位；重发能找到上次办理结果",
            ],
        },
        "staff": staff,
        "tables": tables,
        "families": [wang, *settled_families],
        "receipts": receipts,
        "notices": notices,
        "logs": logs,
        "log_seq": len(logs),
        "plan_seq": 0,
        "receipt_seq": 0,
        "notice_seq": 0,
    }
