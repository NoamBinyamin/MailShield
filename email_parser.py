
import re

from pathlib import Path
from email import policy
from email.parser import BytesParser, HeaderParser
from email.header import decode_header, make_header
from bs4 import BeautifulSoup

from models import (
    EmailData,
    EmailSource,
    EmailHeader,
    EmailLink,
    LinkSource,
    Attachment
)


class EmailParser:

    # Match web URLs in plain text
    URL_PATTERN = re.compile(
        r'https?://[^\s<>"\']+',
        re.IGNORECASE
    )

    # Common email headers
    KNOWN_HEADERS = {
        "from", "to", "cc", "bcc",
        "subject", "date", "sender",
        "reply-to", "return-path",
        "received", "message-id",
        "authentication-results",
        "dkim-signature", "mime-version",
        "content-type"
    }


    # ==============================
    # PUBLIC METHODS
    # ==============================

    def parse_file(
        self, file_path: str | Path
    ) -> EmailData:

        path = Path(file_path)

        # Parse according to the file extension
        if path.suffix.lower() == ".txt":
            return self.parse_text(
                path.read_text(encoding="utf-8-sig")
            )

        if path.suffix.lower() == ".eml":
            return self.parse_eml(
                path.read_bytes()
            )

        raise ValueError("Unsupported email file type")


    def parse_text(self, text: str) -> EmailData:

        # Separate headers from the email body
        header_text, body_text = self.split_email(text)

        headers = None

        if header_text is not None:

            message = HeaderParser(
                policy=policy.default
            ).parsestr(header_text)

            headers = self._extract_headers(message)

        return EmailData(
            source=EmailSource.TXT,
            headers=headers,
            body_text=body_text,
            body_html=None,
            attachments=None,
            links=self.extract_text_links(body_text)
        )


    def parse_eml(self, raw_email: bytes) -> EmailData:

        # Parse the MIME email using Python's email library
        message = BytesParser(
            policy=policy.default
        ).parsebytes(raw_email)

        # Extract headers
        headers = self._extract_headers(message)

        # Extract plain text and HTML body parts
        text_part = message.get_body(("plain",))
        html_part = message.get_body(("html",))

        body_text = text_part.get_content() if text_part else ""
        body_html = html_part.get_content() if html_part else ""

        # Extract plain text links
        links = self.extract_text_links(body_text)

        # Extract HTML links and readable text
        if body_html:

            html_text, html_links = self._parse_html(body_html)

            links.extend(html_links)

            body_text = "\n".join(
                text for text in (body_text, html_text)
                if text
            )

        # Extract attachment metadata
        attachments = self._extract_attachments(message)

        return EmailData(
            source=EmailSource.EML,
            headers=headers,
            body_text=body_text,
            body_html=body_html,
            attachments=attachments,
            links=links
        )


    # ==============================
    # HEADER EXTRACTION
    # ==============================

    def split_email(
        self, text: str
    ) -> tuple[str | None, str]:

        # Normalize line endings
        text = text.replace("\r\n", "\n").replace("\r", "\n")

        # Headers and body are separated by an empty line
        header_text, separator, body_text = text.partition("\n\n")

        # Check whether a valid header section exists
        if separator and self._is_header_block(header_text):
            return header_text, body_text

        # Treat the entire input as body text
        return None, text


    def _is_header_block(self, text: str) -> bool:

        found_known_header = False
        found_header = False

        for line in text.splitlines():

            # Support multiline headers
            if line.startswith((" ", "\t")):

                if not found_header:
                    return False

                continue

            # Match a valid header field name
            match = re.match(r"^([!-9;-~]+):", line)

            if match is None:
                return False

            found_header = True

            if match.group(1).lower() in self.KNOWN_HEADERS:
                found_known_header = True

        return found_known_header


    def _extract_headers(self, message) -> list[EmailHeader]:

        headers = []

        # Preserve header order and duplicate fields
        for name, value in message.raw_items():

            # Decode encoded subject text
            if name.lower() == "subject":

                try:
                    value = str(
                        make_header(decode_header(value))
                    )

                except (ValueError, LookupError):
                    pass

            headers.append(
                EmailHeader(
                    name=name,
                    value=value
                )
            )

        return headers


    # ==============================
    # LINK EXTRACTION
    # ==============================

    def extract_text_links(
        self, text: str
    ) -> list[EmailLink]:

        links = []

        for match in self.URL_PATTERN.finditer(text):

            # Remove common trailing punctuation
            url = match.group().rstrip(".,;!?")

            # Remove unmatched closing parentheses
            while (
                url.endswith(")")
                and url.count(")") > url.count("(")
            ):
                url = url[:-1]

            links.append(
                EmailLink(
                    raw_url=url,
                    source=LinkSource.TEXT
                )
            )

        return links


    def _parse_html(
        self, html: str
    ) -> tuple[str, list[EmailLink]]:

        # Parse HTML using BeautifulSoup
        soup = BeautifulSoup(html, "html.parser")

        links = []

        # Remove non-visible HTML sections
        for tag in soup.select("script, style, head"):
            tag.decompose()

        # Extract readable text before removing anchors
        text = soup.get_text(separator=" ", strip=True)

        # Extract actual destinations and display text
        for anchor in soup.find_all("a", href=True):

            url = anchor["href"].strip()

            if url.lower().startswith(("http://", "https://")):

                display_text = " ".join(
                    anchor.get_text().split()
                )

                links.append(
                    EmailLink(
                        raw_url=url,
                        source=LinkSource.HTML,
                        display_text=display_text
                    )
                )

            # Avoid treating display text as another destination
            anchor.replace_with(" ")

        # Extract additional URLs outside HTML anchors
        outside_text = soup.get_text(separator=" ", strip=True)

        links.extend(
            self.extract_text_links(outside_text)
        )

        return text, links


    # ==============================
    # ATTACHMENT EXTRACTION
    # ==============================

    def _extract_attachments(
        self, message
    ) -> list[Attachment]:

        attachments = []

        # Extract attachments using Python's email library
        for part in message.iter_attachments():

            payload = part.get_payload(decode=True)

            attachments.append(
                Attachment(
                    filename=part.get_filename(),
                    content_type=part.get_content_type(),
                    size=len(payload) if payload is not None else None
                )
            )

        return attachments
