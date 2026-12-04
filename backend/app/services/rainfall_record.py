"""降雨记录领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。

雨量警戒办理流程（新增）：
- station_detail：按站点打开时段详情，核对观察窗与跨日计量；
- register_correction：同站同时段的更正登记，正式更正覆盖采用值且不产生第二笔雨量；
- alert_check：按站点核对各地区警戒阈值，把雨量警戒证据送给预警发布模块。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.services import rain_alert_domain as domain
from app.services.base import BaseModuleService
from app.store import store


def _text(value: Any, default: str = "") -> str:
    """None 安全的文本归一化，避免 str(None) 得到字面量 'None'。"""
    if value is None:
        return default
    text = str(value).strip()
    return text or default


class RainfallRecordService(BaseModuleService):
    MODULE = "rainfall_record"
    ENTITY = "降雨数据"
    OPERATION_TERM = "录入数据"
    ACTION_HOLD = None
    LIST_FIELDS = ["监测站点", "小时雨量", "日累计雨量", "降雨强度", "触发阈值", "记录人", "记录日期", "备注说明"]
    REQUIRED_FIELDS = ["监测站点", "小时雨量", "日累计雨量"]
    STATUS_ORDER = ["已记录", "正常降雨", "暴雨预警", "特大暴雨"]
    ACTION_RULES = {"录入数据": "正常降雨", "暴雨警报": "暴雨预警", "特大警报": "特大暴雨", "解除警报": "已记录"}
    NEGATIVE_ACTIONS = []

    # ── 雨量警戒办理流程 ─────────────────────────────────────────────

    def list_alert_stations(self) -> dict[str, Any]:
        """列出全部纳入雨量警戒核对的站点及其当前试算结论。"""
        stations = []
        for code, profile in domain.STATION_PROFILES.items():
            evidence = domain.build_window_evidence(code, store.rows(self.MODULE))
            stations.append({
                "监测站点编号": code,
                "监测站点": profile["站点名称"],
                "观察窗": f"{profile['观察窗开始']} ~ {profile['观察窗结束']}",
                "跨午夜窗口": profile["跨午夜"],
                "窗内累计雨量": evidence["窗内累计雨量"],
                "触发地区": evidence["触发地区"],
                "未触发地区": evidence["未触发地区"],
                "地区判定": evidence["地区判定"],
            })
        return {"发送时段": domain.CURRENT_SLOT, "站点": stations}

    def station_detail(self, station_code: str) -> dict[str, Any]:
        """从降雨记录列表打开该站时段详情，核对跨日计量与逐时段采用值。"""
        profile = domain.station_profile(station_code)
        if profile is None:
            raise ValueError(f"站点 {station_code} 未纳入雨量警戒核对范围")
        evidence = domain.build_window_evidence(station_code, store.rows(self.MODULE))
        evidence["阈值配置"] = profile["地区阈值"]
        return evidence

    def register_correction(self, payload: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        """登记同站同时段的雨量更正。

        规则：
        - 更正不是第二笔雨量，不单独参与累计；
        - 同一站同一时段只允许一笔正式更正，重复提交被拒绝（防止第二次相同触发）；
        - 正式更正覆盖原时段采用值并联动刷新已受理预警的证据；
        - 非正式更正只留痕，试算仍以原采用值/正式更正值为准。
        """
        station_code = _text(payload.get("监测站点编号"))
        slot_id = payload.get("关联时段ID")
        nature = _text(payload.get("更正性质"))
        operator = _text(payload.get("办理人"), "值班监测员")
        if domain.station_profile(station_code) is None:
            return None, f"站点 {station_code} 未纳入雨量警戒核对范围"
        if nature not in (domain.CORRECTION_FORMAL, domain.CORRECTION_INFORMAL):
            return None, "更正性质必须是「正式更正」或「非正式更正」"
        try:
            slot_id = int(slot_id)
        except (TypeError, ValueError):
            return None, "关联时段ID 缺失或不是有效记录ID"

        # 第一步：只在降雨模块事务内完成更正落库与采用值覆盖，
        # 不得在事务内再开第二个模块的写事务（SQLite 会自锁）。
        with store.edit(self.MODULE):
            rows = store.rows(self.MODULE)
            target = next((row for row in rows if row.get("id") == slot_id), None)
            if target is None or target.get("监测站点编号") != station_code:
                return None, f"站点 {station_code} 下找不到时段记录 {slot_id}"
            if target.get("记录类型", domain.KIND_HOURLY) != domain.KIND_HOURLY:
                return None, "只允许对小时雨量时段办理更正，日累计与更正记录不能再更正"

            duplicates = [
                row for row in rows
                if row.get("记录类型") == domain.KIND_CORRECTION
                and row.get("监测站点编号") == station_code
                and row.get("关联时段ID") == slot_id
                and row.get("更正性质") == nature
            ]
            if duplicates:
                return None, (
                    f"该站此时段已存在一笔{nature}（记录编号 {duplicates[-1].get('记录编号')}），"
                    "同一时段不能重复办理同类更正"
                )

            before = target.get("正式采用雨量")
            before_value = domain.mm(before if before not in (None, "") else target.get("小时雨量"))
            after_value = domain.mm(payload.get("更正后雨量"))
            station_corrections = sum(
                1 for row in rows
                if row.get("记录类型") == domain.KIND_CORRECTION
                and row.get("监测站点编号") == station_code
            )
            base_no = _text(target.get("记录编号"), f"{station_code}-{slot_id}")
            record_no = f"{base_no}-C{station_corrections + 1}"
            entry = {
                "id": max((int(row.get("id", 0)) for row in rows), default=0) + 1,
                "status": "已记录",
                "pending": False,
                "abnormal": nature == domain.CORRECTION_FORMAL,
                "监测站点": target.get("监测站点"),
                "监测站点编号": station_code,
                "记录类型": domain.KIND_CORRECTION,
                "记录编号": record_no,
                "关联时段ID": slot_id,
                "小时时段": target.get("小时时段"),
                "更正性质": nature,
                "更正前雨量": f"{before_value:g}mm",
                "更正后雨量": f"{after_value:g}mm",
                "更正时间": payload.get("更正时间")
                or datetime.now().strftime("%Y-%m-%d %H:%M"),
                "记录人": operator,
                "记录日期": _text(payload.get("更正时间"))[:10] or "2026-12-04",
                "备注说明": _text(payload.get("备注说明")),
            }
            # 列表字段补齐，保证通用列表/导出不缺列。
            entry["小时雨量"] = entry["更正后雨量"]
            entry["日累计雨量"] = target.get("日累计雨量", "")
            entry["降雨强度"] = target.get("降雨强度", "")
            entry["触发阈值"] = target.get("触发阈值", "")
            rows.append(entry)

            if nature == domain.CORRECTION_FORMAL:
                target["正式采用雨量"] = f"{after_value:g}mm"
                target["备注说明"] = (
                    f"{target.get('备注说明', '')}（已被正式更正 "
                    f"由 {before_value:g}mm 改为 {after_value:g}mm）"
                ).strip()

        # 第二步：正式更正在独立事务内联动刷新预警证据；读证据在事务外完成。
        refreshed: list[dict[str, Any]] = []
        if nature == domain.CORRECTION_FORMAL:
            refreshed = self._refresh_warning_evidence(station_code)
        evidence = domain.build_window_evidence(station_code, store.rows(self.MODULE))
        return {
            "更正记录": entry,
            "刷新的预警": refreshed,
            "证据": evidence,
        }, f"{nature}已登记，原时段采用值已按规则处理"

    def alert_check(self, payload: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        """按站点核对警戒阈值，把雨量警戒证据送给预警发布并取得/更新受理号。"""
        station_code = _text(payload.get("监测站点编号"))
        operator = _text(payload.get("办理人"), "值班监测员")
        slot = _text(payload.get("发送时段")) or domain.CURRENT_SLOT
        if domain.station_profile(station_code) is None:
            return None, f"站点 {station_code} 未纳入雨量警戒核对范围"

        evidence = domain.build_window_evidence(station_code, store.rows(self.MODULE))
        if not evidence["触发地区"]:
            return None, (
                f"窗内累计 {evidence['窗内累计雨量']:g}mm 未达到任何地区阈值，"
                "不能向预警发布移送警戒证据"
            )
        from app.services.early_warning import EarlyWarningService

        warning_service = EarlyWarningService()
        result, message = warning_service.accept_rain_evidence(
            evidence, operator=operator, slot=slot
        )
        if result is None:
            return None, message
        return {"证据": evidence, "预警": result}, message

    # ── 内部联动 ─────────────────────────────────────────────────────

    def _refresh_warning_evidence(self, station_code: str) -> list[dict[str, Any]]:
        """正式更正后，联动刷新同站观察窗已受理/已发布预警的试算证据快照。"""
        from app.services.early_warning import EarlyWarningService

        evidence = domain.build_window_evidence(station_code, store.rows(self.MODULE))
        return EarlyWarningService().refresh_rain_evidence(station_code, evidence)
