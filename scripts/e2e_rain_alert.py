"""雨量警戒办理流程端到端核验（标准库 urllib 驱动真实 uvicorn 服务）。

覆盖业务规则：
1. 累计只取同站落在观察窗内的小时雨量；跨日当天的日累计不再加一遍；
2. 同一站同一时段两笔更正：非正式更正不参与试算，正式更正 70→62 覆盖采用值；
3. 更正不是第二笔雨量，不产生第二次相同触发（幂等受理沿用原编号/受理号）；
4. 62mm：石埠 60 仍触发、桥南 65 不再触发；
5. 先送沙湾公告（EW-903 占用本班最后发送时段），再恢复 EW-902 缩到石埠；
6. 同一发送时段只允许一份实际公告；桥南低于阈值不能继续发；
7. 缩区凭原受理号、保留原编号；EW-902 留作下班可办材料；
8. 已发警次可按原编号回查试算雨段、触发值、采用记录；迟报核订；
9. 本班汇总：实际发了哪条、另一条留班情况。
"""
from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:8000"
PASS, FAIL = 0, 0


def check(name: str, condition: bool, detail: str = "") -> None:
    global PASS, FAIL
    if condition:
        PASS += 1
        print(f"  ✅ {name}")
    else:
        FAIL += 1
        print(f"  ❌ {name} {detail}")


