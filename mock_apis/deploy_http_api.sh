#!/bin/bash
# Step 1: 部署 Lambda + API Gateway，生成真实可调用的 HTTP URL
#
# 架构: 每个 Lambda 对应一个独立的 API Gateway endpoint
#   API 1 (user-api):   /user, /users     → mcp-demo-user-query Lambda
#   API 2 (report-api): /report, /trend   → mcp-demo-report-query Lambda
#
# 新增接口时只需: 1) 加 Lambda  2) 复制 deploy_one_api 调用  3) 加路由
#
# Usage: ./deploy_http_api.sh [REGION]
set -e

REGION="${1:-us-east-1}"
ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)
ROLE_NAME="agentcore-mcp-demo-lambda-role"
ROLE_ARN="arn:aws:iam::${ACCOUNT_ID}:role/${ROLE_NAME}"

echo "🚀 Step 1: 部署 HTTP API (Lambda + API Gateway)"
echo "   Region: ${REGION}  Account: ${ACCOUNT_ID}"

# --- IAM Role ---
echo -e "\n📋 1.1 创建 Lambda 执行角色..."
aws iam create-role --role-name "${ROLE_NAME}" \
    --assume-role-policy-document '{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Service":"lambda.amazonaws.com"},"Action":"sts:AssumeRole"}]}' \
    2>/dev/null || echo "   角色已存在"
aws iam attach-role-policy --role-name "${ROLE_NAME}" \
    --policy-arn arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole 2>/dev/null || true
echo "   ⏳ 等待 IAM 生效 (10s)..." && sleep 10

# --- 部署 Lambda ---
deploy_lambda() {
    local NAME=$1 DIR=$2
    echo "   📦 部署 Lambda: ${NAME}..."
    cd lambda_functions/${DIR} && zip -j /tmp/${NAME}.zip lambda_function.py && cd ../..
    aws lambda create-function --function-name ${NAME} --runtime python3.12 \
        --role "${ROLE_ARN}" --handler lambda_function.lambda_handler \
        --zip-file fileb:///tmp/${NAME}.zip --timeout 30 --region "${REGION}" 2>/dev/null || \
    aws lambda update-function-code --function-name ${NAME} \
        --zip-file fileb:///tmp/${NAME}.zip --region "${REGION}" > /dev/null
    echo "   ✅ ${NAME}"
}

echo -e "\n📋 1.2 部署 Lambda 函数..."
deploy_lambda "mcp-demo-user-query" "user_query"
deploy_lambda "mcp-demo-report-query" "report_query"

# --- 为一个 Lambda 创建独立的 API Gateway + 路由 ---
# 用法: deploy_one_api <api_name> <lambda_function_name> <route1> [route2] ...
# 返回: API_URL 写入全局变量 LAST_API_URL, LAST_API_ID
deploy_one_api() {
    local API_NAME=$1 FN_NAME=$2
    shift 2
    local ROUTES=("$@")

    echo -e "\n📋 创建 API Gateway: ${API_NAME} → ${FN_NAME}"

    # 检查已存在
    local API_ID=$(aws apigatewayv2 get-apis --region "${REGION}" \
        --query "Items[?Name=='${API_NAME}'].ApiId" --output text 2>/dev/null)

    if [ -z "${API_ID}" ] || [ "${API_ID}" = "None" ]; then
        API_ID=$(aws apigatewayv2 create-api \
            --name "${API_NAME}" --protocol-type HTTP \
            --region "${REGION}" --query 'ApiId' --output text)
        echo "   ✅ API 创建: ${API_ID}"
    else
        echo "   API 已存在: ${API_ID}"
    fi

    # Lambda ARN + 集成
    local LAMBDA_ARN=$(aws lambda get-function --function-name "${FN_NAME}" \
        --region "${REGION}" --query 'Configuration.FunctionArn' --output text)

    local INT_ID=$(aws apigatewayv2 create-integration \
        --api-id "${API_ID}" --integration-type AWS_PROXY \
        --integration-uri "${LAMBDA_ARN}" --payload-format-version "2.0" \
        --region "${REGION}" --query 'IntegrationId' --output text)

    # 创建路由
    for ROUTE in "${ROUTES[@]}"; do
        aws apigatewayv2 create-route \
            --api-id "${API_ID}" --route-key "GET ${ROUTE}" \
            --target "integrations/${INT_ID}" \
            --region "${REGION}" > /dev/null 2>&1 || true
    done
    echo "   ✅ 路由: ${ROUTES[*]}"

    # 授权
    aws lambda add-permission \
        --function-name "${FN_NAME}" \
        --statement-id "apigateway-${API_ID}" \
        --action lambda:InvokeFunction \
        --principal apigateway.amazonaws.com \
        --source-arn "arn:aws:execute-api:${REGION}:${ACCOUNT_ID}:${API_ID}/*" \
        --region "${REGION}" > /dev/null 2>&1 || true

    # Stage
    aws apigatewayv2 create-stage \
        --api-id "${API_ID}" --stage-name '$default' --auto-deploy \
        --region "${REGION}" > /dev/null 2>&1 || true

    LAST_API_ID="${API_ID}"
    LAST_API_URL="https://${API_ID}.execute-api.${REGION}.amazonaws.com"
}

# ===== 部署两个独立的 API Gateway =====
echo -e "\n📋 1.3 创建 API Gateway (每个 Lambda 一个独立 endpoint)..."

deploy_one_api "mcp-demo-user-api" "mcp-demo-user-query" "/user" "/users"
USER_API_ID="${LAST_API_ID}"
USER_API_URL="${LAST_API_URL}"

deploy_one_api "mcp-demo-report-api" "mcp-demo-report-query" "/report" "/trend"
REPORT_API_ID="${LAST_API_ID}"
REPORT_API_URL="${LAST_API_URL}"

# 输出到项目根目录
PROJECT_ROOT="$(cd "$(dirname "$0")/.." && pwd)"

cat > "${PROJECT_ROOT}/api_config.json" << EOF
{
  "region": "${REGION}",
  "account_id": "${ACCOUNT_ID}",
  "apis": {
    "user_api": {
      "api_id": "${USER_API_ID}",
      "api_url": "${USER_API_URL}",
      "lambda": "mcp-demo-user-query",
      "endpoints": {
        "get_user": "${USER_API_URL}/user?user_id={user_id}",
        "list_users": "${USER_API_URL}/users"
      }
    },
    "report_api": {
      "api_id": "${REPORT_API_ID}",
      "api_url": "${REPORT_API_URL}",
      "lambda": "mcp-demo-report-query",
      "endpoints": {
        "get_report": "${REPORT_API_URL}/report?month={month}",
        "get_trend": "${REPORT_API_URL}/trend"
      }
    }
  }
}
EOF

echo ""
echo "============================================================"
echo "✅ HTTP API 部署完成! (2 个独立 endpoint)"
echo ""
echo "   📌 User API:   ${USER_API_URL}"
echo "   curl '${USER_API_URL}/user?user_id=u001'"
echo "   curl '${USER_API_URL}/users'"
echo ""
echo "   📌 Report API: ${REPORT_API_URL}"
echo "   curl '${REPORT_API_URL}/report?month=2026-03'"
echo "   curl '${REPORT_API_URL}/trend'"
echo ""
echo "   配置已保存: api_config.json"
echo "   下一步: python setup_gateway.py"
echo "============================================================"
