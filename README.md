# 野生动物追踪与研究系统

生态学家、野外考察队员和数据分析师共同追踪野生动物活动轨迹，记录行为观测数据，分析种群迁徙规律后按研究周期汇总报告。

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
| 物种登记 | `species_register` | 物种档案 | 物种名称、保护等级、分布区域 |
| 追踪设备 | `tracking_device` | 设备档案 | 设备编号、设备类型、佩戴对象 |
| 位置记录 | `location_record` | 位置数据 | 设备编号、经纬度、海拔高度 |
| 行为观测 | `behavior_observe` | 观测记录 | 观测对象、行为类型、起止时间 |
| 栖息地调查 | `habitat_survey` | 调查数据 | 调查区域、植被类型、水源距离 |
| 种群普查 | `population_census` | 普查记录 | 普查区域、目标物种、调查方法 |
| 迁徙路线 | `migration_track` | 迁徙路径 | 追踪个体、起点区域、途经区域 |
| 救护记录 | `rescue_record` | 救护档案 | 救护对象、发现地点、伤病情況 |
| 遗传样本 | `genetic_sample` | 样本档案 | 样本编号、来源个体、样本类型 |
| 巡护记录 | `patrol_record` | 巡护日志 | 巡护路线、巡护人员、发现情况 |
| 影像档案 | `photo_archive` | 影像记录 | 拍摄对象、拍摄地点、影像类型 |
| 研究成果 | `research_output` | 研究产出 | 成果标题、研究主题、作者团队 |
| 威胁评估 | `threat_assessment` | 评估报告 | 评估对象、威胁类别、威胁程度 |
| 装备管理 | `equipment_mgmt` | 装备档案 | 装备名称、装备类型、购入日期 |
| 公众宣教 | `public_education` | 宣教资料 | 资料名称、宣教主题、目标受众 |
| 合作项目 | `cooperation_project` | 项目档案 | 项目名称、合作机构、项目周期 |
| 数据分析 | `data_analysis` | 分析记录 | 分析主题、数据来源、分析方法 |
| 年度总结 | `annual_summary` | 总结报告 | 报告年份、覆盖物种、主要发现 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

## 补点整组复核与路线绘制

位置记录支持对设备补传的多条定位一次复核，并按实际通过的点继续绘制迁徙路线。
入口有两处：位置记录页的“补点整组复核”面板，以及迁徙路线列表每行的“路线详情”链接。

- 领域逻辑：`backend/app/services/route_drawing.py`
- 接口：`backend/app/routers/route_drawing.py`（前缀 `/api`）
- 页面：`frontend/src/views/RouteDetailView.vue`、`frontend/src/components/LocationReviewPanel.vue`

关键规则：

- 选中任意四个点都会按“设备 + 补传组”整组展开复核，不只复核被选中的点。
- T5 的两份同刻坐标冲突（早前已核坐标与设备补传的更正坐标），**未核准前不进入候选路线**。
- 原 T5 已从本次绘制撤下，只能在历史已验证路线里按原凭据回看。
- 河口支段必须经过 T5 才能连到北坡；T5 未核准前该段不能绘制，也不能派工。
- 同一次绘制里，任何一个原始定位只能用一次（按定位记录 ID 判重）。
- 路线一旦开始绘制就归绘制人持有，另一人不能重复开单。

负责人有两处选择：

1. **先出北坡草图**：提交 T2/T3/T4 并签发凭据，下一班即可领取北坡复测；河口仍阻塞。
2. **本轮暂缓**：北坡与河口两段都保留在原单、未下发；T5 核准后才能继续本轮绘制和派工。

每次确认绘制都会签发一条“补点使用凭据”（`RC-2026-xxxx`），记录本次用了哪些点位；
迁徙路线详情页可回查本次凭据、已参与点位，以及早前已验证路线按原凭据的只读回看。

工作流数据（绘制单、凭据、点位使用、派工、未下发段落）与业务模块存在同一个 SQLite 库，
但用模块名白名单排除在工作台列表和运营概览之外，避免污染原有统计。
关键不变量可用 `cd backend && .venv/bin/python tests/test_route_drawing.py` 检查。
