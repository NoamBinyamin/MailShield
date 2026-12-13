from dataclasses import dataclass
from enum import Enum
from typing import TypeVar, Generic


# Supported email input sources
class EmailSource(Enum):
    TXT = "txt"
    EML = "eml"
    GMAIL = "gmail"


# Indicates where a link was extracted from
class LinkSource(Enum):
    TEXT = "text"
    HTML = "html"


# Represents a single link occurrence in an email
@dataclass
class EmailLink:

    # Original URL destination
    raw_url: str

    # Where the link was extracted from
    source: LinkSource

    # Text displayed to the user
    display_text: str | None = None


# Represents attachment metadata
@dataclass
class Attachment:

    # Original filename for extension analysis
    filename: str | None = None

    # Declared MIME type of the attachment
    content_type: str | None = None

    # File size in bytes
    size: int | None = None

# Represents a single email header
@dataclass
class EmailHeader:

    # Header name, e.g. "Received"
    name: str

    # Original header value
    value: str

# Unified email model for all input sources
@dataclass
class EmailData:

    # Source of the email: TXT, EML or Gmail
    source: EmailSource

    # Original email headers, including repeated headers
    headers: list[EmailHeader] | None = None

    # Email body in plain text and HTML formats
    body_text: str | None = None
    body_html: str | None = None

    # Attachment metadata
    attachments: list[Attachment] | None = None

    # All extracted link occurrences
    links: list[EmailLink] | None = None


    # Helper function to extract headers data
    def get_headers(self, name: str) -> list[str] | None:

        # Return None if header information is unavailable
        if self.headers is None:
            return None

        # Find all matching headers, ignoring case
        return [
            header.value
            for header in self.headers
            if header.name.lower() == name.lower()
        ]


# ==============================
# ANALYZERS MODELS
# ==============================


# Supported security checks
class CheckType(Enum):

    # URL checks
    URL_IP_ADDRESS = "url_ip_address"
    URL_HTTP = "url_http"
    URL_DISPLAY_MISMATCH = "url_display_mismatch"
    URL_DOMAIN_SIMILARITY = "url_domain_similarity"

    # Sender checks
    SENDER_DOMAIN_SIMILARITY = "sender_domain_similarity"
    REPLY_TO_MISMATCH = "reply_to_mismatch"

    # Content checks
    SUSPICIOUS_WORDING = "suspicious_wording"

    # Attachment checks
    DANGEROUS_ATTACHMENT = "dangerous_attachment"


# Stores factual results without risk evaluation
@dataclass
class CheckResult:

    # Identifies the type of check
    check_type: CheckType

    # Items that matched the check condition
    matches: list[str]

    # Number of successfully checked items
    checked: int

    # Total number of items to check
    # None means the information is unavailable
    total: int | None


# ==============================
# RISK ENGINE MODELS
# ==============================

# Risk level of a detected indicator, ordered from lowest to highest
class RiskLevel(Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


# Stores a check result with its risk level
@dataclass
class EvaluatedCheck:

    # Original check result
    result: CheckResult

    # Risk level, None if no indicator was detected
    # (the result's checked/total tell whether the check passed,
    # was not applicable, or lacked information)
    level: RiskLevel | None


# Stores the complete risk evaluation
@dataclass
class RiskResult:

    # Evaluated results of all security checks
    evaluated_checks: list[EvaluatedCheck]

    # Overall textual conclusion
    summary: str

    # Highest risk level detected, None if no indicators were found
    level: RiskLevel | None = None