import test from "node:test";
import assert from "node:assert/strict";
import {sample,legacySample} from "../demo/sample.js";
import {escapeHTML, label, matches, validate, printHTML, allFixtures, roomNames,
  numberedFixtures, copyFixture, needsVerification, localDate, printOptions, uid, areaFor, migrate, areaRooms, panelCircuits, rawCircuits} from "../custom_components/breakerboard/frontend/core.js";

test("generic demo has valid full, paired and tandem breakers",()=>{
  validate(sample);
  assert.equal(label(panelCircuits(sample.panels[0])[1]),"2/4");
  assert.equal(label(panelCircuits(sample.panels[0]).at(-1)),"29B");
});
test("search finds fixtures, rooms, notes and paired numbers",()=>{
  assert.ok(matches(panelCircuits(sample.panels[0])[0],"Kitchen counter"));
  assert.ok(matches(panelCircuits(sample.panels[0])[1],"2/4"));
  assert.ok(matches(panelCircuits(sample.panels[0])[6],"WORKBENCH"));
  assert.ok(!matches(panelCircuits(sample.panels[0])[0],"garage"));
});
test("import rejects overlapping circuits and impossible dates",()=>{
  const d=structuredClone(sample);
  d.panels[0].breakers[1].slot=1;
  assert.throws(()=>validate(d),/Overlapping/);
  const e=structuredClone(sample);
  rawCircuits(e.panels[0])[0].verified="2026-02-30";
  assert.throws(()=>validate(e),/date/);
});
test("malformed fields fail before the renderer sees them",()=>{
  for(const broken of [null, [], {}, {schema_version:1,revision:0,panels:[{}]}]) assert.throws(()=>validate(broken));
  const d=structuredClone(sample); rawCircuits(d.panels[0])[0].fixtures=[null];
  assert.throws(()=>validate(d));
});
test("user strings are escaped in print HTML and compact print hides details",()=>{
  assert.equal(escapeHTML('<img src=x onerror="bad">'),"&lt;img src=x onerror=&quot;bad&quot;&gt;");
  const p=structuredClone(sample.panels[0]); p.name="<script>alert(1)</script>";
  const html=printHTML(p,{width:5,font:9});
  assert.ok(html.includes("width:5in"));
  assert.ok(html.includes("font-size:9pt"));
  assert.ok(!html.includes("<script>alert"));
  assert.ok(html.includes("Part of 2/4"));
  assert.ok(html.includes("Window-wall outlets"));
  assert.ok(!printHTML(p,{details:false}).includes("Window-wall outlets"));
});

test("batch numbering continues across circuits, preserving room spelling",()=>{
  const existing=[{id:"a",room:"Kitchen",name:"Outlet #2"},{id:"b",room:"Kitchen",name:"Outlet #7"},{id:"c",room:"Garage",name:"Outlet #99"}];
  const additions=numberedFixtures(existing,{room:" kitchen ",count:3});
  assert.deepEqual(additions.map(f=>f.name),["Outlet #8","Outlet #9","Outlet #10"]);
  assert.ok(additions.every(f=>f.room === "Kitchen"));
  assert.equal(new Set(additions.map(f=>f.id)).size,3);
});
test("batch validates collisions, counts and regex-sensitive prefixes without mutation",()=>{
  const existing=[{id:"a",room:"Kitchen",name:"Outlet #1"},{id:"b",room:"Kitchen",name:"Light (wall) #2"}];
  const before=structuredClone(existing);
  assert.throws(()=>numberedFixtures(existing,{room:"Kitchen",start:1,count:2}),/already exists/);
  assert.throws(()=>numberedFixtures(existing,{room:"Kitchen",count:101}),/1 and 100/);
  assert.throws(()=>numberedFixtures(existing,{room:"",count:2}),/room name/);
  assert.equal(numberedFixtures(existing,{room:"Kitchen",prefix:"Light (wall)",kind:"light",count:1})[0].name,"Light (wall) #3");
  assert.deepEqual(existing,before);
});
test("duplicate fixture keeps details while choosing a fresh id and label",()=>{
  const fixture={id:"a",room:"Office",name:"Outlet #1",kind:"outlet",notes:"North wall"};
  const copied=copyFixture([fixture],fixture);
  assert.equal(copied.name,"Outlet #2"); assert.equal(copied.notes,fixture.notes); assert.notEqual(copied.id,fixture.id);
  const named={...fixture,name:"Desk light"};
  assert.equal(copyFixture([named,{...named,id:"b",name:"Desk light (copy)"}],named).name,"Desk light (copy 2)");
});
test("mapping queue orders tandem halves and omits dated circuits",()=>{
  const pending=needsVerification(sample.panels[0]);
  assert.equal(pending[0].slot,3);
  assert.equal(pending.at(-2).tandem,"A"); assert.equal(pending.at(-1).tandem,"B");
  assert.ok(pending.every(c=>!c.verified));
  assert.equal(needsVerification(sample.panels[0],"workbench").length,1);
});
test("room suggestions deduplicate spelling case without rewriting records",()=>{
  const d=structuredClone(sample), fixture=structuredClone(rawCircuits(d.panels[0])[0].fixtures[0]);
  rawCircuits(d.panels[0])[0].fixtures.push({...fixture,id:"another",room:"kitchen"});
  const names=roomNames(d);
  assert.equal(names.filter(r=>r.toLowerCase()==="kitchen").length,1);
  assert.equal(allFixtures(d).length,allFixtures(sample).length+1);
  assert.equal(rawCircuits(d.panels[0])[0].fixtures.at(-1).room,"kitchen");
});
test("verification uses the user's local calendar date",()=>{
  const d=new Date(2026,11,4,0,1);
  assert.equal(localDate(d),"2026-12-04");
});
test("print paper dimensions prevent accidental scaling and reject invalid sizes",()=>{
  assert.equal(printOptions({width:100/25.4,paper:"a4"}).width,100/25.4);
  assert.throws(()=>printOptions({width:10,paper:"letter"}),/wider/);
  assert.equal(printOptions({width:10,paper:"letter",orientation:"landscape"}).width,10);
  assert.throws(()=>printOptions({width:NaN}),/width/);
  assert.throws(()=>printOptions({paper:"<script>"}),/supported/);
  assert.throws(()=>printOptions({paper:"__proto__"}),/supported/);
  const html=printHTML(sample.panels[0],{paper:"a4",cutline:true,details:false});
  assert.ok(html.includes("size:A4 portrait")); assert.ok(html.includes("outline:1px dashed"));
});
test("IDs also work on local HTTP URLs without randomUUID",()=>{
  const descriptor=Object.getOwnPropertyDescriptor(crypto,"randomUUID");
  Object.defineProperty(crypto,"randomUUID",{value:undefined,configurable:true});
  try { assert.match(uid(),/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/); }
  finally { if(descriptor) Object.defineProperty(crypto,"randomUUID",descriptor); else delete crypto.randomUUID; }
});

