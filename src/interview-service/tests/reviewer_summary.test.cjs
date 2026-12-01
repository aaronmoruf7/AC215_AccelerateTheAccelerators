// Exercise the actual read-only renderer with a tiny text-only DOM. No network,
// browser packages or model calls. This also makes accidental HTML writes fail.
const test = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const path = require('node:path');
class Element {
  constructor(tag, text = '') { this.tagName=tag; this.children=[]; this.dataset={}; this.attributes={}; this._text=text; this.className=''; this.classList={add:(name)=>{this.className+=` ${name}`;}}; }
  set innerHTML(_) { throw Error('untrusted HTML is forbidden'); }
  set textContent(text) { this._text=String(text); this.children=[]; }
  get textContent() { return this._text+this.children.map(child=>child.textContent).join(''); }
  get firstChild() { return this.children[0]; }
  append(...children) { this.children.push(...children); }
  replaceChildren(...children) { this._text=''; this.children=[...children]; }
  setAttribute(key,value) { this.attributes[key]=value; }
  removeAttribute(key) { delete this.attributes[key]; }
  addEventListener() {}
}
const walk = root => [root,...root.children.flatMap(walk)];
const byClass = (root,name) => walk(root).filter(item=>item.className.split(' ').includes(name));
function renderer(request) {
  const container=new Element('section'), window={};
  vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../src/interviewer/static/reviewer-summary.js'),'utf8'), {
    window,document:{createElement:tag=>new Element(tag),createTextNode:text=>new Element('#text',text)},
  });
  return {container,view:window.ApertureReviewer.create({container,request})};
}
const turn = () => new Promise(resolve=>setImmediate(resolve));
function projection(overrides={}) {
  return {session_id:'s1',revision:3,status:'finished',mode:'demo',summary:{established:[],concerns:[],unresolved:[]},activity:{asked_count:1,answered_count:1,assessed_count:1},evidence:[],targets:[],limits:[],...overrides};
}
test('withheld conclusions show a warning and retain original labels only in disclosure',async()=>{
  const body=projection({targets:[{target_id:'t1',question:'Is delivery repeatable?',resolution:null,finding:null,support_status:'needs_review',support_qualification:'The exact quote cannot be matched to the recorded answer.',recorded_resolution:'sufficiently_addressed',recorded_finding:'supports',recorded_explanation:'Original label.',excluded_evidence_ids:['old-claim'],activity:{asked:true,answered:true,assessed:true,linkage_complete:true},interview_attention:{disposition:'parked'},requirements:[{information_need:'Repeat delivery',coverage:'captured',recorded_coverage:'captured',evidence_eligible:false}]}]});
  const {view,container}=renderer(async()=>body); view.update(body,true); await turn();
  const axes=byClass(container,'reviewer-target-axes')[0];
  assert.match(axes.textContent,/Evidence sufficiency: Needs evidence review/);
  assert.match(axes.textContent,/Business finding: Needs evidence review/);
  assert.doesNotMatch(axes.textContent,/sufficiently addressed|supports/);
  assert.match(byClass(container,'reviewer-support-warning')[0].textContent,/exact quote/);
  const recorded=byClass(container,'reviewer-recorded-labels')[0];
  assert.equal(recorded.tagName,'details'); assert.match(recorded.textContent,/sufficiently addressed/);
  assert.match(recorded.textContent,/old-claim/);
  assert.match(container.textContent,/Recorded coverage alone does not establish sufficiency/);
});
test('eligible conclusions preserve independent activity, sufficiency and parked attention',async()=>{
  const body=projection({targets:[{target_id:'t1',question:'Question',resolution:'sufficiently_addressed',finding:'challenges',support_status:'eligible',activity:{asked:true,answered:true,assessed:true,linkage_complete:true},interview_attention:{disposition:'parked'}}]});
  const {view,container}=renderer(async()=>body); view.update(body,true); await turn();
  assert.match(byClass(container,'reviewer-target-axes')[0].textContent,/sufficiently addressed.*challenges.*parked/);
  assert.equal(byClass(container,'reviewer-support-warning').length,0);
});
test('summary links exact hostile text as text, not HTML',async()=>{
  const quote='  <img src=x onerror=alert(1)>\nexact answer  ';
  const body=projection({summary:{established:[{text:'Recorded interpretation',evidence_ids:['c1']}]},evidence:[{claim_id:'c1',quote,active:true,source_type:'interview'}]});
  const {view,container}=renderer(async()=>body); view.update(body,true); await turn();
  assert.equal(byClass(container,'claim-quote')[0].textContent,quote);
});
test('a late GET never replaces the other session and hidden panels make no request',async()=>{
  const pending=[]; const {view,container}=renderer(url=>new Promise(resolve=>pending.push({url,resolve})));
  view.update(projection(),false); assert.equal(pending.length,0);
  view.update(projection(),true);
  view.update(projection({session_id:'s2'}),true);
  pending[1].resolve(projection({session_id:'s2'})); await turn();
  pending[0].resolve(projection()); await turn();
  assert.equal(container.dataset.sessionId,'s2');
  view.update(projection({session_id:'s2'}),true); assert.equal(pending.length,2);
});
