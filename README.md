# 网络舆情智能预警平台

采集多源舆情数据，用本地文本分类模型判断情感倾向与预警等级，低置信度转人工研判。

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
| 信息源管理 | `source` | 信息源 | 源名称、源类型、URL |
| 采集任务 | `crawl` | 采集任务 | 任务名称、信息源、关键词 |
| 舆情收录 | `inbox` | 舆情条目 | 标题、来源、URL |
| 情感模型 | `model` | 模型版本 | 模型名称、算法类型、训练样本数 |
| 情感分析 | `predict` | 分析结果 | 舆情编号、预测情感、置信度 |
| 预警规则 | `rule` | 预警规则 | 规则名称、触发条件、预警等级 |
| 预警事件 | `alert` | 预警事件 | 事件编号、舆情编号、预警等级 |
| 专题追踪 | `topic` | 专题 | 专题名称、关键词组合、创建日期 |
| 人工研判 | `review` | 研判记录 | 舆情编号、研判人、研判意见 |
| 复核任务 | `task` | 复核单 | 任务编号、舆情编号、复核原因 |
| 标签字典 | `label` | 标签 | 标签名称、标签类别、判定说明 |
| 关键词库 | `keyword` | 关键词 | 关键词、词性、权重 |
| 舆情报告 | `report` | 舆情报告 | 报告名称、报告周期、统计范围 |
| 趋势分析 | `trend` | 趋势数据 | 分析日期、话题名称、热度值 |
| 标注反馈 | `feedback` | 标注记录 | 舆情编号、原始预测、人工标注 |
| 模型重训 | `retrain` | 训练记录 | 训练编号、训练样本、训练日期 |
| 敏感词管理 | `sensitive` | 敏感词 | 敏感词、级别、启用日期 |
| 竞品分析 | `compete` | 竞品档案 | 竞品名称、监测关键词、最新动态 |
| 信源核验 | `verify` | 核验记录 | 信息源编号、核验日期、核验方式 |
| 监控面板 | `dashboard` | 统计指标 | 统计日期、指标名称、指标值 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

## 登记恢复与断网去重

登记表单（所有模块共用）为“一次打开的表单”生成稳定的受理令牌（前端 `draft-<uuid>`，
保存在 `localStorage`，刷新或在模块间切换后可从页面顶部横幅继续）。断网、请求被拦截或
“服务端已写入但回执丢失”时，表单与令牌都保留；重试必须沿用同一令牌。

- `POST /api/{module}` 支持通过 `Idempotency-Key` 请求头或请求体 `idempotency_key`
  （兼容 `idempotencyKey`、`client_token`、`draft_id`、`request_id` 等别名，也可放在
  `values` 内）携带令牌。服务端在同一事务内写入清单行与 `submissions` 台账：
  - 令牌首次出现：正常建单，返回 `entry`、`receipt.编号`（就是清单行 `id`）与第一条轨迹；
  - 同一令牌的并发/重试：只回放第一次受理的同一条记录（同一 `id`），响应带
    `replayed: true` 和完整 `attempts` 轨迹（`accepted` 仅一条，其余为 `replayed`）。
  - 不传令牌时保持原有“每次提交新建”的行为。
- `GET /api/{module}/recovery/{key}`（另有 `/recover/{key}`、`/receipt/{key}`、
  `/resume/{key}`、`GET /api/{module}/recovery?key=`、`POST /api/{module}/recovery`
  以及 `/api/recovery/{module}/{key}` 等别名）按令牌核对，返回三态语义快照：
  `未受理`（令牌无台账，断在写入前）/ `已受理`（令牌指向唯一清单行）。
  恢复只认令牌，**不按源名称认领回执**；清单中恰好同名的其他记录放在
  `same_name_others` 中提示为“另一笔”（例如另一经办人同名字段得到的新编号）。
- `GET /api/{module}/submissions` 列出全部令牌与请求轨迹，可核实首次受理结果。
- 前端登记弹窗在提交失败后自动核对令牌，展示“未受理 / 已受理 / 核对失败”恢复卡；
  重试按钮始终可再次点击（仅在请求进行中短暂禁用），成功或回放后展示回执，
  回执编号与清单新增的“编号”列、`row-{id}` 行完全一致，并可一键定位高亮。

### 信息源 N7 / 北门联络与签收

信息源模块在既有字段与查询行为之上，把本次受理号（清单 `id`，如种子后第一笔为 6；
名称中的 `N7` 只是站务编号别名）的生命周期与核验状态、北门通话签收关联：

- 行动作 `移交待核验`（`POST /api/source/{id}/actions`）把同一笔登记置为主状态
  `待确认`、核验子状态 `核验状态=待核验`；清单新增“核验/签收”列与欠签收徽标。
- `POST /api/source/{id}/calls`（别名 `/contacts`）登记北门联络电话，挂在受理 `id` 上；
  支持 `call_key`/幂等头去重，且同一受理笔下已有同对象待签收通话时重复登记会回放原记录，
  不会因为库里已有编号而再打一次电话。
- `POST /api/calls/{call_id}/signoff`（或 `POST /api/source/{id}/signoff`）补签收；
  全部通话签收后信息源 `核验状态=已签收`、主状态 `已确认`。
- `GET /api/source/{id}/calls`、`GET /api/source/reconcile/{key}`、
  `GET /api/source/{id}/reconcile` 可核对“北门实际接到的那通电话归哪笔、是否还欠一次签收”。
- 前端信息源行的“北门核验”打开核验面板（`frontend/src/components/SourceVerifyPanel.vue`），
  完成移交、通话登记、重复提醒与补签收。

## 工作台使用

分类器在本机用带标签的反馈样本构建 TF-IDF 向量，按余弦相似度寻找邻近样本。样本不足或类别分数接近时转人工复核，复核记录会进入后续预测。无需模型密钥。
