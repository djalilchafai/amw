#!/usr/bin/env python3
import argparse
import datetime as dt
import email.utils
from functools import partial
import json
import os
from pathlib import Path
import random
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET

# arXiv demande au plus une requête toutes les trois secondes, y compris
# pour les nouvelles tentatives après une erreur.
REQUEST_TIMEOUT = 60
MAX_ATTEMPTS = 5
MIN_RETRY_DELAY = 3.2
# Durée maximale de la collecte : au-delà, plus de nouvelle tentative.
TOTAL_TIMEOUT = 15 * 60
DEADLINE = time.monotonic() + TOTAL_TIMEOUT

# On peut fournir une adresse de contact sans l'inscrire dans le fichier :
#   export ARXIV_CONTACT_EMAIL='prenom.nom@exemple.fr'
CONTACT_EMAIL = os.environ.get("ARXIV_CONTACT_EMAIL", "").strip()
USER_AGENT = "arXiv-Math-Watch/1.0"
if CONTACT_EMAIL:
    USER_AGENT += f" (mailto:{CONTACT_EMAIL})"

# Pour repérer les auteurs suivis dans toutes les sections, on lit le flux de
# chaque archive arXiv séparément (un flux combiné est tronqué à 2000 entrées).
ARCHIVES = [
    "astro-ph", "cond-mat", "cs", "econ", "eess", "gr-qc", "hep-ex", "hep-lat",
    "hep-ph", "hep-th", "math", "math-ph", "nlin", "nucl-ex", "nucl-th",
    "physics", "q-bio", "q-fin", "quant-ph", "stat",
]
FEED_CAP = 2000


def normalize(s):
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", s.lower().replace("-", " ")).strip()


def author_pattern(name):
    first, _, last = normalize(name).partition(" ")
    if not last:  # nom seul
        return re.compile(rf"\b{re.escape(first)}\b")
    return re.compile(
        rf"\b{re.escape(first[0])}[\w.]*\.?(?: [\w.]+)* {re.escape(last)}\b"
    )


def keyword_pattern(k):
    k = normalize(k)
    if k.endswith("*"):
        return re.compile(rf"\b{re.escape(k[:-1])}")
    return re.compile(rf"\b{re.escape(k)}(?:e?s)?\b")


class Selection:
    def __init__(self, path):
        with path.open(encoding="utf-8") as file:
            data = json.load(file)
        if not isinstance(data, dict):
            raise ValueError("la configuration doit être un objet JSON")

        def values(key):
            items = data.get(key)
            if not isinstance(items, list) or not all(
                isinstance(item, str) and item.strip() for item in items
            ):
                raise ValueError(f"{key} doit être une liste de chaînes non vides")
            return [item.strip() for item in items]

        self.categories = set(values("categories"))
        self.bonus_categories = set(values("bonus_categories"))
        self.authors = [(name, author_pattern(name)) for name in values("authors")]
        self.high = [(word, keyword_pattern(word)) for word in values("high_keywords")]
        self.medium = [(word, keyword_pattern(word)) for word in values("medium_keywords")]

    def followed_authors(self, authors):
        text = normalize(authors)
        return [name for name, pattern in self.authors if pattern.search(text)]


def feed_url(archive):
    # L'API export.arxiv.org/api/query répond 403 (décembre 2026) ; on utilise
    # le flux Atom quotidien des annonces, qui couvre exactement la veille du jour.
    return "https://rss.arxiv.org/atom/" + archive


# Types d'annonce retenus : nouveaux papiers et soumissions croisées
# (on ignore les remplacements de versions).
ANNOUNCE_TYPES = {"new", "cross"}

TEX_ACCENTS = {
    "\x60": "\u0300", "'": "\u0301", "^": "\u0302", "~": "\u0303",
    "=": "\u0304", "u": "\u0306", ".": "\u0307", '"': "\u0308",
    "r": "\u030a", "H": "\u030b", "v": "\u030c", "d": "\u0323",
    "c": "\u0327", "k": "\u0328", "b": "\u0331",
}
TEX_LETTERS = {
    "aa": "å", "AA": "Å", "ae": "æ", "AE": "Æ", "oe": "œ", "OE": "Œ",
    "o": "ø", "O": "Ø", "l": "ł", "L": "Ł", "ss": "ß",
}
TEX_BASE = r"(?:[A-Za-z]|\\[ij](?![A-Za-z])(?:\{\})?)"
TEX_ACCENT = re.compile(
    r"(?P<group>\{)?\\(?P<accent>[\x60'^~=.\"]|[uvrHdckb](?=[\s{\\]))\s*"
    rf"(?P<base>\{{\s*{TEX_BASE}\s*\}}|{TEX_BASE})(?(group)\}})"
)
TEX_LETTER = re.compile(
    rf"(?P<group>\{{)?\\(?P<letter>{'|'.join(TEX_LETTERS)})(?![A-Za-z])(?:\{{\}})?(?(group)\}})"
)


