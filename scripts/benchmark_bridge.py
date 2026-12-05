#!/usr/bin/env python3
"""Measure a fixture round trip and optionally sample an idle native process tree."""

import argparse
import base64
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import os
from pathlib import Path
import platform
import statistics
import subprocess
import sys
import tempfile
import threading
import time

from wechat_dot_bridge.events import Events
from wechat_dot_bridge.mcp import MCPServer
from wechat_dot_bridge.platform_paths import native_path
from wechat_dot_bridge.store import Store
from wechat_dot_bridge.transport import WeixinWorker
from wechat_dot_bridge.tunnel import _profile

ACCOUNT = {"id": "bench-account", "owner": "bench-owner", "token": "bench-fixture",
           "base_url": "https://ilinkai.weixin.qq.com"}
TEXT = "Jarvis 桥接性能样例"


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


class Fixture:
    def __init__(self):
        self.deliveries = []
        self.sent_ids = []
        self.bytes_by_leg = dict(wechat_poll=0, wechat_send_argument=0, event_body=0, mcp_stdio=0)
        self.message = None

    def poll(self, binding):
        response = {"ret": 0, "msgs": [self.message], "get_updates_buf": "fixture-cursor"}
        self.bytes_by_leg["wechat_poll"] += len(encode(response))
        return response

    def send(self, binding, reply):
        self.sent_ids.append(reply["client_id"])
        # Only the logical text bytes are counted here. HTTP/TLS is absent.
        self.bytes_by_leg["wechat_send_argument"] += len(reply["text"].encode("utf-8"))
        return {"ret": 0}

    def post_event(self, url, body, headers):
        data = json.loads(body)
        if data.get("type") == "verification":
            return 200, encode({"challenge": data["challenge"]})
        self.bytes_by_leg["event_body"] += len(body)
        self.deliveries.append(data["data"]["message_id"])
        return 200, b""

    def tool(self, bridge, name, **arguments):
        request = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                   "params": {"name": name, "arguments": arguments}}
        response = bridge.handle(request)
        if "result" not in response or response["result"]["isError"]:
            raise RuntimeError("fixture tool failed")
        self.bytes_by_leg["mcp_stdio"] += len(encode(request)) + len(encode(response)) + 2
        return response["result"]["structuredContent"]


def distribution(values):
    samples = sorted(values)
    return {"median": round(statistics.median(samples), 3),
            "p95": round(samples[math.ceil(len(samples) * 0.95) - 1], 3),
            "max": round(max(samples), 3)}


def exercise(directory, count):
    fixture = Fixture()
    ingress, events_ms, calls, egress, total = [], [], [], [], []
    with closing(Store(directory)) as store:
        store.import_binding(ACCOUNT)
        store.set_enabled(True)
        worker = WeixinWorker(store, fixture)
        events = Events(store, allowed_hosts=["benchmark.example"], post=fixture.post_event)
        bridge = MCPServer(store, events)
        events.subscribe({"name": "weixin.message", "arguments": {}, "delivery": {
            "mode": "webhook", "url": "https://benchmark.example/callback",
            "secret": "whsec_" + base64.b64encode(bytes(range(32))).decode("ascii"),
        }})
        for index in range(count + 10):
            fixture.message = {"message_id": index + 1, "from_user_id": ACCOUNT["owner"],
                               "message_type": 1, "message_state": 2, "context_token": "fixture-context",
                               "item_list": [{"type": 1, "text_item": {"text": TEXT}}]}
            start = time.perf_counter()
            if not worker.poll_once() or worker.poll_added != 1:
                raise RuntimeError("fixture ingress failed")
            polled = time.perf_counter()
            if not events.deliver_once():
                raise RuntimeError("fixture event failed")
            delivered = time.perf_counter()
            mid = fixture.deliveries[-1]
            text = fixture.tool(bridge, "read_weixin_message", message_id=mid)["text"]
            if text != TEXT:
                raise RuntimeError("fixture wrong inbound text")
            reply = fixture.tool(bridge, "reply_weixin_message", message_id=mid, text="已收到：" + text)
            queued = time.perf_counter()
            if not worker.send_once() or store.send_status(mid, reply["reply_id"])["status"] != "accepted":
                raise RuntimeError("fixture send failed")
            sent = time.perf_counter()
            if index >= 10:
                for series, first, last in ((ingress, start, polled), (events_ms, polled, delivered),
                                            (calls, delivered, queued), (egress, queued, sent),
                                            (total, start, sent)):
                    series.append((last - first) * 1000)
            # Repeat the same provider message for the observed dedup result.
            if not worker.poll_once() or worker.poll_added != 0:
                raise RuntimeError("fixture duplicate was persisted")
        store.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    expected = count + 10
    return {"timed_messages": count, "warmup_messages": 10,
            "events_delivered": len(fixture.deliveries), "sends_accepted": len(fixture.sent_ids),
            "missing_events": expected - len(set(fixture.deliveries)), "missing_sends": expected - len(set(fixture.sent_ids)),
            "duplicate_events": len(fixture.deliveries) - len(set(fixture.deliveries)),
            "duplicate_sends": len(fixture.sent_ids) - len(set(fixture.sent_ids)),
            "milliseconds": dict(zip(("ingress", "signed_event", "mcp_tools", "egress", "total"),
                                     map(distribution, (ingress, events_ms, calls, egress, total)))),
            "fixture_payload_bytes_including_warmup_and_replays": fixture.bytes_by_leg,
            "database_bytes_after_checkpoint": (directory / "bridge.sqlite3").stat().st_size}


