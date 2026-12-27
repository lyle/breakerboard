"""Strict directory validation, lossless migrations and atomic revision handling."""
from __future__ import annotations

import asyncio
from copy import deepcopy
from datetime import date
import json
import re

LEGACY_MAX_BYTES = 2_000_000
# Version 3 adds hardware records and handle assignments. Allow room for those
# records even for directories that were already near the old 2 MB limit.
MAX_BYTES = 4_000_000
SCHEMA_VERSION = 3
ID = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")
ENTITY_ID = re.compile(r"^[a-z_][a-z0-9_]*\.[a-z0-9_]+$")
PHOTO_ID = re.compile(r"^[0-9a-f]{64}$")
AREA_ID = re.compile(r"^[a-z0-9_]{1,255}$")
KINDS = {"outlet", "light", "switch", "appliance", "equipment", "other"}


class InvalidDirectory(ValueError):
    """A document cannot be stored."""


class RevisionConflict(ValueError):
    """Another client saved first."""


def empty_document():
    return {"schema_version": SCHEMA_VERSION, "revision": 0, "panels": []}


def _check(ok, message):
    if not ok:
        raise InvalidDirectory(message)


def _keys(value, required, optional=()):
    _check(isinstance(value, dict), "Expected an object")
    _check(set(required) <= value.keys(), "Missing required fields")
    _check(value.keys() <= set(required) | set(optional), "Unknown fields")


def _text(value, field, maximum=200, required=False):
    _check(isinstance(value, str), f"{field} must be text")
    _check(len(value) <= maximum, f"{field} is too long")
    _check(not required or bool(value.strip()), f"{field} is required")


def _int(value, field, minimum, maximum):
    _check(type(value) is int and minimum <= value <= maximum,
           f"{field} must be {minimum}–{maximum}")


def _size(document, maximum):
    # Same UTF-8 compact representation used by JSON.stringify in the client.
    try:
        size = len(json.dumps(document, ensure_ascii=False, allow_nan=False,
                              separators=(",", ":")).encode("utf-8"))
    except (TypeError, ValueError, UnicodeError) as err:
        raise InvalidDirectory("Directory is not valid JSON") from err
    _check(size <= maximum, f"Directory exceeds the {maximum // 1_000_000} MB limit")


def _header(document, version):
    _keys(document, {"schema_version", "revision", "panels"})
    _check(type(document["schema_version"]) is int and document["schema_version"] == version,
           "Unsupported directory version")
    _int(document["revision"], "Revision", 0, 2**53 - 1)
    _check(isinstance(document["panels"], list) and len(document["panels"]) <= 50,
           "Use at most 50 panels")


def _identifier(ids, value):
    _check(isinstance(value, str) and ID.fullmatch(value) is not None, "Invalid record ID")
    _check(value not in ids, "Duplicate record ID")
    ids.add(value)


def _panel(panel, ids, collection):
    _keys(panel, {"id", "name", "location", "spaces", "main_amps", collection})
    _identifier(ids, panel["id"])
    _text(panel["name"], "Panel name", required=True)
    _text(panel["location"], "Location")
    _int(panel["spaces"], "Panel spaces", 2, 120)
    _check(panel["spaces"] % 2 == 0, "Panel spaces must be even")
    _int(panel["main_amps"], "Main rating", 0, 2000)
    _check(isinstance(panel[collection], list), "Expected a list of breakers or circuits")


