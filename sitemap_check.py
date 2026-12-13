"""Check that every page in the live sitemap still answers (#47). Run daily by
.github/workflows/sitemap.yml, apart from publishing, so it can never block a deploy.

Usage: python sitemap_check.py [--min-urls N]
Each URL must return 200 (a redirect does not count) and name itself as its
canonical. Requests go one at a time, at most one a second. A URL fails only
after three tries. Exits 1 and lists the failures.
"""
import argparse
import http.client
import sys
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from html.parser import HTMLParser

SITE = 'https://aceofcanes.com/'
MIN_INTERVAL_S = 1.0        # between the starts of two requests
RETRY_WAITS_S = (10, 60)    # before the second and third try
TIMEOUT_S = 30
# Past these the site or the generator is broken: stop instead of crawling on.
MAX_IN_A_ROW = 10
MAX_FAILURES = 25
# Retries and timeouts can stretch a run well past the usual 20 minutes. Stop
# here so it fails with a list instead of hitting the workflow's 45-minute limit.
DEADLINE_S = 35 * 60


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


_opener = urllib.request.build_opener(_NoRedirect)


class _Canonicals(HTMLParser):
    def __init__(self):
        super().__init__()
        self.found = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'link' and (attrs.get('rel') or '').lower() == 'canonical':
            self.found.append(attrs.get('href'))


class Fetcher:
    """GET with the request rate and the retries above."""

    def __init__(self, sleep=time.sleep, clock=time.monotonic):
        self.sleep, self.clock, self.last = sleep, clock, None

    def _once(self, url):
        if self.last is not None:
            self.sleep(max(0.0, self.last + MIN_INTERVAL_S - self.clock()))
        self.last = self.clock()
        req = urllib.request.Request(url, headers={'User-Agent': 'ACETracker-SitemapCheck/1.0'})
        with _opener.open(req, timeout=TIMEOUT_S) as resp:
            if resp.status != 200:
                raise ValueError(f'HTTP {resp.status}')
            return resp.read().decode('utf-8')

    def get(self, url, check):
        """(problem or None). `check(body)` returns a problem or None."""
        for wait in (0, *RETRY_WAITS_S):
            if wait:
                self.sleep(wait)
            try:
                problem = check(self._once(url))
            except urllib.error.HTTPError as e:
                problem = f'HTTP {e.code}'
            except (OSError, ValueError, http.client.HTTPException) as e:
                problem = str(e) or type(e).__name__
            if problem is None:
                return None
        return problem


def canonical_problem(url, html):
    parser = _Canonicals()
    parser.feed(html)
    if parser.found != [url]:
        return f'canonical is {", ".join(map(str, parser.found)) or "missing"}'
    return None


def run(site=SITE, min_urls=1, fetcher=None):
    """Problems found, as 'url: what' lines; empty when every page is fine."""
    fetcher = fetcher or Fetcher()
    started = fetcher.clock()
    urls = []

    def read_sitemap(body):
        try:
            root = ET.fromstring(body.encode('utf-8'))
        except ET.ParseError as e:
            return f'not well-formed: {e}'
        urls[:] = [(el.text or '').strip() for el in root.iter() if el.tag.endswith('}loc')]
        if len(urls) < min_urls:
            return f'lists {len(urls)} URLs, expected at least {min_urls}'
        return None

    problem = fetcher.get(site + 'sitemap.xml', read_sitemap)
    if problem:
        return [f'{site}sitemap.xml: {problem}']

    problems, in_a_row = [], 0
    for checked, url in enumerate(urls, 1):
        if fetcher.clock() - started >= DEADLINE_S:
            problems.append(f'out of time: {len(urls) - checked + 1} URLs not checked')
            break
        if not url.startswith(site):
            problem = 'not on this site, so not requested'
        else:
            problem = fetcher.get(url, lambda body: canonical_problem(url, body))
        if problem is None:
            in_a_row = 0
        else:
            in_a_row += 1
            problems.append(f'{url}: {problem}')
            print(f'FAILED {problems[-1]}', flush=True)
        if in_a_row >= MAX_IN_A_ROW or len(problems) >= MAX_FAILURES:
            problems.append(f'stopped early: {len(urls) - checked} URLs not checked')
            break
        if checked % 100 == 0:
            print(f'{checked}/{len(urls)} checked', flush=True)
    else:
        print(f'{len(urls)}/{len(urls)} checked')
    return problems


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--min-urls', type=int, default=1)
    args = parser.parse_args()
    problems = run(min_urls=args.min_urls)
    if problems:
        print(f'Sitemap check FAILED ({len(problems)} problems):')
        for p in problems:
            print(f'  - {p}')
        sys.exit(1)
    print('Sitemap check passed.')


if __name__ == '__main__':
    main()
