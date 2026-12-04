"""雨量警戒边界与异常路径核验（服务层直连，独立数据库）。"""
from __future__ import annotations

import os
import sys
import tempfile

_tmp = tempfile.mkdtemp(prefix="rain-alert-edge-")
os.environ["WORKBENCH_DB"] = os.path.join(_tmp, "edge.sqlite3")
sys.path.insert(0, "/workspace/backend")

from app.services.rainfall_record import RainfallRecordService  # noqa: E402
from app.services.early_warning import EarlyWarningService  # noqa: E402

PASS, FAIL = 0, 0


def check(name, condition, detail=""):
    global PASS, FAIL
    if condition:
        PASS += 1
        print(f"  ✅ {name}")
    else:
        FAIL += 1
        print(f"  ❌ {name} {detail}")


rain = RainfallRecordService()
warn = EarlyWarningService()

print("== 异常路径 ==")
_, msg = rain.register_correction({"监测站点编号": "NOPE", "关联时段ID": 5, "更正性质": "正式更正", "更正后雨量": "60mm"})
check("未知站点更正被拒", "未纳入" in msg, msg)

_, msg = rain.register_correction({"监测站点编号": "RN-920", "关联时段ID": 999, "更正性质": "正式更正", "更正后雨量": "60mm"})
check("不存在时段更正被拒", "找不到" in msg, msg)

_, msg = rain.register_correction({"监测站点编号": "RN-920", "关联时段ID": 9, "更正性质": "正式更正", "更正后雨量": "60mm"})
check("对日累计记录更正被拒", "小时雨量时段" in msg, msg)

_, msg = rain.register_correction({"监测站点编号": "RN-920", "关联时段ID": 5, "更正性质": "随便更正", "更正后雨量": "60mm"})
check("非法更正性质被拒", "更正性质必须" in msg, msg)

_, msg = rain.register_correction({"监测站点编号": "RN-921", "关联时段ID": 5, "更正性质": "正式更正", "更正后雨量": "60mm"})
check("跨站时段更正被拒", "找不到" in msg, msg)

print("== 缩区/发布异常 ==")
_, msg = warn.shrink_scope("EW-902", {"剔除地区": ["火星村"]})
check("缩减不存在地区被拒", "不在当前发布地区内" in msg, msg)

_, msg = warn.shrink_scope("EW-404", {"剔除地区": ["桥南村"]})
check("不存在警次缩区被拒", "不存在" in msg, msg)

_, msg = warn.confirm_publish("EW-404", {})
check("不存在警次发布被拒", "不存在" in msg, msg)

print("== 正式更正后先缩区再发布，验证阈值优先于时段冲突 ==")
ok, _ = rain.register_correction({
    "监测站点编号": "RN-920", "关联时段ID": 5, "更正性质": "正式更正",
    "更正后雨量": "62mm", "更正时间": "2026-12-04 07:30", "办理人": "周监测",
})
check("正式更正成功", ok is not None)

_, msg = warn.confirm_publish("EW-902", {})
check("未缩区前发布先报桥南阈值问题（而非时段冲突）", "桥南" in msg and "缩减" in msg, msg)

ok, msg = warn.shrink_scope("EW-902", {"剔除地区": ["桥南村"]})
check("缩区成功", ok is not None, msg)

# 先发布沙湾占用时段
ok, msg = warn.confirm_publish("EW-903", {})
check("EW-903 沙湾先发布", ok is not None, msg)

_, msg = warn.confirm_publish("EW-902", {})
check("同时段 EW-902 再发被时段唯一约束拦截", "只允许一份实际公告" in msg, msg)

_, msg = warn.confirm_publish("EW-903", {})
check("已发布警次重复发布被拒", "不能重复发布" in msg, msg)

print("== 全部剔除（空公告）被拒 ==")
# EW-902 已剔除桥南，仅剩石埠；再造一次剔除石埠应被空公告规则拦截
_, msg = warn.shrink_scope("EW-902", {"剔除地区": ["石埠村"]})
check("剔除全部地区被拒（不能空公告）", "发布地区为空" in msg, msg)

print("== 迟报核订与回查 ==")
ok, msg = warn.verify_late("EW-902", {"迟报说明": "核订无误"})
check("迟报核订成功", ok is not None and ok["迟报核订"] == "已核订", msg)
bundle = warn.evidence_bundle("EW-902")
check("回查包含试算雨段与更正留痕",
      bundle and len(bundle["雨量证据"]["试算雨段"]) == 3
      and any(c["更正性质"] == "正式更正" for c in bundle["雨量证据"]["更正记录"]))
check("回查证据窗内累计=62", bundle["雨量证据"]["窗内累计雨量"] == 62.0)

print(f"\n结果：通过 {PASS} 项，失败 {FAIL} 项")
sys.exit(1 if FAIL else 0)
