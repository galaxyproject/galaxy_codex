#!/usr/bin/env python3
"""Update the Workflow4Metabolomics Publications tab.

Fetches Metabolomics publications from the public Galaxy Zotero Group
Library using the Zotero Web API search endpoint and rewrites the
``publications`` tab of the Getting started section file.

Publications are sorted in anti-chronological order (most recent first).
The section file is rewritten with ruamel.yaml so comments, other tabs, and
formatting are preserved. An existing publications tab is replaced in place;
a missing tab is appended.

Usage (from anywhere):

    python scripts/update_publications.py
    python scripts/update_publications.py --dry-run
    python scripts/update_publications.py --query Metabolomics
"""

import argparse
import json
import re
import urllib.parse
import urllib.request
from pathlib import Path

from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap, CommentedSeq
from ruamel.yaml.scalarstring import LiteralScalarString

LAB_DIR = Path(__file__).resolve().parent.parent
DEFAULT_SECTION = LAB_DIR / "sections" / "1_data_import_and_preparation.yml"

ZOTERO_API_URL = "https://api.zotero.org/groups/{library_id}/items"
ZOTERO_LIBRARY_ID = "1732893"
ZOTERO_LIBRARY_URL = "https://www.zotero.org/groups/1732893/galaxy/library"
ZOTERO_QUERY = "Metabolomics"

PUBLICATIONS_TAB_ID = "publications"
PUBLICATIONS_TAB_TITLE = "Publications"
PUBLICATIONS_HEADING = (
    "Metabolomics publications from the "
    f"[Galaxy Zotero Group Library]({ZOTERO_LIBRARY_URL}) matching the search "
    f"term `{ZOTERO_QUERY}`, sorted from most to least recent. "
    "This list is updated automatically."
)

USER_AGENT = "galaxy-codex-w4m-publications-updater"
EXCLUDED_ITEM_TYPES = {"attachment", "note", "annotation"}
MONTHS = {
    "january": 1,
    "february": 2,
    "march": 3,
    "april": 4,
    "may": 5,
    "june": 6,
    "july": 7,
    "august": 8,
    "september": 9,
    "october": 10,
    "november": 11,
    "december": 12,
}


def clean_text(value):
    """Return a whitespace-normalized single-line string."""
    if value is None:
        return ""
    return re.sub(r"\s+", " ", str(value)).strip()


def fetch_json(url, timeout=60):
    """Fetch a JSON document from a URL."""
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.load(response), response.headers.get("Total-Results")


def fetch_zotero_items(
    library_id=ZOTERO_LIBRARY_ID,
    query=ZOTERO_QUERY,
    limit=100,
    timeout=60,
):
    """Fetch all Zotero items matching the query, handling pagination."""
    items = []
    start = 0
    total = None
    api_url = ZOTERO_API_URL.format(library_id=library_id)
    while True:
        params = {
            "q": query,
            "format": "json",
            "limit": limit,
            "start": start,
            "sort": "date",
            "direction": "desc",
        }
        url = api_url + "?" + urllib.parse.urlencode(params)
        page, total_header = fetch_json(url, timeout=timeout)
        if total_header is not None:
            total = int(total_header)
        if not page:
            break
        items.extend(page)
        start += len(page)
        if total is not None and len(items) >= total:
            break
    return items


def is_publication(item):
    """Return True for top-level bibliographic Zotero items."""
    data = item.get("data") or {}
    return data.get("itemType") not in EXCLUDED_ITEM_TYPES


def parse_date_parts(item):
    """Extract (year, month, day) from a Zotero item for sorting."""
    data = item.get("data") or {}
    value = clean_text(
        (item.get("meta") or {}).get("parsedDate") or data.get("date")
    )
    if not value:
        return (0, 0, 0)

    match = re.match(r"^(\d{4})(?:[-/](\d{1,2}))?(?:[-/](\d{1,2}))?", value)
    if match:
        year = int(match.group(1))
        month = int(match.group(2) or 0)
        day = int(match.group(3) or 0)
        return (year, month, day)

    match = re.search(
        r"(\d{1,2})\s+([A-Za-z]+)\s+(\d{4})", value
    )
    if match:
        month = MONTHS.get(match.group(2).lower(), 0)
        return (int(match.group(3)), month, int(match.group(1)))

    match = re.search(r"([A-Za-z]+)\s+(\d{1,2}),?\s+(\d{4})", value)
    if match:
        month = MONTHS.get(match.group(1).lower(), 0)
        return (int(match.group(3)), month, int(match.group(2)))

    match = re.search(r"([A-Za-z]+)\s+(\d{4})", value)
    if match:
        month = MONTHS.get(match.group(1).lower(), 0)
        return (int(match.group(2)), month, 0)

    match = re.search(r"(\d{4})", value)
    if match:
        return (int(match.group(1)), 0, 0)

    return (0, 0, 0)


