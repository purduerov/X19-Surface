# ROV X-19 Surface Software (X19-Surface)

Welcome to the **X19-Surface** repository — the topside control software for Purdue ROV's X-19 vehicle. 

This repository houses the ground control station interface, real-time video feeds, telemetry displays, ZeroMQ (ZMQ) hardware messaging wrappers, Protocol Buffer (Protobuf) schemas, and the Flask web application.

---

## 📁 Repository Layout

```
X19-Surface/
├── launch                    # Executable multi-node orchestrator script (tmux-based)
├── launch.yaml               # Declarative configuration for ZMQ nodes, Flask, & Tailwind
├── proto/                    # Google Protocol Buffer schema definitions (.proto)
│   └── telemetry.proto       # Telemetry & joystick command schemas
├── scripts/                  # System provisioning & compilation scripts
│   ├── setup.sh              # Automated dependency installation script
│   └── compile_protos.sh     # Protobuf schema compiler script
├── src/
│   ├── frontend/             # Flask web application & Tailwind UI
│   │   ├── dev-run           # Single-command frontend dev script
│   │   ├── package.json      # Tailwind CSS build scripts & dependencies
│   │   └── src/
│   │       ├── app.py        # Flask backend & Socket.IO server
│   │       ├── static/       # Static assets (compiled tailwind.css, components.css, JS listeners)
│   │       ├── tailwind.config.js # ROV UI design system tokens
│   │       └── templates/    # Jinja2 HTML templates (innovative_ui.html, all_cameras.html, etc.)
│   └── zmq/                  # ZeroMQ messaging framework
│       ├── protocols/        # Generated Protobuf bindings (C++ & Python)
│       └── python/
│           └── messaging/    # ZMQ Publisher/Subscriber python wrappers & nodes
└── testing/                  # Demo ZMQ publisher & test scripts (hello_pub.py, etc.)
```

---

## ⚙️ Setup & Installation

### 1. System & Python Dependencies
Prerequisites include the Protobuf Compiler (`protoc`), ZeroMQ development headers (`libzmq3-dev`), `tmux`, and Python 3.

Run the automated setup script to provision your system:
```bash
./scripts/setup.sh
```
*(This installs `protobuf-compiler`, `libzmq3-dev`, `tmux`, and builds the Python dependencies defined in `requirements.txt` into your virtual environment).*

### 2. Compile Protobuf Schemas
Compile your `.proto` files in the `proto/` directory to generate C++ and Python bindings:
```bash
./scripts/compile_protos.sh
```
This outputs compiled bindings directly to `src/zmq/protocols/cpp` and `src/zmq/protocols/python`.

---

## 🎛️ Multi-Node Orchestration (`launch.yaml` & `./launch`)

We provide a YAML-driven process orchestrator ([launch.yaml](launch.yaml) + [./launch](launch)) powered by `tmux`. It manages all ZMQ nodes, Flask, and Tailwind CSS in a single terminal session without opening multiple windows.

### 1. Launch in Development Mode (includes live Tailwind watcher)
```bash
./launch --dev
```

### 2. Launch in Field Deployment Mode (100% offline, pre-compiled CSS)
```bash
./launch --field
```

### 3. Stop All Running Nodes
```bash
./launch --stop
```

### Adding New ZMQ Nodes to `launch.yaml`
Simply add your new node to the `nodes` list in [launch.yaml](launch.yaml):

```yaml
nodes:
  - name: "Your ZMQ Node"
    cwd: "."
    cmd: "python3 src/zmq/python/messaging/your_node.py"
    mode: "all"  # Options: all | dev | field
```

#### 📌 Tmux Controls inside `./launch`:
- **Switch between node panes**: Press `Ctrl+B` then **Arrow Keys**.
- **Detach session (keep nodes running in background)**: Press `Ctrl+B` then `D`.
- **Re-attach to session**: Run `./launch` or `tmux a`.
- **End the session**: Press `Ctrl + B` then `Q`.

---

## 📹 Video Streaming Architecture & MediaMTX

The video system uses **MediaMTX** on the Surface computer paired with ZeroMQ (ZMQ) IP discovery and FFmpeg RTSP streaming from the vehicle's Raspberry Pi (`X19-Core`).