def _cpu_seconds(value):
    days, sep, rest = value.partition("-")
    if not sep:
        days, rest = "0", days
    total = 0
    for component in rest.split(":"):
        total = total * 60 + float(component)
    return int(days) * 86400 + total


def process_tree(root):
    result = subprocess.check_output(["ps", "-A", "-o", "pid=,ppid=,rss=,time="], text=True)
    rows = {}
    for row in result.splitlines():
        pid, parent, rss, cpu = row.split()
        rows[int(pid)] = int(parent), int(rss), _cpu_seconds(cpu)
    if root not in rows:
        raise RuntimeError("benchmark service exited")
    members = {root}
    while True:
        expanded = members | {pid for pid, (parent, _, _) in rows.items() if parent in members}
        if expanded == members:
            break
        members = expanded
    return len(members), sum(rows[pid][1] for pid in members) / 1024, sum(rows[pid][2] for pid in members)


def sample(process, seconds):
    measures = []
    start = time.monotonic()
    for tick in range(seconds + 1):
        time.sleep(max(0, start + tick - time.monotonic()))
        measures.append(process_tree(process.pid))
    elapsed = time.monotonic() - start
    return {"seconds": round(elapsed, 2), "samples": len(measures),
            "process_counts": sorted({item[0] for item in measures}),
            "tree_rss_mean_mib": round(statistics.mean(item[1] for item in measures), 2),
            "tree_rss_peak_mib": round(max(item[1] for item in measures), 2),
            "one_core_cpu_percent": round(100 * (measures[-1][2] - measures[0][2]) / elapsed, 3)}


class IdleControlPlane(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path.split("?", 1)[0].endswith("/poll"):
            self.server.polls += 1
            self.server.stopping.wait(25)
            self.send_response(204)
            self.end_headers()
        else:
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()


def idle(directory, seconds, tunnel):
    config = directory / "bridge.json"
    directory.mkdir(mode=0o700)
    config.write_bytes(encode({"state_dir": str(directory), "lock_dir": str(directory / "locks")}))
    argv = [sys.executable, "-I", "-m", "wechat_dot_bridge", "--config", str(config), "serve"]
    if tunnel is None:
        with subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL) as child:
            time.sleep(2)
            try:
                return sample(child, seconds)
            finally:
                child.stdin.close()
                if child.poll() is None:
                    child.wait(timeout=12)

    with ThreadingHTTPServer(("127.0.0.1", 0), IdleControlPlane) as control:
        control.polls = 0
        control.stopping = threading.Event()
        thread = threading.Thread(target=control.serve_forever, daemon=True)
        thread.start()
        profile = _profile(directory, "tunnel_" + "f" * 32)
        profile["control_plane"]["base_url"] = f"http://127.0.0.1:{control.server_port}"
        profile_path = directory / "benchmark-tunnel.yaml"
        profile_path.write_bytes(encode(profile))
        env = dict(os.environ, CONTROL_PLANE_API_KEY="fixture-local-only")
        try:
            with subprocess.Popen([str(tunnel), "run", "--profile-file", str(profile_path)],
                                  stdout=subprocess.DEVNULL, env=env) as child:
                try:
                    deadline = time.monotonic() + 10
                    while time.monotonic() < deadline and child.poll() is None:
                        if control.polls and process_tree(child.pid)[0] >= 2:
                            break
                        time.sleep(0.1)
                    else:
                        raise RuntimeError("fixture tunnel didn't begin local polling with stdio subprocess")
                    time.sleep(5)
                    result = sample(child, seconds)
                    result["simulated_control_plane_polls"] = control.polls
                    return result
                finally:
                    child.terminate()
                    try:
                        child.wait(timeout=12)
                    except subprocess.TimeoutExpired:
                        child.kill()
                        child.wait()
        finally:
            control.stopping.set()
            control.shutdown()
            thread.join()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--messages", type=int, default=200)
    parser.add_argument("--idle-seconds", type=int, default=0, help="POSIX process tree sampling duration")
    parser.add_argument("--tunnel-bin", type=Path, help="Optional official binary for idle testing against loopback")
    args = parser.parse_args()
    if args.messages < 1 or args.idle_seconds < 0 or (args.idle_seconds and os.name != "posix"):
        parser.error("Use a positive message count and optionally an idle duration on POSIX.")
    os.umask(0o077)
    with tempfile.TemporaryDirectory(prefix="jarvis-bench-") as base:
        root = native_path(base)
        output = {"platform": platform.platform(), "python": platform.python_version(),
                  "fixture": exercise(root / "fixture", args.messages)}
        if args.idle_seconds:
            output["idle"] = idle(root / "idle", args.idle_seconds, args.tunnel_bin)
        print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
