"""Execution over SSH (docs/plans/remote-execution-ssh-20261220.zh.md §3, matrix T1-T4, B1): the workstation's
`ssh` client, the host's forced-command gateway and the execution interface's socket, each refusing what it must,
and the three together carrying one request end to end. `ssh` itself is replaced by running the gateway as sshd's
forced command would."""

import json
import os
from pathlib import Path
import re
import socketserver
import subprocess
import sys
import tempfile
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from deploy import release_host
from deploy.live_host import LiveHost

from tests.research_graph.test_serve import FakeProduct, ask, serve, started
from research_graph import exec_listener, live_proxy
from shared import exec_ssh
from shared.http import UnixConnection

GATEWAY = Path(__file__).resolve().parents[2] / "deploy" / "remote" / "exec-gateway"


def service(test, path, status=200, payload=b'{"ok":true,"data":{}}'):
    """A Unix-socket HTTP service recording each request it answers."""
    seen = []

    class Handler(serve.BaseHTTPRequestHandler):
        def answer(self):
            body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
            seen.append((self.command, self.path, body, self.headers.get("Host")))
            self.send_response(status)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        do_GET = do_POST = answer

        def log_message(self, *args):
            pass

    started(test, Handler, str(path), socketserver.ThreadingUnixStreamServer)
    return seen


def listen(test, path, live, paper=None):
    """The execution interface at `path`, forwarding Live to the socket `live` as if its release were committed."""
    server = exec_listener.bind(path, lambda: live, paper)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    test.addCleanup(server.server_close)
    test.addCleanup(server.shutdown)
    return server


def answering(test, path, answers):
    """A Unix-socket HTTP service answering each path from `answers` (else 404), recording each request."""
    seen = []

    class Handler(serve.BaseHTTPRequestHandler):
        def answer(self):
            body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
            seen.append((self.command, self.path, json.loads(body) if body else None))
            status, value = answers.get(self.path, (404, {"ok": False, "error": {"code": "NOT_FOUND", "message": "x"}}))
            payload = json.dumps(value).encode()
            self.send_response(status)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        do_GET = do_POST = answer

        def log_message(self, *args):
            pass

    started(test, Handler, str(path), socketserver.ThreadingUnixStreamServer)
    return seen


def gateway(socket_path, frame: bytes) -> tuple[int, dict]:
    done = subprocess.run([sys.executable, "-IS", str(GATEWAY), str(socket_path)], input=frame,
                          capture_output=True, timeout=30, check=True)
    lines = done.stdout.split(b"\n")
    assert len(lines) == 2 and lines[1] == b"", done.stdout
    value = json.loads(lines[0])
    return value["status"], value["body"]


class Sockets(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="exec-", dir="/tmp")
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)


