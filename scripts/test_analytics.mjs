import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { runInNewContext } from "node:vm";

const script = readFileSync(new URL("../dist/assets/analytics.js", import.meta.url), "utf8");
const canonical = "https://teralab.no/forecasts/no1/";

function fixture(options = {}) {
  function element() {
    return { hidden: true, listeners: {}, focus() {}, addEventListener(kind, fn) { this.listeners[kind] = fn; } };
  }
  function storage() {
    const entries = new Map();
    return { getItem: k => entries.get(k) ?? null, setItem: (k,v) => entries.set(k,v), removeItem: k => entries.delete(k) };
  }
  const localStorage = storage();
  const sessionStorage = storage();
  const requests = [];
  const settings = element();
  const panel = element();
  const buttons = ["no","yes"].map(value => ({...element(), dataset: {analyticsChoice: value}}));
  panel.querySelectorAll = () => buttons;
  panel.querySelector = () => buttons[0];
  const document = {...element(), currentScript: {dataset: {project:"phc_testonly",region:"eu"}},
    referrer:"https://www.google.no/search?q=private", querySelector(selector) {
      if (selector === ".analytics-consent") return panel;
      if (selector === "[data-analytics-settings]") return settings;
      return {href: canonical};
    }};
  if (options.choice) localStorage.setItem("teralab.usage.v1", options.choice);
  runInNewContext(script, {document, window:element(), location:new URL(options.url || canonical+"?secret=value"),
    navigator:options.navigator || {}, URL, localStorage, sessionStorage, crypto:{randomUUID:()=>"test-visit"},
    fetch:(target, request)=>{ requests.push({target,request,payload:JSON.parse(request.body)}); return Promise.resolve(); }});
  return {allow:()=>buttons[1].listeners.click(), decline:()=>buttons[0].listeners.click(), requests, document, settings, panel, sessionStorage};
}

test("opt-in sends only canonical pages and coarse referrals, withdrawal stops collection", () => {
  const f = fixture();
  assert.equal(f.panel.hidden,false);
  assert.equal(f.requests.length,0);
  f.allow();
  const {target,request,payload} = f.requests[0];
  assert.equal(target,"https://e.teralab.no/i/v0/e/");
  assert.equal(request.referrerPolicy,"no-referrer");
  assert.equal(payload.properties.$current_url,canonical);
  assert.equal(payload.properties.referral_source,"Google");
  assert.equal(payload.properties.$process_person_profile,false);
  assert.doesNotMatch(request.body,/private|secret|testonly@/);
  f.document.listeners["teralab:calculated"]({detail:"household"});
  assert.equal(f.requests.at(-1).payload.properties.tool,"household");
  f.document.listeners.click({target:{closest:()=>({href:"https://teralab.no/downloads/TeraLab.xlsx?private=1"})}});
  assert.equal(f.requests.at(-1).payload.properties.file_type,"xlsx");
  assert.doesNotMatch(f.requests.at(-1).request.body,/private/);
  f.document.listeners.click({target:{closest:()=>({href:"https://www.linkedin.com/company/teralab-no/",
    dataset:{linkedinClick:"",slug:"samme-land-fredag",target:"company"}})}});
  assert.equal(f.requests.at(-1).payload.event,"linkedin_click");
  assert.equal(f.requests.at(-1).payload.properties.slug,"samme-land-fredag");
  assert.equal(f.requests.at(-1).payload.properties.target,"company");
  f.decline();
  assert.equal(f.sessionStorage.getItem("teralab.visit.v1"),null);
  f.document.listeners["teralab:calculated"]({detail:"company"});
  assert.equal(f.requests.length,4);
});

test("declined choices, privacy signals and unofficial hosts suppress all requests", () => {
  for (const options of [{choice:"no"},{choice:"yes",navigator:{globalPrivacyControl:true}},
    {choice:"yes",navigator:{doNotTrack:"1"}},{choice:"yes",url:"https://example.com/"}]) {
    const f = fixture(options);
    assert.equal(f.requests.length,0);
    assert.equal(f.panel.hidden,true);
  }
});
