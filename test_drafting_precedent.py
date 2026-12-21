"""F-131 Phase 5 — user-owned precedent / grounds / prayer library."""

from __future__ import annotations

import json

import pytest

from core.drafting.document import Block, DraftDocument, Section
from core.drafting.precedent import PrecedentLibrary
from core.drafting.store import DraftStore


def _library(tmp_path):
    store = DraftStore(tmp_path / "drafting.db")
    return store, PrecedentLibrary(store)


def test_library_crud_filters_approval_rating_usage(tmp_path):
    store, lib = _library(tmp_path)
    try:
        g1 = lib.add("ground", "Jurisdiction ground",
                     "The notice dated {{order_date}} is without jurisdiction.",
                     tags=["jurisdiction", "notice"], forum="ITAT",
                     act="Income Tax Act", section="148", issue="jurisdiction",
                     year=2026, outcome="allowed")
        g2 = lib.add("prayer", "Delete demand",
                     "Prayed that demand of {{demand_amount}} be deleted.",
                     tags=["demand"], approved=True, rating=4)
        s1 = lib.add("submission", "Natural justice submission",
                     "No opportunity of hearing was granted to {{client_name}}.",
                     tags=["hearing"])
        assert lib.count() == 3
        assert lib.get(g1["id"])["title"] == "Jurisdiction ground"
        assert lib.get("missing") is None
        assert len(lib.list_items(kind="ground")) == 1
        assert len(lib.list_items(kind="prayer")) == 1
        assert len(lib.list_items(tags=["jurisdiction"])) == 1
        assert len(lib.list_items(tags=["jurisdiction", "notice"])) == 1
        assert len(lib.list_items(tags=["jurisdiction", "demand"])) == 0
        assert len(lib.list_items(approved_only=True)) == 1
        assert len(lib.list_items(search="hearing")) == 1
        assert len(lib.list_items(search="itat")) == 1

        updated = lib.update(g1["id"], title="Updated ground", tags="a,b",
                             rating=5)
        assert updated["title"] == "Updated ground"
        assert updated["tags"] == ["a", "b"]
        assert updated["rating"] == 5
        approved = lib.approve(g1["id"], True)
        assert approved["approved"] is True
        assert lib.approve(g1["id"], False)["approved"] is False
        assert lib.rate(g2["id"], 2)["rating"] == 2
        assert lib.rate(g2["id"], 99)["rating"] == 5
        used = lib.record_usage(g1["id"])
        assert used["usage_count"] == 1
        assert lib.record_usage(g1["id"])["usage_count"] == 2
        assert lib.delete(s1["id"]) is True
        assert lib.delete(s1["id"]) is False
        assert lib.get(s1["id"]) is None
        with pytest.raises(ValueError):
            lib.add("ground", "Empty", "   ")
    finally:
        store.close()


def test_duplicate_conflict_detection_and_persistence(tmp_path):
    store, lib = _library(tmp_path)
    try:
        a = lib.add("ground", "Ground A", "Same text clause here.")
        b = lib.add("ground", "Ground B", "  same   TEXT clause here. ")
        c = lib.add("ground", "Ground C", "Different text here.")
        d = lib.add("ground", "Ground C", "Another text for same title.")
        report = lib.duplicate_conflicts()
        dup_ids = {i["id"] for i in report["duplicates"]}
        assert dup_ids == {a["id"], b["id"]}
        conflicting_ids = {i["id"] for group in report["conflicting"]
                           for i in group}
        assert conflicting_ids == {c["id"], d["id"]}
        # Reopen persists items.
        store.close()
        store = DraftStore(tmp_path / "drafting.db")
        lib = PrecedentLibrary(store)
        assert lib.count() == 4
        assert lib.get(a["id"])["text"] == "Same text clause here."
    finally:
        store.close()


def test_export_import_and_seed_standard(tmp_path):
    store, lib = _library(tmp_path)
    try:
        lib.add("ground", "Jurisdiction", "Notice is bad.", tags=["x"],
                approved=True, rating=3)
        lib.add("prayer", "Allow appeal", "Appeal may be allowed.", tags=["y"])
        exported = lib.export_json()
        data = json.loads(exported)
        assert data["schema"] == 1 and len(data["items"]) == 2
        # Import into fresh library skips duplicates.
        store2 = DraftStore(tmp_path / "drafting2.db")
        try:
            lib2 = PrecedentLibrary(store2)
            report = lib2.import_json(exported)
            assert report == {"added": 2, "skipped": 0}
            report2 = lib2.import_json(exported)
            assert report2 == {"added": 0, "skipped": 2}
            assert lib2.count() == 2
            imported = next(i for i in lib2.list_items()
                            if i["title"] == "Jurisdiction")
            assert imported["approved"] is True
            assert imported["rating"] == 3
            assert imported["tags"] == ["x"]
        finally:
            store2.close()

        added = lib.seed_standard()
        assert added >= 10
        assert lib.seed_standard() == 0
        assert any(i["kind"] == "prayer" for i in lib.list_items())
        assert any(i["kind"] == "ground" for i in lib.list_items())
    finally:
        store.close()


def test_insert_into_draft_resolves_variables_and_counts_usage(tmp_path):
    store, lib = _library(tmp_path)
    try:
        ground = lib.add(
            "ground", "Demand ground",
            "The demand of {{demand_amount}} for {{client_name}} is bad.")
        prayer = lib.add("prayer", "Prayer", "Pray that {{client_name}} succeed.")
        doc = DraftDocument(title="Draft", sections=[
            Section(title="Facts", blocks=[Block.paragraph("Facts")],
                    meta={"section_key": "facts", "included": True}),
            Section(title="Grounds of Appeal",
                    blocks=[Block.numbered("Existing ground")],
                    meta={"section_key": "grounds", "included": True}),
            Section(title="Prayer", blocks=[Block.paragraph("Old prayer")],
                    meta={"section_key": "prayer", "included": True}),
        ])
        doc.meta["case_details"] = {
            "values": {"client_name": "Sample Client",
                       "demand_amount": "125000"},
            "locked": [], "approved": []}
        result = lib.insert_into_draft(doc, ground["id"])
        assert lib.get(ground["id"])["usage_count"] == 1
        grounds = next(s for s in result.sections
                       if s.meta.get("section_key") == "grounds")
        added = grounds.blocks[-1]
        assert added.kind == "numbered_item"
        assert added.text == "The demand of 125000 for Sample Client is bad."
        assert added.meta["precedent_id"] == ground["id"]
        # Original document untouched.
        orig_grounds = next(s for s in doc.sections
                            if s.meta.get("section_key") == "grounds")
        assert len(orig_grounds.blocks) == 1

        result2 = lib.insert_into_draft(result, prayer["id"])
        prayer_sec = next(s for s in result2.sections
                          if s.meta.get("section_key") == "prayer")
        assert any("Pray that Sample Client succeed." in b.text
                   for b in prayer_sec.blocks)
        # Inserting into a doc without the section creates it.
        plain = DraftDocument(title="Plain", sections=[])
        result3 = lib.insert_into_draft(plain, prayer["id"])
        assert any(s.title == "Prayer" for s in result3.sections)
        with pytest.raises(KeyError):
            lib.insert_into_draft(doc, "missing")
    finally:
        store.close()
