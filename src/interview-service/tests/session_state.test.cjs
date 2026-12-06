const test = require('node:test');
const assert = require('node:assert/strict');
const rules = require('../src/interviewer/static/session-state.js');
const session = (extra = {}) => ({session_id:'s1',revision:7,status:'active',pending_question:{question_id:'q1'}, ...extra});
const request = (extra = {}) => rules.answerRequest({session:session(),draft:'  exact\nanswer\t ',draftQuestion:'q1',newId:()=> 'new-message-id', ...extra});
test('raw founder text and displayed revision are bound without trimming', () => {
  const result = request();
  assert.equal(result.payload.answer, '  exact\nanswer\t ');
  assert.equal(result.payload.expected_revision, 7);
  assert.equal(result.submission.question, 'q1');
});
test('lost response retry preserves ID, exact text and original revision', () => {
  const pending = request().submission;
  const next = request({pending,session:session({revision:9}),newId:()=>{throw Error('must reuse ID');}});
  assert.equal(next.payload.client_message_id, pending.client_message_id);
  assert.equal(next.payload.expected_revision, 7);
});
test('stale question draft is never relabeled as an answer to the next question', () => {
  assert.equal(request({session:session({pending_question:{question_id:'q2'}})}).error, 'different_question');
});
test('durable receipt prevents another submission even during a question transition', () => {
  const pending = request().submission;
  for (const receipt of [
    {processed_messages:{[pending.client_message_id]:{turn_id:'a1'}}},
    {transcript:[{role:'founder',client_message_id:pending.client_message_id}]},
  ]) assert.equal(request({pending,session:session(receipt)}).error, 'already_saved');
});
test('processing, preparing, errors and finished states never accept answer commands', () => {
  for (const status of ['processing','preparing','ready','error','finished']) assert.equal(request({session:session({status})}).error,'not_active');
});
test('explicit skip carries no invented founder answer; whitespace-only input is rejected', () => {
  assert.equal(request({draft:' \n\t '}).error,'blank');
  assert.deepEqual(request({skip:true}).payload, {client_message_id:'new-message-id',expected_revision:7,answer:'',skip:true});
});
test('editing a draft generates a new ID without modifying the earlier pending record', () => {
  const pending=request().submission; const original=JSON.stringify(pending);
  const next=request({draft:'changed',pending,newId:()=> 'changed-message'});
  assert.equal(next.payload.client_message_id,'changed-message'); assert.equal(JSON.stringify(pending),original);
});
test('legacy pending record may reuse its ID only for the same question and text', () => {
  const pending={client_message_id:'legacy-id',answer:'  exact\nanswer\t ',skip:false,question:'q1'};
  assert.equal(request({pending}).payload.client_message_id,'legacy-id');
  assert.equal(request({pending:{...pending,question:'q2'}}).payload.client_message_id,'new-message-id');
});
test('view links preserve session/other parameters and allow only known views', () => {
  assert.equal(rules.requestedView('?session=s1&view=reviewer'),'reviewer');
  assert.equal(rules.requestedView('?view=<script>'),'interview');
  const url=new URL(rules.withView('http://localhost/?session=s1&evolution=1','reviewer'));
  assert.equal(url.searchParams.get('session'),'s1'); assert.equal(url.searchParams.get('evolution'),'1'); assert.equal(url.searchParams.get('view'),'reviewer');
});
test('confirmed revision conflict may rebase a retry only for the same unanswered question', () => {
  const pending=request().submission;
  assert.equal(rules.rebaseAfterConflict(session({revision:10}),pending).expected_revision,10);
  assert.equal(rules.rebaseAfterConflict(session({revision:10,pending_question:{question_id:'q2'}}),pending),pending);
  assert.equal(rules.rebaseAfterConflict(session({revision:10,status:'processing'}),pending),pending);
  assert.equal(rules.rebaseAfterConflict(session({revision:10,processed_messages:{[pending.client_message_id]:{}}}),pending),pending);
  assert.equal(pending.expected_revision,7);
});
