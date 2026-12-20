from __future__ import annotations

import json
import os
import sys
import unittest
from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))
os.environ.setdefault("FOG_TABLE_NAME", "fog-mode-test-table")
os.environ.setdefault("AWS_DEFAULT_REGION", "ap-south-1")

from fog_core.aws_clients import ClientError
from fog_core.live_sync import validate_external_api_url
from fog_core.north_india_data import IST, build_preset_scenarios
from fog_core.store import FogStore, sanitize_trip_for_client, to_ddb


class _FakeTable:
    def __init__(self) -> None:
        self.items: dict[tuple[str, str], dict] = {}
        self.fail_next_conditional = False

    def put_item(self, Item: dict) -> None:
        self.items[(Item["PK"], Item["SK"])] = dict(Item)

    def get_item(self, Key: dict) -> dict:
        item = self.items.get((Key["PK"], Key["SK"]))
        return {"Item": dict(item)} if item else {}

    def delete_item(self, Key: dict) -> None:
        self.items.pop((Key["PK"], Key["SK"]), None)

    def update_item(self, Key: dict, UpdateExpression: str, ExpressionAttributeValues: dict, ConditionExpression: str | None = None) -> None:
        if ConditionExpression and self.fail_next_conditional:
            self.fail_next_conditional = False
            raise ClientError({"Error": {"Code": "ConditionalCheckFailedException", "Message": "cond"}}, "UpdateItem")
        item = dict(self.items.get((Key["PK"], Key["SK"]), {"PK": Key["PK"], "SK": Key["SK"]}))
        if "last_alert_sig" in item and ConditionExpression and ":sig" in ExpressionAttributeValues:
            if item["last_alert_sig"] == ExpressionAttributeValues[":sig"]:
                raise ClientError({"Error": {"Code": "ConditionalCheckFailedException", "Message": "dup"}}, "UpdateItem")
        if ":ev" in ExpressionAttributeValues:
            item["evaluation"] = ExpressionAttributeValues[":ev"]
            item["physical_state"] = ExpressionAttributeValues[":ps"]
            item["current_action"] = ExpressionAttributeValues[":act"]
            item["recovery_streak"] = ExpressionAttributeValues[":rs"]
        if ":laa" in ExpressionAttributeValues:
            item["last_alert_action"] = ExpressionAttributeValues[":laa"]
            item["last_alert_sig"] = ExpressionAttributeValues[":sig"]
            item["last_alert_miss_prob"] = ExpressionAttributeValues[":lmp"]
        if ":cap" in ExpressionAttributeValues:
            cur = int(item.get("sms_sent", 0))
            if cur >= int(ExpressionAttributeValues[":cap"]):
                raise ClientError({"Error": {"Code": "ConditionalCheckFailedException", "Message": "cap"}}, "UpdateItem")
            item["sms_sent"] = cur + 1
        self.items[(Key["PK"], Key["SK"])] = item

    def query(self, **kwargs) -> dict:
        idx = kwargs.get("IndexName")
        vals = list(self.items.values())
        # Filter lightly by looking at stringified expression or matching PK/GSI keys in fake store
        out = []
        # Extract KeyConditionExpression values cleanly when possible
        kce = kwargs.get("KeyConditionExpression")
        expr_vals = getattr(kce, "_values", None)
        if idx == "GSI1" and expr_vals and len(expr_vals) >= 2:
            target = expr_vals[1]
            out = [i for i in vals if i.get("GSI1PK") == target]
        elif idx == "GSI2" and expr_vals and len(expr_vals) >= 2:
            target = expr_vals[1]
            out = [i for i in vals if i.get("GSI2PK") == target]
            out.sort(key=lambda x: x.get("GSI2SK", ""), reverse=not kwargs.get("ScanIndexForward", True))
        elif expr_vals:
            pk = expr_vals[1]
            prefix = expr_vals[3] if len(expr_vals) >= 4 else None
            out = [i for i in vals if i.get("PK") == pk and (not prefix or i.get("SK", "").startswith(prefix))]
            out.sort(key=lambda x: x.get("SK", ""), reverse=not kwargs.get("ScanIndexForward", True))
        limit = kwargs.get("Limit")
        if limit:
            out = out[:limit]
        return {"Items": out}


def _make_fake_store() -> FogStore:
    s = FogStore.__new__(FogStore)
    s.table_name = "fake-table"
    s.ddb = None
    s.table = _FakeTable()
    return s


