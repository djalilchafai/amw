"""HTML publishing and archives for arXiv Math Watch."""

import base64
import datetime as dt
import fcntl
import html
import os
from pathlib import Path
import re
import tempfile
from urllib.parse import quote
from zoneinfo import ZoneInfo

from pdf_names import pdf_filename


def today():
    """Today's date at arXiv (New York)."""
    return dt.datetime.now(ZoneInfo("America/New_York")).date()


def favicon_link():
    """Embed favicon.png in each page so archives need no extra file."""
    path = Path(__file__).with_name("favicon.png")
    if not path.is_file():
        return ""
    data = base64.b64encode(path.read_bytes()).decode("ascii")
    return f'<link rel="icon" type="image/png" href="data:image/png;base64,{data}">'


FAVICON_LINK = favicon_link()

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
.edition-heading { font-size: 1rem; margin: 0; }
h3 { font-size: 1.35rem; margin: 0 0 .5rem; }
h3[data-score] { display: grid; grid-template-columns: 2.4rem minmax(0, 1fr);
                 justify-items: start; gap: .55rem; }
h3[data-score]::before {
    content: ""; width: 100%; height: .5rem; margin-block-start: .42em; border-radius: .15rem;
    background: linear-gradient(to right, currentColor var(--score-fill),
                                #dedbd2 var(--score-fill));
}
h3[data-score="0"] { --score-fill: 0%; color: #707070; }
h3[data-score="1"] { --score-fill: 20%; color: #686868; }
h3[data-score="2"] { --score-fill: 40%; color: #606060; }
h3[data-score="3"] { --score-fill: 60%; color: #575757; }
h3[data-score="4"] { --score-fill: 80%; color: #292929; }
h3[data-score="5"] { --score-fill: 100%; color: #000000; }
.paper-title { position: relative; display: inline-block; }
.paper-score { position: absolute; z-index: 1; inset-block-end: 100%; inset-inline-start: 0;
               visibility: hidden; width: max-content; padding: .2rem .45rem;
               border: 1px solid #b3c2b9; border-radius: .3rem;
               background: #f7f5ef; font: .9rem system-ui, sans-serif; }
.paper-title:hover .paper-score, .paper-title:focus-visible .paper-score { visibility: visible; }
a { color: #1a584a; text-underline-offset: .17em; }
a:focus-visible, button:focus-visible, .paper-title:focus-visible {
    outline: 2px solid currentColor; outline-offset: 3px;
}
article { border-top: 1px solid #c8d1c9; padding: .8rem 0; overflow-wrap: anywhere; }
main > article:first-child { border-top: 0; }
article p { margin: .25rem 0; }
.paper-links { display: flex; flex-wrap: wrap; align-items: baseline;
               gap: .25rem 1rem; margin-top: .45rem; }
.summary-toggle { color: #1a584a; background: #e8eee8; border: 1px solid #b3c2b9;
                  border-radius: .3rem; padding: .12em .5em; font: inherit; cursor: pointer; }
.summary-toggle:hover { background: #dce8df; }
p.abstract { max-width: 95ch; margin-top: .55rem; }
mjx-container[display="true"] { overflow-x: auto; overflow-y: hidden; }
.meta { color: #40564e; font-size: .9rem; }
"""

MATHJAX = """<script>
window.MathJax = {
    loader: {load: ["ui/safe"]},
    tex: {inlineMath: {"[+]": [["$", "$"]]}},
    startup: {elements: [".paper-title", ".abstract"]},
    options: {
        safeOptions: {allow: {URLs: "none", classes: "none", cssIDs: "none", styles: "none"}}
    }
};
</script>
<script defer src="https://cdn.jsdelivr.net/npm/mathjax@4.1.3/tex-chtml.js"></script>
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
    status.textContent = "Preparing the PDF…";
    try {
        const response = await fetch(link.href, {credentials: "omit"});
        if (!response.ok || !response.headers.get("content-type")?.startsWith("application/pdf")) {
            throw new Error("PDF unavailable");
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
        status.textContent = "Download unavailable. ";
        const direct = document.createElement("a");
        direct.href = link.href;
        direct.textContent = "Open the PDF on arXiv";
        status.append(direct);
    } finally {
        link.removeAttribute("aria-busy");
    }
});
"""


# Sister watch sites, linked from the header when they are published next to
# this one (same parent directory); nothing is shown when none is found.
WATCH_SITES = (("aim", "AIM", "AI & Maths Watch"), ("amw", "AMW", "arXiv Math Watch"),
               ("tcw", "TCW", "Tau Ceti Watch"))
WATCH_SITES_SPAN = re.compile(r'<span class="watch-sites">.*?</span>\n?')


def watch_sites(output_dir, prefix):
    """Links to the sister sites found next to output_dir; prefix leads from a page to its parent."""
    found = {name for name, _, _ in WATCH_SITES
             if name != "amw" and (output_dir.parent / name / "index.html").is_file()}
    if not found:
        return ""
    links = [(f'<strong title="{html.escape(title)}">{label}</strong>' if name == "amw"
              else f'<a href="{prefix}{name}/" title="{html.escape(title)}">{label}</a>')
             for name, label, title in WATCH_SITES if name == "amw" or name in found]
    return '<span class="watch-sites">' + " · ".join(links) + "</span>\n"


def refresh_watch_sites(output_dir):
    """Bring the sister-site links of every saved page up to date, archives included.

    The links have no style of their own: a page keeps the style it was written with."""
    pages = [(output_dir / "index.html", "../")]
    pages += [(path, "../../") for path in sorted((output_dir / "archives").glob("*.html"))]
    for path, prefix in pages:
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8")
        updated = WATCH_SITES_SPAN.sub("", text, count=1).replace(
            '<a class="repo-link"', watch_sites(output_dir, prefix) + '<a class="repo-link"', 1)
        if updated != text:
            write_page(path, updated)


def page(title, heading, body, navigation, has_papers=False, home="./", edition=False, sites=""):
    script = f"<script>{PAPER_SCRIPT}</script>" if has_papers else ""
    mathjax = MATHJAX if has_papers else ""
    edition_heading = f'<h2 class="edition-heading">{heading}</h2>\n' if edition else ""
    main_heading = "" if edition else f"<h2>{heading}</h2>\n"
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
{FAVICON_LINK}
<title>AMW - {title}</title>
<style>{STYLE}</style>
{mathjax}</head>
<body>
<header>
<nav aria-label="Navigation">
<h1><a href="{home}">arXiv Math Watch</a></h1>
{edition_heading}<div class="nav-links">{navigation}</div>
{sites}<a class="repo-link" href="https://github.com/djalilchafai/amw">GitHub</a>
</nav>
</header>
<main>
{main_heading}{body}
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
    cites = ""
    if paper.get("cites", []) is None:
        cites = '\n<span class="meta">Citations not checked</span>'
    elif paper.get("cites"):
        cited = html.escape("\n".join(paper["cites"]))
        cites = (f'\n<strong class="meta" title="{cited}">Cites '
                 f'{html.escape(paper["cited_author"])} ({len(paper["cites"])})</strong>')
    score = f'{paper["score"]}/5'
    if paper["score"] >= 4:
        score = f"<strong>{score}</strong>"
    return f"""<article lang="en">
<h3 data-score="{paper["score"]}"><span class="paper-title" tabindex="0" aria-describedby="score-{arxiv_id}">{title}<span class="paper-score" id="score-{arxiv_id}" role="tooltip">{score}</span></span></h3>
<p>{authors}</p>
<div class="paper-links">
<button type="button" class="summary-toggle" aria-controls="abstract-{arxiv_id}" aria-expanded="false">Abstract</button>
<a href="https://arxiv.org/pdf/{arxiv_id}" data-filename="{filename}">PDF</a>
<a href="https://arxiv.org/html/{arxiv_id}">HTML</a>
<a href="https://arxiv.org/abs/{arxiv_id}">Fiche</a>
<span class="meta">{categories}</span>{cites}
<span role="status"></span>
</div>
<p class="abstract" id="abstract-{arxiv_id}" hidden>{summary}</p>
</article>"""


def edition_pager(previous=None, following=None, prefix=""):
    links = []
    for neighbor, label, triangle, relation in ((previous, "Previous edition", "◀", "prev"),
                                                (following, "Next edition", "▶", "next")):
        if neighbor:
            links.append(f'<a class="nav-arrow" href="{prefix}{neighbor}.html" rel="{relation}" '
                         f'aria-label="{label}" title="{label}">{triangle}</a>')
        else:
            links.append(f'<span class="nav-arrow" aria-disabled="true" '
                         f'aria-label="{label} unavailable" title="{label} unavailable">'
                         f'{triangle}</span>')
    return ('<span class="edition-pager" role="group" aria-label="Browse editions">'
            + "".join(links) + "</span>")


def archive_navigation(previous=None, following=None):
    return ('<a class="nav-arrow" href="./" aria-label="All editions" '
            'title="All editions">↑</a>' + edition_pager(previous, following))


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
            raise RuntimeError("another AMW publication is in progress") from error
        # Saved pages follow the sister sites even when no edition is published.
        refresh_watch_sites(output_dir)
        top, deep = watch_sites(output_dir, "../"), watch_sites(output_dir, "../../")

        entries, failed = fetch_entries()
        if failed:
            raise RuntimeError(f"edition not published due to incomplete feeds: {', '.join(failed)}")

        atom = "{http://www.w3.org/2005/Atom}"
        dated_entries = [(entry.findtext(f"{atom}published", "")[:10], entry) for entry in entries]
        dates = [date for date, _ in dated_entries if re.fullmatch(r"\d{4}-\d{2}-\d{2}", date)]
        if not dates:
            # arXiv announces nothing on Saturdays and Sundays (New York time): an empty
            # feed is then normal. On other days it has not been rebuilt yet (run later)
            # or arXiv is on holiday: report it.
            if today().weekday() < 5:
                raise RuntimeError("no dated edition in the arXiv feeds "
                                   "(feed not rebuilt yet, or arXiv holiday)")
            print("No dated edition found in the arXiv feeds (weekend).")
            return
        day = dt.date.fromisoformat(max(dates)).isoformat()

        archives = output_dir / "archives"
        days = {path.stem for path in archives.glob("*.html")
                if re.fullmatch(r"\d{4}-\d{2}-\d{2}", path.stem)}
        if days and day < max(days):
            print(f"The received edition ({day}) is older than the latest archive ({max(days)}).")
            return

        papers = select_papers(entry for date, entry in dated_entries if date == day)
        body = "\n".join(map(paper_html, papers)) or "<p>No papers selected for this edition.</p>"
        archives.mkdir(exist_ok=True)
        days.add(day)
        ordered_days = sorted(days, reverse=True)
        previous = ordered_days[1] if len(ordered_days) > 1 else None
        listing = "\n".join(f'<li><a href="{date}.html">{date}</a></li>'
                            for date in ordered_days)
        heading = f'Edition for <time datetime="{day}">{day}</time>'
        write_page(archives / f"{day}.html", page(
            day, heading, body, archive_navigation(previous=previous),
            has_papers=bool(papers), home="../", edition=True, sites=deep))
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
            '<a class="nav-arrow" href="../" aria-label="Latest edition" '
            'title="Latest edition">↑</a>', home="../", sites=deep))
        write_page(output_dir / "index.html", page(
            day, heading, body, f'<a href="archives/{day}.html">Permalink</a>'
                               '<a href="archives/">Archives</a>'
                               + edition_pager(previous=previous, prefix="archives/"),
            has_papers=bool(papers), edition=True, sites=top))
        print(f"Published the {day} edition to {output_dir} ({len(papers)} papers).")
    finally:
        os.close(directory)
