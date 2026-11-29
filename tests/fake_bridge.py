"""A stand-in for the bridge (bridge/server.ts) that speaks its protocol with dummy episodes.

CI runs pytest without the pokerogue submodule, so the Python side is tested against this.
The mask allows actions 0-3, but any action is accepted (gymnasium's check_env ignores
masks); action 0 earns reward. An episode ends (truncated) after EPISODE_LEN steps, or
terminates if action 3 is taken. Each connection plays its own episodes.
"""

import json
import socketserver
import threading

from pokerogue_rl.env import N_ACTIONS, OBS_DIM

EPISODE_LEN = 20
LEGAL = range(4)


class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        t = None
        for line in self.rfile:
            msg = json.loads(line)
            if msg["cmd"] == "reset":
                t = 0
                resp = {"obs": obs(t), "mask": mask(), "info": {"wave": 1}}
            elif t is None:
                resp = {"error": "step called with no run in progress: reset first"}
            else:
                t += 1
                terminated = msg["action"] == 3
                truncated = not terminated and t >= EPISODE_LEN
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


def start() -> tuple[socketserver.ThreadingTCPServer, int]:
    """Serve on a free port in a background thread. Returns the server and its port."""
    server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, server.server_address[1]
