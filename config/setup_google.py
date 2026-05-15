import json
import os
import sys
from pathlib import Path


for _proxy_env in (
    "HTTP_PROXY",
    "HTTPS_PROXY",
    "ALL_PROXY",
    "http_proxy",
    "https_proxy",
    "all_proxy",
):
    os.environ.pop(_proxy_env, None)
os.environ["NO_PROXY"] = (
    "localhost,127.0.0.1,::1,"
    "accounts.google.com,oauth2.googleapis.com,www.googleapis.com,gmail.googleapis.com"
)
os.environ["no_proxy"] = os.environ["NO_PROXY"]

try:
    from google_auth_oauthlib.flow import InstalledAppFlow
except ImportError:
    print(
        "Vui long cai dat thu vien: "
        "pip install google-auth-oauthlib google-auth-httplib2 google-api-python-client"
    )
    sys.exit(1)


SCOPES = [
    "https://www.googleapis.com/auth/gmail.modify",
    "https://www.googleapis.com/auth/drive",
    "https://www.googleapis.com/auth/calendar.readonly",
]

CONFIG_DIR = Path("D:/Autobot/Local Autonomous AI Ecosystem/config")
CREDS_FILE = CONFIG_DIR / "credentials.json"
STATE_DIR = Path("D:/Autobot/Local Autonomous AI Ecosystem/runtime/state/connectors/google_workspace")


def main() -> None:
    if not CREDS_FILE.exists():
        print(f"Loi: Khong tim thay file {CREDS_FILE}")
        return

    print("Dang khoi tao luong xac thuc Google OAuth...")
    print("Da bo qua proxy env cho Google OAuth de tranh loi 127.0.0.1:9/refused.")
    flow = InstalledAppFlow.from_client_secrets_file(
        str(CREDS_FILE),
        SCOPES,
        redirect_uri="http://localhost:8080/",
    )

    creds = flow.run_local_server(port=8080)

    print("\nOK: Xac thuc thanh cong. Dang luu token...")
    token_payload = {
        "access_token": creds.token,
        "refresh_token": creds.refresh_token,
        "token_type": "Bearer",
        "expiry": creds.expiry.isoformat() + "Z" if creds.expiry else None,
        "scope": " ".join(SCOPES),
    }

    STATE_DIR.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(token_payload, ensure_ascii=False, indent=2)
    for filename in ("gmail_token.json", "drive_token.json", "calendar_token.json"):
        (STATE_DIR / filename).write_text(serialized, encoding="utf-8")

    print("OK: Da tao moi cac file token tai runtime/state/connectors/google_workspace/")
    print("Neu runtime API dang chay, hay restart API de nap token moi.")


if __name__ == "__main__":
    main()