def request(method: str, path: str, body: dict | None = None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        BASE + path, data=data, method=method,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, json.loads(resp.read().decode())
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode()
        try:
            return exc.code, json.loads(raw)
        except json.JSONDecodeError:
            return exc.code, {"detail": raw}


def get(path: str):
    status, payload = request("GET", path)
    assert status == 200, f"{path} -> {status}: {payload}"
    return payload


def post(path: str, body: dict | None = None, expected: int = 200):
    status, payload = request("POST", path, body or {})
    if status != expected:
        raise AssertionError(f"{path} -> {status}: {payload}")
    return payload


print("== 0. 初始状态 ==")
stations = get("/api/rain-alert/stations")
rn920 = next(s for s in stations["站点"] if s["监测站点编号"] == "RN-920")
rn921 = next(s for s in stations["站点"] if s["监测站点编号"] == "RN-921")
check("RN-920 初始窗内累计 70mm（日累计78mm未加入）", rn920["窗内累计雨量"] == 70.0, str(rn920))
check("RN-920 初始石埠、桥南均触发", rn920["触发地区"] == ["石埠村", "桥南村"])
check("RN-921 窗内累计 58mm 触发沙湾", rn921["窗内累计雨量"] == 58.0 and rn921["触发地区"] == ["沙湾"])

print("== 1. 打开 RN-920 时段详情，核对跨日计量 ==")
detail = get("/api/rain-alert/stations/RN-920")
check("跨午夜窗口标记为真", detail["跨午夜窗口"] is True)
cross = [s for s in detail["试算雨段"] if s["跨午夜"]]
check("RS-219 23:00 时段标记跨午夜", len(cross) == 1 and cross[0]["记录编号"] == "RS-219")
check("日累计记录明确不计入累计", all(d["是否计入窗内累计"] is False for d in detail["日累计记录（不计入累计）"]))
check("非正式更正 RS-220 不参与累计", all(c["是否参与累计"] is False for c in detail["更正记录"]))

print("== 2. 同站同时段第二笔非正式更正应被拒绝（同类更正唯一）==")
status, payload = request("POST", "/api/rain-alert/corrections", {
    "监测站点编号": "RN-920", "关联时段ID": 5, "更正性质": "非正式更正",
    "更正后雨量": "66mm", "办理人": "周监测",
})
check("重复非正式更正被 400 拒绝", status == 400, str(payload))

print("== 3. 在 EW-902 已受理未发时办理正式更正 70mm -> 62mm ==")
res = post("/api/rain-alert/corrections", {
    "监测站点编号": "RN-920", "关联时段ID": 5, "更正性质": "正式更正",
    "更正后雨量": "62mm", "更正时间": "2026-12-04 07:30",
    "办理人": "周监测", "备注说明": "正式更正：跨午夜70mm改为62mm",
})
new_id = res["更正记录"]["id"]
check("正式更正确认 70→62", res["更正记录"]["更正前雨量"] == "70mm" and res["更正记录"]["更正后雨量"] == "62mm")
check("正式更正联动刷新了 EW-902 且沿用原编号",
      [w["预警编号"] for w in res["刷新的预警"]] == ["EW-902"], str(res["刷新的预警"]))
check("刷新后窗内累计=62mm（更正不是第二笔雨量）", res["证据"]["窗内累计雨量"] == 62.0)
qiaonan = next(a for a in res["证据"]["地区判定"] if a["地区"] == "桥南村")
shibu = next(a for a in res["证据"]["地区判定"] if a["地区"] == "石埠村")
check("62mm < 桥南65mm，桥南不再触发", qiaonan["是否触发"] is False)
check("62mm >= 石埠60mm，石埠仍然触发", shibu["是否触发"] is True)

print("== 4. 重复正式更正被拒绝（同时段不能产生第二次相同触发）==")
status, payload = request("POST", "/api/rain-alert/corrections", {
    "监测站点编号": "RN-920", "关联时段ID": 5, "更正性质": "正式更正",
    "更正后雨量": "61mm", "办理人": "周监测",
})
check("重复正式更正被 400 拒绝", status == 400, str(payload))

print("== 5. 再次警戒核对：幂等受理，沿用 EW-902 原编号与受理号，不产生新警次 ==")
res = post("/api/rain-alert/check", {"监测站点编号": "RN-920", "办理人": "周监测"})
check("重复核对仍返回 EW-902", res["预警"]["预警编号"] == "EW-902")
check("沿用原受理号 SL-RN920-1204", res["预警"]["受理号"] == "SL-RN920-1204")
check("当前触发地区仅剩石埠村", res["预警"]["当前触发地区"] == ["石埠村"])

warnings_before = get("/api/rain-alert/warnings")
codes = [w["预警编号"] for w in warnings_before["留班续办材料"]]
check("未新增警次（仍只有 EW-902 / EW-903）", sorted(codes) == ["EW-902", "EW-903"], str(codes))

print("== 6. 先送沙湾公告申请：EW-903 独立送审并发布（占用本班最后发送时段）==")
res = post("/api/rain-alert/warnings/EW-903/publish", {"办理人": "值班指挥员"})
check("EW-903 发布成功，实际地区=沙湾", res["entry"]["实际发布地区"] == ["沙湾"], res["message"])
check("EW-903 记录真实发送站点/雨段", res["entry"]["雨量证据"]["监测站点编号"] == "RN-921")

print("== 7. EW-902 直接发布应被拒：桥南已低于阈值 ==")
pre902 = get("/api/rain-alert/warnings/EW-902")
check("缩区前 EW-902 发布地区仍含石埠、桥南",
      pre902["当前发布地区"] == ["石埠村", "桥南村"], str(pre902["当前发布地区"]))
status, payload = request("POST", "/api/rain-alert/warnings/EW-902/publish", {"办理人": "值班指挥员"})
check("含桥南的发布被 400 拒绝并提示先缩区",
      status == 400 and "桥南" in payload.get("detail", "") and "缩减" in payload.get("detail", ""),
      str(payload))

print("== 8. 恢复 EW-902 原受理，凭原受理号缩到只发石埠村 ==")
res = post("/api/rain-alert/warnings/EW-902/shrink", {
    "剔除地区": ["桥南村"], "办理人": "值班指挥员",
})
check("缩区后编号仍为 EW-902", res["entry"]["预警编号"] == "EW-902")
check("缩区后受理号仍为 SL-RN920-1204", res["entry"]["受理号"] == "SL-RN920-1204")
check("当前发布地区仅剩石埠村", res["entry"]["当前发布地区"] == ["石埠村"])
check("桥南进入已剔除地区", res["entry"]["已剔除地区"] == ["桥南村"])
check("状态仍为已受理（通报仍未发）", res["entry"]["status"] == "已受理")

print("== 9. 同一发送时段只允许一份实际公告：EW-902 此时发布被拒 ==")
status, payload = request("POST", "/api/rain-alert/warnings/EW-902/publish", {"办理人": "值班指挥员"})
check("同时段第二份公告被 400 拒绝", status == 400 and "只允许一份实际公告" in payload.get("detail", ""), str(payload))
check("拒绝信息中发送时段正确（无 None 字样）", "None" not in payload.get("detail", ""), str(payload))

print("== 10. EW-902 迟报核订 ==")
res = post("/api/rain-alert/warnings/EW-902/late-verify", {
    "迟报说明": "跨午夜RS-219雨段已按62mm正式更正复核，迟报核订无误", "办理人": "值班指挥员",
})
check("迟报状态变为已核订", res["entry"]["迟报核订"] == "已核订")

print("== 11. 预警落库后按原编号回查 EW-902：试算雨段、触发值、采用记录 ==")
bundle = get("/api/rain-alert/warnings/EW-902")
seg219 = next(s for s in bundle["雨量证据"]["试算雨段"] if s["记录编号"] == "RS-219")
check("回查 RS-219 采用雨量=62", seg219["采用雨量"] == 62.0, str(seg219))
check("回查 RS-219 已被正式更正", seg219["已被正式更正"] is True)
check("回查触发值=62，石埠触发/桥南未触发",
      {a["地区"]: a["是否触发"] for a in bundle["雨量证据"]["地区判定"]} ==
      {"石埠村": True, "桥南村": False})
check("回查迟报已核订", bundle["迟报核订"] == "已核订")

bundle903 = get("/api/rain-alert/warnings/EW-903")
check("EW-903 回查为已发布实际公告", bundle903["状态"] == "已发布" and bundle903["实际公告"] is True)

print("== 12. 本班汇总：实际发了哪条、另一条留班材料与原编号 ==")
summary = get("/api/rain-alert/warnings")
check("本班实际公告恰好 1 条", summary["实际公告数量"] == 1)
check("实际发出的是 EW-903 沙湾",
      summary["本班实际公告"][0]["预警编号"] == "EW-903"
      and summary["本班实际公告"][0]["实际发布地区"] == ["沙湾"])
carry = summary["留班续办材料"]
check("留班续办 1 条且为 EW-902", len(carry) == 1 and carry[0]["预警编号"] == "EW-902")
check("留班材料保留原受理号与石埠发布地区",
      carry[0]["受理号"] == "SL-RN920-1204" and carry[0]["当前发布地区"] == ["石埠村"])
check("留班材料带完整雨量证据可下班续办", carry[0]["雨量证据"]["窗内累计雨量"] == 62.0)

print("== 13. 通用降雨列表仍可分页读取（更正记录作为独立条目但不计入雨量） ==")
page = get("/api/rainfall_record?size=200")
rain_ids = {r["id"] for r in page["items"]}
check("正式更正已落库为独立记录", new_id in rain_ids)

print("== 14. 通用动作入口也不能绕过发送时段/阈值约束（EW-902 id=5 确认发布被拦截） ==")
status, payload = request("POST", "/api/early_warning/5/actions", {"action": "确认发布"})
check("通用确认发布返回 ok=false 且说明时段唯一约束",
      status == 200 and payload.get("ok") is False and "只允许一份实际公告" in payload.get("message", ""),
      str(payload))

print(f"\n结果：通过 {PASS} 项，失败 {FAIL} 项")
sys.exit(1 if FAIL else 0)
