from io import BytesIO
import json
from pathlib import Path
import tempfile
import unittest

from prototype.computed_facts import compute_facts
from prototype.desktop_integrations import (
    EVENTS,
    PROTOCOLS,
    TOOLS,
    emit_event,
    hook_log,
    https_address,
    run_client,
    serve,
)
from prototype.desktop_settings_store import save_entry, save_settings
from prototype.json_values import transport_numbers


class DesktopIntegrationTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def test_stdio_subprocess_returns_engine_result(self):
        tools = run_client(self.folder, "tools/list")["tools"]
        self.assertEqual({item["name"] for item in tools}, set(TOOLS))
        source = Path(__file__).resolve().parents[1] / "data/sample.json"
        document = json.loads(source.read_text(encoding="utf-8"))
        result = run_client(
            self.folder,
            "tools/call",
            {"name": "lunheng_compute_facts", "arguments": {"input": document}},
        )
        self.assertEqual(
            result["structuredContent"], transport_numbers(compute_facts(document))
        )
        self.assertEqual(
            json.loads(result["content"][0]["text"]), result["structuredContent"]
        )

    def test_server_enforces_permission_after_handshake(self):
        save_settings(self.folder, {"tools_enabled": False})
        messages = [
            {
                "id": 1,
                "method": "initialize",
                "params": {
                    "capabilities": {},
                    "clientInfo": {"name": "test", "version": "1"},
                    "protocolVersion": PROTOCOLS[0],
                },
            },
            {"method": "notifications/initialized"},
            {"id": 2, "method": "tools/list"},
            {
                "id": 3,
                "method": "tools/call",
                "params": {"name": "lunheng_compute_facts", "arguments": {"input": {}}},
            },
        ]
        wire = b"".join(
            json.dumps({"jsonrpc": "2.0", **m}).encode() + b"\n" for m in messages
        )
        sink = BytesIO()
        serve(self.folder, BytesIO(wire), sink)
        answers = [json.loads(line) for line in sink.getvalue().splitlines()]
        self.assertEqual([a["id"] for a in answers], [1, 2, 3])
        self.assertEqual(answers[1]["error"]["code"], -32001)
        self.assertTrue(answers[2]["result"]["isError"])
        self.assertIn("权限", answers[2]["result"]["content"][0]["text"])

    def test_only_matching_event_is_recorded(self):
        save_entry(
            self.folder,
            "hook",
            "初稿提示",
            json.dumps({"event": "review.completed", "message": "请核对来源"}),
        )
        save_entry(self.folder, "hook", "旧版说明", "历史外部宿主说明")
        save_entry(self.folder, "hook", "格式错误", '{"event":[],"message":"ignore"}')
        self.assertEqual(emit_event(self.folder, "export.completed"), [])
        self.assertEqual(emit_event(self.folder, "review.completed"), ["请核对来源"])
        self.assertEqual(
            hook_log(self.folder)[0][1:], ("review.completed", "初稿提示", "请核对来源")
        )
        self.assertIn("assistant.replied", EVENTS)

    def test_browser_uses_only_explicit_https_addresses(self):
        self.assertEqual(
            https_address(" https://example.com/path?q=demo "),
            "https://example.com/path?q=demo",
        )
        for bad in (
            "file:///test",
            "http://example.com",
            "https://user:pass@example.com",
            "https://example.com:bad",
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                https_address(bad)
