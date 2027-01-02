"""Execution over SSH (docs/plans/remote-execution-ssh-20261220.zh.md §3, matrix T1-T4, B1): the workstation's
`ssh` client, the host's forced-command gateway and the execution interface's socket, each refusing what it must,
and the three together carrying one request end to end. `ssh` itself is replaced by running the gateway as sshd's
forced command would."""

import base64
import gzip
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import parse_qsl, urlsplit

from deploy import live_configuration, release_host
from deploy.live_host import LiveHost

from tests.helpers import http_service, serving
from tests.research_graph.test_serve import ask, page_server, page_token, serve, url_of
from research_graph import exec_listener, exec_remote, live_proxy, machines
from shared import exec_ssh
from shared.http import UnixConnection

GATEWAY = Path(__file__).resolve().parents[2] / "deploy" / "remote" / "exec-gateway"


def service(test, path, status=200, payload=b'{"ok":true,"data":{}}'):
    """A service on the Unix socket `path` giving every request the same answer; what it was asked."""
    seen = []
    http_service(test.addCleanup, lambda method, route, body, headers: seen.append(
        (method, route, body, headers.get("Host"))) or (status, payload), path)
    return seen


def listen(test, path, live, paper=None):
    """The execution interface at `path`, forwarding Live to the socket `live` as if its release were committed."""
    serving(test.addCleanup, exec_listener.bind(path, lambda: live, paper))


def control(directory, kind) -> Path:
    """The socket of a Live control of the snapshot format `kind`, where a release writes both (deploy/live_host.py)."""
    (directory / "socket").mkdir(parents=True)
    (directory / "configuration.json").write_text(json.dumps({"format": kind}))
    return directory / "socket" / "control.sock"


def answering(test, path, answers):
    """A service on the Unix socket `path` answering each route from `answers` (else 404); what it was asked."""
    seen = []

    def answer(method, route, body, _headers):
        seen.append((method, route, json.loads(body) if body else None))
        return answers.get(route, (404, {"ok": False, "error": {"code": "NOT_FOUND", "message": "x"}}))
    http_service(test.addCleanup, answer, path)
    return seen


def call(test, path, method, route, body=None):
    """The status and the JSON answer of the execution interface or a control at the socket `path`."""
    response = sent(test, path, method, route, body)
    return response.status, json.loads(response.read())


