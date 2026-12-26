import socket
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

from validation.validate import smoke


class ValidationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "rtsp-server"
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            self.port = probe.getsockname()[1]

    def server(self, code):
        self.path.write_text(f"#!{sys.executable}\n" + textwrap.dedent(code))
        self.path.chmod(0o700)
        return self.path

    def reply(self, cseq):
        return self.server(f"""
            import socket
            with socket.socket() as listener:
                listener.bind(("127.0.0.1", {self.port}))
                listener.listen()
                while True:
                    client, _ = listener.accept()
                    with client:
                        data = client.recv(1024)
                        if data.startswith(b"OPTIONS rtsp://127.0.0.1:"):
                            client.sendall(b"RTSP/1.0 200 OK\\r\\nCSeq: {cseq}\\r\\n\\r\\n")
            """)

    def test_matching_rtsp_response(self):
        smoke(self.reply(1), (self.port,), timeout=2)

    def test_wrong_cseq_cannot_pass(self):
        with self.assertRaisesRegex(RuntimeError, "unexpected RTSP reply"):
            smoke(self.reply(2), (self.port,), timeout=0.7)

    def test_early_exit_and_unresponsive_process_cannot_pass(self):
        with self.assertRaisesRegex(RuntimeError, "exited with status 17"):
            smoke(self.server("raise SystemExit(17)"), (self.port,), timeout=1)
        with self.assertRaisesRegex(RuntimeError, "timed out"):
            smoke(self.server("import time; time.sleep(5)"), (self.port,), timeout=0.3)