def format_creators(data):
    """Format Zotero creators as an author string."""
    creators = data.get("creators") or []
    authors = [
        creator
        for creator in creators
        if creator.get("creatorType") in (None, "", "author")
    ]
    if not authors:
        authors = creators

    names = []
    for creator in authors:
        if creator.get("name"):
            name = clean_text(creator.get("name"))
        else:
            name = clean_text(
                " ".join(
                    part
                    for part in (
                        creator.get("firstName"),
                        creator.get("lastName"),
                    )
                    if part
                )
            )
        if name:
            names.append(name)
    return ", ".join(names)


def publication_venue(data):
    """Return the first available venue/publication field."""
    for key in (
        "publicationTitle",
        "bookTitle",
        "proceedingsTitle",
        "websiteTitle",
        "publisher",
    ):
        value = clean_text(data.get(key))
        if value:
            return value
    return ""


def publication_link(item):
    """Return the best available link for a Zotero publication."""
    data = item.get("data") or {}
    doi = clean_text(data.get("DOI"))
    if doi:
        if doi.lower().startswith(("http://", "https://")):
            return doi
        return f"https://doi.org/{doi}"
    url = clean_text(data.get("url"))
    if url:
        return url
    return clean_text(
        ((item.get("links") or {}).get("alternate") or {}).get("href")
    )


def build_publication_item(item):
    """Build a lab tab item from a Zotero item."""
    data = item.get("data") or {}
    title = clean_text(data.get("title")) or "Untitled publication"

    metadata = []
    authors = format_creators(data)
    if authors:
        metadata.append(f"- **Authors:** {authors}")
    venue = publication_venue(data)
    if venue:
        metadata.append(f"- **Published in:** {venue}")
    date = clean_text(
        (item.get("meta") or {}).get("parsedDate") or data.get("date")
    )
    if date:
        metadata.append(f"- **Date:** {date}")

    result = {
        "title_md": title,
        "description_md": "\n".join(metadata) or "Publication from the Galaxy Zotero Group Library.",
    }
    link = publication_link(item)
    if link:
        result["button_link"] = link
        result["button_tip"] = "View publication"
        result["button_icon"] = "view"
    return result


def publications_to_items(items):
    """Filter, sort anti-chronologically, and build tab items."""
    publications = [item for item in items if is_publication(item)]
    sorted_publications = sorted(
        publications,
        key=parse_date_parts,
        reverse=True,
    )
    return [build_publication_item(item) for item in sorted_publications]


def build_content(items):
    """Build a ruamel CommentedSeq of tab items."""
    content = CommentedSeq()
    for item in items:
        item_map = CommentedMap()
        for key, value in item.items():
            if key in ("title_md", "description_md") and "\n" in str(value):
                value = LiteralScalarString(str(value))
            item_map[key] = value
        content.append(item_map)
    return content


def upsert_tab(data, tab_id, title, heading_md, items):
    """Create or replace one tab of a section mapping."""
    tabs = data.get("tabs")
    if tabs is None:
        tabs = CommentedSeq()
        data["tabs"] = tabs

    tab = next((existing for existing in tabs if existing.get("id") == tab_id), None)
    if tab is None:
        tab = CommentedMap()
        tab["id"] = tab_id
        tabs.append(tab)

    tab["title"] = title
    tab["heading_md"] = heading_md
    tab["content"] = build_content(items)


def update_section(
    section_path=DEFAULT_SECTION,
    items=None,
    dry_run=False,
):
    """Update the Publications tab in the Getting started section YAML file."""
    section_path = Path(section_path)
    ryaml = YAML()
    ryaml.preserve_quotes = True
    ryaml.width = 1000
    ryaml.indent(mapping=2, sequence=4, offset=2)
    with section_path.open(encoding="utf-8") as handle:
        data = ryaml.load(handle)

    if data is None:
        raise ValueError(f"{section_path}: file is empty")

    upsert_tab(
        data,
        PUBLICATIONS_TAB_ID,
        PUBLICATIONS_TAB_TITLE,
        PUBLICATIONS_HEADING,
        items or [],
    )

    count = len(items or [])
    if dry_run:
        return count

    with section_path.open("w", encoding="utf-8") as handle:
        ryaml.dump(data, handle)

    return count


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--section",
        type=Path,
        default=DEFAULT_SECTION,
        help=f"section YAML to update (default: {DEFAULT_SECTION})",
    )
    parser.add_argument(
        "--library-id",
        default=ZOTERO_LIBRARY_ID,
        help=f"Zotero group library ID (default: {ZOTERO_LIBRARY_ID})",
    )
    parser.add_argument(
        "--query",
        default=ZOTERO_QUERY,
        help=f"Zotero search term (default: {ZOTERO_QUERY})",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="report what would be written without modifying the section file",
    )
    args = parser.parse_args(argv)

    zotero_items = fetch_zotero_items(
        library_id=args.library_id,
        query=args.query,
    )
    items = publications_to_items(zotero_items)
    count = update_section(
        section_path=args.section,
        items=items,
        dry_run=args.dry_run,
    )
    action = "would update" if args.dry_run else "updated"
    print(f"{action} {args.section}: {count} publications")


if __name__ == "__main__":
    main()
