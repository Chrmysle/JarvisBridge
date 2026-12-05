"""Native paths, restart, and opt-in Jarvis notifications."""

from contextlib import closing
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from wechat_dot_bridge.cli import acquire_lock
from wechat_dot_bridge.errors import BridgeError
from wechat_dot_bridge.events import Events
from wechat_dot_bridge.mcp import MCPServer
from wechat_dot_bridge.platform_paths import WINDOWS, native_path
from wechat_dot_bridge.store import Store
from wechat_dot_bridge.tunnel import _new_file, _profile, _quoted, _settings
from wechat_dot_bridge.transport import IlinkClient

ACCOUNT = {"id": "fixture-account", "owner": "fixture-owner", "token": "fixture-token",
           "base_url": "https://ilinkai.weixin.qq.com"}


def rpc(server, name, arguments):
    result = server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                            "params": {"name": name, "arguments": arguments}})
    return result.get("result", {}).get("structuredContent", result.get("error"))


class CrossPlatformTests(unittest.TestCase):
    def setUp(self):
        previous = os.umask(0o077)
        self.addCleanup(os.umask, previous)
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = native_path(Path(temporary.name) / "private")
        self.command = [sys.executable, "-m", "wechat_dot_bridge", "--state-dir", str(self.directory)]
        with closing(Store(self.directory)) as store:
            store.import_binding(ACCOUNT)
            store.set_enabled(True)

    def ingest(self, store):
        message = {"source_id": "fixture-message", "peer": ACCOUNT["owner"], "text": "文字",
                   "created_at": time.time(), "context_token": "fixture-context"}
        self.assertEqual(store.ingest(ACCOUNT["id"], [message], "fixture-cursor"), 1)
        self.assertEqual(store.ingest(ACCOUNT["id"], [message], "fixture-cursor"), 0)
        return store.list_pending()[0]["message_id"]

    def test_native_lock_is_exclusive_between_processes_and_releases_on_exit(self):
        child = """import sys
from pathlib import Path
from wechat_dot_bridge.cli import acquire_lock
with acquire_lock(Path(sys.argv[1])):
    print('held', flush=True)
    sys.stdin.read()
"""
        path = self.directory / "worker.lock"
        with subprocess.Popen([sys.executable, "-c", child, str(path)],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as process:
            try:
                self.assertEqual(process.stdout.readline().strip(), "held")
                with self.assertRaises(BlockingIOError):
                    acquire_lock(path)
            finally:
                process.kill()
                process.wait(timeout=10)
        with acquire_lock(path):
            pass

    def test_ungraceful_claim_recovers_as_uncertain_through_stdio_startup(self):
        with closing(Store(self.directory)) as store:
            mid = self.ingest(store)
            reply_id = store.queue_reply(mid, "response")["reply_id"]
            store.set_enabled(False)  # Prevent all network communication in this test.
        child = """from pathlib import Path
import os, sys
from wechat_dot_bridge.store import Store
store = Store(Path(sys.argv[1]))
store.set_enabled(True)
assert store.claim_send() is not None
store.set_enabled(False)
os._exit(17)
"""
        crashed = subprocess.run([sys.executable, "-c", child, str(self.directory)], timeout=15)
        self.assertEqual(crashed.returncode, 17)
        # Non-empty pipe exercises the actual service and MCP stdio startup.
        ping = '{"jsonrpc":"2.0","id":1,"method":"tools/list"}\n'
        restarted = subprocess.run(self.command + ["serve"], input=ping, capture_output=True, text=True, timeout=20)
        self.assertEqual(restarted.returncode, 0, restarted.stderr)
        with closing(Store(self.directory)) as store:
            self.assertEqual(store.send_status(mid, reply_id)["status"], "uncertain")

    def test_notifications_require_opt_in_and_reuse_the_bound_owner(self):
        with closing(Store(self.directory)) as store:
            events = Events(store)
            disabled = MCPServer(store, events)
            enabled = MCPServer(store, events, dot_notifications=True)
            args = {"notification_key": "schedule:42", "text": "测试提醒"}
            name = "send_weixin_notification"
            self.assertNotIn(name, {entry["name"] for entry in disabled.tool_definitions()})
            self.assertEqual(rpc(disabled, name, args)["data"]["reason"], "unknown_tool")
            self.assertEqual(rpc(enabled, name, args)["error"], "fresh_context_required")
            self.ingest(store)
            queued = rpc(enabled, name, args)
            self.assertEqual(queued, rpc(enabled, name, args))
            self.assertEqual(queued["status"], "queued")
            self.assertEqual(rpc(enabled, name, dict(args, text="different"))["error"], "key_conflict")
            claimed = store.claim_send()
            self.assertEqual((claimed["peer"], claimed["text"]), (ACCOUNT["owner"], "测试提醒"))
            store.finish_notification(queued["id"], "accepted", None)
            status = rpc(enabled, "get_weixin_notification_status", {"notification_id": queued["id"]})
            self.assertEqual(status["status"], "accepted")

    def test_cli_submits_utf8_from_stdin_and_deduplicates(self):
        with closing(Store(self.directory)) as store:
            self.ingest(store)
        command = self.command + ["notify", "--key", "cli:42"]
        sent = [subprocess.run(command, input="你好".encode("utf-8"), capture_output=True, timeout=15)
                for _ in range(2)]
        self.assertTrue(all(result.returncode == 0 for result in sent), sent[0].stderr)
        self.assertEqual(json.loads(sent[0].stdout), json.loads(sent[1].stdout))
        with closing(Store(self.directory)) as store:
            self.assertEqual(store.claim_send()["text"], "你好")
            self.assertIsNone(store.claim_send())

    def test_tunnel_profile_keeps_runtime_secret_out_of_the_command(self):
        identity = "tunnel_" + "1" * 32
        key = "sk-" + "z" * 26
        _new_file(self.directory / ".env",
                  f"JARVIS_TUNNEL_BIN=/opt/Tunnel Binary\nJARVIS_TUNNEL_ID={identity}\nJARVIS_TUNNEL_KEY={key}\n".encode())
        _new_file(self.directory / "bridge.json", b"{}")
        self.assertEqual(_settings(self.directory)["JARVIS_TUNNEL_KEY"], key)
        profile = _profile(self.directory, identity)
        command = profile["mcp"]["commands"][0]["command"]
        self.assertNotIn(key, json.dumps(profile))
        self.assertEqual(profile["health"]["listen_addr"], "127.0.0.1:0")
        self.assertEqual(shlex.split(command)[-2:], [str(self.directory / "bridge.json"), "serve"])
        self.assertEqual(shlex.split(_quoted(r"C:\Path With Spaces\桥接.exe")), [r"C:\Path With Spaces\桥接.exe"])

    def test_doh_reuses_only_recent_vetted_addresses(self):
        client = IlinkClient(dns="google")
        host = "ilinkai.weixin.qq.com"
        with patch("wechat_dot_bridge.transport.weixin_addresses", return_value=["fixture"]) as resolve:
            self.assertEqual(client._addresses(host), ["fixture"])
            self.assertEqual(client._addresses(host), ["fixture"])
            resolve.assert_called_once_with(host, "google")
            client.resolved[host] = (0, ["expired"])
            self.assertEqual(client._addresses(host), ["fixture"])
            self.assertEqual(resolve.call_count, 2)

    @unittest.skipUnless(WINDOWS, "native Windows ACL")
    def test_windows_refuses_public_acl(self):
        import ntsecuritycon
        import win32security

        acl = win32security.ACL()
        everyone = win32security.CreateWellKnownSid(win32security.WinWorldSid, None)
        acl.AddAccessAllowedAce(win32security.ACL_REVISION, ntsecuritycon.FILE_GENERIC_READ, everyone)
        path = self.directory / "bridge.sqlite3"
        descriptor = win32security.GetNamedSecurityInfo(str(path), win32security.SE_FILE_OBJECT,
                                                       win32security.DACL_SECURITY_INFORMATION)
        flags = win32security.DACL_SECURITY_INFORMATION | win32security.PROTECTED_DACL_SECURITY_INFORMATION
        win32security.SetNamedSecurityInfo(str(path), win32security.SE_FILE_OBJECT, flags, None, None, acl, None)
        try:
            with self.assertRaises(BridgeError):
                Store(self.directory)
        finally:
            win32security.SetNamedSecurityInfo(str(path), win32security.SE_FILE_OBJECT, flags, None, None,
                                               descriptor.GetSecurityDescriptorDacl(), None)
