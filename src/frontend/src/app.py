#!/usr/bin/env python3

# Standard imports
import os
import sys
import signal
import json
import threading
import queue
import logging
import time
from pathlib import Path

# External imports
from flask import Flask, render_template, request, redirect, url_for
from flask_socketio import SocketIO
from flask_cors import CORS
from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
load_dotenv(dotenv_path=REPO_ROOT / ".env")

from frontend_utils.controller_api import ControllerRoutes

class Frontend:
    def __init__(self):
        # Setup the flask app
        self.app = Flask(__name__)
        self.app.config["TEMPLATES_AUTO_RELOAD"] = True
        CORS(self.app)
        # Add a secret key for the session
        self.app.secret_key = os.getenv("FLASK_SECRET_KEY", os.urandom(24).hex())
        self.socketio = SocketIO(self.app)

        # Get camera URLs from environment variables or use MediaMTX WebRTC defaults
        self.camera_urls = {
            'cv_camera': os.getenv('CV_CAMERA_URL', 'http://localhost:8889/cv_camera'),
            'camera1': os.getenv('CAMERA1_URL', 'http://192.168.1.20:8889/camera_1'),
            'camera2': os.getenv('CAMERA2_URL', 'http://192.168.1.20:8889/camera_2'),
            'camera3': os.getenv('CAMERA3_URL', 'http://192.168.1.20:8889/camera_3'),
            'camera4': os.getenv('CAMERA4_URL', 'http://192.168.1.20:8889/camera_4')
        }

        # For FFmpeg snapshot
        self.camera_rtsp_urls = {
            "cv_camera": "rtsp://127.0.0.1:8554/cv_camera",
            "camera1": "rtsp://127.0.0.1:8554/camera_1",
            "camera2": "rtsp://127.0.0.1:8554/camera_2",
            "camera3": "rtsp://127.0.0.1:8554/camera_3",
            "camera4": "rtsp://127.0.0.1:8554/camera_4"
        }        

        self.logger = logging.getLogger("x19.frontend")
        self.controller_routes = ControllerRoutes(self.app, self.logger)
        self.mapping_update_queue = queue.Queue()

        ### ----- ROUTE SETUP ----- ###
        self.setup_routes()

        ### ----- SOCKETIO SETUP ----- ###
        self.setup_socketio_events()

        ### ----- START SERVICES ----- ###
        self.mapping_publisher_thread = threading.Thread(
            target=self.publish_mapping_updates, daemon=True
        )
        self.mapping_publisher_thread.start()

        # Start flask
        self.flask_thread = threading.Thread(target=self.run_flask)
        self.flask_thread.start()

        # Setup publishers
        self.final_thrust_pub = None

    def publish_mapping_updates(self):
        import zmq
        from src.zmq.protocols.python import telemetry_pb2
        from src.zmq.python.messaging import Publisher

        address = os.getenv(
            "CONTROLLER_MAPPING_PUB_ADDRESS", "tcp://127.0.0.1:5562"
        )
        try:
            publisher = Publisher(address, "controller_mapping", bind=False)
        except zmq.ZMQError as exc:
            self.logger.exception("Could not connect mapping publisher to %s: %s", address, exc)
            return

        try:
            while True:
                mapping_name = self.mapping_update_queue.get()
                message = telemetry_pb2.ControllerMapping(name=mapping_name)
                for _ in range(3):
                    publisher.publish(message)
                    time.sleep(0.1)
        except zmq.ZMQError:
            self.logger.exception("Controller mapping publisher stopped unexpectedly")
        finally:
            publisher.close()

    def handle_controller_mapping(self, data):
        try:
            mapping_data = json.loads(data) if isinstance(data, str) else data
        except json.JSONDecodeError as exc:
            self.logger.warning("Invalid controller mapping event: %s", exc)
            return

        mapping_name = mapping_data.get("name") if isinstance(mapping_data, dict) else None
        if not isinstance(mapping_name, str) or not mapping_name:
            self.logger.warning("Controller mapping event has no valid name")
            return

        if mapping_name not in self.controller_routes.load_configs():
            self.logger.warning("Requested controller mapping does not exist: %s", mapping_name)
            return

        self.mapping_update_queue.put(mapping_name)
        self.socketio.emit("active-mapping-update", {"name": mapping_name})
        self.logger.info("Queued controller mapping update: %s", mapping_name)

    def run_flask(self):
        port = int(os.getenv("FLASK_PORT", 5013))
        self.socketio.run(
            self.app, host="0.0.0.0", port=port, allow_unsafe_werkzeug=True
        )

    # Function to setup the routes for the Flask app
    def setup_routes(self):
        # Default Route
        @self.app.route("/")
        def index():
            return redirect(url_for("home"), code=302)

        # Main UI
        @self.app.route("/home")
        def home():
            return render_template(
                "innovative_ui.html", active_page="home", camera_urls=self.camera_urls
            )

        @self.app.route("/demo")
        def demo():
            return render_template("demo_zmq_subscriber.html", active_page="demo")

        ### -------- CAMERA PAGES -------- ###

        @self.app.route("/all-cameras")
        def all_cameras():
            return render_template(
                "all_cameras.html",
                active_page="all-cameras",
                camera_urls=self.camera_urls,
            )

        @self.app.route("/fullscreen-camera")
        def fullscreen_camera():
            camera = request.args.get(
                "camera", "1"
            )  # Default to camera 1 if not specified
            return render_template(
                "fullscreen_camera.html",
                active_page="fullscreen-camera",
                camera=camera,
                camera_urls=self.camera_urls,
            )

        ### -------- UTILITY PAGES -------- ###

        # The thrust testing page
        @self.app.route("/thruster-testing")
        def thrust_testing():
            return render_template(
                "thruster_testing.html", active_page="thruster-testing"
            )

        @self.app.route("/controller-mapping")
        def controller_mapping():
            return render_template(
                "controller_mapping.html", active_page="controller-mapping"
            )

    # Function to setup the socketio events
    def setup_socketio_events(self):
        @self.socketio.on("connect")
        def connect():
            # Only log first connection in a session, not reconnects
            if not hasattr(self, "_session_started"):
                self._session_started = True

        @self.socketio.on("disconnect")
        def disconnect():
            print("disconnected")
            # Disconnects are expected during page navigation, so debug level is sufficient

        # General-purpose event handler
        @self.socketio.on("*")  # Using '*' to catch all events
        def handle_all_events(event, data=None):
            # Handle frontend events
            if event == "frontend-updateControllerMapping":
                self.handle_controller_mapping(data)
            elif event.startswith("frontend-"):
                self.logger.warning("Ignoring unsupported frontend event: %s", event)

            # Silently handle log-related events
            elif event.startswith("request_logs") or event.startswith("clear_logs"):
                pass

            # Forward all other events
            else:
                self.socketio.emit(event, data)


def main():
    frontend = Frontend()

    # Silent exit on SIGINT - just terminate immediately
    def silent_exit(sig, frame):
        # Exit without any logging or cleanup
        os._exit(0)  # exit immediately without cleanup

    # Register the signal handler
    signal.signal(signal.SIGINT, silent_exit)
    signal.signal(signal.SIGTERM, silent_exit)

    try:
        frontend
    except KeyboardInterrupt:
        # Exit silently on KeyboardInterrupt too
        os._exit(0)
    finally:
        # This will only run if spin() returns normally, not after os._exit()
        sys.exit(0)


if __name__ == "__main__":
    main()
