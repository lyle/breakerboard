"""Upgrade actual released integration ZIPs in disposable HA configs.

Run with the HA runtime environment: python tests/upgrade_smoke.py OLD_ZIP BETA_ZIP CANDIDATE_ZIP
The parent swaps integration files only while HA is stopped. Each phase boots
a fresh HA process; no user configuration, credentials or devices are used.
"""
import asyncio
import base64
from copy import deepcopy
from io import BytesIO
import json
import logging
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import zipfile

import aiohttp
from PIL import Image
from homeassistant.auth.const import GROUP_ID_ADMIN, GROUP_ID_USER
from homeassistant.bootstrap import async_from_config_dict
from homeassistant.core import HomeAssistant
from homeassistant import loader
from homeassistant.helpers import area_registry, device_registry, entity_registry
from homeassistant.helpers.storage import Store

PREFIX = "custom_components/breakerboard/"
ROOT = Path(__file__).resolve().parent.parent


def install(archive, config):
    target = config / PREFIX
    if target.exists():
        shutil.rmtree(target)
    with zipfile.ZipFile(archive) as zipped:
        assert zipped.testzip() is None
        files = [name for name in zipped.namelist() if not name.endswith("/")]
        assert files and all(name.startswith(PREFIX) and
                             ".." not in Path(name).parts for name in files), files
        for name in files:
            path = config / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(zipped.read(name))
    return json.loads((target / "manifest.json").read_text())["version"]


def fixture(id_, room, name, kind="outlet", **extra):
    return dict(id=id_, room=room, name=name, kind=kind,
                notes="Existing fixture notes — café", **extra)


def circuit(id_, slot, poles, tandem, amps, name, fixtures, **extra):
    return dict(id=id_, slot=slot, poles=poles, tandem=tandem, amps=amps, name=name,
                notes="Existing circuit notes — preserve", verified="2026-12-20",
                fixtures=fixtures, **extra)


def legacy_document(device, entity, photo):
    return {"schema_version": 1, "revision": 0, "panels": [
        {"id": "main-panel", "name": "Lab main", "location": "Basement",
         "spaces": 30, "main_amps": 200, "circuits": [
            circuit("main-light", 1, 1, "", 15, "Office outlets", [
                fixture("office-plug", "Office", "North desk", device_id=device,
                        entity_id=entity, photo_id=photo),
                fixture("manual-fixture", "Unregistered room", "Floor outlet",
                        device_id="missing-device", entity_id="switch.missing"),
            ], power_entity_id="sensor.lab_power", energy_entity_id="sensor.lab_energy"),
            circuit("oven", 2, 2, "", 50, "Oven", [fixture("oven-fixture", "Kitchen", "Oven", "appliance")]),
            circuit("top-half", 3, 1, "A", 15, "Tandem lights", [fixture("light-fixture", "Office", "Ceiling", "light")]),
            circuit("bottom-half", 3, 1, "B", 20, "Tandem outlets", [fixture("outlet-fixture", "Kitchen", "Counter")]),
            circuit("spare-half", 5, 1, "B", 20, "Single half", []),
            circuit("three-pole", 6, 3, "", 30, "Workshop equipment", [
                fixture("equipment-fixture", "Workshop", "Motor", "equipment")]),
        ]},
        {"id": "subpanel", "name": "Lab subpanel", "location": "Garage",
         "spaces": 12, "main_amps": 60, "circuits": [
             circuit("sub-light", 1, 1, "", 15, "Garage lights", [
                 fixture("sub-fixture", "Garage", "Ceiling", "light")])
        ]},
    ]}


def assert_upgrade(old, new, links):
    """Independent equality checks, not the integration's migration implementation."""
    assert new["schema_version"] == 3 and new["revision"] == old["revision"], new
    assert len(new["panels"]) == len(old["panels"])
    ids = set()
    for old_panel, new_panel in zip(old["panels"], new["panels"], strict=True):
        assert {k:v for k,v in old_panel.items() if k != "circuits"} == {
            k:v for k,v in new_panel.items() if k != "breakers"}
        assert len(new_panel["breakers"]) == len({(c["slot"], c["poles"]) for c in old_panel["circuits"]})
        migrated = {}
        for breaker in new_panel["breakers"]:
            assert breaker["id"] not in ids
            ids.add(breaker["id"])
            assert breaker["part_number"] == breaker["notes"] == ""
            for c in breaker["circuits"]:
                assert c["id"] not in migrated
                migrated[c["id"]] = (breaker, c)
        assert set(migrated) == {c["id"] for c in old_panel["circuits"]}
        for before in old_panel["circuits"]:
            breaker, after = migrated[before["id"]]
            assert breaker["slot"] == before["slot"]
            assert breaker["span"] == before["poles"]
            assert breaker["type"] == ("tandem" if before["tandem"] else "standard")
            assert after["handles"] == ([0 if before["tandem"] == "A" else 1]
                                        if before["tandem"] else list(range(before["poles"])))
            assert {k:v for k,v in before.items() if k not in ("slot", "poles", "tandem", "fixtures")} == {
                k:v for k,v in after.items() if k not in ("handles", "fixtures")}
            assert len(after["fixtures"]) == len(before["fixtures"])
            for old_f, new_f in zip(before["fixtures"], after["fixtures"], strict=True):
                assert {k:v for k,v in new_f.items() if k != "area_id"} == old_f
                assert new_f.get("area_id") == links.get(old_f["room"])


