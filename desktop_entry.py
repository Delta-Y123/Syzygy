"""Private child process entry point. The parent owns the control pipe."""
import json
import sys

from app import Workshop
from paths import desktop_root


def main():
    hello = json.loads(sys.stdin.buffer.readline(1024))
    if hello.get("protocol") != 1 or not hello.get("session"):
        raise SystemExit("Unsupported desktop protocol")
    with Workshop(0, desktop_root() / "runs", hello["session"]) as server:
        print(json.dumps({"protocol": 1, "instance": hello["instance"],
                          "port": server.server_port}), flush=True)
        server.serve_forever(poll_interval=0.1)


if __name__ == "__main__":
    main()
