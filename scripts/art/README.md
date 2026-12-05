# carver.click/art build

Generates the static pages in `/art` from Wikidata and Wikimedia Commons.
The site itself makes no API calls; only this script does, on your machine.

```
pip install -r scripts/art/requirements.txt
python scripts/art/build.py all
```

`all` runs these stages in order (each can also be run alone):

| stage     | what it does |
|-----------|--------------|
| `catalog` | For each artist in `artists.txt`, every Wikidata item with that creator that is a painting or sculpture (frescoes, murals, drawings, prints, monograms and signatures excluded). |
| `facts`   | Title, date, medium/material, size, location and movement for each work, plus labels for the things they refer to. |
| `commons` | Thumbnail (330px) and page image (1280px) URLs, and the author and license for the photo credit. |
| `render`  | Writes `art/index.html`, one page per artist and work, `search-index.json`, CSS and JS. Pages no longer produced are deleted. |

Everything fetched is cached in `.art-cache/` (git-ignored), so a second run
only fetches what's new, and a crashed run picks up where it stopped. Use
`--refresh` on `catalog` to re-query artists already cached. To rebuild data
from scratch, delete `.art-cache/`.

Each artist shows their 100 most popular works that have an image, ranked by
how many Wikipedia language editions have an article on the work.
`--max-works N` changes the cap (`0` = every work).

Options: `--only Q5598` (repeatable) limits a stage to some artists. Rendering
with `--only` doesn't delete other pages.

Wikimedia rate-limits anonymous clients; a full run takes a few hours. Setting
`ART_BUILD_CONTACT` (a URL or email) adds it to the User-Agent, which Wikimedia
asks of automated clients and which usually means fewer 429 responses.

`artists.txt` holds one Wikidata ID per line (`#` starts a comment).
`build.py draft-artists` writes a ranked candidate list to `artists.draft.txt`.

Rules the pages follow:
- Facts only come from Wikidata; anything missing is left out.
- Paintings dated after the artist's death are left out (copies credited to them).
- Works are listed newest first; undated works last.
- Duplicate titles get the year appended to the URL, then the Wikidata ID.
