import argparse

from pathlib import Path
from email.message import EmailMessage

from models import EmailSource
from email_parser import EmailParser
from analyzers.url_analyzer import URLAnalyzer
from analyzers.sender_analyzer import SenderAnalyzer
from analyzers.content_analyzer import ContentAnalyzer
from analyzers.attachment_analyzer import AttachmentAnalyzer
from risk_engine import RiskEngine


def scan_file(file_path):
    parser = EmailParser()
    path = Path(file_path)

    # Wrap standalone HTML as an email body for testing
    if path.suffix.lower() == ".html":
        message = EmailMessage()
        message.set_content(
            path.read_text(encoding="utf-8-sig"), subtype="html"
        )
        email = parser.parse_eml(message.as_bytes())

        # Original email headers and attachments are unknown
        email.headers = None
        email.attachments = None
    else:
        email = parser.parse_file(path)

    return analyze_email(email)


def scan_gmail_message(raw_email: bytes):

    # Gmail returns the original RFC 822 message, parsed like an EML file
    email = EmailParser().parse_eml(raw_email)
    email.source = EmailSource.GMAIL

    return analyze_email(email)


def analyze_email(email):

    # Collect all security check results
    analyzers = [
        URLAnalyzer(), SenderAnalyzer(),
        ContentAnalyzer(), AttachmentAnalyzer()
    ]
    results = []
    for analyzer in analyzers:
        results.extend(analyzer.analyze(email))

    return RiskEngine().evaluate(results)


def main():
    # Use the TXT sample if no file is specified
    cli = argparse.ArgumentParser(description="MailShield")
    cli.add_argument("file", nargs="?", default="samples/example_email.txt")
    args = cli.parse_args()

    risk_result = scan_file(args.file)

    print(f"\n===== MAILSHIELD: {args.file} =====")

    for check in risk_result.evaluated_checks:
        result = check.result
        print(f"\nCheck: {result.check_type.value}")

        # Distinguish missing information from non-applicable checks
        if check.level is not None:
            print(f"Risk: {check.level.name}")
        elif result.total == 0:
            print("Risk: N/A (Not applicable)")
        elif result.total is None or result.checked < result.total:
            print("Risk: N/A (Incomplete information)")
        else:
            print("Risk: None (No indicators detected)")

        total = result.total if result.total is not None else "?"
        print(f"Checked: {result.checked}/{total}")
        print(f"Matches: {len(result.matches)}")

        if result.total is None or result.checked < result.total:
            print("Note: Check incomplete")

        for match in result.matches:
            print(f" - {match}")

    print("\n===== SUMMARY =====")
    overall = risk_result.level.name if risk_result.level else "NONE"
    print(f"Overall risk: {overall}")
    print(risk_result.summary)


if __name__ == "__main__":
    main()
