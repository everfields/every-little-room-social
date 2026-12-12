"""Where each room's views come from: YouTube search, the Shorts feed, outside. And the words people typed. Read-only.

    PYTHONPATH=engine python tools/youtube_sources.py state/        (social-sources.yml, once a day)

Writes `metrics/youtube-sources.csv` on the social-state branch: one snapshot (the latest read) of every published `room`
video: read_on, video, item, kind (source|term), name, views. Kept apart from engine/, which the launch-company skill
replaces on upgrade. Nothing here posts. everfields/every-little-room `scripts/rooms/rooms.mjs watch` reads the file.
"""

from __future__ import annotations

import csv
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from social.http import HttpError, Request, UrllibTransport, redact_text
from social.youtube import YouTubeDirect, access_token

API = "https://youtubeanalytics.googleapis.com/v2/reports"
HEAD = ["read_on", "video", "item", "kind", "name", "views"]


def main() -> int:
    state = Path(sys.argv[1])
    with (state / "posts.csv").open(encoding="utf-8", newline="") as fh:
        live = {r["remote_id"]: r for r in csv.DictReader(fh) if r["status"] == "published" and r["format"] == "room" and r["remote_id"]}
    if not live:
        print("no room published yet")
        return 0
    c = YouTubeDirect(UrllibTransport(), os.environ)
    auth = {"Authorization": f"Bearer {access_token(c)}"}
    today = datetime.now(timezone.utc).date().isoformat()
    rows, errors = [], 0
    for vid, r in live.items():
        for kind, dims, extra in (("source", "insightTrafficSourceType", ""), ("term", "insightTrafficSourceDetail", ";insightTrafficSourceType==YT_SEARCH")):
            try:
                rep = c.send(Request("GET", API, headers=auth, params={
                    "ids": "channel==MINE", "startDate": r["at"][:10], "endDate": today, "metrics": "views", "dimensions": dims,
                    "filters": f"video=={vid}{extra}", "sort": "-views", "maxResults": "15"})).json()
            except HttpError as e:
                errors += 1
                print(f"{vid} {kind}: {redact_text(str(e))[:200]}")
                continue
            rows += [[today, vid, r["id"], kind, str(name), int(n)] for name, n in rep.get("rows") or []]
    out = state / "metrics" / "youtube-sources.csv"
    if errors < 2 * len(live):  # a read that failed whole keeps the last snapshot
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open("w", encoding="utf-8", newline="") as fh:
            w = csv.writer(fh, lineterminator="\n")
            w.writerow(HEAD)
            w.writerows(rows)
    print(f"{len(live)} rooms, {len(rows)} rows, {errors} errors")
    return 1 if errors == 2 * len(live) else 0


if __name__ == "__main__":
    sys.exit(main())
