# AgentCore MCP Demo: HTTP API → MCP Tools

将已有的 HTTP API 通过 AWS Bedrock AgentCore Gateway 封装为 MCP (Model Context Protocol) Tools，让 AI Agent 可以直接调用。

---

## 什么是 AgentCore Gateway？

AgentCore Gateway 是 AWS Bedrock AgentCore 的核心组件之一，它的作用是：**将已有的 API、Lambda 函数、或现有服务转换为 MCP 兼容的 Tools**，无需编写任何 MCP 协议代码。

简单来说：你有一个 HTTP API，Gateway 帮你自动生成 MCP Server，AI Agent 就能通过标准 MCP 协议发现和调用你的 API。

**核心能力：**
- 零代码将 OpenAPI spec / Lambda / 已有 MCP Server 转为 MCP Tools
- 内置 Inbound Auth（认证调用方）和 Outbound Auth（认证后端服务）
- Serverless，按调用量计费
- 支持语义搜索（Semantic Search）自动匹配最相关的 Tool

## 什么是 AgentCore Identity？

AgentCore Identity 是 AgentCore 的身份认证和授权管理服务。在 Gateway 场景中，它解决两个问题：

1. **Inbound Auth（入站认证）**：谁在调用 Gateway？是否允许？
2. **Outbound Auth（出站认证）**：Gateway 调用后端 API 时，如何携带凭证？

### Inbound Auth — 认证调用方

```
调用方 (Agent/用户/应用)
    │
    │  携带认证信息 (JWT Token 或 IAM SigV4 签名)
    ▼
┌──────────────────────────┐
│  AgentCore Gateway       │
│  验证 Token/签名 → 放行或拒绝 │
└──────────────────────────┘
```

支持 3 种模式：

| 认证方式 | 适用场景 | 工作原理 |
|---------|---------|---------|
| JWT (OIDC) | 外部用户/应用调用 | 调用方携带 Bearer Token，Gateway 验证签名和 claims |
| IAM | AWS 内部服务间调用 | 调用方用 AWS 凭证签名请求（SigV4），Gateway 验证 IAM 权限 |
| None | 公开 API（不推荐） | 不做认证，任何人可调用 |

**JWT 模式详细流程（本 Demo 使用）：**

```
1. setup_gateway.py 创建 Cognito User Pool + App Client
   → 生成 client_id, client_secret, token_endpoint

2. 调用方用 client credentials 向 Cognito 请求 access_token
   POST {token_endpoint}
   grant_type=client_credentials
   scope=MCPDemo/invoke
   → 返回 JWT access_token (有效期 1 小时)

3. 调用方携带 Token 请求 Gateway
   POST {gateway_url}
   Authorization: Bearer {access_token}
   → Gateway 验证 Token 签名、audience、scope
   → 验证通过，转发到后端 Target
```

JWT 模式支持任何 OIDC Provider：Amazon Cognito、Okta、Auth0、Azure Entra ID、Keycloak 等。

**IAM 模式详细流程：**

```
1. 调用方的 IAM 身份需要有权限:
   Action: bedrock-agentcore:InvokeGateway
   Resource: arn:aws:bedrock-agentcore:{region}:{account}:gateway/{gateway-id}

2. 调用方用 AWS 凭证对请求做 SigV4 签名
   → Gateway 验证签名 + 检查 IAM 权限
   → 验证通过，转发到后端 Target
```

### Outbound Auth — 认证后端服务

```
┌──────────────────────────┐
│  AgentCore Gateway       │
│  携带凭证调用后端 API       │
└──────────┬───────────────┘
           │  附加 API Key / OAuth Token / IAM 签名
           ▼
     后端 HTTP API
```

Gateway 调用后端 Target 时，通过 Credential Provider 自动附加认证信息：

| Credential 类型 | 说明 | 本 Demo 用法 |
|----------------|------|-------------|
| API Key | 在 Header/Query 中附加 API Key | ✅ 使用（dummy key，因为后端 API 是公开的） |
| OAuth | 自动获取 OAuth Token 调用后端 | 适合需要 OAuth 认证的后端 |
| IAM Role | 用 IAM Role 签名调用后端 | 适合 AWS 内部服务 |

