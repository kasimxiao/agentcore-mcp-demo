"""交互式 Agent - 通过 MCP Tools 与 HTTP API 对话"""
from strands import Agent
from strands.models import BedrockModel
from mcp_auth import load_config, create_mcp_client


def main():
    config = load_config()
    mcp = create_mcp_client(config)

    with mcp:
        tools = list(mcp.list_tools_sync())
        print(f"📋 Tools ({config.get('auth_mode','jwt').upper()} auth): {[t.tool_name for t in tools]}")

        agent = Agent(
            model=BedrockModel(model_id="anthropic.claude-sonnet-4-20250514-v1:0", streaming=True),
            tools=tools,
        )
        print("💬 输入问题测试 (quit 退出)\n")
        while True:
            q = input("You: ").strip()
            if q.lower() in ("quit", "exit", "q"):
                break
            r = agent(q)
            print(f"Agent: {r.message.get('content', r)}\n")


if __name__ == "__main__":
    main()
