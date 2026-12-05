# PRD: carver.click/art

## Goal
A static art encyclopedia at carver.click/art: browse ~100 classical masters (c. 1400–1900), open any painting or sculpture, and read a short summary with a facts box. Artist pages are galleries of works, not biographies.

## Features
- Artist list: ~100 most influential painters and sculptors, 1400–1900, read from `artists.txt` (one Wikidata ID per line) [NEED: confirm final list]
- Catalog: every painting and sculpture Wikidata lists for each artist (no drawings, prints, frescoes)
- Home (`/art/`): search bar, then grid of all artists, each with one famous work as thumbnail
- Artist page (`/art/<artist>/`): artist name, then grid of works sorted newest to oldest; undated works last
- Work page (`/art/<artist>/<work>/`): image, essay, facts box, sources list
- Image: click opens full-resolution file on Wikimedia Commons
- Essay: max 200 words, written by Claude API strictly from the fetched source text
- Essay generated only when an English Wikipedia article or museum description exists; otherwise page shows image + facts box only
- Facts box (paintings): title, artist, year, medium, dimensions, location, movement
- Facts box (sculptures): title, artist, year, material, height, location, movement
- Missing facts are omitted, never guessed
- Sources: linked list under each essay (Wikipedia article, museum page, Wikidata item)
- Photo credit under each image from Commons metadata (author + license)
- Footer on every page: "Text adapted from Wikipedia, CC BY-SA 4.0"
- Search: one box matching artist names and work titles only; suggestions as you type; tolerates partial and misspelled input; "No artist or painting found" when empty

## Behaviour
- Build script runs locally; the site never calls an AI or API at runtime
- Facts and catalog from Wikidata SPARQL; text from Wikipedia API; images hotlinked from Wikimedia Commons (not stored in repo): ~300px thumbnails in grids, ~1200px on work pages
- Script caches all fetched data and generated essays; re-runs skip finished works and resume after a crash
- Duplicate titles get unique slugs (append year, then Wikidata ID)
- Output is plain HTML written into the `/art` folder of the existing carver.click repo; home `index.html` links to it via the "Art" button
- Style matches home page: white background, black Helvetica, underlined links, 1px black borders; no shadows, rounding, gradients or animation; images are the only color
- Pages work without JavaScript except search suggestions
- Site does not mention that summaries are AI-generated

## Out of Scope (for now)
- User accounts, favorites, saved collections
- Comments or ratings
- Artists after ~1900
- Drawings, prints, frescoes
- Languages other than English
- Artist biographies or timelines
- Live AI / chat on the site