class GatewayTests(Sockets):
    def test_one_request_line_is_forwarded_and_its_answer_framed(self):
        seen = service(self, self.directory / "api.sock", 202, b'{"ok":true,"data":{"n":1}}')
        frame = json.dumps({"method": "POST", "path": "/api/paper/runs", "body": {"op_id": "x"}}).encode() + b"\n"
        self.assertEqual(gateway(self.directory / "api.sock", frame), (202, {"ok": True, "data": {"n": 1}}))
        self.assertEqual(seen, [("POST", "/api/paper/runs", b'{"op_id": "x"}', "exec-api")])

    def test_malformed_requests_reach_nothing(self):
        seen = service(self, self.directory / "api.sock")
        frames = [
            b"not json\n",
            b'{"method":"GET","path":"/api/live","body":null}\n{"method":"GET","path":"/api/live","body":null}\n',
            b'{"method":"GET","path":"/api/live","body":null,"extra":1}',
            b'{"method":"GET","method":"POST","path":"/api/live","body":null}',
            b'{"method":"PUT","path":"/api/live","body":{}}',
            b'{"method":"GET","path":"/api/setup","body":null}',
            b'{"method":"GET","path":"/api/live/../setup","body":null}',
            b'{"method":"GET","path":"/api/live/./x","body":null}',
            b'{"method":"GET","path":"/api/live\\r\\nHost: x","body":null}',
            b'{"method":"GET","path":"/api/live","body":{}}',
            b'{"method":"POST","path":"/api/live","body":null}',
            b'{"method":"POST","path":"/api/live","body":[1]}',
            b'{"method":"GET","path":"/api/live","body":NaN}',
            b"[]",
            b"",
        ]
        for frame in frames:
            with self.subTest(frame=frame):
                status, body = gateway(self.directory / "api.sock", frame)
                self.assertEqual(status, 400)
                self.assertEqual(body["error"]["code"], "EXEC_REQUEST")
        status, body = gateway(self.directory / "api.sock", b" " * (32 * 1024 * 1024 + 1))
        self.assertEqual((status, body["error"]["code"]), (413, "EXEC_REQUEST"))
        self.assertEqual(seen, [])

    def test_absent_interface_and_unconfirmed_answers_are_not_retried(self):
        frame = b'{"method":"GET","path":"/api/live","body":null}'
        status, body = gateway(self.directory / "absent.sock", frame)
        self.assertEqual((status, body["error"]["code"]), (503, "EXEC_UNAVAILABLE"))
        seen = service(self, self.directory / "api.sock", 200, b"<html>")
        status, body = gateway(self.directory / "api.sock", frame)
        self.assertEqual((status, body["error"]["code"]), (502, "EXEC_RESPONSE_UNKNOWN"))
        self.assertEqual(len(seen), 1)


