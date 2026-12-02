"""家庭候补落桌流程接口：宾客答复、候补转正、拆桌授权、落桌通知、回执与后厨餐数。

路由在 routers 汇总中先于通用资源路由注册，避免 /api/{module}/{entry_id} 吞掉两级路径。
业务规则全部在 app.services.seating，路由层只做参数接收与结果回传；
业务拒绝沿用平台约定返回 200 + {ok:false, code, message}，便于工作台与验收脚本统一处理。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.services.seating import seating_service

router = APIRouter(prefix="/api/seating", tags=["家庭候补落桌"])


class ActorBody(BaseModel):
    operator: str | None = None
    actor_name: str | None = None
    actor_id: str | None = None
    role: str | None = None
    note: str | None = None


class ReplyBody(ActorBody):
    guest_id: str | None = None
    guest_name: str | None = None
    attending: bool | str | None = True
    at: str | None = None


class ConvertBody(ActorBody):
    accept_split: bool = False
    auto_accept: bool = False


class NoticeBody(ActorBody):
    resend: bool = False


class KitchenBody(ActorBody):
    family_id: str | None = None
    receipt_no: str | None = None


def _data(payload: BaseModel) -> dict[str, Any]:
    return payload.model_dump(exclude_none=True)


@router.get("/state")
def seating_state() -> dict[str, Any]:
    """工作台一次性数据：场景、人员、桌台账、家庭、回执、通知、日志、交班待办、后厨与一致性。"""
    return seating_service.state()


@router.get("/overview")
def seating_overview() -> dict[str, Any]:
    state = seating_service.state()
    return {
        "scenario": state["scenario"],
        "handover": state["handover"],
        "kitchen": state["kitchen"],
        "consistency": state["consistency"],
        "tables": state["tables"],
    }


@router.get("/consistency")
def seating_consistency() -> dict[str, Any]:
    return seating_service.consistency()


@router.get("/tables")
def seating_tables() -> dict[str, Any]:
    return {"items": seating_service.tables_view()}


@router.get("/families")
def seating_families() -> dict[str, Any]:
    state = seating_service.state()
    return {"items": state["families"], "total": len(state["families"])}


@router.get("/families/{family_id}")
def seating_family_detail(family_id: str) -> dict[str, Any]:
    agg = seating_service._agg()  # noqa: SLF001 - 只读聚合
    family = seating_service._find_family(agg, family_id)  # noqa: SLF001
    if family is None:
        raise HTTPException(status_code=404, detail=f"家庭 {family_id} 不存在")
    return seating_service._family_view(agg, family)  # noqa: SLF001


@router.post("/families/{family_id}/replies")
def submit_reply(family_id: str, body: ReplyBody) -> dict[str, Any]:
    return seating_service.submit_reply(family_id, _data(body))


@router.post("/families/{family_id}/waitlist/convert")
def convert_waitlist(family_id: str, body: ConvertBody) -> dict[str, Any]:
    return seating_service.convert_waitlist(family_id, _data(body))


@router.post("/families/{family_id}/arrangement/accept")
def accept_arrangement(family_id: str, body: ActorBody) -> dict[str, Any]:
    return seating_service.accept_arrangement(family_id, _data(body))


@router.post("/families/{family_id}/notice/send")
def send_notice(family_id: str, body: NoticeBody) -> dict[str, Any]:
    # 首次发送与接待重发走同一幂等通道：已有回执通知时返回上次结果，不新建通知。
    return seating_service.send_notice(family_id, _data(body))


@router.get("/handover")
def seating_handover() -> dict[str, Any]:
    return seating_service.handover()


@router.get("/kitchen")
def seating_kitchen(family_id: str | None = None) -> dict[str, Any]:
    return seating_service.kitchen_summary(family_id)


@router.post("/kitchen/confirm")
def kitchen_confirm(body: KitchenBody) -> dict[str, Any]:
    return seating_service.kitchen_confirm(_data(body))


@router.get("/receipts")
def seating_receipts() -> dict[str, Any]:
    agg = seating_service._agg()  # noqa: SLF001
    return {"items": agg["receipts"], "total": len(agg["receipts"])}


@router.get("/receipts/{receipt_no}")
def seating_receipt_detail(receipt_no: str) -> dict[str, Any]:
    receipt = seating_service._find_receipt(seating_service._agg(), receipt_no)  # noqa: SLF001
    if receipt is None:
        raise HTTPException(status_code=404, detail=f"落桌回执 {receipt_no} 不存在")
    return receipt


@router.get("/notices/{notice_no}")
def seating_notice_detail(notice_no: str) -> dict[str, Any]:
    agg = seating_service._agg()  # noqa: SLF001
    notice = next((n for n in agg["notices"] if n.get("notice_no") == notice_no), None)
    if notice is None:
        raise HTTPException(status_code=404, detail=f"落桌通知 {notice_no} 不存在")
    return notice


@router.post("/reset")
def reset_scenario() -> dict[str, Any]:
    return {"ok": True, "message": "王家候补落桌演练场景已重置为初始种子状态",
            "state": seating_service.reset_scenario()}
