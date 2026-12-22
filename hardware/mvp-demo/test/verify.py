#!/usr/bin/env python3
"""
RealWorldClaw P0.2 MVP — Hardware Verification Script
Tests MQTT communication with ESP32 device.

Usage:
    pip install paho-mqtt
    python verify.py [--broker localhost] [--port 1883] [--device esp32-mvp-001]
"""

import argparse
import json
import sys
import time
import paho.mqtt.client as mqtt

TIMEOUT = 10  # seconds


def make_client(client_id: str) -> mqtt.Client:
    if hasattr(mqtt, "CallbackAPIVersion"):  # paho-mqtt 2.x
        return mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id)
    return mqtt.Client(client_id=client_id)


def test_device(broker: str, port: int, device_id: str):
    results = {"telemetry": False, "relay_on": False, "relay_off": False, "ping": False}
    state = {"relay": None}  # relay state in the latest telemetry

    def wait_for(done, seconds: float) -> bool:
        end = time.monotonic() + seconds
        while not done():
            if time.monotonic() > end:
                return False
            time.sleep(0.1)
        return True

    def on_message(client, userdata, msg):
        try:
            data = json.loads(msg.payload)
        except json.JSONDecodeError:
            return
        topic = msg.topic
        if topic.endswith("/telemetry"):
            if "temperature" in data and "humidity" in data:
                state["relay"] = data.get("relay")
                if not results["telemetry"]:
                    print(f"  ✅ Telemetry: T={data['temperature']}°C H={data['humidity']}% relay={data.get('relay')}")
                results["telemetry"] = True
        elif topic.endswith("/status"):
            if data.get("status") == "pong":
                results["ping"] = True
                print("  ✅ Ping/Pong OK")

    client = make_client(f"rwc-test-{int(time.time())}")
    client.on_message = on_message

    print(f"🔌 Connecting to {broker}:{port}...")
    try:
        client.connect(broker, port, 60)
    except Exception as e:
        print(f"❌ Connection failed: {e}")
        sys.exit(1)

    prefix = f"rwc/{device_id}"
    client.subscribe(f"{prefix}/telemetry")
    client.subscribe(f"{prefix}/status")
    client.loop_start()

    # Test 1: Wait for telemetry
    print("\n📊 Test 1: Waiting for telemetry data...")
    if not wait_for(lambda: results["telemetry"], TIMEOUT):
        print("  ❌ No telemetry received (is device powered on?)")

    # Test 2: Ping
    print("\n🏓 Test 2: Ping...")
    client.publish(f"{prefix}/command", json.dumps({"action": "ping"}))
    if not wait_for(lambda: results["ping"], 5):
        print("  ❌ No pong response")

    # Tests 3 and 4: switch the relay and wait until the telemetry says so.
    # This shows that the board obeyed; only the click shows that the relay moved.
    for action, want, title in (
        ("relay_on", True, "💡 Test 3: Relay ON..."),
        ("relay_off", False, "🔌 Test 4: Relay OFF..."),
    ):
        print(f"\n{title}")
        state["relay"] = None  # ignore telemetry from before the command
        client.publish(f"{prefix}/command", json.dumps({"action": action}))
        results[action] = wait_for(lambda want=want: state["relay"] is want, TIMEOUT)
        if results[action]:
            print(f"  ✅ Telemetry reports relay={want} — did you hear the click?")
        else:
            print(f"  ❌ Telemetry never reported relay={want}")

    client.loop_stop()
    client.disconnect()

    # Summary
    print("\n" + "=" * 40)
    print("📋 Results:")
    passed = sum(1 for v in results.values() if v)
    for test, ok in results.items():
        print(f"  {'✅' if ok else '❌'} {test}")
    print(f"\n  {passed}/{len(results)} passed")
    return passed == len(results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="RWC MVP Hardware Verification")
    parser.add_argument("--broker", default="localhost", help="host name or IP of the MQTT broker")
    parser.add_argument("--port", type=int, default=1883)
    parser.add_argument("--device", default="esp32-mvp-001")
    args = parser.parse_args()

    ok = test_device(args.broker, args.port, args.device)
    sys.exit(0 if ok else 1)
