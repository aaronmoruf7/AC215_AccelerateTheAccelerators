/* Pure browser-state rules. No storage, network, timers or interview decisions. */
(function (root, factory) {
  'use strict';
  const rules = factory();
  if (typeof module === 'object' && module.exports) module.exports = rules;
  else root.ApertureSessionState = rules;
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  'use strict';
  function requestedView(search) {
    return new URLSearchParams(search).get('view') === 'reviewer' ? 'reviewer' : 'interview';
  }
  function withView(href, view) {
    const url = new URL(href);
    url.searchParams.set('view', view === 'reviewer' ? 'reviewer' : 'interview');
    return url.href;
  }
  function hasReceipt(session, pending) {
    return !!pending && (Object.prototype.hasOwnProperty.call(session.processed_messages || {}, pending.client_message_id)
      || (session.transcript || []).some(turn => turn.role === 'founder' && turn.client_message_id === pending.client_message_id));
  }
  function answerRequest({ session, draft, draftQuestion, pending, skip = false, newId }) {
    const question = session?.pending_question?.question_id;
    if (session?.status !== 'active' || !question) return { error: 'not_active' };
    if (!skip && draftQuestion && draftQuestion !== question) return { error: 'different_question' };
    // Trim only to reject blank input. The submitted text and its retry hash
    // retain every whitespace character the founder actually supplied.
    const answer = skip ? '' : draft;
    if (typeof answer !== 'string' || (!skip && !answer.trim())) return { error: 'blank' };
    if (hasReceipt(session, pending)) return { error: 'already_saved' };
    const same = pending && pending.question === question && pending.answer === answer && pending.skip === skip;
    const expected_revision = same && Number.isInteger(pending.expected_revision)
      ? pending.expected_revision : session.revision;
    if (!Number.isInteger(expected_revision)) return { error: 'missing_revision' };
    const submission = {
      client_message_id: same ? pending.client_message_id : newId(),
      answer, skip, question, expected_revision,
    };
    return { submission, payload: { client_message_id: submission.client_message_id, expected_revision, answer, skip } };
  }
  function rebaseAfterConflict(session, pending) {
    // Only a confirmed conflict followed by a saved read can advance a retry's
    // revision, and only while the same question still awaits this answer.
    if (!pending || session.status !== 'active' || session.pending_question?.question_id !== pending.question
        || hasReceipt(session, pending) || !Number.isInteger(session.revision)) return pending;
    return { ...pending, expected_revision: session.revision };
  }
  return Object.freeze({ requestedView, withView, hasReceipt, answerRequest, rebaseAfterConflict });
});