class ListenerTests(Sockets):
    def setUp(self):
        super().setUp()
        self.live = service(self, self.directory / "live.sock")
        paper = []

        class Paper(serve.BaseHTTPRequestHandler):
            def answer(self):
                body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
                paper.append((self.command, self.path, body, self.headers.get("Host")))
                payload = b'{"ok":true,"runs":[]}'
                self.send_response(200)
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            do_GET = do_POST = answer

            def log_message(self, *args):
                pass

        self.paper = paper
        upstream = started(self, Paper)
        url = f"http://127.0.0.1:{upstream.server_address[1]}"
        self.path = self.directory / "api.sock"
        listen(self, self.path, self.directory / "live.sock", url)

    def call(self, method, path, body=None):
        connection = UnixConnection(self.path, 5)
        self.addCleanup(connection.close)
        connection.request(method, path, body=body, headers={"Content-Type": "application/json"})
        response = connection.getresponse()
        return response.status, json.loads(response.read())

    def test_socket_is_group_only(self):
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o660)

    def test_live_is_read_only_beside_a_control_that_asks_no_passphrase(self):
        """B1: a Live action over SSH would have no human step: the Web's sign-in is not on this socket."""
        for path in ("/api/live/runs/example/start", "/api/live/credentials", "/api/live/notify"):
            with self.subTest(path=path):
                status, body = self.call("POST", path, b'{"request_id":"abcdefgh"}')
                self.assertEqual((status, body["error"]["code"]), (403, "EXEC_LIVE_READ_ONLY"))
        self.assertEqual({seen[:2] for seen in self.live}, {("GET", "/api/live")}, "only its listing, asked each time")

    def test_live_actions_are_forwarded_beside_an_execution_only_control(self):
        """A preparation may carry its material, the others stay small; at most two are read at once."""
        seen = answering(self, self.directory / "exec-live.sock", {
            "/api/live": (200, {"ok": True, "data": {"execution_only": True}}),
            "/api/live/runs": (200, {"ok": True, "data": {}}), "/api/live/runs/r/start": (200, {"ok": True, "data": {}})})
        path = self.directory / "writes.sock"
        listen(self, path, self.directory / "exec-live.sock")

        def call(route, body):
            connection = UnixConnection(path, 30)
            self.addCleanup(connection.close)
            connection.request("POST", route, body=body, headers={"Content-Type": "application/json"})
            response = connection.getresponse()
            return response.status, json.loads(response.read())
        self.assertEqual(call("/api/live/runs/r/start", b'{"request_id":"abcdefgh"}')[0], 200)
        self.assertEqual(call("/api/live/runs", b'{"dossier":"' + b"x" * (8 * 1024 * 1024) + b'"}')[0], 200)
        self.assertEqual(call("/api/live/runs/r/start", b'{"x":"' + b"x" * live_proxy.MAX_BODY + b'"}')[0], 413)
        self.assertEqual(call("/api/live/runs", b"x" * (exec_listener.MATERIAL_BODY + 1))[0], 413)
        writes = lambda: [found[1] for found in seen if found[0] == "POST"]
        self.assertEqual(writes(), ["/api/live/runs/r/start", "/api/live/runs"])
        for _ in range(2):
            exec_listener.LARGE.acquire()
        try:  # a large body still being written reads the answer, not a broken pipe
            status, body = call("/api/live/runs", b'{"dossier":"' + b"x" * (8 * 1024 * 1024) + b'"}')
        finally:
            for _ in range(2):
                exec_listener.LARGE.release()
        self.assertEqual((status, body["error"]["code"]), (503, "EXEC_BUSY"))
        self.assertEqual(len(writes()), 2)
        self.assertEqual(call("/api/live/runs", b"{}")[0], 200, "a refused one holds no slot")

    def test_paper_reads_and_actions_are_forwarded_with_the_routers_host(self):
        self.assertEqual(self.call("POST", "/api/paper/runs", b'{"op_id":"x"}')[0], 200)
        self.assertEqual(self.paper[0][:3], ("POST", "/api/paper/runs", b'{"op_id":"x"}'))
        self.assertTrue(self.paper[0][3].startswith("127.0.0.1:"))

    def test_every_answer_is_kept_by_no_cache_and_never_sniffed(self):
        for method, path in (("GET", "/api/live"), ("GET", "/"), ("PUT", "/api/paper/runs")):
            with self.subTest(path=path):
                connection = UnixConnection(self.path, 5)
                self.addCleanup(connection.close)
                connection.request(method, path, body=b"{}" if method == "PUT" else None)
                response = connection.getresponse()
                response.read()
                self.assertEqual((response.getheader("Cache-Control"), response.getheader("X-Content-Type-Options")),
                                 ("no-store", "nosniff"))

    def test_a_runs_stream_is_refused_before_paper_is_asked(self):
        status, body = self.call("GET", "/api/paper/runs/3/stream")
        self.assertEqual((status, body["error"]["code"]), (404, "EXEC_NO_STREAM"))
        self.assertEqual(self.paper, [])

    def test_an_unconfirmed_answer_names_its_service(self):
        service(self, self.directory / "html.sock", 200, b"<html>")
        self.path = self.directory / "other.sock"
        listen(self, self.path, self.directory / "html.sock", "http://127.0.0.1:1")
        for path, code in (("/api/live", "LIVE_RESPONSE_UNKNOWN"), ("/api/paper/runs", "PAPER_UNAVAILABLE")):
            with self.subTest(path=path):
                status, body = self.call("GET", path)
                self.assertEqual((status, body["error"]["code"]), (502, code))

    def test_other_paths_and_methods_reach_nothing(self):
        self.assertEqual(self.call("GET", "/api/setup")[0], 404)
        self.assertEqual(self.call("GET", "/")[0], 404)
        self.assertEqual(self.call("PUT", "/api/paper/runs", b"{}")[0], 405)
        connection = UnixConnection(self.path, 5)
        self.addCleanup(connection.close)
        connection.putrequest("POST", "/api/paper/runs")
        connection.putheader("Content-Length", str(live_proxy.MAX_BODY + 1))
        connection.endheaders()
        self.assertEqual(connection.getresponse().status, 413)
        # a body the answer refuses is still read: the refusal, not a broken pipe, reaches a client still writing
        self.assertEqual(self.call("POST", "/api/paper/runs", b"x" * (4 * live_proxy.MAX_BODY))[0], 413)
        self.assertEqual(self.call("OPTIONS", "/api/paper/runs", b"x" * (3 * live_proxy.MAX_BODY))[0], 413)
        self.assertEqual(self.call("OPTIONS", "/api/paper/runs", b"{}")[0], 405)
        self.assertEqual((self.live, self.paper), ([], []))

    def test_the_interface_is_its_own_process_with_no_web(self):
        """E1, R1: `ide.py exec` serves the socket alone, as the compose service exec runs it; nothing of the Web is
        started or needed."""
        path, state = self.directory / "own.sock", self.directory / "state"
        process = subprocess.Popen([sys.executable, str(GATEWAY.parents[2] / "ide" / "ide.py"), "exec",
                                    f"--socket={path}", f"--release-state={state}"], stderr=subprocess.DEVNULL)
        self.addCleanup(process.wait, 10)
        self.addCleanup(process.kill)
        deadline = threading.Event()
        for _ in range(100):
            if path.is_socket() and path.stat().st_mode & 0o777 == 0o660:  # its chmod follows its bind (#6035)
                break
            deadline.wait(0.1)
        self.assertEqual(path.stat().st_mode & 0o777, 0o660)
        for route, code in (("/api/live", "LIVE_NOT_CONFIGURED"), ("/api/paper/runs", "PAPER_UNAVAILABLE")):
            connection = UnixConnection(path, 5)
            self.addCleanup(connection.close)
            connection.request("GET", route)
            response = connection.getresponse()
            self.assertEqual((response.status, json.loads(response.read())["error"]["code"]), (503, code))

    def test_live_goes_to_the_committed_release_read_for_each_request(self):
        """E1, R2: the interface finds the committed release's Live control in the release's route for each request,
        so a switch or a rollback moves it with no restart, and none committed or a route it does not know sends
        nothing."""
        state = self.directory / "release"
        (state / "router").mkdir(parents=True)
        route = state / "router" / "active.json"
        live = LiveHost(SimpleNamespace(state=state), None)
        for revision in ("a" * 40, "b" * 40):  # the route the release commits, and the socket its Live control binds
            route.write_text(json.dumps(release_host.route_config(release_host.WEB + revision)))
            self.assertEqual(exec_listener.committed_live(state),
                             live.socket(release_host.WEB + revision) / "control.sock")
        for written in ("{", json.dumps({"apps": {}}), json.dumps({"apps": {"http": {"servers": {"ide": {"routes": [
                {"handle": [{"upstreams": [{"dial": "trade-release-web-x/../..:8765"}]}]}]}}}}})):
            with self.subTest(route=written):
                route.write_text(written)
                self.assertIsNone(exec_listener.committed_live(state))
        route.unlink()
        self.assertIsNone(exec_listener.committed_live(state))
        path = self.directory / "none.sock"
        server = exec_listener.bind(path, lambda: exec_listener.committed_live(state), None)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        connection = UnixConnection(path, 5)
        self.addCleanup(connection.close)
        connection.request("GET", "/api/live")
        response = connection.getresponse()
        self.assertEqual((response.status, json.loads(response.read())["error"]["code"]), (503, "LIVE_NOT_CONFIGURED"))
    def test_a_socket_left_behind_is_replaced_and_nothing_else_is(self):
        other = self.directory / "file"
        other.write_text("keep")
        with self.assertRaises(RuntimeError):
            exec_listener.bind(other, None, None)
        self.assertEqual(other.read_text(), "keep")


