"""Resolve only dummy deployment configuration; assert that the release host publishes no port and mounts no secret."""
import json
import os
from pathlib import Path
import subprocess
import tempfile


with tempfile.TemporaryDirectory() as temporary:
    root = Path(temporary)
    values = {"TRADE_RESEARCH_ORIGIN": "https://doltremoteapi.dolthub.com/dummy/research", "TRADE_UID": "1000", "TRADE_GID": "1000",
              "TRADE_DATA": str(root / "data")}
    env_file = root / "dummy.env"
    env_file.write_text("\n".join(f"{key}={value}" for key, value in values.items()))
    unnamed = subprocess.run(["docker", "compose", "--env-file", str(env_file), "-f", "deploy/compose.yaml",
                              "config", "--quiet"],
                             env={**os.environ, **values}, capture_output=True, text=True)
    assert unnamed.returncode != 0 and "deploy/images.py" in unnamed.stderr, "compose ran with no images named"
    digest = "sha256:" + "0" * 64
    values |= {"TRADE_IDE_IMAGE": f"ghcr.io/qoeop/trade-ide@{digest}",
               "TRADE_SERVICE_IMAGE": f"ghcr.io/qoeop/trade-service@{digest}",
               "TRADE_RUNTIME_IMAGE": f"ghcr.io/qoeop/trade-runtime@{digest}"}
    env_file.write_text("\n".join(f"{key}={value}" for key, value in values.items()))
    result = subprocess.run(["docker", "compose", "--env-file", str(env_file), "-f", "deploy/compose.yaml",
                             "-f", "deploy/remote/compose.yaml", "config", "--format", "json"],
                            env={**os.environ, **values}, capture_output=True, text=True, check=True)
    services = json.loads(result.stdout)["services"]
    moving = {name: service["image"] for name, service in services.items() if "@sha256:" not in service["image"]}
    assert not moving, f"images a pull can change: {moving}"
    exposed = {name for name, service in services.items() if service.get("ports")}
    assert not exposed, f"the workstation reaches this host over SSH alone: exposed services {exposed}"
    # This host has no IDE, and the release plane runs its Paper controller; the project starts neither.
    assert not {"ide", "paper"} & set(services), "a whole-project up would start an IDE or a second Paper controller"
    for name, service in services.items():
        assert not service.get("secrets"), f"a secret mounted in {name}"
        assert not any("/run/dolthub" in mount["target"] for mount in service.get("volumes", [])), \
            f"research publishing credential mounted in {name}"
    assert "mirror" in services["ledger"]["command"]
    print("Remote deployment boundary passed with dummy configuration")

    paper_cd = subprocess.run(["docker", "compose", "--env-file", str(env_file), "-f", "deploy/compose.yaml",
                               "-f", "deploy/remote/compose.yaml",
                               "-f", "deploy/remote/paper-cd.compose.yaml", "config", "--format", "json"],
                              env={**os.environ, **values}, capture_output=True, text=True, check=True)
    execution = json.loads(paper_cd.stdout)["services"]
    assert {name for name, service in execution.items() if service.get("ports")} == set()
    assert set(execution["paper-router"]["networks"]) == {"default"}
    assert not execution["paper-router"].get("secrets")
    assert not {"ide", "paper"} & set(execution)
    assert execution["ledger"] == services["ledger"]
    assert execution["docker-api"] == services["docker-api"]
    print("Paper release router exposes no port and does not recreate the execution/ledger configuration")

    # A release moves the ledger mirror and market-import to its service digest by passing it in the process
    # environment, over the env file it leaves unchanged (deploy/release_host.py DockerHost.recreate).
    moved = f"ghcr.io/qoeop/trade-service@sha256:{'1' * 64}"
    follow = subprocess.run(["docker", "compose", "--env-file", str(env_file), "-f", "deploy/compose.yaml",
                             "-f", "deploy/remote/compose.yaml",
                             "-f", "deploy/remote/paper-cd.compose.yaml", "--profile", "local-research-import",
                             "config", "--format", "json"],
                            env={**os.environ, "TRADE_SERVICE_IMAGE": moved}, capture_output=True, text=True,
                            check=True)
    followed = json.loads(follow.stdout)["services"]
    assert followed["ledger"]["image"] == followed["market-import"]["image"] == moved
    assert followed["ledger"] == {**execution["ledger"], "image": moved}
    assert followed["docker-api"] == execution["docker-api"]
    print("A release's service digest reaches the ledger mirror and market import without the env file changing")
    # market-import has a memory cap without swap (doctor 20261116-05); the env file may leave it empty.
    capped = {key: followed["market-import"].get(key) for key in ("mem_limit", "memswap_limit")}
    assert capped == {"mem_limit": str(3 * 1024 ** 3), "memswap_limit": str(3 * 1024 ** 3)}, capped
    print("market-import is capped at 3 GiB unless TRADE_MARKET_IMPORT_MEMORY names another size")
    # The remote ledger's Dolt keeps a soft heap limit beside the workstation's environment (issue 4823).
    environment = followed["ledger"]["environment"]
    assert environment["GOMEMLIMIT"] == "768MiB" and environment["HOME"] == "/tmp", environment
    print("The remote ledger's Dolt runs with GOMEMLIMIT=768MiB")

    # docker-api runs its pin unless a release names a version's pin (deploy/release_host.py DockerHost.recreate).
    pin = subprocess.run(["sed", "-nE", r"s/.*(ghcr\.io\/qoeop\/trade-docker-api@sha256:[0-9a-f]{64}).*/\1/p",
                          "deploy/compose.yaml"], capture_output=True, text=True, check=True).stdout.strip()
    assert execution["docker-api"]["image"] == pin, "docker-api defaults to the digest compose.yaml pins"
    proxy = f"ghcr.io/qoeop/trade-docker-api@sha256:{'2' * 64}"
    moved_proxy = subprocess.run(["docker", "compose", "--env-file", str(env_file), "-f", "deploy/compose.yaml",
                                  "-f", "deploy/remote/compose.yaml",
                                  "-f", "deploy/remote/paper-cd.compose.yaml", "--profile", "local-research-import",
                                  "config", "--format", "json", "docker-api"],
                                 env={**os.environ, "TRADE_DOCKER_API_IMAGE": proxy}, capture_output=True, text=True,
                                 check=True)
    assert json.loads(moved_proxy.stdout)["services"]["docker-api"] == {**execution["docker-api"], "image": proxy}
    print("A release's docker-api pin reaches docker-api without the env file changing")
