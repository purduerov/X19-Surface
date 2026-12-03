#!/usr/bin/env python3
"""Read connected joysticks, apply a mapping, and publish X19 control commands."""

import json
import os
import signal
import sys
import time
from pathlib import Path
from typing import Any

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

import pygame

REPO_ROOT = Path(__file__).resolve().parents[4]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
from dotenv import load_dotenv

load_dotenv(dotenv_path=REPO_ROOT / ".env")

from src.zmq.protocols.python import telemetry_pb2
from src.zmq.python.messaging import Publisher, Subscriber
from src.zmq.python.controller.mapping import (
    MAPPING_FILE,
    build_joystick_command,
    load_configurations,
    validate_mapping,
)

COMMAND_ADDRESS = os.getenv("CONTROLLER_COMMAND_ADDRESS", "tcp://*:5558")
MAPPING_ADDRESS = os.getenv("CONTROLLER_MAPPING_ADDRESS", "tcp://127.0.0.1:5562")
HEARTBEAT_ADDRESS = os.getenv(
    "CONTROLLER_HEARTBEAT_ADDRESS", "tcp://127.0.0.1:5563"
)
CONTROL_RATE_HZ = 50.0
DEVICE_REFRESH_SECONDS = 1.0
HEARTBEAT_PERIOD_SECONDS = 1.0


class ControllerNode:
    def __init__(self) -> None:
        self.configurations = load_configurations()
        if "default" not in self.configurations:
            raise ValueError(f"The default mapping is missing from {MAPPING_FILE}")
        self.config_name = "default"
        self.mapping = self.configurations[self.config_name]
        validate_mapping(self.mapping)
        self.devices: dict[int, Any] = {}
        self.device_signature: tuple[tuple[int, str], ...] | None = None
        self.last_device_refresh = 0.0
        self.last_heartbeat = 0.0
        self.running = True

        pygame.init()
        pygame.joystick.init()

        self.command_publisher = Publisher(COMMAND_ADDRESS, "joystick")
        self.heartbeat_publisher = Publisher(HEARTBEAT_ADDRESS, "heartbeat")
        self.mapping_subscriber = Subscriber(
            MAPPING_ADDRESS,
            "controller_mapping",
            telemetry_pb2.ControllerMapping,
            self.update_mapping,
            bind=True,
        )
        self.refresh_devices()

    def refresh_devices(self) -> None:
        pygame.event.pump()
        devices: dict[int, Any] = {}
        for index in range(pygame.joystick.get_count()):
            try:
                device = pygame.joystick.Joystick(index)
                device.init()
                devices[index] = device
            except pygame.error as exc:
                print(f"[Controller] Could not initialize joystick {index}: {exc}", flush=True)

        def device_names(devices_by_index: dict[int, Any]) -> tuple[tuple[int, str], ...]:
            names = []
            for index, device in devices_by_index.items():
                try:
                    name = device.get_name()
                except pygame.error:
                    name = "<disconnected>"
                names.append((index, name))
            return tuple(names)

        current = device_names(devices)
        self.devices = devices
        self.last_device_refresh = time.monotonic()
        if current != self.device_signature:
            names = [f"{index}: {name}" for index, name in current]
            print(f"[Controller] Connected controllers: {names or 'none'}", flush=True)
            self.device_signature = current

    def read_axes(self) -> dict[str, list[float]]:
        axes: dict[str, list[float]] = {}
        for index, device in self.devices.items():
            logical_name = "joystick_left" if index == 0 else "joystick_right"
            try:
                axes[logical_name] = [
                    float(device.get_axis(axis))
                    for axis in range(device.get_numaxes())
                ]
            except pygame.error:
                self.last_device_refresh = 0.0
                axes[logical_name] = []
        return axes

    def update_mapping(self, message: telemetry_pb2.ControllerMapping) -> None:
        name = message.name
        try:
            configurations = load_configurations()
            mapping = configurations[name]
            validate_mapping(mapping)
        except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
            print(f"[Controller] Ignoring invalid mapping '{name}': {exc}", flush=True)
            return

        if name == self.config_name and mapping == self.mapping:
            return

        self.configurations = configurations
        self.config_name = name
        self.mapping = mapping
        print(f"[Controller] Active mapping: {name}", flush=True)

    def publish_heartbeat(self) -> None:
        count = len(self.devices)
        message = telemetry_pb2.Heartbeat(
            timestamp_us=time.time_ns() // 1_000,
            node="controller",
            status="active" if count else "inactive",
            location="surface",
            connected_controllers=count,
        )
        self.heartbeat_publisher.publish(message)

    def run(self) -> None:
        period = 1.0 / CONTROL_RATE_HZ
        print(
            f"[Controller] Publishing joystick commands at {CONTROL_RATE_HZ:g} Hz "
            f"to {COMMAND_ADDRESS}; mapping '{self.config_name}'.",
            flush=True,
        )
        try:
            while self.running:
                start = time.monotonic()
                while self.mapping_subscriber.spin_once(timeout_ms=0):
                    pass

                if start - self.last_device_refresh >= DEVICE_REFRESH_SECONDS:
                    self.refresh_devices()

                pygame.event.pump()
                command = build_joystick_command(
                    self.mapping, self.read_axes(), time.time_ns() // 1_000
                )
                self.command_publisher.publish(command)

                if start - self.last_heartbeat >= HEARTBEAT_PERIOD_SECONDS:
                    self.publish_heartbeat()
                    self.last_heartbeat = start

                time.sleep(max(0.0, period - (time.monotonic() - start)))
        finally:
            self.close()

    def close(self) -> None:
        self.running = False
        self.mapping_subscriber.close()
        try:
            self.command_publisher.publish(
                telemetry_pb2.JoystickCommand(timestamp_us=time.time_ns() // 1_000)
            )
        finally:
            self.command_publisher.close()
            self.heartbeat_publisher.close()
            pygame.quit()


def main() -> None:
    node = ControllerNode()
    signal.signal(signal.SIGINT, lambda *_: setattr(node, "running", False))
    signal.signal(signal.SIGTERM, lambda *_: setattr(node, "running", False))
    node.run()


if __name__ == "__main__":
    main()
