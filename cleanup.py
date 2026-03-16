"""清理所有资源"""
from bedrock_agentcore_starter_toolkit.operations.gateway.client import GatewayClient
import boto3, json

gc, ac = {}, {}
try:
    with open("gateway_config.json") as f: gc = json.load(f)
except FileNotFoundError: pass
try:
    with open("api_config.json") as f: ac = json.load(f)
except FileNotFoundError: pass

region = gc.get("region") or ac.get("region", "us-east-1")

# 1. AgentCore Gateway
if gc.get("gateway_id"):
    if gc.get("auth_mode") == "jwt" and gc.get("client_info"):
        GatewayClient(region_name=region).cleanup_gateway(gc["gateway_id"], gc["client_info"])
    else:
        bc = boto3.client("bedrock-agentcore-control", region_name=region)
        try:
            targets = bc.list_gateway_targets(gatewayIdentifier=gc["gateway_id"])
            for t in targets.get("items", []):
                bc.delete_gateway_target(gatewayIdentifier=gc["gateway_id"], targetId=t["targetId"])
        except Exception: pass
        try: bc.delete_gateway(gatewayIdentifier=gc["gateway_id"])
        except Exception: pass
    print("✅ AgentCore Gateway 已清理")

# 2. API Key credential
if gc.get("cred_provider_arn"):
    try:
        boto3.client("bedrock-agentcore-control", region_name=region).delete_api_key_credential_provider(name="mcp-demo-apikey")
        print("✅ API Key credential 已删除")
    except Exception: pass

# 3. API Gateways (两个独立的)
apigw = boto3.client("apigatewayv2", region_name=region)
for api_key in ac.get("apis", {}):
    api_id = ac["apis"][api_key].get("api_id")
    if api_id:
        try:
            apigw.delete_api(ApiId=api_id)
            print(f"✅ API Gateway {api_id} ({api_key}) 已删除")
        except Exception as e:
            print(f"⚠️  {api_key}: {e}")

# 4. Lambda
lam = boto3.client("lambda", region_name=region)
for fn in ["mcp-demo-user-query", "mcp-demo-report-query"]:
    try:
        lam.delete_function(FunctionName=fn)
        print(f"✅ Lambda {fn} 已删除")
    except Exception: pass

# 5. IAM
iam = boto3.client("iam")
for rn in ["agentcore-mcp-demo-lambda-role", "agentcore-mcp-demo-gateway-role"]:
    try:
        for p in iam.list_attached_role_policies(RoleName=rn)["AttachedPolicies"]:
            iam.detach_role_policy(RoleName=rn, PolicyArn=p["PolicyArn"])
            if "agentcore-mcp-demo" in p["PolicyArn"]:
                iam.delete_policy(PolicyArn=p["PolicyArn"])
        iam.delete_role(RoleName=rn)
        print(f"✅ IAM Role {rn} 已删除")
    except Exception: pass

print("\n✅ 所有资源已清理!")
