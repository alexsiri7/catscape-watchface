#!/usr/bin/env python3
"""Uploads the store listing (text, icon, feature graphic, Wear OS screenshots) from fastlane/metadata/android/.

Same approach as alexsiri7/un-reminder store-listing/upload_listing.py, with Wear OS screenshots instead of
phone/tablet ones. Replaces the listing for LISTING_LANGUAGE (default en-GB) in one edit and commits it.
The privacy policy URL, contact details, category and app content forms are not part of this API: set them
in Play Console.

Env: PLAY_SERVICE_ACCOUNT_JSON, LISTING_LANGUAGE, PACKAGE_NAME.
"""
import os
import pathlib
import re
import sys

from googleapiclient.http import MediaFileUpload

from _play_api import build_service, command_text, open_edit

PKG = os.environ.get("PACKAGE_NAME", "net.interstellarai.catscape")
LANG = os.environ.get("LISTING_LANGUAGE") or "en-GB"
# LANG becomes a path component, so anything but a plain BCP 47 tag could reach files outside the metadata folder.
if not re.fullmatch(r"[a-z]{2,3}(-[A-Za-z0-9]{2,8})*", LANG):
    sys.exit(f"LISTING_LANGUAGE {LANG!r} is not a language code like en-GB")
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
    if not shots:
        sys.exit(f"No Wear OS screenshots found matching {IMAGES / 'wearScreenshots' / '*.png'}")

    svc = build_service(os.environ["PLAY_SERVICE_ACCOUNT_JSON"])
    eid = open_edit(svc, PKG, f"Play says package {PKG} was not found: create the app in Play Console and do the "
                    "first upload by hand (README: Releasing to Google Play).")["id"]
    default = svc.edits().details().get(packageName=PKG, editId=eid).execute().get("defaultLanguage")
    print(command_text(f"Edit {eid}; app default language {default}; uploading listing for {LANG}"))
    if default != LANG:
        warning = f"The app's default language is {default}, not {LANG}; this adds or updates a {LANG} translation."
        print(f"::warning::{command_text(warning)}")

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