async def phase(config, records, stage, port):
    logging.basicConfig(level=logging.WARNING)
    hass = HomeAssistant(str(config))
    loader.async_setup(hass)
    try:
        configured = await async_from_config_dict({
            "homeassistant": {"latitude": 0, "longitude": 0, "elevation": 0,
                              "time_zone": "UTC", "unit_system": "metric"},
            "http": {"server_host": "127.0.0.1", "server_port": port},
            "breakerboard": {},
        }, hass)
        assert configured is not None, "HA bootstrap failed"
        if stage == "seed":
            result = await hass.config_entries.flow.async_init("breakerboard", context={"source": "user"})
            assert result["type"] == "form", result
            result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
            assert result["type"] == "create_entry", result
        await hass.async_block_till_done()
        await hass.async_start()
        await hass.async_block_till_done()
        entry, = hass.config_entries.async_entries("breakerboard")
        assert hass.data["breakerboard"]["active"], entry.state
        registry = area_registry.async_get(hass)
        if stage == "seed":
            links = {name: registry.async_create(name).id
                     for name in ("Office", "Kitchen", "Garage", "Workshop")}
            device = device_registry.async_get(hass).async_get_or_create(
                config_entry_id=entry.entry_id, identifiers={("breakerboard", "upgrade-plug")},
                name="Lab plug")
            entity = entity_registry.async_get(hass).async_get_or_create(
                "switch", "breakerboard", "upgrade-plug", config_entry=entry,
                device_id=device.id, original_name="Lab plug")
            admin = await hass.auth.async_create_user("Upgrade lab admin", group_ids=[GROUP_ID_ADMIN])
            viewer = await hass.auth.async_create_user("Upgrade lab viewer", group_ids=[GROUP_ID_USER])
            evidence = {"area_links": links, "device": device.id, "entity": entity.entity_id,
                        "admin": admin.id, "viewer": viewer.id, "entry": entry.entry_id}
        else:
            evidence = json.loads(records.read_text())
            assert entry.entry_id == evidence["entry"], "Config entry was not preserved"
            admin = await hass.auth.async_get_user(evidence["admin"])
            viewer = await hass.auth.async_get_user(evidence["viewer"])
            assert admin and viewer, "HA user registry was not preserved"
        hass.states.async_set(evidence["entity"], "on", {"friendly_name": "Lab plug"})
        hass.states.async_set("sensor.lab_power", "321.5", {"device_class": "power", "unit_of_measurement": "W"})
        hass.states.async_set("sensor.lab_energy", "44.2", {"device_class": "energy", "unit_of_measurement": "kWh"})

        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=20)) as session:
            async def connect(user):
                refresh = await hass.auth.async_create_refresh_token(user, client_id="http://localhost/upgrade-lab")
                token = hass.auth.async_create_access_token(refresh)
                # A fresh boot may start the saved HTTP configuration shortly after
                # integration setup. Reuse the original port and await readiness.
                for attempt in range(20):
                    try:
                        ws = await session.ws_connect(f"http://127.0.0.1:{port}/api/websocket")
                        break
                    except aiohttp.ClientConnectorError:
                        if attempt == 19:
                            raise
                        await asyncio.sleep(0.5)
                assert (await ws.receive_json(timeout=20))["type"] == "auth_required"
                await ws.send_json({"type": "auth", "access_token": token})
                assert (await ws.receive_json(timeout=20))["type"] == "auth_ok"
                return ws

            async def call(ws, type_, **fields):
                await ws.send_json({"id": call.counter, "type": type_, **fields})
                result = await ws.receive_json(timeout=20)
                assert result["id"] == call.counter, result
                call.counter += 1
                assert result["success"], result
                return result["result"]
            call.counter = 1

            ws = await connect(admin)
            watch = await connect(viewer)
            try:
                if stage == "seed":
                    image = Image.new("RGB", (64, 48), "blue")
                    output = BytesIO()
                    image.save(output, format="JPEG")
                    photo = (await call(ws, "breakerboard/photo/upload",
                                        data=base64.b64encode(output.getvalue()).decode()))["photo_id"]
                    evidence["photo"] = photo
                    evidence["photo_data"] = (await call(ws, "breakerboard/photo/get", photo_id=photo))["data"]
                    doc = legacy_document(evidence["device"], evidence["entity"], photo)
                    evidence["legacy"] = (await call(ws, "breakerboard/save", document=doc))["document"]
                    assert evidence["legacy"]["revision"] == 1
                    records.write_text(json.dumps(evidence))
                doc = (await call(ws, "breakerboard/get"))["document"]
                old = evidence["legacy"]
                if stage in ("seed", "rollback"):
                    assert doc == old, "Legacy directory did not survive exactly"
                elif stage in ("beta", "direct"):
                    assert_upgrade(old, doc, evidence["area_links"])
                    assert await Store(hass, 1, "breakerboard.directory.pre_v3").async_load() == old
                    assert await Store(hass, 1, "breakerboard.directory").async_load() == doc
                    if stage == "beta":
                        # Rename before the first post-migration directory save.
                        registry.async_update(evidence["area_links"]["Office"], name="Renamed office")
                        evidence["migrated"] = doc
                        records.write_text(json.dumps(evidence))
                elif stage == "restart":
                    assert doc == evidence["migrated"], "Migrated directory changed across full restart"
                    assert registry.async_get_area(evidence["area_links"]["Office"]).name == "Renamed office"
                    # Exercise a real save on the beta, adding a quad with tied middle handles.
                    changed = deepcopy(doc)
                    changed["panels"][0]["breakers"].append({
                        "id": "new-quad", "slot": 11, "span": 2, "type": "quad",
                        "part_number": "LAB-QUAD", "notes": "Hardware test only",
                        "circuits": [
                            {"id": "new-inner", "handles": [1,2], "amps": 50,
                             "name": "New tied circuit", "notes": "", "verified": "",
                             "fixtures": []},
                            {"id": "new-outer-a", "handles": [0], "amps": 15,
                             "name": "New independent circuit", "notes": "", "verified": "",
                             "fixtures": []},
                        ]})
                    evidence["beta_saved"] = (await call(ws, "breakerboard/save", document=changed))["document"]
                    records.write_text(json.dumps(evidence))
                elif stage == "candidate":
                    assert doc == evidence["beta_saved"], "Beta changes lost in candidate upgrade"
                    assert registry.async_get_area(evidence["area_links"]["Office"]).name == "Renamed office"
                    assert await Store(hass, 1, "breakerboard.directory.pre_v3").async_load() == old
                assert (await call(watch, "breakerboard/get"))["can_edit"] is False
                assert (await call(watch, "breakerboard/photo/get", photo_id=evidence["photo"]))["data"] == evidence["photo_data"]
                inventory = await call(ws, "breakerboard/inventory")
                assert any(d["id"] == evidence["device"] for d in inventory["devices"])
                assert any(e["entity_id"] == evidence["entity"] and e["device_id"] == evidence["device"] for e in inventory["entities"])
                assert {"sensor.lab_power", "sensor.lab_energy"} <= {e["entity_id"] for e in inventory["entities"]}
                version = json.loads((config / PREFIX / "manifest.json").read_text())["version"]
                async with session.get(f"http://127.0.0.1:{port}/breakerboard_static/breakerboard.js") as response:
                    assert response.status == 200
                    js = await response.text()
                    assert f"?v={version}" in js and "breakerboard-panel" in js
                print(f"PASS {stage}: v{version}; directory, registry links, photo bytes, auth and frontend cache", flush=True)
            finally:
                await ws.close()
                await watch.close()
    finally:
        await hass.async_stop(force=True)