```
┌──────────────────────────────────────────────┐              ┌──────────────────────────────────────────────┐
│                  X19-Surface                 │              │                   X19-Core                   │
│               (Topside Laptop)               │              │               (Raspberry Pi)                 │
│                                              │              │                                              │
│  ┌────────────────────────────────────────┐  │              │  ┌────────────────────────────────────────┐  │
│  │ mediamtx_node.py                       │  │  ZMQ PUB     │  │ get_ip.py                              │  │
│  │ - Binds ZMQ PUB: tcp://*:5556          │──┼──────────────┼─>│ - Connects ZMQ SUB: tcp://<SURFACE>:5556│  │
│  │ - Topic: 'surface_ip'                  │  │ Port 5556    │  │ - Parses Surface IP payload            │  │
│  └────────────────────────────────────────┘  │ (Protobuf)   │  └───────────────────┬────────────────────┘  │
│                                              │              │                      │ Discovers V4L2        │
│  ┌────────────────────────────────────────┐  │              │                      v Devices               │
│  │ MediaMTX Server Subprocess              │  │              │  ┌────────────────────────────────────────┐  │
│  │ - RTSP Ingestion: port 8554            │<─┼──────────────┼──│ FFmpeg Streamers (videos_launch.py)    │  │
│  │ - WebRTC / API:    port 1984           │  │ RTSP Stream  │  │ - Encodes H.264 / MJPEG                │  │
│  │ - WebRTC:           port 8889           │  │ Port 8554    │  │ - Pushes rtsp://<SURFACE>:8554/camera_1│  │
│  └────────────────────────────────────────┘  │              │  └────────────────────────────────────────┘  │
└──────────────────────────────────────────────┘              └──────────────────────────────────────────────┘
```

### Video Pipeline Sequence
1. **MediaMTX Server Launch**: `mediamtx_node.py` starts the `mediamtx` binary with [`src/zmq/python/videos/mediamtx.yml`](src/zmq/python/videos/mediamtx.yml).
2. **IP Broadcast**: `mediamtx_node.py` obtains the Surface network IP and publishes it over ZMQ on topic `surface_ip` at `tcp://*:5556` using Protobuf (`telemetry_pb2.test`).
3. **Core Discovery**: On `X19-Core`, `get_ip.py` receives the surface IP, runs `v4l2-ctl --list-devices` to auto-discover attached cameras (`exploreHD`, `Arducam`, `Intel`), and launches a `videos_launch.py` process for each camera.
4. **RTSP Ingestion**: `videos_launch.py` runs low-latency FFmpeg pipelines, streaming H.264 video over RTSP to `rtsp://<SURFACE_IP>:8554/camera<N>`.
5. **Web Interface Display**: MediaMTX serves WebRTC video streams consumed directly by the Flask frontend UI.

---

## 🌐 Network Ports & Field Deployment Guide

When deploying on the ROV tether network (Topside laptop + Raspberry Pi), use the following port mapping:

| Port | Protocol | Usage / Node | Description |
|:---:|:---:|:---|:---|
| **5555** | ZMQ (TCP) | Telemetry Publisher (`hello_pub.py`) | Sensor data, depth, IMU telemetry |
| **5556** | ZMQ (TCP) | Surface IP Publisher (`mediamtx_node.py`) | Surface IP discovery broadcast for camera streaming |
| **5558** | ZMQ (TCP) | Joystick Controller (`controller_node.py`) | Publishes mapped `JoystickCommand` input for X19-Core |
| **5562** | ZMQ (TCP) | Controller mapping updates (local) | Active mapping selections from Flask to the controller |
| **5563** | ZMQ (TCP) | Controller heartbeat (local) | Controller liveness and connected joystick count |
| **8554** | RTSP (TCP) | MediaMTX RTSP Receiver | Ingests camera streams pushed from `X19-Core` |
| **8889** | WebRTC (HTTP) | MediaMTX WebRTC Streaming | Low-latency video streaming to browser UI |
| **9997** | HTTP | MediaMTX API | MediaMTX administration and stream status API |
| **5013** | HTTP / WS | Flask Backend (`app.py`) | Topside web GUI & SocketIO real-time dashboard |

