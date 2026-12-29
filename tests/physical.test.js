import test from "node:test";
import assert from "node:assert/strict";
import {legacySample,sample} from "../demo/sample.js";
import {allFixtures,areaFor,areaRooms,copyFixture,freeHandles,handleLabel,label,migrate,newBreaker,newCircuit,panelCircuits,printHTML,putCircuit,rawCircuits,validate,promoteTandem,quadStarts,splitQuad,combineQuadCircuits} from "../custom_components/breakerboard/frontend/core.js";
import {makeBackup,parseBackup} from "../custom_components/breakerboard/frontend/media.js";

const doc=()=>structuredClone(sample);
const quad=()=>({id:"quad-20",slot:20,type:"quad",span:2,part_number:"Q-TEST",notes:"Recorded hardware",circuits:[
  {id:"q1",handles:[0],name:"Kitchen lights",amps:15,notes:"",verified:"2026-12-26",fixtures:[]},
  {id:"q2",handles:[1,2],name:"Oven",amps:50,notes:"",verified:"2026-12-26",fixtures:[{id:"qf",room:"Kitchen",area_id:"kitchen",name:"Oven",kind:"appliance",notes:"",photo_id:"a".repeat(64)}],power_entity_id:"sensor.oven_power"},
  {id:"q3",handles:[3],name:"Spare circuit",amps:15,notes:"",verified:"",fixtures:[]}
]});

test("v2 migration groups tandem halves without changing circuit IDs, fixtures or links",()=>{
  const old=structuredClone(legacySample), original=structuredClone(old);
  old.panels[0].circuits[0].fixtures[0].area_id="kitchen";
  original.panels[0].circuits[0].fixtures[0].area_id="kitchen";
  const d=migrate(old,{kitchen:"Renamed"}), p=d.panels[0];
  assert.equal(d.schema_version,3);assert.deepEqual(old,original);
  assert.equal(p.breakers.filter(b=>b.type==="tandem").length,1);
  const b=p.breakers.find(b=>b.type==="tandem");
  assert.deepEqual(b.circuits.map(c=>[c.id,c.handles]),[["c-29a",[0]],["c-29b",[1]]]);
  assert.equal(rawCircuits(p).length,old.panels[0].circuits.length);
  for(const c of old.panels[0].circuits) {
    const {slot,poles,tandem,...data}=c, migrated=rawCircuits(p).find(x=>x.id===c.id), {handles,...after}=migrated;
    assert.deepEqual(after,data);
  }
  assert.equal(allFixtures(d)[0].room,"Kitchen");
  assert.equal(allFixtures(d)[0].area_id,"kitchen");
});
test("a lone tandem half migrates as one physical tandem, with its other handle free",()=>{
  const old=structuredClone(legacySample);
  old.panels[0].circuits=old.panels[0].circuits.filter(c=>c.id!=="c-29a");
  const b=migrate(old).panels[0].breakers.find(b=>b.type==="tandem");
  assert.deepEqual(b.circuits[0].handles,[1]);assert.deepEqual(freeHandles(b),[[0]]);
});
test("quad maps tied inner handles to one circuit; print and backup preserve actual positions",()=>{
  const d=doc();d.panels[0].breakers.push(quad());validate(d);
  const b=d.panels[0].breakers.at(-1), c=panelCircuits(d.panels[0]).find(c=>c.id==="q2");
  assert.equal(label(c),"20B/22A");assert.equal(c.poles,2);
  assert.equal(handleLabel(b,[0,3]),"20A/22B");
  const html=printHTML(d.panels[0]);assert.ok(html.includes("20B/22A"));assert.ok(html.includes("Oven"));
  const backup=makeBackup(d,{["a".repeat(64)]:"/9j/AAAA"});
  assert.deepEqual(parseBackup(backup).document,d);
  assert.deepEqual(freeHandles(b),[]);
});
test("physical overlaps, invalid ties, duplicate handles and spillovers are rejected",()=>{
  for(const mutation of [
    b=>b.slot=29,
    b=>b.slot=30,
    b=>b.span=1,
    b=>b.circuits[1].handles=[0,1],
    b=>b.circuits[1].handles=[2,1],
    b=>b.circuits[1].handles=[0,3],
    b=>b.circuits[1].handles=[1,1],
    b=>b.circuits[1].handles=["1",2],
    b=>b.circuits[1].id=b.circuits[0].id
  ]){const d=doc(),b=quad();mutation(b);d.panels[0].breakers.push(b);assert.throws(()=>validate(d));}
});
test("hardware editing preserves metadata and circuit IDs",()=>{
  const d=doc(), p=d.panels[0], b=quad();p.breakers.push(b);
  const c=panelCircuits(p).find(c=>c.id==="q2");c.name="Main oven";putCircuit(p,c);validate(d);
  assert.equal(p.breakers.at(-1).part_number,"Q-TEST");assert.equal(p.breakers.at(-1).id,"quad-20");
  assert.deepEqual(p.breakers.at(-1).circuits.find(c=>c.id==="q2").handles,[1,2]);
  const single=p.breakers.find(b=>b.slot===1);single.part_number="X-1";
  const first=panelCircuits(p).find(c=>c.id==="c-1");first.slot=19;putCircuit(p,first);validate(d);
  assert.equal(single.slot,19);assert.equal(single.part_number,"X-1");
});
test("empty standard and quad hardware can be saved and assigned",()=>{
  const d=doc(),p=d.panels[0], b=newBreaker(20,"quad");p.breakers.push(b);validate(d);
  const c=newCircuit(b,[1,2]);c.fixedBreaker=true;c.name="Oven";c.amps=50;putCircuit(p,c);validate(d);
  assert.deepEqual(freeHandles(b),[[0],[3],[0,3]]);
});
test("stale editor cannot unlink or retarget a renamed area; unlinked text stays unlinked",()=>{
  const previous={room:"Lanai",area_id:"lanai"};
  assert.equal(areaFor("Lanai",{lanai:"Patio",other:"Lanai"},previous),"lanai");
  assert.equal(areaFor("Patio",{lanai:"Patio"},previous),"lanai");
  assert.equal(areaFor("Lanai",{},previous),"lanai");
  assert.equal(areaFor("Garage",{garage:"Garage"},previous),"garage");
  assert.equal(areaFor("Office",{office:"Office"},{room:"Office",persisted:true}),"");
  const f={id:"x",room:"Lanai",area_id:"lanai",name:"Outlet #1",kind:"outlet",notes:""};
  assert.equal(copyFixture([f],f).area_id,"lanai");
  const d=doc();allFixtures(d)[0].area_id="kitchen";const c=rawCircuits(d.panels[0])[0], checked=c.verified;
  areaRooms(d,{kitchen:"New kitchen"});assert.equal(allFixtures(d)[0].room,"New kitchen");assert.equal(c.verified,checked);
});
test("strict legacy versions reject malformed documents and v1 area IDs",()=>{
  for(const version of [true,0,99,null])assert.throws(()=>migrate({...legacySample,schema_version:version}));
  const d=structuredClone(legacySample);d.schema_version=1;d.panels[0].circuits[0].fixtures[0].area_id="kitchen";assert.throws(()=>migrate(d));
});


