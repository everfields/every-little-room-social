"""The pipe's tests. Offline: every network answer is a stub. Run from engine/social: python -m unittest discover -s tests"""

from __future__ import annotations

import dataclasses
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, time, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from social import alarms as alarms_mod, batches, intake, metrics, pages, phash, publish, schedule, watch  # noqa: E402
from social.base import Media, PostSpec, Retryable  # noqa: E402
from social.buffer import BufferTikTok, BufferX  # noqa: E402
from social.config import ConfigError, load  # noqa: E402
from social.http import HttpResponse, RecordingTransport, Request, redact_text  # noqa: E402
from social.instagram import InstagramDirect  # noqa: E402
from social.queue import Item, items, ready, shape_problems  # noqa: E402
from social.state import FAILED, PENDING, PUBLISHED, RETRY, GuardState, PostLog, PostRow, iso  # noqa: E402
from social.tiktok import TikTokInbox  # noqa: E402
from social.x import XDirect, oauth1_header  # noqa: E402
from social.youtube import YouTubeDirect  # noqa: E402

UTC = timezone.utc
SHA = "a" * 64
BASE = {
    "company": "Test Co",
    "company_repo": "owner/test",
    "timezone": "America/New_York",
    "public_base_url": "https://owner.github.io/test-social",
    "networks": {
        "tiktok": {"route": "buffer", "slots": ["10:07", "13:07", "16:07", "19:07", "22:07"], "handle": "testco"},
        "instagram": {"route": "direct", "slots": ["12:07", "18:07"]},
        "youtube": {"route": "direct", "slots": ["11:07", "20:07"]},
    },
}


def et(y, m, d, h, mi=0) -> datetime:
    from zoneinfo import ZoneInfo

    return datetime(y, m, d, h, mi, tzinfo=ZoneInfo("America/New_York"))


class Repo:
    """A throwaway social repo."""

    def __init__(self, cfg: dict | None = None, env: dict | None = None):
        self.dir = Path(tempfile.mkdtemp(prefix="social-test-"))
        self.raw = json.loads(json.dumps(cfg or BASE))
        (self.dir / "social.json").write_text(json.dumps(self.raw), encoding="utf-8")
        self.env = {"SOCIAL_CRON": "live", "SOCIAL_LIVE_NETWORKS": "tiktok,instagram,youtube", **(env or {})}
        self.state = self.dir / "state"
        self.state.mkdir()
        self.out = self.dir / "out"

    @property
    def cfg(self):
        return load(self.dir, self.env)

    @property
    def log(self):
        return PostLog(self.state / "posts.csv")

    def add(self, network="tiktok", id_="post-001", **over) -> Item:
        data = {
            "id": id_, "network": network, "format": "hotlap", "batch": "2026-W46",
            "media": {"file": f"{id_}.mp4", "sha256": SHA, "kind": "video"},
            "caption": f"caption of {id_}", "title": f"title of {id_}", "language": "en",
            "ai": {"generated": False, "realistic": False},
            "intake": {"ok": True, "probe": {"width": 1080, "height": 1920, "duration_s": 15.0, "bytes": 2048}, "phash": []},
        }
        data.update(over)
        p = self.dir / "queue" / network / f"{id_}.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(data), encoding="utf-8")
        return Item(p, data)

    def close(self):
        shutil.rmtree(self.dir, ignore_errors=True)


class Stub:
    """A transport answering from a function; records every request."""

    def __init__(self, fn):
        self.fn = fn
        self.requests: list[Request] = []

    def send(self, req: Request, timeout: float = 60.0) -> HttpResponse:
        self.requests.append(req)
        return self.fn(req)


class TmpCase(unittest.TestCase):
    def setUp(self):
        self.r = Repo()
        self.addCleanup(self.r.close)


class TestConfig(TmpCase):
    def bad(self, **net):
        raw = json.loads(json.dumps(BASE))
        raw["networks"]["tiktok"].update(net)
        r = Repo(raw)
        self.addCleanup(r.close)
        with self.assertRaises(ConfigError) as c:
            r.cfg
        return str(c.exception)

    def test_loads(self):
        cfg = self.r.cfg
        self.assertEqual(cfg.networks["tiktok"].route, "buffer")
        self.assertTrue(cfg.is_live("tiktok"))

    def test_company_cannot_go_above_the_limits(self):
        self.assertIn("above the engine's limit", self.bad(max_24h=6))
        self.assertIn("below the engine's limit", self.bad(min_gap_minutes=60))
        self.assertIn("slots, the limit", self.bad(slots=["09:07", "11:07", "13:07", "15:07", "17:07", "19:07"]))

    def test_slots_off_the_hour_and_never_overnight(self):
        self.assertIn(":00 or :30", self.bad(slots=["10:00"]))
        self.assertIn("overnight", self.bad(slots=["03:07"]))

    def test_slots_keep_the_gap(self):
        self.assertIn("closer than", self.bad(slots=["10:07", "11:07"]))

    def test_tiktok_cannot_use_a_route_that_posts_privately(self):
        self.assertIn("route", self.bad(route="direct"))

    def test_the_warmup_cannot_be_shortened(self):
        raw = json.loads(json.dumps(BASE))
        raw["warmup"] = {"days": 1}
        r = Repo(raw)
        self.addCleanup(r.close)
        self.assertEqual(r.cfg.warmup_days, 14)

    def test_variables_override(self):
        r = Repo(env={"SOCIAL_ROUTE_INSTAGRAM": "buffer", "SOCIAL_SLOTS_TIKTOK": "off", "SOCIAL_CRON": "dry-run"})
        self.addCleanup(r.close)
        cfg = r.cfg
        self.assertEqual(cfg.networks["instagram"].route, "buffer")
        self.assertEqual(cfg.networks["tiktok"].slots, [])
        self.assertFalse(cfg.is_live("tiktok"))

    def test_auto_goes_live_network_by_network_as_credentials_arrive(self):
        r = Repo(env={"SOCIAL_LIVE_NETWORKS": "auto", "SOCIAL_READY_NETWORKS": "youtube  x"})
        self.addCleanup(r.close)
        cfg = r.cfg
        self.assertTrue(cfg.is_live("youtube"))    # its secrets exist: it does not wait for the others
        self.assertFalse(cfg.is_live("tiktok"))    # no credentials yet
        self.assertFalse(cfg.is_live("x"))         # ready, but not a network this company enabled
        r2 = Repo(env={"SOCIAL_LIVE_NETWORKS": "auto", "SOCIAL_READY_NETWORKS": "youtube", "SOCIAL_CRON": "dry-run"})
        self.addCleanup(r2.close)
        self.assertFalse(r2.cfg.is_live("youtube"))  # the master switch still decides


class TestBatches(TmpCase):
    NOW = datetime(2026, 11, 14, 12, 0, tzinfo=UTC)  # ISO week 2026-W46

    @staticmethod
    def issue(n: int, week: str, batch: dict, *, sha: str | None = None) -> dict:
        import base64, gzip, hashlib
        raw = json.dumps(batch).encode()
        meta = {"week": week, "sha": sha or hashlib.sha256(raw).hexdigest(), "posts": len(batch.get("posts", []))}
        body = f"The social batch.\n\n```cos-social-batch\n{base64.b64encode(gzip.compress(raw)).decode()}\n```\n\n<!-- cos-social-batch:{json.dumps(meta)} -->"
        return {"number": n, "body": body}

    def company(self, issues: list[dict]):
        def answer(req: Request) -> HttpResponse:
            self.assertEqual(req.headers["Authorization"], "Bearer tok")
            self.assertTrue(req.url.endswith("/repos/owner/test/issues"))
            self.assertEqual(req.params["labels"], "cos:social-batch")
            return HttpResponse.of_json(200, issues)

        return Stub(answer)

    def approve(self, fmt="answer", gate="owner/test#40"):
        d = self.r.dir / "formats" / fmt
        d.mkdir(parents=True, exist_ok=True)
        (d / "format.json").write_text(json.dumps({"gpu": False, "approved": gate}), encoding="utf-8")

    def pull(self, stub):
        return batches.pull(self.r.dir, "owner/test", {"COS_EVENT_TOKEN": "tok"}, stub, self.NOW)

    def test_a_new_batch_arrives_once(self):
        self.approve()
        batch = {"week": "2026-W47", "posts": [{"id": "a", "format": "answer"}]}
        stub = self.company([self.issue(7, "2026-W47", batch)])
        self.assertEqual(self.pull(stub)["new"], ["batches/2026-W47.json"])
        self.assertEqual(json.loads((self.r.dir / "batches" / "2026-W47.json").read_text(encoding="utf-8")), batch)
        again = self.pull(stub)
        self.assertEqual((again["new"], again["unchanged"]), ([], 1))

    def test_a_format_nobody_approved_never_rides_in(self):
        self.approve("answer")
        (self.r.dir / "formats" / "hotlap").mkdir(parents=True)
        (self.r.dir / "formats" / "hotlap" / "format.json").write_text('{"approved": null}', encoding="utf-8")
        batch = {"week": "2026-W47", "posts": [{"id": "a", "format": "answer"}, {"id": "b", "format": "hotlap"}]}
        report = self.pull(self.company([self.issue(7, "2026-W47", batch)]))
        self.assertEqual(report["new"], [])
        self.assertIn("hotlap", report["refused"][0]["why"][0])
        self.assertFalse((self.r.dir / "batches" / "2026-W47.json").exists())

    def test_past_weeks_are_ignored_and_a_tampered_issue_is_refused(self):
        self.approve()
        post = {"posts": [{"id": "a", "format": "answer"}]}
        report = self.pull(self.company([
            self.issue(5, "2026-W45", post), self.issue(6, "2026-W46", post), self.issue(8, "2026-W47", post, sha="0" * 64),
            {"number": 9, "body": "a person wrote this"}]))
        self.assertEqual(report["new"], ["batches/2026-W46.json"])
        self.assertEqual([r["file"] for r in report["refused"]], ["#8", "#9"])
        self.assertIn("checksum", report["refused"][0]["why"][0])

    def test_no_token_is_a_quiet_skip_only_while_the_pipe_is_off(self):
        self.assertIn("missing", batches.pull(self.r.dir, "owner/test", {}, Stub(lambda r: HttpResponse(500)), self.NOW)["skipped"])
        for cron in ("dry-run", "live"):
            with self.assertRaises(batches.MissingSetup) as c:
                batches.pull(self.r.dir, "owner/test", {}, Stub(lambda r: HttpResponse(500)), self.NOW, cron=cron)
            self.assertIn("COS_EVENT_TOKEN", str(c.exception))
        with self.assertRaises(batches.MissingSetup):
            batches.pull(self.r.dir, "", {"COS_EVENT_TOKEN": "tok"}, Stub(lambda r: HttpResponse(500)), self.NOW, cron="live")


