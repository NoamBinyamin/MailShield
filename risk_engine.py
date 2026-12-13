
from models import (
    CheckType,
    CheckResult,
    EvaluatedCheck,
    RiskLevel,
    RiskResult
)


class RiskEngine:

    # Risk level assigned when a security check detects an indicator
    LEVELS = {

        # URL checks
        CheckType.URL_IP_ADDRESS: RiskLevel.MEDIUM,
        CheckType.URL_HTTP: RiskLevel.LOW,
        CheckType.URL_DISPLAY_MISMATCH: RiskLevel.HIGH,
        CheckType.URL_DOMAIN_SIMILARITY: RiskLevel.HIGH,

        # Sender checks
        CheckType.SENDER_DOMAIN_SIMILARITY: RiskLevel.HIGH,
        CheckType.REPLY_TO_MISMATCH: RiskLevel.MEDIUM,

        # Content checks
        CheckType.SUSPICIOUS_WORDING: RiskLevel.LOW,

        # Attachment checks
        CheckType.DANGEROUS_ATTACHMENT: RiskLevel.HIGH
    }

    # Order used to find the highest detected level
    LEVEL_ORDER = [RiskLevel.LOW, RiskLevel.MEDIUM, RiskLevel.HIGH]


    def evaluate(
        self, results: list[CheckResult]
    ) -> RiskResult:

        # Index results by check type
        results_by_type = {
            result.check_type: result
            for result in results
        }

        evaluated_checks = []

        # Evaluate every supported security check
        for check_type in CheckType:

            result = results_by_type.get(check_type)

            # Represent missing check results explicitly
            if result is None:

                result = CheckResult(
                    check_type=check_type,
                    matches=[],
                    checked=0,
                    total=None
                )

            evaluated_checks.append(
                self._evaluate_check(result)
            )

        # Generate a textual conclusion
        summary = self._generate_summary(evaluated_checks)

        return RiskResult(
            evaluated_checks=evaluated_checks,
            summary=summary,
            level=self._highest_level(evaluated_checks)
        )


    # ==============================
    # CHECK EVALUATION
    # ==============================

    def _evaluate_check(
        self, result: CheckResult
    ) -> EvaluatedCheck:

        # Only detected indicators carry a risk level
        level = (
            self.LEVELS[result.check_type]
            if result.matches
            else None
        )

        return EvaluatedCheck(
            result=result,
            level=level
        )


    def _highest_level(
        self, checks: list[EvaluatedCheck]
    ) -> RiskLevel | None:

        levels = [
            check.level
            for check in checks
            if check.level is not None
        ]

        if not levels:
            return None

        return max(levels, key=self.LEVEL_ORDER.index)


    # ==============================
    # SUMMARY GENERATION
    # ==============================

    def _generate_summary(
        self, checks: list[EvaluatedCheck]
    ) -> str:

        # Detect high-risk indicators
        has_high_risk = any(
            check.level == RiskLevel.HIGH
            for check in checks
        )

        # Detect any potential phishing indicator
        has_indicators = any(
            check.result.matches
            for check in checks
        )

        # Detect missing or incomplete information
        has_missing_data = any(
            check.result.total is None
            or check.result.checked < check.result.total
            for check in checks
        )

        # Generate the main conclusion
        if has_high_risk:

            summary = (
                "Likely phishing attempt. "
                "High-risk indicators detected."
            )

        elif has_indicators:

            summary = "Potential phishing risk detected."

        elif has_missing_data:

            return (
                "Insufficient information "
                "to assess phishing risk."
            )

        else:

            summary = "No phishing indicators detected."

        # Warn about incomplete analysis
        if has_missing_data:

            summary += (
                " Some checks could not be fully completed."
            )

        return summary
