import json

"""报表查询 HTTP API - 通过 API Gateway 暴露为 REST 接口"""

REPORTS = {
    "2026-03": {"total_users": 156, "active_users": 132, "api_calls": 45230},
    "2026-02": {"total_users": 148, "active_users": 125, "api_calls": 41500},
}

def lambda_handler(event, context):
    """处理 API Gateway 代理请求"""
    path = event.get("path", "") or event.get("rawPath", "")
    params = event.get("queryStringParameters") or {}

    if path.endswith("/report"):
        month = params.get("month", "2026-03")
        report = REPORTS.get(month)
        if report:
            return {"statusCode": 200, "body": json.dumps({"month": month, **report})}
        return {"statusCode": 404, "body": json.dumps({"error": f"No report for {month}"})}

    if path.endswith("/trend"):
        trend = [{"month": m, **d} for m, d in sorted(REPORTS.items())]
        return {"statusCode": 200, "body": json.dumps({"trend": trend})}

    return {"statusCode": 400, "body": json.dumps({"error": "Unknown path", "path": path})}
