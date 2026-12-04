"""预警发布领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。

雨量警戒联动（新增）：
- accept_rain_evidence：受理降雨模块移送的雨量警戒证据，按「站点+观察窗」幂等，
  同站同窗重复核对只刷新证据、不产生第二张警次；
- confirm_publish：确认发布前重新核对雨量警戒证据，同一发送时段只允许一份实际公告，
  并把真实发送的站点、雨段和地区落库；
- shrink_scope：已受理未发布警次可凭原受理号缩减发布地区（低于阈值的地区不得继续发）；
- verify_late：核订迟报；warning_detail 可按原编号回查当时试算雨段、触发值与采用记录。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService
from app.store import store


def _text(value: Any, default: str = "") -> str:
    """None 安全的文本归一化，避免 str(None) 得到字面量 'None'。"""
    if value is None:
        return default
    text = str(value).strip()
    return text or default


class EarlyWarningService(BaseModuleService):
    MODULE = "early_warning"
    ENTITY = "预警信息"
    OPERATION_TERM = "分析研判"
    ACTION_HOLD = None
    LIST_FIELDS = ["预警编号", "隐患点", "预警等级", "影响范围", "发布范围", "发布人", "发布时间", "备注说明"]
    REQUIRED_FIELDS = ["预警编号", "隐患点", "预警等级"]
    STATUS_ORDER = ["待研判", "已受理", "已研判", "已发布", "已解除"]
    ACTION_RULES = {
        "分析研判": "已研判",
        "受理": "已受理",
        "确认发布": "已发布",
        "解除预警": "已解除",
        "升级预警": "待研判",
    }
    NEGATIVE_ACTIONS = []

    # ── 雨量警戒证据受理 ─────────────────────────────────────────────

    def accept_rain_evidence(
        self,
        evidence: dict[str, Any],
        *,
        operator: str,
        slot: str,
    ) -> tuple[dict[str, Any] | None, str]:
        """受理雨量警戒证据；同站同窗幂等，始终沿用原预警编号与受理号。"""
        station_code = evidence["监测站点编号"]
        window_key = f"{evidence['观察窗开始']}~{evidence['观察窗结束']}"
        triggered = list(evidence["触发地区"])
        if not triggered:
            return None, "证据中没有达到阈值的触发地区，无法受理"

        with store.edit(self.MODULE):
            rows = store.rows(self.MODULE)
            existing = next(
                (
                    row for row in rows
                    if row.get("触发来源") == "rainfall_record"
                    and row.get("监测站点编号") == station_code
                    and row.get("观察窗") == window_key
                ),
                None,
            )
            snapshot = self._snapshot(evidence)
            if existing is not None:
                # 幂等受理：只刷新证据与触发地区，保留原编号、原受理号、原发布地区与已发布状态。
                # 发布地区的缩减必须由预警发布侧凭受理号显式办理，降雨侧不得代改。
                existing["雨量证据"] = snapshot
                existing["当前触发地区"] = triggered
                existing.setdefault("证据变更记录", []).append({
                    "时间": datetime.now().strftime("%Y-%m-%d %H:%M"),
                    "办理人": operator,
                    "说明": "雨量警戒证据重新核对并刷新（沿用原受理号，不产生新警次；发布地区不变）",
                    "窗内累计雨量": evidence["窗内累计雨量"],
                })
                return existing, f"警戒证据已刷新，沿用原受理号 {existing.get('受理号')}"

            code = self._next_code(rows)
            accept_no = f"SL-{station_code.replace('-', '')}-1204"
            entry = {
                "id": max((int(row.get("id", 0)) for row in rows), default=0) + 1,
                "status": "已受理",
                "pending": True,
                "abnormal": True,
                "预警编号": code,
                "受理号": accept_no,
                "隐患点": f"{station_code} {evidence['监测站点']}降雨警戒区",
                "触发来源": "rainfall_record",
                "监测站点编号": station_code,
                "监测站点": evidence["监测站点"],
                "观察窗": window_key,
                "发送时段": slot,
                "预警等级": "橙色",
                "影响范围": "、".join(triggered),
                "发布范围": f"{evidence['监测站点']}属地政府、{'、'.join(triggered)}村组",
                "发布人": operator,
                "发布时间": "",
                "当前触发地区": triggered,
                "当前发布地区": list(triggered),
                "已剔除地区": [],
                "实际公告": False,
                "实际发布地区": [],
                "迟报核订": "未核订",
                "迟报说明": "",
                "雨量证据": snapshot,
                "证据变更记录": [{
                    "时间": datetime.now().strftime("%Y-%m-%d %H:%M"),
                    "办理人": operator,
                    "说明": "降雨记录模块移送雨量警戒证据，预警发布受理",
                    "窗内累计雨量": evidence["窗内累计雨量"],
                }],
                "备注说明": (
                    f"窗内累计{evidence['窗内累计雨量']:g}mm触发：{'、'.join(triggered)}"
                ),
            }
            rows.append(entry)
            return entry, f"雨量警戒证据已受理，预警编号 {code}，受理号 {accept_no}"

    def refresh_rain_evidence(
        self, station_code: str, evidence: dict[str, Any]
    ) -> list[dict[str, Any]]:
        """正式更正后刷新同站观察窗全部警次的证据快照（含已发布警次的回查留痕）。"""
        window_key = f"{evidence['观察窗开始']}~{evidence['观察窗结束']}"
        refreshed: list[dict[str, Any]] = []
        with store.edit(self.MODULE):
            for row in store.rows(self.MODULE):
                if (
                    row.get("触发来源") == "rainfall_record"
                    and row.get("监测站点编号") == station_code
                    and row.get("观察窗") == window_key
                ):
                    row["雨量证据"] = self._snapshot(evidence)
                    row["当前触发地区"] = list(evidence["触发地区"])
                    row.setdefault("证据变更记录", []).append({
                        "时间": datetime.now().strftime("%Y-%m-%d %H:%M"),
                        "说明": "正式更正后联动刷新试算雨段与触发值",
                        "窗内累计雨量": evidence["窗内累计雨量"],
                    })
                    refreshed.append({
                        "预警编号": row.get("预警编号"),
                        "受理号": row.get("受理号"),
                        "状态": row.get("status"),
                        "当前触发地区": row.get("当前触发地区"),
                    })
        return refreshed

    # ── 确认发布（含发送时段唯一公告约束） ───────────────────────────

    def confirm_publish(
        self, code: str, payload: dict[str, Any] | None = None
    ) -> tuple[dict[str, Any] | None, str]:
        payload = payload or {}
        operator = _text(payload.get("办理人"), "值班指挥员")
        with store.edit(self.MODULE):
            rows = store.rows(self.MODULE)
            warning = next((row for row in rows if row.get("预警编号") == code), None)
            if warning is None:
                return None, f"预警 {code} 不存在或已归档"
            if warning.get("status") == "已发布":
                return None, f"预警 {code} 已实际发布，同一警次不能重复发布"
            if warning.get("触发来源") != "rainfall_record":
                # 非雨量警次走通用动作，不在本办理流程内。
                return None, f"预警 {code} 不是雨量警戒警次，请走通用确认发布"

            slot = _text(payload.get("发送时段")) or _text(warning.get("发送时段"))
            evidence = warning.get("雨量证据") or {}
            latest_triggered = set(evidence.get("触发地区", []))
            planned = list(warning.get("当前发布地区", []))
            # 先核对最新雨量警戒证据：低于阈值的地区不得继续发。
            blocked = [area for area in planned if area not in latest_triggered]
            if blocked:
                return None, (
                    f"{'、'.join(blocked)} 最新试算已低于阈值，不能继续发送；"
                    "请先凭原受理号缩减发布地区后再提交公告"
                )
            if not planned:
                return None, "发布地区为空，无法发布，请先核对警戒证据"

            # 再校验发送时段：同一发送时段只允许一份实际公告。
            occupied = next(
                (
                    row for row in rows
                    if row.get("status") == "已发布"
                    and row.get("发送时段") == slot
                    and row.get("实际公告")
                    and row.get("预警编号") != code
                ),
                None,
            )
            if occupied is not None:
                return None, (
                    f"发送时段 {slot} 已存在实际公告 {occupied.get('预警编号')}，"
                    "同一发送时段只允许一份实际公告"
                )

            warning["status"] = "已发布"
            warning["pending"] = False
            warning["abnormal"] = True
            warning["发送时段"] = slot
            warning["实际公告"] = True
            warning["实际发布地区"] = list(planned)
            warning["发布时间"] = datetime.now().strftime("%Y-%m-%d %H:%M")
            warning["发布人"] = operator
            warning.setdefault("证据变更记录", []).append({
                "时间": warning["发布时间"],
                "办理人": operator,
                "说明": "确认发布前已重新核对雨量警戒证据，发送站点/雨段/地区随证据落库",
                "实际发布地区": list(planned),
                "发送时段": slot,
            })
            return warning, (
                f"预警 {code} 已在 {slot} 实际发布至：{'、'.join(planned)}"
            )

    # ── 凭原受理号缩减发布地区 ───────────────────────────────────────

    def shrink_scope(
        self, code: str, payload: dict[str, Any]
    ) -> tuple[dict[str, Any] | None, str]:
        remove_areas = [
            _text(item) for item in payload.get("剔除地区", []) if _text(item)
        ]
        operator = _text(payload.get("办理人"), "值班指挥员")
        if not remove_areas:
            return None, "未指定要剔除的地区"
        with store.edit(self.MODULE):
            warning = next(
                (row for row in store.rows(self.MODULE) if row.get("预警编号") == code),
                None,
            )
            if warning is None:
                return None, f"预警 {code} 不存在或已归档"
            if warning.get("status") == "已发布":
                return None, f"预警 {code} 已实际发布，不能再缩减地区"
            planned = list(warning.get("当前发布地区", []))
            unknown = [area for area in remove_areas if area not in planned]
            if unknown:
                return None, f"{'、'.join(unknown)} 不在当前发布地区内"
            evidence = warning.get("雨量证据") or {}
            latest_triggered = set(evidence.get("触发地区", []))
            remaining = [area for area in planned if area not in remove_areas]
            still_blocked = [area for area in remaining if area not in latest_triggered]
            if still_blocked:
                return None, (
                    f"保留地区 {'、'.join(still_blocked)} 已低于阈值，缩减后仍不具备发警条件"
                )
            if not remaining:
                return None, "剔除后发布地区为空，不能提交空公告"

            warning["当前发布地区"] = remaining
            warning["已剔除地区"] = list(warning.get("已剔除地区", [])) + remove_areas
            warning["影响范围"] = "、".join(remaining)
            warning["发布范围"] = f"{warning.get('监测站点', '')}属地政府、{'、'.join(remaining)}村组"
            warning["status"] = "已受理"
            warning["pending"] = True
            warning.setdefault("证据变更记录", []).append({
                "时间": datetime.now().strftime("%Y-%m-%d %H:%M"),
                "办理人": operator,
                "说明": f"凭原受理号 {warning.get('受理号')} 剔除 {'、'.join(remove_areas)}，仅保留 {'、'.join(remaining)}",
            })
            warning["备注说明"] = (
                f"{warning.get('备注说明', '')}（已缩减为仅发 {'、'.join(remaining)}，"
                f"剔除 {'、'.join(remove_areas)}）"
            ).strip()
            return warning, (
                f"预警 {code} 已凭原受理号 {warning.get('受理号')} 缩减为仅发：{'、'.join(remaining)}"
            )

    # ── 迟报核订与回查 ───────────────────────────────────────────────

    def verify_late(
        self, code: str, payload: dict[str, Any]
    ) -> tuple[dict[str, Any] | None, str]:
        note = _text(payload.get("迟报说明"), "关联雨段与触发值已复核，迟报情况核订无误")
        operator = _text(payload.get("办理人"), "值班指挥员")
        with store.edit(self.MODULE):
            warning = next(
                (row for row in store.rows(self.MODULE) if row.get("预警编号") == code),
                None,
            )
            if warning is None:
                return None, f"预警 {code} 不存在或已归档"
            warning["迟报核订"] = "已核订"
            warning["迟报说明"] = note
            warning.setdefault("证据变更记录", []).append({
                "时间": datetime.now().strftime("%Y-%m-%d %H:%M"),
                "办理人": operator,
                "说明": f"迟报核订：{note}",
            })
            return warning, f"预警 {code} 关联雨段与迟报已核订"

    def warning_detail(self, code: str) -> dict[str, Any] | None:
        """按原编号回查警次：当时试算雨段、触发值、采用记录与实际发送情况。"""
        warning = next(
            (row for row in store.rows(self.MODULE) if row.get("预警编号") == code),
            None,
        )
        return warning

    def evidence_bundle(self, code: str) -> dict[str, Any] | None:
        warning = self.warning_detail(code)
        if warning is None:
            return None
        return {
            "预警编号": warning.get("预警编号"),
            "受理号": warning.get("受理号"),
            "状态": warning.get("status"),
            "发送时段": warning.get("发送时段"),
            "当前触发地区": warning.get("当前触发地区", []),
            "当前发布地区": warning.get("当前发布地区", []),
            "实际公告": warning.get("实际公告", False),
            "实际发布地区": warning.get("实际发布地区", []),
            "迟报核订": warning.get("迟报核订"),
            "雨量证据": warning.get("雨量证据"),
            "证据变更记录": warning.get("证据变更记录", []),
        }

    def shift_summary(self, slot: str | None = None) -> dict[str, Any]:
        """本班发送情况：实际发了哪条，另一条是否留着下班可办的材料和原编号。"""
        slot = slot or "2026-12-04 08:00"
        rows = [
            row for row in store.rows(self.MODULE)
            if row.get("触发来源") == "rainfall_record"
        ]
        published = [
            {
                "预警编号": row.get("预警编号"),
                "受理号": row.get("受理号"),
                "监测站点": row.get("监测站点"),
                "发送时段": row.get("发送时段"),
                "实际发布地区": row.get("实际发布地区", []),
                "发布时间": row.get("发布时间"),
                "迟报核订": row.get("迟报核订"),
            }
            for row in rows
            if row.get("status") == "已发布" and row.get("发送时段") == slot
        ]
        carried = [
            {
                "预警编号": row.get("预警编号"),
                "受理号": row.get("受理号"),
                "监测站点": row.get("监测站点"),
                "观察窗": row.get("观察窗"),
                "当前发布地区": row.get("当前发布地区", []),
                "已剔除地区": row.get("已剔除地区", []),
                "雨量证据": row.get("雨量证据"),
                "可下班续办": True,
            }
            for row in rows
            if row.get("status") != "已发布" and row.get("发送时段") == slot
        ]
        return {
            "发送时段": slot,
            "本班实际公告": published,
            "留班续办材料": carried,
            "实际公告数量": len(published),
        }

    # ── 通用动作入口：雨量警次的确认发布必须走受约束办理流程 ─────────

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is not None and action == "确认发布" and entry.get("触发来源") == "rainfall_record":
            # 直接走带阈值/发送时段约束的办理流程，避免绕过警戒证据核对。
            return self.confirm_publish(str(entry.get("预警编号", "")), {})
        return super().run_action(entry_id, action)

    # ── 辅助 ─────────────────────────────────────────────────────────

    @staticmethod
    def _snapshot(evidence: dict[str, Any]) -> dict[str, Any]:
        """落库一份不可变的证据快照：试算雨段、触发值、采用与更正记录。"""
        return {
            "监测站点编号": evidence["监测站点编号"],
            "监测站点": evidence["监测站点"],
            "观察窗开始": evidence["观察窗开始"],
            "观察窗结束": evidence["观察窗结束"],
            "跨午夜窗口": evidence["跨午夜窗口"],
            "窗内累计雨量": evidence["窗内累计雨量"],
            "计量单位": evidence["计量单位"],
            "试算雨段": evidence["试算雨段"],
            "日累计记录（不计入累计）": evidence["日累计记录（不计入累计）"],
            "更正记录": evidence["更正记录"],
            "地区判定": evidence["地区判定"],
            "触发地区": evidence["触发地区"],
            "未触发地区": evidence["未触发地区"],
            "快照时间": datetime.now().strftime("%Y-%m-%d %H:%M"),
        }

    @staticmethod
    def _next_code(rows: list[dict[str, Any]]) -> str:
        max_no = 900
        for row in rows:
            code = str(row.get("预警编号", ""))
            if code.startswith("EW-"):
                try:
                    max_no = max(max_no, int(code.split("-", 1)[1]))
                except ValueError:
                    continue
        return f"EW-{max_no + 1}"
