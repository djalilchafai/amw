# AMW · arXiv Math Watch

AMW monitors the daily arXiv announcements in mathematics. It ranks new
submissions and cross-listings by relevance to your keywords and puts papers by
followed authors first. It publishes a static HTML page each day, with a dated
archive.

![AMW edition built from the fictional example settings](docs/screenshot.png)

AMW requires Python 3.11 or later on a Unix-like system. It uses only the
standard library. It is released under the [MIT licence](LICENSE).

## Local settings

Your watchlist stays in an owner-only private directory, outside the repository
and outside the published site. A typical web site layout is:

```text
site/
├── htdocs/amw/          public pages, served at /amw/
└── amw-private/         owner-only (0700)
    ├── settings.json    your watchlist (0600)
    └── cron.log         log of the last runs (0600)
```

[`settings.example.json`](settings.example.json) is a fictional watchlist for
logic, with invented author names.

| Key | Meaning |
| --- | --- |
| `output_dir` | Public directory for the pages. A relative path is resolved from the settings file's directory, for example `../htdocs/amw`. |
| `categories` | arXiv categories eligible for keyword scoring. |
| `bonus_categories` | One more point for eligible papers in these categories. |
| `high_keywords`, `medium_keywords` | The two keyword priority levels. A trailing asterisk matches a word prefix. |
| `authors` | Followed authors, written “Given name Family name”. |

## Installation

```sh
git clone https://github.com/djalilchafai/amw.git /absolute/path/to/amw
install -d -m 0700 /absolute/path/to/site/amw-private
install -m 0600 /absolute/path/to/amw/settings.example.json /absolute/path/to/site/amw-private/settings.json
```

Edit `settings.json`, then try it in the terminal without publishing:

```sh
/usr/bin/python3 /absolute/path/to/amw/amw.py --config /absolute/path/to/site/amw-private/settings.json --stdout
```

## Daily publication with cron

[`amw-cron.sh`](amw-cron.sh) takes the private directory, reads its
`settings.json` and publishes to its `output_dir` with web-readable permissions.
Add the line from [`crontab.example`](crontab.example) with `crontab -e`:

```cron
0 8 * * * /absolute/path/to/amw/amw-cron.sh /absolute/path/to/site/amw-private >> /absolute/path/to/site/amw-private/cron.log 2>&1
```

If the web server is another machine, append your synchronization command to
the same line, for example `; unison PROFILE -batch` or `; rsync -a site/htdocs/ server:/var/www/htdocs/`.
Set `ARXIV_CONTACT_EMAIL` to give arXiv an optional contact address.

## Published editions

The site contains the latest edition (`index.html`) and a dated archive
(`archives/`). Edition dates come from the arXiv bulletin. Rerunning the same
bulletin updates its edition. If a feed cannot be read or is truncated, the
previous edition stays online and the command reports the failure. It also
fails when the feeds are empty on a weekday: arXiv rebuilds them shortly after
midnight in New York, so run the command later than that (an arXiv holiday
gives the same failure). Empty feeds are normal on Saturdays and Sundays.

Higher-scoring titles are darker and have a longer filled bar beside them.
Hover over a title or focus it with the keyboard to see its score out of 5.
**Fiche** opens the arXiv record, **HTML** the full text in HTML, **Abstract**
the abstract, and **PDF** downloads the file from arXiv, named
`Family names - Title - arXiv_ID.pdf`. MathJax, loaded from jsDelivr, renders
TeX formulas in titles and abstracts.

## Tests

```sh
python3 -m unittest discover -s tests
```
