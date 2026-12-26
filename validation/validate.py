import os
import re
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

SOURCE = Path("/tmp/live555")
GIT = ["git", "-c", "safe.directory=/input", "--git-dir=/input"]
PORTS = (8554, 554)


def materialize():
    SOURCE.mkdir()
    for record in subprocess.check_output(GIT + ["ls-tree", "-rz", "candidate"]).split(b"\0"):
        if not record:
            continue
        metadata, name = record.split(b"\t", 1)
        mode, kind, oid = metadata.decode("ascii").split()
        parts = name.split(b"/")
        if kind != "blob" or any(part.lower() in {b"", b".", b"..", b".git"} for part in parts):
            raise RuntimeError(f"unsupported candidate entry: {name!r}")
        target = SOURCE.joinpath(*(os.fsdecode(part) for part in parts))
        target.parent.mkdir(parents=True, exist_ok=True)
        if mode == "120000":
            link = subprocess.check_output(GIT + ["cat-file", "blob", oid])
            target.symlink_to(os.fsdecode(link))
        elif mode in {"100644", "100755"}:
            with target.open("xb") as stream:
                subprocess.run(GIT + ["cat-file", "blob", oid], stdout=stream, check=True)
            target.chmod(0o755 if mode == "100755" else 0o644)
        else:
            raise RuntimeError(f"unsupported candidate file mode: {mode}")


def build():
    subprocess.run(["dpkg-query", "-W", "g++", "libssl-dev", "make", "git"], check=True)
    materialize()
    subprocess.run(["sh", "./genMakefiles", "linux"], cwd=SOURCE, check=True, timeout=30)
    subprocess.run(["make", "-j2"], cwd=SOURCE, check=True, timeout=1500)


def accepted(reply):
    if b"\r\n\r\n" not in reply:
        return False
    lines = reply.split(b"\r\n\r\n", 1)[0].split(b"\r\n")
    return bool(
        re.fullmatch(rb"RTSP/1\.0 200(?: .*)?", lines[0])
        and sum(line.lower().startswith(b"cseq:") for line in lines[1:]) == 1
        and any(re.fullmatch(rb"cseq:[ \t]*1[ \t]*", line.lower()) for line in lines[1:])
    )


def _response(port, timeout):
    with socket.create_connection(("127.0.0.1", port), timeout=timeout) as client:
        client.sendall(f"OPTIONS rtsp://127.0.0.1:{port}/ RTSP/1.0\r\nCSeq: 1\r\n\r\n".encode())
        reply = bytearray()
        end = time.monotonic() + timeout
        while len(reply) < 8192 and b"\r\n\r\n" not in reply:
            remaining = end - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("RTSP response deadline exceeded")
            client.settimeout(remaining)
            chunk = client.recv(1024)
            if not chunk:
                break
            reply.extend(chunk)
        return reply


def smoke(server, ports=PORTS, timeout=15):
    process = subprocess.Popen([str(server)], cwd=server.parent, start_new_session=True)
    end = time.monotonic() + timeout
    problem = "no response"
    try:
        while time.monotonic() < end:
            if process.poll() is not None:
                raise RuntimeError(f"RTSP server exited with status {process.returncode}")
            for port in ports:
                remaining = end - time.monotonic()
                if remaining <= 0:
                    break
                try:
                    reply = _response(port, min(0.5, remaining))
                except (ConnectionError, TimeoutError) as exc:
                    problem = str(exc)
                    continue
                if accepted(reply) and process.poll() is None:
                    print(f"RTSP OPTIONS succeeded on loopback port {port}", flush=True)
                    return
                problem = f"unexpected RTSP reply: {bytes(reply[:160])!r}"
            time.sleep(min(0.1, max(0, end - time.monotonic())))
        raise RuntimeError(f"RTSP smoke test timed out: {problem}")
    finally:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.wait()


def main():
    match sys.argv[1:]:
        case ["build"]:
            build()
        case ["smoke"]:
            for path in ("mediaServer/live555MediaServer", "testProgs/testOnDemandRTSPServer"):
                server = SOURCE / path
                if server.is_file() and os.access(server, os.X_OK):
                    smoke(server)
                    return
            raise RuntimeError("build did not produce a supported RTSP server executable")
        case _:
            raise RuntimeError("expected build or smoke")


if __name__ == "__main__":
    main()
