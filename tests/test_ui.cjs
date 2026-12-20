// Optional UI-handler checks. Run: node tests/test_ui.cjs
// Uses a minimal DOM/fetch boundary in Node VM to exercise actual app handlers.
// This is not a browser rendering or layout test; Node is not needed to run the app.

const fs = require('fs');
const vm = require('vm');
const assert = require('node:assert/strict');
const elements = new Map();
class Element {
  constructor() {this.value=''; this.checked=false; this.disabled=false; this.hidden=false; this.open=false; this.dataset={}; this.handlers={}; this.classList={toggle(){},add(){},remove(){}}; this.style={}; this.innerHTML='';this.textContent='';this.children=[];this.clientWidth=640;this.clientHeight=480;}
  querySelector(s) {return element(s);}
  querySelectorAll() {return [];}
  addEventListener(type, handler) {this.handlers[type]=handler;}
  setAttribute() {}
  removeAttribute() {}
  showModal() {this.open=true;}
  close() {this.open=false;}
  append(...children) {this.children.push(...children);}
  replaceChildren(...children) {this.children=[...children];}
  remove() {}
  closest() {return null;}
  focus() {}
}
function element(s) {if (!elements.has(s)) elements.set(s,new Element()); return elements.get(s);}
const calls=[];
let pendingPost=null;
let imageResponse=null, referenceResponse=[];
const models=[{id:7,name:'Model A',default_query:'Model A',consent:true,reference_count:1,pending_enrollment_count:2},{id:8,name:'Model B',default_query:'Model B',consent:true,reference_count:1,pending_enrollment_count:0}];
const ctx = {document:{querySelector:element,querySelectorAll:()=>[],createElement:()=>new Element(),activeElement:null},window:{},location:{hash:''},URL,URLSearchParams,Set,Blob,ArrayBuffer,Intl,console,FormData:class {constructor(form) {this.entries=form.entries||new Map();} get(k){return this.entries.get(k) ?? null;} has(k){return this.entries.has(k);} getAll(k){const v=this.get(k); return Array.isArray(v)?v:v==null?[]:[v];}},setTimeout(){},clearInterval(){},fetch:async(path,opts={})=>{calls.push({path,opts,body:opts.body?JSON.parse(opts.body):null});let data={};if(path==='/api/models')data={models};else if(path==='/api/jobs')data=opts.method?{job:{id:1}}:{jobs:[]};else if(/^\/api\/images\/\d+$/.test(path))data={image:imageResponse};else if(/^\/api\/models\/\d+\/references$/.test(path))data={references:referenceResponse};else if(path.startsWith('/api/enrollment?'))data={candidates:[],total:0,pending_count:0,pages:1};else if(path==='/api/enrollment/review'){if(pendingPost) await pendingPost;data={confirmed:1,rejected:0,skipped:1,results:[{id:42,status:'confirmed'},{id:43,status:'stale',error:'Reference changed <check>'}]};}return {ok:true,status:200,json:async()=>data};}};
const source=fs.readFileSync(require('node:path').join(__dirname, '../imagedetector/static/app.js'),'utf8');
const tested=source.split('  // Initialization.')[0]+'  globalThis.ui = {state,openJobForm,candidatePreview,enrollmentCard,reviewEnrollment,syncEnrollmentSelection,faceLabel,openImage,openReferences,drawBoxes};\n})();';
vm.createContext(ctx);vm.runInContext(tested,ctx);
const ui=ctx.ui;
const settle=async()=>{for(let i=0;i<12;i++)await new Promise(setImmediate);};
(async()=>{
  await ui.openJobForm(null,'',7);
  assert.match(element('#modal-content').innerHTML,/id="name"[^>]*value="Model A"/);
  assert.match(element('#modal-content').innerHTML,/id="query"[^>]*value="Model A"/);
  element('#name').value='Model A';element('#query').value='Model A';
  element('#job-model').handlers.change({target:{value:'8'}});
  assert.equal(element('#name').value,'Model B');assert.equal(element('#query').value,'Model B');
  element('#name').value='My custom collection';element('#query').value='Model B red coat';
  element('#job-model').handlers.change({target:{value:'7'}});
  assert.equal(element('#name').value,'My custom collection');assert.equal(element('#query').value,'Model B red coat');
  element('#name').value='';element('#query').value='';
  element('#job-model').handlers.change({target:{value:'8'}});
  assert.equal(element('#name').value,'Model B');assert.equal(element('#query').value,'Model B');
  ui.state.route='jobs';
  element('#job-form').entries = new Map(Object.entries({model_id:'8',name:'Model B',query:'',workers:'3',max_images:'200',max_pages:'100',max_depth:'1',min_width:'200',min_height:'200',near_duplicate_distance:'4',per_host_delay:'2',max_tasks:'3000',max_mb:'20',formats:['JPEG'],safesearch:'moderate',seed_urls:''}));
  element('#job-form').handlers.submit({preventDefault(){},currentTarget:element('#job-form')});await settle();
  const create=calls.find(x=>x.path==='/api/jobs'&&x.opts.method==='POST');
  assert.ok(create);assert.equal(create.body.model_id,8);assert.equal(create.body.query,'');
  const cand={id:42,model_id:7,model_name:'<unsafe>',image_id:5,face_index:1,face:{bbox:[10,20,30,40]},score:.81,status:'pending',image_width:640,image_height:480,title:'<photo>',reference_image_id:2,reference_face_index:0};
  const preview=ui.candidatePreview(cand);
  assert.match(preview,/viewBox="0 0 640 480"/);assert.match(preview,/x="10" y="20" width="30" height="40"/);assert.ok(!preview.includes('<unsafe>'));
  assert.ok(ui.candidatePreview({...cand,image_width:NaN}).includes('candidate-fallback'));
  const card=ui.enrollmentCard(cand);assert.ok(card.includes('&lt;unsafe&gt;'));assert.ok(card.includes('Cosine similarity'));assert.ok(card.includes('Face 2'));assert.ok(card.includes('/thumb/2'));assert.ok(!card.includes('<photo>'));
  // Names come from per-face identity evidence, never the photo's collection.
  assert.equal(ui.faceLabel({model_name:'Model A',identity_status:'enrolled'}),'Model A');
  assert.equal(ui.faceLabel({model_name:'Model A',identity_status:'confirmed'}),'Model A');
  assert.equal(ui.faceLabel({model_name:'Model A',identity_status:'pending'}),'Model A (pending)');
  assert.equal(ui.faceLabel({model_name:'Model A',identity_status:'suggested'}),'Model A (suggested)');
  assert.equal(ui.faceLabel({model_name:'Do not infer',identity_status:'unknown'}),'Unknown face');
  assert.equal(ui.faceLabel({identity_status:'conflict'}),'Conflicting model labels');
  const known={bbox:[10,20,30,40],confidence:.99,model_id:7,model_name:'Model A',identity_status:'enrolled',label:'Model A'};
  imageResponse={id:5,title:'Group photo',width:640,height:480,model_id:7,model_name:'Model A',analysis_status:'done',faces:[known,{bbox:[70,20,30,40],confidence:.98,model_id:null,model_name:null,identity_status:'unknown',label:'Unknown face'}],objects:[],tags:[],auto_tags:[],matches:[]};
  await ui.openImage(5);
  let selector=element('#modal-content').innerHTML.match(/<select id="enroll-face"[\s\S]*?<\/select>/)[0];
  assert.ok(selector.includes('Model A · Face 1'));assert.ok(selector.includes('Unknown face · Face 2'));
  ui.drawBoxes(imageResponse);
  assert.equal(element('#boxes-layer').children[0].children[0].textContent,'Model A · Face 1');
  assert.equal(element('#boxes-layer').children[1].children[0].textContent,'Unknown face · Face 2');
  // A refreshed API object after renaming the model replaces the displayed name.
  imageResponse.faces[0]={...known,model_name:'Renamed A',label:'Renamed A'};
  await ui.openImage(5);ui.drawBoxes(imageResponse);
  selector=element('#modal-content').innerHTML.match(/<select id="enroll-face"[\s\S]*?<\/select>/)[0];
  assert.ok(selector.includes('Renamed A · Face 1'));assert.ok(!selector.includes('Model A · Face 1'));
  assert.equal(element('#boxes-layer').children[0].children[0].textContent,'Renamed A · Face 1');
  const unsafeName='<img src=x onerror="attack">';
  imageResponse.faces[0]={...known,model_name:unsafeName,label:unsafeName};
  await ui.openImage(5);ui.drawBoxes(imageResponse);
  selector=element('#modal-content').innerHTML.match(/<select id="enroll-face"[\s\S]*?<\/select>/)[0];
  assert.ok(selector.includes('&lt;img src=x onerror=&quot;attack&quot;&gt;'));assert.ok(!selector.includes(unsafeName));
  assert.equal(element('#boxes-layer').children[0].children[0].textContent,unsafeName+' · Face 1');
  const pendingCard=ui.enrollmentCard({...cand,label:'Renamed A (pending)',model_name:'Renamed A'});
  assert.ok(pendingCard.includes('Renamed A (pending) · Face 2'));
  assert.match(ui.candidatePreview({...cand,label:'Renamed A (pending)',model_name:'Renamed A'}),/Renamed A \(pending\) · Face 2/);
  assert.ok(ui.enrollmentCard({...cand,model_name:'Renamed A'}).includes('Renamed A (pending) · Face 2'));
  referenceResponse=[{id:3,image_id:5,face_index:0,model_id:7,model_name:unsafeName,label:unsafeName}];
  await ui.openReferences(7);
  assert.ok(element('#modal-content').innerHTML.includes('&lt;img src=x onerror=&quot;attack&quot;&gt;'));
  assert.ok(!element('#modal-content').innerHTML.includes(unsafeName));
  ui.state.route='enrollment';ui.state.routeToken=1;ui.state.enrollmentFilters={model_id:'7',status:'pending'};ui.state.enrollmentItems=[cand,{...cand,id:43}];ui.state.enrollmentSelected.add(42);ui.state.enrollmentSelected.add(43);
  let release;pendingPost=new Promise(resolve=>release=resolve);
  const action=ui.reviewEnrollment('confirm');await settle();
  assert.equal(ui.state.enrollmentBusy,true);assert.equal(element('#confirm-enrollment').disabled,true);
  await ui.reviewEnrollment('confirm');
  assert.equal(calls.filter(x=>x.path==='/api/enrollment/review').length,1);
  release();await action;
  const review=calls.find(x=>x.path==='/api/enrollment/review');assert.deepEqual(review.body,{ids:[42,43],action:'confirm',model_id:7});
  assert.equal(ui.state.enrollmentBusy,false);assert.equal(ui.state.enrollmentSelected.size,0);
  assert.match(element('#enrollment-feedback').innerHTML,/1 enrolled, 0 rejected, 1 skipped/);assert.ok(element('#enrollment-feedback').innerHTML.includes('&lt;check&gt;'));
  ui.state.enrollmentPage=1;ui.state.enrollmentPages=3;ui.syncEnrollmentSelection();assert.equal(element('#next-enrollment-page').disabled,false);assert.equal(element('#previous-enrollment-page').disabled,true);
  console.log('PASS: model defaults, changed defaults, custom edits, blank model query fallback, scoped creation payload, candidate geometry/escaping/reference preview, bulk selection payload, busy double-click guard, skipped feedback, pagination recovery, per-face model names, group-face selection, rename refresh, pending/suggested/unknown/conflict labels, reference labels, and safe name rendering.');
})().catch(error=>{console.error(error);process.exitCode=1;});
