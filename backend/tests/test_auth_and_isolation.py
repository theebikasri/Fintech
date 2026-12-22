import io
import json
import tempfile
import unittest
from unittest.mock import patch

import app as backend_app
from auth_store import AuthStore
from bill_image_store import BillImageStore
import tools as bill_tools


SAMPLE_PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0"
    b"\x00\x00\x03\x01\x01\x00\x18\xdd\x8d\xb0\x00\x00\x00\x00IEND\xaeB`\x82"
)


class AuthAndMultiUserIsolationTests(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.isolated_auth = AuthStore(data_dir=self.tmp_dir.name)
        self.isolated_store = BillImageStore(data_dir=self.tmp_dir.name)
        self.auth_patch = patch.object(backend_app, "auth_store", self.isolated_auth)
        self.store_patch = patch.object(backend_app, "bill_image_store", self.isolated_store)
        self.user_bills_patch = patch.object(bill_tools, "USER_BILLS_DIR", f"{self.tmp_dir.name}/user_bills")
        self.auth_patch.start()
        self.store_patch.start()
        self.user_bills_patch.start()
        self.client = backend_app.app.test_client()

    def tearDown(self):
        self.user_bills_patch.stop()
        self.store_patch.stop()
        self.auth_patch.stop()
        self.tmp_dir.cleanup()

    def test_protected_routes_require_login(self):
        self.assertEqual(self.client.get("/api/bill-images").status_code, 401)
        self.assertEqual(self.client.get("/api/user/history").status_code, 401)
        self.assertEqual(self.client.post("/api/analyze", json={"text": "Netflix ₹649"}).status_code, 401)
        self.assertEqual(self.client.get("/api/auth/me").get_json()["authenticated"], False)

    def test_strong_password_validation_enforced_in_backend(self):
        weak_passwords = [
            "Ab1!xyz",         # < 8 chars
            "lowercase1!",     # missing uppercase
            "UPPERCASE1!",     # missing lowercase
            "NoDigitsHere!",   # missing digit
            "NoSpecial123",    # missing special character
        ]
        for idx, pw in enumerate(weak_passwords):
            res = self.client.post(
                "/api/auth/register",
                json={
                    "name": "Weak User",
                    "email": f"weak{idx}@example.com",
                    "password": pw,
                    "confirm_password": pw,
                },
            )
            self.assertEqual(res.status_code, 400, f"Expected 400 for weak password: {pw}")
            self.assertFalse(res.get_json()["success"])

    def test_register_validation_and_login_flow(self):
        # Password mismatch
        bad = self.client.post(
            "/api/auth/register",
            json={"name": "Alice", "email": "alice@example.com", "password": "Secret123!", "confirm_password": "Other123!"},
        )
        self.assertEqual(bad.status_code, 400)

        # Valid registration
        ok = self.client.post(
            "/api/auth/register",
            json={"name": "Alice", "email": "alice@example.com", "password": "Secret123!", "confirm_password": "Secret123!"},
        )
        self.assertEqual(ok.status_code, 201)
        user = ok.get_json()["user"]
        self.assertTrue(user["user_id"].startswith("usr_"))
        self.assertNotIn("password_hash", user)

        # Duplicate email rejected
        dup = self.client.post(
            "/api/auth/register",
            json={"name": "Alice 2", "email": "ALICE@example.com", "password": "Secret123!", "confirm_password": "Secret123!"},
        )
        self.assertEqual(dup.status_code, 409)

        # Logout clears session
        self.assertEqual(self.client.post("/api/auth/logout").status_code, 200)
        self.assertEqual(self.client.get("/api/auth/me").get_json()["authenticated"], False)

        # Invalid password rejected
        wrong = self.client.post("/api/auth/login", json={"email": "alice@example.com", "password": "WrongPassword1!"})
        self.assertEqual(wrong.status_code, 401)
        self.assertIn("Invalid email or password", wrong.get_json()["error"])

        # Valid login succeeds
        login = self.client.post("/api/auth/login", json={"email": "alice@example.com", "password": "Secret123!"})
        self.assertEqual(login.status_code, 200)
        self.assertEqual(login.get_json()["user"]["user_id"], user["user_id"])

    def test_complete_multi_user_data_isolation(self):
        # 1. User A registers, uploads & stores a bill, and saves bill memory + analysis history
        reg_a = self.client.post(
            "/api/auth/register",
            json={"name": "Alice", "email": "alice@example.com", "password": "Password1!", "confirm_password": "Password1!"},
        )
        user_a_id = reg_a.get_json()["user"]["user_id"]

        up_a = self.client.post(
            "/api/bill-images/upload",
            data={"files": [(io.BytesIO(SAMPLE_PNG), "alice_elec.png")]},
            content_type="multipart/form-data",
        )
        self.assertEqual(up_a.status_code, 200)
        upload_a_id = up_a.get_json()["uploads"][0]["upload_id"]

        with patch.object(backend_app.agent.supervisor.rag_engine, "add_record", return_value=True):
            st_a = self.client.post(
                "/api/bill-images/store",
                json={"upload_id": upload_a_id, "bill_data": {"category": "Electricity", "provider": "BESCOM", "amount": 1850, "billing_month": "September 2026"}},
            )
        self.assertEqual(st_a.status_code, 201)
        bill_a_id = st_a.get_json()["bill"]["bill_id"]

        # Save user A previous bill and analysis history
        bill_tools.save_bill("electricity", 1850, month="2026-09", user_id=user_a_id)
        self.isolated_auth.save_user_analysis(user_a_id, {"snapshot": {"monthly_recurring_formatted": "₹649"}, "subscriptions": [{"name": "Netflix", "amount": 649}], "bill_changes": [], "observations": [], "suggestions": []})

        # 2. User A logs out; User B registers and logs in
        self.client.post("/api/auth/logout")
        reg_b = self.client.post(
            "/api/auth/register",
            json={"name": "Bob", "email": "bob@example.com", "password": "Password2@", "confirm_password": "Password2@"},
        )
        self.assertEqual(reg_b.status_code, 201)
        user_b_id = reg_b.get_json()["user"]["user_id"]
        self.assertNotEqual(user_a_id, user_b_id)

        # User B must NOT see User A's stored bills, image file, history, or previous bill records
        self.assertEqual(self.client.get("/api/bill-images").get_json()["count"], 0)
        self.assertEqual(self.client.get(f"/api/bill-images/{bill_a_id}").status_code, 404)
        self.assertEqual(self.client.get(f"/api/bill-images/{bill_a_id}/file").status_code, 404)
        self.assertEqual(self.client.delete(f"/api/bill-images/{bill_a_id}").status_code, 404)
        self.assertEqual(self.client.get("/api/user/history").get_json()["history"], [])
        self.assertFalse(bill_tools.get_previous_bill("electricity", user_id=user_b_id)["found"])

        # User B cannot analyze User A's stored bill ID
        resp_b_analyze = self.client.post(
            "/api/bill-images/analyze/stream",
            json={"selected_stored_ids": [bill_a_id], "selected_uploaded_bills": []},
        )
        body_text = resp_b_analyze.get_data(as_text=True)
        final_msg = [json.loads(line[5:].strip()) for line in body_text.splitlines() if line.startswith("data:")][-1]
        self.assertFalse(final_msg["result"]["success"])

        # 3. User B logs out; User A logs back in and still sees all their data!
        self.client.post("/api/auth/logout")
        self.assertEqual(self.client.post("/api/auth/login", json={"email": "alice@example.com", "password": "Password1!"}).status_code, 200)
        bills_a_again = self.client.get("/api/bill-images").get_json()
        self.assertEqual(bills_a_again["count"], 1)
        self.assertEqual(bills_a_again["bills"][0]["bill_id"], bill_a_id)
        self.assertEqual(len(self.client.get("/api/user/history").get_json()["history"]), 1)
        self.assertEqual(bill_tools.get_previous_bill("electricity", user_id=user_a_id)["amount"], 1850.0)


if __name__ == "__main__":
    unittest.main()
