"""
Step 2: 将已有的 HTTP API (API Gateway URL) 封装为 AgentCore MCP Tools

Gateway 支持 3 种 Target 类型:
  1. openApiSchema — 提供 OpenAPI spec，Gateway 自动将 HTTP API 转为 MCP Tools (本 Demo 使用)
  2. lambda        — 直接指定 Lambda ARN，不经过 HTTP URL
  3. mcpServer     — 代理已有的 MCP Server URL

本 Demo 使用 openApiSchema 方式，spec 文件在 specs/ 目录下。

用法:
  python setup_gateway.py              # JWT 模式 (默认)
  python setup_gateway.py --auth iam   # IAM 模式
"""

from bedrock_agentcore_starter_toolkit.operations.gateway.client import GatewayClient
import boto3, json, logging, time, sys


def get_auth_mode():
    if "--auth" in sys.argv:
        idx = sys.argv.index("--auth")
        if idx + 1 < len(sys.argv):
            return sys.argv[idx + 1].lower()
    return "jwt"


def load_spec(spec_file, api_url):
    """加载 OpenAPI spec 文件并注入实际的 API URL"""
    with open(spec_file) as f:
        spec = json.load(f)
    spec["servers"] = [{"url": api_url}]
    return spec


def setup():
    with open("api_config.json") as f:
        ac = json.load(f)

    region = ac["region"]
    account_id = ac["account_id"]
    auth_mode = get_auth_mode()

    user_api = ac["apis"]["user_api"]
    report_api = ac["apis"]["report_api"]

    print("🚀 Step 2: 将 HTTP API 封装为 MCP Tools")
    print(f"   User API:   {user_api['api_url']}")
    print(f"   Report API: {report_api['api_url']}")
    print(f"   Auth: {auth_mode.upper()}\n")

    client = GatewayClient(region_name=region)
    client.logger.setLevel(logging.INFO)
    ctrl = boto3.client("bedrock-agentcore-control", region_name=region)

    # --- 创建 Gateway ---
    cognito_info = None
    if auth_mode == "jwt":
        print("2.1 创建 Cognito OAuth + Gateway...")
        cognito = client.create_oauth_authorizer_with_cognito("MCPDemo")
        cognito_info = cognito["client_info"]
        gw = client.create_mcp_gateway(
            name="http-to-mcp-demo",
            role_arn=None,
            authorizer_config=cognito["authorizer_config"],
            enable_semantic_search=False,
        )
        client.fix_iam_permissions(gw)
        print("   ⏳ 等待 IAM 生效 (30s)...")
        time.sleep(30)
    else:
        print("2.1 创建 IAM Gateway...")
        iam = boto3.client("iam")
        role_name = "agentcore-mcp-demo-gateway-role"
        try:
            iam.create_role(
                RoleName=role_name,
                AssumeRolePolicyDocument=json.dumps({
                    "Version": "2012-10-17",
                    "Statement": [{"Effect": "Allow",
                                   "Principal": {"Service": "bedrock-agentcore.amazonaws.com"},
                                   "Action": "sts:AssumeRole"}]
                }),
            )
            time.sleep(10)
        except iam.exceptions.EntityAlreadyExistsException:
            pass
        role_arn = f"arn:aws:iam::{account_id}:role/{role_name}"
        resp = ctrl.create_gateway(
            name="http-to-mcp-demo", protocolType="MCP",
            authorizerType="IAM", roleArn=role_arn,
        )
        gw = {"gatewayId": resp["gatewayId"], "gatewayUrl": resp.get("gatewayUrl", "")}
        for _ in range(30):
            s = ctrl.get_gateway(gatewayIdentifier=gw["gatewayId"])
            if s.get("status") in ("READY", "ACTIVE"):
                gw["gatewayUrl"] = s.get("gatewayUrl", gw["gatewayUrl"])
                break
            time.sleep(5)

    print(f"   ✅ Gateway: {gw.get('gatewayUrl', gw['gatewayId'])}\n")

    # --- API Key credential provider ---
    print("2.2 创建 API Key credential provider...")
    cred_resp = ctrl.create_api_key_credential_provider(
        name="mcp-demo-apikey", apiKey="not-used",
    )
    cred_arn = cred_resp["credentialProviderArn"]
    print(f"   ✅ {cred_arn}\n")

    # --- 注册 Target (从 specs/ 目录加载 OpenAPI spec) ---
    # 新增接口: 在 specs/ 下加 json 文件，然后在这里加一行
    targets_config = [
        ("UserAPI",   user_api["api_url"],   "specs/user_api.json"),
        ("ReportAPI", report_api["api_url"], "specs/report_api.json"),
    ]

    target_ids = {}
    for target_name, api_url, spec_file in targets_config:
        print(f"2.3 注册 Target: {target_name} → {api_url} (spec: {spec_file})")
        spec = load_spec(spec_file, api_url)

        resp = ctrl.create_gateway_target(
            gatewayIdentifier=gw["gatewayId"],
            name=target_name,
            targetConfiguration={
                "mcp": {"openApiSchema": {"inlinePayload": json.dumps(spec)}}
            },
            credentialProviderConfigurations=[{
                "credentialProviderType": "API_KEY",
                "credentialProvider": {
                    "apiKeyCredentialProvider": {
                        "providerArn": cred_arn,
                        "credentialLocation": "HEADER",
                        "credentialParameterName": "X-Api-Key",
                    }
                }
            }],
        )
        tid = resp["targetId"]
        target_ids[target_name] = tid

        for _ in range(20):
            t = ctrl.get_gateway_target(gatewayIdentifier=gw["gatewayId"], targetId=tid)
            if t["status"] in ("READY", "ACTIVE"):
                break
            time.sleep(5)
        print(f"   ✅ {target_name} ready (ID: {tid})")

    # --- 保存配置 ---
    config = {
        "gateway_url": gw.get("gatewayUrl", ""),
        "gateway_id": gw["gatewayId"],
        "region": region,
        "account_id": account_id,
        "auth_mode": auth_mode,
        "cred_provider_arn": cred_arn,
        "targets": target_ids,
        "apis": {
            "user_api": user_api["api_url"],
            "report_api": report_api["api_url"],
        },
    }
    if cognito_info:
        config["client_info"] = cognito_info

    with open("gateway_config.json", "w") as f:
        json.dump(config, f, indent=2)

    print(f"\n{'='*60}")
    print(f"✅ HTTP API → MCP 封装完成!")
    print(f"")
    print(f"   User API:    {user_api['api_url']}  → Target: {target_ids['UserAPI']}")
    print(f"   Report API:  {report_api['api_url']} → Target: {target_ids['ReportAPI']}")
    print(f"   MCP Server:  {gw.get('gatewayUrl', 'pending')}")
    print(f"   Auth:        {auth_mode.upper()}")
    print(f"")
    print(f"   下一步: python validate.py")
    print(f"{'='*60}")


if __name__ == "__main__":
    setup()
