#!/usr/bin/env python3
"""Play Developer API boilerplate shared by upload_listing.py and preflight.py."""
import json
import sys

from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError


def build_service(sa_json: str):
    creds = service_account.Credentials.from_service_account_info(
        json.loads(sa_json), scopes=["https://www.googleapis.com/auth/androidpublisher"])
    return build("androidpublisher", "v3", credentials=creds, cache_discovery=False)


def command_text(value) -> str:
    """Percent-encodes value for a GitHub Actions workflow command line, so a % or line break in it (say, in text
    the Play API sent back) can't end the command or start a new one such as ::add-mask:: or ::stop-commands::."""
    return str(value).replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def _default_fail(message: str) -> None:
    print(f"::error::{command_text(message)}")
    sys.exit(1)


def open_edit(svc, pkg: str, message: str, fail=_default_fail) -> dict:
    """edits().insert() for pkg; on a 404 ("Package not found"), reports `message` via `fail`. Any other
    HttpError (e.g. 401/403) is re-raised for the caller to handle."""
    try:
        return svc.edits().insert(packageName=pkg, body={}).execute()
    except HttpError as e:
        if e.resp.status == 404:
            fail(message)
        raise
