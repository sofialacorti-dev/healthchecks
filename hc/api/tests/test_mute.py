from __future__ import annotations

from datetime import timedelta as td

from django.utils.timezone import now

from hc.api.models import Channel, Check, Flip
from hc.test import BaseTestCase


class MuteTestCase(BaseTestCase):
    def setUp(self) -> None:
        super().setUp()

        self.check = Check.objects.create(
            project=self.project, status="up", last_ping=now()
        )
        self.channel = Channel.objects.create(project=self.project, kind="email")
        self.channel.checks.add(self.check)
        self.url = f"/api/v3/checks/{self.check.code}/mute"

    def test_it_sets_muted_until(self) -> None:
        r = self.csrf_client.post(
            self.url,
            {"minutes": 30},
            content_type="application/json",
            HTTP_X_API_KEY="X" * 32,
        )
        self.assertEqual(r.status_code, 200)
        self.assertIn("muted_until", r.json())

        self.check.refresh_from_db()
        self.assertIsNotNone(self.check.muted_until)
        self.assertTrue(self.check.is_muted())

    def test_it_clears_muted_until_with_zero(self) -> None:
        self.check.muted_until = now() + td(minutes=30)
        self.check.save()

        r = self.csrf_client.post(
            self.url,
            {"minutes": 0},
            content_type="application/json",
            HTTP_X_API_KEY="X" * 32,
        )
        self.assertEqual(r.status_code, 200)
        self.assertNotIn("muted_until", r.json())

        self.check.refresh_from_db()
        self.assertIsNone(self.check.muted_until)
        self.assertFalse(self.check.is_muted())

    def test_it_rejects_invalid_minutes(self) -> None:
        for payload in ({"minutes": -5}, {"minutes": "abc"}, {"minutes": True}, {}):
            r = self.csrf_client.post(
                self.url,
                payload,
                content_type="application/json",
                HTTP_X_API_KEY="X" * 32,
            )
            self.assertEqual(r.status_code, 400)

    def test_it_validates_ownership(self) -> None:
        other = Check.objects.create(project=self.bobs_project, status="up")
        url = f"/api/v3/checks/{other.code}/mute"
        r = self.csrf_client.post(
            url,
            {"minutes": 15},
            content_type="application/json",
            HTTP_X_API_KEY="X" * 32,
        )
        self.assertEqual(r.status_code, 403)

    def test_flip_suppresses_channels_while_muted(self) -> None:
        self.check.muted_until = now() + td(minutes=15)
        self.check.save()

        flip = Flip.objects.create(
            owner=self.check,
            created=now(),
            old_status="up",
            new_status="down",
            reason="timeout",
        )
        self.assertEqual(flip.select_channels(), [])

    def test_flip_resumes_channels_after_mute_expires(self) -> None:
        self.check.muted_until = now() - td(minutes=1)
        self.check.save()

        flip = Flip.objects.create(
            owner=self.check,
            created=now(),
            old_status="up",
            new_status="down",
            reason="timeout",
        )
        self.assertEqual(flip.select_channels(), [self.channel])
