#!/usr/bin/env python3
"""Checks that the Play Developer API will accept an upload for this app before the upload step runs.

Opens an edit (then deletes it, so nothing changes), lists the tracks and checks that PLAY_TRACK is one
of them. The usual failure for a new app is that it doesn't exist in Play Console yet, or has never had a
bundle uploaded by hand: the API then answers 404 "Package not found". That case gets a clear message.

Env: PLAY_SERVICE_ACCOUNT_JSON, PLAY_TRACK, PACKAGE_NAME. Writes to $GITHUB_STEP_SUMMARY when set.
"""
import json
import os
import sys

from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

PKG = os.environ.get("PACKAGE_NAME", "net.interstellarai.catscape")
TRACK = os.environ.get("PLAY_TRACK", "wear:internal")


def summary(line: str) -> None:
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a") as f:
            f.write(line + "\n")


def fail(msg: str) -> None:
    print(f"::error title=Play upload not possible::{msg}")
    summary(f"**Play upload failed:** {msg}")
    sys.exit(1)


def main() -> None:
    raw = os.environ.get("PLAY_SERVICE_ACCOUNT_JSON", "")
    if not raw.strip():
        fail("PLAY_SERVICE_ACCOUNT_JSON is empty (Doppler config shared/watchfaces).")
    creds = service_account.Credentials.from_service_account_info(
        json.loads(raw), scopes=["https://www.googleapis.com/auth/androidpublisher"])
    svc = build("androidpublisher", "v3", credentials=creds, cache_discovery=False)
    try:
        edit = svc.edits().insert(packageName=PKG, body={}).execute()
    except HttpError as e:
        if e.resp.status == 404:
            fail(f"Play says package {PKG} was not found. The app doesn't exist in Play Console yet, or has "
                 "never had a bundle uploaded by hand. Create the app, upload the signed AAB artifact from "
                 "this run manually once (README: Releasing to Google Play), then re-run with the Play upload on.")
        if e.resp.status in (401, 403):
            fail(f"Play refused access to {PKG} (HTTP {e.resp.status}). Grant play-store-ci@imreli.iam.gserviceaccount.com "
                 "access to this app in Play Console (Users and permissions).")
        raise
    try:
        tracks = [t["track"] for t in svc.edits().tracks().list(packageName=PKG, editId=edit["id"]).execute().get("tracks", [])]
    finally:
        svc.edits().delete(packageName=PKG, editId=edit["id"]).execute()
    print(f"Play API OK for {PKG}; tracks: {', '.join(tracks) or '(none)'}")
    if TRACK not in tracks:
        fail(f"track '{TRACK}' is not one of this app's tracks ({', '.join(tracks) or 'none'}). "
             "Re-run with one of those (Wear OS form-factor tracks are wear:internal, wear:beta, wear:production).")


if __name__ == "__main__":
    main()
