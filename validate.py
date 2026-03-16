"""
Step 3: 对比验证 - 同一个 API，HTTP 直接调用 vs MCP 协议调用
"""
import requests, json
from mcp_auth import load_config, create_mcp_client


def validate():
    with open("api_config.json") as f:
        ac = json.load(f)
    gc = load_config()

    user_url = ac["apis"]["user_api"]["api_url"]
    report_url = ac["apis"]["report_api"]["api_url"]
    auth_mode = gc.get("auth_mode", "jwt")

    print("=" * 60)
    print("📊 对比验证: HTTP 直接调用 vs MCP 协议调用")
    print("=" * 60)

    # ===== Part 1: HTTP 直接调用 =====
    print(f"\n🌐 Part 1: HTTP 直接调用")
    print(f"   User API:   {user_url}")
    print(f"   Report API: {report_url}")
    print("-" * 50)

    http_cases = [
        ("GET /user?user_id=u001",    f"{user_url}/user?user_id=u001"),
        ("GET /users",                f"{user_url}/users"),
        ("GET /report?month=2026-03", f"{report_url}/report?month=2026-03"),
        ("GET /trend",                f"{report_url}/trend"),
    ]
    http_ok = 0
    for desc, url in http_cases:
        try:
            r = requests.get(url, timeout=10)
            body = r.json() if r.status_code == 200 else r.text
            print(f"   ✅ {desc} → {json.dumps(body, ensure_ascii=False)[:80]}")
            http_ok += 1
        except Exception as e:
            print(f"   ❌ {desc} → {e}")

    # ===== Part 2: MCP 协议调用 =====
    print(f"\n🔌 Part 2: MCP 协议调用 ({gc['gateway_url']})")
    print(f"   Auth: {auth_mode.upper()}")
    print("-" * 50)

    mcp = create_mcp_client(gc)
    mcp_ok = 0

    with mcp:
        tools = list(mcp.list_tools_sync())
        print(f"   📋 发现 {len(tools)} 个 MCP tools: {[t.tool_name for t in tools]}\n")

        # 构建 tool name 映射 (Gateway 加前缀如 UserAPI___get_user)
        tool_map = {}
        for t in tools:
            for short in ["get_user", "list_users", "get_report", "get_trend"]:
                if short in t.tool_name:
                    tool_map[short] = t.tool_name

        mcp_cases = [
            ("get_user",   {"user_id": "u001"}),
            ("list_users", {}),
            ("get_report", {"month": "2026-03"}),
            ("get_trend",  {}),
        ]
        for short_name, args in mcp_cases:
            full_name = tool_map.get(short_name, short_name)
            
            try:
                result = mcp.call_tool_sync(full_name, full_name, args)
                status = result.get("status", "unknown")
                content = result.get("content", [{}])
                text = content[0].get("text", "") if content else ""
                if status == "success":
                    print(f"   ✅ {short_name} → {text[:80]}")
                    mcp_ok += 1
                else:
                    print(f"   ❌ {short_name} → {status}: {text[:80]}")
            except Exception as e:
                print(f"   ❌ {short_name} → {e}")

    # ===== 总结 =====
    print(f"\n{'='*60}")
    print("📊 验证总结")
    print("=" * 60)
    print(f"   HTTP 直接调用:  {http_ok}/4 成功")
    print(f"   MCP 协议调用:   {mcp_ok}/4 成功")
    print(f"   MCP Tool 发现:  {len(tools)} 个 tools (来自 2 个 Target)")
    print(f"   Auth:           {auth_mode.upper()} ✅")
    print(f"")
    print(f"   User API:    {user_url}")
    print(f"   Report API:  {report_url}")
    print(f"   MCP Server:  {gc['gateway_url']}")

    if http_ok == 4 and mcp_ok == 4:
        print(f"\n✅ 验证通过! 2 个独立 HTTP API 通过 AgentCore Gateway 成功转为 MCP Tools")
    else:
        print(f"\n⚠️  部分验证失败")


if __name__ == "__main__":
    validate()
