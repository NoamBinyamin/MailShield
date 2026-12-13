
import base64

from pathlib import Path
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build


class GmailClient:

    SCOPES = [
        "https://www.googleapis.com/auth/gmail.readonly"
    ]

    BASE_DIR = Path(__file__).parent
    CREDENTIALS_FILE = BASE_DIR / "credentials.json"
    TOKEN_FILE = BASE_DIR / "token.json"

    def __init__(self):
        self.service = None


    def connect(self):

        creds = None

        # Load saved credentials
        if self.TOKEN_FILE.exists():

            creds = Credentials.from_authorized_user_file(
                str(self.TOKEN_FILE),
                self.SCOPES
            )

        # Authenticate if credentials are missing or invalid
        if not creds or not creds.valid:

            if creds and creds.expired and creds.refresh_token:

                creds.refresh(Request())

            else:

                flow = InstalledAppFlow.from_client_secrets_file(
                    str(self.CREDENTIALS_FILE),
                    self.SCOPES
                )

                creds = flow.run_local_server(port=0)

            # Save credentials for future use
            self.TOKEN_FILE.write_text(
                creds.to_json(),
                encoding="utf-8"
            )

        # Create the Gmail API service
        self.service = build(
            "gmail",
            "v1",
            credentials=creds
        )


    def get_emails(self, limit: int = 10) -> list[dict]:

        # Retrieve inbox message IDs
        response = self.service.users().messages().list(
            userId="me",
            labelIds=["INBOX"],
            maxResults=limit
        ).execute()

        emails = []

        for message in response.get("messages", []):

            # Retrieve sender and subject
            data = self.service.users().messages().get(
                userId="me",
                id=message["id"],
                format="metadata",
                metadataHeaders=["From", "Subject"]
            ).execute()

            headers = {
                header["name"].lower(): header["value"]
                for header in data["payload"]["headers"]
            }

            emails.append({
                "id": message["id"],
                "sender": headers.get("from", "Unknown"),
                "subject": headers.get("subject", "No subject")
            })

        return emails


    def get_email(self, message_id: str) -> bytes:

        # Retrieve the complete original email
        message = self.service.users().messages().get(
            userId="me",
            id=message_id,
            format="raw"
        ).execute()

        # Decode the Base64URL email content
        raw = message["raw"]
        raw += "=" * (-len(raw) % 4)

        return base64.urlsafe_b64decode(raw)
