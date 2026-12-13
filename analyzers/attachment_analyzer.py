
from pathlib import PurePath

from models import EmailData, CheckResult, CheckType


class AttachmentAnalyzer:

    # Extensions associated with potentially dangerous files
    DANGEROUS_EXTENSIONS = {
        # Executables
        ".exe", ".msi", ".com", ".scr",

        # Scripts
        ".bat", ".cmd", ".ps1", ".vbs", ".js",

        # Macro-enabled documents
        ".docm", ".xlsm", ".pptm",

        # Shortcuts
        ".lnk", ".url"
    }

    # Common extensions used to disguise file types
    COMMON_EXTENSIONS = {
        ".pdf", ".doc", ".docx",
        ".xls", ".xlsx", ".ppt", ".pptx",
        ".jpg", ".jpeg", ".png", ".txt"
    }


    def analyze(self, email: EmailData) -> list[CheckResult]:

        # Execute all attachment security checks
        return [
            self.check_dangerous_attachments(email)
        ]


    # ==============================
    # SECURITY CHECKS
    # ==============================

    def check_dangerous_attachments(
        self, email: EmailData
    ) -> CheckResult:

        matches = []
        checked = 0

        # None means attachment information is unavailable
        total = (
            len(email.attachments)
            if email.attachments is not None
            else None
        )

        for attachment in email.attachments or []:

            # Skip attachments without a valid filename
            if not attachment.filename or not attachment.filename.strip():
                continue

            filename = attachment.filename

            # Extract all file extensions
            extensions = PurePath(
                filename.strip().lower()
            ).suffixes

            checked += 1

            # Skip files without extensions
            if not extensions:
                continue

            # The last extension represents the final file type
            final_extension = extensions[-1]

            if final_extension in self.DANGEROUS_EXTENSIONS:

                # Detect a dangerous extension disguised as a common file
                if (
                    len(extensions) >= 2
                    and extensions[-2] in self.COMMON_EXTENSIONS
                ):
                    matches.append(
                        f"{filename} (disguised extension)"
                    )

                else:
                    matches.append(
                        f"{filename} (potentially dangerous extension)"
                    )

        # Return factual results without risk scoring
        return CheckResult(
            check_type=CheckType.DANGEROUS_ATTACHMENT,
            matches=matches,
            checked=checked,
            total=total
        )
