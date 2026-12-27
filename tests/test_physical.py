"""Physical hardware schema, migration parity, and rollback regression checks."""
import asyncio
from copy import deepcopy
import json
import shutil
import subprocess
import unittest
from pathlib import Path

from test_model import model, circuit, document, fixture, MemoryStore


def quad():
    def c(name, handles, amps, **extra):
        return {"id": name, "name": name, "handles": handles, "amps": amps,
                "notes": "", "verified": "2026-12-26", "fixtures": []} | extra
    return {"id": "hardware-quad", "slot": 20, "type": "quad", "span": 2,
            "part_number": "Q-TEST", "notes": "Hardware label", "circuits": [
                c("Lights", [0], 15),
                c("Oven", [1, 2], 50, fixtures=[fixture("Kitchen", photo_id="a"*64, area_id="kitchen")],
                  power_entity_id="sensor.oven_power"),
                c("Spare", [3], 15)]}


class PhysicalTests(unittest.TestCase):
    def test_quad_is_one_device_with_three_circuits(self):
        d = document(circuit(1))
        d["panels"][0]["breakers"].append(quad())
        self.assertEqual(model.validate_document(d), d)
        self.assertEqual(model.referenced_photos(d), {"a"*64})
        self.assertEqual(len(list(model.iter_circuits(d))), 4)

    def test_invalid_handle_assignments_and_overlapping_hardware_rejected(self):
        for patch in ({"slot": 30}, {"slot": 1}, {"span": 1}, {"part_number": None}):
            d = document(circuit(1))
            d["panels"][0]["breakers"].append(quad() | patch)
            with self.subTest(patch=patch), self.assertRaises(model.InvalidDirectory):
                model.validate_document(d)
        for handles in ([0, 1], [2, 1], [1, 1], [False], ["1", 2], [0, 3]):
            d = document(circuit(1))
            b = quad()
            b["circuits"][1]["handles"] = handles
            d["panels"][0]["breakers"].append(b)
            with self.subTest(handles=handles), self.assertRaises(model.InvalidDirectory):
                model.validate_document(d)

    def test_v2_tandem_pair_preserves_all_circuits_and_fields(self):
        old = document(circuit(1, tandem="A", fixtures=[fixture("Kitchen", area_id="kitchen", photo_id="a"*64)],
                               power_entity_id="sensor.power", verified="2026-12-01"),
                       circuit(1, id="c-1-b", tandem="B", energy_entity_id="sensor.energy"),
                       circuit(2, poles=2), version=2)
        before = deepcopy(old)
        d = model.migrate_document(old, {"kitchen": "Renamed"})
        self.assertEqual(old, before)
        tandem, standard = d["panels"][0]["breakers"]
        self.assertEqual(tandem["type"], "tandem")
        self.assertEqual([c["handles"] for c in tandem["circuits"]], [[0], [1]])
        self.assertEqual(standard["span"], 2)
        for original, current in zip(old["panels"][0]["circuits"], model.iter_circuits(d)):
            self.assertEqual({k:v for k,v in original.items() if k not in ("slot","poles","tandem")},
                             {k:v for k,v in current.items() if k!="handles"})

    @unittest.skipUnless(shutil.which("node"), "Node required for cross-runtime migration parity")
    def test_browser_and_server_agree_on_near_limit_migrations(self):
        old = document(*[circuit(n, fixtures=[fixture("Lanai", f"{n}-{i}", notes="x"*1900) for i in range(300)])
                         for n in (1,2,3)], version=1)
        root = Path(__file__).resolve().parents[1]
        js = """
import fs from 'node:fs';
import {migrate,validate} from './custom_components/breakerboard/frontend/core.js';
const d=JSON.parse(fs.readFileSync(0,'utf8'));
process.stdout.write(JSON.stringify(validate(migrate(d,{lanai:'Lanai'}))));
"""
        result = subprocess.run(["node", "--input-type=module", "-e", js], cwd=root,
                                input=json.dumps(old), text=True, capture_output=True, check=True)
        browser = json.loads(result.stdout)
        self.assertEqual(browser, model.migrate_document(old, {"lanai":"Lanai"}))
        model.validate_document(browser)

    def test_migration_id_collision_is_avoided(self):
        d = model.migrate_document(document(circuit(id="physical-1"), version=1))
        self.assertEqual(d["panels"][0]["breakers"][0]["id"], "physical-2")


class RollbackTests(unittest.IsolatedAsyncioTestCase):
    async def test_failed_rollback_copy_leaves_original_untouched(self):
        store, backup = MemoryStore(), MemoryStore()
        store.value = document(circuit(fixtures=[fixture("Lanai")]), version=1)
        before = deepcopy(store.value)
        backup.fail = True
        repo = model.DirectoryRepository(store, backup)
        with self.assertRaises(OSError):
            await repo.load({"lanai":"Lanai"})
        self.assertEqual(store.value, before)
        self.assertEqual(repo.read(), model.empty_document())

    async def test_failed_migration_disk_write_keeps_rollback_and_original(self):
        store, backup = MemoryStore(), MemoryStore()
        store.value = document(circuit(fixtures=[fixture("Lanai")]), version=1)
        before = deepcopy(store.value)
        store.fail = True
        repo = model.DirectoryRepository(store, backup)
        with self.assertRaises(OSError):
            await repo.load({"lanai":"Lanai"})
        self.assertEqual(store.value, before)
        self.assertEqual(backup.value, before)
        store.fail = False
        await repo.load({"lanai":"Lanai"})
        self.assertEqual(backup.value, before)
        self.assertEqual(store.value["schema_version"], 3)