def _circuit(circuit, ids, placement, area_links):
    _keys(circuit, {"id", "amps", "name", "notes", "verified", "fixtures"} | placement,
          {"power_entity_id", "energy_entity_id"})
    _identifier(ids, circuit["id"])
    for field in ("power_entity_id", "energy_entity_id"):
        if field in circuit:
            _text(circuit[field], field, 255)
            _check(not circuit[field] or (ENTITY_ID.fullmatch(circuit[field])
                   and circuit[field].startswith("sensor.")), "Circuit monitors must be sensor entity IDs")
    _int(circuit["amps"], "Breaker rating", 1, 1200)
    _text(circuit["name"], "Circuit name", required=True)
    _text(circuit["notes"], "Circuit notes", 5000)
    _text(circuit["verified"], "Verification date", 10)
    if circuit["verified"]:
        try:
            parsed = date.fromisoformat(circuit["verified"])
        except ValueError as err:
            raise InvalidDirectory("Use a YYYY-MM-DD verification date") from err
        _check(parsed.isoformat() == circuit["verified"], "Invalid date format")
    fixtures = circuit["fixtures"]
    _check(isinstance(fixtures, list) and len(fixtures) <= 300, "Use at most 300 fixtures per circuit")
    for fixture in fixtures:
        optional = {"device_id", "entity_id", "photo_id"}
        if area_links:
            optional.add("area_id")
        _keys(fixture, {"id", "room", "name", "kind", "notes"}, optional)
        _identifier(ids, fixture["id"])
        _text(fixture["room"], "Room", required=True)
        _text(fixture["name"], "Fixture name", required=True)
        _check(isinstance(fixture["kind"], str) and fixture["kind"] in KINDS, "Unknown fixture type")
        _text(fixture["notes"], "Fixture notes", 2000)
        for field, pattern, maximum in (("device_id", ID, 64), ("entity_id", ENTITY_ID, 255),
                                        ("photo_id", PHOTO_ID, 64), ("area_id", AREA_ID, 255)):
            if field in fixture:
                _text(fixture[field], field, maximum)
                _check(not fixture[field] or pattern.fullmatch(fixture[field]) is not None,
                       f"Invalid {field}")


def validate_legacy(document):
    """Validate the exact v1/v2 layout before migrating, never repair corrupt data."""
    version = document.get("schema_version") if isinstance(document, dict) else None
    _check(type(version) is int and version in (1, 2), "Unsupported directory version")
    _header(document, version)
    ids = set()
    for panel in document["panels"]:
        _panel(panel, ids, "circuits")
        _check(len(panel["circuits"]) <= 240, "Too many circuits")
        occupied = set()
        for circuit in panel["circuits"]:
            _circuit(circuit, ids, {"slot", "poles", "tandem"}, version == 2)
            _int(circuit["slot"], "Starting space", 1, panel["spaces"])
            _int(circuit["poles"], "Poles", 1, 3)
            _check(circuit["tandem"] in ("", "A", "B"), "Invalid tandem half")
            _check(not circuit["tandem"] or circuit["poles"] == 1, "Tandem circuits occupy one space")
            for slot in range(circuit["slot"], circuit["slot"] + circuit["poles"] * 2, 2):
                _check(slot <= panel["spaces"], "Breaker extends past the panel")
                for lane in (circuit["tandem"],) if circuit["tandem"] else ("A", "B"):
                    _check((slot, lane) not in occupied, f"Overlapping breakers at space {slot}{lane}")
                    occupied.add((slot, lane))
    _size(document, LEGACY_MAX_BYTES)
    return deepcopy(document)


def handle_sets(kind, span):
    """Zero-based top-to-bottom handles on one side of the panel."""
    if kind == "standard":
        return [list(range(span))]
    if kind == "tandem":
        return [[0], [1]]
    return [[0], [1], [2], [3], [1, 2], [0, 3]]


def iter_circuits(document):
    for panel in document["panels"]:
        for breaker in panel["breakers"]:
            yield from breaker["circuits"]


def validate_document(document):
    """Validate every hardware record, handle assignment, circuit and fixture."""
    _header(document, SCHEMA_VERSION)
    ids = set()
    for panel in document["panels"]:
        _panel(panel, ids, "breakers")
        _check(len(panel["breakers"]) <= 120, "Too many physical breakers")
        occupied = set()
        circuit_count = 0
        for breaker in panel["breakers"]:
            _keys(breaker, {"id", "slot", "type", "span", "part_number", "notes", "circuits"})
            _identifier(ids, breaker["id"])
            _int(breaker["slot"], "Starting space", 1, panel["spaces"])
            _int(breaker["span"], "Breaker spaces", 1, 3)
            kind = breaker["type"]
            _check(kind in ("standard", "tandem", "quad"), "Unknown physical breaker type")
            _check(kind == "standard" or breaker["span"] == (1 if kind == "tandem" else 2),
                   "Tandems occupy one space and quads occupy two same-side spaces")
            _text(breaker["part_number"], "Part number")
            _text(breaker["notes"], "Breaker notes", 5000)
            for slot in range(breaker["slot"], breaker["slot"] + 2 * breaker["span"], 2):
                _check(slot <= panel["spaces"], "Breaker extends past the panel")
                _check(slot not in occupied, f"Overlapping breakers at space {slot}")
                occupied.add(slot)
            circuits = breaker["circuits"]
            _check(isinstance(circuits, list) and len(circuits) <= (1 if kind == "standard" else 2 if kind == "tandem" else 4),
                   "Too many circuits for this breaker")
            used_handles = set()
            circuit_count += len(circuits)
            for circuit in circuits:
                _circuit(circuit, ids, {"handles"}, True)
                handles = circuit["handles"]
                _check(isinstance(handles, list) and all(type(h) is int for h in handles)
                       and handles in handle_sets(kind, breaker["span"]), "Invalid handle assignment")
                _check(not used_handles.intersection(handles), "Overlapping breaker handles")
                used_handles.update(handles)
        _check(circuit_count <= 240, "Too many circuits")
    _size(document, MAX_BYTES)
    return deepcopy(document)