def registered(directory: Path, **value) -> Path:
    remote = directory / "remote"
    remote.mkdir()
    (remote / "host.json").write_text(json.dumps({"host": "exec.example", "port": 22, "user": "trade-exec", **value}))
    (remote / "known_hosts").write_text("exec.example ssh-ed25519 AAAA\n")
    (remote / "id_ed25519").write_text("key")
    return remote


class Done:
    def __init__(self, returncode=0, stdout=b"", stderr=b""):
        self.returncode, self.stdout, self.stderr = returncode, stdout, stderr


class ClientTests(Sockets):
    def test_ssh_uses_only_the_registered_key_and_host_key(self):
        remote = exec_ssh.Remote.load(registered(self.directory))
        command = remote.command()
        self.assertEqual(command[:4], ["ssh", "-F", "/dev/null", "-T"])
        for option in ("StrictHostKeyChecking=yes", "IdentitiesOnly=yes", "IdentityAgent=none", "BatchMode=yes",
                       "ControlMaster=no", "ClearAllForwardings=yes", "UpdateHostKeys=no",
                       f"UserKnownHostsFile={remote.known_hosts}", f"IdentityFile={remote.key}"):
            self.assertIn(option, command)
        self.assertEqual(command[-3:], ["--", "exec.example", "trade-exec-request"])

    def test_registration_must_be_whole(self):
        for value in ({"host": "-oProxyCommand=x"}, {"port": 0}, {"port": "22"}, {"user": "root;x"}, {"extra": 1}):
            with self.subTest(value=value), tempfile.TemporaryDirectory(dir="/tmp") as scratch:
                with self.assertRaises(exec_ssh.RemoteRefusal) as refused:
                    exec_ssh.Remote.load(registered(Path(scratch), **value))
                self.assertEqual(refused.exception.code, "EXEC_REMOTE_UNCONFIGURED")
        with self.assertRaises(exec_ssh.RemoteRefusal):
            exec_ssh.Remote.load(self.directory / "absent")

    def test_host_key_mismatch_and_unconfirmed_answers(self):
        """T1, T4: nothing from ssh's own error output reaches the page."""
        remote = exec_ssh.Remote.load(registered(self.directory))
        cases = [
            (Done(255, b"", b"@@@ WARNING\nHost key verification failed.\n"), "EXEC_REMOTE_HOST_KEY"),
            (Done(255, b"", b"ssh: connect to host exec.example port 22: Connection refused"), "EXEC_REMOTE_UNAVAILABLE"),
            (Done(255, b"", b"trade-exec@exec.example: Permission denied (publickey)."), "EXEC_REMOTE_UNAVAILABLE"),
            (Done(255, b"", b"No user exists for uid 1000\n"), "EXEC_REMOTE_UNAVAILABLE"),
            (Done(255, b"", b"Connection to exec.example closed by remote host."), "EXEC_RESPONSE_UNKNOWN"),
            (Done(0, b'{"status":200,"body":{"ok":true}}'), "EXEC_RESPONSE_UNKNOWN"),  # no line end: cut short
            (Done(0, b'{"status":200,"body":{"ok":true}}\n{}\n'), "EXEC_RESPONSE_UNKNOWN"),
            (Done(0, b'{"status":200,"body":[1]}\n'), "EXEC_RESPONSE_UNKNOWN"),
            (Done(0, b'{"status":99,"body":{"ok":true}}\n'), "EXEC_RESPONSE_UNKNOWN"),
        ]
        for done, code in cases:
            with self.subTest(done=done.stdout + done.stderr):
                with self.assertRaises(exec_ssh.RemoteRefusal) as refused:
                    exec_ssh.send(remote, "GET", "/api/live", None, run=lambda *a, **k: done)
                self.assertEqual(refused.exception.code, code)
                self.assertNotIn("exec.example", refused.exception.message)

        def timeout(*args, **kwargs):
            raise subprocess.TimeoutExpired("ssh", 1)
        with self.assertRaises(exec_ssh.RemoteRefusal) as refused:
            exec_ssh.send(remote, "GET", "/api/live", None, run=timeout)
        self.assertEqual(refused.exception.code, "EXEC_RESPONSE_UNKNOWN")


    def test_a_service_uid_without_a_passwd_entry_is_named_for_ssh_alone(self):
        """ssh exits without a passwd entry for its uid; the service containers run as TRADE_UID, which has none."""
        remote = exec_ssh.Remote.load(registered(self.directory))
        seen = []

        def run(command, **kwargs):
            env = kwargs["env"]
            seen.append({name: env.get(name) for name in ("LD_PRELOAD", "NSS_WRAPPER_PASSWD", "HOME")})
            if env.get("NSS_WRAPPER_PASSWD"):
                seen.append(Path(env["NSS_WRAPPER_PASSWD"]).read_text())
            return Done(0, b'{"status":200,"body":{}}\n')
        exec_ssh.send(remote, "GET", "/api/paper/runs", None, run=run)
        self.assertIsNone(seen[0]["LD_PRELOAD"], "a uid the image knows is used as it is")
        with patch.object(exec_ssh.pwd, "getpwuid", side_effect=KeyError):
            exec_ssh.send(remote, "GET", "/api/paper/runs", None, run=run)
        named, passwd = seen[1], seen[2]
        self.assertEqual(named["LD_PRELOAD"], "libnss_wrapper.so")
        self.assertTrue(passwd.startswith(f"trade:x:{os.getuid()}:{os.getgid()}:trade:{named['HOME']}:"))
        self.assertFalse(Path(named["HOME"]).exists(), "its files go with the request")
        self.assertNotIn("LD_PRELOAD", os.environ)