def sent(test, path, method, route, body=None):
    connection = UnixConnection(path, 30)
    test.addCleanup(connection.close)
    connection.request(method, route, body=body, headers={"Content-Type": "application/json"})
    return connection.getresponse()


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
        live = control(self.directory / "full", live_configuration.CONTROL)
        self.live = service(self, live)
        self.paper = []
        upstream = http_service(self.addCleanup, lambda method, route, body, headers: self.paper.append(
            (method, route, body, headers.get("Host"))) or (200, {"ok": True, "runs": []}))
        self.path = self.directory / "api.sock"
        listen(self, self.path, live, url_of(upstream))

    def call(self, method, path, body=None):
        return call(self, self.path, method, path, body)

    def test_live_is_read_only_beside_a_control_that_asks_no_passphrase(self):
        """B1: a Live action over SSH would have no human step: the Web's sign-in is not on this socket."""
        configuration = self.directory / "full" / "configuration.json"
        for path, written in (("/api/live/runs/example/start", None), ("/api/live/credentials", None), ("/api/live/notify", None),
                              ("/api/live/runs/example/stop", "{"), ("/api/live/runs/example/stop", "[]"),
                              ("/api/live/runs/example/stop", "{}"), ("/api/live/runs/example/stop", "")):
            with self.subTest(path=path, written=written):
                if written == "":
                    configuration.unlink()
                elif written is not None:
                    configuration.write_text(written)
                status, body = self.call("POST", path, b'{"request_id":"abcdefgh"}')
                self.assertEqual((status, body["error"]["code"]), (403, "EXEC_LIVE_READ_ONLY"))
        self.assertEqual(self.live, [])

    def test_a_stop_reaches_an_execution_only_control_that_cannot_list_its_runs(self):
        """#6985: a listing waits for the account lock; the stop is sent without one."""
        stopped = threading.Event()
        self.addCleanup(stopped.set)
        for name, late in (("refused", False), ("late", True)):  # answers 503 at once; only once the stop has come
            live, path, seen = control(self.directory / name, live_configuration.EXECUTION), self.directory / f"{name}.sock", []

            def answer(method, route, body, _headers, seen=seen, late=late):
                seen.append((method, route, json.loads(body) if body else None))
                if method == "POST":
                    stopped.set()
                    return 200, {"ok": True, "data": {}}
                if late:
                    stopped.wait(5)
                return 503, {"ok": False, "error": {"code": "LIVE_RECORD_UNAVAILABLE", "message": "x"}}
            http_service(self.addCleanup, answer, live)
            listen(self, path, live)
            stopped.clear()
            with self.subTest(name):
                self.assertEqual(call(self, path, "POST", "/api/live/runs/r/stop", b'{"request_id":"abcdefgh"}')[0], 200)
                self.assertEqual(seen, [("POST", "/api/live/runs/r/stop", {"request_id": "abcdefgh"})])
        self.assertEqual(exec_listener.EXECUTION, live_configuration.EXECUTION)

    def test_live_actions_are_forwarded_beside_an_execution_only_control(self):
        """A preparation may carry its material, the others stay small; at most two are read at once."""
        live = control(self.directory / "exec", live_configuration.EXECUTION)
        seen = answering(self, live, {
            "/api/live/runs": (200, {"ok": True, "data": {}}), "/api/live/runs/r/start": (200, {"ok": True, "data": {}})})
        path = self.directory / "writes.sock"
        listen(self, path, live)

        def post(route, body):
            return call(self, path, "POST", route, body)
        self.assertEqual(post("/api/live/runs/r/start", b'{"request_id":"abcdefgh"}')[0], 200)
        self.assertEqual(post("/api/live/runs", b'{"dossier":"' + b"x" * (8 * 1024 * 1024) + b'"}')[0], 200)
        self.assertEqual(post("/api/live/runs/r/start", b'{"x":"' + b"x" * live_proxy.MAX_BODY + b'"}')[0], 413)
        self.assertEqual(post("/api/live/runs", b"x" * (exec_listener.MATERIAL_BODY + 1))[0], 413)
        writes = lambda: [found[1] for found in seen if found[0] == "POST"]
        self.assertEqual(writes(), ["/api/live/runs/r/start", "/api/live/runs"])
        for _ in range(2):
            exec_listener.LARGE.acquire()
        try:  # a large body still being written reads the answer, not a broken pipe
            status, body = post("/api/live/runs", b'{"dossier":"' + b"x" * (8 * 1024 * 1024) + b'"}')
        finally:
            for _ in range(2):
                exec_listener.LARGE.release()
        self.assertEqual((status, body["error"]["code"]), (503, "EXEC_BUSY"))
        self.assertEqual(len(writes()), 2)
        self.assertEqual(post("/api/live/runs", b"{}")[0], 200, "a refused one holds no slot")

    def test_paper_reads_and_actions_are_forwarded_with_the_routers_host(self):
        self.assertEqual(self.call("POST", "/api/paper/runs", b'{"op_id":"x"}')[0], 200)
        self.assertEqual(self.paper[0][:3], ("POST", "/api/paper/runs", b'{"op_id":"x"}'))
        self.assertTrue(self.paper[0][3].startswith("127.0.0.1:"))

    def test_every_answer_is_kept_by_no_cache_and_never_sniffed(self):
        for method, path in (("GET", "/api/live"), ("GET", "/"), ("PUT", "/api/paper/runs")):
            with self.subTest(path=path):
                response = sent(self, self.path, method, path, b"{}" if method == "PUT" else None)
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
        self.assertEqual(self.call("PUT", "/api/paper/runs/1/stop", b"{}")[0], 405)
        connection = UnixConnection(self.path, 5)
        self.addCleanup(connection.close)
        connection.putrequest("POST", "/api/paper/runs/1/stop")
        connection.putheader("Content-Length", str(live_proxy.MAX_BODY + 1))
        connection.endheaders()
        self.assertEqual(connection.getresponse().status, 413)
        # a body the answer refuses is still read: the refusal, not a broken pipe, reaches a client still writing
        self.assertEqual(self.call("POST", "/api/paper/runs/1/stop", b"x" * (4 * live_proxy.MAX_BODY))[0], 413)
        self.assertEqual(self.call("OPTIONS", "/api/paper/runs/1/stop", b"x" * (3 * live_proxy.MAX_BODY))[0], 413)
        self.assertEqual(self.call("OPTIONS", "/api/paper/runs/1/stop", b"{}")[0], 405)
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
            status, body = call(self, path, "GET", route)
            self.assertEqual((status, body["error"]["code"]), (503, code))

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
        serving(self.addCleanup, exec_listener.bind(path, lambda: exec_listener.committed_live(state), None))
        status, body = call(self, path, "GET", "/api/live")
        self.assertEqual((status, body["error"]["code"]), (503, "LIVE_NOT_CONFIGURED"))

    def test_a_socket_left_behind_is_replaced_and_nothing_else_is(self):
        other = self.directory / "file"
        other.write_text("keep")
        with self.assertRaises(RuntimeError):
            exec_listener.bind(other, None, None)
        self.assertEqual(other.read_text(), "keep")