const areas={lanai:"Lanai",kitchen:"Kitchen",den:"Den",den_2:" den"};
const roomsOf=d=>allFixtures(d).map(f=>[f.room,f.area_id]);
test("version 1 rooms link to one matching area and otherwise stay text",()=>{
  const old={...structuredClone(legacySample),schema_version:1}, f=old.panels[0].circuits[0].fixtures;
  f.splice(0,f.length,{id:"a",room:" lanai ",name:"Outlet",kind:"outlet",notes:""},{id:"b",room:"DEN",name:"Light",kind:"light",notes:""},{id:"c",room:"Garage",name:"Plug",kind:"outlet",notes:""});
  const before=structuredClone(old), migrated=migrate(old,areas);
  assert.deepEqual(old,before);
  assert.equal(migrated.schema_version,3);
  assert.deepEqual(roomsOf(migrated).slice(0,3),[[" lanai ","lanai"],["DEN",undefined],["Garage",undefined]]);
  assert.deepEqual(roomsOf(migrate(old)),old.panels.flatMap(p=>p.circuits.flatMap(c=>c.fixtures.map(f=>[f.room,f.area_id]))));
  f[0].area_id="lanai"; assert.throws(()=>migrate(old,areas),/fixture fields/);
});
test("current directories are not relinked",()=>{
  const d=structuredClone(sample); rawCircuits(d.panels[0])[0].fixtures[0].area_id="lanai";
  assert.equal(migrate(d,areas),d);
  assert.equal(validate(d),d);
});
test("a renamed area keeps its link and shows the new name",()=>{
  const d=structuredClone(sample), f=rawCircuits(d.panels[0])[0].fixtures[0];
  Object.assign(f,{room:"Lanai",area_id:"lanai"});
  areaRooms(d,{lanai:"Patio"});
  assert.equal(f.room,"Patio");
  assert.equal(areaFor(f.room,{lanai:"Patio"},f),"lanai");
  assert.equal(areaFor("Patio",{lanai:"Patio",patio:"Patio"},f),"lanai");
  assert.equal(areaFor("Patio",{},f),"lanai");
  assert.equal(areaFor("Garage",{lanai:"Patio"},f),"");
  assert.equal(areaFor("Den",areas),"");
  assert.equal(areaFor("kitchen",areas),"kitchen");
});
test("malformed area IDs are rejected",()=>{
  for(const bad of ["Lanai","living room","../lanai","lanai.x","a".repeat(256),5,null]) {
    const d=structuredClone(sample); rawCircuits(d.panels[0])[0].fixtures[0].area_id=bad;
    assert.throws(()=>validate(d),/area ID/);
  }
  assert.equal(areaFor("Bad",{"Bad Area":"Bad"}),"");
});