class EndToEndTests(Sockets):
    """The page's request through the workstation IDE, ssh (the gateway as its forced command), the gateway and the
    execution interface to the Live control and back."""

    def setUp(self):
        super().setUp()
        self.live = service(self, self.directory / "live.sock", 200, b'{"ok":true,"data":{"runs":[]}}')
        paper = []

        class Paper(serve.BaseHTTPRequestHandler):
            def do_GET(self):
                paper.append(self.path)
                payload = b'{"runs":[],"memory":{}}'  # Paper's answers carry no "ok"
                self.send_response(200)
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, *args):
                pass

        self.paper = paper
        upstream = started(self, Paper)
        listen(self, self.directory / "api.sock", self.directory / "live.sock",
               f"http://127.0.0.1:{upstream.server_address[1]}")
        self.remote = registered(self.directory)
        self.sent = []
        real = subprocess.run

        def forced(command, *, input, **kwargs):
            self.sent.append(command)
            done = real([sys.executable, "-IS", str(GATEWAY), str(self.directory / "api.sock")],
                                  input=input, capture_output=True, timeout=30)
            return Done(done.returncode, done.stdout, done.stderr)

        run = patch.object(exec_ssh.subprocess, "run", side_effect=forced)
        run.start()
        self.addCleanup(run.stop)
        with patch.object(serve, "_page", return_value=b"<html><head></head></html>"):
            self.server = started(self, serve.handler(serve.Hub(FakeProduct(), "build"), frozenset({"here:1"}),
                                                      serve.Options(remote=self.remote)))

    def token(self):
        page = ask(self, self.server, "GET", "/").read().decode()
        return re.search(r'name="trade-paper-token" content="([^"]+)"', page)[1]

    def test_a_read_reaches_the_remote_live_control(self):
        result = ask(self, self.server, "GET", "/api/exec/remote/live")
        self.assertEqual((result.status, json.loads(result.read())), (200, {"ok": True, "data": {"runs": []}}))
        self.assertEqual(self.live, [("GET", "/api/live", b"", "live-control")])

    def test_a_paper_read_reaches_the_remote_paper_controller(self):
        result = ask(self, self.server, "GET", "/api/exec/remote/paper/runs")
        self.assertEqual((result.status, json.loads(result.read())), (200, {"runs": [], "memory": {}}))
        self.assertEqual(self.paper, ["/api/paper/runs"])

    def test_an_action_needs_the_page_and_live_actions_stop_at_the_host(self):
        body = b'{"request_id":"abcdefgh"}'
        refused = ask(self, self.server, "POST", "/api/exec/remote/live/runs/r/stop", body)
        self.assertEqual(refused.status, 403)
        stale = ask(self, self.server, "POST", "/api/exec/remote/live/runs/r/stop", body,
                    **{"Sec-Fetch-Site": "same-origin", serve.PAPER_TOKEN: "stale"})
        self.assertEqual((stale.status, stale.headers[serve.PAPER_TOKEN]), (403, self.token()))
        self.assertEqual(self.sent, [])
        result = ask(self, self.server, "POST", "/api/exec/remote/live/runs/r/stop", body,
                     **{"Sec-Fetch-Site": "same-origin", serve.PAPER_TOKEN: self.token()})
        self.assertEqual((result.status, json.loads(result.read())["error"]["code"]), (403, "EXEC_LIVE_READ_ONLY"))
        self.assertEqual([seen[:2] for seen in self.live], [("GET", "/api/live")], "only its listing")

    def test_no_registration_answers_unconfigured(self):
        with patch.object(serve, "_page", return_value=b"<html><head></head></html>"):
            server = started(self, serve.handler(serve.Hub(FakeProduct(), "build"), frozenset({"here:1"}), serve.Options()))
        result = ask(self, server, "GET", "/api/exec/remote/paper/runs")
        self.assertEqual((result.status, json.loads(result.read())["error"]["code"]), (503, "EXEC_REMOTE_UNCONFIGURED"))
        self.assertEqual(self.sent, [])

