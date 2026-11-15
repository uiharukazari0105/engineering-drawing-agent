# 工程图纸建模与自纠错 Agent

上传一份带尺寸标注的二维机械零件图，Agent 自动生成**可编辑的参数化三维实体**，并像工程师一样
**审查尺寸/特征/约束问题 → 局部修复 → 回归验证 → 输出证据链报告**。

差异化点（详见 `PRD.md`）：
1. **约束影响图（Constraint Dependency Graph）**——改一个参数，自动算出受影响特征集与需回归的约束集。
2. **确定性审查 + 可量化验证闭环**——几何内核校验 + 数值规则 + 公差判定，量化、带阈值、可回滚。
3. **置信度 × 用户意愿的自适应自动化**——`A0 全自动 / A1 辅助 / A2 手动`，低置信或高风险时请求确认或拒绝修复。

## 目录结构

```
PRD.md                     产品设计文档（需求/架构/接口/指标/里程碑）
research-log-*.md          选题调研日志
backend/                   后端（Python）
  app/                     核心模块：models/graph/rules/propagate/parse/audit/fix/state/cad/store/api/evaluate
                          华为云接入：cloud（配置探测）/llm（多模态）/obs（对象存储）
                          /evidence（证据上云）/metrics（CES 指标）/jobs（异步任务）/fn（函数工作流）
  functions/handler.py     FunctionGraph 函数入口（可选部署）
  scripts/                 demo_run.py / evaluate_suite.py / export_samples.py
  tests/                   单元与闭环测试 + 云服务接入测试
  serve.py                 API + 前端静态资源（同源）
  requirements.txt
frontend/                  前端（Vue 3 + TypeScript + Vite + shadcn-vue）
  src/ai/                  提供商、MCP 工具协议、能力接口与编排器
  src/editor/              参数化特征目录与编辑器界面
  src/stores/              Pinia 业务状态（任务、修复、导出）
  src/components/ui/       shadcn-vue 基础组件
  src/components/workbench 菜单、状态栏、资源树、文档标签、流程阶段、底部 Dock
  src/components/panels/   审查、参数、日志、对比、执行状态
  src/components/model/    Three.js 参数化模型视口
samples/                   演示样例（蓝图 JSON + 示意工程图 PDF/PNG）
readme/                    交付文档（部署说明、图纸解析说明、评估指标说明、前端设计自检、审查问题修复报告、华为云服务接入说明）
```

## 快速开始

### 0. 一键运行（推荐）

在项目根目录执行：

```bash
./run.sh
```

首次运行会自动创建 `.venv`、安装后端与前端依赖、安装 CadQuery，并在服务就绪后打开浏览器。
后续运行会复用已安装环境。

常用参数：

```bash
./run.sh --lite                 # 跳过 CadQuery，仅使用几何摘要
./run.sh --port 8080            # 更换端口
./run.sh --no-browser           # 不自动打开浏览器
./run.sh --reinstall            # 重新安装依赖
./run.sh --check-only           # 只准备环境，不启动服务
```

也可以直接执行 `python3 run.py`。

## 项目级工作区

- 顶部菜单与文档标签支持同时打开多份图纸，每份图纸保留独立任务、模型、审查、修复和导出状态。
- 关闭文档标签只关闭编辑视图，图纸仍保留在资源管理器中；彻底删除需使用资源树删除入口并确认。
- 左侧资源管理器以工程树组织文件夹、图纸与零件组合检查。
- 图纸可从资源管理器直接拖入文件夹完成归类。
- 资源树节点和文档标签均提供删除入口；删除文件夹时其中图纸会移回未分类，避免连带误删。
- 文件菜单提供打开图纸、新建文件夹、保存工程和读取工程。
- 工程文件为 ZIP：`project.json` 保存文件夹、任务、模型、审查和修复元数据，原始图纸放在 `drawings/` 下。
- Pinia 持久化恢复活动图纸、文件夹、解析结果、审查与修复进度、Dock 状态和资源管理器状态。
- Blob/File 原始内容不写入 `localStorage`，需要随工程归档时请使用“保存工程”生成 ZIP。
- 修复、参数编辑、导出和组合检查前会自动把持久化图纸的 Spec/参数重新注册到后端，避免服务重启或 ZIP 恢复后出现任务 404。
- 页面启动时会按持久化 Spec 重新获取几何摘要，旧版本缓存缺少零件类型时会自动迁移，不会再把法兰或轴回退成板件方块。

## MCP 智能助手

