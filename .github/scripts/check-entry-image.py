"""Start the entry image as an Agent does (`docker run -i --rm`, no network, no Docker connection) and check that it
answers within the Agent's start timeout, names its version, lists `status` and the research tools, and refuses a
research call plainly when it cannot reach the services."""

import json
from pathlib import Path
import selectors
import subprocess
import sys
import time
import tomllib

START_SECONDS = 10  # Codex waits 10 s for an MCP server to start, Claude Code 30 s
ANSWER_SECONDS = 60  # any later answer; an image that never answers fails here, not at the job's timeout


def line_within(stream, seconds: float) -> str:
    """The next line of `stream`, or AssertionError after `seconds`."""
    with selectors.DefaultSelector() as selector:
        selector.register(stream, selectors.EVENT_READ)
        if not selector.select(timeout=seconds):
            raise AssertionError(f"the entry image did not answer within {seconds:.0f} s")
    return stream.readline()


def main(image: str) -> None:
    requests = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
            "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "ci", "version": "0"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "research_status", "arguments": {}}},
    ]
    started = time.monotonic()
    process = subprocess.Popen(["docker", "run", "-i", "--rm", "--network", "none", "--read-only", "--cap-drop", "ALL",
                                "--security-opt", "no-new-privileges", image],
                               stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    assert process.stdin and process.stdout
    answers: dict[int, dict] = {}
    for request in requests:
        process.stdin.write(json.dumps(request) + "\n")
        process.stdin.flush()
        if "id" not in request:
            continue
        while request["id"] not in answers:
            left = START_SECONDS - (time.monotonic() - started) if request["id"] == 1 else ANSWER_SECONDS
            line = line_within(process.stdout, max(left, 0.1))
            if not line:
                raise AssertionError(f"the entry image closed before answering {request['method']}")
            message = json.loads(line)
            if "id" in message:
                answers[message["id"]] = message
        if request["id"] == 1:
            elapsed = time.monotonic() - started
            assert elapsed < START_SECONDS, f"the entry image took {elapsed:.1f} s to answer initialize"
    process.stdin.close()
    process.wait(timeout=30)
    version = answers[1]["result"]["serverInfo"]["version"]
    expected = tomllib.loads((Path(__file__).resolve().parents[2] / "pyproject.toml").read_text())["project"]["version"]
    assert version == expected, f"the entry image says version {version}, pyproject.toml {expected}"
    names = [tool["name"] for tool in answers[2]["result"]["tools"]]
    assert names[0] == "status" and "research_status" in names and len(names) > 10, names
    call = answers[3]["result"]
    assert call["isError"] and json.loads(call["content"][0]["text"])["code"] == "SERVICES_UNREACHABLE", call
    print(f"Entry image {version}: answered in {time.monotonic() - started:.1f} s, lists {len(names)} tools, refuses "
          "a research call without the Docker connection")


if __name__ == "__main__":
    main(sys.argv[1])
