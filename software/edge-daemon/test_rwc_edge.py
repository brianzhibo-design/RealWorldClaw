#!/usr/bin/env python3
"""Unit and loopback HTTP E2E tests for `rwc-edge` UNS Edge Daemon."""
from __future__ import annotations

import hashlib
import http.server
import pathlib
import sys
import threading
import time
import unittest
import urllib.error

HERE = pathlib.Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import rwc_edge as edge  # noqa: E402


class TestRwcEdgeDaemon(unittest.TestCase):
    def test_uns_store_topics_and_staleness_ttl(self) -> None:
        store = edge.UnsStateStore(site="sz0", cell="cell1", telemetry_ttl_s=60.0)
        store.register_collector(edge.MockEdgeCollector("p2s"))
        t0 = 1_700_000_000.0
        store.poll_all(now_ts=t0)

        fresh = store.snapshot(now_ts=t0 + 10.0)
        self.assertTrue(fresh["ok"])
        self.assertFalse(fresh["any_stale"])
        self.assertIn("rwc/sz0/cell1/p2s/telemetry", fresh["topics"])
        self.assertIn("rwc/sz0/cell1/p2s/camera", fresh["topics"])
        self.assertEqual(fresh["topics"]["rwc/sz0/cell1/p2s/telemetry"]["provenance"], "OFFLINE_SIMULATION_ONLY")

        stale = store.snapshot(now_ts=t0 + 120.0)
        self.assertTrue(stale["any_stale"])
        self.assertTrue(stale["topics"]["rwc/sz0/cell1/p2s/telemetry"]["stale"])

        filtered = store.snapshot(prefix="rwc/sz0/cell1/p2s/camera", now_ts=t0 + 5.0)
        self.assertEqual(filtered["topic_count"], 1)

    def test_loopback_http_auth_snapshot_camera_and_estop(self) -> None:
        store = edge.UnsStateStore(site="lab0", cell="fab1", telemetry_ttl_s=300.0)
        store.register_collector(edge.MockEdgeCollector("p2s"))
        store.poll_all()

        token = "edge-secret-token-for-test"
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), edge.make_edge_handler(store, token))
        thread = threading.Thread(target=srv.serve_forever, daemon=True)
        thread.start()
        base_url = f"http://127.0.0.1:{srv.server_port}"
        try:
            good_client = edge.EdgeRelayClient(base_url, token)
            bad_client = edge.EdgeRelayClient(base_url, "wrong-token")

            # 1) Healthz is unauthenticated
            h = bad_client.fetch_health()
            self.assertTrue(h["ok"])
            self.assertEqual(h["service"], "rwc-edge")

            # 2) Unauthorized access rejected with 401
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                bad_client.fetch_snapshot()
            self.assertEqual(ctx.exception.code, 401)
            ctx.exception.close()

            # 3) Authenticated UNS snapshot & topic prefix filter
            snap = good_client.fetch_snapshot()
            self.assertTrue(snap["ok"])
            self.assertEqual(snap["schema"], "rwc.uns.v1")
            self.assertEqual(snap["devices"], ["p2s"])
            self.assertIn("rwc/lab0/fab1/p2s/telemetry", snap["topics"])

            tel_only = good_client.fetch_snapshot(prefix="rwc/lab0/fab1/p2s/telemetry")
            self.assertEqual(tel_only["topic_count"], 1)

            # 4) Camera JPEG fetch + SHA-256 verification
            frame_bytes, ctype, sha_hdr = good_client.fetch_camera("p2s")
            self.assertEqual(ctype, "image/jpeg")
            self.assertTrue(frame_bytes.startswith(b"\xff\xd8\xff"))
            self.assertEqual(sha_hdr, hashlib.sha256(frame_bytes).hexdigest())

            # 5) Fail-safe E-STOP latches UNS estop topic immediately
            estop = good_client.trigger_estop("test_thermal_halt")
            self.assertTrue(estop["ok"])
            self.assertTrue(estop["estop_latched"])
            post = good_client.fetch_snapshot(prefix="rwc/lab0/fab1/p2s/estop")
            self.assertTrue(post["topics"]["rwc/lab0/fab1/p2s/estop"]["payload"]["latched"])
            self.assertEqual(post["topics"]["rwc/lab0/fab1/p2s/estop"]["payload"]["reason"], "test_thermal_halt")
        finally:
            srv.shutdown()
            srv.server_close()

    def test_invalid_segments_rejected(self) -> None:
        with self.assertRaises(ValueError):
            edge.validate_segment("../escape", field="device")
        with self.assertRaises(ValueError):
            edge.UnsStateStore(site="BAD SPACE")
        _ = time.time()


if __name__ == "__main__":
    unittest.main()
