#!/usr/bin/env bash
# 演示环境一键操作
#
#   ./scripts/demo.sh up       起应用（backend + web），只在本机可用
#   ./scripts/demo.sh tunnel   起公网隧道并打印访问地址
#   ./scripts/demo.sh url      只打印当前隧道地址
#   ./scripts/demo.sh check    跑一遍端到端自检（健康/登录/流式对话）
#   ./scripts/demo.sh status   看容器状态
#   ./scripts/demo.sh down     停应用（不动中间件）
#
# ⚠️ down 只停 backend / web / tunnel 三个应用容器。
# 中间件（PG/ES/Neo4j/Mongo/Redis/MQ/RustFS）属于主 compose，
# 这里用独立 project 名隔离，绝不会被误删。

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

COMPOSE="docker compose -f docker-compose.demo.yml"
LOCAL_URL="http://127.0.0.1:8080"
DEMO_USER="${DEMO_USER:-demo}"
DEMO_PASS="${DEMO_PASS:-MyRag@Demo2026}"

get_tunnel_url() {
    docker logs myrag_tunnel 2>&1 \
        | grep -oE 'https://[a-z0-9-]+\.trycloudflare\.com' \
        | head -1 || true
}

wait_health() {
    printf '等待服务就绪'
    for _ in $(seq 1 40); do
        if curl -fsS --noproxy '*' "$LOCAL_URL/api/v1/health" >/dev/null 2>&1; then
            echo " ✓"
            return 0
        fi
        printf '.'
        sleep 2
    done
    echo " ✗ 超时"
    echo "看日志：docker logs myrag_demo_backend --tail 50"
    return 1
}

cmd_up() {
    $COMPOSE up -d
    wait_health
    echo "本机访问：$LOCAL_URL"
    echo "演示账号：$DEMO_USER / $DEMO_PASS"
}

cmd_tunnel() {
    $COMPOSE --profile tunnel up -d tunnel
    printf '等待隧道分配域名'
    local url=""
    for _ in $(seq 1 30); do
        url="$(get_tunnel_url)"
        [[ -n "$url" ]] && break
        printf '.'
        sleep 2
    done
    echo ""
    if [[ -z "$url" ]]; then
        echo "✗ 没拿到域名，看日志：docker logs myrag_tunnel --tail 30"
        return 1
    fi
    echo "公网地址：$url"
    echo "演示账号：$DEMO_USER / $DEMO_PASS"
    echo ""
    echo "⚠️ 这个地址会随隧道重启而变化（quick tunnel 不固定域名）。"
    echo "   演示前重新跑一次本命令拿最新地址即可。"
}

cmd_url() {
    local url
    url="$(get_tunnel_url)"
    if [[ -z "$url" ]]; then
        echo "隧道未运行。先执行：./scripts/demo.sh tunnel"
        return 1
    fi
    echo "$url"
}

cmd_check() {
    local base="${1:-$LOCAL_URL}"
    echo "自检目标：$base"

    local health
    health="$(curl -fsS --noproxy '*' "$base/api/v1/health" --max-time 20)"
    echo "1. 健康检查  $health"

    local token
    token="$(curl -fsS --noproxy '*' -X POST "$base/api/v1/auth/login" \
        -H 'Content-Type: application/json' \
        -d "{\"username\":\"$DEMO_USER\",\"password\":\"$DEMO_PASS\"}" \
        --max-time 20 | python3 -c 'import sys,json;print(json.load(sys.stdin)["accessToken"])')"
    echo "2. 登录成功  token 长度 ${#token}"

    local reg
    reg="$(curl -s -o /dev/null -w '%{http_code}' --noproxy '*' -X POST "$base/api/v1/auth/register" \
        -H 'Content-Type: application/json' \
        -d '{"username":"__probe__","password":"123456"}' --max-time 20)"
    if [[ "$reg" == "403" ]]; then
        echo "3. 注册已关闭 ✓ (403)"
    else
        echo "3. ⚠️ 注册返回 $reg，预期 403 —— 检查 ALLOW_REGISTRATION"
    fi

    echo -n "4. 流式对话  "
    BASE="$base" TOKEN="$token" python3 - <<'PY'
import json, os, time, urllib.request

url, token = os.environ["BASE"], os.environ["TOKEN"]
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
body = json.dumps({
    "messages": [{"id": "1", "role": "user", "parts": [{"type": "text", "text": "私车公用怎么报销"}]}],
    "topK": 5,
}).encode()
req = urllib.request.Request(
    f"{url}/api/v1/ai/chat/stream", data=body,
    headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
)
t0 = time.monotonic()
first_text = None
chars = 0
sources = 0
with opener.open(req, timeout=180) as resp:
    for raw in resp:
        line = raw.decode("utf-8", "replace").strip()
        if not line.startswith("data:"):
            continue
        p = line[5:].strip()
        if p in ("", "[DONE]"):
            continue
        try:
            ev = json.loads(p)
        except json.JSONDecodeError:
            continue
        t = ev.get("type")
        if t == "text-delta":
            if first_text is None:
                first_text = time.monotonic() - t0
            chars += len(ev.get("delta", ""))
        elif t == "data-sources":
            d = ev.get("data")
            sources = len(d) if isinstance(d, list) else 0

if chars == 0:
    print("✗ 没有收到回答正文（检查 DEEPSEEK/LLM_API_KEY）")
    raise SystemExit(1)
print(f"✓ 首字 {first_text*1000:.0f}ms · 正文 {chars} 字 · 来源 {sources} 条")

t0 = time.monotonic()
try:
    opener.open(f"{url}/api/v1/health", timeout=10)
    print(f"5. 二次响应  {(time.monotonic()-t0)*1000:.0f}ms（热态）")
except Exception as e:
    print(f"5. ⚠️ {e}")
PY
}

cmd_status() {
    docker ps --filter "name=myrag" --format "table {{.Names}}\t{{.Status}}"
    local url
    url="$(get_tunnel_url)"
    [[ -n "$url" ]] && echo "隧道地址：$url"
}

cmd_down() {
    $COMPOSE --profile tunnel down
    echo "已停止 backend / web / tunnel（中间件未动）"
}

case "${1:-}" in
    up)     cmd_up ;;
    tunnel) cmd_tunnel ;;
    url)    cmd_url ;;
    check)  cmd_check "${2:-$LOCAL_URL}" ;;
    status) cmd_status ;;
    down)   cmd_down ;;
    *)
        sed -n '2,16p' "$0" | sed 's/^# \{0,1\}//'
        exit 1
        ;;
esac
