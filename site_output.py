"""Publication HTML et archives d'arXiv Math Watch."""

import datetime as dt
import fcntl
import html
import os
from pathlib import Path
import re
import tempfile
from urllib.parse import quote

from pdf_names import pdf_filename


STYLE = """
* { box-sizing: border-box; }
:root { color-scheme: light; background: #f7f5ef; color: #202b29; }
body { max-width: 76rem; margin: auto; padding: .8rem clamp(.75rem, 2vw, 1.35rem) 2rem;
       font: 1rem/1.5 system-ui, sans-serif; }
header { border-bottom: 2px solid #29554b; padding-bottom: .5rem; }
nav, .nav-links { display: flex; align-items: center; flex-wrap: wrap; gap: .4rem .8rem; }
nav { gap: .45rem 1rem; }
.nav-links, .repo-link { font-size: .9rem; }
.repo-link { margin-left: auto; }
.edition-pager { display: inline-flex; gap: .35rem; }
.nav-arrow { display: inline-grid; place-items: center; min-width: 2.35rem;
             min-height: 2rem; border: 1px solid #b3c2b9; border-radius: .3rem;
             background: #e8eee8; font-size: 1.15rem; text-decoration: none; }
a.nav-arrow:hover { background: #dce8df; }
.nav-arrow[aria-disabled] { color: #53625a; background: transparent; border-color: #c8d1c9; }
h1, h2, h3 { font-family: Georgia, serif; line-height: 1.2; }
h1 { font-size: 1.25rem; margin: 0; }
h1 a { color: inherit; text-decoration: none; }
h1 a:hover { text-decoration: underline; }
h2 { font-size: 1.55rem; margin: .7em 0 .6em; }
h3 { font-size: 1.35rem; margin: 0 0 .5rem; }
a { color: #1a584a; text-underline-offset: .17em; }
a:focus-visible, button:focus-visible { outline: 2px solid currentColor; outline-offset: 3px; }
article { border-top: 1px solid #c8d1c9; padding: .8rem 0; overflow-wrap: anywhere; }
article p { margin: .25rem 0; }
.paper-links { display: flex; flex-wrap: wrap; align-items: baseline;
               gap: .25rem 1rem; margin-top: .45rem; }
.summary-toggle { color: #1a584a; background: #e8eee8; border: 1px solid #b3c2b9;
                  border-radius: .3rem; padding: .12em .5em; font: inherit; cursor: pointer; }
.summary-toggle:hover { background: #dce8df; }
p.abstract { max-width: 95ch; margin-top: .55rem; }
.meta { color: #40564e; font-size: .9rem; }
"""

PAPER_SCRIPT = """
document.addEventListener("click", async (event) => {
    const toggle = event.target.closest("button.summary-toggle");
    if (toggle) {
        const abstract = document.getElementById(toggle.getAttribute("aria-controls"));
        abstract.hidden = !abstract.hidden;
        toggle.setAttribute("aria-expanded", String(!abstract.hidden));
        return;
    }

    const link = event.target.closest("a[data-filename]");
    if (!link || event.defaultPrevented || event.ctrlKey || event.metaKey ||
        event.shiftKey || event.altKey || event.button !== 0) return;

    event.preventDefault();
    if (link.getAttribute("aria-busy") === "true") return;
    const status = link.parentElement.querySelector("[role=status]");
    link.setAttribute("aria-busy", "true");
    status.textContent = "Préparation du PDF…";
    try {
        const response = await fetch(link.href, {credentials: "omit"});
        if (!response.ok || !response.headers.get("content-type")?.startsWith("application/pdf")) {
            throw new Error("PDF indisponible");
        }
        const url = URL.createObjectURL(await response.blob());
        const download = document.createElement("a");
        download.href = url;
        download.download = link.dataset.filename;
        document.body.append(download);
        download.click();
        download.remove();
        setTimeout(() => URL.revokeObjectURL(url), 60_000);
        status.textContent = "";
    } catch {
        status.textContent = "Téléchargement indisponible. ";
        const direct = document.createElement("a");
        direct.href = link.href;
        direct.textContent = "Ouvrir le PDF sur arXiv";
        status.append(direct);
    } finally {
        link.removeAttribute("aria-busy");
    }
});
"""


def page(title, heading, body, navigation, downloads=False, home="./"):
    script = f"<script>{PAPER_SCRIPT}</script>" if downloads else ""
    return f"""<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} · arXiv Math Watch</title>
<style>{STYLE}</style>
</head>
<body>
<header>
<nav aria-label="Navigation">
<h1><a href="{home}">arXiv Math Watch</a></h1>
<div class="nav-links">{navigation}</div>
<a class="repo-link" href="https://github.com/djalilchafai/amw">GitHub</a>
</nav>
</header>
<main>
<h2>{heading}</h2>
{body}
</main>
{script}
</body>
</html>
"""


