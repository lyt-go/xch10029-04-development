# 地质灾害隐患点管理系统

地质工程师、监测员和应急指挥员共同管理地质灾害隐患点巡查监测，记录变形数据和触发因素，核验预警等级后启动应急响应方案。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 隐患点登记 | `hazard_point` | 隐患点 | 隐患点编号、灾害类型、地理位置 |
| 监测设备 | `monitor_device` | 仪器档案 | 设备编号、设备类型、安装位置 |
| 位移监测 | `displacement_data` | 位移数据 | 关联设备、水平位移、垂直位移 |
| 降雨记录 | `rainfall_record` | 降雨数据 | 监测站点、小时雨量、日累计雨量 |
| 巡查路线 | `patrol_route` | 巡查方案 | 路线名称、途经隐患点、巡查周期 |
| 现场检查 | `site_inspect` | 检查记录 | 检查隐患点、检查项目、检查结果 |
| 应急方案 | `emergency_plan` | 应急预案 | 方案名称、适用灾种、响应级别 |
| 疏散演练 | `evacuation_drill` | 演练记录 | 演练方案、演练区域、参与人数 |
| 预警发布 | `early_warning` | 预警信息 | 预警编号、隐患点、预警等级 |
| 避让搬迁 | `relocate_record` | 搬迁档案 | 隐患点、受威胁户数、受威胁人数 |
| 地质调查 | `geology_survey` | 调查报告 | 调查区域、地层岩性、构造特征 |
| 专家评审 | `expert_review` | 评审意见 | 评审项目、评审专家、评审意见 |
| 工程治理 | `engineering_treat` | 治理工程 | 关联隐患点、工程类型、承建单位 |
| 资金拨付 | `fund_allocate` | 资金台账 | 项目名称、资金来源、申请金额 |
| 无人机巡查 | `drone_survey` | 航拍任务 | 任务区域、飞行路线、拍摄分辨率 |
| 卫星InSAR | `satellite_insar` | 形变分析 | 分析区域、数据源、形变速率 |
| 科普宣传 | `public_education` | 宣传活动 | 活动主题、宣传形式、受众群体 |
| 值班安排 | `duty_schedule` | 值班记录 | 值班人员、值班时段、值班区域 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

## 雨量警戒办理流程（降雨记录 → 预警发布）

独立页面「雨量警戒办理」（路由 `/rain-alert`），后端路由前缀 `/api/rain-alert`，
领域逻辑在 `app/services/rain_alert_domain.py`、`rainfall_record.py`、`early_warning.py`。

业务规则：

- 累计雨量只取同一站点落在本次观察窗内的**小时雨量**；跨日当天的日累计只展示，
  不再加进窗内累计，跨午夜时段在时段详情中单独标注。
- 同一站同一时段的更正不是第二笔雨量：非正式更正仅留痕不参与试算；
  正式更正覆盖该时段采用值，同类更正同站同时段只允许一笔，不能产生第二次相同触发。
- 按站点下每个受影响地区的阈值分别核对（如 RN-920：石埠村 60mm、桥南村 65mm），
  证据（试算雨段、触发值、采用/更正记录）整体移送预警发布并落快照。
- 预警按「站点+观察窗」幂等受理，重复核对沿用原预警编号与受理号，不新增警次。
- 确认发布前重新核对证据：低于阈值的地区不得继续发送；同一发送时段只允许一份实际公告；
  已受理未发布警次可凭原受理号缩减为只发保留地区。
- 已发布警次可按原编号回查当时试算雨段、触发值与采用记录，并办理迟报核订；
  本班汇总区分「实际公告」与「留班续办材料（含原编号与完整证据）」。

主要接口：

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/rain-alert/stations` | 警戒站点清单与当前试算结论 |
| GET | `/api/rain-alert/stations/{station}` | 站点时段详情、跨日计量与更正记录 |
| POST | `/api/rain-alert/corrections` | 登记正式/非正式更正 |
| POST | `/api/rain-alert/check` | 按站核对阈值并移送警戒证据 |
| GET | `/api/rain-alert/warnings` | 本班实际公告与留班续办汇总 |
| GET | `/api/rain-alert/warnings/{code}` | 按原编号回查警次证据 |
| POST | `/api/rain-alert/warnings/{code}/publish` | 确认发布（含时段唯一/阈值校验） |
| POST | `/api/rain-alert/warnings/{code}/shrink` | 凭原受理号缩减发布地区 |
| POST | `/api/rain-alert/warnings/{code}/late-verify` | 迟报核订 |

端到端核验脚本：`scripts/e2e_rain_alert.py`（需先启动后端，标准库 urllib 驱动）、
`scripts/edge_cases.py`（服务层边界用例，独立临时库）。
