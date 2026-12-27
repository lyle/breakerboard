"""Regression checks for placements, hostile imports, and competing saves."""

import asyncio
from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

spec = importlib.util.spec_from_file_location("model", Path(__file__).resolve().parents[1] / "custom_components/breakerboard/model.py")
model = importlib.util.module_from_spec(spec)
spec.loader.exec_module(model)


def circuit(slot=1, **updates):
    value = {"id": f"c-{slot}", "slot": slot, "poles": 1, "tandem": "", "amps": 15,
             "name": "Lights", "notes": "", "verified": "", "fixtures": []}
    return value | updates


def document(*circuits, version=None):
    legacy = {"schema_version": version if version is not None else 2, "revision": 0, "panels": [{"id": "p-1", "name": "Main panel",
            "location": "Basement", "spaces": 30, "main_amps": 200, "circuits": list(circuits)}]}
    return legacy if version is not None else model.migrate_document(legacy)


def fixture(room, number=1, **updates):
    return {"id": f"f-{number}", "room": room, "name": f"Outlet #{number}", "kind": "outlet", "notes": ""} | updates


AREAS = {"lanai": "Lanai", "kitchen": "Kitchen", "living_room": "Living room"}


class ModelTests(unittest.TestCase):
    def test_two_pole_uses_same_side(self):
        model.validate_document(document(circuit(2, poles=2), circuit(3)))
        with self.assertRaisesRegex(model.InvalidDirectory, "Overlapping"):
            model.validate_document(document(circuit(2, poles=2), circuit(4)))

    def test_tandem_halves_share_space(self):
        model.validate_document(document(circuit(29, tandem="A"), circuit(29, id="c-29-b", tandem="B")))
        with self.assertRaisesRegex(model.InvalidDirectory, "Overlapping"):
            model.validate_document(document(circuit(29, tandem="A"), circuit(29, id="c-29-full")))

    def test_bad_placements_and_input(self):
        for patch in ({"slot": 30, "poles": 2}, {"poles": 2, "tandem": "A"},
                      {"slot": True}, {"amps": 0}, {"amps": 20.5},
                      {"verified": "2026-02-30"}, {"verified": "20261201"},
                      {"name": " "}, {"name": "x" * 201}, {"extra": "unexpected"}):
            with self.subTest(patch=patch), self.assertRaises(model.InvalidDirectory):
                model.validate_document(document(circuit(**patch)))

    def test_duplicate_ids_across_panels(self):
        value = document(circuit())
        value["panels"].append(deepcopy(value["panels"][0]) | {"id": "second"})
        with self.assertRaisesRegex(model.InvalidDirectory, "Duplicate"):
            model.validate_document(value)

    def test_invalid_fixture_and_immutable_input(self):
        value = document(circuit(fixtures=[{"id": "f-1", "room": "Kitchen", "name": "North outlet", "kind": "outlet", "notes": ""}]))
        result = model.validate_document(value)
        result["panels"][0]["name"] = "Changed"
        self.assertEqual(value["panels"][0]["name"], "Main panel")
        value["panels"][0]["breakers"][0]["circuits"][0]["fixtures"][0]["room"] = ""
        with self.assertRaises(model.InvalidDirectory):
            model.validate_document(value)

    def test_invalid_schema_does_not_become_empty_directory(self):
        for value in (None, [], {"schema_version": 99, "revision": 0, "panels": []}):
            with self.assertRaises(model.InvalidDirectory):
                model.validate_document(value)

    def test_optional_device_entity_photo_and_monitor_fields(self):
        fixture = {"id": "f-1", "room": "Office", "name": "Desk plug", "kind": "outlet", "notes": "",
                   "device_id": "device-1", "entity_id": "switch.desk", "photo_id": "a" * 64}
        value = document(circuit(fixtures=[fixture], power_entity_id="sensor.circuit_w", energy_entity_id="sensor.circuit_kwh"))
        self.assertEqual(model.validate_document(value), value)
        self.assertEqual(model.referenced_photos(value), {"a" * 64})
        for field, invalid in (("photo_id", "../../private"), ("entity_id", "javascript:bad"), ("device_id", "path/to/device")):
            broken = deepcopy(value)
            broken["panels"][0]["breakers"][0]["circuits"][0]["fixtures"][0][field] = invalid
            with self.assertRaises(model.InvalidDirectory):
                model.validate_document(broken)
        with self.assertRaises(model.InvalidDirectory):
            model.validate_document(document(circuit(power_entity_id="switch.desk")))

    def test_area_ids_are_validated(self):
        model.validate_document(document(circuit(fixtures=[fixture("Lanai", area_id="lanai"), fixture("Garage", 2)])))
        for invalid in ("Lanai", "living room", "../lanai", "lanai.x", "a" * 256, 5, None):
            with self.subTest(area_id=invalid), self.assertRaises(model.InvalidDirectory):
                model.validate_document(document(circuit(fixtures=[fixture("Lanai", area_id=invalid)])))


