#!/usr/bin/env python3
"""Accessibility and page-size guards for every page type (#47), on the same
offline fixture site as test_ui.py.

Usage: uv run python test_ui_audit.py

Accessibility: axe-core (vendored in test_vendor/, test-only, never deployed)
scans each page in both themes. Problems listed in a11y_baseline.json are
known; anything else fails. axe can't judge text over gradients or overlapping
layers and reports it as incomplete, so contrast there is not checked. After fixing problems, or accepting a new one on
purpose, rewrite the file with ACE_A11Y_UPDATE=1 and review its diff.

Size: each page type has a limit on its HTML and on everything it loads from
the site itself. Outside requests (map tiles, NHC) are not counted.
"""
import hashlib
import json
import os
import unittest
import urllib.parse

from playwright.sync_api import expect

import test_ui
from test_ui import UITestCase, setUpModule, tearDownModule  # noqa: F401 (unittest runs both)

HERE = os.path.dirname(os.path.abspath(__file__))
AXE = os.path.join(HERE, 'test_vendor', 'axe-core-4.14.1', 'axe.min.js')
AXE_SHA256 = '29348999450cdf2849a8e70b7912fc2da85a849da39c0d0d5394f51d4a9ed95c'
BASELINE = os.path.join(HERE, 'a11y_baseline.json')
UPDATE = os.environ.get('ACE_A11Y_UPDATE') == '1'

# page type: (path, map that has to finish drawing first)
PAGES = {
    'dashboard': ('index.html', 'active'),
    'history': ('history.html', None),
    'records': ('records.html', None),
    'what-is-ace': ('what-is-ace.html', None),
    'api': ('api.html', None),
    'storm-active': ('storm/simon-2026.html', 'simon'),
    'storm-finished': ('storm/ana-1991.html', 'ana'),
}
# Content that only shows after a click or a hash, scanned for accessibility.
STATES = {
    **PAGES,
    'dashboard-pacific': ('index.html#pacific', 'active'),
    'dashboard-track-open': ('index.html#storm-row-fay', 'fay'),
    'history-year-open': ('history.html#atlantic&year=2025', None),
}
# What must be visible, so a state that stopped opening can't pass by hiding its content.
OPENED = {
    'dashboard-pacific': '#pacific',
    'dashboard-track-open': '#trpanel-fay',
    'history-year-open': '#yrpanel-atlantic-yr-2025',
}

# (HTML bytes, all same-origin bytes including the HTML). Set from the sizes
# measured on 2026-12-13 (in the comments): the HTML may grow 10-16%, and the
# total by about the same number of bytes, so a new library or image can't hide inside
# the big map files. Raise a limit on purpose, with the reason in the commit.
# The fixture has few storms per season, so live pages are bigger than these.
LIMITS = {
    'dashboard': (155_000, 1_696_000),      # 140,382 / 1,680,907
    'history': (239_000, 273_000),          # 216,672 / 250,084
    'records': (14_000, 48_000),            # 12,092 / 45,504
    'what-is-ace': (16_000, 50_000),        # 13,906 / 47,318
    'api': (18_000, 52_000),                # 15,612 / 49,024
    'storm-active': (36_000, 1_369_000),    # 32,668 / 1,364,671
    'storm-finished': (34_000, 1_366_000),  # 30,121 / 1,362,048
}


class AuditCase(UITestCase):

    def load(self, path, slug, **context_args):
        """Open `path` and wait until it has stopped loading things."""
        requested = []
        record = [('**/*', lambda route: (requested.append(route.request.url), route.fallback()))]
        page = self.open(path, routes=record, **context_args)
        if slug:
            self.assert_map_drawn(slug)
        if path.startswith(('index.html', 'storm/simon')):
            page.wait_for_function("() => [...document.querySelectorAll('[id^=nhclegend-]')]"
                                   ".some(e => e.textContent.includes('Forecast cone'))")
        page.wait_for_load_state('networkidle')
        page.wait_for_timeout(500)  # late lazy loads and Leaflet fades
        return page, requested


class TestAccessibility(AuditCase):

    def scan(self, state, theme):
        path, slug = STATES[state]
        page, _ = self.load(path, slug, color_scheme=theme)
        if state in OPENED:
            expect(page.locator(OPENED[state])).to_be_visible()
        page.add_script_tag(path=AXE)
        violations = page.evaluate('async () => (await axe.run(document)).violations'
                                   '.map(v => [v.id, v.nodes.map(n => n.target.join(" "))])')
        return {rule: sorted(set(targets)) for rule, targets in violations}

    def test_vendored_axe_is_the_reviewed_file(self):
        with open(AXE, 'rb') as f:
            self.assertEqual(hashlib.sha256(f.read()).hexdigest(), AXE_SHA256)

    def test_no_new_accessibility_problems(self):
        baseline = {}
        if not UPDATE:
            with open(BASELINE) as f:
                baseline = json.load(f)
        found = {}
        for state in STATES:
            for theme in ('dark', 'light'):
                key = f'{state} ({theme})'
                with self.subTest(page=key):
                    found[key] = self.scan(state, theme)
                    self.assertEqual(self.page_errors(), [])
                    self.context.close()
                    if UPDATE:
                        continue
                    known = baseline.get(key, {})
                    new = [f'{rule}: {target}' for rule, targets in found[key].items()
                           for target in targets if target not in known.get(rule, ())]
                    self.assertEqual(new, [], 'new accessibility problems (details: '
                                     'https://dequeuniversity.com/rules/axe/4.14/<rule>)')
        if UPDATE:
            with open(BASELINE, 'w') as f:
                json.dump(found, f, indent=1, sort_keys=True)
                f.write('\n')


class TestPageSize(AuditCase):

    def test_pages_stay_within_their_size_limits(self):
        for name, (path, slug) in PAGES.items():
            with self.subTest(page=name):
                _, requested = self.load(path, slug)
                self.assertEqual(self.page_errors(), [])  # open() starts a new log each page
                self.context.close()
                files = {urllib.parse.urlparse(u).path.lstrip('/') for u in requested
                         if u.startswith('http://127.0.0.1:')}
                site = test_ui.site_dir()
                self.assertEqual([f for f in files if not os.path.isfile(os.path.join(site, f))], [],
                                 f'{path} asks for files the site does not have')
                sizes = {f: os.path.getsize(os.path.join(site, f)) for f in files}
                html, total = sizes[path], sum(sizes.values())
                if os.environ.get('ACE_SIZE_REPORT'):
                    print(f'{name}: html={html} total={total} files={sorted(sizes.items())}')
                max_html, max_total = LIMITS[name]
                self.assertLessEqual(html, max_html, f'{path}: HTML grew past its limit')
                self.assertLessEqual(total, max_total, f'{path} loads too much: {sorted(sizes.items())}')


if __name__ == '__main__':
    unittest.main()