def paper_html(paper):
    arxiv_id = quote(paper["id"], safe="/")
    title = html.escape(paper["title"])
    authors = html.escape(paper["authors"])
    categories = html.escape(paper["categories"])
    summary = html.escape(paper["summary"])
    filename = html.escape(pdf_filename(paper["author_names"], paper["title"], paper["id"]))
    score = f'{paper["score"]}/5'
    if paper["score"] >= 4:
        score = f"<strong>{score}</strong>"
    return f"""<article lang="en">
<h3><a href="https://arxiv.org/html/{arxiv_id}">{title}</a></h3>
<p>{authors}</p>
<div class="paper-links" lang="fr">
<span class="meta">{categories}</span>
<span class="meta">Score {score}</span>
<a href="https://arxiv.org/abs/{arxiv_id}">Fiche arXiv</a>
<a href="https://arxiv.org/pdf/{arxiv_id}" data-filename="{filename}">Télécharger le PDF</a>
<button type="button" class="summary-toggle" aria-controls="abstract-{arxiv_id}" aria-expanded="false">Résumé</button>
<span role="status"></span>
</div>
<p class="abstract" id="abstract-{arxiv_id}" hidden>{summary}</p>
</article>"""


def edition_pager(previous=None, following=None, prefix=""):
    links = []
    for neighbor, label, triangle, relation in ((previous, "Édition précédente", "◀", "prev"),
                                                (following, "Édition suivante", "▶", "next")):
        if neighbor:
            links.append(f'<a class="nav-arrow" href="{prefix}{neighbor}.html" rel="{relation}" '
                         f'aria-label="{label}" title="{label}">{triangle}</a>')
        else:
            links.append(f'<span class="nav-arrow" aria-disabled="true" '
                         f'aria-label="{label} indisponible" title="{label} indisponible">'
                         f'{triangle}</span>')
    return ('<span class="edition-pager" role="group" aria-label="Parcourir les éditions">'
            + "".join(links) + "</span>")


def archive_navigation(previous=None, following=None):
    return ('<a class="nav-arrow" href="./" aria-label="Toutes les éditions" '
            'title="Toutes les éditions">↑</a>' + edition_pager(previous, following))


def write_page(path, content):
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                     prefix=f".{path.name}.", delete=False) as file:
        temporary = Path(file.name)
        try:
            file.write(content)
            file.close()
            temporary.chmod(0o644)
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def publish(output_dir, fetch_entries, select_papers):
    output_dir.mkdir(parents=True, exist_ok=True)
    directory = os.open(output_dir, os.O_RDONLY | os.O_DIRECTORY)
    try:
        try:
            fcntl.flock(directory, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise RuntimeError("une autre publication AMW est en cours") from error

        entries, failed = fetch_entries()
        if failed:
            raise RuntimeError(f"édition non publiée, flux incomplets : {', '.join(failed)}")

        atom = "{http://www.w3.org/2005/Atom}"
        dated_entries = [(entry.findtext(f"{atom}published", "")[:10], entry) for entry in entries]
        dates = [date for date, _ in dated_entries if re.fullmatch(r"\d{4}-\d{2}-\d{2}", date)]
        if not dates:
            print("Aucune nouvelle édition datée dans les flux arXiv.")
            return
        day = dt.date.fromisoformat(max(dates)).isoformat()

        archives = output_dir / "archives"
        days = {path.stem for path in archives.glob("*.html")
                if re.fullmatch(r"\d{4}-\d{2}-\d{2}", path.stem)}
        if days and day < max(days):
            print(f"L’édition reçue ({day}) précède la dernière archive ({max(days)}).")
            return

        papers = select_papers(entry for date, entry in dated_entries if date == day)
        body = "\n".join(map(paper_html, papers)) or "<p>Aucun article retenu pour cette édition.</p>"
        archives.mkdir(exist_ok=True)
        days.add(day)
        ordered_days = sorted(days, reverse=True)
        previous = ordered_days[1] if len(ordered_days) > 1 else None
        listing = "\n".join(f'<li><a href="{date}.html">{date}</a></li>'
                            for date in ordered_days)
        heading = f'Édition du <time datetime="{day}">{day}</time>'
        write_page(archives / f"{day}.html", page(
            day, heading, body, archive_navigation(previous=previous),
            downloads=bool(papers), home="../"))
        if previous:
            path = archives / f"{previous}.html"
            older = ordered_days[2] if len(ordered_days) > 2 else None
            previous_html = path.read_text(encoding="utf-8")
            navigation = archive_navigation(previous=older, following=day)
            updated = re.sub(r'(<div class="nav-links">).*?(</div>)',
                             lambda match: match[1] + navigation + match[2], previous_html, count=1)
            if updated != previous_html:
                write_page(path, updated)
        write_page(archives / "index.html", page(
            "Archives", "Archives", f"<ul>{listing}</ul>",
            '<a class="nav-arrow" href="../" aria-label="Dernière édition" '
            'title="Dernière édition">↑</a>', home="../"))
        write_page(output_dir / "index.html", page(
            day, heading, body, f'<a href="archives/{day}.html">Lien permanent</a>'
                               '<a href="archives/">Archives</a>'
                               + edition_pager(previous=previous, prefix="archives/"),
            downloads=bool(papers)))
        print(f"Édition du {day} publiée dans {output_dir} ({len(papers)} articles).")
    finally:
        os.close(directory)
