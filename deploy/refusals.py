"""What a release refuses or fails on, by type: deploy/release.py failure_summary reads each one's fixed fields,
never its message, across the journal and notice boundary."""


class ReleaseRefusal(RuntimeError):
    """A refusal the release names: `summary`, a fixed classification, is all of it that crosses the journal and
    notice boundary (deploy/release.py failure_summary); the message stays in the exception for a traceback by hand.
    `key` is what a notice is sent once for, when the summary's words can change while the failure lasts."""

    def __init__(self, message: str, summary: str, key: str | None = None):
        super().__init__(message)
        self.summary, self.key = summary, key or summary


class HostCondition(ReleaseRefusal):
    """A condition of the host, not of the version being released: a protected container that restarted or changed,
    or memory the release needs. A release it stops is undone like any other but marks nothing failed: the version
    waits and the next tick tries again (deploy/release.py Release.wait)."""


class ReaderFailure(RuntimeError):
    """A reader of the release that did not answer healthy: which one (a fixed name), the path it was asked (no
    query), and release_host.answered's HTTP status or error class. failure_summary prints exactly these; never a body."""

    def __init__(self, reader: str, path: str, answer: str):
        super().__init__(reader, path.partition("?")[0], answer)
        self.reader, self.path, self.answer = reader, path.partition("?")[0], answer

    def __str__(self) -> str:
        return f"{self.reader} {self.path}: {self.answer}"


class DockerFailure(RuntimeError):
    """A `docker` command that exited non-zero. Its stderr stays in the exception for a traceback by hand;
    failure_summary prints only the subcommand and the exit status, since stderr can quote what a container printed."""

    def __init__(self, command: str, status: int, stderr: str):
        super().__init__(f"docker {command} failed: {stderr}")
        self.command, self.status, self.stderr = command, status, stderr
