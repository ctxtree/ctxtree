"""ctxtree.com: every page search engines should find is in the sitemap, and robots.txt points to it.

Found 2026-12-11 by token-usage's site-health check: https://ctxtree.com/sitemap.xml answered 404 and robots.txt
named no sitemap, so search engines only learned of pages by links. Each page's canonical link is the source of truth
for its address, so a page added later fails this test until it's listed.
"""
import pathlib
import re
import unittest
import xml.etree.ElementTree as ET

SITE = pathlib.Path(__file__).resolve().parent.parent / "site"
NS = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}


def canonical_urls():
    urls = set()
    for page in SITE.rglob("*.html"):
        m = re.search(r'<link rel="canonical" href="([^"]+)"', page.read_text(encoding="utf-8"))
        if m:
            urls.add(m.group(1))
    return urls


class SitemapTest(unittest.TestCase):
    def test_sitemap_lists_every_canonical_page(self):
        sitemap = SITE / "sitemap.xml"
        self.assertTrue(sitemap.exists(), "site/sitemap.xml is missing")
        listed = {loc.text for loc in ET.parse(sitemap).getroot().findall("s:url/s:loc", NS)}
        pages = canonical_urls()
        self.assertGreaterEqual(len(pages), 2)
        self.assertEqual(listed, pages)

    def test_robots_names_the_sitemap(self):
        robots = (SITE / "robots.txt").read_text(encoding="utf-8")
        self.assertIn("Sitemap: https://ctxtree.com/sitemap.xml", robots)


if __name__ == "__main__":
    unittest.main()
