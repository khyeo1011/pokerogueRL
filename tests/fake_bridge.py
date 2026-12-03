"""A stand-in for the bridge (bridge/server.ts) that speaks its protocol with dummy episodes.

CI runs pytest without the pokerogue submodule, so the Python side is tested against this.
The mask allows actions 0-3, but any action is accepted (gymnasium's check_env ignores
masks); action 0 earns reward. An episode ends (truncated) after `server.episode_len` steps, or
terminates if action 3 is taken. Each connection plays its own episodes.

Set `server.fault` to "die" or "hang" to make the next step get no answer: "die" closes the
connection, "hang" holds it open until the client leaves. "rst" resets the next connection as soon
as it is accepted, as a bridge exiting with clients in its backlog does. A fault applies once. A restart is
answered and closes the connection, as the real bridge exits; `server.restarts` counts them.
"""

import json
import socket
import socketserver
import struct
import threading

from pokerogue_rl.env import N_ACTIONS, OBS_DIM

EPISODE_LEN = 20
LEGAL = range(4)


class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True
    fault: str | None = None
    episode_len = EPISODE_LEN
    restarts = 0


class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        if self.server.fault == "rst":
            self.server.fault = None
            self.connection.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
            return
        t = None
        for line in self.rfile:
            msg = json.loads(line)
            if msg["cmd"] == "step" and self.server.fault:
                fault, self.server.fault = self.server.fault, None
                if fault == "hang":
                    self.rfile.read()
                return
            if msg["cmd"] == "restart":
                self.server.restarts += 1
                self.wfile.write(b'{"restarting": true}\n')
                return
            if msg["cmd"] == "reset":
                t = 0
                resp = {"obs": obs(t), "mask": mask(), "info": {"wave": 1}}
            elif t is None:
                resp = {"error": "step called with no run in progress: reset first"}
            else:
                t += 1
                terminated = msg["action"] == 3
                truncated = not terminated and t >= self.server.episode_len
                info = {"wave": 1 + t // 5}
                if terminated or truncated:
                    info |= {"outcome": "defeat" if terminated else "truncated"}
                    info |= {"waves_cleared": t // 5}
                    t = None
                resp = {
                    "obs": obs(t or 0),
                    "mask": mask(),
                    "reward": 1.0 if msg["action"] == 0 else 0.0,
                    "terminated": terminated,
                    "truncated": truncated,
                    "info": info,
                }
            self.wfile.write((json.dumps(resp) + "\n").encode())


def obs(t: int) -> list[float]:
    return [t / EPISODE_LEN] + [0.0] * (OBS_DIM - 1)


def mask() -> list[bool]:
    return [i in LEGAL for i in range(N_ACTIONS)]


def start(port: int = 0) -> tuple[Server, int]:
    """Serve on `port` (0: a free one) in a background thread. Returns the server and its port."""
    server = Server(("127.0.0.1", port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, server.server_address[1]