> **注意**：即使后端 API 不需要认证，注册 OpenAPI Target 时也**必须**配置 Credential Provider。本 Demo 创建了一个 dummy API Key 来满足这个要求。

### 本 Demo 的认证架构

```
调用方 (validate.py / run_agent.py)
    │
    │ ① Cognito client_credentials → JWT Token
    │ ② Authorization: Bearer {token}
    ▼
AgentCore Gateway (Inbound: JWT 验证)
    │
    │ ③ X-Api-Key: dummy (Outbound: API Key)
    ▼
API Gateway (公开，不验证 Key)
    │
    ▼
Lambda (返回数据)
```

认证发生在两层：Inbound 保护 Gateway 入口，Outbound 携带凭证访问后端。两层独立配置，互不影响。

---

## 架构

```
┌─────────────────────────────────────────────────────────────────┐
│              AgentCore Gateway (MCP Server)                      │
│    统一 MCP endpoint + Inbound Auth (JWT/IAM)                    │
│                                                                  │
│   ┌──────────────────┐        ┌──────────────────┐              │
│   │  Target: UserAPI  │        │ Target: ReportAPI │              │
│   │  (OpenAPI spec)   │        │  (OpenAPI spec)   │              │
│   └────────┬─────────┘        └────────┬─────────┘              │
└────────────┼───────────────────────────┼────────────────────────┘
             │                           │
             ▼                           ▼
   ┌──────────────────┐       ┌──────────────────┐
   │  API Gateway 1    │       │  API Gateway 2    │
   │  /user, /users    │       │  /report, /trend  │
   └────────┬─────────┘       └────────┬─────────┘
            │                          │
            ▼                          ▼
   ┌──────────────────┐       ┌──────────────────┐
   │  Lambda: user     │       │  Lambda: report   │
   └──────────────────┘       └──────────────────┘
```

每个服务对应独立的 API Gateway + MCP Target，新增接口只需复制模板。

---

## Gateway 支持的 3 种 Target 类型

AgentCore Gateway 不限于 OpenAPI spec，支持 3 种方式将服务转为 MCP Tools：

| Target 类型 | 输入 | 适用场景 | 是否需要 HTTP URL |
|-------------|------|---------|------------------|
| `openApiSchema` | OpenAPI spec (JSON/YAML) | 已有 HTTP API，想转为 MCP | 是 |
| `lambda` | Lambda ARN | 直接调用 Lambda，不经过 HTTP | 否 |
| `mcpServer` | MCP Server URL | 代理/聚合已有的 MCP Server | 否 |

**本 Demo 使用 `openApiSchema` 方式**，因为目标是演示「已有 HTTP API → MCP」的完整链路。如果你的场景不同，可以选择其他类型。

---

## 将 HTTP API 封装为 MCP 的步骤

### Step 1: 准备 HTTP API

确保你的 HTTP API 有可访问的 URL，能通过 curl 正常调用：

```bash
# 本 Demo 用 Lambda + API Gateway 模拟，你也可以用任何已有的 HTTP 服务
./mock_apis/deploy_http_api.sh ap-northeast-1

# 验证
curl 'https://xxx.execute-api.ap-northeast-1.amazonaws.com/user?user_id=u001'
```

### Step 2: 编写 OpenAPI Spec

Gateway 通过 OpenAPI spec 理解你的 API 结构，自动生成对应的 MCP Tools。

Spec 文件放在 `specs/` 目录下，每个 API 一个文件：

```
specs/
├── user_api.json      # User API 的 OpenAPI spec
└── report_api.json    # Report API 的 OpenAPI spec
```

关键字段说明（以 `specs/user_api.json` 为例）：

| OpenAPI 字段 | 作用 | 对应 MCP |
|-------------|------|----------|
| `paths` | 每个路径 + 方法 | = 一个 MCP Tool |
| `operationId` | 操作标识 | → Tool 名称 (加 `{TargetName}___` 前缀) |
| `summary` | 操作描述 | → Tool 描述，Agent 靠这个理解用途 |
| `parameters` | 请求参数 | → Tool 的输入参数 |

