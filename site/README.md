# The website

`index.html` and `site/` are the page at https://achrefdjelid.github.io/ashref-os. It is plain HTML, CSS and JavaScript:
nothing is built and nothing is loaded from other servers, except the newest release, which it asks GitHub for.

- `tools/release.py repo` copies this folder into every signed repository, next to `dists/` and `pool/`. The list of
  packages with the signing key is `updates.html`. Don't name anything here `dists`, `pool` or `updates.html`.
- `site/walls`, `site/shots` and `site/apps` are pictures taken from the running system, `site/icons` its logos and application icons.
- `site/looks.css` holds the colours of the eleven templates, taken from `src/ashref/core/looks.py`.
- Every text stands in `index.html` in English, with the Arabic beside it in `data-ar`; the names of the templates and
  applications are in `site/site.js`.
- `site/news.json` is not in this folder: `tools/release.py` writes it from `CHANGELOG.md` each time the site is published,
  so a new version shows up on the page by itself. The download button asks GitHub for the newest release; a version whose image
  is not there yet is not announced.
- The pictures and the film show version 4.7.2 as it runs. The film's camera moves, music and sounds were made for it.
