"""Local desktop integrations and the dependency-free MCP stdio entry point."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
from threading import Timer
from urllib.parse import urlsplit

SOURCE = Path(__file__).resolve().parents[1]
if not __package__:  # MCP hosts can start this absolute script from any directory.
    sys.path.insert(0, str(SOURCE))

from prototype.desktop_settings_store import data_folder, list_entries, load_settings


TOOLS = {
    "lunheng_check_data_integrity": (
        "data",
        "数据完整性",
        "核对训练和测试样本的 ID 交集。",
    ),
    "lunheng_check_statistics": (
        "statistics",
        "统计复算",
        "依据逐行预测复算准确率，核对报告值。",
    ),
    "lunheng_check_claim_scope": (
        "scope",
        "结论范围",
        "核对作者声明的外推范围与实际样本站点。",
    ),
    "lunheng_check_references": (
        "references",
        "引文支持",
        "检查随稿提交的引文和逐字摘录。",
    ),
    "lunheng_check_numeric_consistency": (
        "ledger",
        "数值一致性",
        "核对正文、表格和计数中报告的同一指标；多文件工程保留来源文件和行号。",
    ),
    "lunheng_compute_facts": (
        "facts",
        "计算事实包",
        "复算准确率、混淆矩阵与样本交集，输出事实包。",
    ),
}
EVENTS = {
    "review.completed": "初稿核查完成",
    "revision.completed": "修订复核完成",
    "export.completed": "审计或报告导出完成",
    "workflow.completed": "作者任务完成",
    "assistant.replied": "助手已回复",
}
PROTOCOLS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
MAX_MESSAGE = 12 * 1024 * 1024


def require_tools(folder):
    if not load_settings(folder)["tools_enabled"]:
        raise ValueError("本地工具权限已关闭。请在「行为与工具权限」中启用。")


def https_address(value):
    address = value.strip()
    if "\\" in address or any(ord(char) < 33 for char in address):
        raise ValueError("请输入完整的 HTTPS 地址。")
    parsed = urlsplit(address)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
    ):
        raise ValueError("请输入不含账号或密码的 HTTPS 地址。")
    try:
        parsed.port
    except ValueError:
        raise ValueError("HTTPS 地址端口无效。") from None
    return address


def parse_hook(value):
    try:
        spec = json.loads(value)
    except (ValueError, TypeError):
        return None
    if (
        not isinstance(spec, dict)
        or not isinstance(spec.get("event"), str)
        or spec.get("event") not in EVENTS
        or not isinstance(spec.get("message"), str)
    ):
        return None
    message = spec["message"].strip()
    return (
        {"event": spec["event"], "message": message}
        if 0 < len(message) <= 200
        else None
    )


def emit_event(folder, event):
    if event not in EVENTS:
        return []
    rows = []
    for item in list_entries(folder, "hook"):
        hook = parse_hook(item["value"])
        if hook and hook["event"] == event:
            rows.append(
                (
                    datetime.now(timezone.utc).isoformat(),
                    event,
                    item["name"],
                    hook["message"],
                )
            )
    if rows:
        db = sqlite3.connect(data_folder(folder) / "hook-events.sqlite3", timeout=5)
        try:
            with db:
                db.execute(
                    "CREATE TABLE IF NOT EXISTS events (stamp TEXT, event TEXT, name TEXT, message TEXT)"
                )
                db.executemany("INSERT INTO events VALUES(?,?,?,?)", rows)
                db.execute(
                    "DELETE FROM events WHERE rowid <= (SELECT max(rowid)-300 FROM events)"
                )
        finally:
            db.close()
    return [r[3] for r in rows]


def hook_log(folder):
    path = data_folder(folder) / "hook-events.sqlite3"
    if not path.is_file():
        return []
    db = sqlite3.connect(path)
    try:
        return db.execute(
            "SELECT stamp,event,name,message FROM events ORDER BY rowid DESC LIMIT 100"
        ).fetchall()
    finally:
        db.close()


def tool_list():
    schema = {
        "type": "object",
        "required": ["input"],
        "properties": {
            "input": {
                "type": "object",
                "description": "完整稿件 JSON，包含 manuscript 与 experiment。",
            }
        },
        "additionalProperties": False,
    }
    return [
        {
            "name": name,
            "title": title,
            "description": description,
            "inputSchema": schema,
            "annotations": {"readOnlyHint": True, "openWorldHint": False},
        }
        for name, (_, title, description) in TOOLS.items()
    ]


def call_tool(name, document):
    from prototype.computed_facts import compute_facts
    from prototype.engine import audit_role, validate_input
    from prototype.json_values import transport_numbers

    if name not in TOOLS:
        raise ValueError("未找到本地工具。")
    if not isinstance(document, dict):
        raise ValueError("input 必须为结构化稿件 JSON。")
    validate_input(document)
    role = TOOLS[name][0]
    return transport_numbers(
        compute_facts(document) if role == "facts" else audit_role(role, document)
    )


def mcp_command(folder=None):
    python = Path(sys.executable)
    if (
        python.name.casefold() == "pythonw.exe"
        and python.with_name("python.exe").is_file()
    ):
        python = python.with_name("python.exe")
    return [
        str(python),
        "-B",
        "-X",
        "utf8",
        str(Path(__file__).resolve()),
        "--mcp",
        "--data-dir",
        str(data_folder(folder)),
    ]


class RPC:
    def __init__(self, folder):
        self.folder = folder
        self.state = "new"

    def response(self, request):
        ident = request.get("id") if isinstance(request, dict) else None
        base = {"jsonrpc": "2.0", "id": ident}

        def error(code, message):
            return {**base, "error": {"code": code, "message": message}}

        if (
            not isinstance(request, dict)
            or request.get("jsonrpc") != "2.0"
            or not isinstance(request.get("method"), str)
        ):
            return error(-32600, "Invalid Request")
        method = request["method"]
        if "id" not in request:
            if method == "notifications/initialized" and self.state == "initializing":
                self.state = "ready"
            return None
        if type(ident) not in (int, str):
            return error(-32600, "Invalid request id")
        params = request.get("params", {})
        if not isinstance(params, dict):
            return error(-32602, "Invalid parameters")
        if method == "initialize":
            if self.state != "new":
                return error(-32600, "Already initialized")
            version = params.get("protocolVersion")
            if (
                not isinstance(version, str)
                or not isinstance(params.get("clientInfo"), dict)
                or not isinstance(params.get("capabilities"), dict)
            ):
                return error(-32602, "Missing initialization parameters")
            self.state = "initializing"
            result = {
                "protocolVersion": version if version in PROTOCOLS else PROTOCOLS[0],
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "lunheng", "version": "1.0.0"},
            }
        elif method == "ping":
            result = {}
        elif self.state != "ready":
            return error(-32002, "Initialization required")
        elif method == "tools/list":
            try:
                require_tools(self.folder)
            except ValueError as exc:
                return error(-32001, str(exc))
            result = {"tools": tool_list()}
        elif method == "tools/call":
            name, arguments = params.get("name"), params.get("arguments")
            if (
                not isinstance(name, str)
                or name not in TOOLS
                or not isinstance(arguments, dict)
                or set(arguments) != {"input"}
            ):
                return error(-32602, "Unknown tool or invalid arguments")
            try:
                require_tools(self.folder)
                payload = call_tool(name, arguments["input"])
                result = {
                    "content": [
                        {
                            "type": "text",
                            "text": json.dumps(
                                payload, ensure_ascii=False, allow_nan=False
                            ),
                        }
                    ],
                    "structuredContent": payload,
                    "isError": False,
                }
            except (
                ValueError,
                TypeError,
                KeyError,
                OverflowError,
                RecursionError,
            ) as exc:
                result = {
                    "content": [{"type": "text", "text": str(exc)}],
                    "isError": True,
                }
        else:
            return error(-32601, "Method not found")
        return {**base, "result": result}


def serve(folder, source, sink):
    rpc = RPC(folder)
    while line := source.readline(MAX_MESSAGE + 2):
        try:
            if len(line) > MAX_MESSAGE:
                while line and not line.endswith(b"\n"):
                    line = source.readline(MAX_MESSAGE)
                raise ValueError("Request too large")
            response = rpc.response(json.loads(line.decode("utf-8")))
        except (ValueError, UnicodeError, RecursionError):
            response = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {
                    "code": -32700,
                    "message": "Parse error or oversized request",
                },
            }
        except (OSError, sqlite3.Error):
            response = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32603, "message": "Unable to read local settings"},
            }
        if response is not None:
            sink.write(
                json.dumps(response, ensure_ascii=False, allow_nan=False).encode(
                    "utf-8"
                )
                + b"\n"
            )
            sink.flush()


def run_client(folder, method, params=None):
    result = run_client_session(folder, [(method, params)])[0]
    if result.get('isError'):
        raise ValueError(result['content'][0]['text'])
    return result


def run_client_session(folder, calls):
    """在同一真实 stdio 进程中依次处理一组调用，并验证 EOF 关闭。"""
    require_tools(folder)
    reqs = [
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": PROTOCOLS[0],
                "clientInfo": {"name": "lunheng-desktop", "version": "1"},
                "capabilities": {},
            },
        },
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
    ]
    for index, (method, params) in enumerate(calls, 2):
        reqs.append({"jsonrpc": "2.0", "id": index, "method": method, "params": params or {}})
    with subprocess.Popen(
        mcp_command(folder),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        encoding="utf-8",
        cwd=SOURCE,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    ) as proc:
        timer = Timer(35, proc.kill)
        timer.daemon = True
        timer.start()
        try:

            def send(message):
                proc.stdin.write(
                    json.dumps(message, ensure_ascii=False, allow_nan=False) + "\n"
                )
                proc.stdin.flush()

            def receive(expected):
                wire = proc.stdout.readline()
                if not wire:
                    raise ValueError("本地 MCP 服务没有返回结果，请重试连接。")
                answer = json.loads(wire)
                if answer.get("id") != expected or answer.get("jsonrpc") != "2.0":
                    raise ValueError("MCP 服务响应与请求不匹配。")
                if "error" in answer:
                    raise ValueError(answer["error"]["message"])
                return answer["result"]

            send(reqs[0])
            if receive(1).get("protocolVersion") != PROTOCOLS[0]:
                raise ValueError("MCP 协议版本不一致。")
            send(reqs[1])
            results = []
            for request in reqs[2:]:
                send(request)
                results.append(receive(request['id']))
        finally:
            proc.stdin.close()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
            timer.cancel()
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="论衡本地只读核查 MCP 服务")
    parser.add_argument("--mcp", action="store_true", required=True)
    parser.add_argument("--data-dir")
    args = parser.parse_args()
    serve(args.data_dir, sys.stdin.buffer, sys.stdout.buffer)
