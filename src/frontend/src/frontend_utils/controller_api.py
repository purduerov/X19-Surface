import os
import json
from pathlib import Path
from flask import jsonify, request

from src.zmq.python.controller.mapping import validate_mapping


class ControllerRoutes:
    def __init__(self, app, logger):
        self.app = app
        self.logger = logger
        project_root = Path(__file__).resolve().parents[4]
        self.config_file = os.getenv(
            "CONTROLLER_MAPPING_FILE",
            str(project_root / "src" / "zmq" / "python" / "controller" / "mappings.json"),
        )
        self.register_routes()

    def load_configs(self):
        """Load controller configurations from file"""
        try:
            # Only log at debug level for routine operations
            self.logger.debug(
                f"Loading controller configurations from {self.config_file}"
            )
            with open(self.config_file, "r") as f:
                configs = json.load(f)
                # Log config names at debug level
                config_names = list(configs.keys())
                self.logger.debug(
                    f"Loaded {len(config_names)} configurations: {config_names}"
                )
                return configs
        except FileNotFoundError:
            self.logger.warning(f"Configuration file not found: {self.config_file}")
            return {}
        except json.JSONDecodeError:
            self.logger.error(f"Invalid JSON in configuration file: {self.config_file}")
            return {}

    def save_config(self, mapping):
        """Save controller mapping to file"""
        os.makedirs(os.path.dirname(self.config_file), exist_ok=True)
        temporary_file = f"{self.config_file}.tmp"
        with open(temporary_file, "w", encoding="utf-8") as f:
            json.dump(mapping, f, indent=2)
            f.write("\n")
        os.replace(temporary_file, self.config_file)
        self.logger.info("Saved controller mappings to %s", self.config_file)

    def register_routes(self):
        """Register all controller-related routes with the Flask app"""

        @self.app.route("/api/controller/configs", methods=["GET"])
        def get_configs():
            """Get current controller button configuration"""
            configs = self.load_configs()
            # Only return a list of the keys in the mapping
            configs = list(configs.keys())
            self.logger.info(f"Current configs: {configs}")
            return jsonify(configs)

        @self.app.route("/api/controller/configs/<config_name>", methods=["GET"])
        def get_config(config_name):
            """Get a specific controller button configuration"""
            configs = self.load_configs()
            config = configs.get(config_name)
            if config:
                # self.logger.info(f"Config for {config_name}: {config}")
                return jsonify(config)
            else:
                return jsonify({"error": "Config not found"}), 404

        @self.app.route("/api/controller/configs/<config_name>", methods=["PUT"])
        def update_config(config_name):
            """Update controller button configurations"""
            configs = self.load_configs()
            new_config = request.get_json(silent=True)
            if not isinstance(new_config, dict):
                return jsonify({"error": "Configuration must be a JSON object"}), 400
            try:
                validate_mapping(new_config)
            except ValueError as exc:
                return jsonify({"error": str(exc)}), 400
            configs[config_name] = new_config
            self.save_config(configs)
            self.logger.info("Updated controller mapping %s", config_name)
            return jsonify({"message": "Config updated successfully"}), 200

        @self.app.route("/api/controller/configs/<config_name>", methods=["DELETE"])
        def delete_config(config_name):
            """Delete a specific controller button configuration"""
            configs = self.load_configs()
            if config_name in configs:
                del configs[config_name]
                self.save_config(configs)
                self.logger.info(f"Deleted config for {config_name}")
                return jsonify({"message": "Config deleted successfully"}), 200
            else:
                return jsonify({"error": "Config not found"}), 404
