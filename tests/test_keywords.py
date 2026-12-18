import json
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

import amw
from keywords import phrases, weighted_keywords
from site_output import paper_html


def feed(papers):
    entries = "".join(f"<entry><title>{title}</title><summary>{summary}</summary></entry>"
                      for title, summary in papers)
    return f'<feed xmlns="{amw.NS["a"]}">{entries}</feed>'.encode()


PAPERS = [
    ("Ultrafilters on sample lattices", "We study sample lattices and their finite models."),
    ("A note on sample lattices", "Every sample lattice of dimension $n$ is a finite model."),
    ("Sample-lattices again", "The finite model of a sample lattice; no deep ultrafilter here."),
]


class KeywordTests(unittest.TestCase):
    def test_phrases_stop_at_stopwords_formulas_and_punctuation(self):
        found = {form for _, form in phrases("the free energy of $n$ coulomb gases, at low heat")}
        self.assertEqual(found, {"free energy", "coulomb gases", "low heat"})

    def test_weights_count_papers_and_merge_plurals(self):
        texts = ["sample lattices and sample lattices", "a sample lattice", "one lattice"]
        self.assertEqual(weighted_keywords(texts), ([("sample lattice", 2)], []))

    def test_fragments_of_longer_phrases_are_dropped(self):
        texts = ["space time white noise", "space time white noise", "white noise", "space time",
                 "navier stokes equations", "the navier stokes equation"]
        high, _ = weighted_keywords(texts)
        self.assertEqual(high, [("space time", 3), ("white noise", 3), ("navier stokes", 2)])


class AutomaticModeTests(unittest.TestCase):
    def settings(self, **values):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        path = Path(temporary.name) / "settings.json"
        path.write_text(json.dumps({"categories": ["example.A"], "bonus_categories": [],
                                    "authors": ["Léa Rivière"], **values}))
        path.chmod(0o600)
        return path

    def selection(self, path, content=feed(PAPERS)):
        with patch("amw.fetch_arxiv", return_value=content) as fetch, patch("time.sleep"), \
                patch("sys.stderr"):
            rules = amw.Selection(path)
        return rules, fetch

    def test_first_run_writes_the_keywords_to_the_settings(self):
        path = self.settings(my_author_id="modelis_a_1")
        rules, fetch = self.selection(path)
        fetch.assert_called_once_with("https://arxiv.org/a/modelis_a_1.atom2")
        written = json.loads(path.read_text())
        self.assertEqual(written["high_keywords"], ["finite model", "sample lattice"])
        self.assertEqual(written["medium_keywords"], [])
        self.assertEqual(written["authors"], ["Léa Rivière"])
        self.assertIn("Léa Rivière", path.read_text())
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual([path.name], [item.name for item in path.parent.iterdir()])
        score, high_hits, _ = amw.score_paper("Finite models", "On sample lattices.", [], rules)
        self.assertEqual((score, high_hits), (3, ["finite model", "sample lattice"]))

    def test_later_runs_keep_the_written_keywords(self):
        path = self.settings(my_author_id="modelis_a_1", high_keywords=["decidab*"],
                             medium_keywords=[])
        before = path.read_text()
        rules, fetch = self.selection(path)
        self.assertEqual(path.read_text(), before)
        self.assertEqual([word for word, _ in rules.high], ["decidab*"])

    def test_keyword_lists_are_required_without_my_author_id(self):
        with self.assertRaisesRegex(ValueError, "high_keywords"):
            amw.Selection(self.settings())

    def test_unknown_or_malformed_identifier(self):
        missing = urllib.error.HTTPError("https://arxiv.org/a/x.atom2", 404, "Not Found", {}, None)
        path = self.settings(my_author_id="modelis_a_1")
        before = path.read_text()
        with patch("amw.fetch_arxiv", side_effect=missing):
            with self.assertRaisesRegex(ValueError, "no public author identifier modelis_a_1"):
                amw.Selection(path)
        with self.assertRaisesRegex(ValueError, "not an arXiv author identifier"):
            amw.Selection(self.settings(my_author_id="../x"))
        with self.assertRaisesRegex(ValueError, "no paper"):
            self.selection(path, content=feed([]))
        self.assertEqual(path.read_text(), before)


