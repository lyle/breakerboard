import test from "node:test";
import assert from "node:assert/strict";
import {sample} from "../demo/sample.js";
import {allFixtures,panelCircuits,rawCircuits,newBreaker} from "../custom_components/breakerboard/frontend/core.js";

const registry=new Map();
globalThis.customElements={get:key=>registry.get(key),define:(key,c)=>registry.set(key,c)};
globalThis.window={customCards:[]};
globalThis.HTMLElement=class{
  attachShadow(){this.shadowRoot={addEventListener(){},querySelectorAll(){return[];},querySelector(s){return s==="dialog"?{scrollTop:0,close(){},querySelector(){return null;}}:null;}};}
};
await import("../custom_components/breakerboard/frontend/breakerboard.js");
function app(){
  const a=new (registry.get("breakerboard-panel"))();
  a.doc=structuredClone(sample);a.panelId=a.doc.panels[0].id;a.canEdit=true;
  a.openDialog=(html)=>{a.markup=html;};a.render=()=>{a.rendered=(a.rendered||0)+1;};
  return a;
}

test("panel markup renders one breaker with four handles and three circuit buttons",()=>{
  const a=app(), b=newBreaker(20,"quad");b.id="test-quad";b.part_number="QC-50";
  const c=(id,handles,amps)=>({id,handles,amps,name:id,notes:"",verified:"",fixtures:[]});
  b.circuits=[c("lights",[0],15),c("oven",[1,2],50),c("spare",[3],15)];
  a.selectedPanel.breakers.push(b);
  const html=a.slot(20);
  assert.equal((html.match(/class="physical-handle /g)||[]).length,4);
  assert.equal((html.match(/class="breaker circuit-button/g)||[]).length,3);
  assert.equal((html.match(/class="physical-body"/g)||[]).length,1);
  assert.match(html,/Circuit 20B\/22A: oven/);assert.equal(a.slot(22),"");
  a.breakerDialog(b);assert.match(a.markup,/QC-50/);assert.match(a.markup,/aria-label="Circuit name for 20B\/22A" value="oven"/);assert.match(a.markup,/aria-label="Amps for 20B\/22A" value="50"/);
  a.circuitDialog(panelCircuits(a.selectedPanel).find(c=>c.id==="oven"));
  assert.match(a.markup,/Assigned handles/);assert.match(a.markup,/value="1,2"/);
});
test("area registry rename redraws read-only view but leaves open editor intact",()=>{
  const a=app(), f=allFixtures(a.doc)[0], c=rawCircuits(a.selectedPanel)[0], date=c.verified;
  f.area_id="kitchen";a.hass={areas:{kitchen:{name:"Kitchen"}}};
  const before=a.rendered;a.circuitDialog(panelCircuits(a.selectedPanel)[0]);
  assert.match(a.markup,/Kitchen/);
  a.hass={areas:{kitchen:{name:"New kitchen"},other:{name:"Kitchen"}}};
  assert.equal(a.rendered,before);assert.equal(a.editor.value.fixtures[0].room,"Kitchen");
  a.closeDialog();assert.equal(f.room,"New kitchen");assert.equal(f.area_id,"kitchen");assert.equal(c.verified,date);
  a.hass={areas:{kitchen:{name:"Renamed again"}}};assert.equal(f.room,"Renamed again");
});

test("ties join each multi-handle circuit, including the outer pair of a quad",()=>{
  const a=app(), c=(id,handles)=>({id,handles,amps:20,name:id,notes:"",verified:"",fixtures:[]});
  const ties=(type,span,...circuits)=>(a.drawBreaker({...newBreaker(20,type,span),circuits}).match(/class="tie [a-z]*"/g)||[]).map(x=>x.slice(11,-1));
  assert.deepEqual(ties("standard",3,c("pump",[0,1,2])),["",""]);
  assert.deepEqual(ties("tandem",1,c("one",[0]),c("two",[1])),[]);
  assert.deepEqual(ties("quad",2,c("outer",[0,3]),c("inner",[1,2])),["around",""]);
});
test("breaker and circuit guide shows once in the sidebar page, not in dashboard cards",()=>{
  const store=new Map();globalThis.localStorage={getItem:k=>store.get(k)??null,setItem:(k,v)=>store.set(k,v)};
  try {
    const make=tag=>{const a=app();a.tagName=tag;return a;};
    assert.equal(make("BREAKERBOARD-PANEL").guideOpen,true);assert.equal(make("BREAKERBOARD-CARD").guideOpen,false);
    store.set("breakerboard-breaker-circuit-guide","seen");
    assert.equal(make("BREAKERBOARD-PANEL").guideOpen,false);
  } finally { delete globalThis.localStorage; }
});