> 注意：spec 文件中不需要写 `servers` 字段，`setup_gateway.py` 会在注册时自动注入实际的 API URL。

```json
{
  "openapi": "3.0.3",
  "info": { "title": "User API", "version": "1.0.0" },
  "paths": {
    "/user": {
      "get": {
        "operationId": "get_user",
        "summary": "Query user info by user_id",
        "parameters": [
          {"name": "user_id", "in": "query", "required": true, "schema": {"type": "string"}}
        ]
      }
    }
  }
}
```

### Step 3: 创建 Gateway + 注册 Target

```bash
python setup_gateway.py              # JWT 模式 (默认)
python setup_gateway.py --auth iam   # 或 IAM 模式
```

脚本做了 3 件事：
1. 创建 Cognito User Pool（JWT 模式）或 IAM Role（IAM 模式）
2. 创建 AgentCore Gateway，配置 Inbound Auth
3. 将每个 HTTP API 的 OpenAPI spec 注册为 Gateway Target

### Step 4: 验证

```bash
python validate.py
```

验证脚本对比 HTTP 直接调用和 MCP 协议调用，确认数据一致。

---

## MCP 托管后的调用方式

HTTP API 通过 AgentCore Gateway 封装为 MCP 后，会获得一个统一的 MCP Server URL：

```
https://{gateway-id}.gateway.bedrock-agentcore.{region}.amazonaws.com/mcp
```

任何支持 MCP 协议的客户端都可以调用。以下是几种典型方式：

### 方式 1：Python 代码中 Agent 调用

用 strands-agents + MCPClient，Agent 自动发现和调用 Tools：

```python
from strands import Agent
from strands.models import BedrockModel
from mcp_auth import create_mcp_client  # 本 Demo 的认证模块

mcp = create_mcp_client()
with mcp:
    tools = list(mcp.list_tools_sync())
    agent = Agent(
        model=BedrockModel(model_id="anthropic.claude-sonnet-4-20250514-v1:0"),
        tools=tools,
    )
    response = agent("查询用户 u001 的信息")
    # Agent 自动调用 UserAPI___get_user(user_id="u001")
```

本 Demo 的 `run_agent.py` 就是这种方式。

### 方式 2：Python 代码直接调用 Tool

不用 Agent，直接通过 MCP 协议调用具体 Tool：

```python
from mcp_auth import create_mcp_client

mcp = create_mcp_client()
with mcp:
    # 发现 Tools
    tools = list(mcp.list_tools_sync())
    print([t.tool_name for t in tools])
    # ['UserAPI___get_user', 'UserAPI___list_users', 'ReportAPI___get_report', ...]

    # 调用具体 Tool
    result = mcp.call_tool_sync("call-1", "UserAPI___get_user", {"user_id": "u001"})
    print(result["content"][0]["text"])
    # {"user_id":"u001","name":"Alice","role":"admin"}
```

本 Demo 的 `validate.py` 就是这种方式。

### 方式 3：Kiro / Claude Desktop 等工具调用

支持 MCP 的 AI 工具可以直接连接 Gateway 作为 Remote MCP Server。

**Kiro 配置** (`~/.kiro/settings/mcp.json` 或项目下 `.kiro/settings/mcp.json`)：

```json
{
  "mcpServers": {
    "agentcore-demo": {
      "command": "npx",
      "args": [
        "mcp-remote",
        "https://{gateway-id}.gateway.bedrock-agentcore.{region}.amazonaws.com/mcp",
        "--header",
        "Authorization: Bearer {your-jwt-token}"
      ]
    }
  }
}
```

**Claude Desktop 配置** (`claude_desktop_config.json`)：

```json
{
  "mcpServers": {
    "agentcore-demo": {
      "command": "npx",
      "args": [
        "mcp-remote",
        "https://{gateway-id}.gateway.bedrock-agentcore.{region}.amazonaws.com/mcp",
        "--header",
        "Authorization: Bearer {your-jwt-token}"
      ]
    }
  }
}
```

