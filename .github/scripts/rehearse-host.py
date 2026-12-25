"""The outside world of a setup rehearsal (rehearse-setup.py), on 172.17.0.1:443 of a throwaway runner: by the name a
client asks for, the local registry as ghcr.io, a release list file as raw.githubusercontent.com, and the Live loopback
tests' fake venue (tests/live_loopback/venue.py) as Binance's two USD-M hosts, which refuse hosted runners (HTTP 451).

Usage: python3 .github/scripts/rehearse-host.py CERTIFICATE KEY RELEASES_JSON
"""

import asyncio
from pathlib import Path
import ssl
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tests.live_loopback.venue import Venue  # noqa: E402

REGISTRY = ("127.0.0.1", 5000)


async def pump(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    try:
        while data := await reader.read(1 << 18):
            writer.write(data)
            await writer.drain()
    except (OSError, ssl.SSLError):
        pass
    finally:
        writer.close()


async def main(certificate: str, key: str, releases: Path) -> None:
    venue = Venue(api_key="none", api_secret="none", symbols={
        "BTCUSDT": {"price": "100000", "tick": "0.10", "step": "0.001", "min_notional": "5"}}).start()

    async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        name = getattr(writer.get_extra_info("ssl_object"), "asked", None)
        if name == "raw.githubusercontent.com":
            line = (await reader.readuntil(b"\r\n\r\n")).split(b"\r\n")[0].decode()
            found = releases.read_bytes() if "/qOeOp/atelier/main/releases.json" in line else None
            writer.write(f"HTTP/1.1 {'200 OK' if found else '404 Not Found'}\r\nContent-Length: {len(found or b'')}\r\n"
                         "Connection: close\r\n\r\n".encode() + (found or b""))
            await writer.drain()
            writer.close()
            return
        target = {"ghcr.io": REGISTRY, "fapi.binance.com": ("127.0.0.1", venue.port),
                  "fstream.binance.com": ("127.0.0.1", venue.port)}.get(name or "")
        if target is None:
            writer.close()
            return
        up_reader, up_writer = await asyncio.open_connection(*target)
        await asyncio.gather(pump(reader, up_writer), pump(up_reader, writer))

    context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    context.load_cert_chain(certificate, key)
    context.sni_callback = lambda connection, name, _: setattr(connection, "asked", name)
    server = await asyncio.start_server(handle, "0.0.0.0", 443, ssl=context)
    print("serving", flush=True)
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1], sys.argv[2], Path(sys.argv[3])))