class TestSchedule(TmpCase):
    def test_ramp(self):
        self.assertEqual(schedule.ramp(5, 0, 14, 1), 1)
        self.assertEqual(schedule.ramp(5, 7, 14, 1), 3)
        self.assertEqual(schedule.ramp(5, 14, 14, 1), 5)
        self.assertEqual(schedule.ramp(0, 3, 14, 1), 0)

    def test_posting_day_starts_when_the_quiet_hours_end(self):
        cfg = self.r.cfg
        self.assertEqual(schedule.posting_day(cfg, et(2026, 11, 13, 0, 30)).isoformat(), "2026-11-12")
        self.assertEqual(schedule.posting_day(cfg, et(2026, 11, 13, 9)).isoformat(), "2026-11-13")

    def test_jitter_is_seeded_and_off_the_round_minutes(self):
        cfg = self.r.cfg
        day = et(2026, 11, 12, 12).date()
        st = GuardState(self.r.state / "state.json", first_post={"tiktok": "2026-01-01"})
        a = schedule.day_slots(cfg, cfg.networks["tiktok"], day, st, et(2026, 11, 12, 12))
        b = schedule.day_slots(cfg, cfg.networks["tiktok"], day, st, et(2026, 11, 12, 12))
        self.assertEqual([s.opens for s in a], [s.opens for s in b])
        self.assertEqual(len(a), 5)
        for s in a:
            self.assertNotIn(s.opens.minute, (0, 30))
            self.assertLessEqual(s.opens - s.nominal, timedelta(minutes=40))

    def test_warmup_starts_at_one_post_a_day(self):
        cfg = self.r.cfg
        st = GuardState(self.r.state / "state.json")
        day = et(2026, 11, 12, 12).date()
        self.assertEqual(len(schedule.day_slots(cfg, cfg.networks["tiktok"], day, st, et(2026, 11, 12, 12))), 1)

    def test_brake_halves_the_posts(self):
        cfg = self.r.cfg
        now = et(2026, 11, 12, 12)
        st = GuardState(self.r.state / "state.json", first_post={"tiktok": "2026-01-01"})
        st.trip("tiktok", now, "limit", 72)
        self.assertEqual(len(schedule.day_slots(cfg, cfg.networks["tiktok"], now.date(), st, now)), 2)

    def seeded(self):
        return GuardState(self.r.state / "state.json", first_post={"tiktok": "2026-01-01", "instagram": "2026-01-01",
                                                                   "youtube": "2026-01-01"})

    def test_due_at_a_slot_and_not_in_quiet_hours(self):
        cfg, st = self.r.cfg, self.seeded()
        v = schedule.due(cfg, cfg.networks["tiktok"], et(2026, 11, 12, 11), self.r.log, st)
        self.assertTrue(v.due, v.reason)
        v = schedule.due(cfg, cfg.networks["tiktok"], et(2026, 11, 12, 3), self.r.log, st)
        self.assertEqual(v.reason, "quiet hours")

    def test_rolling_cap_and_gap(self):
        cfg, st = self.r.cfg, self.seeded()
        now = et(2026, 11, 12, 22, 50)
        for i in range(5):
            at = iso(now - timedelta(hours=3 * (i + 1)))
            self.r.log.append(PostRow(id=f"p{i}", network="tiktok", status=PENDING, at=at, slot=f"old{i}"))
            self.r.log.append(PostRow(id=f"p{i}", network="tiktok", status=PUBLISHED, at=at, slot=f"old{i}"))
        self.assertIn("in the last 24 h", schedule.due(cfg, cfg.networks["tiktok"], now, self.r.log, st).reason)

    def test_min_gap_holds_even_with_a_slot_open(self):
        cfg, st = self.r.cfg, self.seeded()
        now = et(2026, 11, 12, 13, 55)
        self.r.log.append(PostRow(id="p", network="tiktok", status=PENDING, at=iso(now - timedelta(minutes=30)), slot="x"))
        self.r.log.append(PostRow(id="p", network="tiktok", status=PUBLISHED, at=iso(now - timedelta(minutes=30)), slot="x"))
        self.assertIn("ago", schedule.due(cfg, cfg.networks["tiktok"], now, self.r.log, st).reason)

    def test_a_slot_fills_once(self):
        cfg, st = self.r.cfg, self.seeded()
        now = et(2026, 11, 12, 11)
        v = schedule.due(cfg, cfg.networks["tiktok"], now, self.r.log, st)
        self.r.log.append(PostRow(id="p", network="tiktok", status=PENDING, at=iso(et(2026, 11, 12, 8, 30)), slot=v.slot.key))
        self.r.log.append(PostRow(id="p", network="tiktok", status=PUBLISHED, at=iso(et(2026, 11, 12, 8, 30)), slot=v.slot.key))
        self.assertEqual(schedule.due(cfg, cfg.networks["tiktok"], now, self.r.log, st).reason, "no open slot")

    def test_a_post_without_an_outcome_blocks_the_network(self):
        cfg, st = self.r.cfg, self.seeded()
        self.r.log.append(PostRow(id="p", network="tiktok", status=PENDING, at=iso(et(2026, 11, 11, 10)), slot="x"))
        self.assertIn("without an outcome", schedule.due(cfg, cfg.networks["tiktok"], et(2026, 11, 12, 11), self.r.log, st).reason)

    def test_stopped_network_stays_stopped(self):
        cfg, st = self.r.cfg, self.seeded()
        st.stopped["tiktok"] = "account restricted"
        self.assertIn("stopped", schedule.due(cfg, cfg.networks["tiktok"], et(2026, 11, 12, 11), self.r.log, st).reason)

    def test_a_missed_slot_is_caught_within_its_window_only(self):
        cfg, st = self.r.cfg, self.seeded()
        self.assertTrue(schedule.due(cfg, cfg.networks["instagram"], et(2026, 11, 12, 14, 30), self.r.log, st).due)
        self.assertEqual(schedule.due(cfg, cfg.networks["instagram"], et(2026, 11, 12, 23, 45), self.r.log, st).reason,
                         "no open slot")


class TestLog(TmpCase):
    def test_retry_keeps_the_item_and_the_slot(self):
        log = self.r.log
        log.append(PostRow(id="a", network="tiktok", status=PENDING, slot="s1"))
        log.append(PostRow(id="a", network="tiktok", status=RETRY, slot="s1"))
        self.assertNotIn("a", log.used_ids())
        self.assertNotIn("s1", log.filled_slots("tiktok"))

    def test_failed_consumes_the_slot_and_the_item(self):
        log = self.r.log
        log.append(PostRow(id="a", network="tiktok", status=PENDING, slot="s1"))
        log.append(PostRow(id="a", network="tiktok", status=FAILED, slot="s1"))
        self.assertIn("a", log.used_ids())
        self.assertIn("s1", log.filled_slots("tiktok"))
        self.assertEqual(log.sent_times("tiktok"), [])


