"""End-to-end tests for HydRide: Company-Email OTP Only, Current->Drop Locations, & Near-Pickup Penalties."""

import os
import tempfile
import unittest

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

    def tearDown(self):
        self.tmpdir.cleanup()

    def call(self, method, path, query=None, body=None, token=""):
        return handle_api(method, path, query or {}, body or {}, token, db_path=self.db_path)

    def register_company_user(self, name, email, phone, gender="Male", password="password123"):
        status, otp_res, _ = self.call(
            "POST",
            "/api/auth/register/request-otp",
            body={"full_name": name, "email": email, "phone": phone, "gender": gender, "password": password},
        )
        self.assertEqual(status, 200)
        code = otp_res["dev_otp_preview"]
        status, ver_res, hdrs = self.call(
            "POST",
            "/api/auth/register/verify",
            body={"email": email, "code": code},
        )
        self.assertEqual(status, 201)
        return ver_res["user"], extract_token(hdrs)

    def test_clean_db_no_hardcoded_hubs_and_gmail_blocked(self):
        status, boot, _ = self.call("GET", "/api/bootstrap")
        self.assertEqual(status, 200)
        self.assertNotIn("hubs", boot)
        self.assertEqual(boot["stats"]["active_rides"], 0)

        # Strictly block gmail.com & yahoo.com at signup
        for bad_email in ("chaitanya@gmail.com", "user@yahoo.com", "test@outlook.com"):
            with self.assertRaises(APIError) as ctx:
                self.call(
                    "POST",
                    "/api/auth/register/request-otp",
                    body={
                        "full_name": "Test User",
                        "email": bad_email,
                        "phone": "+91 98480 12345",
                        "gender": "Male",
                        "password": "password123",
                    },
                )
            self.assertEqual(ctx.exception.status, 400)
            self.assertEqual(ctx.exception.code, "PERSONAL_EMAIL_BLOCKED")

        # Strictly block gmail.com at login too
        with self.assertRaises(APIError) as ctx:
            self.call("POST", "/api/auth/login", body={"email": "someone@gmail.com", "password": "password123"})
        self.assertEqual(ctx.exception.code, "PERSONAL_EMAIL_BLOCKED")

    def test_live_place_search_and_current_to_drop_ride_with_vehicle_gate(self):
        # Live dropping location autocomplete works
        status, places, _ = self.call("GET", "/api/places/search", query={"q": "Mindspace"})
        self.assertEqual(status, 200)
        self.assertGreaterEqual(len(places["places"]), 1)

        driver, d_tok = self.register_company_user("Rahul Reddy", "rahul@microsoft.com", "+91 98480 11111")
        self.assertTrue(driver["corp_verified"])
        self.assertEqual(driver["corp_company"], "Microsoft India")

        # Must register vehicle before offering a ride
        with self.assertRaises(APIError) as ctx:
            self.call(
                "POST",
                "/api/rides",
                body={
                    "start_location_text": "Current Location near Miyapur",
                    "dest_location_text": "Mindspace IT Park, Madhapur",
                    "ride_date": "2026-12-26",
                    "departure_time": "08:45",
                    "price_per_seat": 40,
                },
                token=d_tok,
            )
        self.assertEqual(ctx.exception.code, "VEHICLE_REGISTRATION_REQUIRED")

        # Register vehicle
        status, _, _ = self.call(
            "POST",
            "/api/verify/vehicle",
            body={
                "vehicle_type": "car",
                "vehicle_model": "Hyundai Creta",
                "vehicle_number": "TG 07 J 4821",
                "vehicle_color": "White",
                "dl_last4": "4821",
            },
            token=d_tok,
        )
        self.assertEqual(status, 200)

        # Now publish Current Location -> Dropping Location ride (₹0 Free allowed too!)
        status, created, _ = self.call(
            "POST",
            "/api/rides",
            body={
                "start_location_text": "Current Location near Miyapur Metro",
                "start_lat": 17.4969,
                "start_lng": 78.3548,
                "dest_location_text": "Mindspace IT Park, Madhapur",
                "dest_lat": 17.4435,
                "dest_lng": 78.3772,
                "ride_date": "2026-12-26",
                "departure_time": "08:45",
                "total_seats": 3,
                "price_per_seat": 0,
                "penalty_inr": 30,
                "instant_book": True,
            },
            token=d_tok,
        )
        self.assertEqual(status, 201)
        self.assertEqual(created["ride"]["price_per_seat"], 0)
        self.assertEqual(created["ride"]["dest_location_text"], "Mindspace IT Park, Madhapur")

        # Search by dropping location
        status, found, _ = self.call("GET", "/api/rides", query={"drop": "Mindspace"})
        self.assertEqual(status, 200)
        self.assertEqual(found["total"], 1)

    def test_driver_near_pickup_penalty_and_booking_lock_until_paid(self):
        _, d_tok = self.register_company_user("Rahul Reddy", "rahul@tcs.com", "+91 98480 11111")
        _, r_tok = self.register_company_user("Priya Nair", "priya@deloitte.com", "+91 98480 22222", gender="Female")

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

        # Rider books seat
        status, bk, _ = self.call(
            "POST",
            f"/api/rides/{ride_id}/book",
            body={"seats": 1, "agrees_pickup_on_time": True},
            token=r_tok,
        )
        self.assertEqual(status, 201)
        booking_id = bk["booking_id"]

        # Driver marks "Near / At Pickup Location"
        status, arr, _ = self.call("POST", f"/api/rides/{ride_id}/arrived", token=d_tok)
        self.assertEqual(status, 200)
        self.assertTrue(arr["driver_arrived"])

        # Rider cancels AFTER driver reached near pickup -> ₹35 penalty applied!
        status, cancel_res, _ = self.call(
            "POST",
            f"/api/bookings/{booking_id}/action",
            body={"action": "cancel"},
            token=r_tok,
        )
        self.assertEqual(status, 200)
        self.assertTrue(cancel_res["penalty_applied"])
        self.assertEqual(cancel_res["penalty_inr"], 35)
        self.assertEqual(cancel_res["user"]["unpaid_penalty_inr"], 35)

        # Rider is blocked from booking another ride until penalty is paid!
        with self.assertRaises(APIError) as ctx:
            self.call(
                "POST",
                f"/api/rides/{ride_id}/book",
                body={"seats": 1, "agrees_pickup_on_time": True},
                token=r_tok,
            )
        self.assertEqual(ctx.exception.status, 403)
        self.assertEqual(ctx.exception.code, "UNPAID_PENALTY")

        # Rider pays penalty -> booking unlocked!
        _, pens, _ = self.call("GET", "/api/penalties", token=r_tok)
        self.assertEqual(pens["unpaid_total_inr"], 35)
        pen_id = pens["penalties"][0]["id"]

        status, pay_res, _ = self.call("POST", f"/api/penalties/{pen_id}/pay", token=r_tok)
        self.assertEqual(status, 200)
        self.assertEqual(pay_res["user"]["unpaid_penalty_inr"], 0)

        # Now booking succeeds again!
        status, bk2, _ = self.call(
            "POST",
            f"/api/rides/{ride_id}/book",
            body={"seats": 1, "agrees_pickup_on_time": True},
            token=r_tok,
        )
        self.assertEqual(status, 201)


if __name__ == "__main__":
    unittest.main(verbosity=2)
