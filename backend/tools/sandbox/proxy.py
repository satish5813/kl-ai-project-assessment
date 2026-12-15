"""Allowlist proxy for the test sandbox.

Sandbox containers sit on a Docker network with no route to the internet or to this machine. This proxy is
the only way out, and it only opens HTTPS tunnels to the public sites listed below.
"""
import asyncio

# Port 3128: package registries, for installing what a project needs.
REGISTRIES = {"registry.npmjs.org", "repo.maven.apache.org", "repo1.maven.org", "plugins.gradle.org",
              "plugins-artifacts.gradle.org", "pypi.org", "files.pythonhosted.org",
              "packagist.org", "repo.packagist.org", "api.github.com", "codeload.github.com",
              "api.nuget.org", "globalcdn.nuget.org"}
# Port 3129: public style and script libraries, so a page opened for a screenshot looks the way it should.
PAGE_LIBRARIES = {"cdn.jsdelivr.net", "cdnjs.cloudflare.com", "unpkg.com", "fonts.googleapis.com", "fonts.gstatic.com",
                  "code.jquery.com", "stackpath.bootstrapcdn.com", "maxcdn.bootstrapcdn.com", "cdn.tailwindcss.com",
                  "ajax.googleapis.com", "use.fontawesome.com", "kit.fontawesome.com", "ka-f.fontawesome.com", "esm.sh"}


async def pump(reader, writer):
    try:
        while data := await reader.read(65536):
            writer.write(data)
            await writer.drain()
    except (ConnectionError, OSError):
        pass
    finally:
        writer.close()


async def handle(reader, writer, allowed):
    try:
        head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 15)
        method, target, _ = head.split(b"\r\n", 1)[0].decode("latin-1").split(" ", 2)
        host, _, port = target.rpartition(":")
        if method != "CONNECT" or host.lower() not in allowed or port != "443":
            writer.write(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\n\r\n")
            await writer.drain()
            writer.close()
            return
        up_reader, up_writer = await asyncio.wait_for(asyncio.open_connection(host, 443), 20)
    except Exception:
        writer.close()
        return
    writer.write(b"HTTP/1.1 200 Connection established\r\n\r\n")
    await writer.drain()
    await asyncio.gather(pump(reader, up_writer), pump(up_reader, writer))


async def main():
    servers = [await asyncio.start_server(lambda r, w, allowed=allowed: handle(r, w, allowed), "0.0.0.0", port, limit=65536)
               for port, allowed in ((3128, REGISTRIES), (3129, PAGE_LIBRARIES))]
    await asyncio.gather(*(server.serve_forever() for server in servers))


asyncio.run(main())