class TestAdapters(unittest.TestCase):
    def media(self, tmp: Path, url="https://x/m/a.mp4") -> Media:
        f = tmp / "a.mp4"
        f.write_bytes(b"\0" * 1000)
        return Media(f, duration_s=15.0, public_url=url, cover_s=2.0)

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def recording(self, cls, env=None):
        a = cls(None, {**cls.placeholder_env(), **(env or {})}, sleep=lambda s: None)
        a.transport = RecordingTransport(a.dry_run_responder)
        return a

    def test_buffer_tiktok_shares_now_by_url(self):
        a = self.recording(BufferTikTok, {"BUFFER_CHANNEL_TIKTOK": "ch1"})
        res = a.post(self.media(self.tmp), PostSpec(caption="hello"))
        body = a.transport.requests[0].json["variables"]["input"]
        self.assertEqual(body["mode"], "shareNow")
        self.assertEqual(body["assets"][0]["video"]["url"], "https://x/m/a.mp4")
        self.assertTrue(res.url.startswith("https://tiktok.dry.run"))
        self.assertNotIn("metadata", body)

    def test_buffer_tiktok_labels_ai_made_video(self):
        a = self.recording(BufferTikTok, {"BUFFER_CHANNEL_TIKTOK": "ch1"})
        a.post(self.media(self.tmp), PostSpec(caption="hello", ai_generated=True))
        body = a.transport.requests[0].json["variables"]["input"]
        self.assertEqual(body["metadata"], {"tiktok": {"isAiGenerated": True}})

    def test_buffer_still_sending_is_handed_not_published(self):
        cls = BufferTikTok
        a = cls(None, {**cls.placeholder_env(), "BUFFER_CHANNEL_TIKTOK": "c"}, sleep=lambda s: None)

        def slow(q):
            if "createPost" in q.json["query"]:
                return HttpResponse.of_json(200, {"data": {"createPost": {"__typename": "PostActionSuccess", "post": {"id": "b9", "status": "sending"}}}})
            return HttpResponse.of_json(200, {"data": {"post": {"id": "b9", "status": "sending", "externalLink": None}}})

        a.transport = Stub(slow)
        self.assertEqual(a.post(self.media(self.tmp), PostSpec(caption="c")).state, "handed")

    def test_buffer_needs_a_public_url(self):
        a = self.recording(BufferTikTok, {"BUFFER_CHANNEL_TIKTOK": "ch1"})
        with self.assertRaises(Exception):
            a.post(self.media(self.tmp, url=""), PostSpec(caption="x"))

    def test_instagram_flags_realistic_ai_only(self):
        a = self.recording(InstagramDirect)
        a.post(self.media(self.tmp), PostSpec(caption="c", ai_generated=True, ai_realistic=True))
        self.assertEqual(a.transport.requests[0].params["is_ai_generated"], "true")
        b = self.recording(InstagramDirect)
        b.post(self.media(self.tmp), PostSpec(caption="c", ai_generated=True, ai_realistic=False))
        self.assertNotIn("is_ai_generated", b.transport.requests[0].params)

    def test_instagram_trial_reel(self):
        a = self.recording(InstagramDirect)
        a.post(self.media(self.tmp), PostSpec(caption="c", trial=True))
        p = a.transport.requests[0].params
        self.assertEqual(p["share_to_feed"], "false")
        self.assertIn("graduation_strategy", p["trial_params"])

    def test_plan_redacts_the_token(self):
        a = self.recording(InstagramDirect)
        a.post(self.media(self.tmp), PostSpec(caption="c"))
        self.assertNotIn("DRY_RUN_INSTAGRAM_ACCESS_TOKEN", json.dumps(a.transport.plan()))

    def test_youtube_uploads_with_the_disclosure(self):
        a = self.recording(YouTubeDirect)
        res = a.post(self.media(self.tmp), PostSpec(caption="c", title="A title", ai_generated=True, ai_realistic=True))
        init = next(r for r in a.transport.requests if r.params and r.params.get("uploadType") == "resumable")
        self.assertTrue(init.json["status"]["containsSyntheticMedia"])
        self.assertEqual(init.json["status"]["privacyStatus"], "public")
        self.assertEqual(res.url, "https://www.youtube.com/shorts/dryRunVid01")

    def test_youtube_synthetic_media_option(self):
        a = self.recording(YouTubeDirect)
        a.post(self.media(self.tmp), PostSpec(caption="c", title="t", options={"synthetic_media": True}))
        b = self.recording(YouTubeDirect)
        b.post(self.media(self.tmp), PostSpec(caption="c", title="t"))
        flag = lambda x: next(r for r in x.transport.requests if r.params and r.params.get("uploadType") == "resumable") \
            .json["status"]["containsSyntheticMedia"]  # noqa: E731
        self.assertEqual((flag(a), flag(b)), (True, False))

    def test_youtube_needs_a_title(self):
        a = self.recording(YouTubeDirect)
        with self.assertRaises(Exception):
            a.post(self.media(self.tmp), PostSpec())

    def test_youtube_long_form(self):
        long = dataclasses.replace(self.media(self.tmp), duration_s=300.0)
        with self.assertRaises(Exception):  # without the option a 300 s file is refused: nothing changes for Shorts
            self.recording(YouTubeDirect).post(long, PostSpec(caption="c", title="t"))
        res = self.recording(YouTubeDirect).post(long, PostSpec(caption="c", title="t", options={"long_form": True}))
        self.assertEqual(res.url, "https://www.youtube.com/watch?v=dryRunVid01")
        with self.assertRaises(Exception):
            self.recording(YouTubeDirect).post(dataclasses.replace(long, duration_s=901.0),
                                               PostSpec(caption="c", title="t", options={"long_form": True}))

    def test_tiktok_inbox_is_a_draft(self):
        a = self.recording(TikTokInbox)
        self.assertEqual(a.post(self.media(self.tmp), PostSpec(caption="c")).state, "drafted")

    def test_x_signature_is_stable(self):
        keys = {"X_API_KEY": "k", "X_API_KEY_SECRET": "s", "X_ACCESS_TOKEN": "t", "X_ACCESS_TOKEN_SECRET": "ts"}
        h = oauth1_header("POST", "https://api.x.com/2/tweets", keys, nonce="n", timestamp="1")
        self.assertIn('oauth_signature="', h)
        self.assertEqual(h, oauth1_header("POST", "https://api.x.com/2/tweets", keys, nonce="n", timestamp="1"))

    def test_x_text_needs_text(self):
        a = self.recording(XDirect)
        with self.assertRaises(Exception):
            a.post(Media(Path(""), kind="text"), PostSpec())

    def test_buffer_x_posts_text(self):
        a = self.recording(BufferX, {"BUFFER_CHANNEL_X": "c"})
        a.post(Media(Path(""), kind="text"), PostSpec(caption="hello"))
        self.assertEqual(a.transport.requests[0].json["variables"]["input"]["assets"], [])

    def test_redact_text(self):
        self.assertEqual(redact_text("token ya29.abcdefghijklmnopqrstuvwxyz"), "token [redacted]")


class TestIntakeRules(TmpCase):
    GOOD = {"width": 1080, "height": 1920, "duration_s": 20.0, "video_codec": "h264", "pix_fmt": "yuv420p", "fps": 30.0,
            "audio_codec": "aac", "bytes": 5_000_000}

    def rules(self):
        return self.r.cfg.intake

    def test_good_media(self):
        self.assertEqual(intake.media_problems(self.GOOD, "tiktok", self.rules()), ([], []))

    def test_bad_media(self):
        for change, needle in (({"width": 1920, "height": 1080}, "aspect"), ({"duration_s": 200.0}, "length"),
                               ({"video_codec": "vp9"}, "codec"), ({"pix_fmt": "yuv444p"}, "pixel"),
                               ({"bytes": 200_000_000}, "MB"), ({"audio_codec": "mp3"}, "audio")):
            e, _ = intake.media_problems({**self.GOOD, **change}, "tiktok", self.rules())
            self.assertTrue(any(needle in x for x in e), (change, e))

    def test_long_form_youtube_only(self):
        big = {**self.GOOD, "duration_s": 300.0, "bytes": 200_000_000}
        self.assertEqual(intake.media_problems(big, "youtube", self.rules(), "video", True), ([], []))
        e, _ = intake.media_problems(big, "youtube", self.rules())
        self.assertTrue(any("length" in x for x in e) and any("MB" in x for x in e), e)
        e, _ = intake.media_problems(big, "tiktok", self.rules(), "video", True)  # only YouTube takes it
        self.assertTrue(any("length" in x for x in e), e)
        e, _ = intake.media_problems({**big, "duration_s": 901.0}, "youtube", self.rules(), "video", True)
        self.assertTrue(any("length" in x for x in e), e)
        e, _ = intake.media_problems({**big, "width": 1920, "height": 1080}, "youtube", self.rules(), "video", True)
        self.assertTrue(any("aspect" in x for x in e), e)  # every other check stays

    def test_silent_is_a_warning(self):
        e, w = intake.media_problems({**self.GOOD, "audio_codec": ""}, "tiktok", self.rules())
        self.assertEqual(e, [])
        self.assertTrue(w)

    def item(self, **over):
        return Item(Path("x.json"), {"id": "a", "network": over.pop("network", "tiktok"), **over})

    def test_captions(self):
        rules = self.rules()
        self.assertEqual(intake.caption_problems(self.item(caption="a fine caption"), [], rules), [])
        self.assertTrue(intake.caption_problems(self.item(caption="part 3 of the series"), [], rules))
        self.assertTrue(intake.caption_problems(self.item(caption="watch #12 now"), [], rules))
        self.assertTrue(intake.caption_problems(self.item(caption="3/10 in the list"), [], rules))
        self.assertTrue(intake.caption_problems(self.item(caption="#a #b #c #d"), [], rules))
        self.assertTrue(intake.caption_problems(self.item(caption="the same words"), ["The same, words!"], rules))

    def test_youtube_needs_a_title(self):
        self.assertTrue(intake.caption_problems(self.item(network="youtube", caption="c"), [], self.rules()))
        self.assertEqual(intake.caption_problems(self.item(network="youtube", caption="c", title="A title"), [], self.rules()), [])

    def test_shape(self):
        self.assertTrue(shape_problems({"id": "x"}))
        good = {"id": "abc", "network": "tiktok", "media": {"file": "a.mp4", "sha256": SHA}, "format": "f", "caption": "",
                "ai": {"generated": False}}
        self.assertEqual(shape_problems(good, "tiktok"), [])
        self.assertTrue(shape_problems(good, "youtube"))


class TestPhash(unittest.TestCase):
    def test_dhash_detects_order(self):
        rising = bytes(range(72))
        self.assertEqual(phash.dhash(rising), 0)
        falling = bytes(range(72, 0, -1))
        self.assertEqual(phash.dhash(falling), 2 ** 64 - 1)

    def test_distance(self):
        self.assertEqual(phash.distance(["0" * 16], ["0" * 16]), 0)
        self.assertEqual(phash.distance(["f" * 16], ["0" * 16]), 64)
        self.assertEqual(phash.distance([], ["0" * 16]), 64)
        self.assertEqual(phash.nearest(["0" * 16], {"a": ["f" * 16], "b": ["0" * 16]}), ("b", 0.0))


def answers(req: Request, *, buffer_status="sent", ig=None, pages_ok=True) -> HttpResponse:
    if req.method == "HEAD":
        return HttpResponse(200 if pages_ok else 404)
    if "api.buffer.com" in req.url:
        q = req.json["query"]
        if "createPost" in q:
            return HttpResponse.of_json(200, {"data": {"createPost": {
                "__typename": "PostActionSuccess", "post": {"id": "b1", "status": buffer_status, "externalLink": "https://www.tiktok.com/@x/video/1"}}}})
        return HttpResponse.of_json(200, {"data": {}})
    return HttpResponse.of_json(404, {})


