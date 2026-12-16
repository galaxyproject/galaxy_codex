#!/usr/bin/env python3
"""Validate numbered lab sections against the Galaxy Labs schema."""

import glob

import yaml
from labs_engine.labs.lab_schema import LabSectionSchema

NON_TOOL_SUBSECTIONS = {"overview", "workflows", "tutorials"}

total = 0
for f in sorted(glob.glob("sections/[0-9]*.yml")):
    data = yaml.safe_load(open(f))
    s = LabSectionSchema.model_validate(data)
    tab_reports = []
    tool_count = 0
    for tab in s.tabs:
        content = tab.content
        if isinstance(content, dict) and "subsections" in content:
            subs = [(x.id, len(x.content)) for x in content["subsections"]]
            tab_reports.append((tab.id, subs))
            tool_count += sum(
                count for sub_id, count in subs
                if sub_id not in NON_TOOL_SUBSECTIONS
            )
    if tab_reports:
        if len(tab_reports) == 1 and tab_reports[0][0] == "tools":
            subs = tab_reports[0][1]
            n = sum(c for _, c in subs)
            total += n
            print(f"{f}: OK ({n} tool entries) {subs}")
        else:
            total += tool_count
            print(f"{f}: OK (tabs with subsections) {tab_reports}")
    else:
        print(f"{f}: OK (no tools subsections)")
print("total tool entries across sections:", total)
