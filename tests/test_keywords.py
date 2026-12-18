import json
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

import amw
from keywords import phrases, weighted_keywords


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
        path = self.settings(keywords_from="modelis_a_1")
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
        path = self.settings(keywords_from="modelis_a_1", high_keywords=["decidab*"],
                             medium_keywords=[])
        before = path.read_text()
        rules, fetch = self.selection(path)
        fetch.assert_not_called()
        self.assertEqual(path.read_text(), before)
        self.assertEqual([word for word, _ in rules.high], ["decidab*"])

    def test_keyword_lists_are_required_without_keywords_from(self):
        with self.assertRaisesRegex(ValueError, "high_keywords"):
            amw.Selection(self.settings())

    def test_unknown_or_malformed_identifier(self):
        missing = urllib.error.HTTPError("https://arxiv.org/a/x.atom2", 404, "Not Found", {}, None)
        path = self.settings(keywords_from="modelis_a_1")
        before = path.read_text()
        with patch("amw.fetch_arxiv", side_effect=missing):
            with self.assertRaisesRegex(ValueError, "no public author identifier modelis_a_1"):
                amw.Selection(path)
        with self.assertRaisesRegex(ValueError, "not an arXiv author identifier"):
            amw.Selection(self.settings(keywords_from="../x"))
        with self.assertRaisesRegex(ValueError, "no paper"):
            self.selection(path, content=feed([]))
        self.assertEqual(path.read_text(), before)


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
