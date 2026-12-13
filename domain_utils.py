
import re
import tldextract

from rapidfuzz.distance import Levenshtein


# Known domains used for similarity checks.
# Any domain one edit away is flagged, so avoid short or common-word
# names that have real neighbors (e.g. gmail.com flags email.com,
# booking.com flags cooking.com, ebay.com flags bay.com).
KNOWN_DOMAINS = {

    # Tech and accounts
    "google.com",
    "microsoft.com",
    "office365.com",
    "outlook.com",
    "apple.com",
    "icloud.com",
    "yahoo.com",
    "github.com",

    # Social and messaging
    "facebook.com",
    "instagram.com",
    "whatsapp.com",
    "linkedin.com",
    "twitter.com",

    # Shopping, streaming and delivery
    "amazon.com",
    "netflix.com",
    "spotify.com",

    # Payments, banks and crypto
    "paypal.com",
    "mastercard.com",
    "americanexpress.com",

    # Israel
    "bankhapoalim.co.il",
    "leumi.co.il",
    "discountbank.co.il",
    "mizrahi-tefahot.co.il",
    "isracard.co.il",
    "cal-online.co.il"
}

SIMILARITY_THRESHOLD = 1


# Extract domains without network requests
DOMAIN_EXTRACTOR = tldextract.TLDExtract(
    suffix_list_urls=(),
    include_psl_private_domains=True
)


def get_registered_domain(hostname: str) -> str | None:

    # Normalize the hostname
    hostname = hostname.lower().rstrip(".")

    if not re.fullmatch(r"[a-z0-9.-]+", hostname):
        return None

    # Extract the registrable domain
    extracted = DOMAIN_EXTRACTOR(hostname)

    if not extracted.domain or not extracted.suffix:
        return None

    return f"{extracted.domain}.{extracted.suffix}"


def find_similar_domain(domain: str) -> tuple[str, int] | None:

    # Exact matches are not lookalike domains
    if domain in KNOWN_DOMAINS:
        return None

    for known_domain in sorted(KNOWN_DOMAINS):

        # Calculate the edit distance
        distance = Levenshtein.distance(
            domain,
            known_domain
        )

        if 0 < distance <= SIMILARITY_THRESHOLD:
            return known_domain, distance

    return None