KEY = "AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl"
OTHER_KEY = "AAAAC3NzaC1lZDI1NTE5AAAAIAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"


def registered(directory: Path, name="box", key=KEY, **value) -> Path:
    """A machine registered as `name`, among the others under `directory`; where they are registered."""
    root = directory / "remote"
    remote = root / name
    remote.mkdir(parents=True)
    host = f"{name}.example"
    (remote / "host.json").write_text(json.dumps({"host": host, "port": 22, "user": "trade-exec", **value}))
    (remote / "known_hosts").write_text(f"{host} ssh-ed25519 {key}\n")
    (remote / "id_ed25519").write_text("key")
    return root


class Done:
    def __init__(self, returncode=0, stdout=b"", stderr=b""):
        self.returncode, self.stdout, self.stderr = returncode, stdout, stderr


def forced_command(test, path) -> list:
    """`ssh` runs the gateway to the execution interface at `path`, as sshd's forced command does; each command sent."""
    sent, real = [], subprocess.run

    def forced(command, *, input, **kwargs):
        sent.append(command)
        done = real([sys.executable, "-IS", str(GATEWAY), str(path)], input=input, capture_output=True, timeout=30)
        return Done(done.returncode, done.stdout, done.stderr)
    test.enterContext(patch.object(exec_ssh.subprocess, "run", side_effect=forced))
    return sent


