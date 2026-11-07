#!/usr/bin/env python3
"""Checks that the Play Developer API will accept an upload for this app before the upload step runs.

Opens an edit (then deletes it, so nothing changes), lists the tracks and checks that PLAY_TRACK is one
of them. The usual failure for a new app is that it doesn't exist in Play Console yet, or has never had a
bundle uploaded by hand: the API then answers 404 "Package not found". That case gets a clear message.

Env: PLAY_SERVICE_ACCOUNT_JSON, PLAY_TRACK, PACKAGE_NAME. Writes to $GITHUB_STEP_SUMMARY when set.
"""
import os
import sys

from googleapiclient.errors import HttpError

from _play_api import build_service, command_text, open_edit

PKG = os.environ.get("PACKAGE_NAME", "net.interstellarai.catscape")
TRACK = os.environ.get("PLAY_TRACK", "wear:internal")


def summary(line: str) -> None:
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a") as f:
            f.write(line + "\n")


def fail(msg: str) -> None:
    print(f"::error title=Play upload not possible::{command_text(msg)}")
    flat = msg.replace("\r", " ").replace("\n", " ")
    summary(f"**Play upload failed:** {flat}")
    sys.exit(1)


def main() -> None:
    raw = os.environ.get("PLAY_SERVICE_ACCOUNT_JSON", "")
    if not raw.strip():
        fail("PLAY_SERVICE_ACCOUNT_JSON is empty (Doppler config shared/watchfaces).")
    svc = build_service(raw)
    try:
        edit = open_edit(svc, PKG, f"Play says package {PKG} was not found. The app doesn't exist in Play Console "
                          "yet, or has never had a bundle uploaded by hand. Create the app, upload the signed AAB "
                          "artifact from this run manually once (README: Releasing to Google Play), then re-run "
                          "with the Play upload on.", fail=fail)
    except HttpError as e:
        if e.resp.status in (401, 403):
            fail(f"Play refused access to {PKG} (HTTP {e.resp.status}). Grant play-store-ci@imreli.iam.gserviceaccount.com "
                 "access to this app in Play Console (Users and permissions).")
        raise
    try:
        tracks = [t["track"] for t in svc.edits().tracks().list(packageName=PKG, editId=edit["id"]).execute().get("tracks", [])]
    finally:
        svc.edits().delete(packageName=PKG, editId=edit["id"]).execute()
    print(command_text(f"Play API OK for {PKG}; tracks: {', '.join(tracks) or '(none)'}"))
    if TRACK not in tracks:
        fail(f"track '{TRACK}' is not one of this app's tracks ({', '.join(tracks) or 'none'}). "
             "Re-run with one of those (Wear OS form-factor tracks are wear:internal, wear:beta, wear:production).")


if __name__ == "__main__":
    main()
