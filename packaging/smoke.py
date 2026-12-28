"""Check the frozen service in an isolated local profile."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from urllib.request import Request, build_opener, ProxyHandler
from uuid import uuid4


def smoke(binary):
    with tempfile.TemporaryDirectory(prefix="研究 ") as root:
        child = subprocess.Popen([Path(binary).resolve()], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                 env={**os.environ, "LOCALAPPDATA": root}, cwd=root)
        try:
            token, instance = uuid4().hex, uuid4().hex
            hello = {"session": token, "instance": instance, "protocol": 1}
            child.stdin.write(json.dumps(hello).encode() + b"\n")
            child.stdin.close()
            ready = json.loads(child.stdout.readline())
            assert ready["instance"] == instance and ready["protocol"] == 1

            def call(path, data=None):
                request = Request(f"http://127.0.0.1:{ready['port']}" + path, data=data,
                                  headers={"X-Syzygy-Session": token, "Content-Type": "application/json"})
                with build_opener(ProxyHandler({})).open(request, timeout=5) as response:
                    return json.load(response)

            assert call("/api/health")["active"] is None
            assert call("/api/templates")["example"]
            assert call("/api/runs")["runs"] == []
            assert len(call("/api/projects", b'{"action":"list"}')["device"]) == 64
            assert call("/desktop/shutdown", b"{}")["ok"]
            assert child.wait(10) == 0
        finally:
            if child.poll() is None:
                child.kill()
                child.wait()


if __name__ == "__main__":
    smoke(sys.argv[1])