class ClientTests(Sockets):
    def test_ssh_uses_only_the_registered_key_and_host_key(self):
        remote = exec_ssh.Remote.load(registered(self.directory), "box")
        command = remote.command()
        self.assertEqual(command[:4], ["ssh", "-F", "/dev/null", "-T"])
        for option in ("StrictHostKeyChecking=yes", "IdentitiesOnly=yes", "IdentityAgent=none", "BatchMode=yes",
                       "ControlMaster=no", "ClearAllForwardings=yes", "UpdateHostKeys=no",
                       f"UserKnownHostsFile={remote.known_hosts}", f"IdentityFile={remote.key}"):
            self.assertIn(option, command)
        self.assertEqual(command[-3:], ["--", "box.example", "trade-exec-request"])

    def test_registration_must_be_whole(self):
        for value in ({"host": "-oProxyCommand=x"}, {"port": 0}, {"port": "22"}, {"user": "root;x"}, {"extra": 1}):
            with self.subTest(value=value), tempfile.TemporaryDirectory(dir="/tmp") as scratch:
                with self.assertRaises(exec_ssh.RemoteRefusal) as refused:
                    exec_ssh.Remote.load(registered(Path(scratch), **value), "box")
                self.assertEqual(refused.exception.code, "EXEC_REMOTE_UNCONFIGURED")
        with self.assertRaises(exec_ssh.RemoteRefusal):
            exec_ssh.Remote.load(self.directory / "absent", "box")

    def test_only_a_confirmed_machine_is_registered(self):
        """One proposed and not confirmed waits under a hidden name (paper.machines), which no request can name."""
        root = registered(self.directory)
        registered(self.directory, "alpha")
        (root / "box").rename(root / ".box")
        (root / "host.json").write_text("{}")  # the single registration of earlier versions, not read
        self.assertEqual(exec_ssh.names(root), ["alpha"])
        for name in (".box", "box", "../remote/alpha", "", "Alpha"):
            with self.subTest(name=name), self.assertRaises(exec_ssh.RemoteRefusal) as refused:
                exec_ssh.Remote.load(root, name)
            self.assertEqual(refused.exception.code, "EXEC_REMOTE_UNCONFIGURED")
        self.assertEqual(exec_ssh.names(None), [])

    def test_host_key_mismatch_and_unconfirmed_answers(self):
        """T1, T4: nothing from ssh's own error output reaches the page."""
        remote = exec_ssh.Remote.load(registered(self.directory), "box")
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
                self.assertNotIn("box.example", refused.exception.message)
                self.assertIn("box", refused.exception.message, "which machine")

        def timeout(*args, **kwargs):
            raise subprocess.TimeoutExpired("ssh", 1)
        with self.assertRaises(exec_ssh.RemoteRefusal) as refused:
            exec_ssh.send(remote, "GET", "/api/live", None, run=timeout)
        self.assertEqual(refused.exception.code, "EXEC_RESPONSE_UNKNOWN")


    def test_a_service_uid_without_a_passwd_entry_is_named_for_ssh_alone(self):
        """ssh exits without a passwd entry for its uid; the service containers run as TRADE_UID, which has none."""
        remote = exec_ssh.Remote.load(registered(self.directory), "box")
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
        self.paper = []
        upstream = http_service(self.addCleanup, lambda _method, route, *_: self.paper.append(route) or (
            200, {"runs": [], "memory": {}}))  # Paper's answers carry no "ok"
        listen(self, self.directory / "api.sock", self.directory / "live.sock", url_of(upstream))
        self.sent = forced_command(self, self.directory / "api.sock")
        self.server = page_server(self, remote=registered(self.directory))

    def test_a_read_reaches_the_remote_live_control(self):
        result = ask(self, self.server, "GET", "/api/exec/remote/box/live")
        self.assertEqual((result.status, json.loads(result.read())), (200, {"ok": True, "data": {"runs": []}}))
        self.assertEqual(self.live, [("GET", "/api/live", b"", "live-control")])

    def test_a_paper_read_reaches_the_remote_paper_controller(self):
        result = ask(self, self.server, "GET", "/api/exec/remote/box/paper/runs")
        self.assertEqual((result.status, json.loads(result.read())), (200, {"runs": [], "memory": {}}))
        self.assertEqual(self.paper, ["/api/paper/runs"])

    def test_an_action_needs_the_page_and_live_actions_stop_at_the_host(self):
        body = b'{"request_id":"abcdefgh"}'
        refused = ask(self, self.server, "POST", "/api/exec/remote/box/live/runs/r/stop", body)
        self.assertEqual(refused.status, 403)
        stale = ask(self, self.server, "POST", "/api/exec/remote/box/live/runs/r/stop", body,
                    **{"Sec-Fetch-Site": "same-origin", serve.PAPER_TOKEN: "stale"})
        self.assertEqual((stale.status, stale.headers[serve.PAPER_TOKEN]), (403, page_token(self, self.server)))
        self.assertEqual(self.sent, [])
        result = ask(self, self.server, "POST", "/api/exec/remote/box/live/runs/r/stop", body,
                     **{"Sec-Fetch-Site": "same-origin", serve.PAPER_TOKEN: page_token(self, self.server)})
        self.assertEqual((result.status, json.loads(result.read())["error"]["code"]), (403, "EXEC_LIVE_READ_ONLY"))
        self.assertEqual(self.live, [])

    def test_no_registration_answers_unconfigured(self):
        result = ask(self, page_server(self), "GET", "/api/exec/remote/box/paper/runs")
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
        live = control(self.directory / "exec", live_configuration.EXECUTION)
        self.host = answering(self, live, {
            "/api/live": (200, {"ok": True, "data": {"execution_only": True}}),
            "/api/live/runs/r": (200, {"ok": True, "data": RUN}),
            "/api/live/runs": (200, {"ok": True, "data": {}}), "/api/live/runs/r/start": (200, {"ok": True, "data": {}})})
        self.local = answering(self, self.directory / "admission.sock", {
            "/api/live/candidates/s/2/material/3/BTCUSDT": (200, {"ok": True, "data": MATERIAL}),
            "/api/live/candidates/s/2/paper/BTCUSDT": (200, {"ok": True, "data": RECONCILED}),
            "/api/live/machines/box/runs/r/compare": (200, {"ok": True, "data": {"compare": {"day": "2026-11-11", "state": "done"}}}),
            "/api/live/candidates/s/2": (200, {"ok": True, "data": {"candidate": "s@2"}})})
        listen(self, self.directory / "api.sock", live)
        forced_command(self, self.directory / "api.sock")
        self.server = self.page(self.directory / "admission.sock")

    def page(self, admission):
        return page_server(self, remote=registered(Path(tempfile.mkdtemp(dir=self.directory))), admission=admission)

    def post(self, path, body, server=None):
        server = server or self.server
        self.assertIn(b'name="trade-live" content="remote"', ask(self, server, "GET", "/").read())
        result = ask(self, server, "POST", path, json.dumps(body).encode(),
                     **{"Sec-Fetch-Site": "same-origin", serve.PAPER_TOKEN: page_token(self, server)})
        return result.status, json.loads(result.read())

    def test_a_preparation_carries_the_material_this_computer_read(self):
        self.assertEqual(self.post("/api/exec/remote/box/live/runs", PREPARE)[0], 200)
        self.assertEqual(self.local, [("GET", "/api/live/candidates/s/2/material/3/BTCUSDT", None)])
        self.assertEqual(self.host[-1], ("POST", "/api/live/runs", {**PREPARE, "dossier": MATERIAL}))

    def test_a_start_carries_the_reconciled_paper_run_and_the_passphrase(self):
        body = {"request_id": "abcdefgh", "confirm_real_orders": "a" * 64, "passphrase": "p"}
        self.assertEqual(self.post("/api/exec/remote/box/live/runs/r/start", body)[0], 200)
        paper = {"paper_id": 7, "state": "reconciled", "source_sha256": "a" * 64, "symbols": ["BTCUSDT"],
                 "replay_code": {"commit": "c"}}
        self.assertEqual(self.host[-1], ("POST", "/api/live/runs/r/start", {**body, "paper": paper}))

    def test_a_first_start_without_a_reconciled_paper_run_is_refused_here(self):
        """Before the passphrase reaches the host."""
        RUN["source"] = {"source_sha256": "b" * 64}
        self.addCleanup(RUN.__setitem__, "source", {"source_sha256": "a" * 64})
        status, value = self.post("/api/exec/remote/box/live/runs/r/start",
                                  {"request_id": "abcdefgh", "confirm_real_orders": "b" * 64, "passphrase": "p"})
        self.assertEqual((status, value["error"]["code"]), (400, "LIVE_PAPER_UNRECONCILED"))
        self.assertEqual([seen[:2] for seen in self.host], [("GET", "/api/live/runs/r")])

    def test_an_answer_that_is_no_success_is_not_read_as_the_run(self):
        """Even with a run in it: read as a started one, its start would go to the host without the Paper check."""
        for status, ok, shown in ((409, True, 409), (200, False, 502)):
            answer = status, {"ok": ok, "data": {**RUN, "host": {"started": True}}, "error": {"code": "LIVE_X", "message": "x"}}
            with self.subTest(status=status, ok=ok), patch.object(exec_remote, "send", return_value=answer) as send:
                found, value = self.post("/api/exec/remote/box/live/runs/r/start",
                                         {"request_id": "abcdefgh", "confirm_real_orders": "a" * 64, "passphrase": "p"})
                self.assertEqual((found, value["error"]["code"], send.call_count), (shown, "LIVE_X", 1))

    def test_a_restart_reads_nothing_here_and_names_no_paper_run(self):
        RUN["host"] = {"mode": "reconcile", "started": True}  # its latest launch reconciled it
        self.addCleanup(RUN.pop, "host")
        self.assertEqual(self.post("/api/exec/remote/box/live/runs/r/start",
                                   {"request_id": "abcdefgh", "confirm_real_orders": "a" * 64})[0], 200)
        self.assertEqual(self.local, [])
        self.assertEqual((self.host[-1][2]["paper"], self.host[-1][2]["passphrase"]), (None, None))

    def test_the_page_cannot_send_research_checks(self):
        for path, body in (("/api/exec/remote/box/live/runs", {**PREPARE, "dossier": {}}),
                           ("/api/exec/remote/box/live/runs", [PREPARE]),
                           ("/api/exec/remote/box/live/runs/r/start", {"request_id": "abcdefgh", "paper": None})):
            with self.subTest(path=path):
                status, value = self.post(path, body)
                self.assertEqual((status, value["error"]["code"]), (400, "EXEC_REQUEST"))
        self.assertEqual((self.host, self.local), ([], []))

    def test_a_runs_view_carries_this_computers_comparison_and_is_shown_without_one(self):
        """An execution-only host compares nothing (live.remote)."""
        for server, found in ((self.server, {"day": "2026-11-11", "state": "done"}), (self.page(None), None)):
            with self.subTest(found=found):
                result = ask(self, server, "GET", "/api/exec/remote/box/live/runs/r")
                value = json.loads(result.read())["data"]
                self.assertEqual((result.status, value["symbols"], value.get("compare")), (200, ["BTCUSDT"], found))

    def test_of_the_machines_own_comparison_and_this_computers_the_later_is_shown(self):
        here = {"day": "2026-11-11", "state": "done"}
        for day, shown in (("2026-11-10", "2026-11-11"), ("2026-11-12", "2026-11-12")):  # the host's, from before it only executed
            with self.subTest(day=day), patch.object(exec_remote, "_read", lambda *_: {"compare": here}):
                answer = exec_remote._compared((200, {"data": {"compare": {"day": day}}}), None, "box", "r")
                self.assertEqual(answer[1]["data"]["compare"]["day"], shown)

    def test_candidate_reads_stay_on_this_computer(self):
        result = ask(self, self.server, "GET", "/api/exec/live/candidates/s/2")
        self.assertEqual((result.status, json.loads(result.read())["data"]), (200, {"candidate": "s@2"}))
        self.assertEqual((self.host, len(self.local)), ([], 1))
        named = ask(self, self.server, "GET", "/api/exec/remote/box/live/candidates/s/2")
        self.assertEqual((named.status, self.host), (404, []))

    def test_no_local_control_sends_nothing(self):
        for admission in (None, self.directory / "absent.sock"):
            with self.subTest(admission=admission):
                status, value = self.post("/api/exec/remote/box/live/runs", PREPARE, self.page(admission))
                self.assertEqual((status, value["error"]["code"]), (503, "EXEC_ADMISSION_UNAVAILABLE"))
        self.assertEqual([seen for seen in self.host if seen[0] == "POST"], [])

    def test_the_local_controls_refusal_reaches_the_page_and_nothing_the_host(self):
        status, value = self.post("/api/exec/remote/box/live/runs", {**PREPARE, "config": {"leverage": "4"}})
        self.assertEqual((status, value["error"]["code"]), (404, "NOT_FOUND"))
        self.assertEqual(self.host, [])


    def test_the_real_account_is_started_on_one_machine_at_a_time(self):
        """Each host's own slot knows nothing of the others: a machine that holds the account, or cannot say, stops
        a real start here; a demo start, and a restart of the run that holds it, ask nobody."""
        root = registered(Path(tempfile.mkdtemp(dir=self.directory)))
        registered(root.parent, "alpha", OTHER_KEY)
        server = page_server(self, remote=root, admission=self.directory / "admission.sock")
        real, asked = exec_ssh.send, []
        other: dict = {"answer": None}
        self.addCleanup(RUN.pop, "config")
        self.addCleanup(RUN.pop, "host", None)

        def send(remote, method, path, body, **times):
            if remote.name != "alpha":
                return real(remote, method, path, body, **times)
            asked.append(path)
            if isinstance(other["answer"], Exception):
                raise other["answer"]
            return other["answer"]

        def listing(*runs):
            return 200, {"ok": True, "data": {"runs": list(runs)}}

        def start(**more):
            del self.host[:]
            status, value = self.post("/api/exec/remote/box/live/runs/r/start", {
                "request_id": "abcdefgh", "confirm_real_orders": "a" * 64, "passphrase": "p", **more}, server)
            sent = [found[2] for found in self.host if found[0] == "POST"]
            self.assertEqual(len(sent), status == 200)
            self.assertNotIn("unread", sent[0] if sent else {}, "the host knows no other machine")
            return value["error"]["code"] if status != 200 else None

        live, demo = {"environment": "live"}, {"environment": "demo"}
        held = {"run_id": "x", "host": {"account_owned": True}}
        down = exec_ssh.RemoteRefusal(503, "EXEC_REMOTE_UNAVAILABLE", "x")
        with patch.object(exec_remote, "send", side_effect=send):
            for config, answer, more, code in (
                    (live, listing(), {}, None),
                    (live, (503, {"ok": False, "error": {"code": "LIVE_NOT_CONFIGURED", "message": "x"}}), {}, None),
                    (live, listing({**held, "host": {"account_owned": False}, "config": live}), {}, None),
                    (live, listing({**held, "config": demo}), {}, None),
                    (live, listing({**held, "config": live}), {}, "EXEC_ACCOUNT_BUSY"),
                    (live, listing({**held, "config": live}), {"unread": ["alpha"]}, "EXEC_ACCOUNT_BUSY"),
                    (live, listing({"run_id": "x"}), {}, "EXEC_ACCOUNT_BUSY"),  # what it is not told counts against it
                    (live, listing({"run_id": "x", "host": {"account_owned": None, "state": None}}), {}, "EXEC_ACCOUNT_BUSY"),
                    # on a machine that never started a run: its slot has no journal yet, and it never traded
                    *((live, listing({"run_id": "x", "host": {"account_owned": None, "state": state}}), {}, None)
                      for state in ("prepared", "preflight_complete", "preflight_failed")),
                    (live, listing({"run_id": "x", "host": {"account_owned": None, "state": "interrupted"}}), {}, "EXEC_ACCOUNT_BUSY"),
                    (live, listing({"run_id": "x", "host": {"account_owned": True, "state": "prepared"}}), {}, "EXEC_ACCOUNT_BUSY"),
                    (live, (200, {"ok": True, "data": {}}), {}, "EXEC_ACCOUNT_UNREAD"),
                    (live, down, {}, "EXEC_ACCOUNT_UNREAD"),
                    (live, down, {"unread": ["other"]}, "EXEC_ACCOUNT_UNREAD"),
                    (live, down, {"unread": "alpha"}, "EXEC_REQUEST"),
                    (live, down, {"unread": ["alpha"]}, None)):
                RUN["config"], other["answer"] = config, answer
                with self.subTest(answer=str(answer), more=more):
                    self.assertEqual(start(**more), code)
            RUN["config"], other["answer"] = live, listing()
            with exec_remote.STARTING:  # a start on the real account whose answer has not come
                self.assertEqual(start(), "EXEC_ACCOUNT_BUSY")
                RUN["config"] = demo
                del asked[:]
                self.assertIsNone(start(), "a demo start waits for none")
            RUN["config"], RUN["host"] = live, {"started": True, "account_owned": True}
            self.assertIsNone(start())
            self.assertEqual(asked, [])


