"""Configuration validation and axis-to-command mapping helpers."""

import json
import math
import os
from pathlib import Path
from typing import Any

from src.zmq.protocols.python import telemetry_pb2

REPO_ROOT = Path(__file__).resolve().parents[4]
MAPPING_FILE = Path(
    os.getenv(
        "CONTROLLER_MAPPING_FILE",
        str(REPO_ROOT / "src/zmq/python/controller/mappings.json"),
    )
)


def load_configurations(path: Path = MAPPING_FILE) -> dict[str, dict[str, Any]]:
    with path.open(encoding="utf-8") as mapping_file:
        configurations = json.load(mapping_file)
    if not isinstance(configurations, dict) or not configurations:
        raise ValueError(f"No controller mappings found in {path}")
    return configurations


def validate_mapping(mapping: dict[str, Any]) -> None:
    if not isinstance(mapping, dict) or not isinstance(mapping.get("joystick"), dict):
        raise ValueError("Mapping must contain a joystick object")

    for movement in ("linear", "angular"):
        axes = mapping["joystick"].get(movement)
        if not isinstance(axes, dict):
            raise ValueError(f"Mapping must contain joystick.{movement}")
        for axis_name in ("x", "y", "z"):
            axis_mapping = axes.get(axis_name)
            if not isinstance(axis_mapping, dict):
                raise ValueError(f"Mapping must contain joystick.{movement}.{axis_name}")
            device = axis_mapping.get("device")
            axis = axis_mapping.get("axis")
            scale = axis_mapping.get("scale")
            if device not in ("joystick_left", "joystick_right", "both"):
                raise ValueError(f"Invalid device for {movement}.{axis_name}: {device}")
            if not isinstance(axis, int) or axis < 0:
                raise ValueError(f"Invalid axis number for {movement}.{axis_name}")
            if not isinstance(scale, (int, float)) or not math.isfinite(scale):
                raise ValueError(f"Invalid scale for {movement}.{axis_name}")
            if not isinstance(axis_mapping.get("invert"), bool):
                raise ValueError(f"Invalid invert value for {movement}.{axis_name}")

    dead_zone = mapping.get("dead_zone", 0.09)
    if not isinstance(dead_zone, (int, float)) or not 0 <= dead_zone < 1:
        raise ValueError("dead_zone must be between 0 and 1")
    trims = mapping.get("trims", {})
    if not isinstance(trims, dict) or any(
        not isinstance(trims.get(axis, 0), (int, float))
        or not math.isfinite(trims.get(axis, 0))
        for axis in ("x", "y", "z")
    ):
        raise ValueError("trims must contain finite numeric x, y, and z values")


def _read_axis(axis_values: dict[str, list[float]], device: str, axis: int) -> float:
    if device == "both":
        left = _read_axis(axis_values, "joystick_left", axis)
        right = _read_axis(axis_values, "joystick_right", axis)
        return left if abs(left) >= abs(right) else right
    values = axis_values.get(device, [])
    return values[axis] if axis < len(values) else 0.0


def _mapped_axis(
    mapping: dict[str, Any],
    axis_values: dict[str, list[float]],
    dead_zone: float,
    trim: float = 0.0,
) -> float:
    value = _read_axis(axis_values, mapping["device"], mapping["axis"])
    if abs(value) < dead_zone:
        value = 0.0
    value *= mapping["scale"] * (-1.0 if mapping["invert"] else 1.0)
    return max(-1.0, min(1.0, value + trim))


def build_joystick_command(
    mapping: dict[str, Any],
    axis_values: dict[str, list[float]],
    timestamp_us: int,
) -> telemetry_pb2.JoystickCommand:
    """Apply a saved mapping to current device axis values."""
    validate_mapping(mapping)
    if not any(axis_values.values()):
        return telemetry_pb2.JoystickCommand(timestamp_us=timestamp_us)

    linear = mapping["joystick"]["linear"]
    angular = mapping["joystick"]["angular"]
    dead_zone = float(mapping.get("dead_zone", 0.09))
    trims = mapping.get("trims", {})

    return telemetry_pb2.JoystickCommand(
        timestamp_us=timestamp_us,
        forward=_mapped_axis(linear["x"], axis_values, dead_zone, trims.get("x", 0.0)),
        strafe=_mapped_axis(linear["y"], axis_values, dead_zone, trims.get("y", 0.0)),
        vertical=_mapped_axis(linear["z"], axis_values, dead_zone, trims.get("z", 0.0)),
        roll=_mapped_axis(angular["x"], axis_values, dead_zone),
        pitch=_mapped_axis(angular["y"], axis_values, dead_zone),
        yaw=_mapped_axis(angular["z"], axis_values, dead_zone),
    )
