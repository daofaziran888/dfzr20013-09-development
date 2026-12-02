# 婚庆策划执行平台

策划师、新人、供应商三方协作完成婚礼方案的提案设计、预算审核、流程编排和现场执行调度，确保每个环节按时落地。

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

## 家庭候补落桌（宾客名册 × 餐饮桌次）

在通用工作台之外，`guest_list`（宾客名册）与 `catering`（餐饮桌次）两页顶部挂载了
「同行家庭答复 · 候补转正接待台」（`frontend/src/components/SeatingDesk.vue`），
后端领域逻辑在 `backend/app/services/seating.py`，专用路由在 `backend/app/routers/seating.py`，
场景种子在 `backend/app/flow_seed.py`，整聚合保存在 SQLite 的 `seat_flow` 模块键中。

### 验收主线（王家 8/9 桌碰撞场景，已内置为种子数据）

- 王家 `F-WANG` 共 3 人：联系人王建国（`G-WANG-1`）、王雅琴（`G-WANG-2`）先回复出席，
  第三人王小满（`G-WANG-3`）迟到补报，初始状态为「答复中 2/3」。
- 补报到达时：**8 桌有两席退回**（7、8 号，李家确认实际 2 餐后退回），
  **9 桌还有一席空着**（10 号）；当班正式接待林岚（`STF-LIN`）正在给赵家（3 桌）发确认；
  临时占位接待周敏（`STF-ZHOU`）只被授权代班赵家（`delegated_family_ids=["F-ZHAO"]`）。
- 第三人补报使答复补齐（3/3），家庭流转为「等席」；执行「候补转正」后按桌号/席位升序取用
  可落席位，生成拆桌方案：**8 桌 2 席（王建国、王雅琴，席位 07/08）+ 9 桌 1 席（王小满，席位 10）**。
- 拆桌安排只有**家庭联系人**（须是本户联系人，如王建国）或**正式接待**（林岚）可接受；
  临时占位接待周敏代表王家确认会被拒绝（`code=ARRANGEMENT_FORBIDDEN`，且不落任何变更）；
  其他户联系人（如赵一鸣）同样被拦。
- 接受后生成**家庭落桌回执** `RCPT-WANG-20261202`，把实际桌号与席位关联并**锁定餐数 3**；
  宾客个体状态变为「已落桌」并回写座位，席位台账变为 `allocated`。
- 接待发送**落桌通知**，通知内容与结构化 `tables=[8,9]` 一致；重复发送走同一回执的幂等通道，
  返回 `resent=true` 与同一通知号，不新建通知、不重复占座；家庭详情/办理流水可找回上次办理结果。
- **同一宾客重复回复**按 `(家庭, 宾客)` 去重，返回 `duplicate=true`、`seat_allocations_added=0`。
- **后厨按锁定回执确认餐数**：王家 3 份，分桌 `{8: 2, 9: 1}`；未确认成员只停留在
  `候补中/proposed`，不进回执、不计餐数。一致性接口校验
  「家庭确认人数 = 宾客已落桌数 = 回执餐数 = 席位分配数」。
- 交班待办 `GET /api/seating/handover` 列出所有未走到「已通知」的家庭及其上次办理结果与下一步；
  王家办完后待办清空，下一班可从宾客名册继续。

