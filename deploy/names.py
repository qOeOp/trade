"""What compose names (deploy/compose.yaml and deploy/remote/), once for all of deploy/: the project and each service's
container, each network and each volume, by its key there (a volume's without its `trade-`). They are fixed, not
settings; the entry image, which has no deploy/, finds the services by their compose labels (entry/docker_api.py)."""

PROJECT = "atelier"
BEFORE_0_10 = "trade-ide"  # the project before 0.10; only v0.10 moves it to PROJECT (deploy/setup.py refuses it)
LEDGER_BEFORE_0_10 = f"{BEFORE_0_10}_trade-dolt-data"  # its ledger's volume


def container(service: str) -> str:
    return f"{PROJECT}-{service}"


def volume(key: str) -> str:
    return f"{PROJECT}-{key}"


def network(key: str) -> str:
    return f"{PROJECT}-{key}"


def before_0_10(docker) -> bool:
    """Whether this engine holds a deployment of before 0.10: a container of its project, or its ledger's data.
    `docker(*args)` returns what the command printed."""
    return bool(docker("ps", "-aq", "--filter", f"label=com.docker.compose.project={BEFORE_0_10}").split()
                or LEDGER_BEFORE_0_10 in docker("volume", "ls", "--format", "{{.Name}}").split())