class FogModeHandlerTests(unittest.TestCase):
    def test_ssrf_guard_blocks_unsafe_urls_and_allows_https(self) -> None:
        for bad in (
            "http://example.com/status",
            "https://localhost/api",
            "https://127.0.0.1/api",
            "https://169.254.169.254/latest/meta-data",
            "https://10.0.0.5/internal",
        ):
            ok, _ = validate_external_api_url(bad)
            self.assertFalse(ok, f"Should reject {bad}")
        ok, err = validate_external_api_url("https://api.railradar.in/v1/train/{train_no}")
        self.assertTrue(ok, err)

    def test_sanitize_trip_masks_pii(self) -> None:
        raw = {"trip_id": "t1", "phone_e164": "+919876543210", "email": "traveler@example.com"}
        clean = sanitize_trip_for_client(raw)
        self.assertNotIn("phone_e164", clean)
        self.assertNotIn("email", clean)
        self.assertTrue(clean["has_phone"])
        self.assertTrue(clean["has_email"])
        self.assertEqual(clean["masked_phone"], "+91••••3210")
        self.assertEqual(clean["masked_email"], "t***@example.com")

    def test_atomic_alert_dedup_and_material_escalation(self) -> None:
        fake = _make_fake_store()
        sc = build_preset_scenarios(datetime(2026, 12, 16, 22, 30, tzinfo=IST))["silent_fog_trap"]
        trip = {
            "trip_id": "t-esc",
            "session_id": "sess-1",
            "train": sc["train"],
            "leg2": sc["leg2"],
            "created_at_iso": "2026-12-16T22:30:00+05:30",
        }
        fake.put_trip(trip)
        ev1 = {
            "action": "RECOVER_NOW",
            "physical_state": "BROKEN",
            "alert_worthy": True,
            "miss_probability": 0.96,
            "total_viable_seats": 6,
            "minutes_to_cutoff": 20,
        }
        self.assertTrue(fake.update_trip_evaluation("t-esc", ev1, 0))
        # Exact duplicate signature must NOT re-alert
        self.assertFalse(fake.update_trip_evaluation("t-esc", ev1, 0))
        # Seat drop <= 2 within RECOVER_NOW SHOULD escalate!
        ev2 = dict(ev1, total_viable_seats=2)
        self.assertTrue(fake.update_trip_evaluation("t-esc", ev2, 0))

    def test_dispatcher_handles_eventbridge_envelope_and_session_attr(self) -> None:
        import handlers.dispatcher as disp

        fake = _make_fake_store()
        sns_mock = MagicMock()
        sns_mock.publish.return_value = {"MessageId": "msg-123"}

        with patch.object(disp, "store", fake), patch.object(disp, "sns", sns_mock), patch.object(disp, "TOPIC_ARN", "arn:aws:sns:ap-south-1:123:fog-alerts"):
            res = disp.handler(
                {
                    "source": "fogmode.decision",
                    "detail-type": "FogAlertTriggered",
                    "detail": {
                        "trip": {"trip_id": "abc", "session_id": "sess-42", "title": "12301 -> 12015", "phone_e164": "+919876543210"},
                        "evaluation": {
                            "action": "RECOVER_NOW",
                            "physical_state": "BROKEN",
                            "headline": "Missed Leg 2",
                            "alert_rationale": "P10 misses departure.",
                            "miss_probability": 0.97,
                            "reported_delay_min": 60,
                            "implied_min_delay_min": 120,
                            "staleness_min": 40,
                            "eta_p10_iso": "2026-12-16T23:55:00+05:30",
                            "eta_p50_iso": "2026-12-17T00:25:00+05:30",
                            "eta_p90_iso": "2026-12-17T01:05:00+05:30",
                            "transfer_regime": "Cross-FOB",
                            "transfer_min_min": 15,
                            "transfer_max_min": 28,
                            "recoverable_refund_inr": 800,
                            "explanation": ["Delay exceeds gap."],
                            "sms_payload": "FOG MODE [RECOVER_NOW]: Test",
                        },
                    },
                },
                None,
            )
        self.assertEqual(res["sns_topic_message_id"], "msg-123")
        self.assertEqual(res["sms_status"], "sent")
        topic_call = sns_mock.publish.call_args_list[0].kwargs
        self.assertEqual(topic_call["MessageAttributes"]["session_id"]["StringValue"], "sess-42")

    def test_decision_stream_auto_probe_and_eventbus_emit(self) -> None:
        import handlers.decision as dec

        fake = _make_fake_store()
        now = datetime.now(IST)
        sc = build_preset_scenarios(now)["silent_fog_trap"]
        sc["train"]["reported_delay_min"] = 95
        fake.put_train(sc["train"])
        fake.put_trip({
            "trip_id": "t-stream",
            "session_id": "sess-9",
            "title": sc["title"],
            "train": sc["train"],
            "leg2": sc["leg2"],
            "mobility_profile": "standard_luggage",
            "created_at_iso": now.isoformat(),
        })
        events_mock = MagicMock()
        with patch.object(dec, "store", fake), patch.object(dec, "events_client", events_mock), patch.object(dec, "EVENT_BUS_NAME", "fog-mode-bus"):
            res = dec.handler(
                {
                    "Records": [
                        {
                            "dynamodb": {
                                "OldImage": {"entity_type": {"S": "TRAIN"}, "train": {"M": to_ddb({"train_no": "12301", "corridor_segment": "CNB-TDL", "reported_delay_min": 25})}},
                                "NewImage": {"PK": {"S": f"TRAIN#12301#{sc['train']['run_date']}"}, "entity_type": {"S": "TRAIN"}, "train": {"M": to_ddb(sc["train"])}},
                            }
                        }
                    ]
                },
                None,
            )
        self.assertEqual(res["mode"], "stream")
        self.assertTrue(len(fake.list_probes("CNB-TDL")) >= 1)
        self.assertTrue(events_mock.put_events.called)
        self.assertTrue(len(fake.list_trip_decisions("t-stream")) >= 1)

    def test_api_real_leg2_catalog_schedule_and_context_patch(self) -> None:
        import handlers.api as api

        fake = _make_fake_store()
        sched_mock = MagicMock()
        sns_mock = MagicMock()
        with patch.object(api, "store", fake), patch.object(api, "scheduler", sched_mock), patch.object(api, "sns", sns_mock):
            create_resp = api.handler(
                {
                    "requestContext": {"http": {"method": "POST"}},
                    "rawPath": "/trips",
                    "headers": {"X-Fog-Session": "sess-ui"},
                    "body": json.dumps({
                        "train_no": "12417",
                        "boarding_station": "CNB",
                        "interchange_station": "NDLS",
                        "leg2_type": "train",
                        "leg2_service_id": "12015",
                        "destination_station": "JP",
                        "destination_city": "Jaipur",
                        "phone_e164": "+919999999999",
                    }),
                },
                None,
            )
            self.assertEqual(create_resp["statusCode"], 201)
            created = json.loads(create_resp["body"])["trip"]
            # Real 12015 Ajmer Shatabdi leaves NDLS at 06:10 IST!
            self.assertIn("06:10:00", created["leg2"]["scheduled_dep_iso"])
            self.assertNotIn("phone_e164", created)

            tid = created["trip_id"]
            patch_resp = api.handler(
                {
                    "requestContext": {"http": {"method": "PATCH"}},
                    "rawPath": f"/trips/{tid}/context",
                    "headers": {"x-fog-session": "sess-ui"},
                    "body": json.dumps({
                        "leg1_platform": 2,
                        "leg2_platform": 15,
                        "crowd_level": "heavy",
                        "checkin_delay_min": 90,
                    }),
                },
                None,
            )
            self.assertEqual(patch_resp["statusCode"], 200)
            patched = json.loads(patch_resp["body"])["trip"]
            self.assertIn("PF 2 -> PF 15", patched["evaluation"]["transfer_regime"])
            self.assertEqual(patched["train"]["reported_delay_min"], 90)

            dec_resp = api.handler(
                {
                    "requestContext": {"http": {"method": "GET"}},
                    "rawPath": f"/trips/{tid}/decisions",
                    "headers": {"x-fog-session": "sess-ui"},
                },
                None,
            )
            self.assertEqual(dec_resp["statusCode"], 200)
            self.assertGreaterEqual(len(json.loads(dec_resp["body"])["decisions"]), 2)

            # Arbitrary unlisted train number must still create cleanly with real station coordinates
            custom_resp = api.handler(
                {
                    "requestContext": {"http": {"method": "POST"}},
                    "rawPath": "/trips",
                    "headers": {"X-Fog-Session": "sess-ui"},
                    "body": json.dumps({
                        "train_no": "09999",
                        "boarding_station": "DEC",
                        "interchange_station": "JP",
                        "leg2_type": "train",
                        "leg2_service_id": "12215",
                        "destination_station": "ADI",
                        "destination_city": "Ahmedabad",
                    }),
                },
                None,
            )
            self.assertEqual(custom_resp["statusCode"], 201)
            custom_trip = json.loads(custom_resp["body"])["trip"]
            self.assertEqual(custom_trip["train"]["train_no"], "09999")
            self.assertGreater(custom_trip["train"]["remaining_distance_km"], 20)

    def test_poller_parallel_and_live_payload_normalizer(self) -> None:
        from fog_core.live_sync import normalize_external_rail_payload
        import handlers.poller as poller

        norm = normalize_external_rail_payload(
            {
                "data": {
                    "delay": "48 mins",
                    "current_station": {"station_code": "tdl", "platform_number": "3"},
                    "upcoming_stations": [{"station_code": "aljn"}],
                }
            }
        )
        self.assertIsNotNone(norm)
        self.assertEqual(norm["delay_min"], 48)
        self.assertEqual(norm["current_station_code"], "TDL")
        self.assertEqual(norm["next_station_code"], "ALJN")
        self.assertEqual(norm["assigned_platform"], 3)

        fake = _make_fake_store()
        now = datetime.now(IST)
        sc = build_preset_scenarios(now)["silent_fog_trap"]
        fake.put_train(sc["train"])
        with patch.object(poller, "store", fake):
            res = poller.handler({"source": "aws.events"}, None)
        self.assertEqual(res["polled"], 1)
        self.assertEqual(res["updated"], 1)

    def test_https_spa_proxy_serves_index_and_assets(self) -> None:
        import handlers.api as api

        s3_mock = MagicMock()
        body_mock = MagicMock()
        body_mock.read.return_value = b"<html><body>Fog Mode</body></html>"
        s3_mock.get_object.return_value = {"Body": body_mock}
        with patch.object(api, "s3_client", s3_mock), patch.object(api, "WEB_BUCKET", "fog-web-bucket"):
            resp = api.handler({"requestContext": {"http": {"method": "GET"}}, "rawPath": "/"}, None)
        self.assertEqual(resp["statusCode"], 200)
        self.assertIn("text/html", resp["headers"]["Content-Type"])
        self.assertIn("Fog Mode", resp["body"])

    def test_catalog_limit_nested_trip_evaluate_backups_and_share(self) -> None:
        import handlers.api as api

        fake = _make_fake_store()
        with patch.object(api, "store", fake), patch.object(api, "scheduler", None), patch.object(api, "lambda_client", None):
            # Default catalog search without query should list > 30 trains (up to requested limit)
            cat_resp = api.handler(
                {
                    "requestContext": {"http": {"method": "GET"}},
                    "rawPath": "/catalog/trains",
                    "queryStringParameters": {"q": "", "limit": "120"},
                    "headers": {"x-fog-session": "sess-fe"},
                },
                None,
            )
            self.assertEqual(cat_resp["statusCode"], 200)
            cat_body = json.loads(cat_resp["body"])
            self.assertGreaterEqual(len(cat_body["trains"]), 100)

            # Nested payload from UploadTicketScreen creates real catalog trip for 12417 -> 12015
            create_resp = api.handler(
                {
                    "requestContext": {"http": {"method": "POST"}},
                    "rawPath": "/trips",
                    "headers": {"x-fog-session": "sess-fe"},
                    "body": json.dumps({
                        "train": {"train_no": "12417", "boarding_station": "PRYJ", "interchange_station": "NDLS"},
                        "leg2": {"service_id": "12015", "destination_city": "Ajmer", "fare_inr": 1160},
                    }),
                },
                None,
            )
            self.assertEqual(create_resp["statusCode"], 201)
            trip = json.loads(create_resp["body"])["trip"]
            self.assertEqual(trip["train"]["train_no"], "12417")
            self.assertEqual(trip["leg2"]["leg2_type"], "train")
            tid = trip["trip_id"]

            # Live evaluate updates reported delay and returns UI metrics
            eval_resp = api.handler(
                {
                    "requestContext": {"http": {"method": "POST"}},
                    "rawPath": f"/trips/{tid}/evaluate",
                    "headers": {"x-fog-session": "sess-fe"},
                    "body": json.dumps({"delay_minutes": 140}),
                },
                None,
            )
            self.assertEqual(eval_resp["statusCode"], 200)
            ev_body = json.loads(eval_resp["body"])["evaluation"]
            self.assertEqual(ev_body["delay_minutes"], 140)
            self.assertIn("risk_level", ev_body)

            # Backups endpoint returns formatted corridor backups
            bk_resp = api.handler(
                {
                    "requestContext": {"http": {"method": "GET"}},
                    "rawPath": f"/trips/{tid}/backups",
                    "headers": {"x-fog-session": "sess-fe"},
                },
                None,
            )
            self.assertEqual(bk_resp["statusCode"], 200)
            self.assertGreaterEqual(len(json.loads(bk_resp["body"])["backups"]), 1)

            # Share token works end-to-end
            sh_resp = api.handler(
                {
                    "requestContext": {"http": {"method": "POST"}},
                    "rawPath": f"/trips/{tid}/share",
                    "headers": {"x-fog-session": "sess-fe", "host": "example.test"},
                },
                None,
            )
            self.assertEqual(sh_resp["statusCode"], 200)
            token = json.loads(sh_resp["body"])["token"]
            get_sh = api.handler(
                {
                    "requestContext": {"http": {"method": "GET"}},
                    "rawPath": f"/share/{token}",
                    "headers": {},
                },
                None,
            )
            self.assertEqual(get_sh["statusCode"], 200)
            self.assertEqual(json.loads(get_sh["body"])["trip_id"], tid)

    def test_mobile_otp_send_and_verify(self) -> None:
        import handlers.api as api

        fake = _make_fake_store()
        with patch.object(api, "store", fake):
            send_resp = api.handler(
                {
                    "requestContext": {"http": {"method": "POST"}},
                    "rawPath": "/auth/send-otp",
                    "body": json.dumps({"phone": "+91 9876543210"}),
                },
                None,
            )
            self.assertEqual(send_resp["statusCode"], 200)
            sent_body = json.loads(send_resp["body"])
            self.assertTrue(sent_body["sent"])
            otp_code = sent_body["otp"]
            self.assertEqual(len(otp_code), 6)

            bad_resp = api.handler(
                {
                    "requestContext": {"http": {"method": "POST"}},
                    "rawPath": "/auth/verify-otp",
                    "body": json.dumps({"phone": "9876543210", "otp": "000000"}),
                },
                None,
            )
            self.assertEqual(bad_resp["statusCode"], 400)

            ok_resp = api.handler(
                {
                    "requestContext": {"http": {"method": "POST"}},
                    "rawPath": "/auth/verify-otp",
                    "body": json.dumps({"phone": "9876543210", "otp": otp_code}),
                },
                None,
            )
            self.assertEqual(ok_resp["statusCode"], 200)
            ok_body = json.loads(ok_resp["body"])
            self.assertTrue(ok_body["verified"])
            self.assertTrue(ok_body["session_id"].startswith("u_"))

    def test_cognito_email_otp_send_and_verify(self) -> None:
        import handlers.api as api

        fake = _make_fake_store()
        cog_mock = MagicMock()
        cog_mock.admin_get_user.side_effect = ClientError(
            {"Error": {"Code": "UserNotFoundException", "Message": "not found"}}, "AdminGetUser"
        )
        cog_mock.initiate_auth.return_value = {"ChallengeName": "EMAIL_OTP", "Session": "cog-sess-123"}
        cog_mock.respond_to_auth_challenge.return_value = {
            "AuthenticationResult": {"AccessToken": "tok-abc"}
        }

        with (
            patch.object(api, "store", fake),
            patch.object(api, "cognito", cog_mock),
            patch.object(api, "COGNITO_USER_POOL_ID", "ap-south-1_testpool"),
            patch.object(api, "COGNITO_CLIENT_ID", "testclient123"),
        ):
            s_resp = api.handler(
                {
                    "requestContext": {"http": {"method": "POST"}},
                    "rawPath": "/auth/send-otp",
                    "body": json.dumps({"email": "Traveller@Example.com"}),
                },
                None,
            )
            self.assertEqual(s_resp["statusCode"], 200)
            s_body = json.loads(s_resp["body"])
            self.assertEqual(s_body["delivery"], "cognito-email")
            self.assertNotIn("otp", s_body)

            v_resp = api.handler(
                {
                    "requestContext": {"http": {"method": "POST"}},
                    "rawPath": "/auth/verify-otp",
                    "body": json.dumps({"email": "traveller@example.com", "otp": "84920145"}),
                },
                None,
            )
            self.assertEqual(v_resp["statusCode"], 200)
            v_body = json.loads(v_resp["body"])
            self.assertTrue(v_body["verified"])
            self.assertEqual(v_body["email"], "traveller@example.com")
            self.assertTrue(v_body["session_id"].startswith("u_"))


if __name__ == "__main__":
    unittest.main()
