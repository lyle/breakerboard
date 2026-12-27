import test from "node:test";
import assert from "node:assert/strict";
import {sample,legacySample} from "../demo/sample.js";
import {validate,copyFixture,matches,panelCircuits,rawCircuits} from "../custom_components/breakerboard/frontend/core.js";
import {makeBackup,parseBackup,photoIds,monitorReading,monitorCompatible} from "../custom_components/breakerboard/frontend/media.js";

test("legacy directories and new optional links validate together",()=>{
  const d=structuredClone(sample); validate(d);
  rawCircuits(d.panels[0])[0].fixtures[0].photo_id="a".repeat(64); validate(d);
  assert.deepEqual(photoIds(d),["a".repeat(64)]);
  rawCircuits(d.panels[0])[0].fixtures[0].photo_id="/local/private.jpg";
  assert.throws(()=>validate(d),/photo ID/);
});
test("a portable backup includes exactly its referenced photos",()=>{
  const d=structuredClone(sample), id="a".repeat(64), data="/9j/AAAA";
  rawCircuits(d.panels[0])[0].fixtures[0].photo_id=id;
  const backup=makeBackup(d,{[id]:data});
  assert.equal(backup.format,"breakerboard-backup");
  assert.deepEqual(parseBackup(backup).document,d);
  assert.equal(parseBackup(backup).photos[id],data);
  assert.throws(()=>makeBackup(d,{}),/missing/);
  assert.throws(()=>parseBackup({...backup,photos:{[id]:data,["b".repeat(64)]:data}}),/extra/);
  assert.throws(()=>parseBackup({...backup,photos:{[id]:"<svg>"}}),/JPEG/);
});
test("text-only exports keep the original directory format",()=>{
  const backup=makeBackup(sample);
  assert.equal(backup.schema_version,3);
  assert.deepEqual(parseBackup(backup).photos,{});
});
test("device and entity links are searchable; duplicates do not inherit mappings",()=>{
  const c=structuredClone(panelCircuits(sample.panels[0])[0]), f=c.fixtures[0];
  f.photo_id="a".repeat(64);
  assert.ok(matches(c,"switch.counter_plug"));
  assert.ok(matches(c,"Counter smart plug","Counter smart plug"));
  const copied=copyFixture([f],f);
  assert.ok(!copied.device_id && !copied.entity_id && !copied.photo_id);
});
test("monitor readings remain independent and do not sum smart plugs",()=>{
  const states={"sensor.circuit":{state:"100",attributes:{device_class:"power",unit_of_measurement:"W"}},"sensor.plug":{state:"25",attributes:{device_class:"power",unit_of_measurement:"W"}}};
  assert.equal(monitorReading(states,"sensor.circuit","power"),"100 W");
  assert.equal(monitorReading(states,"sensor.plug","power"),"25 W");
  assert.equal(monitorReading({},"sensor.circuit","power"),"Not available");
  assert.equal(monitorReading({"sensor.circuit":{state:"unavailable"}},"sensor.circuit","power"),"Not available");
});
test("sensor selection rejects mismatched units and invalid readings",()=>{
  const energy={state:"42.5",attributes:{device_class:"energy",unit_of_measurement:"kWh"}};
  assert.ok(monitorCompatible("sensor.energy",energy,"energy"));
  assert.ok(!monitorCompatible("sensor.energy",energy,"power"));
  assert.ok(!monitorCompatible("sensor.energy",{...energy,attributes:{device_class:"energy",unit_of_measurement:"W"}},"power"));
  assert.equal(monitorReading({"sensor.energy":energy},"sensor.energy","power"),"Check sensor units");
  assert.equal(monitorReading({"sensor.energy":{...energy,state:"not a number"}},"sensor.energy","energy"),"Check sensor units");
});
test("an export from before area links can be imported",()=>{
  const old={...structuredClone(legacySample),schema_version:1}, id="a".repeat(64);
  old.panels[0].circuits[0].fixtures[0].photo_id=id;
  const room=old.panels[0].circuits[0].fixtures[0].room, bundle={format:"breakerboard-backup",backup_version:1,document:old,photos:{[id]:"/9j/AAAA"}};
  const imported=parseBackup(bundle,{area_1:room});
  assert.equal(imported.document.schema_version,3);
  assert.equal(rawCircuits(imported.document.panels[0])[0].fixtures[0].area_id,"area_1");
  assert.equal(imported.photos[id],"/9j/AAAA");
  assert.equal(parseBackup(old).document.schema_version,3);
});
