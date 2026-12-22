import io
import json
import os
import tempfile
import unittest
from unittest.mock import patch

import app as backend_app
from auth_store import AuthStore
from bill_image_store import BillImageStore, MAX_FILE_SIZE_BYTES
from supervisor_agent import SupervisorAgent


SAMPLE_PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0"
    b"\x00\x00\x03\x01\x01\x00\x18\xdd\x8d\xb0\x00\x00\x00\x00IEND\xaeB`\x82"
)
SAMPLE_JPG = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00\xff\xd9"
SAMPLE_WEBP = b"RIFF\x14\x00\x00\x00WEBPVP8 \x08\x00\x00\x00\x00\x00\x00\x00"
SAMPLE_PDF = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n"


class BillImageStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.store = BillImageStore(data_dir=self.tmp_dir.name)

    def tearDown(self):
        self.tmp_dir.cleanup()

    def test_validation_accepts_supported_and_rejects_invalid_files(self):
        self.assertTrue(self.store.validate_file_bytes("bill.png", SAMPLE_PNG)["valid"])
        self.assertTrue(self.store.validate_file_bytes("bill.jpg", SAMPLE_JPG)["valid"])
        self.assertTrue(self.store.validate_file_bytes("bill.webp", SAMPLE_WEBP)["valid"])
        self.assertTrue(self.store.validate_file_bytes("bill.pdf", SAMPLE_PDF)["valid"])

        self.assertFalse(self.store.validate_file_bytes("malware.exe", b"MZ123456")["valid"])
        self.assertFalse(self.store.validate_file_bytes("empty.png", b"")["valid"])
        self.assertFalse(self.store.validate_file_bytes("corrupt.png", b"not a real png file")["valid"])
        self.assertFalse(
            self.store.validate_file_bytes("huge.png", SAMPLE_PNG + b"\x00" * MAX_FILE_SIZE_BYTES)["valid"]
        )

    def test_upload_and_permanent_storage_are_separate_and_persist_across_restarts(self):
        staged = self.store.stage_upload("sept_electricity.png", SAMPLE_PNG)
        self.assertTrue(staged["success"])
        upload_id = staged["upload"]["upload_id"]

        # Uploaded file must NOT be in permanent library yet
        self.assertEqual(self.store.list_stored_bills(), [])

        # Permanently store verified bill
        stored = self.store.store_verified_bill(
            upload_id,
            {
                "category": "Electricity",
                "provider": "BESCOM",
                "amount": 1850,
                "billing_month": "September 2026",
                "bill_date": "2026-09-05",
                "due_date": "2026-09-20",
                "verified": True,
            },
        )
        self.assertTrue(stored["success"])
        bill_id = stored["bill"]["bill_id"]
        self.assertEqual(stored["bill"]["amount_formatted"], "₹1,850")

        # Simulate application restart with fresh store instance
        restarted_store = BillImageStore(data_dir=self.tmp_dir.name)
        bills = restarted_store.list_stored_bills()
        self.assertEqual(len(bills), 1)
        self.assertEqual(bills[0]["bill_id"], bill_id)
        self.assertEqual(bills[0]["provider"], "BESCOM")

        # Duplicate check on re-upload of identical content
        staged2 = restarted_store.stage_upload("sept_copy.png", SAMPLE_PNG)
        self.assertIsNotNone(staged2["upload"]["duplicate_of"])
        dup_res = restarted_store.store_verified_bill(
            staged2["upload"]["upload_id"],
            {"category": "Electricity", "provider": "BESCOM", "amount": 1850, "billing_month": "September 2026"},
        )
        self.assertFalse(dup_res["success"])
        self.assertTrue(dup_res["duplicate"])

        # Synchronized deletion removes both file and metadata
        stored_file = restarted_store.get_stored_bill(bill_id)["file_path"]
        self.assertTrue(os.path.exists(stored_file))
        del_res = restarted_store.delete_stored_bill(bill_id)
        self.assertTrue(del_res["success"])
        self.assertFalse(os.path.exists(stored_file))
        self.assertEqual(restarted_store.list_stored_bills(), [])

    def test_path_traversal_ids_are_rejected(self):
        self.assertFalse(self.store.validate_id("../bills.json"))
        self.assertIsNone(self.store.get_stored_bill("../bills.json"))
        self.assertIsNone(self.store.get_staged_upload("../../etc/passwd"))
        self.assertFalse(self.store.delete_stored_bill("../bills.json")["success"])


class SelectiveBillAnalysisAndApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.isolated_store = BillImageStore(data_dir=self.tmp_dir.name)
        self.isolated_auth = AuthStore(data_dir=self.tmp_dir.name)
        self.store_patch = patch.object(backend_app, "bill_image_store", self.isolated_store)
        self.auth_patch = patch.object(backend_app, "auth_store", self.isolated_auth)
        self.store_patch.start()
        self.auth_patch.start()
        self.client = backend_app.app.test_client()
        # Register & log in a test user so protected endpoints have an active session
        reg = self.client.post(
            "/api/auth/register",
            json={
                "name": "Test User",
                "email": "testuser@example.com",
                "password": "Password1!",
                "confirm_password": "Password1!",
            },
        )
        self.assertEqual(reg.status_code, 201)
        self.user_id = reg.get_json()["user"]["user_id"]

    def tearDown(self):
        self.auth_patch.stop()
        self.store_patch.stop()
        self.tmp_dir.cleanup()

    def test_selective_analysis_uses_only_selected_bills_and_python_math(self):
        # Store 3 bills in library for this user: Sept Electricity ₹1,850, Oct Electricity ₹2,430, Sept Water ₹450
        s1 = self.isolated_store.stage_upload("elec_sep.png", SAMPLE_PNG, user_id=self.user_id)["upload"]["upload_id"]
        b1 = self.isolated_store.store_verified_bill(
            s1,
            {"category": "Electricity", "provider": "BESCOM", "amount": 1850, "billing_month": "September 2026", "bill_date": "2026-09-05"},
            user_id=self.user_id,
        )["bill"]

        s2 = self.isolated_store.stage_upload("elec_oct.jpg", SAMPLE_JPG, user_id=self.user_id)["upload"]["upload_id"]
        b2 = self.isolated_store.store_verified_bill(
            s2,
            {"category": "Electricity", "provider": "BESCOM", "amount": 2430, "billing_month": "October 2026", "bill_date": "2026-10-05"},
            user_id=self.user_id,
        )["bill"]

        s3 = self.isolated_store.stage_upload("water_sep.webp", SAMPLE_WEBP, user_id=self.user_id)["upload"]["upload_id"]
        _b3 = self.isolated_store.store_verified_bill(
            s3,
            {"category": "Water", "provider": "BWSSB", "amount": 450, "billing_month": "September 2026", "bill_date": "2026-09-08"},
            user_id=self.user_id,
        )["bill"]

        # Select ONLY the 2 electricity bills (intentionally pass them in reverse order to test chronological sorting!)
        with patch("bill_agent.save_bill", return_value={"success": True}), \
             patch.object(backend_app.agent.supervisor.rag_engine, "add_record", return_value=True):
            resp = self.client.post(
                "/api/bill-images/analyze/stream",
                json={"selected_stored_ids": [b2["bill_id"], b1["bill_id"]], "selected_uploaded_bills": []},
            )

        self.assertEqual(resp.status_code, 200)
        events = []
        final_result = None
        for line in resp.get_data(as_text=True).splitlines():
            if line.startswith("data:"):
                msg = json.loads(line[5:].strip())
                if msg.get("kind") == "execution":
                    events.append(msg)
                elif msg.get("kind") == "result":
                    final_result = msg.get("result")

        self.assertIsNotNone(final_result)
        self.assertTrue(final_result["success"])
        bill_changes = final_result["analysis"]["bill_changes"]
        # Only Electricity was selected; Water MUST NOT appear!
        self.assertEqual(len(bill_changes), 1)
        change = bill_changes[0]
        self.assertEqual(change["previous_amount"], 1850.0)
        self.assertEqual(change["current_amount"], 2430.0)
        self.assertEqual(change["difference"], 580.0)
        self.assertEqual(change["difference_formatted"], "+₹580")
        self.assertEqual(change["percentage"], 31.35)
        self.assertEqual(change["percentage_formatted"], "+31.35%")

        titles = [e["title"] for e in events]
        self.assertIn("Stored bill retrieved", titles)
        self.assertIn("Selected bills prepared for analysis", titles)
        self.assertIn("Python tool: calculate_bill_change", titles)
        self.assertIn("Final response generated", titles)

    def test_upload_list_preview_and_delete_endpoints(self):
        # Multiple upload via multipart/form-data
        resp = self.client.post(
            "/api/bill-images/upload",
            data={
                "files": [
                    (io.BytesIO(SAMPLE_PNG), "bill1.png"),
                    (io.BytesIO(SAMPLE_PDF), "bill2.pdf"),
                ]
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(resp.status_code, 200)
        body = resp.get_json()
        self.assertEqual(len(body["uploads"]), 2)
        up1 = body["uploads"][0]["upload_id"]
        up2 = body["uploads"][1]["upload_id"]

        # Preview temp upload works
        prev = self.client.get(f"/api/bill-images/uploads/{up1}/file")
        self.assertEqual(prev.status_code, 200)
        self.assertEqual(prev.mimetype, "image/png")

        # Remove second staged upload
        rem = self.client.delete(f"/api/bill-images/uploads/{up2}")
        self.assertEqual(rem.status_code, 200)
        self.assertEqual(self.client.get(f"/api/bill-images/uploads/{up2}/file").status_code, 404)

        # Store first upload permanently
        with patch.object(backend_app.agent.supervisor.rag_engine, "add_record", return_value=True):
            st = self.client.post(
                "/api/bill-images/store",
                json={"upload_id": up1, "bill_data": {"category": "Broadband", "provider": "Airtel", "amount": 999, "billing_month": "October 2026"}},
            )
        self.assertEqual(st.status_code, 201)
        bill_id = st.get_json()["bill"]["bill_id"]

        # List and serve stored file
        lst = self.client.get("/api/bill-images").get_json()
        self.assertEqual(lst["count"], 1)
        self.assertEqual(self.client.get(f"/api/bill-images/{bill_id}/file").status_code, 200)

        # Delete stored bill
        d = self.client.delete(f"/api/bill-images/{bill_id}")
        self.assertEqual(d.status_code, 200)
        self.assertEqual(self.client.get("/api/bill-images").get_json()["count"], 0)
        self.assertEqual(self.client.get(f"/api/bill-images/{bill_id}/file").status_code, 404)

    def test_existing_health_endpoint_preserved(self):
        res = self.client.get("/api/health")
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data["status"], "ok")
        self.assertEqual(data["currency"], "INR (₹)")


if __name__ == "__main__":
    unittest.main()