def clean(s):
    def accented(match):
        base = match["base"].strip("{} \t\r\n")
        if base.startswith("\\"):
            base = base[1]
        return unicodedata.normalize("NFC", base + TEX_ACCENTS[match["accent"]])

    text = TEX_ACCENT.sub(accented, s or "")
    text = TEX_LETTER.sub(lambda match: TEX_LETTERS[match["letter"]], text)
    return re.sub(r"\s+", " ", text).strip()


def score_paper(title, summary, categories, rules):
    # normalize() met en minuscules, retire les accents et remplace les tirets
    # par des espaces : « high-dimensional » correspond à « high dimensional ».
    text = normalize(f"{title} {summary} {' '.join(categories)}")

    high_hits = [k.rstrip("*") for k, pat in rules.high if pat.search(text)]
    medium_hits = [k for k, pat in rules.medium if pat.search(text)]

    score = 0
    if high_hits:
        score += min(4, len(high_hits) + 1)
    if medium_hits:
        score += min(2, len(medium_hits))

    # Bonus catégories très proches
    if rules.bonus_categories.intersection(categories):
        score += 1

    score = min(score, 5)
    return score, high_hits[:5], medium_hits[:5]


def retry_delay(headers, attempt):
    """Calcule le délai avant une nouvelle tentative.

    Retry-After peut être un nombre de secondes ou une date HTTP. En son
    absence, on utilise une temporisation exponentielle avec un léger aléa.
    """
    value = headers.get("Retry-After") if headers is not None else None
    if value:
        value = value.strip()
        try:
            return max(MIN_RETRY_DELAY, float(value))
        except ValueError:
            try:
                retry_at = email.utils.parsedate_to_datetime(value)
                if retry_at.tzinfo is None:
                    retry_at = retry_at.replace(tzinfo=dt.timezone.utc)
                seconds = (retry_at - dt.datetime.now(dt.timezone.utc)).total_seconds()
                return max(MIN_RETRY_DELAY, seconds)
            except (TypeError, ValueError, OverflowError):
                pass

    # 15, 30, 60, 120 secondes, plus un petit décalage aléatoire.
    return max(MIN_RETRY_DELAY, 15 * (2 ** attempt) + random.uniform(0, 2))


def fetch_arxiv(url):
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/atom+xml, application/xml;q=0.9",
    }
    if CONTACT_EMAIL:
        headers["From"] = CONTACT_EMAIL

    retryable_statuses = {429, 500, 502, 503, 504}
    last_error = None

    for attempt in range(MAX_ATTEMPTS):
        request = urllib.request.Request(url, headers=headers, method="GET")
        try:
            with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT) as response:
                return response.read()
        except urllib.error.HTTPError as error:
            last_error = error
            if error.code not in retryable_statuses:
                raise
            if attempt == MAX_ATTEMPTS - 1:
                break

            delay = retry_delay(error.headers, attempt)
            if time.monotonic() + delay > DEADLINE:
                break
            print(
                f"arXiv répond HTTP {error.code}; nouvelle tentative dans "
                f"{delay:.0f} s ({attempt + 2}/{MAX_ATTEMPTS}).",
                file=sys.stderr,
            )
            error.close()
            time.sleep(delay)
        except urllib.error.URLError as error:
            last_error = error
            if attempt == MAX_ATTEMPTS - 1:
                break

            delay = max(MIN_RETRY_DELAY, 5 * (2 ** attempt) + random.uniform(0, 1))
            if time.monotonic() + delay > DEADLINE:
                break
            print(
                f"Erreur réseau vers arXiv ({error.reason}); nouvelle tentative "
                f"dans {delay:.0f} s ({attempt + 2}/{MAX_ATTEMPTS}).",
                file=sys.stderr,
            )
            time.sleep(delay)

    if isinstance(last_error, urllib.error.HTTPError) and last_error.code == 429:
        raise RuntimeError(
            "les flux arXiv limitent encore cette adresse réseau (HTTP 429) ; "
            "abandon après plusieurs tentatives. Vérifiez qu'aucun autre programme ou "
            "tâche cron n'interroge arXiv en parallèle depuis la même connexion"
        ) from last_error

    raise RuntimeError(
        f"impossible de récupérer le flux arXiv {url} : "
        f"{last_error}"
    ) from last_error


NS = {
    "a": "http://www.w3.org/2005/Atom",
    "arxiv": "http://arxiv.org/schemas/atom",
    "dc": "http://purl.org/dc/elements/1.1/",
}


