import os
import sys
import time

# Ensure project root is in sys.path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from src.zmq.python.messaging import Publisher
from src.zmq.protocols.python import telemetry_pb2 
# Initialize publisher (binds to address by default)
publisher = Publisher(address="tcp://127.0.0.1:5555", topic="telemetry")

print("📡 ZMQ Publisher running on tcp://127.0.0.1:5555 topic 'telemetry'...")

strafe = 0.0  # Initialize  value
try:
    while True:
        if strafe == 0.0:
            strafe = 1.0 #start the thruster
        
        msg = telemetry_pb2.ThrusterOrientation(strafe=strafe) #change this to align with each thruster
        publisher.publish(msg)
        print(f"Published ZMQ telemetry packet: strafe={strafe:.2f}", flush=True)
        time.sleep(0.5)
except KeyboardInterrupt:
    print("\nStopping ZMQ publisher...")
finally:
    publisher.close()