class FleetTests(Sockets):
    """/api/exec/machines: no machine slows or hides another (docs/plans/remote-machines-20261226.zh.md §2)."""

    def setUp(self):
        super().setUp()
        self.root = registered(self.directory)
        registered(self.directory, "alpha", OTHER_KEY)
        self.hold, self.down, self.asked = threading.Event(), False, []
        self.enterContext(patch.object(machines, "send", side_effect=self.send))
        self.addCleanup(self.finish, set(threading.enumerate()))
        self.fleet = machines.Fleet(self.root)

    def finish(self, before: set) -> None:
        """End this test's reads while `send` is still its own: a later one would ask the next test's machine."""
        self.hold.set()
        for thread in set(threading.enumerate()) - before:
            thread.join(10)
            self.assertFalse(thread.is_alive(), thread.name)

    def send(self, remote, method, path, body, **times):
        self.asked.append((remote.name, path))
        if remote.name == "alpha":
            self.hold.wait(10)
            if self.down:
                raise exec_ssh.RemoteRefusal(503, "EXEC_REMOTE_UNAVAILABLE", "alpha cannot be reached; nothing was sent.")
        return (200, {"runs": [remote.name]}) if "paper" in path else (200, {"ok": True, "data": {"runs": []}})

    def shown(self, until) -> dict:
        for _ in range(200):
            found = {one["name"]: one for one in self.fleet.listing()["machines"]}
            if until(found):
                return found
            threading.Event().wait(0.02)
        self.fail(f"not reached: {found}")

    def test_a_machine_that_hangs_neither_slows_nor_hides_the_others(self):
        found = self.shown(lambda shown: shown["box"]["live"]["at"])
        self.assertEqual(found["box"]["paper"]["value"], {"runs": ["box"]})
        self.assertEqual((found["alpha"]["reading"], found["alpha"]["paper"]["at"]), (True, None))
        self.assertEqual(sum(name == "alpha" for name, _ in self.asked), 1, "one read of a machine at a time")

    def test_a_machine_that_stops_answering_keeps_what_it_last_said(self):
        self.hold.set()
        first = self.fleet.machine("alpha")
        self.assertEqual((first["paper"]["value"], first["paper"]["error"]), ({"runs": ["alpha"]}, None))
        self.down = True
        del self.asked[:]
        found = self.fleet.machine("alpha")
        self.assertEqual(found["paper"], {**first["paper"], "error": {
            "code": "EXEC_REMOTE_UNAVAILABLE", "message": "alpha cannot be reached; nothing was sent."}})
        self.assertEqual(found["live"]["error"]["code"], "EXEC_REMOTE_UNAVAILABLE")
        self.assertEqual(self.asked, [("alpha", "/api/paper/runs")], "the second read would only wait as long")

    def test_a_machine_registered_again_starts_empty_and_a_broken_one_is_shown(self):
        self.fleet.machine("box")
        os.utime(self.root / "box" / "id_ed25519", ns=(1, 1))  # another login key, of the same machine
        with patch.object(threading.Thread, "start"):
            self.assertIsNone(self.fleet.listing()["machines"][1]["paper"]["value"])
        (self.root / "box" / "host.json").unlink()
        broken = self.fleet.listing()["machines"][1]
        self.assertEqual((broken["name"], broken["paper"]["error"]["code"]), ("box", "EXEC_REMOTE_UNCONFIGURED"))

    def test_the_page_reads_them_and_changes_none(self):
        self.hold.set()
        server = page_server(self, remote=self.root)
        result = ask(self, server, "GET", "/api/exec/machines")
        self.assertEqual([one["name"] for one in json.loads(result.read())["machines"]], ["alpha", "box"])
        one = ask(self, server, "GET", "/api/exec/machines/box")
        self.assertEqual(json.loads(one.read())["paper"]["value"], {"runs": ["box"]})
        self.assertEqual(ask(self, server, "GET", "/api/exec/machines/none").status, 503)
        self.assertEqual(ask(self, server, "GET", "/api/exec/machines", **{"Sec-Fetch-Site": "cross-site"}).status, 403)
        written = ask(self, server, "POST", "/api/exec/machines", b"{}",
                      **{"Sec-Fetch-Site": "same-origin", serve.PAPER_TOKEN: page_token(self, server)})
        self.assertEqual(written.status, 405)