class MigrationTests(unittest.TestCase):
    def test_v1_rooms_link_to_single_matching_area(self):
        old = document(circuit(fixtures=[fixture(" lanai ", 1), fixture("LIVING ROOM", 2), fixture("Garage", 3)]), version=1)
        before = deepcopy(old)
        migrated = model.migrate_document(old, AREAS)
        self.assertEqual(old, before)
        self.assertEqual(migrated["schema_version"], 3)
        fixtures = migrated["panels"][0]["breakers"][0]["circuits"][0]["fixtures"]
        self.assertEqual([f.get("area_id") for f in fixtures], ["lanai", "living_room", None])
        self.assertEqual([f["room"] for f in fixtures], [" lanai ", "LIVING ROOM", "Garage"])
        self.assertEqual(model.validate_document(migrated), migrated)

    def test_ambiguous_blank_or_invalid_areas_leave_rooms_as_text(self):
        old = document(circuit(fixtures=[fixture("Den", 1), fixture("Office", 2), fixture("Attic", 3)]), version=1)
        areas = {"den": "Den", "den_2": " den", "Office": "Office", "attic": " ", "spare": None}
        migrated = model.migrate_document(old, areas)
        self.assertFalse(any("area_id" in f for f in migrated["panels"][0]["breakers"][0]["circuits"][0]["fixtures"]))
        self.assertEqual(migrated["panels"][0]["breakers"][0]["circuits"][0]["fixtures"],
                         old["panels"][0]["circuits"][0]["fixtures"])

    def test_current_documents_are_not_relinked(self):
        current = document(circuit(fixtures=[fixture("Kitchen", 1), fixture("Patio", 2, area_id="lanai")]))
        self.assertIs(model.migrate_document(current, AREAS), current)
        self.assertEqual(model.migrate_document(current, {"lanai": "Patio", "kitchen": "Kitchen"}), current)
        for hostile in (None, [], {"schema_version": 99}, {"schema_version": True}, {"schema_version": 1.0}):
            with self.assertRaises(model.InvalidDirectory):
                model.migrate_document(hostile, AREAS)

    def test_invalid_v1_documents_are_rejected_not_migrated(self):
        with self.assertRaises(model.InvalidDirectory):
            model.migrate_document(document(circuit(amps=0), version=1), AREAS)
        with self.assertRaisesRegex(model.InvalidDirectory, "Unknown"):
            model.migrate_document(document(circuit(fixtures=[fixture("Lanai", area_id="lanai")]), version=1), AREAS)

    def test_near_limit_legacy_migration_keeps_all_data(self):
        old = document(*[circuit(n, fixtures=[fixture("Lanai", f"{n}-{i}", notes="x" * 2000) for i in range(300)])
                         for n in (1, 2, 3)], circuit(4), version=1)
        extra = old["panels"][0]["circuits"][-1]["fixtures"]
        while (gap := model.LEGACY_MAX_BYTES - len(json.dumps(old, ensure_ascii=False).encode())) > 200:
            extra.append(fixture("Garage", f"g-{len(extra)}", notes="x" * min(2000, gap - 150)))
        migrated = model.migrate_document(old, AREAS)
        self.assertEqual(migrated["schema_version"], 3)
        self.assertEqual(sum(len(c["fixtures"]) for c in model.iter_circuits(migrated)), sum(len(c["fixtures"]) for c in old["panels"][0]["circuits"]))
        self.assertEqual(next(model.iter_circuits(migrated))["fixtures"][0]["area_id"], "lanai")

    def test_old_export_migrates_with_script(self):
        old = document(circuit(fixtures=[fixture("Lanai", 1, photo_id="a" * 64), fixture("Garage", 2)]), version=1)
        bundle = {"format": "breakerboard-backup", "backup_version": 1, "document": old, "photos": {"a" * 64: "/9j/AAAA"}}
        registry = {"version": 1, "minor_version": 9, "key": "core.area_registry",
                    "data": {"areas": [{"id": "lanai", "name": "Lanai", "aliases": []}]}}
        script = Path(__file__).resolve().parents[1] / "scripts" / "migrate_room_areas.py"
        with tempfile.TemporaryDirectory() as directory:
            source, areas, target = (Path(directory) / name for name in ("old.json", "areas.json", "new.json"))
            for path, value in ((source, bundle), (areas, registry)):
                path.write_text(json.dumps(value))
            run = subprocess.run([sys.executable, script, source, areas, target], capture_output=True, text=True, check=True)
            self.assertIn("Linked 1 of 2", run.stdout)
            self.assertIn("Garage", run.stdout)
            result = json.loads(target.read_text())
            self.assertEqual(result["photos"], bundle["photos"])
            self.assertEqual([f.get("area_id") for f in result["document"]["panels"][0]["breakers"][0]["circuits"][0]["fixtures"]], ["lanai", None])
            again = subprocess.run([sys.executable, script, source, areas, target], capture_output=True, text=True)
            self.assertNotEqual(again.returncode, 0)
            self.assertEqual(json.loads(target.read_text()), result)


