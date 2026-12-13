
import re

from urllib.parse import urlsplit, SplitResult
from ipaddress import ip_address

from models import (
    EmailData,
    EmailLink,
    LinkSource,
    CheckResult,
    CheckType
)

from domain_utils import (
    get_registered_domain,
    find_similar_domain
)


class URLAnalyzer:

    def analyze(self, email: EmailData) -> list[CheckResult]:

        # Parse each URL once
        parsed_links = []

        for link in email.links or []:
            parsed = self._parse_url(link.raw_url)
            parsed_links.append((link, parsed))

        # None means link information is unavailable
        total = (
            len(email.links)
            if email.links is not None
            else None
        )

        # Execute all URL security checks
        return [
            self.check_ip_address(parsed_links, total),
            self.check_http(parsed_links, total),
            self.check_display_mismatch(
                parsed_links,
                email.body_html is not None,
                total
            ),
            self.check_domain_similarity(parsed_links, total)
        ]


    # ==============================
    # SECURITY CHECKS
    # ==============================

    def check_ip_address(
        self,
        links: list[tuple[EmailLink, SplitResult | None]],
        total: int | None
    ) -> CheckResult:

        matches = []
        checked = 0

        for link, parsed in links:

            # Skip URLs that could not be parsed
            if parsed is None:
                continue

            checked += 1

            try:

                # Detect IPv4 and IPv6 addresses
                ip_address(parsed.hostname)
                matches.append(link.raw_url)

            except ValueError:
                continue

        return CheckResult(
            check_type=CheckType.URL_IP_ADDRESS,
            matches=matches,
            checked=checked,
            total=total
        )


    def check_http(
        self,
        links: list[tuple[EmailLink, SplitResult | None]],
        total: int | None
    ) -> CheckResult:

        matches = []
        checked = 0

        for link, parsed in links:

            if parsed is None:
                continue

            checked += 1

            # Detect unencrypted HTTP links
            if parsed.scheme == "http":
                matches.append(link.raw_url)

        return CheckResult(
            check_type=CheckType.URL_HTTP,
            matches=matches,
            checked=checked,
            total=total
        )


    def check_display_mismatch(
        self,
        links: list[tuple[EmailLink, SplitResult | None]],
        html_available: bool,
        total: int | None
    ) -> CheckResult:

        matches = []
        checked = 0

        # Only HTML links have independent display text
        html_links = [
            (link, parsed)
            for link, parsed in links
            if link.source == LinkSource.HTML
        ]

        # Original HTML information is unavailable
        if total is None or (not html_available and not html_links):

            return CheckResult(
                check_type=CheckType.URL_DISPLAY_MISMATCH,
                matches=[],
                checked=0,
                total=None
            )

        for link, parsed in html_links:

            # Destination and display text are required
            if parsed is None or link.display_text is None:
                continue

            checked += 1

            # Extract the hostname shown to the user
            display_hostname = self._extract_display_hostname(
                link.display_text
            )

            # Regular text does not claim a specific hostname
            if display_hostname is None:
                continue

            # Compare displayed and actual hostnames
            if display_hostname != parsed.hostname:

                matches.append(
                    f"{link.display_text} -> {link.raw_url}"
                )

        return CheckResult(
            check_type=CheckType.URL_DISPLAY_MISMATCH,
            matches=matches,
            checked=checked,
            total=len(html_links)
        )


    def check_domain_similarity(
        self,
        links: list[tuple[EmailLink, SplitResult | None]],
        total: int | None
    ) -> CheckResult:

        matches = []
        checked = 0

        for link, parsed in links:

            if parsed is None:
                continue

            hostname = parsed.hostname

            # IP addresses are handled by another check
            try:

                ip_address(hostname)
                checked += 1
                continue

            except ValueError:
                pass

            # Extract the registrable domain
            domain = get_registered_domain(hostname)

            if domain is None:
                continue

            checked += 1

            # Search for a similar known domain
            similar = find_similar_domain(domain)

            if similar is not None:

                known_domain, distance = similar

                matches.append(
                    f"{link.raw_url} resembles "
                    f"{known_domain} (distance: {distance})"
                )

        return CheckResult(
            check_type=CheckType.URL_DOMAIN_SIMILARITY,
            matches=matches,
            checked=checked,
            total=total
        )


    # ==============================
    # HELPER METHODS
    # ==============================

    def _parse_url(
        self, raw_url: str
    ) -> SplitResult | None:

        try:

            # Split the URL into its components
            parsed = urlsplit(raw_url.strip())

            # Only support HTTP and HTTPS
            if parsed.scheme not in ("http", "https"):
                return None

            if not parsed.hostname:
                return None

            # Detect invalid port values
            _ = parsed.port

            return parsed

        except ValueError:

            # Malformed URLs cannot be analyzed
            return None


    def _extract_display_hostname(
        self, text: str
    ) -> str | None:

        text = text.strip()

        # Handle a complete displayed URL
        if re.match(r"^https?://", text, re.IGNORECASE):

            if any(char.isspace() for char in text):
                return None

            parsed = self._parse_url(text)

        # Handle a domain displayed without a scheme
        elif re.fullmatch(
            r"(?:[a-z0-9-]+\.)+[a-z]{2,}(?::\d+)?(?:[/?#]\S*)?",
            text,
            re.IGNORECASE
        ):

            parsed = self._parse_url("https://" + text)

        else:
            return None

        return parsed.hostname if parsed else None
