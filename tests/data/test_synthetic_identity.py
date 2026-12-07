"""Tests for reproducible synthetic identity generation."""

import re
import unittest

from data.generators.core_data import (
    generate_core_data,
    CLINICIAN_COUNT,
    PATIENT_COUNT,
)
from data.generators.synthetic_identity import (
    SyntheticIdentityGenerator,
    normalize_email_component,
)


class SyntheticIdentityTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.data = generate_core_data()
        cls.clinicians = cls.data["clinician"]
        cls.patients = cls.data["patient"]
        cls.accounts = cls.data["user_account"]
        cls.profiles = cls.clinicians + cls.patients

    def test_expected_counts(self):
        self.assertEqual(
            len(self.clinicians), CLINICIAN_COUNT
        )
        self.assertEqual(
            len(self.patients), PATIENT_COUNT
        )
        self.assertEqual(
            len(self.accounts),
            CLINICIAN_COUNT + PATIENT_COUNT,
        )

    def test_global_email_uniqueness(self):
        emails = [
            row["email"] for row in self.profiles
        ]

        self.assertEqual(
            len(emails), len(set(emails))
        )

    def test_email_format(self):
        pattern = re.compile(
            r"[a-z0-9]+\.[a-z0-9]+@vitanex\.example"
        )

        for profile in self.profiles:
            self.assertIsNotNone(
                pattern.fullmatch(profile["email"])
            )
            self.assertLessEqual(
                len(profile["email"].split("@")[0]),
                64,
            )

    def test_realistic_names(self):
        for profile in self.profiles:
            self.assertTrue(profile["first_name"].strip())
            self.assertTrue(profile["last_name"].strip())

            self.assertNotIn(
                profile["first_name"],
                ("Patient", "Clinician"),
            )

            self.assertFalse(
                profile["last_name"].startswith("Demo ")
            )

    def test_duplicate_email_suffixes(self):
        generator = SyntheticIdentityGenerator(12345)

        for expected in (
            "emily.carter@vitanex.example",
            "emily.carter2@vitanex.example",
            "emily.carter3@vitanex.example",
        ):
            self.assertEqual(
                generator.unique_email("Emily", "Carter"),
                expected,
            )

    def test_name_normalization(self):
        examples = {
            "José": "jose",
            "García": "garcia",
            "Hans-Günther": "hansgunther",
            "O'Connor": "oconnor",
            "Mary Jane": "maryjane",
        }

        for original, expected in examples.items():
            with self.subTest(name=original):
                self.assertEqual(
                    normalize_email_component(original),
                    expected,
                )

    def test_normalized_email_collision(self):
        generator = SyntheticIdentityGenerator(12345)

        self.assertEqual(
            generator.unique_email("José", "García"),
            "jose.garcia@vitanex.example",
        )

        self.assertEqual(
            generator.unique_email("Jose", "Garcia"),
            "jose.garcia2@vitanex.example",
        )

    def test_profile_account_consistency(self):
        patients = {
            row["patient_id"]: row["email"]
            for row in self.patients
        }

        clinicians = {
            row["clinician_id"]: row["email"]
            for row in self.clinicians
        }

        account_emails = set()

        for account in self.accounts:
            if account["role"] == "PATIENT":
                expected = patients[account["patient_id"]]
                self.assertIsNone(account["clinician_id"])
            else:
                self.assertEqual(
                    account["role"], "CLINICIAN"
                )
                expected = clinicians[
                    account["clinician_id"]
                ]
                self.assertIsNone(account["patient_id"])

            self.assertEqual(account["email"], expected)
            self.assertNotIn(
                account["email"], account_emails
            )
            account_emails.add(account["email"])

        self.assertEqual(
            account_emails,
            set(patients.values()) | set(clinicians.values()),
        )

    def test_bulk_logins_disabled(self):
        for account in self.accounts:
            self.assertEqual(
                account["password_hash"],
                "!vitanex-synthetic-login-disabled",
            )

    def test_reproducible_generation(self):
        self.assertEqual(
            self.data,
            generate_core_data(),
        )

    def test_existing_identity_assignments(self):
        self.assertEqual(
            [row["clinician_id"] for row in self.clinicians],
            list(range(1, CLINICIAN_COUNT + 1)),
        )

        self.assertEqual(
            [row["patient_id"] for row in self.patients],
            list(range(1, PATIENT_COUNT + 1)),
        )

        for patient in self.patients:
            expected = (
                1 + (patient["patient_id"] - 1)
                % CLINICIAN_COUNT
            )

            self.assertEqual(
                patient["clinician_id"], expected
            )


if __name__ == "__main__":
    unittest.main()
