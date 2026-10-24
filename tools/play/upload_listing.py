#!/usr/bin/env python3
"""Uploads the store listing (text, icon, feature graphic, Wear OS screenshots) from fastlane/metadata/android/.

Same approach as alexsiri7/un-reminder store-listing/upload_listing.py, with Wear OS screenshots instead of
phone/tablet ones. Replaces the listing for LISTING_LANGUAGE (default en-GB) in one edit and commits it.
The privacy policy URL, contact details, category and app content forms are not part of this API: set them
in Play Console.

Env: PLAY_SERVICE_ACCOUNT_JSON, LISTING_LANGUAGE, PACKAGE_NAME.
"""
import json
import os
import pathlib
import sys

from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload

PKG = os.environ.get("PACKAGE_NAME", "net.interstellarai.catscape")
LANG = os.environ.get("LISTING_LANGUAGE") or "en-GB"
BASE = pathlib.Path(__file__).resolve().parents[2] / "fastlane" / "metadata" / "android" / LANG
IMAGES = BASE / "images"


def text(name: str) -> str:
    return (BASE / name).read_text().strip()


def main() -> None:
    listing = {"language": LANG, "title": text("title.txt"),
               "shortDescription": text("short_description.txt"), "fullDescription": text("full_description.txt")}
    for key, limit in (("title", 30), ("shortDescription", 80), ("fullDescription", 4000)):
        if len(listing[key]) > limit:
            sys.exit(f"{key} is {len(listing[key])} characters; Play allows {limit}")
    shots = sorted(IMAGES.glob("wearScreenshots/*.png"), key=lambda p: int(p.stem))

    creds = service_account.Credentials.from_service_account_info(
        json.loads(os.environ["PLAY_SERVICE_ACCOUNT_JSON"]), scopes=["https://www.googleapis.com/auth/androidpublisher"])
    svc = build("androidpublisher", "v3", credentials=creds, cache_discovery=False)
    try:
        eid = svc.edits().insert(packageName=PKG, body={}).execute()["id"]
    except HttpError as e:
        if e.resp.status == 404:
            print(f"::error::Play says package {PKG} was not found: create the app in Play Console and do the "
                  "first upload by hand (README: Releasing to Google Play).")
            sys.exit(1)
        raise
    default = svc.edits().details().get(packageName=PKG, editId=eid).execute().get("defaultLanguage")
    print(f"Edit {eid}; app default language {default}; uploading listing for {LANG}")
    if default != LANG:
        print(f"::warning::The app's default language is {default}, not {LANG}; this adds or updates a {LANG} translation.")

    svc.edits().listings().update(packageName=PKG, editId=eid, language=LANG, body=listing).execute()
    print("Listing text updated")

    def upload(kind: str, path: pathlib.Path) -> None:
        svc.edits().images().upload(packageName=PKG, editId=eid, language=LANG, imageType=kind,
                                    media_body=MediaFileUpload(str(path), mimetype="image/png")).execute()
        print(f"Uploaded {kind}: {path.relative_to(BASE)}")

    for kind in ("icon", "featureGraphic", "wearScreenshots"):
        svc.edits().images().deleteall(packageName=PKG, editId=eid, language=LANG, imageType=kind).execute()
    upload("icon", IMAGES / "icon.png")
    upload("featureGraphic", IMAGES / "featureGraphic.png")
    for p in shots:
        upload("wearScreenshots", p)

    svc.edits().commit(packageName=PKG, editId=eid).execute()
    print("Edit committed")


if __name__ == "__main__":
    main()
