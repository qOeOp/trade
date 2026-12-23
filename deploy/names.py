"""What compose names (deploy/compose.yaml and deploy/remote/), once for all of deploy/: the project and each service's
container, each network and each volume, by its key there (a volume's without its `trade-`). They are fixed, not
settings; the entry image, which has no deploy/, finds the services by their compose labels (entry/docker_api.py).

Versions before 0.10 named the project EARLIER, and compose derived every name from it. Only the cutover to this line
(deploy/update.py Cutover, which deploy/setup.py runs too) knows those: pass `in_place`'s project for them."""

PROJECT = "atelier"
EARLIER = "trade-ide"
# What an EARLIER project leaves once the new line's ledger runs (Cutover.retire), but Dolt's data, which only its
# archive removes (generation.archive_data). ide-agent is a chat agent's, removed in 0.9 (#5672).
EARLIER_NETWORKS = ("default", "docker-api", "docker-api-live", "docker-api-mcp", "mcp", "research")
EARLIER_VOLUMES = ("ledger-readers", "ledger-researchers", "paper-controller", "market-import", "live-socket",
                   "ide-agent")


def container(service: str, project: str = PROJECT) -> str:
    return f"{project}-{service}-1" if project == EARLIER else f"{project}-{service}"


def network(key: str, project: str = PROJECT) -> str:
    return f"{project}_{key}" if project == EARLIER else f"{project}-{key}"


def volume(key: str, project: str = PROJECT) -> str:
    return f"{project}_trade-{key}" if project == EARLIER else f"{project}-{key}"


def in_place(docker) -> str:
    """The project of the deployment on this engine: EARLIER while it holds a container of that project or its ledger's
    data, else PROJECT. `docker(*args)` returns what the command printed."""
    if (docker("ps", "-aq", "--filter", f"label=com.docker.compose.project={EARLIER}").split()
            or volume("dolt-data", EARLIER) in docker("volume", "ls", "--format", "{{.Name}}").split()):
        return EARLIER
    return PROJECT