The controller node polls pygame at 50 Hz and publishes mapped `JoystickCommand`
messages on topic `joystick`. The first detected joystick is `joystick_left`;
the second is `joystick_right`. The Controller Mapping page sends active mapping
selections to the node, while its status indicator reports how many joysticks the
Surface computer detects.

### Field Setup (Over ROV Tether Network)
1. **Topside Laptop (`X19-Surface`)**:
   Connect to the tether network (e.g., static IP `192.168.1.100` or DHCP). Launch the system:
   ```bash
   ./launch --field
   ```
   *The Surface ZMQ publisher automatically binds to `tcp://*:5556` and broadcasts the Surface IP.*

2. **Vehicle Raspberry Pi (`X19-Core`)**:
   Run the IP subscriber on the Pi, specifying the Surface Topside IP:
   ```bash
   python3 src/python/videos/get_ip.py --surface-address tcp://192.168.1.100:5556
   ```
   *Alternatively, export the environment variable:*
   ```bash
   export SURFACE_ZMQ_ADDRESS="tcp://192.168.1.100:5556"
   python3 src/python/videos/get_ip.py
   ```
   Configure `rov_main.py` to subscribe to the Surface joystick publisher as well
   (replace its loopback address when using the existing Core launch command):
   ```bash
   python3 src/python/thrust/rov_main.py --sub-address tcp://192.168.1.100:5558
   ```

---

## 🛠️ ZeroMQ (ZMQ) Messaging API

To make writing nodes simple and robust, lightweight wrappers wrap ZMQ sockets into easy-to-use classes.

### Python API

#### 1. Publisher (`src.zmq.python.messaging.Publisher`) 
Creates a ZMQ `PUB` socket that serializes and publishes Protobuf messages on a specific topic.

```python
from src.zmq.python.messaging import Publisher
from src.zmq.protocols.python import telemetry_pb2

# Initialize publisher (binds to address by default)
publisher = Publisher(address="tcp://127.0.0.1:5555", topic="telemetry")

# Create and publish a Protobuf message
msg = telemetry_pb2.SensorData(depth=1.24, temperature=21.5)
publisher.publish(msg)

# Clean up
publisher.close()
```

#### 2. Subscriber (`src.zmq.python.messaging.Subscriber`)
Creates a ZMQ `SUB` socket that connects to a publisher, subscribes to a topic, and parses incoming Protobuf payloads.

```python
from src.zmq.python.messaging import Subscriber
from src.zmq.protocols.python import telemetry_pb2

def telemetry_callback(data):
    print(f"Received depth: {data.depth} m, temp: {data.temperature} C")

# Initialize subscriber (connects to address by default)
subscriber = Subscriber(
    address="tcp://127.0.0.1:5555",
    topic="telemetry",
    message_type=telemetry_pb2.SensorData,
    callback=telemetry_callback
)

# Process incoming messages in a loop
subscriber.spin_once(timeout_ms=100)

# Clean up
subscriber.close()
```

#### 3. ZMQ-to-UI SocketIO Bridge Node
A standalone Python subscriber node can connect to ZMQ, receive Protobuf telemetry, and emit JSON events directly to Flask using `socketio.Client()`:

```python
import socketio
import json
from src.zmq.python.messaging import Subscriber
from src.zmq.protocols.python import telemetry_pb2

sio = socketio.Client()
sio.connect("http://127.0.0.1:5013")

def on_telemetry(proto_msg):
    if sio.connected:
        sio.emit("depth", json.dumps({"data": proto_msg.depth}))

subscriber = Subscriber(
    address="tcp://127.0.0.1:5555",
    topic="telemetry",
    message_type=telemetry_pb2.SensorData,
    callback=on_telemetry
)
```

---

## 🎨 Frontend & Tailwind CSS

The frontend software operates **100% offline** without requiring Wi-Fi.

For full frontend documentation, Tailwind component design details, and dev scripts, see [src/frontend/README.md](src/frontend/README.md).