class MemoryStore:
    def __init__(self):
        self.value = None
        self.fail = False

    async def async_load(self):
        return deepcopy(self.value)

    async def async_save(self, value):
        await asyncio.sleep(0)
        if self.fail:
            raise OSError("Disk full")
        self.value = deepcopy(value)


class RepositoryTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.store = MemoryStore()
        self.repo = model.DirectoryRepository(self.store)
        await self.repo.load()

    async def test_concurrent_clients_only_one_wins(self):
        results = await asyncio.gather(self.repo.save(document(circuit())), self.repo.save(document(circuit(2))), return_exceptions=True)
        self.assertEqual(sum(isinstance(x, model.RevisionConflict) for x in results), 1)
        self.assertEqual(self.repo.read()["revision"], 1)
        self.assertEqual(self.store.value, self.repo.read())

    async def test_failed_disk_save_preserves_memory(self):
        self.store.fail = True
        with self.assertRaises(OSError):
            await self.repo.save(document(circuit()))
        self.assertEqual(self.repo.read(), model.empty_document())

    async def test_restart_retains_saved_data(self):
        await self.repo.save(document(circuit(notes="North outlet")))
        restarted = model.DirectoryRepository(self.store)
        await restarted.load()
        self.assertEqual(restarted.read(), self.repo.read())

    async def test_v1_storage_migrates_durably_and_keeps_rollback(self):
        self.store.value = document(circuit(fixtures=[fixture("Lanai")]), version=1)
        original = deepcopy(self.store.value)
        backup = MemoryStore()
        self.repo = model.DirectoryRepository(self.store, backup)
        await self.repo.load(AREAS)
        self.assertEqual(self.repo.read()["panels"][0]["breakers"][0]["circuits"][0]["fixtures"][0]["area_id"], "lanai")
        self.assertEqual(backup.value, original)
        self.assertEqual(self.store.value["schema_version"], 3)
        self.assertEqual(self.store.value["revision"], original["revision"])
        restarted = model.DirectoryRepository(self.store)
        await restarted.load({"lanai": "Patio"})  # Renaming the area keeps the link.
        self.assertEqual(restarted.read()["panels"][0]["breakers"][0]["circuits"][0]["fixtures"][0]["area_id"], "lanai")

    async def test_broken_storage_is_not_silently_replaced(self):
        self.store.value = {"bad": "data"}
        with self.assertRaises(model.InvalidDirectory):
            await self.repo.load()
        self.assertEqual(self.store.value, {"bad": "data"})


if __name__ == "__main__":
    unittest.main()
