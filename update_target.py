"""
更新已有的 Gateway Target (当 HTTP API 接口有变动时)

用法:
  python update_target.py UserAPI specs/user_api.json
  python update_target.py ReportAPI specs/report_api.json
"""

import boto3, json, sys


def main():
    if len(sys.argv) < 3:
        print("用法: python update_target.py <TargetName> <spec_file>")
        print("示例: python update_target.py UserAPI specs/user_api.json")
        sys.exit(1)

    target_name = sys.argv[1]
    spec_file = sys.argv[2]

    with open("gateway_config.json") as f:
        gc = json.load(f)

    target_id = gc["targets"].get(target_name)
    if not target_id:
        print(f"❌ Target '{target_name}' 不存在，可用: {list(gc['targets'].keys())}")
        sys.exit(1)

    api_url = gc["apis"].get(f"{target_name.lower().replace('api','')}_api") or gc["apis"].get(target_name.lower())
    # 从 spec 文件加载并注入 API URL
    with open(spec_file) as f:
        spec = json.load(f)
    if api_url:
        spec["servers"] = [{"url": api_url}]

    ctrl = boto3.client("bedrock-agentcore-control", region_name=gc["region"])

    print(f"🔄 更新 Target: {target_name} (ID: {target_id})")
    print(f"   Spec: {spec_file}")
    print(f"   Gateway: {gc['gateway_id']}")

    ctrl.update_gateway_target(
        gatewayIdentifier=gc["gateway_id"],
        targetId=target_id,
        targetConfiguration={
            "mcp": {"openApiSchema": {"inlinePayload": json.dumps(spec)}}
        },
    )

    # 等待 ready
    for _ in range(20):
        t = ctrl.get_gateway_target(gatewayIdentifier=gc["gateway_id"], targetId=target_id)
        if t["status"] in ("READY", "ACTIVE"):
            break
        import time; time.sleep(5)

    print(f"✅ {target_name} 已更新")


if __name__ == "__main__":
    main()