- 页面右下角 MCP 图形按钮打开可自由拖动的浮动聊天窗口。
- 内置 DeepSeek、腾讯元宝 / 混元、通义千问和自定义 OpenAI 兼容端点。
- API Key 只保存在浏览器 `localStorage`，不进入工程 ZIP、后端数据库或日志。
- 模型通过 MCP 工具读取图纸、修改参数和载入预设；写操作仍经过后端事务校验与 CadQuery 重建。
- 阶梯轴支持通过 MCP 或参数接口创建同轴贯穿孔，并校验孔径、最小壁厚与内核体积。
- PNG/PDF 解析可以使用浏览器中已配置的视觉模型：模型负责总体尺寸、孔径、全部孔心和语义候选，
  OpenCV 负责轮廓/圆孔交叉验证；即使没有 OCR，单孔或双孔图也会生成可确认的预览模型。
- 自动修复先由当前文本模型提出受参数白名单约束的修复候选，再执行参数传播、CadQuery 重建、
  几何合法性检查和回归检查；失败候选与确定性候选一样回滚。
- 支持从空白实体创建长方体、圆柱、球体、圆锥、矩形放样和回转环，再继续添加孔、圆角、倒角、抽壳与阵列。
- 通孔显式使用 X/Y/Z 或所选面法向和偏移；复核视口支持射线选面和面高亮。
- 复核视口右上角视角立方体支持拖动和点击切面；完整三色箭头和 press/pull 在 Chili3D 工作区中执行。
- 特征按实例 ID 保存，连续凸台从当前实体最高面继续叠加，不会覆盖前一个凸台。
- “文件 → 新建实体 / 自由建模”直接打开 Chili3D 活动文档；从复核模型进入时会自动导入当前 STEP 继续编辑。
- Chili3D 保存时自动导出 STEP 与 GLB：STEP 用于再次编辑，GLB 用于主工作台真实预览；同步文件写入后端并随工程 ZIP 保存。
- 聊天通过 SSE 透传模型增量，并在浏览器中实时渲染经过消毒的 Markdown。
- 提供商、聊天传输、MCP 工具源、工程能力和界面相互解耦，可按接口独立扩展。

详细架构、工具清单和扩展步骤见 [`readme/MCP智能助手.md`](readme/MCP智能助手.md)。
参数化特征与自由建模路线见 [`readme/参数化建模架构.md`](readme/参数化建模架构.md)。

### 分析边界

当前版本包含 `engineering-drawing-ir/v1` 通用工程图理解层。任意可读图纸会先提取视图、图元、尺寸、特征候选、技术要求与零件族证据；证据不足时创建 A2 可审阅任务，不再强制套用板件模板。

通用理解不等同于通用三维重建。自动参数化建模仍由显式零件族规则包承担：

- `plate_v1`：矩形机械安装板、通孔、孔阵列和恒定圆角。
- `flange_v1`：圆形盘体、中心通孔和均布螺栓孔。
- `bracket_v1`：L 型双拉伸体与底板安装孔。
- `shaft_v1`：两段同轴圆柱组成的阶梯轴。

系统只对图纸观测尺寸、用户确认参数或规则包中的明确约束报告问题；未识别特征不会被自动判为错误。
每个预设会返回对应零件族的支持特征、约束来源、确定性检查和限制，界面中可展开核对。
自由曲面、螺纹孔、沉孔、键槽、复杂公差链和完整装配约束仍不支持。

协议、命令行工具和接口说明见 [`readme/通用工程图理解.md`](readme/通用工程图理解.md)。

## 专业闭环能力

- 每轮参数修复后重新构建实体，并检查 CadQuery 合法性、实体数、内核体积和确定性体积偏差。
- A2 模式不会自动修改参数；A1 对低置信度或大影响面候选进入人工确认，批准后可继续。
- 参数可在检查器中直接编辑；后端事务式传播派生参数、重建模型，失败时不污染当前任务。
- 图纸与模型一致性层检查模型包围盒、几何合法性、实体数量和体积一致性。
- 组合检查由后端执行板厚、孔径、孔数及孔位容差比对。

## 预设图纸库

资源管理器提供“预设图纸库”，包含：

- 板件：标准四孔板、宽型板、方形板、双孔长板、六孔板。
- 回转件：六螺栓圆形法兰、双段阶梯轴。
- 支架件：四孔 L 型支架。
- 错误图纸：孔位越界、最小边距不足、孔间距冲突、圆角超限。
- 边界图纸：低置信孔位、板厚信息不足。

预设库标注零件类型，并支持按零件族呈现的矢量 PDF 预览、预期问题说明和一键载入解析，
适合演示不同形状、回归测试和答辩时快速切换场景。
- `视图 → 工作记录台` 可切换审查清单、修复记录、回归对比、执行状态和组合检查。
- 当前组合检查执行后端确定性基础接口核对：板厚、孔径和孔数模式是否兼容，主要面向板类安装接口。
- 装配位姿、干涉体积、完整约束求解仍需要后续后端几何内核能力，界面中会明确标注这一边界。

