#!/usr/bin/env python3
"""Unit and loopback HTTP E2E tests for `rwc-edge` UNS Edge Daemon."""
from __future__ import annotations

import hashlib
import http.server
import json
import pathlib
import sys
import threading
import time
import unittest
import urllib.error
import urllib.request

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

    def test_bambu_flat_keys_and_estop_isolation(self) -> None:
        # 1) BambuLanEdgeCollector maps BambuLanBackend's flat status() keys accurately
        collector = edge.BambuLanEdgeCollector("p2s-live", host="127.0.0.1", serial="01P00A000000000", live=True)

        class _FlatLiveBackend:
            def status(self) -> dict:
                return {
                    "live_transport_status": "live_connected",
                    "gcode_state": "RUNNING",
                    "nozzle_temp_c": 215.0,
                    "bed_temp_c": 60.0,
                    "chamber_temp_c": 35.0,
                    "mc_percent": 45,
                }

            def emergency_stop(self) -> dict:
                return {"ok": False, "error": "transport_offline"}

        collector._backend = _FlatLiveBackend()  # type: ignore[assignment]
        polled = collector.poll()
        self.assertEqual(polled["telemetry"]["nozzle_temp_c"], 215.0)
        self.assertEqual(polled["telemetry"]["bed_temp_c"], 60.0)
        self.assertEqual(polled["telemetry"]["progress_pct"], 45)
        self.assertTrue(polled["telemetry"]["physical_printer_connected"])

        # Failed backend emergency_stop must NOT silently latch estop_confirmed
        failed_stop = collector.emergency_stop("test_fail")
        self.assertFalse(failed_stop["ok"])
        self.assertFalse(failed_stop["latched"])
        self.assertEqual(failed_stop["state"], "unconfirmed")

        # 2) trigger_estop_all isolates crashing collector and still halts remaining devices
        class _CrashingCollector(edge.EdgeCollector):
            device_id = "bad-dev"
            provenance = "OFFLINE_SIMULATION_ONLY"

            def poll(self) -> dict:
                return {"telemetry": {}, "status": {"online": True}, "estop": {"latched": False}}

            def emergency_stop(self, reason: str) -> dict:
                raise RuntimeError("serial bus disconnected")

        store = edge.UnsStateStore(site="lab0", cell="fab1", telemetry_ttl_s=60.0)
        store.register_collector(_CrashingCollector())
        store.register_collector(edge.MockEdgeCollector("good-dev"))
        res = store.trigger_estop_all("fault_isolation_test")
        self.assertFalse(res["ok"])
        self.assertTrue(res["partial_failure"])
        by_dev = {r["device_id"]: r for r in res["receipts"]}
        self.assertFalse(by_dev["bad-dev"]["ok"])
        self.assertTrue(by_dev["good-dev"]["ok"])
        self.assertTrue(by_dev["good-dev"]["latched"])

    def test_http_hardening_empty_token_bad_length_and_stale_camera(self) -> None:
        store = edge.UnsStateStore(site="lab0", cell="fab1", telemetry_ttl_s=1.0)
        store.register_collector(edge.MockEdgeCollector("p2s"))
        # Empty bearer token rejected at handler construction
        with self.assertRaises(ValueError):
            edge.make_edge_handler(store, "")

        # Poll at an old timestamp so camera frame exceeds TTL
        store.poll_all(now_ts=time.time() - 30.0)
        token = "strong-edge-test-token-1234567890"
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), edge.make_edge_handler(store, token))
        thread = threading.Thread(target=srv.serve_forever, daemon=True)
        thread.start()
        base_url = f"http://127.0.0.1:{srv.server_port}"
        try:
            client = edge.EdgeRelayClient(base_url, token)
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                client.fetch_camera("p2s")
            self.assertEqual(ctx.exception.code, 410)
            ctx.exception.close()

            # Invalid Content-Length returns 400
            req = urllib.request.Request(
                f"{base_url}/uns/estop",
                data=b"{}",
                headers={"Authorization": f"Bearer {token}", "Content-Length": "not-a-number"},
                method="POST",
            )
            with self.assertRaises(urllib.error.HTTPError) as cctx:
                urllib.request.urlopen(req, timeout=5)
            self.assertEqual(cctx.exception.code, 400)
            cctx.exception.close()
        finally:
            srv.shutdown()
            srv.server_close()


    def test_ring_buffer_history_bounded_and_http_query(self) -> None:
        # 1) Default max_events=512 evicts oldest entries cleanly once exceeded
        default_store = edge.UnsStateStore(site="lab0", cell="fab1")
        self.assertEqual(default_store.max_events, 512)
        default_store.register_collector(edge.MockEdgeCollector("p2s"))
        t0 = 1_700_000_000.0
        for i in range(525):
            default_store.poll_all(now_ts=t0 + i)
        full_hist = default_store.history()
        self.assertTrue(full_hist["ok"])
        self.assertEqual(full_hist["max_events"], 512)
        self.assertEqual(full_hist["total_buffered"], 512)
        self.assertEqual(full_hist["count"], 512)
        self.assertEqual(full_hist["latest_seq"], 525)
        self.assertEqual(full_hist["events"][0]["seq"], 14)
        self.assertEqual(full_hist["events"][-1]["seq"], 525)

        # 2) HTTP /v1/history filtering by device, limit, and since_seq
        store = edge.UnsStateStore(site="lab0", cell="fab1", max_events=8)
        store.register_collector(edge.MockEdgeCollector("p2s"))
        store.register_collector(edge.MockEdgeCollector("cnc0"))
        for i in range(5):
            store.poll_all(now_ts=t0 + i * 10.0)
        # 10 total events -> bounded to last 8 (seqs 3..10)
        token = "edge-history-test-token-123456"
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), edge.make_edge_handler(store, token))
        thread = threading.Thread(target=srv.serve_forever, daemon=True)
        thread.start()
        base_url = f"http://127.0.0.1:{srv.server_port}"
        try:
            client = edge.EdgeRelayClient(base_url, token)
            all_h = client.fetch_history()
            self.assertEqual(all_h["total_buffered"], 8)
            self.assertEqual(all_h["count"], 8)
            self.assertEqual([e["seq"] for e in all_h["events"]], list(range(3, 11)))

            p2s_lim = client.fetch_history(device="p2s", limit=2)
            self.assertEqual(p2s_lim["device"], "p2s")
            self.assertEqual(p2s_lim["count"], 2)
            self.assertTrue(all(e["device"] == "p2s" for e in p2s_lim["events"]))
            # Chronological replay order (oldest to newest within last 2)
            self.assertLess(p2s_lim["events"][0]["seq"], p2s_lim["events"][1]["seq"])
            self.assertIn("telemetry", p2s_lim["events"][0]["channels"])

            since_h = client.fetch_history(since_seq=8)
            self.assertEqual([e["seq"] for e in since_h["events"]], [9, 10])

            # Invalid device or limit rejected with 400
            for bad_url in (
                f"{base_url}/v1/history?limit=0",
                f"{base_url}/v1/history?limit=abc",
                f"{base_url}/v1/history?device=../evil",
            ):
                req = urllib.request.Request(bad_url, headers={"Authorization": f"Bearer {token}"})
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(req, timeout=5)
                self.assertEqual(ctx.exception.code, 400, bad_url)
                ctx.exception.close()
        finally:
            srv.shutdown()
            srv.server_close()

    def test_sse_stream_live_updates_filtering_and_finite_timeout(self) -> None:
        store = edge.UnsStateStore(site="lab0", cell="fab1", max_events=64)
        store.register_collector(edge.MockEdgeCollector("p2s"))
        store.register_collector(edge.MockEdgeCollector("cnc0"))
        store.poll_all()  # Initial seqs 1 & 2

        token = "edge-sse-test-token-1234567890"
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), edge.make_edge_handler(store, token))
        thread = threading.Thread(target=srv.serve_forever, daemon=True)
        thread.start()
        base_url = f"http://127.0.0.1:{srv.server_port}"
        try:
            # 1) Live SSE wire-format test: headers flush immediately, then 2 live polls yield 2 frames for p2s
            req = urllib.request.Request(
                f"{base_url}/v1/stream?max_events=2&timeout_s=3.0&device=p2s",
                headers={"Authorization": f"Bearer {token}", "Accept": "text/event-stream"},
            )
            t_start = time.monotonic()
            with urllib.request.urlopen(req, timeout=5.0) as resp:
                self.assertEqual(resp.status, 200)
                self.assertIn("text/event-stream", str(resp.headers.get("Content-Type")))
                # Trigger two poll cycles after headers have been flushed (race-free)
                store.poll_all()
                store.poll_all()
                raw_sse = resp.read().decode("utf-8")
            elapsed = time.monotonic() - t_start
            self.assertLess(elapsed, 2.0)

            frames = [blk for blk in raw_sse.split("\n\n") if blk.strip()]
            self.assertEqual(len(frames), 2)
            seqs: list[int] = []
            for frame in frames:
                lines = frame.splitlines()
                self.assertEqual(lines[0], "event: uns_update")
                self.assertTrue(lines[1].startswith("data: "))
                payload = json.loads(lines[1][len("data: ") :])
                self.assertEqual(payload["event"], "uns_update")
                self.assertEqual(payload["device"], "p2s")
                self.assertEqual(payload["topic"], "rwc/lab0/fab1/p2s/telemetry")
                self.assertIn("telemetry", payload["channels"])
                seqs.append(payload["seq"])
            self.assertLess(seqs[0], seqs[1])

            # 2) Idle finite timeout exits cleanly without hanging
            client = edge.EdgeRelayClient(base_url, token)
            t_idle = time.monotonic()
            idle_events = client.stream_events(max_events=5, timeout_s=0.15)
            self.assertEqual(idle_events, [])
            self.assertLess(time.monotonic() - t_idle, 1.5)

            # 3) Replay from since_seq via EdgeRelayClient.stream_events
            replay_events = client.stream_events(max_events=2, timeout_s=1.0, device="cnc0", since_seq=0)
            self.assertEqual(len(replay_events), 2)
            self.assertTrue(all(ev["device"] == "cnc0" for ev in replay_events))

            # 4) Invalid SSE parameters rejected with 400 JSON before streaming
            for bad_qs in ("max_events=0", "timeout_s=0", "timeout_s=nan", "device=../bad"):
                bad_req = urllib.request.Request(
                    f"{base_url}/v1/stream?{bad_qs}",
                    headers={"Authorization": f"Bearer {token}"},
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(bad_req, timeout=5)
                self.assertEqual(ctx.exception.code, 400, bad_qs)
                ctx.exception.close()
        finally:
            srv.shutdown()
            srv.server_close()

    def test_hmac_sha256_auth_valid_expired_tampered_and_replay_window(self) -> None:
        store = edge.UnsStateStore(site="lab0", cell="fab1")
        store.register_collector(edge.MockEdgeCollector("p2s"))
        store.register_collector(edge.MockEdgeCollector("cnc0"))
        store.poll_all()

        bearer_token = "edge-bearer-secret-token-123456"
        hmac_secret = "edge-hmac-signing-secret-abcdef"
        srv = http.server.ThreadingHTTPServer(
            ("127.0.0.1", 0),
            edge.make_edge_handler(store, bearer_token, hmac_secret=hmac_secret, replay_window_s=300.0),
        )
        thread = threading.Thread(target=srv.serve_forever, daemon=True)
        thread.start()
        base_url = f"http://127.0.0.1:{srv.server_port}"
        try:
            # 1) Valid HMAC client works across GET snapshot, GET history, GET SSE, and POST estop
            hmac_client = edge.EdgeRelayClient(
                base_url,
                token="",
                auth_mode="hmac",
                hmac_secret=hmac_secret,
            )
            snap = hmac_client.fetch_snapshot(device="p2s", cell="fab1")
            self.assertTrue(snap["ok"])
            self.assertEqual(snap["devices"], ["p2s"])

            hist = hmac_client.fetch_history(device="p2s", limit=5)
            self.assertEqual(hist["count"], 1)

            streamed = hmac_client.stream_events(max_events=1, timeout_s=1.0, device="p2s", since_seq=0)
            self.assertEqual(len(streamed), 1)

            estop_res = hmac_client.trigger_estop("hmac_verified_halt")
            self.assertTrue(estop_res["ok"])
            self.assertTrue(estop_res["estop_latched"])

            # 2) Bearer token auth remains 100% compatible alongside HMAC
            bearer_client = edge.EdgeRelayClient(base_url, bearer_token, auth_mode="bearer")
            self.assertTrue(bearer_client.fetch_snapshot()["ok"])

            # 3) Boundary valid timestamp inside 300s replay window (290s ago) succeeds
            path = "/v1/snapshot?device=p2s"
            ok_hdrs = edge.build_hmac_headers(hmac_secret, method="GET", path=path, timestamp=int(time.time()) - 290)
            with urllib.request.urlopen(urllib.request.Request(f"{base_url}{path}", headers=ok_hdrs), timeout=5) as r:
                self.assertEqual(r.status, 200)

            # 4) Expired past (>300s) and future (>300s) timestamps rejected with 401
            for offset_s in (-305, 305):
                exp_hdrs = edge.build_hmac_headers(
                    hmac_secret, method="GET", path=path, timestamp=int(time.time()) + offset_s
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(urllib.request.Request(f"{base_url}{path}", headers=exp_hdrs), timeout=5)
                self.assertEqual(ctx.exception.code, 401)
                err_body = json.loads(ctx.exception.read().decode("utf-8"))
                self.assertEqual(err_body["code"], "HMAC_TIMESTAMP_EXPIRED")
                ctx.exception.close()

            # 5) Tampered signature rejected with 401
            bad_sig_hdrs = edge.build_hmac_headers(hmac_secret, method="GET", path=path)
            orig_sig = bad_sig_hdrs["X-RWC-Signature"]
            flipped_last = "0" if orig_sig[-1] != "0" else "1"
            bad_sig_hdrs["X-RWC-Signature"] = orig_sig[:-1] + flipped_last
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(urllib.request.Request(f"{base_url}{path}", headers=bad_sig_hdrs), timeout=5)
            self.assertEqual(ctx.exception.code, 401)
            self.assertEqual(json.loads(ctx.exception.read().decode("utf-8"))["code"], "HMAC_INVALID_SIGNATURE")
            ctx.exception.close()

            # 6) Replaying signature against different query/path rejected with 401
            signed_p2s = edge.build_hmac_headers(hmac_secret, method="GET", path="/v1/snapshot?device=p2s")
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(
                    urllib.request.Request(f"{base_url}/v1/snapshot?device=cnc0", headers=signed_p2s),
                    timeout=5,
                )
            self.assertEqual(ctx.exception.code, 401)
            ctx.exception.close()

            # 7) Tampered POST body rejected with 401
            orig_body = json.dumps({"reason": "original"}).encode("utf-8")
            tampered_body = json.dumps({"reason": "tampered"}).encode("utf-8")
            post_hdrs = edge.build_hmac_headers(hmac_secret, method="POST", path="/v1/estop", body=orig_body)
            post_hdrs["Content-Type"] = "application/json"
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(
                    urllib.request.Request(f"{base_url}/v1/estop", data=tampered_body, headers=post_hdrs, method="POST"),
                    timeout=5,
                )
            self.assertEqual(ctx.exception.code, 401)
            self.assertEqual(json.loads(ctx.exception.read().decode("utf-8"))["code"], "HMAC_INVALID_SIGNATURE")
            ctx.exception.close()

            # 8) Incomplete headers, bad prefix, non-ASCII timestamp, and Bearer+tampered HMAC all rejected 401
            bad_header_sets = [
                {"X-RWC-Timestamp": str(int(time.time()))},
                {"X-RWC-Signature": "sha256=" + ("a" * 64)},
                {"X-RWC-Timestamp": str(int(time.time())), "X-RWC-Signature": "md5=" + ("a" * 64)},
                {"X-RWC-Timestamp": "not-a-timestamp", "X-RWC-Signature": "sha256=" + ("a" * 64)},
                {
                    "Authorization": f"Bearer {bearer_token}",
                    "X-RWC-Timestamp": str(int(time.time())),
                    "X-RWC-Signature": "sha256=" + ("0" * 64),
                },
            ]
            for hdrs in bad_header_sets:
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(urllib.request.Request(f"{base_url}{path}", headers=hdrs), timeout=5)
                self.assertEqual(ctx.exception.code, 401, hdrs)
                ctx.exception.close()
        finally:
            srv.shutdown()
            srv.server_close()

    def test_v1_snapshot_device_and_cell_filtering(self) -> None:
        store = edge.UnsStateStore(site="sz0", cell="fab1", telemetry_ttl_s=120.0)
        store.register_collector(edge.MockEdgeCollector("p2s"))
        store.register_collector(edge.MockEdgeCollector("cnc0"))
        store.poll_all()

        token = "edge-filter-test-token-1234567"
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), edge.make_edge_handler(store, token))
        thread = threading.Thread(target=srv.serve_forever, daemon=True)
        thread.start()
        base_url = f"http://127.0.0.1:{srv.server_port}"
        try:
            client = edge.EdgeRelayClient(base_url, token)

            full = client.fetch_snapshot()
            self.assertEqual(full["devices"], ["cnc0", "p2s"])
            self.assertEqual(full["topic_count"], 8)

            only_p2s = client.fetch_snapshot(device="p2s")
            self.assertEqual(only_p2s["devices"], ["p2s"])
            self.assertEqual(only_p2s["topic_count"], 4)
            self.assertTrue(all(t.startswith("rwc/sz0/fab1/p2s/") for t in only_p2s["topics"]))

            unknown_dev = client.fetch_snapshot(device="laser9")
            self.assertEqual(unknown_dev["devices"], [])
            self.assertEqual(unknown_dev["topic_count"], 0)
            self.assertEqual(unknown_dev["topics"], {})

            matching_cell = client.fetch_snapshot(cell="fab1")
            self.assertEqual(matching_cell["devices"], ["cnc0", "p2s"])
            self.assertEqual(matching_cell["topic_count"], 8)

            other_cell = client.fetch_snapshot(cell="fab2")
            self.assertEqual(other_cell["devices"], [])
            self.assertEqual(other_cell["topic_count"], 0)
            self.assertEqual(other_cell["topics"], {})

            both_match = client.fetch_snapshot(device="cnc0", cell="fab1")
            self.assertEqual(both_match["devices"], ["cnc0"])
            self.assertEqual(both_match["topic_count"], 4)

            for bad_url in (
                f"{base_url}/v1/snapshot?device=../escape",
                f"{base_url}/v1/snapshot?cell=BAD%20CELL",
            ):
                req = urllib.request.Request(bad_url, headers={"Authorization": f"Bearer {token}"})
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(req, timeout=5)
                self.assertEqual(ctx.exception.code, 400, bad_url)
                ctx.exception.close()
        finally:
            srv.shutdown()
            srv.server_close()


if __name__ == "__main__":
    unittest.main()