### 主要接口（前缀 `/api/seating`）

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/state` | 接待台一次性数据（家庭/桌台账/回执/通知/流水/交班/后厨/一致性） |
| GET | `/families`、`/families/{id}` | 家庭视图（含成员状态、方案、回执、通知、上次结果） |
| POST | `/families/{id}/replies` | 宾客答复/迟到补报（重复回复幂等去重），body 含 `guest_id`、`attending`、`actor_id/operator/role` |
| POST | `/families/{id}/waitlist/convert` | 候补转正，生成落桌/拆桌方案；`accept_split=true` 可在授权下一次锁定 |
| POST | `/families/{id}/arrangement/accept` | 接受拆桌安排（联系人或正式接待授权校验，临时占位按授权范围拦截） |
| POST | `/families/{id}/notice/send` | 发送/重发落桌通知（幂等，重发返回上次结果） |
| GET | `/tables` | 10 桌席位台账（allocated/proposed/returned/free） |
| GET | `/receipts`、`/receipts/{no}` | 家庭落桌回执（实际桌号、席位、锁定餐数） |
| GET | `/notices/{no}` | 落桌通知（含实际桌号与文案） |
| GET | `/handover` | 接待交班未办完申请 |
| GET | `/kitchen?family_id=` | 后厨餐数汇总（按回执/按桌，仅统计锁定回执） |
| POST | `/kitchen/confirm` | 后厨确认餐数（body `family_id` 或 `receipt_no`，缺省确认全部待确认回执） |
| GET | `/consistency` | 人数/状态/席位/餐数一致性核对 |
| POST | `/reset` | 重置王家演练场景到种子状态（验收可重复执行） |

业务拒绝沿用平台约定：HTTP 200 + `{ok:false, code, message}`；参数/资源缺失返回 404/422。
专用路由在 `app/routers/__init__.py` 中先于通用资源路由注册。

### 验收脚本

```bash
# 1) 进程内 58 项核对（直接跑领域服务，临时数据库）
cd backend && .venv/bin/python tests/check_wang_flow.py

# 2) 起真实 HTTP 服务（临时库 + 8011 端口）跑 28 项端到端验收
bash backend/tests/run_acceptance.sh

# 3) 服务已在 8000 运行时，直接打 HTTP 验收（脚本会先 reset 场景）
cd backend && .venv/bin/python tests/acceptance_wang.py
# 或经前端代理：BASE_URL=http://127.0.0.1:5173 .venv/bin/python tests/acceptance_wang.py
```

前端类型检查与构建：`cd frontend && npm run typecheck && npm run build`。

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
| 婚礼方案 | `proposal` | 方案书 | 婚礼主题、场地类型、宾客规模 |
| 场地面审 | `venue` | 场地记录 | 场地名称、可用档期、容纳人数 |
| 供应商报价 | `vendor_quote` | 报价单 | 供应商名称、服务品类、单价明细 |
| 流程彩排 | `runway` | 彩排记录 | 彩排日期、参与人员、环节时长 |
| 费用管控 | `cost_control` | 支出记录 | 费用项目、预算额度、实际支出 |
| 宾客名册 | `guest_list` | 宾客信息 | 宾客姓名、关系分类、席位安排 |
| 仪式流程 | `ceremony_flow` | 流程环节 | 环节名称、预定时间、负责人选 |
| 餐饮桌次 | `catering` | 宴席方案 | 菜单套餐、桌数安排、忌口清单 |
| 布置工程 | `decoration` | 布置方案 | 设计效果、材料清单、搭建日期 |
| 礼服试穿 | `dress_fitting` | 试穿记录 | 礼服款式、尺码修改、试穿日期 |
| 妆发造型 | `makeup` | 造型方案 | 化妆师、发型设计、试妆日期 |
| 摄影录像 | `photo_video` | 拍摄计划 | 摄影师、拍摄清单、取景地点 |
| 演出节目 | `entertainment` | 节目单 | 节目类型、表演时长、演员名单 |
| 婚车调度 | `transport` | 车辆安排 | 车辆型号、司机安排、接送路线 |
| 应急预案 | `emergency` | 应急方案 | 风险场景、备选方案、联系人 |
| 排期统筹 | `rehearsal_schedule` | 时间节点 | 任务名称、开始时间、截止时间 |
| 合同管理 | `contract` | 服务合同 | 签约方、服务内容、合同金额 |
| 善后收尾 | `post_wedding` | 收尾记录 | 归还事项、结算金额、完成日期 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。