def fetch_entries():
    """Entrées du jour de toutes les archives, sans doublons (cross-lists).

    Une archive illisible est signalée et ignorée ; renvoie aussi la liste
    des archives non lues.
    """
    entries, seen, failed = [], set(), []
    for i, archive in enumerate(ARCHIVES):
        if time.monotonic() > DEADLINE:
            failed.append(archive)
            continue
        if i:
            time.sleep(MIN_RETRY_DELAY)  # au plus une requête toutes les 3 s
        try:
            root = ET.fromstring(fetch_arxiv(feed_url(archive)))
        except (RuntimeError, OSError, ET.ParseError) as e:  # OSError couvre URLError et timeouts
            print(f"Attention : archive {archive} ignorée ({e}).", file=sys.stderr)
            failed.append(archive)
            continue
        feed_entries = root.findall("a:entry", NS)
        if len(feed_entries) >= FEED_CAP:
            print(f"Attention : flux {archive} tronqué à {FEED_CAP} entrées.",
                  file=sys.stderr)
            failed.append(archive)
        for entry in feed_entries:
            eid = entry.findtext("a:id", default="", namespaces=NS)
            if eid not in seen:
                seen.add(eid)
                entries.append(entry)
    if len(failed) == len(ARCHIVES) and not entries:
        raise RuntimeError("aucun flux arXiv n'a pu être lu")
    return entries, failed


def select_papers(entries, rules):
    ns = NS
    selected = []

    for entry in entries:
        announce = entry.findtext("arxiv:announce_type", default="", namespaces=ns).strip()
        if announce not in ANNOUNCE_TYPES:
            continue

        title = clean(entry.findtext("a:title", default="", namespaces=ns))
        summary = clean(entry.findtext("a:summary", default="", namespaces=ns))
        summary = re.sub(r"^arXiv:\S+ Announce Type: \S+ Abstract: ", "", summary)
        arxiv_id = entry.findtext("a:id", default="", namespaces=ns)
        arxiv_id = re.sub(r"v\d+$", "", arxiv_id.replace("oai:arXiv.org:", ""))
        published_raw = entry.findtext("a:published", default="", namespaces=ns)
        updated_raw = entry.findtext("a:updated", default="", namespaces=ns)

        author_names = [clean(node.findtext("a:name", default="", namespaces=ns))
                        for node in entry.findall("a:author", ns)]
        if not any(author_names):
            creator = clean(entry.findtext("dc:creator", default="", namespaces=ns))
            author_names = [name for name in creator.split(", ") if name]
        categories = [c.attrib.get("term", "") for c in entry.findall("a:category", ns)]

        authors = ", ".join(author_names)
        followed = rules.followed_authors(authors)
        if rules.categories.intersection(categories):
            score, high_hits, medium_hits = score_paper(title, summary, categories, rules)
        elif followed:
            score, high_hits, medium_hits = 0, [], []
        else:
            continue
        if score >= 3 or followed:
            selected.append({
                "followed": followed,
                "title": title,
                "authors": authors,
                "author_names": author_names,
                "id": arxiv_id,
                "published": published_raw[:10],
                "updated": updated_raw[:10],
                "categories": ", ".join(categories),
                "score": score,
                "high_hits": high_hits,
                "medium_hits": medium_hits,
                "summary": summary,
            })

    return sorted(selected, key=lambda paper: (bool(paper["followed"]), paper["score"]),
                  reverse=True)


def print_digest(selected, failed, today):
    print(f"Veille arXiv maths — {today}\n")
    if failed:
        print(f"Attention, archives non lues (résultats incomplets) : {', '.join(failed)}\n")

    if not selected:
        print("Aucun papier fortement pertinent aujourd'hui.")
        return

    for p in selected:
        why_terms = p["high_hits"] or p["medium_hits"]
        why = ", ".join(why_terms) if why_terms else "proximité thématique générale"
        if p["followed"]:
            why = f"auteur suivi ({', '.join(p['followed'])}) ; {why}"

        print(f"## {p['title']}")
        print(f"Auteurs : {p['authors']}")
        print(f"arXiv : https://arxiv.org/abs/{p['id']}")
        print(f"PDF : https://arxiv.org/pdf/{p['id']}")
        print(f"Catégories : {p['categories']}")
        print(f"Date : {p['published']} ; dernière mise à jour : {p['updated']}")
        print(f"Score d'intérêt : {p['score']}/5")
        print(f"Pourquoi cela peut intéresser Djalil Chafaï : {why}.")
        print(f"Résumé : {p['summary'][:900]}{'…' if len(p['summary']) > 900 else ''}")
        print()


def main():
    parser = argparse.ArgumentParser(description="AMW — arXiv Math Watch")
    parser.add_argument("--config", type=Path, required=True, help="fichier JSON local de la veille")
    parser.add_argument("--output-dir", type=Path, help="répertoire du site HTML")
    args = parser.parse_args()
    try:
        select = partial(select_papers, rules=Selection(args.config))
        if args.output_dir is None:
            entries, failed = fetch_entries()
            print_digest(select(entries), failed, dt.date.today().isoformat())
        else:
            from site_output import publish

            publish(args.output_dir, fetch_entries, select)
    except (RuntimeError, OSError, ValueError) as error:
        parser.exit(1, f"Erreur AMW : {error}\n")


if __name__ == "__main__":
    main()