class PartStreamTests(Sockets):
    """A remote run's stream, read from the machine in parts (exec_remote.stream)."""

    def read(self, answers) -> tuple[int, str, list[dict]]:
        asked, answers = [], iter(answers)

        def send(remote, method, path, body, **_times):
            asked.append(dict(parse_qsl(urlsplit(path).query)))
            found = next(answers)
            if isinstance(found, Exception):
                raise found
            if isinstance(found, dict):  # a part as the machine sent it
                return 200, found
            events, more = found
            data = base64.b64encode(gzip.compress(json.dumps([[k, at, json.dumps(v)] for k, at, v in events]).encode()))
            return 200, {"events": data.decode(), "more": more}
        root = self.directory / "remote"
        if not root.exists():
            registered(self.directory)
        with patch.object(exec_remote, "send", side_effect=send), patch.object(exec_remote, "PART_SECONDS", 0):
            answer = ask(self, page_server(self, remote=root), "GET", "/api/exec/remote/box/paper/runs/3/stream?symbol=BTCUSDT")
            return answer.status, answer.read().decode(), asked

    def test_it_sends_each_event_once_and_asks_from_what_it_sent(self):
        first = [["lines", "c1", [1]], ["loaded", "c1", {}], ["state", None, {"s": 1}],
                 ["readings", None, {"equity_from": 0, "equity": [1, 2]}]]
        same = [["resumed", None, True], ["lines", "c1", []], ["loaded", "c1", {}], ["state", None, {"s": 1}],
                ["readings", None, {"equity_from": 0, "equity": [1, 2]}]]
        last = [["resumed", None, True], ["lines", "c2", [2]], ["loaded", "c2", {}], ["end", None, {"status": "complete"}]]
        status, text, asked = self.read([(first, False), (same, False), (last, False)])
        self.assertEqual(status, 200)
        self.assertEqual([line[7:] for line in text.splitlines() if line.startswith("event: ")],
                         ["lines", "loaded", "state", "readings", "resumed", "lines", "loaded", "end"])
        self.assertEqual([(one["symbol"], one.get("at"), one["equity"]) for one in asked],
                         [("BTCUSDT", None, "0"), ("BTCUSDT", "c1", "2"), ("BTCUSDT", "c1", "2")])

    def test_a_part_no_machine_of_ours_sends_ends_it(self):
        good = ([["lines", "c1", [1]]], False)
        with patch.object(exec_remote, "PART_MAX", 1000):
            for bad in (([["lines", "c2", "x" * 2000]], False), ([["readings", None, {}]], False), ([[1, 2, 3]], False),
                        ([["readings", None, {"equity_from": float("inf"), "equity": []}]], False)):
                with self.subTest(bad=str(bad)[:40]):
                    status, text, asked = self.read([good, bad])
                    self.assertEqual((status, text.count("event: "), len(asked)), (200, 1, 2))
                    status, text, asked = self.read([bad])
                    self.assertEqual((status, json.loads(text)["error"]["code"], len(asked)), (502, "EXEC_RESPONSE_UNKNOWN", 1))
            for bad in ({}, {"events": "not base64"}, {"events": None}):
                with self.subTest(bad=bad):
                    self.assertEqual(self.read([bad])[0], 502)

    def test_a_machine_with_always_more_and_nothing_new_is_not_asked_without_pause(self):
        lost = exec_ssh.RemoteRefusal(503, "EXEC_REMOTE_UNAVAILABLE", "box cannot be reached; nothing was sent.")
        with patch.object(exec_remote.time, "sleep") as slept:
            self.read([([["lines", "c1", [1]]], True), ([["lines", "c2", [1]]], True), ([], True), ([], True), lost])
        self.assertEqual(slept.call_count, 2)

    def test_the_page_never_sends_a_machine_a_prepared_start(self):
        server = page_server(self, remote=registered(self.directory))
        with patch.object(exec_remote, "send") as sent:
            answer = ask(self, server, "POST", "/api/exec/remote/box/paper/runs", b"{}",
                         **{"Sec-Fetch-Site": "same-origin", serve.PAPER_TOKEN: page_token(self, server)})
            self.assertEqual((answer.status, sent.called), (400, False))

    def test_a_machine_that_stops_answering_ends_it(self):
        lost = exec_ssh.RemoteRefusal(503, "EXEC_REMOTE_UNAVAILABLE", "box cannot be reached; nothing was sent.")
        status, text, _ = self.read([([["lines", "c1", [1]]], False), lost])
        self.assertEqual((status, text.count("event: ")), (200, 1))

    def test_a_machine_that_does_not_answer_at_first_is_a_refusal(self):
        lost = exec_ssh.RemoteRefusal(503, "EXEC_REMOTE_UNAVAILABLE", "box cannot be reached; nothing was sent.")
        status, text, _ = self.read([lost])
        self.assertEqual((status, "EXEC_REMOTE_UNAVAILABLE" in text), (503, True))


if __name__ == "__main__":
    unittest.main()
