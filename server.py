import argparse
import json
import os
import sys
import time
import uuid

from flask import Flask, Response, jsonify, request, stream_with_context

from main import KugouAIClient

DEFAULT_MODEL = "kugou-ai"


def content_to_text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for part in content:
            if isinstance(part, dict) and part.get("type") in ("text", "input_text", None):
                text = part.get("text")
                if isinstance(text, str):
                    parts.append(text)
            elif isinstance(part, str):
                parts.append(part)
        return "".join(parts)
    return "" if content is None else str(content)


def extract_prompt(messages):
    system_parts = []
    last_user_idx = None
    for idx, msg in enumerate(messages):
        if not isinstance(msg, dict):
            continue
        role = msg.get("role")
        if role == "system":
            text = content_to_text(msg.get("content")).strip()
            if text:
                system_parts.append(text)
        elif role == "user":
            last_user_idx = idx

    if last_user_idx is None:
        return None, None, None

    user_text = content_to_text(messages[last_user_idx].get("content")).strip()
    system_text = "\n\n".join(system_parts)
    query = f"{system_text}\n\n{user_text}" if system_text else user_text

    now = int(time.time())
    history = []
    for offset, msg in enumerate(messages[:last_user_idx]):
        if not isinstance(msg, dict):
            continue
        role = msg.get("role")
        if role not in ("user", "assistant"):
            continue
        history.append(
            {
                "role": role,
                "content": content_to_text(msg.get("content")),
                "time": int(msg.get("time") or (now - (last_user_idx - offset) * 2)),
            }
        )
    return query, history, last_user_idx


def error_payload(message: str, err_type: str = "server_error", code=None) -> dict:
    return {
        "error": {
            "message": message,
            "type": err_type,
            "code": code,
        }
    }


def estimate_tokens(text: str) -> int:
    return max(1, len(text) // 2) if text else 0


def create_app(client: KugouAIClient = None, api_key: str = None) -> Flask:
    app = Flask(__name__)
    if client is None:
        client = KugouAIClient()
        client.load_session()
    resolved_key = api_key if api_key is not None else os.environ.get("KUGOU_API_KEY", "")

    @app.before_request
    def check_auth():
        if request.path == "/health" or not resolved_key:
            return None
        auth = request.headers.get("Authorization", "")
        if auth != f"Bearer {resolved_key}":
            return (
                jsonify(error_payload("Invalid API key", "invalid_request_error", "invalid_api_key")),
                401,
            )
        return None

    @app.get("/health")
    def health():
        token = getattr(client, "token", "")
        userid = getattr(client, "userid", "")
        token = token if isinstance(token, str) else ""
        userid = userid if isinstance(userid, str) else ""
        return jsonify(
            {
                "status": "ok",
                "logged_in": bool(token and userid),
                "userid": userid or None,
            }
        )

    @app.get("/v1/models")
    def list_models():
        return jsonify(
            {
                "object": "list",
                "data": [
                    {
                        "id": DEFAULT_MODEL,
                        "object": "model",
                        "created": 1704067200,
                        "owned_by": "kugou",
                    }
                ],
            }
        )

    @app.post("/v1/chat/completions")
    def chat_completions():
        body = request.get_json(silent=True)
        if not isinstance(body, dict):
            return (
                jsonify(error_payload("Request body must be JSON", "invalid_request_error")),
                400,
            )
        messages = body.get("messages")
        if not isinstance(messages, list) or not messages:
            return (
                jsonify(error_payload("`messages` must be a non-empty array", "invalid_request_error")),
                400,
            )

        query, history, _ = extract_prompt(messages)
        if query is None or not query.strip():
            return (
                jsonify(error_payload("`messages` must contain a non-empty user message", "invalid_request_error")),
                400,
            )

        model = body.get("model") or DEFAULT_MODEL
        session_id = str(
            body.get("session_id")
            or request.headers.get("X-Session-ID")
            or ""
        )
        is_stream = bool(body.get("stream", False))
        completion_id = f"chatcmpl-{uuid.uuid4().hex[:24]}"
        created = int(time.time())

        if not is_stream:
            try:
                text = "".join(
                    client.chat_stream(query, history=history, session_id=session_id)
                )
            except Exception as exc:
                return jsonify(error_payload(str(exc), "upstream_error")), 502
            return jsonify(
                {
                    "id": completion_id,
                    "object": "chat.completion",
                    "created": created,
                    "model": model,
                    "choices": [
                        {
                            "index": 0,
                            "message": {"role": "assistant", "content": text},
                            "finish_reason": "stop",
                        }
                    ],
                    "usage": {
                        "prompt_tokens": estimate_tokens(query),
                        "completion_tokens": estimate_tokens(text),
                        "total_tokens": estimate_tokens(query) + estimate_tokens(text),
                    },
                }
            )

        def sse_chunk(delta: dict, finish_reason=None) -> str:
            payload = {
                "id": completion_id,
                "object": "chat.completion.chunk",
                "created": created,
                "model": model,
                "choices": [{"index": 0, "delta": delta, "finish_reason": finish_reason}],
            }
            return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"

        @stream_with_context
        def generate():
            yield sse_chunk({"role": "assistant", "content": ""})
            try:
                for delta in client.chat_stream(
                    query, history=history, session_id=session_id
                ):
                    if delta:
                        yield sse_chunk({"content": delta})
            except Exception as exc:
                yield f"data: {json.dumps(error_payload(str(exc), 'upstream_error'), ensure_ascii=False)}\n\n"
                yield "data: [DONE]\n\n"
                return
            yield sse_chunk({}, "stop")
            yield "data: [DONE]\n\n"

        return Response(
            generate(),
            mimetype="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    @app.errorhandler(404)
    def not_found(_):
        return jsonify(error_payload("Not found", "invalid_request_error", 404)), 404

    return app


def main():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(description="酷狗 AI OpenAI 兼容 API 服务")
    parser.add_argument("--host", default=os.environ.get("HOST", "0.0.0.0"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8000")))
    parser.add_argument("--api-key", default=os.environ.get("KUGOU_API_KEY", ""))
    parser.add_argument("--login", action="store_true", help="启动前先扫码登录")
    args = parser.parse_args()

    client = KugouAIClient()
    if args.login or not client.load_session():
        client.qr_login()

    app = create_app(client=client, api_key=args.api_key)
    print(
        f"OpenAI 兼容接口已启动: http://{args.host}:{args.port}/v1 "
        f"(模型: {DEFAULT_MODEL}, 鉴权: {'已启用' if args.api_key else '未启用'})"
    )
    app.run(host=args.host, port=args.port, threaded=True)


if __name__ == "__main__":
    main()
