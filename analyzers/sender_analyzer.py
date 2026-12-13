
import re

from email import policy
from models import EmailData, CheckResult, CheckType
from domain_utils import (
    get_registered_domain,
    find_similar_domain
)


class SenderAnalyzer:

    def analyze(self, email: EmailData) -> list[CheckResult]:

        # Execute all sender security checks
        return [
            self.check_domain_similarity(email),
            self.check_reply_to_mismatch(email)
        ]


    # ==============================
    # SECURITY CHECKS
    # ==============================

    def check_domain_similarity(
        self, email: EmailData
    ) -> CheckResult:

        matches = []
        checked = 0
        total = 1 if email.headers is not None else None

        # Extract the sender's registered domain
        sender_domain = self._get_domain(email, "From")

        if sender_domain is not None:

            checked = 1

            # Search for a similar known domain
            similar = find_similar_domain(sender_domain)

            if similar is not None:

                known_domain, distance = similar

                matches.append(
                    f"{sender_domain} resembles "
                    f"{known_domain} (distance: {distance})"
                )

        return CheckResult(
            check_type=CheckType.SENDER_DOMAIN_SIMILARITY,
            matches=matches,
            checked=checked,
            total=total
        )


    def check_reply_to_mismatch(
        self, email: EmailData
    ) -> CheckResult:

        matches = []
        checked = 0

        # Header information is unavailable
        if email.headers is None:
            return CheckResult(
                check_type=CheckType.REPLY_TO_MISMATCH,
                matches=[],
                checked=0,
                total=None
            )

        # Reply-To is an optional header
        reply_headers = self._get_header_values(
            email, "Reply-To"
        )

        total = 1 if reply_headers else 0

        # Extract both registered domains
        sender_domain = self._get_domain(email, "From")
        reply_domain = self._get_domain(email, "Reply-To")

        # Both domains are required for comparison
        if sender_domain is not None and reply_domain is not None:

            checked = 1

            if sender_domain != reply_domain:

                matches.append(
                    f"From: {sender_domain}, "
                    f"Reply-To: {reply_domain}"
                )

        return CheckResult(
            check_type=CheckType.REPLY_TO_MISMATCH,
            matches=matches,
            checked=checked,
            total=total
        )


    # ==============================
    # HELPER METHODS
    # ==============================

    def _get_header_values(
        self, email: EmailData, name: str
    ) -> list[str]:

        # Find matching headers, ignoring case
        return [
            header.value
            for header in email.headers or []
            if header.name.lower() == name.lower()
        ]


    def _get_domain(
        self, email: EmailData, name: str
    ) -> str | None:

        values = self._get_header_values(email, name)

        # Require exactly one matching header
        if len(values) != 1:
            return None

        try:

            # Unfold multiline headers
            value = re.sub(r"\r?\n[ \t]+", " ", values[0])

            # Reject unexpected line breaks
            if "\n" in value or "\r" in value:
                return None

            # Parse the email address
            header = policy.default.header_factory(name, value)

            # Require one valid email address
            if header.defects or len(header.addresses) != 1:
                return None

            address = header.addresses[0]

            if not address.username or not address.domain:
                return None

            # Extract the registrable domain
            return get_registered_domain(address.domain)

        except (ValueError, IndexError):

            # Invalid headers cannot be analyzed
            return None