> **注意**：JWT Token 有效期 1 小时，过期后需要重新获取。可以用以下命令获取 Token：
>
> ```bash
> # 从 gateway_config.json 中读取 Cognito 信息并获取 Token
> python -c "
> from mcp_auth import load_config
> from bedrock_agentcore_starter_toolkit.operations.gateway.client import GatewayClient
> gc = load_config()
> token = GatewayClient(region_name=gc['region']).get_access_token_for_cognito(gc['client_info'])
> print(token)
> "
> ```

### 方式 4：任何 MCP 客户端

AgentCore Gateway 暴露的是标准 MCP 协议 (Streamable HTTP)，任何实现了 MCP 客户端的工具都可以连接：

```
MCP Server URL:  https://{gateway-id}.gateway.bedrock-agentcore.{region}.amazonaws.com/mcp
Transport:       Streamable HTTP (POST)
Auth Header:     Authorization: Bearer {jwt-token}  (JWT 模式)
                 或 AWS SigV4 签名                    (IAM 模式)
```

---

## 使用注意事项

### OpenAPI Target 必须有 Credential Provider

即使你的后端 API 是公开的（不需要认证），注册 OpenAPI target 时也**必须**提供 `credentialProviderConfigurations`。解决方案：创建一个 API Key credential provider，填入 dummy 值。

### Tool 名称前缀

Gateway 自动给 Tool 名加前缀：`{TargetName}___operationId`。例如：
- Target 名 `UserAPI` + operationId `get_user` → Tool 名 `UserAPI___get_user`

调用时必须用完整名称。

### strands MCPClient 签名

`call_tool_sync` 的签名是 `(tool_use_id, name, arguments)`，第一个参数是 `tool_use_id` 不是 `name`。

### Cognito client_info 字段

toolkit 的 `create_oauth_authorizer_with_cognito` 返回的 `client_info` 包含 `scope` 和 `token_endpoint` 字段，直接使用即可。不要手动改 key 名。

### JWT Token 有效期

Cognito 发的 access_token 默认有效期 1 小时。长时间运行的 Agent 需要定期刷新 Token。

---

## 调用成本

AgentCore Gateway 按调用量计费，无预付费。以下为关键价格（截至 2026 年 3 月）：

| 计费项 | 价格 |
|--------|------|
| MCP 操作 (ListTools, CallTool, Ping) | $0.005 / 1,000 次调用 |
| Search API（语义搜索） | $0.025 / 1,000 次调用 |
| Tool Indexing（语义搜索索引） | $0.02 / 100 个 tools / 月 |

**Identity 通过 Gateway 使用时免费**，不额外收费。

### 成本估算示例

本 Demo 的 4 个 Tools，假设每月调用 10 万次：

```
MCP 调用费: 100,000 × $0.005 / 1,000 = $0.50 / 月
Tool 索引费: 4 tools → $0 (不到 100 个不收费的最低单位)
Identity:   通过 Gateway 使用，免费
Lambda:     按 AWS Lambda 标准计费
API Gateway: 按 AWS API Gateway 标准计费
```

**总计约 $0.50/月**（仅 Gateway 部分，不含 Lambda 和 API Gateway 费用）。

### 其他可能产生的费用

| 资源 | 说明 |
|------|------|
| Lambda | 按请求数 + 执行时长计费，有免费额度 |
| API Gateway | HTTP API $1.00/百万请求 |
| Cognito | User Pool 前 50,000 MAU 免费 |
| CloudWatch | Gateway 日志存储，按 CloudWatch 标准计费 |
| 网络传输 | 按 EC2 标准数据传输费率 |

新 AWS 账号有 $200 Free Tier 额度可用于 AgentCore。

