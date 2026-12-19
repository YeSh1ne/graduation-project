"""向本地后端发送一次带 JWT 的 RAG SSE 对话请求。

默认使用 demo / demo-password：先尝试登录，账号不存在时自动注册。
也可以直接传入已有的 --token。
"""

from __future__ import annotations

import argparse
import sys

import httpx


SCENES = ("BUSINESS_INFO", "CUSTOMER_SERVICE", "AUTO")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--username", default="demo")
    parser.add_argument("--password", default="demo-password")
    parser.add_argument("--token", default=None, help="直接使用已有 JWT，跳过登录")
    parser.add_argument("--scene", choices=SCENES, default="BUSINESS_INFO")
    parser.add_argument("--question", default="最近人工智能行业有哪些重要融资事件？")
    parser.add_argument("--conversation-id", type=int, default=None)
    args = parser.parse_args()

    base_url = args.base_url.rstrip("/")
    url = f"{base_url}/api/v1/chat/stream"
    payload = {
        "conversation_id": args.conversation_id,
        "scene": args.scene,
        "message": args.question,
        "workflow_id": None,
        "client_request_id": None,
    }
    timeout = httpx.Timeout(connect=10.0, read=None, write=30.0, pool=10.0)

    with httpx.Client(timeout=timeout) as client:
        token = args.token or _login_or_register(
            client,
            base_url,
            args.username,
            args.password,
        )
        with client.stream(
            "POST",
            url,
            json=payload,
            headers={"Authorization": f"Bearer {token}"},
        ) as response:
            content_type = response.headers.get("content-type", "")
            print(f"HTTP {response.status_code} {content_type}", file=sys.stderr)
            if "text/event-stream" not in content_type:
                print(response.text)
                return 0 if response.status_code < 400 else 1

            for line in response.iter_lines():
                if line:
                    print(line)

    return 0


def _login_or_register(
    client: httpx.Client,
    base_url: str,
    username: str,
    password: str,
) -> str:
    login_url = f"{base_url}/api/v1/auth/login"
    credentials = {"username": username, "password": password}

    response = client.post(login_url, json=credentials)
    if response.status_code == 200:
        return _extract_token(response)

    register_url = f"{base_url}/api/v1/auth/register"
    register_response = client.post(register_url, json=credentials)
    if register_response.status_code == 201:
        response = client.post(login_url, json=credentials)
        if response.status_code == 200:
            return _extract_token(response)

    print(
        "登录失败，自动注册也未成功。若用户名已存在，请检查 --username/--password：",
        file=sys.stderr,
    )
    print(register_response.text, file=sys.stderr)
    print(response.text, file=sys.stderr)
    raise SystemExit(1)


def _extract_token(response: httpx.Response) -> str:
    body = response.json()
    data = body.get("data") or {}
    token = data.get("access_token")
    if not token:
        print(f"登录响应缺少 access_token：{response.text}", file=sys.stderr)
        raise SystemExit(1)
    return token


if __name__ == "__main__":
    raise SystemExit(main())
