"""End-to-end tests for HydRide: Mandatory Email OTP, Gmail Admin Approval, Locations, & Penalties."""

import os
import re
import tempfile
import unittest
from unittest.mock import patch

import api
from api import APIError, handle_api
from db import init_db


def extract_token(headers: dict) -> str:
    cookie = headers.get("Set-Cookie", "")
    for part in cookie.split(";"):
        part = part.strip()
        if part.startswith("hydride_session="):
            return part.split("=", 1)[1]
    return ""


class HydRideStrictPolicyTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmpdir.name, "test_hydride.db")
        init_db(self.db_path)
        self.sent_emails = []

    def tearDown(self):
        self.tmpdir.cleanup()

    def _mock_send_email(self, to_email, subject, body_text):
        self.sent_emails.append({"to": to_email, "subject": subject, "body": body_text})

    def call(self, method, path, query=None, body=None, token=""):
        return handle_api(method, path, query or {}, body or {}, token, db_path=self.db_path)

    def register_verified_user(self, name, email, phone, gender="Male", password="password123"):
        with patch.object(api, "_send_email_mandatory", side_effect=self._mock_send_email):
            status, otp_res, _ = self.call(
                "POST",
                "/api/auth/register/request-otp",
                body={"full_name": name, "email": email, "phone": phone, "gender": gender, "password": password},
            )
        self.assertEqual(status, 200)
        # OTP must NEVER be exposed in the API response
        self.assertNotIn("dev_otp_preview", otp_res)
        self.assertTrue(self.sent_emails)
        last_email = self.sent_emails[-1]
        self.assertEqual(last_email["to"], email.lower())
        m = re.search(r"(\d{6})", last_email["subject"] + " " + last_email["body"])
        self.assertIsNotNone(m)
        code = m.group(1)

        status, ver_res, hdrs = self.call(
            "POST",
            "/api/auth/register/verify",
            body={"email": email, "code": code},
        )
        self.assertEqual(status, 201)
        return ver_res["user"], extract_token(hdrs)

    def test_mandatory_smtp_email_otp_never_leaks_in_app(self):
        # Without SMTP env vars configured, requesting OTP must fail with SMTP_NOT_CONFIGURED (never auto-show OTP)
        with patch.dict(os.environ, {"SMTP_HOST": "", "SMTP_USER": "", "SMTP_PASS": ""}, clear=False):
            with self.assertRaises(APIError) as ctx:
                self.call(
                    "POST",
                    "/api/auth/register/request-otp",
                    body={
                        "full_name": "Rahul",
                        "email": "rahul@tcs.com",
                        "phone": "+91 98480 11111",
                        "gender": "Male",
                        "password": "password123",
                    },
                )
            self.assertEqual(ctx.exception.status, 503)
            self.assertEqual(ctx.exception.code, "SMTP_NOT_CONFIGURED")

    def test_gmail_employee_confirmation_and_admin_approval_flow(self):
        # 1. Unapproved Gmail is blocked from registering or logging in
        with self.assertRaises(APIError) as ctx:
            self.call(
                "POST",
                "/api/auth/register/request-otp",
                body={
                    "full_name": "Sai Kiran",
                    "email": "saikiran@gmail.com",
                    "phone": "+91 98480 33333",
                    "gender": "Male",
                    "password": "password123",
                },
            )
        self.assertEqual(ctx.exception.status, 403)
        self.assertEqual(ctx.exception.code, "GMAIL_APPROVAL_REQUIRED")

        # 2. Gmail user submits employee confirmation (Company Name, Designation, Employee ID)
        status, req_res, _ = self.call(
            "POST",
            "/api/auth/gmail-request",
            body={
                "email": "saikiran@gmail.com",
                "full_name": "Sai Kiran",
                "phone": "+91 98480 33333",
                "company_name": "Hyderabad Tech Solutions",
                "designation": "Software Engineer",
                "employee_id": "HTS-409",
            },
        )
        self.assertEqual(status, 201)
        self.assertEqual(req_res["status"], "pending")

        # 3. Regular company user is NOT admin; Admin (mythology025@gmail.com) can register directly with Gmail OTP
        regular_user, _ = self.register_verified_user(
            "Varaprasad", "dvaraprasad@eyelinestudios.com", "+91 98480 99998"
        )
        self.assertFalse(regular_user["is_admin"])

        admin_user, adm_tok = self.register_verified_user(
            "Founder Admin", "mythology025@gmail.com", "+91 98480 99999"
        )
        self.assertTrue(admin_user["is_admin"])

        status, list_res, _ = self.call("GET", "/api/admin/gmail-requests", token=adm_tok)
        self.assertEqual(status, 200)
        self.assertEqual(len(list_res["requests"]), 1)
        req_id = list_res["requests"][0]["id"]

        status, dec_res, _ = self.call(
            "POST",
            f"/api/admin/gmail-requests/{req_id}/decision",
            body={"decision": "approved"},
            token=adm_tok,
        )
        self.assertEqual(status, 200)
        self.assertEqual(dec_res["status"], "approved")

        # 4. Now the approved Gmail user CAN register (via OTP emailed to Gmail) and log in with Gmail!
        gmail_user, g_tok = self.register_verified_user("Sai Kiran", "saikiran@gmail.com", "+91 98480 33333")
        self.assertEqual(gmail_user["corp_company"], "Hyderabad Tech Solutions")
        self.assertEqual(gmail_user["designation"], "Software Engineer")
        self.assertEqual(gmail_user["employee_id"], "HTS-409")
        self.assertTrue(g_tok)

        # Login with approved Gmail succeeds
        status, login_res, _ = self.call(
            "POST",
            "/api/auth/login",
            body={"email": "saikiran@gmail.com", "password": "password123"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(login_res["user"]["email"], "saikiran@gmail.com")

    def test_driver_near_pickup_penalty_and_booking_lock_until_paid(self):
        _, d_tok = self.register_verified_user("Rahul Reddy", "rahul@tcs.com", "+91 98480 11111")
        _, r_tok = self.register_verified_user("Priya Nair", "priya@deloitte.com", "+91 98480 22222", gender="Female")

        self.call(
            "POST",
            "/api/verify/vehicle",
            body={
                "vehicle_type": "car",
                "vehicle_model": "Maruti Baleno",
                "vehicle_number": "TG 08 K 3314",
                "vehicle_color": "Blue",
                "dl_last4": "9802",
            },
            token=d_tok,
        )

        _, created, _ = self.call(
            "POST",
            "/api/rides",
            body={
                "start_location_text": "Miyapur Main Road Pillar 602",
                "start_lat": 17.4969,
                "start_lng": 78.3548,
                "dest_location_text": "Gachibowli DLF Cyber City",
                "dest_lat": 17.4401,
                "dest_lng": 78.3489,
                "ride_date": "2026-12-26",
                "departure_time": "08:30",
                "total_seats": 2,
                "price_per_seat": 40,
                "penalty_inr": 35,
                "instant_book": True,
            },
            token=d_tok,
        )
        ride_id = created["ride"]["id"]

        status, bk, _ = self.call(
            "POST",
            f"/api/rides/{ride_id}/book",
            body={"seats": 1, "agrees_pickup_on_time": True},
            token=r_tok,
        )
        self.assertEqual(status, 201)
        booking_id = bk["booking_id"]

        status, arr, _ = self.call("POST", f"/api/rides/{ride_id}/arrived", token=d_tok)
        self.assertEqual(status, 200)
        self.assertTrue(arr["driver_arrived"])

        status, cancel_res, _ = self.call(
            "POST", f"/api/bookings/{booking_id}/action", body={"action": "cancel"}, token=r_tok
        )
        self.assertEqual(status, 200)
        self.assertTrue(cancel_res["penalty_applied"])
        self.assertEqual(cancel_res["penalty_inr"], 35)

        with self.assertRaises(APIError) as ctx:
            self.call("POST", f"/api/rides/{ride_id}/book", body={"seats": 1}, token=r_tok)
        self.assertEqual(ctx.exception.code, "UNPAID_PENALTY")

        _, pens, _ = self.call("GET", "/api/penalties", token=r_tok)
        status, pay_res, _ = self.call("POST", f"/api/penalties/{pens['penalties'][0]['id']}/pay", token=r_tok)
        self.assertEqual(status, 200)
        self.assertEqual(pay_res["user"]["unpaid_penalty_inr"], 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
