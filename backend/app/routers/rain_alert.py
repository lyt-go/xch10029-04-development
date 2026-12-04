"""雨量警戒办理流程路由：降雨记录 → 警戒证据 → 预警发布。

固定路径必须在通用动态路由 /api/{module} 之前注册，否则会被当作 module 名匹配。
路由层只做参数接收与服务分派，全部业务判断在 services 内完成。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.services.early_warning import EarlyWarningService
from app.services.rainfall_record import RainfallRecordService

router = APIRouter(prefix="/api/rain-alert", tags=["雨量警戒办理流程"])


class CorrectionPayload(BaseModel):
    监测站点编号: str
    关联时段ID: int
    更正性质: str
    更正后雨量: Any
    更正时间: str | None = None
    办理人: str | None = None
    备注说明: str | None = None


class StationPayload(BaseModel):
    监测站点编号: str
    办理人: str | None = None
    发送时段: str | None = None


class PublishPayload(BaseModel):
    办理人: str | None = None
    发送时段: str | None = None


class ScopePayload(BaseModel):
    剔除地区: list[str] = Field(default_factory=list)
    办理人: str | None = None


class LatePayload(BaseModel):
    迟报说明: str | None = None
    办理人: str | None = None


@router.get("/stations")
def list_stations() -> dict[str, Any]:
    """纳入雨量警戒核对的站点清单与当前试算结论。"""
    return RainfallRecordService().list_alert_stations()


@router.get("/stations/{station_code}")
def station_detail(station_code: str) -> dict[str, Any]:
    """从降雨记录列表打开该站时段详情，核对跨日计量。"""
    try:
        return RainfallRecordService().station_detail(station_code)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/corrections")
def register_correction(payload: CorrectionPayload) -> dict[str, Any]:
    """同站同时段雨量更正（正式/非正式），正式更正覆盖采用值且不产生第二笔雨量。"""
    entry, message = RainfallRecordService().register_correction(payload.model_dump())
    if entry is None:
        raise HTTPException(status_code=400, detail=message)
    return {"ok": True, "message": message, **entry}


@router.post("/check")
def alert_check(payload: StationPayload) -> dict[str, Any]:
    """按站点核对警戒阈值，把雨量警戒证据送给预警发布并取得受理号。"""
    entry, message = RainfallRecordService().alert_check(payload.model_dump())
    if entry is None:
        raise HTTPException(status_code=400, detail=message)
    return {"ok": True, "message": message, **entry}


@router.get("/warnings")
def shift_summary(slot: str | None = None) -> dict[str, Any]:
    """本班发送情况：实际公告与留班续办材料。"""
    return EarlyWarningService().shift_summary(slot)


@router.get("/warnings/{code}")
def warning_detail(code: str) -> dict[str, Any]:
    """预警落库后重新打开原警次，回查关联的具体雨段、触发值与迟报核订。"""
    bundle = EarlyWarningService().evidence_bundle(code)
    if bundle is None:
        raise HTTPException(status_code=404, detail=f"预警 {code} 不存在或已归档")
    return bundle


@router.post("/warnings/{code}/publish")
def confirm_publish(code: str, payload: PublishPayload) -> dict[str, Any]:
    """确认发布：发布前重新核对证据；同一发送时段只允许一份实际公告。"""
    entry, message = EarlyWarningService().confirm_publish(code, payload.model_dump())
    if entry is None:
        raise HTTPException(status_code=400, detail=message)
    return {"ok": True, "message": message, "entry": entry}


@router.post("/warnings/{code}/shrink")
def shrink_scope(code: str, payload: ScopePayload) -> dict[str, Any]:
    """已受理未发布警次凭原受理号缩减为只发保留地区。"""
    entry, message = EarlyWarningService().shrink_scope(code, payload.model_dump())
    if entry is None:
        raise HTTPException(status_code=400, detail=message)
    return {"ok": True, "message": message, "entry": entry}


@router.post("/warnings/{code}/late-verify")
def verify_late(code: str, payload: LatePayload) -> dict[str, Any]:
    """核订该警次关联雨段与迟报情况。"""
    entry, message = EarlyWarningService().verify_late(code, payload.model_dump())
    if entry is None:
        raise HTTPException(status_code=400, detail=message)
    return {"ok": True, "message": message, "entry": entry}
