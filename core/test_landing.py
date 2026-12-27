"""
The public landing page: who sees it, and where its one button goes.

Run with: python manage.py test core.test_landing
"""

import re
import struct
from pathlib import Path

from django.conf import settings
from django.contrib.staticfiles import finders
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from config.settings import cache_landing_films
from gyms.tests import make_user

NUMBER, EMAIL = "98765 43210", "hello@example.com"


class WhoSeesItTests(TestCase):
    def test_logged_out_visitors_get_the_landing_page(self):
        response = self.client.get(reverse("core:home"))
        self.assertTemplateUsed(response, "core/landing.html")
        self.assertContains(response, reverse("accounts:login"))

    def test_logged_in_people_still_get_their_home(self):
        self.client.force_login(make_user("nobody@example.com"))
        self.assertTemplateNotUsed(self.client.get(reverse("core:home")), "core/landing.html")

    def test_nothing_can_be_posted_to_it(self):
        self.assertEqual(self.client.post(reverse("core:home")).status_code, 405)


class ButtonTests(TestCase):
    def page(self):
        return self.client.get(reverse("core:home"))

    @override_settings(LANDING_WHATSAPP=NUMBER, LANDING_EMAIL=EMAIL)
    def test_both_set_offers_a_choice(self):
        page = self.page()
        self.assertContains(page, 'class="go" popovertarget="ask"', count=2)
        # India's 91 is added, and the message is already started.
        self.assertContains(page, "https://wa.me/919876543210?text=Hi%2C%20I%27d%20like%20FitStrive")
        self.assertContains(page, "mailto:hello@example.com?subject=FitStrive%20for%20my%20gym&amp;body=Hi%2C")

    @override_settings(LANDING_WHATSAPP=NUMBER, LANDING_EMAIL="")
    def test_only_whatsapp_goes_straight_there(self):
        page = self.page()
        self.assertContains(page, 'href="https://wa.me/919876543210', count=2)
        self.assertNotContains(page, 'id="ask"')
        self.assertNotContains(page, "mailto:")

    @override_settings(LANDING_WHATSAPP="", LANDING_EMAIL=EMAIL)
    def test_only_email_goes_straight_there(self):
        page = self.page()
        self.assertContains(page, 'href="mailto:hello@example.com', count=2)
        self.assertNotContains(page, "wa.me")

    @override_settings(LANDING_WHATSAPP="", LANDING_EMAIL="")
    def test_neither_set_shows_no_dead_button(self):
        self.assertNotContains(self.page(), "Bring it to your gym")


class FileTests(TestCase):
    def test_every_file_the_page_names_exists(self):
        html = self.client.get(reverse("core:home")).content.decode()
        paths = set(re.findall(r"/static/(core/[\w./-]+\.\w+)", html))
        self.assertGreater(len(paths), 20)
        for path in paths:
            with self.subTest(path=path):
                self.assertIsNotNone(finders.find(path))

    def test_films_hold_every_frame_the_page_asks_for(self):
        html = self.client.get(reverse("core:home")).content.decode()
        reels = re.findall(
            r'data-film="(\w+)" data-frames="(\d+)" data-parts="(\d+)" data-frames-tall="(\d+)" data-parts-tall="(\d+)"', html
        )
        self.assertEqual(len(reels), 4)
        for name, frames, parts, tall_frames, tall_parts in reels:
            for film, n, p in ((name, frames, parts), (f"{name}-p", tall_frames, tall_parts)):
                with self.subTest(film=film):
                    found = []
                    for k in range(int(p)):
                        data = Path(finders.find(f"core/landing/film/{film}-{k}.bin")).read_bytes()
                        at = 0
                        while at < len(data):
                            number, size = struct.unpack_from(">HI", data, at)
                            self.assertEqual(data[at + 6 : at + 10], b"RIFF")  # a whole WebP starts here
                            found.append(number)
                            at += 6 + size
                    self.assertEqual(sorted(found), list(range(int(n))))


class CacheTests(SimpleTestCase):
    def test_only_films_are_cached_for_long(self):
        self.assertIs(settings.WHITENOISE_ADD_HEADERS_FUNCTION, cache_landing_films)
        film, css = {}, {}
        cache_landing_films(film, "", "/static/core/landing/film/climb-0.bin")
        cache_landing_films(css, "", "/static/core/app.css")
        self.assertIn("s-maxage", film["Cache-Control"])
        self.assertEqual(css, {})
