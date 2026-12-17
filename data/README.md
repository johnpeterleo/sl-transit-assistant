# SL data

From the repository root, activate the virtual environment and run:

```bash
python3 data/download.py
```

The downloader reads [sources.json](sources.json), splits the Swedish and English conditions PDFs into chapters with `pypdf`, and extracts article text from the listed SL webpages. It holds PDFs in `raw/` and removes them after a successful export. Generated files are ignored by Git.

## Sources and refreshes

[sources.json](sources.json) lists every URL fetched, including the official conditions, standard passes, school and leisure tickets, Arlanda tickets, discounts, compensation, and accessibility. The fare collection is scoped to SL passenger tickets. Combined UL/SL fares, separate Waxholmsbolaget fares, and institutional purchases are outside the collection.

To add a source, set its `format` (`pdf` or `webpage`), `language`, `filename`, and `url` in the source list. Rerun the same command to refresh the webpages. Update the PDF URLs when SL publishes new editions. Check validity dates for school and holiday tickets, since a recent download can still describe a past term.

## Using the JSON

**Index either `documents_sv/` or `documents_en/` once.** Each folder contains the same bilingual collection, including Swedish originals where SL's English pages give fewer details.

Index `title` and `text`, and retain `source.url` and `source.language` for citations and language preference. PDF records include `chapter` and `pages`. Web records include `retrieved_at` in UTC. Ticket prices appear in the article text.

See [the live API reference](../src/README.md) for departures, routes, and disruptions.
