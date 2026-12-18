import http.client
import json
from functools import partial
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch
import xml.etree.ElementTree as ET

import amw
from site_output import paper_html, publish


CATEGORIES = ("example.A", "example.B", "example.C", "example.D")


def entry(category, day, number=1):
    return ET.fromstring(rf"""
        <entry xmlns="{amw.NS['a']}" xmlns:arxiv="{amw.NS['arxiv']}" xmlns:dc="{amw.NS['dc']}">
            <id>oai:arXiv.org:2612.{number:05}v1</id>
            <title>Sample topic &amp; test subject &lt;script&gt;</title>
            <summary>A &lt; B</summary>
            <published>{day}T00:00:00-05:00</published>
            <dc:creator>Émile de la Vall\'ee, Léa Rivi\`ere</dc:creator>
            <category term="{category}"/>
            <arxiv:announce_type>new</arxiv:announce_type>
        </entry>
    """)


class PublicationTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self.output = root / "site"
        config = root / "settings.json"
        config.write_text(json.dumps({
            "categories": CATEGORIES,
            "bonus_categories": [],
            "high_keywords": ["sample topic", "test subject"],
            "medium_keywords": [],
            "authors": [],
        }))
        self.select = partial(amw.select_papers, rules=amw.Selection(config))

    def publish(self, entries, failed=()):
        with patch("sys.stdout"):
            publish(self.output, lambda: (entries, failed), self.select)

    def test_latest_edition_and_archives(self):
        entries = [entry(category, "2026-12-15", number)
                   for number, category in enumerate(CATEGORIES, start=1)]
        entries.append(entry("example.Out", "2026-12-15", 5))
        self.publish(entries)
        self.publish([entry(CATEGORIES[1], "2026-12-16", 6)])

        home = (self.output / "index.html").read_text()
        archive = (self.output / "archives/2026-12-15.html").read_text()
        latest = (self.output / "archives/2026-12-16.html").read_text()
        listing = (self.output / "archives/index.html").read_text()
        self.assertIn("<title>AMW - 2026-12-16</title>", home)
        self.assertIn("<title>AMW - 2026-12-15</title>", archive)
        self.assertIn("<title>AMW - Archives</title>", listing)
        for document, day in ((home, "2026-12-16"), (archive, "2026-12-15")):
            nav = document.split('<nav aria-label="Navigation">', 1)[1].split("</nav>", 1)[0]
            self.assertIn(f'<h2 class="edition-heading">Edition for <time datetime="{day}">'
                          f'{day}</time></h2>', nav)
            self.assertEqual(document.count("Edition for "), 1)
        self.assertIn("<main>\n<h2>Archives</h2>", listing)
        for document in (home, archive, latest, listing):
            self.assertIn('href="https://github.com/djalilchafai/amw">GitHub</a>', document)
        for category in CATEGORIES:
            self.assertIn(category, archive)
        self.assertNotIn("example.Out", archive)
        self.assertIn('href="archives/2026-12-16.html"', home)
        self.assertIn('<nav aria-label="Navigation">\n<h1><a href="../">arXiv Math Watch</a>', archive)
        self.assertIn('href="./" aria-label="All editions"', archive)
        self.assertIn('href="2026-12-16.html" rel="next"', archive)
        self.assertIn('href="2026-12-15.html" rel="prev"', latest)
        self.assertIn('title="Next edition">▶</a>', archive)
        self.assertIn('title="Previous edition">◀</a>', latest)
        self.assertIn('href="archives/2026-12-15.html" rel="prev"', home)
        self.assertIn('title="Next edition unavailable">▶</span>', home)
        self.assertLess(listing.index("2026-12-16.html"), listing.index("2026-12-15.html"))
        self.assertIn('<h3 data-score="3"><span class="paper-title" tabindex="0" '
                      'aria-describedby="score-2612.00001">Sample topic &amp; test subject '
                      '&lt;script&gt;', archive)
        self.assertIn('<span class="paper-score" id="score-2612.00001" role="tooltip">3/5</span>', archive)
        self.assertIn('href="https://arxiv.org/pdf/2612.00001"', archive)
        self.assertIn('data-filename="de la Vallée Rivière - Sample topic &amp; test subject '
                      'script - arXiv_2612.00001.pdf"', archive)
        metadata = archive.split('<div class="paper-links">', 1)[1].split("</div>", 1)[0]
        self.assertIn('<span class="meta">example.A</span>', metadata)
        self.assertIn('href="https://arxiv.org/abs/2612.00001">Fiche</a>', metadata)
        self.assertIn('href="https://arxiv.org/html/2612.00001">HTML</a>', metadata)
        self.assertIn('href="https://arxiv.org/pdf/2612.00001"', metadata)
        self.assertIn('aria-controls="abstract-2612.00001" aria-expanded="false">Abstract', metadata)
        positions = [metadata.index(label) for label in (
            ">Abstract</button>", ">PDF</a>", ">HTML</a>", ">Fiche</a>", ">example.A</span>",
        )]
        self.assertEqual(positions, sorted(positions))
        self.assertIn('<p class="abstract" id="abstract-2612.00001" hidden>A &lt; B</p>', archive)

    def test_failed_refresh_then_recovery(self):
        self.publish([entry(CATEGORIES[1], "2026-12-16")])
        home = self.output / "index.html"
        archive = self.output / "archives/2026-12-16.html"
        previous = archive.read_bytes()
        with self.assertRaisesRegex(RuntimeError, "incomplete feeds"):
            self.publish([entry(CATEGORIES[1], "2026-12-17")], {"math": "truncated feed"})
        notice = home.read_text()
        self.assertIn("Update failed", notice)
        self.assertIn("truncated feed", notice)
        self.assertIn(" UTC</time>", notice)
        self.assertIn("Sample topic", notice)
        self.assertIn("<title>AMW - 2026-12-16</title>", notice)
        self.assertEqual(archive.read_bytes(), previous)
        self.assertFalse((self.output / "archives/2026-12-17.html").exists())

        with self.assertRaises(RuntimeError):
            self.publish([], {"math": "timeout", "stat": "timeout"})
        self.assertEqual(home.read_text().count('role="alert"'), 1)
        self.assertEqual(home.read_text().count("timeout"), 1)
        self.assertNotIn("truncated feed", home.read_text())
        self.publish([entry("example.Out", "2026-12-17")])
        self.assertNotIn("Update failed", home.read_text())
        self.assertIn("No papers selected for this edition.", home.read_text())
        self.assertNotIn("Update failed", archive.read_text())

    def test_first_fetch_fails_without_exposing_private_details(self):
        error = urllib.error.HTTPError("https://example.org", 429, "private detail", {}, None)
        with patch.object(amw, "ARCHIVES", ["math"]), patch("sys.stderr"), \
                patch.object(amw, "fetch_arxiv", side_effect=error):
            for _ in range(2):
                with self.assertRaises(RuntimeError):
                    publish(self.output, amw.fetch_entries, self.select)
        home = (self.output / "index.html").read_text()
        self.assertEqual(home.count("HTTP 429"), 1)
        self.assertNotIn("private detail", home)
        self.assertNotIn("No papers selected", home)
        self.assertFalse((self.output / "archives").exists())
        self.publish([entry(CATEGORIES[0], "2026-12-18")])
        self.assertNotIn("Update failed", (self.output / "index.html").read_text())

    def test_feed_error_types(self):
        self.assertEqual(amw.feed_error_type(urllib.error.URLError(TimeoutError())), "timeout")
        self.assertEqual(amw.feed_error_type(http.client.IncompleteRead(b"")), "truncated feed")
        self.assertEqual(amw.feed_error_type(ET.ParseError()), "invalid XML")
        self.assertEqual(amw.feed_error_type(ConnectionError()), "network error")

    def test_bad_bulletin_does_not_create_an_empty_edition(self):
        with patch.object(amw, "ARCHIVES", ["math"]), patch("sys.stderr"), \
                patch.object(amw, "fetch_arxiv", return_value=b"<html/>"):
            with self.assertRaises(RuntimeError):
                publish(self.output, amw.fetch_entries, self.select)
        home = self.output / "index.html"
        self.assertIn("invalid feed", home.read_text())
        with self.assertRaises(ValueError):
            self.publish([entry(CATEGORIES[0], "2026-13-19")])
        self.assertIn("invalid bulletin date", home.read_text())
        self.assertFalse((self.output / "archives").exists())

    def test_stale_feed_preserves_latest_edition(self):
        self.publish([entry(CATEGORIES[1], "2026-12-16")])
        home = self.output / "index.html"
        previous = home.read_bytes()
        self.publish([entry(CATEGORIES[1], "2026-12-15")])
        self.assertEqual(home.read_bytes(), previous)

    def test_mathjax_in_published_paper_titles_and_abstracts(self):
        atom = amw.NS["a"]
        article = entry(CATEGORIES[0], "2026-12-16")
        article.find(f"{{{atom}}}title").text = r"Sample topic and test subject for $\alpha < \beta$"
        article.find(f"{{{atom}}}summary").text = r"An identity \[x^2 + y^2 = z^2\] and \(x > 0\)."
        self.publish([article])

        for path in ("index.html", "archives/2026-12-16.html"):
            with self.subTest(path=path):
                document = (self.output / path).read_text()
                self.assertIn(r"$\alpha &lt; \beta$", document)
                self.assertIn(r'hidden>An identity \[x^2 + y^2 = z^2\] and \(x &gt; 0\).', document)
                self.assertIn('elements: [".paper-title", ".abstract"]', document)
                self.assertIn('[["$", "$"]]', document)
                self.assertIn("mathjax@4.1.3/tex-chtml.js", document)
        listing = (self.output / "archives/index.html").read_text()
        self.assertNotIn("tex-chtml.js", listing)

    def test_latex_accents_preserve_math_commands(self):
        source = r'Micha\l{} Zwierzy\'nski, G\"{o}del, Fran{\c{c}}ois, \v S, \'{\i}; $\alpha+\nabla$'
        expected = r'Michał Zwierzyński, Gödel, François, Š, í; $\alpha+\nabla$'
        self.assertEqual(amw.clean(source), expected)

    def test_only_high_scores_are_bold(self):
        paper, = self.select([entry(CATEGORIES[0], "2026-12-16")])
        for score in range(6):
            with self.subTest(score=score):
                rendered = paper_html({**paper, "score": score})
                value = f"{score}/5"
                if score >= 4:
                    value = f"<strong>{value}</strong>"
                self.assertIn(f'<h3 data-score="{score}">', rendered)
                self.assertIn(f'role="tooltip">{value}</span>', rendered)


if __name__ == "__main__":
    unittest.main()
