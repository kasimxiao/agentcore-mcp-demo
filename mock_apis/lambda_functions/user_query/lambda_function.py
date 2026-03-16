import json

"""用户查询 HTTP API - 通过 API Gateway 暴露为 REST 接口"""

USERS = {
    "u001": {"name": "Alice", "role": "admin", "status": "active"},
    "u002": {"name": "Bob", "role": "developer", "status": "active"},
    "u003": {"name": "Charlie", "role": "viewer", "status": "inactive"},
}

def lambda_handler(event, context):
    """处理 API Gateway 代理请求"""
    path = event.get("path", "") or event.get("rawPath", "")
    params = event.get("queryStringParameters") or {}

    if path.endswith("/user"):
        uid = params.get("user_id", "")
        user = USERS.get(uid)
        if user:
            return {"statusCode": 200, "body": json.dumps({"user_id": uid, **user})}
        return {"statusCode": 404, "body": json.dumps({"error": f"User {uid} not found"})}

    if path.endswith("/users"):
        return {"statusCode": 200, "body": json.dumps({"users": [{"id": k, **v} for k, v in USERS.items()]})}

    return {"statusCode": 400, "body": json.dumps({"error": "Unknown path", "path": path})}