class TestPublishRun(TmpCase):
    def seed(self):
        st = GuardState(self.r.state / "state.json", first_post={n: "2026-01-01" for n in ("tiktok", "instagram", "youtube")})
        st.save()

    def go(self, transport=None, live=True, now=None, env=None):
        return publish.run(self.r.dir, self.r.state, self.r.cfg, {**self.r.env, "BUFFER_API_KEY": "k",
                                                                   "BUFFER_CHANNEL_TIKTOK": "c", **(env or {})},
                           now=now or et(2026, 11, 12, 11), live=live, out=self.r.out, only="tiktok", transport=transport,
                           wait=False, sleep=lambda s: None)

    def test_dry_run_sends_nothing_and_keeps_the_real_log_clean(self):
        self.seed()
        self.r.add()
        res = self.go(live=False)
        self.assertEqual(res[0].action, "dry-run")
        self.assertFalse(self.r.log.path.exists())
        self.assertTrue((self.r.out / "plan-tiktok.json").is_file())
        self.assertTrue((self.r.out / "dry-posts.csv").is_file())
        # it never reads as a publish: no made-up link, no `published`, anywhere a person or a loop reads
        run = (self.r.out / "run.json").read_text(encoding="utf-8")
        self.assertEqual((res[0].url, json.loads(run)[0]["url"]), ("", ""))
        self.assertNotIn("published", run)
        self.assertNotIn("dry.run", run)
        rows = PostLog(self.r.out / "dry-posts.csv").rows()
        self.assertEqual([r["status"] for r in rows], [PENDING, "dry-run"])
        self.assertEqual(rows[-1]["url"], "")

    def test_a_network_not_approved_stays_a_dry_run(self):
        self.seed()
        self.r.add()
        self.r.env["SOCIAL_LIVE_NETWORKS"] = "youtube"
        stub = Stub(lambda q: answers(q))
        res = self.go(stub)
        # in a live run a network that is not live is skipped, never rehearsed into the real log (its queue item, slot
        # and day's count stay unused: Intelligence Pick's TikTok, 2026-11-23 to 11-25)
        self.assertEqual(res[0].action, "skipped")
        self.assertEqual(stub.requests, [])
        self.assertFalse(any(r["network"] == "tiktok" for r in self.r.log.rows()))

    def test_live_post_writes_pending_first(self):
        self.seed()
        self.r.add()
        statuses = []
        real = PostLog.append

        def spy(log, row):
            statuses.append(row.status)
            real(log, row)

        PostLog.append = spy
        self.addCleanup(lambda: setattr(PostLog, "append", real))
        res = self.go(Stub(lambda q: answers(q)))
        self.assertEqual(res[0].action, "posted")
        self.assertEqual(statuses, [PENDING, PUBLISHED])
        self.assertEqual(GuardState.load(self.r.state / "state.json").first_post["tiktok"], "2026-01-01")

    def run_with_checkpoint(self, checkpoint, stub):
        return publish.run(self.r.dir, self.r.state, self.r.cfg, {**self.r.env, "BUFFER_API_KEY": "k", "BUFFER_CHANNEL_TIKTOK": "c"},
                           now=et(2026, 11, 12, 11), live=True, out=self.r.out, only="tiktok", transport=stub, wait=False,
                           sleep=lambda s: None, checkpoint=checkpoint)

    def test_the_pending_row_is_saved_before_the_call(self):
        self.seed()
        self.r.add()
        seen = {}
        stub = Stub(lambda q: answers(q))

        def checkpoint():
            seen["rows"] = [r["status"] for r in self.r.log.rows()]
            seen["api_calls"] = len([q for q in stub.requests if "api.buffer.com" in q.url and "createPost" in q.json["query"]])

        self.assertEqual(self.run_with_checkpoint(checkpoint, stub)[0].action, "posted")
        self.assertEqual(seen, {"rows": [PENDING], "api_calls": 0})

    def test_nothing_is_sent_when_the_pending_row_cannot_be_saved(self):
        self.seed()
        self.r.add()
        stub = Stub(lambda q: answers(q))

        def checkpoint():
            raise Retryable("no push")

        self.assertEqual(self.run_with_checkpoint(checkpoint, stub)[0].action, "retry")
        self.assertFalse(any("api.buffer.com" in q.url for q in stub.requests))
        self.assertNotIn("post-001", self.r.log.used_ids())

    def test_a_rejection_with_no_reason_raises_the_alarm_at_once(self):
        self.seed()
        self.r.add()
        self.r.env["COS_EVENT_TOKEN"] = "tok"

        def fn(q):
            if q.method == "HEAD":
                return HttpResponse(200)
            if "api.github.com" in q.url:
                return HttpResponse(204)
            return HttpResponse.of_json(200, {"data": {"createPost": {"__typename": "PostActionSuccess", "post": {
                "id": "b1", "status": "error", "error": {"message": None}}}}})

        stub = Stub(fn)
        self.assertEqual(self.go(stub, env={"COS_EVENT_TOKEN": "tok"})[0].action, "failed")
        sent = [q.json["client_payload"]["key"] for q in stub.requests if "api.github.com" in q.url]
        self.assertIn("rejected-tiktok", sent)

    def test_pages_not_serving_is_a_retry(self):
        self.seed()
        self.r.add()
        res = self.go(Stub(lambda q: answers(q, pages_ok=False)))
        self.assertEqual(res[0].action, "retry")
        self.assertNotIn("post-001", self.r.log.used_ids())

    def failing(self, message: str):
        self.seed()
        self.r.add()

        def fn(q):
            if q.method == "HEAD":
                return HttpResponse(200)
            if "api.github.com" in q.url:
                return HttpResponse(204)
            return HttpResponse.of_json(200, {"errors": [{"message": message}]})

        self.r.env["COS_EVENT_TOKEN"] = "tok"
        stub = Stub(fn)
        return self.go(stub, env={"COS_EVENT_TOKEN": "tok"}), stub

    def test_a_limit_error_trips_the_brake(self):
        res, stub = self.failing("429 too many requests")
        self.assertEqual(res[0].action, "failed")
        st = GuardState.load(self.r.state / "state.json")
        self.assertTrue(st.braked("tiktok", et(2026, 11, 12, 12)))
        self.assertTrue(any("api.github.com" in q.url for q in stub.requests))

    def test_a_restricted_account_stops_the_network(self):
        self.failing("this account has been suspended")
        st = GuardState.load(self.r.state / "state.json")
        self.assertIn("tiktok", st.stopped)

    def test_a_failure_uses_one_item_and_one_slot_only(self):
        res, _ = self.failing("something odd")
        self.r.add(id_="post-002")
        again = self.go(Stub(lambda q: answers(q)))
        self.assertEqual(again[0].action, "skipped")
        self.assertNotIn("post-002", self.r.log.used_ids())

    def test_secrets_missing_never_posts(self):
        self.seed()
        self.r.add(network="youtube")
        res = publish.run(self.r.dir, self.r.state, self.r.cfg, {**self.r.env, "COS_EVENT_TOKEN": "t"},
                          now=et(2026, 11, 12, 11, 50), live=True, out=self.r.out, only="youtube",
                          transport=Stub(lambda q: HttpResponse(204)), wait=False)
        self.assertEqual(res[0].action, "skipped")
        self.assertIn("missing", res[0].detail)

    def test_a_network_set_to_synthetic_media_declares_it_on_youtube(self):
        raw = json.loads(json.dumps(BASE))
        raw["networks"]["youtube"]["synthetic_media"] = True
        (self.r.dir / "social.json").write_text(json.dumps(raw), encoding="utf-8")
        self.seed()
        self.r.add(network="youtube", ai={"generated": False, "realistic": False})  # what `answer` reports
        res = publish.run(self.r.dir, self.r.state, self.r.cfg, self.r.env, now=et(2026, 11, 12, 11, 50), live=False,
                          out=self.r.out, only="youtube", wait=False)
        self.assertEqual(res[0].action, "dry-run")
        plan = json.loads((self.r.out / "plan-youtube.json").read_text(encoding="utf-8"))
        self.assertIn('"containsSyntheticMedia": true', json.dumps(plan))

    def test_empty_queue_goes_quiet(self):
        self.seed()
        self.assertIn("empty", self.go(Stub(lambda q: answers(q)))[0].detail)

    def test_a_crash_mid_post_blocks_a_repost(self):
        self.seed()
        self.r.add()

        def boom(q):
            if q.method == "HEAD":
                return HttpResponse(200)
            raise SystemExit("the runner died")

        with self.assertRaises(SystemExit):
            self.go(Stub(boom))
        self.assertEqual([r["status"] for r in self.r.log.rows()], [PENDING])
        self.r.add(id_="post-002")
        v = self.go(Stub(lambda q: answers(q)))
        self.assertIn("without an outcome", v[0].detail)

    def test_earliest_is_respected(self):
        self.seed()
        self.r.add(earliest="2026-12-01T00:00:00Z")
        self.assertIn("empty", self.go(Stub(lambda q: answers(q)))[0].detail)
        self.assertEqual(ready(self.r.dir, "tiktok", set(), et(2026, 12, 2, 12))[0].id, "post-001")

    def test_a_post_past_its_latest_is_never_posted_and_is_archived(self):
        self.seed()
        self.r.add(id_="black-friday", earliest="2026-11-01T00:00:00Z", latest="2026-11-10T00:00:00Z")
        self.r.add(id_="evergreen")
        self.assertEqual({i.id for i in ready(self.r.dir, "tiktok", set(), et(2026, 11, 9, 12))}, {"black-friday", "evergreen"})
        res = self.go(Stub(lambda q: answers(q)))
        self.assertEqual(res[0].item, "evergreen")
        self.assertEqual(intake.runway(self.r.dir, self.r.cfg, set(), et(2026, 11, 12, 11))["tiktok"]["posts"], 1)
        r = subprocess.run([sys.executable, "-m", "social", "--root", str(self.r.dir), "archive"], capture_output=True,
                           text=True, cwd=Path(__file__).resolve().parents[1], env={**os.environ, **self.r.env})
        self.assertEqual(r.returncode, 0, r.stderr)
        gone = self.r.dir / "archive" / "tiktok" / "black-friday.json"
        self.assertTrue(gone.is_file())
        self.assertIn("passed unposted", json.loads(gone.read_text(encoding="utf-8"))["stale"])
        posted = self.r.dir / "archive" / "tiktok" / "evergreen.json"  # posted 2026-11-12: over a week ago by now
        self.assertNotIn("stale", json.loads(posted.read_text(encoding="utf-8")))

    def test_latest_is_checked(self):
        good = {"id": "abc", "network": "tiktok", "media": {"file": "a.mp4", "sha256": SHA}, "format": "f", "caption": "",
                "ai": {"generated": False}}
        self.assertEqual(shape_problems({**good, "latest": "2026-11-28T05:00:00Z"}, "tiktok"), [])
        self.assertTrue(shape_problems({**good, "latest": "soon"}, "tiktok"))
        self.assertTrue(shape_problems({**good, "earliest": "2026-11-28T00:00:00Z", "latest": "2026-11-27T00:00:00Z"}, "tiktok"))

    def test_unchecked_item_is_never_posted(self):
        self.seed()
        self.r.add(intake={"ok": False})
        self.assertIn("empty", self.go(Stub(lambda q: answers(q)))[0].detail)


