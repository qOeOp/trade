"""The release host's committed release: the execution interface its Paper and Live are read through, and the reader
profiles its Live controls mount. The Docker boundary is DockerHost's."""

import json
from pathlib import Path

from .durable import durable_json
from .refusals import ReaderFailure
from .release_host import EXEC, EXEC_SOCKET, DockerHost, answered


# Only selected public response facts cross the probe boundary. Never print a nonce, cookie or key. A reader that
# does not answer 200 gives its HTTP status, or the class of the error that stopped the read, never its body.
PROBE = """import http.client,json,socket,sys
path,listener=sys.argv[1:]
class Unix(http.client.HTTPConnection):
 def connect(self):
  self.sock=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM); self.sock.settimeout(15); self.sock.connect(listener)
c=Unix("exec",timeout=15)
try:
 c.request("GET",path)
 with c.getresponse() as r:
  d=json.load(r) if r.status==200 else None
 if r.status!=200: out={"status":r.status}
 else:
  if path=="/api/paper/runs": out={"status":r.status,"starting":len(d.get("starting",[])),"runs":[{"id":x["paper_id"],"candidate":x["candidate"],"state":x["state"],"containers":len(x.get("containers",[])),"last":x.get("readings",{}).get("last_bar_ns"),"start":x.get("readings",{}).get("input_start_ns"),"recovery":(x.get("recovery") or {}).get("code"),"unprotected":[u.get("position_id") for u in x.get("unprotected") or []],**{k:(x.get("seal") or {}).get(k) for k in ("stop_reason","stopped_ns","reasons")},"parity":{k:(x.get("parity") or {}).get(k) for k in ("state","boundary","reason","failures")}} for x in d["runs"]]}
  else: out={"status":r.status,"ok":d.get("ok",True)}
except Exception as e:
 out={"status":None,"error":type(e).__name__}
finally:
 c.close()
print(json.dumps(out))
"""


def reader_profiles(directory: Path) -> None:
    """The research and Paper reader profiles a Live control reads: the readers volume holds each database's reader
    account. Live admission reads the Paper runs through its own (live/reconcile.py)."""
    for name in ("research", "paper"):
        durable_json(directory / f"{name}.json", {"name": name, "holds": name, "kind": None, "database": name,
                                                  "service": "/run/trade/ledger-readers"})


class ExecHost(DockerHost):
    def prepare(self) -> None:
        self.state.mkdir(mode=0o700, parents=True, exist_ok=True)
        reader_profiles(self.state / "profiles")

    def exec_probe(self, path: str) -> dict:
        """PROBE's facts at `path` read through the execution interface (EXEC), as the trade-exec account reads it:
        the committed release's Live control and the Paper router. One that is not running is named, as
        remote/README.md (Execution over SSH) says to start it once."""
        if self.follower(EXEC) is None:
            raise ReaderFailure("execution interface", path, "not running")
        return json.loads(self.docker("exec", EXEC, "python3", "-c", PROBE, path, EXEC_SOCKET, timeout=25))

    def exec_health(self, live: bool = True) -> None:
        """The committed release through the execution interface: Paper's health and, unless `live` is False, the Live
        listing: a caller holding the Live account lock (Live barrier) would wait on itself there, since the listing
        reads under that lock (live/state.py reading)."""
        for path in ("/api/paper/health", *(["/api/live"] if live else [])):
            value = self.exec_probe(path)
            if value.get("status") != 200 or not value.get("ok", True):
                raise ReaderFailure("execution interface", path, answered(value) if value.get("status") != 200
                                    else "not ok")
