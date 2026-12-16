#!/usr/bin/env python3
"""Validate numbered lab sections against the Galaxy Labs schema."""

import glob

import yaml
from labs_engine.labs.lab_schema import LabSectionSchema


def walk_tabs(tabs, prefix=""):
    """Yield (tab_path, subsections) for all tabs with subsection content."""
    for tab in tabs:
        tab_path = f"{prefix}{tab.id}"
        content = tab.content
        if isinstance(content, dict) and "subsections" in content:
            yield tab_path, content["subsections"]
        elif isinstance(content, dict) and "tabs" in content:
            yield from walk_tabs(content["tabs"], prefix=f"{tab_path}/")


total = 0
for f in sorted(glob.glob("sections/[0-9]*.yml")):
    data = yaml.safe_load(open(f))
    s = LabSectionSchema.model_validate(data)
    tab_reports = []
    tool_count = 0
    for tab_path, subsections in walk_tabs(s.tabs):
        subs = [(x.id, len(x.content)) for x in subsections]
        tab_reports.append((tab_path, subs))
        if tab_path == "tools" or tab_path.endswith("/tools"):
            tool_count += sum(count for _, count in subs)
    if tab_reports:
        total += tool_count
        print(f"{f}: OK ({tool_count} tool entries) {tab_reports}")
    else:
        print(f"{f}: OK (no tools subsections)")
print("total tool entries across sections:", total)
