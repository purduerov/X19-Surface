#!/usr/bin/env python3
"""Forward ZeroMQ node heartbeats to the Flask Socket.IO frontend."""

import os
import signal
import sys
import time
from pathlib import Path
from typing import Any

import socketio

REPO_ROOT = Path(__file__).resolve().parents[4]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
from dotenv import load_dotenv

load_dotenv(dotenv_path=REPO_ROOT / ".env")

from src.zmq.protocols.python import telemetry_pb2
from src.zmq.python.messaging import Subscriber

HEARTBEAT_ADDRESS = os.getenv(
    "CONTROLLER_HEARTBEAT_SUB_ADDRESS", "tcp://127.0.0.1:5563"
)
HEARTBEAT_TIMEOUT_SECONDS = 5.0
EMIT_INTERVAL_SECONDS = 2.0


class ControllerHeartbeatState:
    def __init__(self, timeout_seconds: float = HEARTBEAT_TIMEOUT_SECONDS) -> None:
        self.timeout_seconds = timeout_seconds
        self.last_seen: float | None = None
        self.reported_status = "inactive"
        self.connected_controllers = 0

    def receive(self, message: telemetry_pb2.Heartbeat, now: float | None = None) -> None:
        if message.node != "controller":
            return
        self.last_seen = time.monotonic() if now is None else now
        self.reported_status = message.status
        self.connected_controllers = message.connected_controllers

    def payload(self, now: float | None = None) -> dict[str, Any]:
        current_time = time.monotonic() if now is None else now
        active = (
            self.last_seen is not None
            and current_time - self.last_seen <= self.timeout_seconds
            and self.reported_status == "active"
            and self.connected_controllers > 0
        )
        return {
            "node": "controller",
            "status": "active" if active else "inactive",
            "location": "surface",
            "connected_controllers": self.connected_controllers if active else 0,
        }


def main() -> None:
    port = os.getenv("FLASK_PORT", "5013")
    socketio_url = os.getenv("FLASK_SOCKETIO_URL", f"http://127.0.0.1:{port}")
    sio = socketio.Client(reconnection=True)
    state = ControllerHeartbeatState()
    subscriber = Subscriber(
        HEARTBEAT_ADDRESS,
        "heartbeat",
        telemetry_pb2.Heartbeat,
        state.receive,
    )
    running = True

    def stop(*_: object) -> None:
        nonlocal running
        running = False

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)

    print(f"[Heartbeat Monitor] Listening for controller heartbeats at {HEARTBEAT_ADDRESS}.", flush=True)
    next_emit = 0.0
    try:
        while running:
            subscriber.spin_once(timeout_ms=100)
            now = time.monotonic()
            if now >= next_emit:
                if not sio.connected:
                    try:
                        sio.connect(socketio_url, wait_timeout=2)
                        print(f"[Heartbeat Monitor] Connected to {socketio_url}.", flush=True)
                    except (socketio.exceptions.ConnectionError, OSError) as exc:
                        print(f"[Heartbeat Monitor] Waiting for Flask: {exc}", flush=True)

                if sio.connected:
                    sio.emit("heartbeat", state.payload(now))
                next_emit = now + EMIT_INTERVAL_SECONDS
    finally:
        subscriber.close()
        if sio.connected:
            sio.disconnect()


if __name__ == "__main__":
    main()
