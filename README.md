# AMW — arXiv Math Watch

AMW monitors arXiv announcements in mathematics. It ranks new submissions and
cross-listings by relevance and puts papers by followed authors first. Categories,
keywords, and authors are configured in a local JSON file outside both the
repository and the published site.
[`settings.example.json`](settings.example.json) shows a fictional watchlist
for logic with invented author names.

- `categories` lists the arXiv categories eligible for keyword scoring.
- `bonus_categories` adds one point to eligible papers in these categories.
- `high_keywords` and `medium_keywords` define the two keyword priority levels.
  A trailing asterisk matches a word prefix.
- `authors` lists followed authors in “Given name Family name” format.

AMW requires Python 3.9 or later on a Unix-like system. It uses only the standard
library.

## Installation

Run these commands as the account that will run AMW. The repository is cloned
to `~/.local/opt/amw`. The settings and log directories are accessible only to
their owner.

```sh
install -d "$HOME/.local/opt"
git clone https://github.com/djalilchafai/amw.git "$HOME/.local/opt/amw"
install -d -m 0700 "$HOME/.config/amw" "$HOME/.local/state/amw"
install -m 0600 "$HOME/.local/opt/amw/settings.example.json" "$HOME/.config/amw/settings.json"
touch "$HOME/.local/state/amw/cron.log"
chmod 0600 "$HOME/.local/state/amw/cron.log"
```

Edit `~/.config/amw/settings.json` to choose your categories, keywords, and
authors. For a first run in the terminal, omit `--output-dir`.

```sh
/usr/bin/python3 "$HOME/.local/opt/amw/amw.py" --config "$HOME/.config/amw/settings.json"
```

If the web server runs on the same machine, create a public output directory,
such as `/srv/www/amw`, and configure the server to serve it at `/amw/`.
The AMW account owns the directory. The web server needs read access to the
pages and permission to traverse the parent directories.

```sh
sudo install -d -o "$(id -un)" -g "$(id -gn)" -m 0755 /srv/www/amw
umask 022
/usr/bin/python3 "$HOME/.local/opt/amw/amw.py" \
  --config "$HOME/.config/amw/settings.json" --output-dir /srv/www/amw
```

| File or directory | Mode | Access |
|---|---|---|
| `~/.config/amw/` and `~/.local/state/amw/` | `0700` | Owner only |
| `settings.json` and `cron.log` | `0600` | Owner read and write |
| Web directory and `archives/` | `0755` | Owner write, web server read and traverse |
| Generated HTML pages | `0644` | Owner write, web server read |

## Daily updates with cron

Open `crontab -e` as the AMW account and add the following line to publish
daily at 6:31 a.m. in the server’s time zone. Adjust `/usr/bin/python3` if needed.

```cron
31 6 * * * umask 022 && /usr/bin/python3 "$HOME/.local/opt/amw/amw.py" --config "$HOME/.config/amw/settings.json" --output-dir /srv/www/amw > "$HOME/.local/state/amw/cron.log" 2>&1
```

Check the crontab entry and read the log after the first scheduled run.

```sh
crontab -l
tail -n 30 "$HOME/.local/state/amw/cron.log"
```

The log records the most recent run. Set `ARXIV_CONTACT_EMAIL` to provide an
optional contact address.

## Published editions

The site contains the latest edition (`index.html`) and a dated archive
(`archives/`). Edition dates come from the arXiv bulletin. Rerunning the same
bulletin updates its edition. If a feed cannot be read or is truncated,
the previous edition stays online and the command reports the failure.

Higher-scoring titles are darker and have a longer filled bar beside them.
Hover over a title or focus it with the keyboard to see its score out of 5.
Scores of 4/5 and 5/5 are bold in the tooltip.
**Fiche** opens the arXiv record, and **HTML** opens the full text in HTML.
The **Abstract** button opens the abstract, and the **PDF** link downloads
the file from arXiv in the browser.
MathJax renders TeX formulas in paper titles and abstracts. The browser loads
MathJax from jsDelivr when it opens an edition with papers.
AMW applies the filename convention from the Bash alias `a` (`arXivID2PDF.py`)
to the feed metadata, producing `Family names - Title - arXiv_ID.pdf`.
If the direct download fails, the page offers to open the PDF on arXiv.

## Tests

```sh
python3 -m unittest discover -s tests
```