def rehearse(old_zip, beta_zip, candidate_zip):
    with tempfile.TemporaryDirectory(prefix="breakerboard-upgrade-") as directory:
        work = Path(directory)
        config = work / "ha"
        config.mkdir()
        records = work / "evidence.json"
        # Home Assistant may restore its HTTP configuration from disk on restart.
        # Keep the same port throughout every phase; processes run sequentially.
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            port = listener.getsockname()[1]

        def run(stage, archive=None, target=config):
            if archive:
                print(f"Installing {install(archive, target)} into lab {target.name}", flush=True)
            subprocess.run([sys.executable, __file__, "--phase", str(target), str(records), stage, str(port)],
                           check=True, timeout=150)

        run("seed", old_zip)
        snapshot = work / "pre-upgrade"
        shutil.copytree(config, snapshot)
        # Exact downloaded prerelease, not a rebuilt approximation.
        run("beta", beta_zip)
        run("restart")
        run("candidate", candidate_zip)
        # Use the real saved migration backup to downgrade, not an invented file.
        storage = config / ".storage"
        rollback = storage / "breakerboard.directory.pre_v3"
        assert json.loads(rollback.read_text())["data"] == json.loads(records.read_text())["legacy"]
        shutil.copyfile(rollback, storage / "breakerboard.directory")
        run("rollback", old_zip)
        # Test direct stable update, the path most HACS users will take.
        direct = work / "direct-ha"
        shutil.copytree(snapshot, direct)
        run("direct", candidate_zip, direct)
        print("PASS: released old → released beta → restart/rename → candidate,"
              " rollback to old, and direct old → candidate", flush=True)


if __name__ == "__main__":
    if sys.argv[1] == "--phase":
        asyncio.run(phase(Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4], int(sys.argv[5])))
    else:
        rehearse(*(Path(arg).resolve() for arg in sys.argv[1:]))