RUN = {"candidate": {"strategy_id": "s", "revision": 2}, "source": {"source_sha256": "a" * 64}, "symbols": ["BTCUSDT"]}
RECONCILED = {"state": "reconciled", "paper_id": 7, "source_sha256": "a" * 64, "replay_code": {"commit": "c"}}
PREPARE = {"request_id": "abcdefgh", "run_id": "r", "candidate": "s@2", "symbols": ["BTCUSDT"],
           "credential_ref": "k", "config": {"environment": "demo", "leverage": "3"}}
MATERIAL = {"format": "m", "source_text": "s" * (5 << 20)}  # past any other answer's limit (shared.exec_ssh.MAX_ANSWER)


class RemoteLiveTests(Sockets):
    """D2 (docs/plans/remote-execution-ssh-20261220.zh.md §4): the workstation adds the research checks this
    computer's research-only Live control reads, and the page cannot."""

    def setUp(self):
        super().setUp()
        self.host = answering(self, self.directory / "live.sock", {
            "/api/live": (200, {"ok": True, "data": {"execution_only": True}}),
            "/api/live/runs/r": (200, {"ok": True, "data": RUN}),
            "/api/live/runs": (200, {"ok": True, "data": {}}), "/api/live/runs/r/start": (200, {"ok": True, "data": {}})})
        self.local = answering(self, self.directory / "admission.sock", {
            "/api/live/candidates/s/2/material/3/BTCUSDT": (200, {"ok": True, "data": MATERIAL}),
            "/api/live/candidates/s/2/paper/BTCUSDT": (200, {"ok": True, "data": RECONCILED}),
            "/api/live/candidates/s/2": (200, {"ok": True, "data": {"candidate": "s@2"}})})
        listen(self, self.directory / "api.sock", self.directory / "live.sock")
        real = subprocess.run

        def forced(command, *, input, **kwargs):
            done = real([sys.executable, "-IS", str(GATEWAY), str(self.directory / "api.sock")],
                        input=input, capture_output=True, timeout=30)
            return Done(done.returncode, done.stdout, done.stderr)

        run = patch.object(exec_ssh.subprocess, "run", side_effect=forced)
        run.start()
        self.addCleanup(run.stop)
        self.server = self.page(self.directory / "admission.sock")

    def page(self, admission):
        with patch.object(serve, "_page", return_value=b"<html><head></head></html>"):
            return started(self, serve.handler(serve.Hub(FakeProduct(), "build"), frozenset({"here:1"}),
                                               serve.Options(remote=registered(Path(tempfile.mkdtemp(
                                                   dir=self.directory))), admission=admission)))

    def post(self, path, body, server=None):
        server = server or self.server
        page = ask(self, server, "GET", "/").read().decode()
        token = re.search(r'name="trade-paper-token" content="([^"]+)"', page)[1]
        self.assertIn('name="trade-live" content="remote"', page)
        result = ask(self, server, "POST", path, json.dumps(body).encode(),
                     **{"Sec-Fetch-Site": "same-origin", serve.PAPER_TOKEN: token})
        return result.status, json.loads(result.read())

    def test_a_preparation_carries_the_material_this_computer_read(self):
        self.assertEqual(self.post("/api/exec/remote/live/runs", PREPARE)[0], 200)
        self.assertEqual(self.local, [("GET", "/api/live/candidates/s/2/material/3/BTCUSDT", None)])
        self.assertEqual(self.host[-1], ("POST", "/api/live/runs", {**PREPARE, "dossier": MATERIAL}))

    def test_a_start_carries_the_reconciled_paper_run_and_the_passphrase(self):
        body = {"request_id": "abcdefgh", "confirm_real_orders": "a" * 64, "passphrase": "p"}
        self.assertEqual(self.post("/api/exec/remote/live/runs/r/start", body)[0], 200)
        paper = {"paper_id": 7, "state": "reconciled", "source_sha256": "a" * 64, "symbols": ["BTCUSDT"],
                 "replay_code": {"commit": "c"}}
        self.assertEqual(self.host[-1], ("POST", "/api/live/runs/r/start", {**body, "paper": paper}))

    def test_a_first_start_without_a_reconciled_paper_run_is_refused_here(self):
        """Before the passphrase reaches the host."""
        RUN["source"] = {"source_sha256": "b" * 64}
        self.addCleanup(RUN.__setitem__, "source", {"source_sha256": "a" * 64})
        status, value = self.post("/api/exec/remote/live/runs/r/start",
                                  {"request_id": "abcdefgh", "confirm_real_orders": "b" * 64, "passphrase": "p"})
        self.assertEqual((status, value["error"]["code"]), (400, "LIVE_PAPER_UNRECONCILED"))
        self.assertEqual([seen[:2] for seen in self.host], [("GET", "/api/live/runs/r")])

    def test_a_restart_reads_nothing_here_and_names_no_paper_run(self):
        RUN["host"] = {"mode": "reconcile", "started": True}  # its latest launch reconciled it
        self.addCleanup(RUN.pop, "host")
        self.assertEqual(self.post("/api/exec/remote/live/runs/r/start",
                                   {"request_id": "abcdefgh", "confirm_real_orders": "a" * 64})[0], 200)
        self.assertEqual(self.local, [])
        self.assertEqual((self.host[-1][2]["paper"], self.host[-1][2]["passphrase"]), (None, None))

    def test_the_page_cannot_send_research_checks(self):
        for path, body in (("/api/exec/remote/live/runs", {**PREPARE, "dossier": {}}),
                           ("/api/exec/remote/live/runs", [PREPARE]),
                           ("/api/exec/remote/live/runs/r/start", {"request_id": "abcdefgh", "paper": None})):
            with self.subTest(path=path):
                status, value = self.post(path, body)
                self.assertEqual((status, value["error"]["code"]), (400, "EXEC_REQUEST"))
        self.assertEqual((self.host, self.local), ([], []))

    def test_candidate_reads_stay_on_this_computer(self):
        result = ask(self, self.server, "GET", "/api/exec/remote/live/candidates/s/2")
        self.assertEqual((result.status, json.loads(result.read())["data"]), (200, {"candidate": "s@2"}))
        self.assertEqual((self.host, len(self.local)), ([], 1))

    def test_no_local_control_sends_nothing(self):
        for admission in (None, self.directory / "absent.sock"):
            with self.subTest(admission=admission):
                status, value = self.post("/api/exec/remote/live/runs", PREPARE, self.page(admission))
                self.assertEqual((status, value["error"]["code"]), (503, "EXEC_ADMISSION_UNAVAILABLE"))
        self.assertEqual([seen for seen in self.host if seen[0] == "POST"], [])

    def test_the_local_controls_refusal_reaches_the_page_and_nothing_the_host(self):
        status, value = self.post("/api/exec/remote/live/runs", {**PREPARE, "config": {"leverage": "4"}})
        self.assertEqual((status, value["error"]["code"]), (404, "NOT_FOUND"))
        self.assertEqual(self.host, [])


if __name__ == "__main__":
    unittest.main()