> 详细定价请参考 [AgentCore 官方定价页](https://aws.amazon.com/bedrock/agentcore/pricing/)

---

## 快速开始

### 前置条件

- AWS CLI 已配置 (`aws configure`)
- Python 3.12+
- 有权限创建 Lambda / API Gateway / IAM Role / Cognito / AgentCore Gateway

### 执行步骤

```bash
# 1. 安装依赖
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# 2. 部署模拟 HTTP API (可跳过，如果已有 HTTP API)
./mock_apis/deploy_http_api.sh ap-northeast-1

# 3. 封装为 MCP
python setup_gateway.py

# 4. 验证
python validate.py

# 5. (可选) 交互式 Agent
python run_agent.py

# 6. 清理所有资源
python cleanup.py
```

---

## MCP Tools

| Tool | Target | 说明 |
|------|--------|------|
| `UserAPI___get_user` | UserAPI | 按 user_id 查询用户 |
| `UserAPI___list_users` | UserAPI | 列出所有用户 |
| `ReportAPI___get_report` | ReportAPI | 按月份查询报表 |
| `ReportAPI___get_trend` | ReportAPI | 查询使用趋势 |

---

## 文件说明

| 文件 | 说明 |
|------|------|
| `mock_apis/` | 模拟 HTTP API (仅验证用，非核心代码) |
| `mock_apis/deploy_http_api.sh` | 部署 Lambda + API Gateway |
| `mock_apis/lambda_functions/` | Lambda 源码 |
| `setup_gateway.py` | Step 2: 创建 AgentCore Gateway + 注册 OpenAPI target |
| `validate.py` | Step 3: HTTP vs MCP 对比验证 |
| `specs/` | OpenAPI spec 文件 (每个 API 一个) |
| `mcp_auth.py` | 公共模块: 认证 + MCP 连接 |
| `run_agent.py` | (可选) 交互式 Agent 调用 MCP tools |
| `update_target.py` | 更新已有 Target 的 OpenAPI spec |
| `cleanup.py` | 清理所有 AWS 资源 |

运行时生成 (已在 .gitignore 中):
- `api_config.json` — Step 1 生成，记录 API Gateway 地址
- `gateway_config.json` — Step 2 生成，记录 MCP Gateway + 认证信息

---

## 新增接口指南

1. 在 `mock_apis/lambda_functions/` 下创建新的 Lambda 代码
2. 在 `mock_apis/deploy_http_api.sh` 中添加:
   ```bash
   deploy_lambda "mcp-demo-xxx" "xxx"
   deploy_one_api "mcp-demo-xxx-api" "mcp-demo-xxx" "/path1" "/path2"
   ```
3. 在 `specs/` 下新建 OpenAPI spec 文件 (参考已有的 `user_api.json`)
4. 在 `setup_gateway.py` 的 `targets_config` 中加一行:
   ```python
   ("XxxAPI", xxx_api["api_url"], "specs/xxx_api.json"),
   ```
5. 重新运行 `setup_gateway.py` 和 `validate.py`

---

## 更新已有接口

当后端 HTTP API 有变动（加参数、改路径、删接口等），需要同步更新 OpenAPI spec 和 Gateway Target。

### 情况 1：修改参数或描述

只需修改 `specs/` 下的 JSON 文件，然后更新 Target：

```bash
# 1. 修改 spec 文件
vim specs/user_api.json

# 2. 更新 Target (重新注册)
python update_target.py UserAPI specs/user_api.json
```

### 情况 2：添加新路由到已有 API

比如给 User API 加一个 `DELETE /user` 接口：

```bash
# 1. 更新 Lambda 代码 + API Gateway 路由
# 2. 在 specs/user_api.json 中添加新的 path
# 3. 更新 Target
python update_target.py UserAPI specs/user_api.json
```

### 情况 3：完全重建

如果变动较大，最简单的方式是清理后重新部署：

```bash
python cleanup.py
python setup_gateway.py
```

> **注意**：重建会生成新的 Gateway URL 和 Cognito 凭证，所有客户端配置需要更新。

---

## 参考链接

- [AgentCore Gateway 文档](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/gateway.html)
- [Inbound Auth 设置](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/gateway-inbound-auth.html)
- [AgentCore 定价](https://aws.amazon.com/bedrock/agentcore/pricing/)
- [AgentCore Starter Toolkit](https://pypi.org/project/bedrock-agentcore-starter-toolkit/)