### 1. 后端

```bash
cd backend
pip install -r requirements.txt
python -m pytest -q                 # 运行测试（131 通过 / 1 跳过）
python serve.py                     # 启动服务：http://127.0.0.1:8000
```

### 2. 前端

前端使用 Vue 3 + TypeScript + Vite + shadcn-vue。`backend/serve.py` 默认挂载
`frontend/dist` 生产构建；`run.py` 会自动安装依赖并执行 `npm run build`。

如需重新安装前端依赖：

```bash
cd frontend
npm ci
npm run build
```

### 3. 前端设计自检（可复现）

```bash
cd frontend
npm run type-check                   # vue-tsc 类型检查
npm run build                        # Vite 生产构建
```

设计规范与迭代记录见 `readme/前端设计自检.md`。

### 4. 审查问题复核（可复现）

```bash
cd backend
python scripts/audit_repro.py        # 28 项（后端 16 + 前端 12）逐条复核，期望「0/28 条问题重新出现」
```

修复明细与契约变更见 `readme/审查问题修复报告.md`。

### 5. 一键演示（生成报告与指标）

```bash
cd backend
python scripts/export_samples.py     # 生成 samples/ 样例
python scripts/demo_run.py           # 解析→审查→影响分析→修复→导出，输出 outputs/report.json
python scripts/evaluate_suite.py     # 测试集评估，输出 outputs/metrics.json
```

## 华为云服务接入（可选增强）

全部云服务均为**可选**：不配置任何凭据时，主闭环行为与接入前完全一致。
详细步骤、演示脚本与答辩话术见 [`readme/华为云服务接入说明.md`](readme/华为云服务接入说明.md)。

| 服务 | 作用 | 关键环境变量 |
|---|---|---|
| **MaaS**（多模态） | 位图图纸尺寸理解；模型只出候选值，不参与最终裁决 | `LLM_BASE_URL` / `LLM_API_KEY` / `LLM_MODEL` |
| **OBS** | 证据包上云、manifest 记录对象 key+ETag、预签名下载 | `OBS_ENDPOINT` / `OBS_BUCKET` / `OBS_AK` / `OBS_SK` |
| **FunctionGraph** | 长任务异步化（修复/导出） | `FN_ENDPOINT` |
| **CES** | 调用量、时延分位、错误率指标 | `CES_AK` / `CES_SK` / `CES_NAMESPACE` |

新增端点：

```
GET  /api/cloud/status?probe=true     # 服务接入状态 + OBS 连通性自检
GET  /api/metrics/summary             # 指标看板（本地聚合，无需云环境）
POST /api/metrics/push                # 批量上报 CES
POST /api/tasks/{id}/fix/async        # 异步修复，返回 job_id
GET  /api/jobs/{job_id}               # 异步任务状态
```

快速自检：

```bash
cd backend
python -c "from app.cloud import status; import json; print(json.dumps(status(), ensure_ascii=False, indent=2))"
```

## 关键概念

- **证据状态**：`observed / inferred / user-confirmed / unknown`，每个参数带来源与置信度。
- **自动化档位**：由置信度 c 与用户意愿 p 决定（`τ_high=0.85`、`τ_low=0.55`，可调）。
- **修复预算**：硬限制（默认 3–5 轮）；失败/振荡/预算耗尽即回滚。
- **几何内核可选**：安装 `cadquery` 可导出真实 STEP/STL；未安装则输出确定性几何摘要 JSON，闭环不受影响。

## 开源组件许可

| 组件 | 许可 |
|---|---|
| CadQuery（可选） | Apache-2.0 |
| OpenCASCADE / OCCT（经 CadQuery） | LGPL-2.1（含例外） |
| Chili3D | AGPL-3.0 |
| OpenCascade.js（经 Chili3D） | LGPL-2.1 |
| Three.js | MIT |
| Vue 3 | MIT |
| Pinia | MIT |
| shadcn-vue / Reka UI | MIT |
| Tailwind CSS | MIT |
| Lucide | ISC |
| markdown-it | MIT |
| DOMPurify | MPL-2.0 / Apache-2.0 |
| Noto Sans SC / 思源黑体同源字形 | SIL OFL 1.1 |
| FastAPI / uvicorn / pydantic | MIT / BSD |
| NetworkX | BSD-3-Clause |
| 设计参考：img2cad(MIT) / cadrille(Apache-2.0) | 仅作参考并注明 |
