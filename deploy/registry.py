"""Anonymous reads of the public GHCR packages the release, the image resolver and the CI image scripts use
(.github/scripts/replay-changed.py, replay-pair.py). Stdlib only: those scripts run outside the project's
environment."""

from email.message import Message
import json
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


MANIFESTS = ", ".join(f"application/vnd.{kind}" for kind in (
    "oci.image.index.v1+json", "docker.distribution.manifest.list.v2+json", "oci.image.manifest.v1+json",
    "docker.distribution.manifest.v2+json"))


class Registry:
    """Anonymous reads of the public GHCR packages."""

    def __init__(self, timeout: float = 60):
        self.tokens: dict[str, str] = {}
        self.timeout = timeout

    def read(self, repository: str, path: str, accept: str | None = None) -> tuple[bytes, Message]:
        """The body and headers of a registry path of `repository` (with or without its ghcr.io/ prefix)."""
        name = repository.removeprefix("ghcr.io/")
        if name not in self.tokens:
            self.tokens[name] = json.loads(self.fetch(f"https://ghcr.io/token?scope=repository:{name}:pull", {})[0])[
                "token"]
        headers = {"Authorization": f"Bearer {self.tokens[name]}"}
        if accept:
            headers["Accept"] = accept
        return self.fetch(f"https://ghcr.io/v2/{name}/{path}", headers)

    def get(self, repository: str, path: str, accept: str | None = None) -> dict:
        return json.loads(self.read(repository, path, accept)[0])

    def fetch(self, url: str, headers: dict) -> tuple[bytes, Message]:
        with urlopen(Request(url, headers=headers), timeout=self.timeout) as response:
            return response.read(), response.headers

    def manifest(self, repository: str, reference: str) -> dict:
        return self.get(repository, f"manifests/{reference}", MANIFESTS)

    def config(self, repository: str, digest: str) -> dict:
        return self.get(repository, f"blobs/{self.manifest(repository, digest)['config']['digest']}")

    def serves(self, image: str) -> bool:
        """Whether anyone can still pull this digest from its registry; False when that cannot be read."""
        name, digest = image.split("@", 1)
        try:
            self.manifest(name, digest)
            return True
        except (HTTPError, URLError, OSError, ValueError, KeyError):
            return False
