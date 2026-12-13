
import re

from models import EmailData, CheckResult, CheckType


class ContentAnalyzer:

    # Suspicious phrases grouped by category
    KEYWORDS = {

        "urgency": {
            "act immediately",
            "urgent action required",
            "immediate action required",
            "within 24 hours",
            "last chance",
            "act now",
            "פעולה מיידית",
            "באופן מיידי",
            "תוך 24 שעות",
            "הזדמנות אחרונה"
        },

        "threats": {
            "account suspended",
            "account will be suspended",
            "account will be closed",
            "account will be blocked",
            "access will be revoked",
            "חשבונך ייחסם",
            "החשבון שלך ייחסם",
            "חשבונך יושעה",
            "החשבון שלך ייסגר",
            "הגישה שלך תיחסם"
        },

        "sensitive_data": {
            "enter your password",
            "verify your password",
            "confirm your identity",
            "verify your account",
            "provide your verification code",
            "enter your credit card",
            "הזן את הסיסמה",
            "אמת את חשבונך",
            "אימות זהות",
            "הזן קוד אימות",
            "הזן פרטי אשראי"
        }
    }


    def analyze(self, email: EmailData) -> list[CheckResult]:

        # Execute all content security checks
        return [
            self.check_suspicious_wording(email)
        ]


    # ==============================
    # SECURITY CHECKS
    # ==============================

    def check_suspicious_wording(
        self, email: EmailData
    ) -> CheckResult:

        matches = []

        # Combine all keyword categories
        keywords = set().union(*self.KEYWORDS.values())

        # Collect the email subject and body
        texts = [
            self._get_subject(email),
            email.body_text
        ]

        # Normalize all available text fields
        available_texts = [
            self._normalize_text(text)
            for text in texts
            if text is not None
        ]

        # Count expected and available phrase checks
        total = len(keywords) * len(texts)
        checked = len(keywords) * len(available_texts)

        # Search for each suspicious phrase
        for keyword in sorted(keywords):

            # Match complete words or phrases
            pattern = r"(?<!\w)" + re.escape(keyword) + r"(?!\w)"

            # Match the phrase in either subject or body
            if any(
                re.search(pattern, text)
                for text in available_texts
            ):
                matches.append(keyword)

        return CheckResult(
            check_type=CheckType.SUSPICIOUS_WORDING,
            matches=matches,
            checked=checked,
            total=total
        )


    # ==============================
    # HELPER METHODS
    # ==============================

    def _get_subject(
        self, email: EmailData
    ) -> str | None:

        # Header information is unavailable
        if email.headers is None:
            return None

        # Extract subject header values
        subjects = [
            header.value
            for header in email.headers
            if header.name.lower() == "subject"
        ]

        return " ".join(subjects)


    def _normalize_text(self, text: str) -> str:

        # Ignore case differences
        text = text.casefold()

        # Normalize whitespace
        text = re.sub(r"\s+", " ", text)

        return text.strip()