class TestAlarms(TmpCase):
    def make(self, live=True, now=None):
        st = GuardState(self.r.state / "state.json")
        stub = Stub(lambda q: HttpResponse(204))
        return alarms_mod.Alarms(st, {"COS_EVENT_TOKEN": "t", "GITHUB_REPOSITORY": "o/s"}, live=live, company_repo="o/c",
                                 transport=stub, now=now or et(2026, 11, 12, 12)), stub, st

    def test_dispatch_payload(self):
        a, stub, _ = self.make()
        a.raise_("brake-tiktok", "title", "body", "high")
        q = stub.requests[0]
        self.assertTrue(q.url.endswith("/repos/o/c/dispatches"))
        self.assertEqual(q.json["event_type"], "cos-event")
        self.assertEqual(q.json["client_payload"]["type"], "social-alarm")
        self.assertEqual(q.json["client_payload"]["key"], "brake-tiktok")

    def test_not_resent_within_a_day(self):
        a, stub, st = self.make()
        a.raise_("k", "t", "b")
        a.raise_("k", "t", "b")
        self.assertEqual(len(stub.requests), 1)
        b, stub2, _ = self.make(now=et(2026, 11, 13, 13))
        b.state = st
        b.raise_("k", "t", "b")
        self.assertEqual(len(stub2.requests), 1)

    def test_clear_only_when_open(self):
        a, stub, _ = self.make()
        a.clear("k", "n")
        self.assertEqual(stub.requests, [])
        a.raise_("k", "t", "b")
        a.clear("k", "n")
        self.assertEqual(stub.requests[-1].json["client_payload"]["type"], "social-clear")

    def test_a_dry_run_only_records(self):
        a, stub, st = self.make(live=False)
        a.raise_("k", "t", "b")
        self.assertEqual(stub.requests, [])
        self.assertTrue(a.sent[0]["dry_run"])
        self.assertEqual(st.alarms, {})


class TestAlarmIssues(TmpCase):
    """A company without the Company OS: alarms become GitHub issues."""

    def make(self, env, issues=None):
        issues = issues if issues is not None else []

        def fn(q):
            if q.method == "GET":
                return HttpResponse.of_json(200, [i for i in issues if i["state"] == "open"])
            if q.method == "POST" and q.url.endswith("/issues"):
                issues.append({"number": len(issues) + 1, "body": q.json["body"], "state": "open", "repo": q.url})
                return HttpResponse.of_json(201, issues[-1])
            if q.method == "PATCH":
                issues[int(q.url.rsplit("/", 1)[1]) - 1]["state"] = "closed"
                return HttpResponse.of_json(200, {})
            return HttpResponse.of_json(201, {})

        stub = Stub(fn)
        st = GuardState(self.r.state / "state.json")
        a = alarms_mod.Alarms(st, env, live=True, company_repo="o/c", transport=stub, now=et(2026, 11, 12, 12),
                              mode="issues", issues_repo="o/company")
        return a, stub, issues

    def test_opens_once_and_closes_when_cleared(self):
        a, stub, issues = self.make({"COS_EVENT_TOKEN": "t", "GITHUB_REPOSITORY": "o/s"})
        a.raise_("runway-tiktok", "tiktok: 2 days left", "body")
        a.state.alarms.clear()
        a.raise_("runway-tiktok", "tiktok: 2 days left", "body")
        self.assertEqual(len(issues), 1)
        self.assertIn("/repos/o/company/issues", issues[0]["repo"])
        a.clear("runway-tiktok", "10 days")
        self.assertEqual(issues[0]["state"], "closed")
        self.assertEqual(a.errors, [])

    def test_without_a_token_the_alarm_lands_in_the_social_repo(self):
        a, stub, issues = self.make({"GITHUB_TOKEN": "g", "GITHUB_REPOSITORY": "o/social"})
        a.raise_("heartbeat", "the PC sent no heartbeat", "body")
        self.assertIn("/repos/o/social/issues", issues[0]["repo"])
        self.assertEqual(stub.requests[-1].json["labels"], ["social:alarm"])

    def test_a_company_os_label_and_marker(self):
        a, stub, issues = self.make({"COS_EVENT_TOKEN": "t", "GITHUB_REPOSITORY": "o/s"})
        a.label = "cos:alarm"
        a.raise_("brake-tiktok", "tiktok: the brake tripped", "body")
        self.assertEqual(stub.requests[-1].json["labels"], ["cos:alarm"])
        self.assertIn("<!-- cos-alarm:social:brake-tiktok -->", issues[0]["body"])
        self.assertTrue(stub.requests[-1].json["title"].startswith("[alarm] "))

    def test_from_config_reads_the_mode(self):
        raw = json.loads(json.dumps(BASE))
        raw["alarms"] = {"mode": "issues", "repo": "o/company"}
        r = Repo(raw)
        self.addCleanup(r.close)
        a = alarms_mod.Alarms.from_config(r.cfg, GuardState(r.state / "s.json"), {}, live=False, now=et(2026, 11, 12, 12))
        self.assertEqual((a.mode, a.issues_repo), ("issues", "o/company"))


