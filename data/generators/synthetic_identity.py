"""Generate reproducible fictional identities for synthetic data."""

import random
import re
import unicodedata

from faker import Faker


EMAIL_DOMAIN = "vitanex.example"

LOCALE_WEIGHTS = {
    "en_US": 55,
    "en_GB": 8,
    "en_IN": 10,
    "es_MX": 10,
    "fr_FR": 5,
    "en_NG": 5,
    "it_IT": 4,
    "de_DE": 3,
}


def normalize_email_component(value):
    """Convert a name into a lowercase ASCII email component."""

    normalized = unicodedata.normalize("NFKD", value)

    normalized = (
        normalized.encode("ascii", "ignore")
        .decode("ascii")
        .lower()
    )

    return re.sub(r"[^a-z0-9]", "", normalized)


class SyntheticIdentityGenerator:
    """Generate fictional names and globally unique email addresses."""

    def __init__(self, seed):
        self.rng = random.Random(seed)
        self.used_emails = set()
        self.generators = {}

        for index, locale in enumerate(LOCALE_WEIGHTS):
            generator = Faker(locale)
            generator.seed_instance(seed + index + 1)
            self.generators[locale] = generator

    def unique_email(self, first_name, last_name):
        first = normalize_email_component(first_name)
        last = normalize_email_component(last_name)

        if not first or not last:
            raise ValueError(
                "Names must contain usable email characters."
            )

        base = f"{first}.{last}"[:54].rstrip(".")
        candidate = f"{base}@{EMAIL_DOMAIN}"
        suffix = 2

        while candidate in self.used_emails:
            candidate = f"{base}{suffix}@{EMAIL_DOMAIN}"
            suffix += 1

        self.used_emails.add(candidate)

        return candidate

    def generate(self):
        locale = self.rng.choices(
            list(LOCALE_WEIGHTS),
            weights=list(LOCALE_WEIGHTS.values()),
            k=1,
        )[0]

        generator = self.generators[locale]

        while True:
            first_name = generator.first_name().strip()
            last_name = generator.last_name().strip()

            if (
                normalize_email_component(first_name)
                and normalize_email_component(last_name)
            ):
                break

        return {
            "first_name": first_name,
            "last_name": last_name,
            "email": self.unique_email(
                first_name,
                last_name,
            ),
        }