test("existing tandem workaround can become a quad without losing circuit IDs or fixtures",()=>{
  const old=structuredClone(legacySample),p=old.panels[0];
  const make=(id,slot,tandem,amps)=>({id,slot,tandem,poles:1,amps,name:id,notes:"",verified:"2026-12-26",fixtures:[{id:id+"-f",room:"Kitchen",kind:"outlet",name:id,notes:""}]});
  p.circuits.push(make("left-top",20,"A",15),make("inner-top",20,"B",50),make("inner-bottom",22,"A",50),make("right-bottom",22,"B",15));
  const d=migrate(old),panel=d.panels[0],b=panel.breakers.find(b=>b.slot===20);
  promoteTandem(panel,b.id);validate(d);
  assert.equal(b.type,"quad");
  assert.deepEqual(b.circuits.map(c=>[c.id,c.handles]),[["left-top",[0]],["inner-top",[1]],["inner-bottom",[2]],["right-bottom",[3]]]);
  const merge=combineQuadCircuits(b,[1,2]);validate(d);
  assert.equal(merge.verified,"");assert.deepEqual(merge.handles,[1,2]);
  assert.deepEqual(merge.fixtures.map(f=>f.id),["inner-top-f","inner-bottom-f"]);
  assert.equal(b.circuits.length,3);
  assert.ok(merge.notes.includes("inner-bottom"));
});
test("combining halves rejects inconsistent amperage or monitor readings",()=>{
  const b=quad();const inner=b.circuits[1];b.circuits.splice(1,1,{...inner,handles:[1],power_entity_id:"sensor.one"},{...inner,id:"q2-second",handles:[2],power_entity_id:"sensor.two",fixtures:[]});
  const before=structuredClone(b);assert.throws(()=>combineQuadCircuits(b,[1,2]),/monitor/);assert.deepEqual(b,before);
  b.circuits[2].amps=40;assert.throws(()=>combineQuadCircuits(b,[1,2]),/amperage/);
});
const tandem=(slot,...halves)=>({...newBreaker(slot,"tandem"),id:`t-${slot}`,circuits:halves.map(h=>({id:`c-${slot}${"AB"[h]}`,handles:[h],name:`${slot}${"AB"[h]}`,amps:20,notes:"",verified:"2026-12-26",fixtures:[]}))});
const positions=p=>Object.fromEntries(panelCircuits(p).filter(c=>/^c-\d+[AB]$/.test(c.id)).map(c=>[c.name,label(c)]));
test("a quad can start from either tandem of the pair",()=>{
  const start=()=>{const d=doc(),p=d.panels[0];p.breakers.push(tandem(20,0,1),tandem(22,0,1),tandem(24,0,1));return {d,p};};
  const {d,p}=start(), lower=p.breakers.find(b=>b.slot===22);
  assert.deepEqual(quadStarts(p,lower),[20,22]);
  const b=promoteTandem(p,lower.id,20);validate(d);
  assert.equal(b.id,"t-20");assert.equal(b.slot,20);assert.equal(b.type,"quad");
  assert.ok(!p.breakers.some(x=>x.id==="t-22") && p.breakers.some(x=>x.id==="t-24"));
  assert.deepEqual(positions(p),{"20A":"20A","20B":"20B","22A":"22A","22B":"22B","24A":"24A","24B":"24B"});
  const other=start();promoteTandem(other.p,"t-22");validate(other.d);
  assert.equal(other.p.breakers.find(b=>b.id==="t-22").type,"quad");
});
test("a quad can grow into the empty space above; other breakers block it",()=>{
  const d=doc(),p=d.panels[0];p.breakers.push(tandem(22,0,1));
  const b=promoteTandem(p,"t-22",20);validate(d);
  assert.equal(b.slot,20);assert.deepEqual(positions(p),{"22A":"22A","22B":"22B"});
  const e=doc(),q=e.panels[0];q.breakers.push(tandem(20,0),newBreaker(22));
  assert.deepEqual(quadStarts(q,q.breakers.find(b=>b.id==="t-20")),[]);
  assert.throws(()=>promoteTandem(q,"t-20"),/occupied/);assert.throws(()=>promoteTandem(q,"t-20",10),/adjacent/);
});
test("an untied quad splits into two tandems and back without losing anything",()=>{
  const d=doc(),p=d.panels[0];p.breakers.push(tandem(20,0,1),tandem(22,1));
  const before=positions(p), b=promoteTandem(p,"t-20");b.part_number="Q-1";
  splitQuad(p,b.id);validate(d);
  assert.deepEqual(positions(p),before);assert.equal(b.part_number,"Q-1");
  assert.deepEqual(p.breakers.filter(x=>[20,22].includes(x.slot)).map(x=>[x.slot,x.type,x.span]),[[20,"tandem",1],[22,"tandem",1]]);
  promoteTandem(p,b.id);validate(d);assert.deepEqual(positions(p),before);
  const tied=quad();p.breakers=p.breakers.filter(x=>x.slot<20);p.breakers.push(tied);const copy=structuredClone(p);
  assert.throws(()=>splitQuad(p,tied.id),/Oven uses tied handles 20B\/22A/);assert.deepEqual(p,copy);
});
test("splitting an untied quad preserves both physical tandem positions even if one is unlabeled",()=>{
  for(const handles of [[],[0],[3]]){
    const d=doc(),p=d.panels[0],b=newBreaker(20,"quad");
    b.part_number="Q-UNLABELED";b.notes="Physical hardware exists even without labeled circuits";
    b.circuits=handles.map(h=>({...tandem(20,h%2).circuits[0],handles:[h],power_entity_id:"sensor.test_power",fixtures:[{id:"fixture-"+h,room:"Kitchen",name:"Test fixture",kind:"light",notes:"",area_id:"kitchen",entity_id:"light.test"}]}));
    p.breakers.push(b);validate(d);
    const snapshot=panelCircuits(p).filter(c=>c.breakerId===b.id).map(c=>({id:c.id,position:label(c),fixtures:c.fixtures,verified:c.verified,power:c.power_entity_id}));
    splitQuad(p,b.id);validate(d);
    assert.equal(p.breakers.find(x=>x.slot===20)?.type,"tandem");
    assert.equal(p.breakers.find(x=>x.slot===22)?.type,"tandem");
    assert.equal(b.part_number,"Q-UNLABELED");assert.ok(b.notes);
    assert.deepEqual(panelCircuits(p).filter(c=>snapshot.some(s=>s.id===c.id)).map(c=>({id:c.id,position:label(c),fixtures:c.fixtures,verified:c.verified,power:c.power_entity_id})),snapshot);
  }
});