class TestWatch(TmpCase):
    def test_runway_and_heartbeat(self):
        st = GuardState(self.r.state / "state.json")
        a = alarms_mod.Alarms(st, {"COS_EVENT_TOKEN": "t"}, live=True, company_repo="o/c",
                              transport=Stub(lambda q: HttpResponse(204)), now=et(2026, 11, 12, 12))
        rep = watch.check(self.r.dir, self.r.state, self.r.cfg, a, et(2026, 11, 12, 12))
        keys = {x["key"] for x in a.sent}
        self.assertIn("runway-tiktok", keys)
        self.assertIn("heartbeat", keys)
        self.assertEqual(rep["runway"]["tiktok"]["days"], 0)

    def test_a_full_runway_and_fresh_heartbeat_clear(self):
        for i in range(30):
            self.r.add(id_=f"t-{i:03d}")
            self.r.add(network="instagram", id_=f"i-{i:03d}")
            self.r.add(network="youtube", id_=f"y-{i:03d}")
        hb = self.r.dir / "pc"
        hb.mkdir()
        (hb / "heartbeat.json").write_text(json.dumps({"at": iso(et(2026, 11, 12, 3))}), encoding="utf-8")
        st = GuardState(self.r.state / "state.json")
        st.alarms["runway-tiktok"] = {"title": "x", "sent_at": iso(et(2026, 11, 10, 3)), "cleared": False}
        a = alarms_mod.Alarms(st, {"COS_EVENT_TOKEN": "t"}, live=True, company_repo="o/c",
                              transport=Stub(lambda q: HttpResponse(204)), now=et(2026, 11, 12, 12))
        watch.check(self.r.dir, self.r.state, self.r.cfg, a, et(2026, 11, 12, 12))
        self.assertEqual([x["type"] for x in a.sent], ["social-clear"])

    def _old_heartbeat(self, week: str, waiting_h: float | None = None):
        for i in range(30):
            self.r.add(id_=f"t-{i:03d}")
            self.r.add(network="instagram", id_=f"i-{i:03d}")
            self.r.add(network="youtube", id_=f"y-{i:03d}")
        hb = self.r.dir / "pc"
        hb.mkdir()
        (hb / "heartbeat.json").write_text(json.dumps({"at": iso(et(2026, 11, 8, 3)), "week": week}), encoding="utf-8")
        b = self.r.dir / "batches"
        b.mkdir(exist_ok=True)
        for w in ("2026-W46", "2026-W47"):
            (b / f"{w}.json").write_text("{}", encoding="utf-8")
        st = GuardState(self.r.state / "state.json")
        if waiting_h is not None:  # an earlier check saw the batch and saved it
            st.waiting_since["2026-W47"] = iso(et(2026, 11, 12, 12) - timedelta(hours=waiting_h))
            st.save()
            st = GuardState.load(st.path)
        a = alarms_mod.Alarms(st, {"COS_EVENT_TOKEN": "t"}, live=True, company_repo="o/c",
                              transport=Stub(lambda q: HttpResponse(204)), now=et(2026, 11, 12, 12))
        rep = watch.check(self.r.dir, self.r.state, self.r.cfg, a, et(2026, 11, 12, 12))
        return rep, {x["key"] for x in a.sent}

    def test_an_old_heartbeat_with_every_batch_rendered_is_quiet(self):
        rep, keys = self._old_heartbeat("2026-W47")
        self.assertNotIn("heartbeat", keys)
        self.assertEqual(rep["unrendered"], [])

    def test_an_old_heartbeat_with_a_batch_waiting_alarms(self):
        rep, keys = self._old_heartbeat("2026-W46", waiting_h=37)
        self.assertIn("heartbeat", keys)
        self.assertEqual(rep["unrendered"], ["2026-W47"])

    def test_a_batch_that_just_landed_after_a_quiet_spell_does_not_alarm(self):
        rep, keys = self._old_heartbeat("2026-W46")
        self.assertNotIn("heartbeat", keys)
        self.assertEqual(rep["unrendered"], ["2026-W47"])

    def test_a_batch_inside_its_render_time_does_not_alarm(self):
        _, keys = self._old_heartbeat("2026-W46", waiting_h=35)
        self.assertNotIn("heartbeat", keys)

    def _alarms(self, now):
        return alarms_mod.Alarms(GuardState(self.r.state / "state.json"), {"COS_EVENT_TOKEN": "t"}, live=True,
                                 company_repo="o/c", transport=Stub(lambda q: HttpResponse(204)), now=now)

    def _row(self, network, id_, at, status="published", url="https://x/y", remote="r1"):
        self.r.log.append(PostRow(id=id_, network=network, status=status, at=iso(at), url=url, remote_id=remote))

    def test_an_enabled_network_that_is_not_live_alarms(self):
        # Intelligence Pick, 2026-11-25: BUFFER_API_KEY was stored empty, so TikTok never entered the live set and
        # stayed in dry run for five days with no alarm.
        self.r.env.update({"SOCIAL_LIVE_NETWORKS": "auto", "SOCIAL_READY_NETWORKS": "youtube"})
        now = et(2026, 11, 25, 12)
        a = self._alarms(now)
        rep = watch.check(self.r.dir, self.r.state, self.r.cfg, a, now)
        keys = {x["key"] for x in a.sent}
        self.assertIn("not-ready-tiktok", keys)
        self.assertNotIn("not-ready-youtube", keys)
        self.assertIn("tiktok", rep["not_ready"])

    def test_silent_network_alarms_and_a_dry_post_is_not_a_post(self):
        now = et(2026, 11, 25, 12)
        self._row("youtube", "y1", now - timedelta(days=8))
        self._row("tiktok", "t1", now - timedelta(days=9), url="https://tiktok.dry.run/p/dry", remote="dry-post")
        self._row("instagram", "i1", now - timedelta(days=1))
        a = self._alarms(now)
        rep = watch.check(self.r.dir, self.r.state, self.r.cfg, a, now)
        keys = {x["key"] for x in a.sent}
        self.assertIn("silent-youtube", keys)
        self.assertIn("silent-tiktok", keys)  # its only row is a rehearsal: never posted, counted from that row
        self.assertNotIn("silent-instagram", keys)
        self.assertEqual(rep["last_post"]["tiktok"], "")

    def test_an_outside_feed_gone_quiet_or_unreadable_alarms(self):
        self.r.raw["outside"] = {"pinterest": {"feed": "https://example.test/feed.rss"}}
        (self.r.dir / "social.json").write_text(json.dumps(self.r.raw), encoding="utf-8")
        now = datetime(2026, 11, 25, 12, tzinfo=timezone.utc)

        def rss(day):
            return (f"<rss><channel><item><pubDate>{day} Nov 2026 11:05:41 GMT</pubDate></item>"
                    f"<item><pubDate>14 Nov 2026 11:05:41 GMT</pubDate></item></channel></rss>").encode()

        st = GuardState(self.r.state / "state.json")  # one state across runs: the failed-read count is kept in it

        def keys(fetch):
            a = alarms_mod.Alarms(st, {"COS_EVENT_TOKEN": "t"}, live=True, company_repo="o/c",
                                  transport=Stub(lambda q: HttpResponse(204)), now=now)
            watch.check(self.r.dir, self.r.state, self.r.cfg, a, now, fetch=fetch)
            return {x["key"] for x in a.sent if x["type"] == "social-alarm"}

        self.assertNotIn("silent-pinterest", keys(lambda u: rss("Wed, 25")))
        self.assertIn("silent-pinterest", keys(lambda u: rss("Sun, 15")))

        def down(u):
            raise OSError("403")

        # One failed read is not an alarm (Pinterest's RSS flapped for every account, 2026-12-16); the third in a row is,
        # and a good read resets the count.
        self.assertNotIn("unread-pinterest", keys(down))
        self.assertNotIn("unread-pinterest", keys(down))
        self.assertNotIn("unread-pinterest", keys(lambda u: rss("Wed, 25")))
        self.assertNotIn("unread-pinterest", keys(down))
        self.assertNotIn("unread-pinterest", keys(down))
        self.assertIn("unread-pinterest", keys(down))

    def test_dry_run_raises_no_runway_alarm(self):
        r = Repo(env={"SOCIAL_CRON": "dry-run"})
        self.addCleanup(r.close)
        a = alarms_mod.Alarms(GuardState(r.state / "state.json"), {}, live=False, company_repo="o/c", now=et(2026, 11, 12, 12))
        watch.check(r.dir, r.state, r.cfg, a, et(2026, 11, 12, 12))
        self.assertEqual(a.sent, [])


