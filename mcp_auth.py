"""公共模块: 认证 + MCP 连接"""
import json
from bedrock_agentcore_starter_toolkit.operations.gateway.client import GatewayClient
from mcp.client.streamable_http import streamablehttp_client
from strands.tools.mcp.mcp_client import MCPClient


def load_config():
    with open("gateway_config.json") as f:
        return json.load(f)


def create_mcp_transport(config=None):
    """根据 auth_mode 创建 MCP transport"""
    if config is None:
        config = load_config()

    if config.get("auth_mode") == "iam":
        from botocore.auth import SigV4Auth
        from botocore.awsrequest import AWSRequest
        import botocore.session
        sess = botocore.session.get_session()
        creds = sess.get_credentials()
        req = AWSRequest(method="POST", url=config["gateway_url"], data="")
        SigV4Auth(creds, "bedrock-agentcore", config["region"]).add_auth(req)
        headers = dict(req.headers)
    else:
        client = GatewayClient(region_name=config["region"])
        token = client.get_access_token_for_cognito(config["client_info"])
        headers = {"Authorization": f"Bearer {token}"}

    return lambda: streamablehttp_client(config["gateway_url"], headers=headers)


def create_mcp_client(config=None):
    """创建已认证的 MCPClient"""
    return MCPClient(create_mcp_transport(config))
