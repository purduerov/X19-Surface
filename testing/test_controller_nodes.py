import unittest

from src.zmq.protocols.python import telemetry_pb2
from src.zmq.python.controller.controller_node import (
    build_joystick_command,
    load_configurations,
    validate_mapping,
)
from src.zmq.python.controller.heartbeat_monitor_node import ControllerHeartbeatState


class ControllerMappingTests(unittest.TestCase):
    def setUp(self):
        self.mapping = load_configurations()["default"]

    def test_default_mapping_applies_two_controller_axes(self):
        command = build_joystick_command(
            self.mapping,
            {
                "joystick_left": [0.4, -0.5, 0.8],
                "joystick_right": [-0.6, 0.3, 0.7],
            },
            timestamp_us=123,
        )

        self.assertEqual(command.timestamp_us, 123)
        self.assertAlmostEqual(command.forward, -0.3)
        self.assertAlmostEqual(command.strafe, -0.6)
        self.assertAlmostEqual(command.vertical, 0.7)
        self.assertAlmostEqual(command.roll, 0.4)
        self.assertAlmostEqual(command.pitch, -0.5)
        self.assertAlmostEqual(command.yaw, 0.8)

    def test_dead_zone_and_trim_are_applied(self):
        self.mapping["trims"]["x"] = 0.25
        command = build_joystick_command(
            self.mapping,
            {"joystick_left": [0.04, 0.0, 0.0], "joystick_right": [0.0, 0.0, 0.0]},
            timestamp_us=1,
        )

        self.assertEqual(command.forward, 0.25)
        self.assertEqual(command.roll, 0.0)

    def test_disconnected_controllers_produce_neutral_commands(self):
        self.mapping["trims"]["x"] = 0.25
        command = build_joystick_command(self.mapping, {}, timestamp_us=1)

        self.assertEqual(command.forward, 0.0)
        self.assertEqual(command.strafe, 0.0)
        self.assertEqual(command.vertical, 0.0)

    def test_mapping_rejects_unknown_devices(self):
        self.mapping["joystick"]["linear"]["x"]["device"] = "unknown"
        with self.assertRaises(ValueError):
            validate_mapping(self.mapping)


class HeartbeatStateTests(unittest.TestCase):
    def test_active_controller_expires_after_timeout(self):
        state = ControllerHeartbeatState(timeout_seconds=5)
        state.receive(
            telemetry_pb2.Heartbeat(
                node="controller",
                status="active",
                connected_controllers=2,
            ),
            now=10.0,
        )

        self.assertEqual(state.payload(now=14.9)["status"], "active")
        self.assertEqual(state.payload(now=14.9)["connected_controllers"], 2)
        self.assertEqual(state.payload(now=15.1)["status"], "inactive")
        self.assertEqual(state.payload(now=15.1)["connected_controllers"], 0)

    def test_inactive_controller_is_reported_inactive(self):
        state = ControllerHeartbeatState()
        state.receive(
            telemetry_pb2.Heartbeat(
                node="controller",
                status="inactive",
                connected_controllers=0,
            ),
            now=1.0,
        )

        self.assertEqual(state.payload(now=1.1)["status"], "inactive")


if __name__ == "__main__":
    unittest.main()
