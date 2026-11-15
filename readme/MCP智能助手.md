# MCP 智能助手

## 1. 定位

页面右下角的 MCP 图形按钮打开一个可拖动的工作助手。助手不是直接操作 DOM，而是通过浏览器侧
MCP 工具运行时读取或修改工程：

```text
浮动聊天窗口
    ↓
McpAssistantOrchestrator
    ├── LlmProvider（DeepSeek / 元宝 / 千问 / 自定义）
    └── McpToolRegistry
            └── LocalMcpToolSource("edm-drawing")
                    └── DrawingCapability
                            └── Workbench adapter
```

聊天组件只负责显示和输入；提供商、工具、工程能力与状态分别位于独立模块。

同一份浏览器模型配置也会临时用于图纸解析和修复规划，但 API Key 只存在本次 HTTP 请求中：

- 视觉模型提出总体尺寸、孔径、孔心、视图和特征候选，OpenCV/OCR 提供独立几何证据。
- 修复模型只能修改当前 Spec 已存在的参数 ID；候选必须经过传播、重建、几何校验和回归检查。
- 解析结果仅记录模型名称与 `vision_used` 等状态，不记录端点 Key。

## 2. 默认模型提供商

| 提供商 | 默认模型 | 默认端点 |
|---|---|---|
| DeepSeek | `deepseek-chat` | `https://api.deepseek.com/v1/chat/completions` |
| 腾讯元宝 / 混元 | `hunyuan-turbos-latest` | `https://api.hunyuan.cloud.tencent.com/v1/chat/completions` |
| 通义千问 | `qwen-plus` | `https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions` |
| 自定义 | 手动填写 | 必须提供 OpenAI Chat Completions 兼容端点 |

默认端点均可在设置页修改。腾讯元宝的实际可用端点和模型取决于账号开通的服务；
界面中保留了自定义端点，便于直接接入其他兼容服务。

提供商图标来自各自官方网站的 favicon / brand icon 资源，仅用于产品识别；
相应商标与服务标识归原权利人所有。

提供商需要支持 OpenAI 风格的 `tools` / `tool_calls` 调用。若模型不支持 function calling，
它仍可聊天，但不能触发图纸修改工具。

## 3. Key 与请求路径

- API Key 存入 `localStorage` 的 `edm-ai-settings-v1`。
- 工程 ZIP 只包含图纸与建模元数据，不包含 AI Key。
- 浏览器把一次请求发送到本机 `POST /api/assistant/chat`。
- 聊天默认使用 `POST /api/assistant/chat/stream` 转发提供商 SSE 增量。
- 后端只在当前请求内存中构造 `Authorization: Bearer ...`，不写入数据库或日志。
- 本地代理解决浏览器直连模型服务时的 CORS 问题。

聊天内容由 `markdown-it` 渲染，再经 DOMPurify 消毒后显示；支持标题、列表、表格、
代码块、引用和链接。流式过程中 Markdown 会随增量持续重排。

浏览器本地存储不是系统级密钥保险箱。不要在共享电脑上保存生产环境 Key。

## 4. MCP 工具

当前挂载 `edm-drawing` 工具源：

| 工具 | 类型 | 作用 |
|---|---|---|
| `drawing_inspect_context` | 只读 | 读取活动图纸、参数、证据、问题、几何和分析边界 |
| `drawing_list_presets` | 只读 | 列出预设板件、法兰、支架、轴和错误样例 |
| `drawing_create_blank_entity` | 写入 | 从零创建空白参数化实体 |
| `drawing_update_parameters` | 写入 | 事务式修改参数并触发后端重建、传播和校验 |
| `drawing_load_preset` | 写入 | 把预设载入为新的活动图纸 |
| `drawing_add_coaxial_hole` | 写入 | 在阶梯轴中心线上创建或更新贯穿孔 |
| `drawing_apply_feature` | 写入 | 应用基础体、放样、孔、圆角、倒角、抽壳和阵列 |
| `drawing_run_repair` | 写入 | 执行现有审查修复闭环，遵守 A1/A2 确认规则 |

`drawing_inspect_context.active.featureOperations` 会返回每个操作的字段、默认值、范围、
枚举选项和执行说明。模型必须先读取该清单，再调用 `drawing_apply_feature`。

工具协议包含：

- `name`
- `description`
- JSON Schema `inputSchema`
- MCP annotations，如 `readOnlyHint`、`destructiveHint`
- `execute`
- 可选 `summarize`

每轮模型响应最多执行 4 个工具循环。工具错误会作为 `tool` 消息返回给模型，
由模型解释并在需要时重新调用工具。

`ai/mcp/protocol.ts` 还提供标准 JSON-RPC MCP 边界，支持：

- `initialize`
- `ping`
- `tools/list`
- `tools/call`

后续接入 HTTP、SSE 或 stdio 传输时，只需把远端 JSON-RPC 请求转给
`McpJsonRpcServer.handle()`。

## 5. 扩展提供商

提供商无关逻辑位于：

```text
frontend/src/ai/providers/
frontend/src/ai/transports/
```

新增提供商只需要：

1. 在 `providers/catalog.ts` 添加供应商、默认端点和模型。
2. 如果供应商兼容 OpenAI Chat Completions，不需要新增 Provider 类。
3. 如果协议不同，实现 `LlmProvider` 的 `chat()` 接口。
4. 如需浏览器直连、企业网关或远程代理，实现 `ChatTransport` 并注入
   `createLlmProvider(config, transport)`。

## 6. 扩展 MCP 工具

工具定义位于：

```text
frontend/src/ai/tools/
frontend/src/ai/capabilities/
frontend/src/ai/adapters/
```

新增能力时：

1. 在 `capabilities/` 声明业务接口，不引用 Vue 组件。
2. 在 `adapters/` 将接口映射到具体状态或 API。
3. 使用 `McpToolDefinition` 声明 JSON Schema、工具注解和执行函数。
4. 将工具放入 `LocalMcpToolSource` 并注册到 `McpToolRegistry`。
5. 聊天窗口不需要修改。

也可以实现新的 `McpToolSource`，接入远端 MCP `tools/list` 与 `tools/call` 传输。
注册表会自动处理工具重名、参数校验和 OpenAI tool schema 转换。

## 7. 验证

```bash
cd frontend
npm run type-check
npm run build

cd ../backend
python -m pytest -q
```

端到端测试可使用本地 OpenAI 兼容模拟服务，验证模型发起
`drawing_inspect_context → drawing_update_parameters` 后，活动图纸参数和几何同时更新。