def migrate_document(document, areas=None):
    """Upgrade v1/v2 records losslessly; match v1 room names once, never on v2/v3."""
    if not isinstance(document, dict) or type(document.get("schema_version")) is not int:
        raise InvalidDirectory("Unsupported directory version")
    version = document["schema_version"]
    if version == SCHEMA_VERSION:
        return document
    legacy = validate_legacy(document)
    ids = {p["id"] for p in legacy["panels"]}
    ids.update(c["id"] for p in legacy["panels"] for c in p["circuits"])
    ids.update(f["id"] for p in legacy["panels"] for c in p["circuits"] for f in c["fixtures"])
    counter = 0

    def new_id():
        nonlocal counter
        while True:
            counter += 1
            value = f"physical-{counter}"
            if value not in ids:
                ids.add(value)
                return value

    for panel in legacy["panels"]:
        breakers, tandems = [], {}
        for original in panel.pop("circuits"):
            slot, poles, tandem = (original.pop(k) for k in ("slot", "poles", "tandem"))
            if tandem:
                breaker = tandems.get(slot)
                if breaker is None:
                    breaker = {"id": new_id(), "slot": slot, "span": 1, "type": "tandem",
                               "part_number": "", "notes": "", "circuits": []}
                    tandems[slot] = breaker
                    breakers.append(breaker)
                original["handles"] = [0 if tandem == "A" else 1]
            else:
                breaker = {"id": new_id(), "slot": slot, "span": poles, "type": "standard",
                           "part_number": "", "notes": "", "circuits": []}
                breakers.append(breaker)
                original["handles"] = list(range(poles))
            breaker["circuits"].append(original)
        panel["breakers"] = breakers
    legacy["schema_version"] = SCHEMA_VERSION
    plain = validate_document(legacy)
    if version == 2:
        return plain
    names = {}
    for area_id, name in (areas or {}).items():
        if isinstance(area_id, str) and AREA_ID.fullmatch(area_id) and isinstance(name, str) and name.strip():
            names.setdefault(name.strip().lower(), []).append(area_id)
    linked = deepcopy(plain)
    for circuit in iter_circuits(linked):
        for fixture in circuit["fixtures"]:
            if len(matches := names.get(fixture["room"].strip().lower(), [])) == 1:
                fixture["area_id"] = matches[0]
    try:
        return validate_document(linked)
    except InvalidDirectory:
        return plain  # Added IDs exceed the current limit; preserve all text/data.


def referenced_photos(document):
    return {f["photo_id"] for c in iter_circuits(document) for f in c["fixtures"] if f.get("photo_id")}


class DirectoryRepository:
    """Serialize saves and commit a migration only after preserving the original."""

    def __init__(self, store, migration_backup=None):
        self.store = store
        self.migration_backup = migration_backup
        self.document = empty_document()
        self.lock = asyncio.Lock()

    async def load(self, areas=None):
        saved = await self.store.async_load()
        if saved is None:
            self.document = empty_document()
            return
        candidate = validate_document(migrate_document(saved, areas))
        if saved["schema_version"] != SCHEMA_VERSION:
            if self.migration_backup is not None:
                # Never overwrite the original rollback copy on a retry.
                if await self.migration_backup.async_load() is None:
                    await self.migration_backup.async_save(saved)
            # Persist the linked IDs immediately so a rename/restart cannot lose them.
            await self.store.async_save(candidate)
        self.document = candidate

    def read(self):
        return deepcopy(self.document)

    async def save(self, candidate):
        candidate = validate_document(candidate)
        async with self.lock:
            if candidate["revision"] != self.document["revision"]:
                raise RevisionConflict("Someone else saved changes. Export your work, then reload.")
            candidate["revision"] += 1
            await self.store.async_save(candidate)
            self.document = candidate
            return self.read()