class TestMetrics(TmpCase):
    def posted(self, network, rid, id_, fmt="hotlap", at=None):
        at = iso(at or et(2026, 11, 1, 12))
        self.r.log.append(PostRow(id=id_, network=network, status=PENDING, at=at, format=fmt, route="direct"))
        self.r.log.append(PostRow(id=id_, network=network, status=PUBLISHED, at=at, format=fmt, route="direct", remote_id=rid,
                                  url=f"https://{network}/{rid}"))

    def test_youtube_numbers_and_a_blank_for_a_hidden_like_count(self):
        self.posted("youtube", "v1", "a")

        def fn(q):
            if "oauth2" in q.url:
                return HttpResponse.of_json(200, {"access_token": "t"})
            if q.url.endswith("/videos"):
                return HttpResponse.of_json(200, {"items": [{"id": "v1", "statistics": {"viewCount": "120"}, "status": {"uploadStatus": "processed"}}]})
            if "youtubeanalytics" in q.url:
                return HttpResponse.of_json(200, {"columnHeaders": [{"name": n} for n in ("video", "views", "averageViewDuration", "shares", "subscribersGained")],
                                                  "rows": [["v1", 120, 9.5, 3, 2]]})
            return HttpResponse.of_json(200, {"items": [{"statistics": {"subscriberCount": "40"}}]})

        env = {"YOUTUBE_CLIENT_ID": "i", "YOUTUBE_CLIENT_SECRET": "s", "YOUTUBE_REFRESH_TOKEN": "r"}
        col = metrics.collect(self.r.state, self.r.cfg, env, now=et(2026, 11, 12, 12), live=True, transport=Stub(fn))
        p = col.posts[0]
        self.assertEqual((p.views, p.likes, p.avg_view_s, p.follows), (120, None, 9.5, 2))
        metrics.write(self.r.state, col, et(2026, 11, 12, 12))
        row = metrics.read_csv(self.r.state / "metrics" / "posts.csv")[0]
        self.assertEqual(row["likes"], "")
        self.assertEqual(row["views"], "120")

    def test_a_live_network_is_asked_before_its_first_post(self):
        asked = []

        def fn(q):
            asked.append(q.url)
            if "oauth2" in q.url:
                return HttpResponse.of_json(200, {"access_token": "t"})
            return HttpResponse.of_json(200, {"items": [{"statistics": {"subscriberCount": "3"}}]})

        env = {"YOUTUBE_CLIENT_ID": "i", "YOUTUBE_CLIENT_SECRET": "s", "YOUTUBE_REFRESH_TOKEN": "r"}
        col = metrics.collect(self.r.state, self.r.cfg, env, now=et(2026, 11, 12, 12), live=True, transport=Stub(fn))
        self.assertEqual([(a["network"], a["followers"]) for a in col.accounts if a["network"] == "youtube"], [("youtube", 3)])
        self.assertTrue(any("oauth2" in u for u in asked))

        def dead(q):  # the token died: the run says so, three hours later at most, not at the first failed post
            return HttpResponse.of_json(400, {"error": "invalid_grant"}) if "oauth2" in q.url else HttpResponse.of_json(200, {})

        col = metrics.collect(self.r.state, self.r.cfg, env, now=et(2026, 11, 12, 12), live=True, transport=Stub(dead))
        self.assertTrue(any(p.startswith("youtube:") for p in col.problems), col.problems)

    def test_a_removed_video_is_caught(self):
        self.posted("youtube", "v1", "a")

        def fn(q):
            if "oauth2" in q.url:
                return HttpResponse.of_json(200, {"access_token": "t"})
            if q.url.endswith("/videos"):
                return HttpResponse.of_json(200, {"items": []})
            if "youtubeanalytics" in q.url:
                return HttpResponse.of_json(200, {})
            return HttpResponse.of_json(200, {"items": [{"statistics": {"subscriberCount": "40"}}]})

        env = {"YOUTUBE_CLIENT_ID": "i", "YOUTUBE_CLIENT_SECRET": "s", "YOUTUBE_REFRESH_TOKEN": "r", "COS_EVENT_TOKEN": "t"}
        now = et(2026, 11, 12, 12)
        col = metrics.collect(self.r.state, self.r.cfg, env, now=now, live=True, transport=Stub(fn))
        self.assertEqual(col.removed[0][:2], ("youtube", "v1"))
        st = GuardState.load(self.r.state / "state.json")
        a = alarms_mod.Alarms(st, env, live=True, company_repo="o/c", transport=Stub(lambda q: HttpResponse(204)), now=now)
        metrics.react(self.r.state, self.r.cfg, col, a, now)
        self.assertEqual(self.r.log.latest()[("a", "youtube")]["status"], "removed")
        self.assertEqual(a.sent[0]["key"], "removed-youtube-v1")

    def test_a_video_marked_made_for_kids_raises_an_alarm(self):
        self.posted("youtube", "v1", "a")
        self.posted("youtube", "v2", "b")

        def fn(q):
            if "oauth2" in q.url:
                return HttpResponse.of_json(200, {"access_token": "t"})
            if q.url.endswith("/videos"):
                return HttpResponse.of_json(200, {"items": [
                    {"id": "v1", "statistics": {"viewCount": "9"}, "status": {"uploadStatus": "processed", "madeForKids": True}},
                    {"id": "v2", "statistics": {"viewCount": "9"}, "status": {"uploadStatus": "processed", "madeForKids": False}}]})
            if "youtubeanalytics" in q.url:
                return HttpResponse.of_json(200, {})
            return HttpResponse.of_json(200, {"items": [{"statistics": {"subscriberCount": "40"}}]})

        env = {"YOUTUBE_CLIENT_ID": "i", "YOUTUBE_CLIENT_SECRET": "s", "YOUTUBE_REFRESH_TOKEN": "r", "COS_EVENT_TOKEN": "t"}
        now = et(2026, 11, 12, 12)
        col = metrics.collect(self.r.state, self.r.cfg, env, now=now, live=True, transport=Stub(fn))
        self.assertEqual(col.kids, [("youtube", "v1")])
        self.assertEqual(len(col.posts), 2)
        st = GuardState.load(self.r.state / "state.json")
        a = alarms_mod.Alarms(st, env, live=True, company_repo="o/c", transport=Stub(lambda q: HttpResponse(204)), now=now)
        metrics.react(self.r.state, self.r.cfg, col, a, now)
        self.assertEqual([x["key"] for x in a.sent], ["kids-youtube-v1"])
        self.assertEqual(a.sent[0]["severity"], "high")

    def test_an_analytics_error_twice_in_a_row_is_a_problem(self):
        self.posted("youtube", "v1", "a")
        analytics_ok = {"v": False}

        def fn(q):
            if "oauth2" in q.url:
                return HttpResponse.of_json(200, {"access_token": "t"})
            if q.url.endswith("/videos"):
                return HttpResponse.of_json(200, {"items": [{"id": "v1", "statistics": {"viewCount": "9"}, "status": {"uploadStatus": "processed"}}]})
            if "youtubeanalytics" in q.url:
                return HttpResponse.of_json(200, {}) if analytics_ok["v"] else \
                    HttpResponse.of_json(403, {"error": {"message": "YouTube Analytics API has not been used in project"}})
            return HttpResponse.of_json(200, {"items": [{"statistics": {"subscriberCount": "40"}}]})

        env = {"YOUTUBE_CLIENT_ID": "i", "YOUTUBE_CLIENT_SECRET": "s", "YOUTUBE_REFRESH_TOKEN": "r"}
        go = lambda: metrics.collect(self.r.state, self.r.cfg, env, now=et(2026, 11, 12, 12), live=True, transport=Stub(fn))  # noqa: E731
        first = go()
        self.assertEqual(first.problems, [])
        self.assertTrue(any(n.startswith("youtube analytics") for n in first.notes))
        second = go()
        self.assertTrue(any(p.startswith("youtube analytics") and "2 runs" in p for p in second.problems), second.problems)
        analytics_ok["v"] = True
        self.assertEqual(go().problems, [])
        analytics_ok["v"] = False
        self.assertEqual(go().problems, [])  # the streak restarted

    def test_instagram_insights(self):
        self.posted("instagram", "m1", "a")

        def fn(q):
            if q.url.endswith("/insights"):
                return HttpResponse.of_json(200, {"data": [{"name": "views", "values": [{"value": 50}]}, {"name": "saved", "values": [{"value": 4}]}]})
            return HttpResponse.of_json(200, {"followers_count": 7})

        col = metrics.collect(self.r.state, self.r.cfg, {"INSTAGRAM_ACCESS_TOKEN": "t"}, now=et(2026, 11, 12, 12), live=True, transport=Stub(fn))
        self.assertEqual((col.posts[0].views, col.posts[0].saves, col.posts[0].likes), (50, 4, None))
        self.assertEqual(col.accounts[0]["followers"], 7)

    def test_a_live_network_with_no_numbers_turns_red(self):
        self.posted("instagram", "m1", "a")

        def fn(q):
            return HttpResponse.of_json(500, {})

        col = metrics.collect(self.r.state, self.r.cfg, {"INSTAGRAM_ACCESS_TOKEN": "t"}, now=et(2026, 11, 12, 12), live=True, transport=Stub(fn))
        self.assertTrue(col.problems)

    def test_buffer_zeroes_are_not_numbers(self):
        rows = {"tiktok": [{"remote_id": "b1", "id": "a", "format": "f", "posted_at": "x", "url": ""},
                           {"remote_id": "b2", "id": "b", "format": "f", "posted_at": "x", "url": ""}]}
        col = metrics.Collection()
        nodes = [{"id": "b1", "channelService": "tiktok", "externalLink": "u1", "metricsUpdatedAt": "t",
                  "metrics": [{"type": "views", "value": 0}, {"type": "likes", "value": 0}]},
                 {"id": "b2", "channelService": "tiktok", "externalLink": "u2", "metricsUpdatedAt": "t",
                  "metrics": [{"type": "views", "value": 40}]}]
        links = metrics.collect_buffer(nodes, rows, col)
        self.assertEqual([p.remote_id for p in col.posts], ["b2"])
        self.assertEqual(links, {"b1": "u1", "b2": "u2"})

    def test_tiktok_page_parsers(self):
        page = '<script id="__UNIVERSAL_DATA_FOR_REHYDRATION__" type="application/json">' + json.dumps(
            {"__DEFAULT_SCOPE__": {"webapp.video-detail": {"itemInfo": {"itemStruct": {"id": "9", "stats": {"playCount": 7, "diggCount": 1}}}}}}) + "</script>"
        self.assertEqual(metrics.tiktok_video(page, "9")["views"], 7)
        self.assertIsNone(metrics.tiktok_video(page, "8"))

    def board(self, per_format):
        rows = []
        for fmt, views in per_format.items():
            for i, v in enumerate(views):
                rows.append({"network": "tiktok", "remote_id": f"{fmt}{i}", "views": str(v), "format": fmt, "posted_at": f"2026-11-{i + 1:02d}"})
        return metrics.scoreboard(rows)["networks"]["tiktok"]

    def test_handed_posts_are_reconciled_with_the_network_link(self):
        for rid, id_ in (("b1", "a"), ("b2", "b"), ("b3", "c")):
            at = iso(et(2026, 11, 12, 10))
            self.r.log.append(PostRow(id=id_, network="tiktok", status=PENDING, at=at, route="buffer"))
            self.r.log.append(PostRow(id=id_, network="tiktok", status="handed", at=at, route="buffer", remote_id=rid, url=f"buffer:{rid}"))
        answers_ = {"b1": {"status": "sent", "externalLink": "https://www.tiktok.com/@x/video/5"},
                    "b2": {"status": "error", "error": {"message": "video too short"}}, "b3": {"status": "sending"}}

        def fn(q):
            if "api.buffer.com" in q.url and "PostStatus" in q.json["query"]:
                return HttpResponse.of_json(200, {"data": {"post": {"id": q.json["variables"]["id"], **answers_[q.json["variables"]["id"]]}}})
            return HttpResponse.of_json(200, {"data": {"account": {"organizations": [{"id": "o"}]}, "posts": {"edges": [], "pageInfo": {"hasNextPage": False}}}})

        col = metrics.collect(self.r.state, self.r.cfg, {"BUFFER_API_KEY": "k"}, now=et(2026, 11, 13, 12), live=True, transport=Stub(fn))
        latest = self.r.log.latest()
        self.assertEqual(latest[("a", "tiktok")]["status"], "published")
        self.assertEqual(latest[("a", "tiktok")]["url"], "https://www.tiktok.com/@x/video/5")
        self.assertEqual(latest[("b", "tiktok")]["status"], "failed")
        self.assertEqual(latest[("c", "tiktok")]["status"], "handed")
        self.assertTrue(any("still with Buffer" in p for p in col.problems))

    def test_scoreboard_kills_a_flat_format_after_ten(self):
        b = self.board({"flat": [100] * 10, "good": [100, 120, 150, 130, 110, 100, 90, 160, 170, 900]})
        self.assertEqual(b["formats"]["flat"]["state"], "kill")
        self.assertEqual(b["formats"]["good"]["state"], "double")

    def test_scoreboard_stays_trial_before_ten(self):
        self.assertEqual(self.board({"new": [100, 110]})["formats"]["new"]["state"], "trial")

    def test_blank_views_do_not_count(self):
        rows = [{"network": "tiktok", "remote_id": "a", "views": "", "format": "f", "posted_at": "1"},
                {"network": "tiktok", "remote_id": "b", "views": "10", "format": "f", "posted_at": "2"}]
        b = metrics.scoreboard(rows)["networks"]["tiktok"]
        self.assertEqual((b["posts_with_numbers"], b["floor"]), (1, 10))

    def test_reach_halving_trips_the_brake_and_a_breakout_wakes_the_loops(self):
        now = et(2026, 11, 30, 12)
        col = metrics.Collection()
        for i in range(20):
            col.posts.append(metrics.PostNumbers("tiktok", f"r{i}", f"u{i}", f"i{i}", "f", f"2026-11-{i + 1:02d}", views=1000))
        for i in range(5):
            col.posts.append(metrics.PostNumbers("tiktok", f"s{i}", f"u{i}", f"j{i}", "f", f"2026-11-{21 + i:02d}", views=200))
        metrics.write(self.r.state, col, now)
        st = GuardState.load(self.r.state / "state.json")
        a = alarms_mod.Alarms(st, {"COS_EVENT_TOKEN": "t"}, live=True, company_repo="o/c", transport=Stub(lambda q: HttpResponse(204)), now=now)
        metrics.react(self.r.state, self.r.cfg, metrics.Collection(), a, now)
        self.assertTrue(st.braked("tiktok", now))
        rows = [metrics.asdict(metrics.PostNumbers("tiktok", "z", "u", "k", "f", "2026-11-29", views=90000))]
        metrics.append_csv(self.r.state / "metrics" / "posts.csv", metrics.POST_FIELDS, [{"ts_utc": iso(now), **r} for r in rows])
        metrics.react(self.r.state, self.r.cfg, metrics.Collection(), a, now)
        self.assertTrue(any(x["type"] == "metric-social-breakout" for x in a.sent))
        before = len(a.sent)
        metrics.react(self.r.state, self.r.cfg, metrics.Collection(), a, now)
        self.assertEqual(len([x for x in a.sent[before:] if x["type"] == "metric-social-breakout"]), 0)


    def test_young_posts_do_not_trip_the_reach_brake_and_a_young_trip_is_lifted(self):
        # Intelligence Pick, 2026-12-15, #559: three posts 3-9 h old (106-226 views) against day-old posts (~650)
        # tripped the brake and halved the posts for 72 h.
        now = et(2026, 12, 15, 18)
        col = metrics.Collection()
        for i in range(22):
            at = iso(now - timedelta(days=30 - i))
            col.posts.append(metrics.PostNumbers("tiktok", f"r{i}", f"u{i}", f"i{i}", "f", at, views=650))
        for i, h in enumerate((9, 6, 3)):
            col.posts.append(metrics.PostNumbers("tiktok", f"y{i}", f"v{i}", f"k{i}", "f", iso(now - timedelta(hours=h)),
                                                 views=150))
        metrics.write(self.r.state, col, now)
        st = GuardState.load(self.r.state / "state.json")
        st.trip("tiktok", now - timedelta(hours=1), "reach fell from a median of 626.5 to 226", 72)
        st.alarms["brake-tiktok"] = {"at": iso(now)}
        a = alarms_mod.Alarms(st, {"COS_EVENT_TOKEN": "t"}, live=True, company_repo="o/c", transport=Stub(lambda q: HttpResponse(204)), now=now)
        metrics.react(self.r.state, self.r.cfg, metrics.Collection(), a, now)
        self.assertFalse(st.braked("tiktok", now))
        self.assertTrue(any(x["type"] == "social-clear" and x["key"] == "brake-tiktok" for x in a.sent))
        self.assertFalse(any(x.get("key") == "brake-tiktok" and x["type"] != "social-clear" for x in a.sent))
        # A brake from a limit error is not lifted by the reach reading.
        st.trip("tiktok", now, "limit error: 429", 72)
        metrics.react(self.r.state, self.r.cfg, metrics.Collection(), a, now)
        self.assertTrue(st.braked("tiktok", now))

