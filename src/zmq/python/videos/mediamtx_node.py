#!/usr/bin/env python3

import os
import sys
import time
import socket
import subprocess
import threading
import signal

# Ensure project root is in sys.path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "../../../..")))

from src.zmq.python.messaging import Publisher
from src.zmq.protocols.python import telemetry_pb2


class MediaMTXNode:
    """ZeroMQ node that runs MediaMTX and publishes the Surface IP address."""

    def __init__(self, publisher_address: str = "tcp://*:5556", topic: str = "surface_ip"):
        self.shutting_down = False
        self.publisher_address = publisher_address
        self.topic = topic

        print(
            f"📡 [ZMQ MediaMTX Node] Binding publisher to {self.publisher_address} "
            f"on topic '{self.topic}'...",
            flush=True,
        )
        self.publisher = Publisher(address=self.publisher_address, topic=self.topic)

        self.ip_pub_count = 0
        self.ip_pub_count_max = 1000
        self.process = None
        self.start_mediamtx_server()

    def get_local_ip(self) -> str:
        # Keep the project convention while also allowing an environment override.
        return os.getenv("SURFACE_IP", "192.168.1.20")

    def publish_ip_address(self):
        ip = self.get_local_ip()
        print(f"📡 [ZMQ MediaMTX Node] Publishing Surface IP: {ip}", flush=True)
        msg = telemetry_pb2.test(msg=ip)
        self.publisher.publish(msg)
        self.ip_pub_count += 1

    def start_mediamtx_server(self):
        videos_dir = os.path.dirname(os.path.abspath(__file__))
        mediamtx_bin = os.path.join(videos_dir, "mediamtx")
        mediamtx_cfg = os.path.join(videos_dir, "mediamtx.yml")

        if not os.path.isfile(mediamtx_bin):
            print(
                f"❌ [ZMQ MediaMTX Node] MediaMTX executable not found at '{mediamtx_bin}'.",
                flush=True,
            )
            print("   Run 'scripts/setup.sh' or 'scripts/install_mediamtx.sh' first.", flush=True)
            return

        if not os.path.isfile(mediamtx_cfg):
            print(
                f"❌ [ZMQ MediaMTX Node] MediaMTX config not found at '{mediamtx_cfg}'.",
                flush=True,
            )
            return

        def monitor_stream(stream, prefix):
            for line in iter(stream.readline, ""):
                if line:
                    print(f"🎥 [MediaMTX {prefix}] {line.strip()}", flush=True)

        def monitor_server():
            print(
                f"🚀 [ZMQ MediaMTX Node] Starting MediaMTX: "
                f"{mediamtx_bin} {mediamtx_cfg}",
                flush=True,
            )
            try:
                self.process = subprocess.Popen(
                    [mediamtx_bin, mediamtx_cfg],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                )

                stdout_thread = threading.Thread(
                    target=monitor_stream,
                    args=(self.process.stdout, "stdout"),
                    daemon=True,
                )
                stderr_thread = threading.Thread(
                    target=monitor_stream,
                    args=(self.process.stderr, "stderr"),
                    daemon=True,
                )
                stdout_thread.start()
                stderr_thread.start()

                while not self.shutting_down:
                    if self.process.poll() is not None:
                        print("⚠️ [ZMQ MediaMTX Node] MediaMTX process terminated.", flush=True)
                        break
                    time.sleep(0.1)
            except Exception as exc:
                print(f"❌ [ZMQ MediaMTX Node] Failed to run MediaMTX: {exc}", flush=True)

        server_thread = threading.Thread(target=monitor_server, daemon=True)
        server_thread.start()

    def cleanup(self):
        """Clean shutdown logic."""
        if self.shutting_down:
            return

        self.shutting_down = True
        print("\n🛑 [ZMQ MediaMTX Node] Cleaning up resources...", flush=True)

        if self.process and self.process.poll() is None:
            print("🛑 [ZMQ MediaMTX Node] Terminating MediaMTX process...", flush=True)
            self.process.terminate()
            try:
                self.process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=3)

        if hasattr(self, "publisher") and self.publisher:
            self.publisher.close()

        print("✅ [ZMQ MediaMTX Node] Shutdown complete.", flush=True)


def main():
    node = MediaMTXNode()

    def signal_handler(sig, frame):
        node.cleanup()
        sys.exit(0)

    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)

    print("🚀 [ZMQ MediaMTX Node] Active. Publishing IP address periodically...", flush=True)
    try:
        while not node.shutting_down:
            node.publish_ip_address()
            time.sleep(1.0)
    except KeyboardInterrupt:
        pass
    finally:
        node.cleanup()


if __name__ == "__main__":
    main()
