"""雨量警戒领域配置与纯函数：观察窗、跨午夜时段、站点/地区阈值。

设计约定（对应业务规则）：
- 累计雨量只取同一站点落在本次观察窗内的「小时雨量」；
- 跨日当天的日累计雨量（记录类型=日累计）只作展示，不能再累加一遍；
- 同一站同一时段的「更正」不生成第二笔雨量，正式更正覆盖原时段采用值，
  非正式更正仅留痕，不参与试算，也不产生第二次相同触发；
- 警戒判定按站点下每个受影响地区的阈值分别核对。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

# 本次降雨过程的观察窗（覆盖一个跨午夜时段）。
WINDOW_START = "2026-12-03 20:00"
WINDOW_END = "2026-12-04 08:00"
# 本班最后一个发送时段（同一时段只允许一份实际公告）。
CURRENT_SLOT = "2026-12-04 08:00"

# 站点 → 警戒地区阈值（毫米）。按站点核对，地区各自一条线。
STATION_PROFILES: dict[str, dict[str, Any]] = {
    "RN-920": {
        "站点名称": "青岭站",
        "观察窗开始": WINDOW_START,
        "观察窗结束": WINDOW_END,
        "跨午夜": True,
        "地区阈值": {"石埠村": 60.0, "桥南村": 65.0},
    },
    "RN-921": {
        "站点名称": "沙湾站",
        "观察窗开始": WINDOW_START,
        "观察窗结束": WINDOW_END,
        "跨午夜": True,
        "地区阈值": {"沙湾": 55.0},
    },
}

# 记录类型取值。
KIND_HOURLY = "小时雨量"
KIND_DAILY = "日累计"
KIND_CORRECTION = "更正"
CORRECTION_FORMAL = "正式更正"
CORRECTION_INFORMAL = "非正式更正"


def mm(value: Any) -> float:
    """把 '62mm' / '62' / 62.0 统一解析成毫米数值，无法解析按 0 处理。"""
    if value is None:
        return 0.0
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().lower().replace("mm", "").strip()
    try:
        return float(text)
    except ValueError:
        return 0.0


def parse_time(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def in_window(slot_time: Any, start: str = WINDOW_START, end: str = WINDOW_END) -> bool:
    """小时时段是否落在观察窗内：开始时刻 ≤ 时段时刻 < 结束时刻。"""
    moment = parse_time(slot_time)
    if moment is None:
        return False
    return parse_time(start) <= moment < parse_time(end)


def is_cross_midnight(slot_time: Any, start: str = WINDOW_START, end: str = WINDOW_END) -> bool:
    """该小时时段本身是否跨越午夜（开始与结束不在同一自然日）。"""
    moment = parse_time(slot_time)
    if moment is None:
        return False
    return moment.date() != parse_time(end).date() and moment >= parse_time(start)


def station_profile(station_code: str) -> dict[str, Any] | None:
    return STATION_PROFILES.get(station_code)


def _effective_hourly_value(row: dict[str, Any], rows: list[dict[str, Any]]) -> float:
    """某条小时雨量记录的当前采用值：被正式更正覆盖时取更正值，否则取原值。"""
    formal = [
        item for item in rows
        if item.get("记录类型") == KIND_CORRECTION
        and item.get("更正性质") == CORRECTION_FORMAL
        and item.get("关联时段ID") == row.get("id")
    ]
    if formal:
        return mm(formal[-1].get("更正后雨量"))
    return mm(row.get("小时雨量"))


def build_window_evidence(station_code: str, rows: list[dict[str, Any]]) -> dict[str, Any]:
    """汇总一个站点在观察窗内的试算雨段、累计值、跨午夜计量与逐地区判定。

    返回的证据包可直接送给预警发布模块核对。
    """
    profile = STATION_PROFILES[station_code]
    start, end = profile["观察窗开始"], profile["观察窗结束"]
    station_rows = [row for row in rows if row.get("监测站点编号") == station_code]

    hourly_rows: list[dict[str, Any]] = []
    daily_rows: list[dict[str, Any]] = []
    correction_rows: list[dict[str, Any]] = []
    for row in station_rows:
        kind = row.get("记录类型", KIND_HOURLY)
        if kind == KIND_CORRECTION:
            correction_rows.append(row)
        elif kind == KIND_DAILY:
            daily_rows.append(row)
        else:
            hourly_rows.append(row)

    segments: list[dict[str, Any]] = []
    cumulative = 0.0
    for row in sorted(hourly_rows, key=lambda item: str(item.get("小时时段", ""))):
        slot_time = row.get("小时时段")
        inside = in_window(slot_time, start, end)
        adopted = _effective_hourly_value(row, station_rows)
        segment = {
            "记录ID": row.get("id"),
            "记录编号": row.get("记录编号"),
            "小时时段": slot_time,
            "原始雨量": mm(row.get("小时雨量")),
            "采用雨量": adopted,
            "窗内": inside,
            "跨午夜": is_cross_midnight(slot_time, start, end),
            "已被正式更正": any(
                item.get("关联时段ID") == row.get("id")
                and item.get("更正性质") == CORRECTION_FORMAL
                for item in correction_rows
            ),
        }
        segments.append(segment)
        if inside:
            cumulative += adopted

    # 日累计仅展示，绝不参与窗内累加。
    daily_excluded = [
        {
            "记录ID": row.get("id"),
            "记录编号": row.get("记录编号"),
            "记录日期": row.get("记录日期"),
            "日累计雨量": mm(row.get("日累计雨量")),
            "是否计入窗内累计": False,
        }
        for row in daily_rows
    ]

    area_results = []
    for area, threshold in profile["地区阈值"].items():
        area_results.append({
            "地区": area,
            "阈值": threshold,
            "触发值": cumulative,
            "是否触发": cumulative >= threshold,
        })

    return {
        "监测站点编号": station_code,
        "监测站点": profile["站点名称"],
        "观察窗开始": start,
        "观察窗结束": end,
        "跨午夜窗口": bool(profile["跨午夜"]),
        "窗内累计雨量": cumulative,
        "计量单位": "mm",
        "试算雨段": segments,
        "日累计记录（不计入累计）": daily_excluded,
        "更正记录": [
            {
                "记录ID": row.get("id"),
                "记录编号": row.get("记录编号"),
                "关联时段ID": row.get("关联时段ID"),
                "更正性质": row.get("更正性质"),
                "更正前雨量": mm(row.get("更正前雨量")),
                "更正后雨量": mm(row.get("更正后雨量")),
                "更正时间": row.get("更正时间"),
                "是否参与累计": row.get("更正性质") == CORRECTION_FORMAL,
                "备注说明": row.get("备注说明", ""),
            }
            for row in sorted(correction_rows, key=lambda item: str(item.get("更正时间", "")))
        ],
        "地区判定": area_results,
        "触发地区": [item["地区"] for item in area_results if item["是否触发"]],
        "未触发地区": [item["地区"] for item in area_results if not item["是否触发"]],
    }