class TestPages(TmpCase):
    def test_runway_keeps_unposted_and_recent(self):
        now = et(2026, 11, 12, 12)
        src = self.r.dir / "src"
        src.mkdir()
        for name in ("new", "recent", "old"):
            self.r.add(id_=name)
            (src / f"{name}.mp4").write_bytes(b"x" * 10)
        for name, at in (("recent", now - timedelta(hours=5)), ("old", now - timedelta(days=4))):
            self.r.log.append(PostRow(id=name, network="tiktok", status=PENDING, at=iso(at)))
            self.r.log.append(PostRow(id=name, network="tiktok", status=PUBLISHED, at=iso(at)))
        rep = pages.build(self.r.dir, self.r.state, self.r.dir / "site", lambda f: src / f, now)
        self.assertEqual(rep["files"], 2)
        self.assertFalse((self.r.dir / "site" / "m" / "old.mp4").exists())


FFMPEG = phash.tool("ffmpeg")
FFPROBE = phash.tool("ffprobe")


@unittest.skipUnless(FFMPEG and FFPROBE, "needs ffmpeg and ffprobe (SOCIAL_FFMPEG / SOCIAL_FFPROBE or on PATH)")
class TestIntakeEndToEnd(TmpCase):
    def clip(self, name: str, source: str = "testsrc2", size="1080x1920", extra=()) -> Path:
        out = self.r.dir / "media" / name
        out.parent.mkdir(exist_ok=True)
        subprocess.run([FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", f"{source}=size={size}:rate=30:duration=4",
                        "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo", "-t", "4", *extra, "-c:v", "libx264",
                        "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(out)], check=True, capture_output=True)
        return out

    def enqueue(self, path: Path, id_: str, **over):
        self.r.add(id_=id_, media={"file": path.name, "sha256": intake.sha256(path), "kind": "video"}, intake=None, **over)

    def fetch(self, name: str) -> Path:
        return self.r.dir / "media" / name

    def run_intake(self):
        return intake.check(self.r.dir, self.r.cfg, self.fetch, et(2026, 11, 12, 12))

    def test_accepts_a_good_clip_and_records_the_hash(self):
        self.enqueue(self.clip("a.mp4"), "a-001", caption="first caption")
        rep = self.run_intake()
        self.assertEqual(rep.accepted, ["tiktok/a-001"])
        item = items(self.r.dir)[0]
        self.assertTrue(item.checked)
        self.assertEqual(len(item.data["intake"]["phash"]), 5)

    def test_quarantines_a_landscape_clip(self):
        self.enqueue(self.clip("wide.mp4", size="1920x1080"), "w-001", caption="wide")
        rep = self.run_intake()
        self.assertIn("tiktok/w-001", rep.quarantined)
        self.assertTrue((self.r.dir / "quarantine" / "tiktok" / "w-001.json").is_file())
        self.assertEqual(items(self.r.dir), [])

    def test_catches_a_near_duplicate_with_a_new_border(self):
        self.enqueue(self.clip("a.mp4"), "a-001", caption="first caption")
        self.assertTrue(self.run_intake().accepted)
        self.enqueue(self.clip("b.mp4", extra=("-vf", "drawbox=x=0:y=0:w=iw:h=20:color=black@0.2:t=fill")), "b-002", caption="another caption")
        rep = self.run_intake()
        self.assertIn("tiktok/b-002", rep.quarantined)
        self.assertIn("near-duplicate", rep.quarantined["tiktok/b-002"][0])

    def test_passes_different_content(self):
        self.enqueue(self.clip("a.mp4"), "a-001", caption="first caption")
        self.run_intake()
        self.enqueue(self.clip("c.mp4", source="smptebars"), "c-003", caption="another caption")
        self.assertEqual(self.run_intake().accepted, ["tiktok/c-003"])

    def test_same_clip_may_go_to_another_network(self):
        p = self.clip("a.mp4")
        self.enqueue(p, "a-001", caption="caption one")
        self.r.add(network="youtube", id_="a-yt", media={"file": p.name, "sha256": intake.sha256(p), "kind": "video"},
                   intake=None, caption="caption two", title="a title")
        self.assertEqual(sorted(self.run_intake().accepted), ["tiktok/a-001", "youtube/a-yt"])

    def test_refuses_an_unmarked_ai_file(self):
        self.enqueue(self.clip("a.mp4"), "a-001", caption="c", ai={"generated": True, "realistic": False})
        rep = self.run_intake()
        self.assertIn("C2PA", rep.quarantined["tiktok/a-001"][0])

    def test_refuses_a_file_that_is_not_the_one_rendered(self):
        p = self.clip("a.mp4")
        self.r.add(id_="a-001", media={"file": p.name, "sha256": SHA, "kind": "video"}, intake=None)
        self.assertIn("sha256", self.run_intake().quarantined["tiktok/a-001"][0])


NODE = shutil.which("node")
FRAMES = Path(__file__).resolve().parents[1] / "templates" / "formats" / "answer" / "frames.mjs"


@unittest.skipUnless(NODE and os.name == "posix", "needs node and a POSIX shell")
class TestAnswerFrames(TmpCase):
    def test_a_chrome_that_dies_at_start_is_retried_once_and_its_error_kept(self):
        fake = self.r.dir / "chrome"
        fake.write_text("#!/bin/sh\necho 'boom: cannot open shared memory' >&2\nexit 3\n", encoding="utf-8")
        fake.chmod(0o755)
        spec = self.r.dir / "spec.json"
        spec.write_text(json.dumps({"scenes": []}), encoding="utf-8")
        r = subprocess.run([NODE, str(FRAMES), "--spec", str(spec), "--font", str(spec), "--out", str(self.r.dir / "frames"),
                            "--chrome", str(fake)], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertIn("retrying once", r.stderr)
        self.assertIn("exited: 3", r.stderr)
        self.assertIn("boom: cannot open shared memory", r.stderr)


class TestCli(TmpCase):
    def cli(self, *args, env=None):
        return subprocess.run([sys.executable, "-m", "social", "--root", str(self.r.dir), *args], capture_output=True, text=True,
                              cwd=Path(__file__).resolve().parents[1], env={**os.environ, **self.r.env, **(env or {})})

    def test_validate(self):
        r = self.cli("validate")
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_batches_without_a_token_fails_when_switched_on(self):
        r = self.cli("batches", env={"COS_EVENT_TOKEN": ""})
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("COS_EVENT_TOKEN", r.stdout)
        self.assertEqual(self.cli("batches", env={"COS_EVENT_TOKEN": "", "SOCIAL_CRON": "off"}).returncode, 0)

    def test_alarm_from_a_job_with_no_state(self):
        r = self.cli("alarm", "render", "--title", "social-render failed", "--body", "run x", "--severity", "high",
                     env={"SOCIAL_CRON": "dry-run"})
        self.assertEqual(r.returncode, 1, r.stderr)  # switched on in a dry run, it tries to send: no token here, so red
        self.assertIn("alarm not sent", r.stderr)
        sent = json.loads(r.stdout)["sent"]
        self.assertEqual((sent[0]["type"], sent[0]["key"], sent[0]["severity"]), ("social-alarm", "render", "high"))
        off = self.cli("alarm", "render", "--clear", env={"SOCIAL_CRON": "off"})
        self.assertEqual(off.returncode, 0, off.stderr)
        self.assertEqual(json.loads(off.stdout)["sent"][0]["type"], "social-clear")
        self.assertEqual(self.cli("alarm", "Bad Key").returncode, 2)

    def test_validate_catches_a_bad_row(self):
        self.r.add(id_="x")
        r = self.cli("validate")
        self.assertEqual(r.returncode, 1)

    def test_resolve_settles_a_post_with_no_outcome(self):
        self.r.log.append(PostRow(id="p", network="tiktok", status=PENDING, at=iso(et(2026, 11, 12, 10)), slot="s"))
        r = self.cli("resolve", "tiktok", "p", "--url", "https://www.tiktok.com/@x/video/1")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.r.log.latest()[("p", "tiktok")]["status"], PUBLISHED)
        self.assertEqual(self.r.log.unresolved(), [])

    def test_resume(self):
        st = GuardState(self.r.state / "state.json", stopped={"tiktok": "suspended"})
        st.save()
        self.assertEqual(self.cli("resume", "tiktok", "--reason", "Carlos checked").returncode, 0)
        self.assertEqual(GuardState.load(self.r.state / "state.json").stopped, {})


if __name__ == "__main__":
    unittest.main()