class CitationTests(unittest.TestCase):
    FEED = f"""<feed xmlns="{amw.NS['a']}">
        <title>Ariane Mod\u00e9lis's articles on arXiv</title>
        <entry><id>http://arxiv.org/abs/2501.00001v2</id>
            <title>Ultrafilters on $\\omega$-categorical sample lattices: a survey</title></entry>
        <entry><id>http://arxiv.org/abs/2501.00002v1</id><title>Finite models</title></entry>
        <entry><id>http://arxiv.org/abs/2612.00007v1</id>
            <title>A new paper about lattices</title></entry>
    </feed>""".encode()
    PAGES = {
        "2612.00001": "<p>Categorical sample lattices: a survey, in the text only.</p>"
                      '<section class="ltx_bibliography">A. Mod&eacute;lis, Ultrafilters on '
                      "<math>w</math>-<i>categorical Sample Lattices</i>: A survey. 2025.",
        "2612.00002": '<section class="ltx_bibliography">Finite models, arXiv:2501.00002v1; '
                      "not arXiv:12501.00001 nor 2501.000019.",
        "2612.00003": '<section class="ltx_bibliography">Finite models of nothing.',
        "2612.00007": "No bibliography section: A new paper about lattices, 2612.00007.",
    }

    def fetch(self, url):
        if url.endswith(".atom2"):
            return self.FEED
        page = self.PAGES.get(url.rsplit("/", 1)[1])
        if page is None:
            raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
        return page.encode()

    def test_selected_papers_are_marked(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        path = Path(temporary.name) / "settings.json"
        path.write_text(json.dumps({
            "categories": [], "bonus_categories": [], "high_keywords": [],
            "medium_keywords": [], "authors": [], "my_author_id": "modelis_a_1",
        }))
        papers = [{"id": f"2612.{number:05}", "cites": []} for number in (1, 2, 3, 4, 7)]
        with patch("amw.fetch_arxiv", side_effect=self.fetch), patch("time.sleep"), \
                patch("sys.stderr") as stderr:
            rules = amw.Selection(path)
            amw.mark_citations(papers, rules)
        self.assertEqual([paper["cites"] for paper in papers], [
            ["Ultrafilters on $\\omega$-categorical sample lattices: a survey"],
            ["Finite models"], [], [], [],
        ])
        self.assertEqual(papers[0]["cited_author"], "Ariane Mod\u00e9lis")
        self.assertIn("citations unknown for 1 of 5 papers", stderr.write.call_args_list[0][0][0])

    def test_page_shows_the_cited_papers(self):
        paper = {"id": "2612.00001", "title": "T", "authors": "A", "author_names": ["A"],
                 "categories": "example.A", "summary": "S", "score": 3,
                 "cited_author": "Ariane Mod\u00e9lis", "cites": ["One <b>", "Two"]}
        self.assertIn('<strong class="meta" title="One &lt;b&gt;\nTwo">Cites Ariane Mod\u00e9lis (2)'
                      "</strong>", paper_html(paper))
        self.assertNotIn("Cites", paper_html({**paper, "cites": []}))


class FollowedIdentifierTests(unittest.TestCase):
    FEED = f"""<feed xmlns="{amw.NS['a']}">
        <title>Ariane Mod\u00e9lis's articles on arXiv</title>
        <entry><id>http://arxiv.org/abs/2612.00002v3</id></entry>
        <entry><id>http://arxiv.org/abs/math/0406218v1</id></entry>
    </feed>""".encode()

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        path = Path(temporary.name) / "settings.json"
        path.write_text(json.dumps({
            "categories": [], "bonus_categories": [], "high_keywords": [],
            "medium_keywords": [], "authors": ["Nils Axiomer"], "author_ids": ["modelis_a_1"],
        }))
        with patch("amw.fetch_arxiv", return_value=self.FEED) as fetch, patch("time.sleep"):
            self.rules = amw.Selection(path)
        fetch.assert_called_once_with("https://arxiv.org/a/modelis_a_1.atom2")

    def test_identifier_gives_the_papers_and_the_name(self):
        followed = self.rules.followed_authors
        self.assertEqual(followed("A. Modelis, N. Axiomer", "2612.00001"),
                         ["Nils Axiomer", "Ariane Mod\u00e9lis"])
        self.assertEqual(followed("Another Spelling", "2612.00002"), ["Ariane Mod\u00e9lis"])
        self.assertEqual(followed("Another Spelling", "math/0406218"), ["Ariane Mod\u00e9lis"])
        self.assertEqual(followed("Another Spelling", "2612.00003"), [])

    def test_given_name_in_full_or_abbreviated(self):
        pattern = amw.author_pattern("Ariane Mod\u00e9lis")
        for authors in ("Ariane Modelis", "A. Modelis", "A Modelis", "Ar. Modelis",
                        "Nils Axiomer, Ariane B. Mod\u00e9lis", "A.-B. Modelis"):
            self.assertTrue(pattern.search(amw.normalize(authors)), authors)
        for authors in ("Arthur Modelis", "Anna Modelis", "Ariane Axiomer", "Marc A. Modelis2"):
            self.assertFalse(pattern.search(amw.normalize(authors)), authors)

    def test_paper_identifiers_of_both_feeds(self):
        for text in ("oai:arXiv.org:2612.00002v1", "http://arxiv.org/abs/2612.00002v3"):
            entry = amw.ET.fromstring(f'<entry xmlns="{amw.NS["a"]}"><id>{text}</id></entry>')
            self.assertEqual(amw.paper_id(entry), "2612.00002")


if __name__ == "__main__":
    unittest.main()
