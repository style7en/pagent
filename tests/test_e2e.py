# -*- coding: utf-8 -*-
"""pagent 端到端测试：用本地伪 OpenAI 服务跑完整 CLI，另有可选真实接口冒烟。"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGENT = os.path.join(ROOT, "pagent.py")


class _Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length)
        try:
            body = json.loads(raw.decode("utf-8"))
        except ValueError:
            body = None
        self.server.requests.append({"path": self.path, "body": body,
                                     "headers": dict(self.headers)})
        if self.path != "/v1/chat/completions" or not self.server.responses:
            self._send_json(404, {"error": {"message": "not found"}})
            return
        spec = self.server.responses.pop(0)
        status = spec.get("status", 200)
        if spec.get("stream"):
            events = list(spec.get("events") or [])
            events.append("[DONE]")
            header = "HTTP/1.0 %d OK\r\nContent-Type: text/event-stream\r\n\r\n" % status
            payload = header
            for ev in events:
                data = ev if isinstance(ev, str) else json.dumps(ev, ensure_ascii=False)
                payload += "data: %s\n\n" % data
            self.wfile.write(payload.encode("utf-8"))
            self.wfile.flush()
        else:
            self._send_json(status, spec.get("body", {}))

    def _send_json(self, status, body):
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, fmt, *args):
        pass


class FakeApi(object):
    def __init__(self, *responses):
        self.httpd = HTTPServer(("127.0.0.1", 0), _Handler)
        self.httpd.requests = []
        self.httpd.responses = list(responses)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(
            target=lambda: self.httpd.serve_forever(poll_interval=0.05))
        self.thread.daemon = True
        self.thread.start()

    @property
    def base_url(self):
        return "http://127.0.0.1:%d/v1" % self.port

    @property
    def requests(self):
        return self.httpd.requests

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.httpd.shutdown()
        self.thread.join(timeout=5)
        self.httpd.server_close()


def _reply(content="", tool_calls=None, finish_reason="stop", reasoning=None):
    message = {"role": "assistant", "content": content}
    if reasoning is not None:
        message["reasoning_content"] = reasoning
    if tool_calls:
        message["tool_calls"] = tool_calls
    return {"status": 200, "body": {
        "choices": [{"message": message, "finish_reason": finish_reason}]}}


def _stream(content_pieces=(), tool_events=(), finish_reason="stop", reasoning=None):
    events = []
    if reasoning is not None:
        events.append({"choices": [{"delta": {"reasoning_content": reasoning}}]})
    for piece in content_pieces:
        events.append({"choices": [{"delta": {"content": piece}}]})
    events.extend(tool_events)
    events.append({"choices": [{"delta": {}, "finish_reason": finish_reason}]})
    return {"status": 200, "stream": True, "events": events}


def _run_cli(base_url, workdir, home, args, stdin_text="", env_extra=None, timeout=30):
    env = os.environ.copy()
    env.update({
        "PAGENT_BASE_URL": base_url,
        "PAGENT_API_KEY": "test-key",
        "PAGENT_MODEL": "fake-model",
        "PAGENT_OUTPUT_DIR": os.path.join(home, "outputs"),
        "HOME": home,
        "USERPROFILE": home,
        "PYTHONIOENCODING": "utf-8",
    })
    if env_extra:
        env.update(env_extra)
    cmd = [sys.executable, PAGENT, "--workdir", workdir] + list(args)
    p = subprocess.run(cmd, input=stdin_text.encode("utf-8"),
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                       env=env, timeout=timeout)
    return (p.returncode, p.stdout.decode("utf-8", "replace"),
            p.stderr.decode("utf-8", "replace"))


class E2ECase(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="pagent-e2e-")
        self.work = os.path.join(self.root, "work")
        self.home = os.path.join(self.root, "home")
        os.makedirs(self.work)
        os.makedirs(self.home)

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def run_cli(self, base_url, args, stdin_text=""):
        return _run_cli(base_url, self.work, self.home, args, stdin_text)

    def test_non_stream_tool_call_writes_file(self):
        args = json.dumps({"path": "hello.txt", "content": "你好\n"},
                          ensure_ascii=False)
        server = FakeApi(
            _reply(tool_calls=[{"id": "call_1", "type": "function",
                                "function": {"name": "write_file", "arguments": args}}],
                   finish_reason="tool_calls"),
            _reply(content="已完成写入。"),
        )
        with server:
            rc, out, err = self.run_cli(server.base_url, ["--no-stream"], "创建 hello.txt")
        self.assertEqual(rc, 0, err)
        self.assertIn("已完成写入", out)
        self.assertIn("→ write_file", out)
        with open(os.path.join(self.work, "hello.txt"), encoding="utf-8") as f:
            self.assertEqual(f.read(), "你好\n")
        self.assertEqual(len(server.requests), 2)
        first = server.requests[0]
        self.assertEqual(first["path"], "/v1/chat/completions")
        body = first["body"]
        self.assertEqual(body["model"], "fake-model")
        self.assertIn("tools", body)
        self.assertEqual(body["messages"][0]["role"], "system")
        user_text = body["messages"][1]["content"]
        self.assertIn("<environment>", user_text)
        self.assertIn("cwd: " + self.work, user_text)
        second = server.requests[1]["body"]["messages"]
        assistant = [m for m in second if m["role"] == "assistant"][-1]
        self.assertEqual(assistant["tool_calls"][0]["id"], "call_1")
        tool_msg = [m for m in second if m["role"] == "tool"][-1]
        self.assertEqual(tool_msg["tool_call_id"], "call_1")
        self.assertIn("已写入", tool_msg["content"])

    def test_stream_table_and_split_tool_arguments(self):
        tool_events = [
            {"choices": [{"delta": {"tool_calls": [{
                "index": 0, "id": "call_s", "type": "function",
                "function": {"name": "write_file",
                             "arguments": "{\"path\": \"stream.txt\", "}}]}}]},
            {"choices": [{"delta": {"tool_calls": [{
                "index": 0,
                "function": {"arguments": "\"content\": \"ok\"}"}}]}}]},
        ]
        server = FakeApi(
            _stream(content_pieces=("| 工具 | 用途 |\n|---", "---|---\n| shell | 执行",
                                    "命令 |\n"),
                    tool_events=tool_events, finish_reason="tool_calls",
                    reasoning="略想"),
            _stream(content_pieces=("完成",), finish_reason="stop"),
        )
        with server:
            rc, out, err = self.run_cli(server.base_url, ["--stream"], "看表格并写文件")
        self.assertEqual(rc, 0, err)
        self.assertIn("┌", out)
        self.assertIn("│ 工具", out)
        self.assertIn("完成", out)
        self.assertIn("略想", out)
        self.assertNotIn("|---", out)
        with open(os.path.join(self.work, "stream.txt"), encoding="utf-8") as f:
            self.assertEqual(f.read(), "ok")
        second = server.requests[1]["body"]["messages"]
        assistant = [m for m in second if m["role"] == "assistant"][-1]
        self.assertNotIn("略想", assistant["content"])
        self.assertEqual(assistant["tool_calls"][0]["id"], "call_s")
        self.assertEqual(assistant["tool_calls"][0]["function"]["name"], "write_file")
        self.assertEqual(json.loads(assistant["tool_calls"][0]["function"]["arguments"]),
                         {"path": "stream.txt", "content": "ok"})

    def test_retry_500_then_success_and_401_no_retry(self):
        server = FakeApi({"status": 500, "body": {"error": "upstream down"}},
                         _reply(content="重试成功"))
        with server:
            rc, out, err = self.run_cli(server.base_url,
                                        ["--no-stream", "--no-tools"], "hi")
        self.assertEqual(rc, 0, err)
        self.assertIn("重试成功", out)
        self.assertIn("第 1 次失败", err)
        self.assertEqual(len(server.requests), 2)

        server = FakeApi({"status": 401, "body": {"error": "bad api key"}})
        with server:
            rc, out, err = self.run_cli(server.base_url,
                                        ["--no-stream", "--no-tools"], "hi")
        self.assertEqual(rc, 1)
        self.assertIn("鉴权失败", err)
        self.assertEqual(len(server.requests), 1)

    def test_noninteractive_dangerous_command_is_denied(self):
        victim = os.path.join(self.work, "victim.txt")
        with open(victim, "w", encoding="utf-8") as f:
            f.write("keep\n")
        shell_args = json.dumps({"command": "rm -rf victim.txt"})
        server = FakeApi(
            _reply(tool_calls=[{"id": "call_rm", "type": "function",
                                "function": {"name": "shell", "arguments": shell_args}}],
                   finish_reason="tool_calls"),
            _reply(content="已停止。"),
        )
        with server:
            rc, out, err = self.run_cli(server.base_url, ["--no-stream"], "删除 victim.txt")
        self.assertEqual(rc, 0, err)
        self.assertTrue(os.path.exists(victim))
        self.assertIn("拒绝执行", out)
        self.assertEqual(len(server.requests), 2)
        tool_msg = [m for m in server.requests[1]["body"]["messages"]
                    if m["role"] == "tool"][-1]
        self.assertIn("用户拒绝", tool_msg["content"])

    def test_empty_stdin_exits_2_without_request(self):
        server = FakeApi(_reply(content="should not be called"))
        with server:
            rc, out, err = self.run_cli(server.base_url, ["--no-stream"], "   \n")
        self.assertEqual(rc, 2)
        self.assertIn("stdin 为空", err)
        self.assertEqual(len(server.requests), 0)


@unittest.skipUnless(os.environ.get("PAGENT_E2E_LIVE") == "1",
                     "设置 PAGENT_E2E_LIVE=1 并提供 PAGENT_E2E_BASE_URL/API_KEY/MODEL 后运行")
class LiveApiTest(unittest.TestCase):
    def test_live_non_stream_chat(self):
        base = os.environ.get("PAGENT_E2E_BASE_URL", "")
        key = os.environ.get("PAGENT_E2E_API_KEY", "")
        model = os.environ.get("PAGENT_E2E_MODEL", "")
        if not (base and key and model):
            self.skipTest("缺少 PAGENT_E2E_BASE_URL / PAGENT_E2E_API_KEY / PAGENT_E2E_MODEL")
        root = tempfile.mkdtemp(prefix="pagent-live-")
        try:
            work = os.path.join(root, "work")
            home = os.path.join(root, "home")
            os.makedirs(work)
            os.makedirs(home)
            env = {"PAGENT_BASE_URL": base, "PAGENT_API_KEY": key, "PAGENT_MODEL": model}
            rc, out, err = _run_cli(base, work, home,
                                    ["--no-stream", "--no-tools", "--max-output", "2048"],
                                    "请只回复 OK 两个字母，不要解释", env_extra=env, timeout=120)
            self.assertEqual(rc, 0, err)
            self.assertIn("OK", out.upper())
            self.assertNotIn("[API 错误]", err)
        finally:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
