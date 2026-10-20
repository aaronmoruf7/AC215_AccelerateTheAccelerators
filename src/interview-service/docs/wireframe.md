# Interview lab wireframe

The implementation is a dependency-free HTML/CSS/JavaScript client served by FastAPI. All decisions and persistent session state belong to the API; the browser presents them and submits explicit actions. See `src/interviewer/static/`.

## 1. Preparation

```text
┌─────────────────────────────────────────────────────────────────────┐
│ aperture / INTERVIEW LAB       [Interview] [Reviewer]     Demo / Live│
├─────────────────────────────────────────────────────────────────────┤
│ DEMO MODE · Scripted local simulator. No live LLM calls.             │
│                                                                     │
│ Every venture starts                                                │
│ with a good question.                                               │
│                                                                     │
│ ┌─────────────────────────────────┐  A conversation,                │
│ │ 01  Brief your interviewer       │  with a clear purpose.          │
│ │ Interview profile          [▼] │  01  Bring your idea             │
│ │ Source / interpretation label   │  02  Follow the questions        │
│ │ What are you building?          │  03  Review the evidence         │
│ │ ┌─────────────────────────────┐ │                                 │
│ │ │ Application / proposition   │ │  Synthetic example briefs       │
│ │ └─────────────────────────────┘ │  [Industrial software           ]│
│ │ ▸ Optional team / sector / stage│  [Hardware                      ]│
│ │ Clock [Timed ▼] [Prepare     ↗] │  [Life sciences                 ]│
│ └─────────────────────────────────┘                                 │
└─────────────────────────────────────────────────────────────────────┘
```

The source label distinguishes public-guidance-derived mapping from a wholly team-authored profile. Initialization is outside the interview clock. The three example briefs are explicitly synthetic. Optional sector and stage are free text, preserving multi-sector and uncertain classifications.

When preparation reaches **Ready**, **View pre-interview evaluation** opens the
materials-only assessment before **Start**. It stays frozen through the interview.
Starting the interview is still an explicit action; reading this baseline before
Start consumes no interview time.

## 2. Interview

```text
┌─────────────────────────────────────────────────────────────────────┐
│ Let's look closer.                                   [New interview]│
│ ┌───────────────────┐ ┌───────────────────────────────────────────┐ │
│ │ Selected profile  │ │ ● A focused conversation           ACTIVE│ │
│ │ Source basis      │ ├───────────────────────────────────────────┤ │
│ │ SCRIPTED DEMO     │ │ a  INTERVIEWER                            │ │
│ ├───────────────────┤ │    One case-specific question              │ │
│ │ Interview clock   │ │                                           │ │
│ │       09:42       │ │                   YOU                     │ │
│ │ Questions   1 / N │ │                   Attributed answer       │ │
│ │ ▰▰▱▱▱▱▱▱          │ │                                           │ │
│ └───────────────────┘ ├───────────────────────────────────────────┤ │
│ A clear “we don't    │ │ Your answer…                              │ │
│ know yet” is useful. │ │ [I can't answer this]      [Send answer ↑]│ │
│                      │ ├───────────────────────────────────────────┤ │
│ Session / revision   │ │ Saved state                   [Finish]    │ │
│                      │ └───────────────────────────────────────────┘ │
└─────────────────────────────────────────────────────────────────────┘
```

The founder view contains no criterion scoring or hidden assessment rubric. Before Start it shows readiness and a start action. Loading states disable duplicate actions; a failed server step exposes Retry. Drafts and a client message ID are retained locally across request failures. A saved session ID in the URL/local storage allows refresh recovery without resetting the server clock. The time display is informative; server timing policy remains authoritative and the client does not drop a pending answer on expiration.

## 3. Reviewer

```text
┌─────────────────────────────────────────────────────────────────────┐
│ From answers to evidence.             [Report ↓] [Export trace ↓]  │
│ Reported information; context is not company proof. Human review.  │
│ Claims: N       Inquiry targets: N      Lookups: N      Revision: N │
│ ┌─────────────────────────────────────────────────────────────────┐│
│ │ A Inquiry plan · expandable targets / resolution contracts     ││
│ │   coverage, disposition, requirements, checks, gaps, reopeners  ││
│ ├───────────────────────────────┬─────────────────────────────────┤│
│ │ B Evidence / correction links │ C Criterion map / attribution   ││
│ ├───────────────────────────────┼─────────────────────────────────┤│
│ │ D Latest answer assessment    │ E Candidates & selection reason ││
│ ├───────────────────────────────┴─────────────────────────────────┤│
│ │ F Retrieved passages · actual text, source URLs, query/scope    ││
│ ├───────────────────────────────┬─────────────────────────────────┤│
│ │ G Venture / opportunity       │ H Typed graph records           ││
│ ├───────────────────────────────┴─────────────────────────────────┤│
│ │ I Venture assessment · Before / After / What changed          ││
│ │   qualitative findings, exact evidence, uncertainty and gaps   ││
│ ├─────────────────────────────────────────────────────────────────┤│
│ │ J Completed evidence-linked review                             ││
│ ├─────────────────────────────────────────────────────────────────┤│
│ │ ↳ Pinned profile / model runtime / configuration snapshots      ││
│ └─────────────────────────────────────────────────────────────────┘│
└─────────────────────────────────────────────────────────────────────┘
```

Typed graph records are inspectable JSON rather than an elaborate visualization. The review exposes actual retrieved passage text and safe HTTP(S) links. Missing retrieval remains an explicit gap. Trace and completed report download as JSON.

The **Before interview** and **After interview** views use the same qualitative
assessment format, with a **What changed** comparison and **Download evaluations**
action. The pre view is available after preparation; the post view and comparison
become available at completion. A comparison shows changed findings, resolved or remaining targets,
and evidence additions or corrections without scoring the venture or issuing a
final admission recommendation. A concrete negative answer may resolve an inquiry
target while challenging its business hypothesis. Saved answers without a
completed assessment remain explicitly unassessed.

The practical flow is **Prepare → view pre-interview assessment → Start → Finish
→ view post-interview assessment and comparison → download report/trace**.
Assessment reads make no model request and do not mutate session state. Historical
baseline reconstruction cannot use current answers; missing history produces a
visible availability limitation. See [venture assessments](venture-evaluations.md)
for the evidence boundaries and portability details.

## Layout and accessibility

Warm off-white surfaces, dark ink, muted green structure, and restrained orange accents make the local demo legible. System fonts and inline text symbols avoid network assets or a build step. At mobile widths, the preparation form and reviewer sections become a single column; profile and clock share a compact row above the conversation. Form labels, keyboard focus, status announcements, a skip link, reduced-motion support, and semantic buttons/details are provided. Untrusted applicant, source, and model text is rendered with DOM text nodes, never injected HTML.

## Frontend/backend interaction

1. `GET /api/health` and `GET /api/profiles` establish runtime labels and available configuration.
2. `POST /api/sessions` accepts the selected profile, application, optional context, and clock mode.
3. `POST /api/sessions/{id}/start` starts the interview using the current state revision.
4. `POST /api/sessions/{id}/answers` sends answer/skip, expected revision, and stable client message ID.
5. `POST /api/sessions/{id}/finish` or `/retry` acts on the saved session.
6. `GET /api/sessions/{id}` restores or polls state; `GET /api/sessions/{id}/trace` exports evidence.
7. `GET /api/sessions/{id}/evaluations` reads available pre/post venture assessments and their comparison; the completed report carries the same bundle.

Screenshots should be captured from a running app and labeled with the actual runtime mode. This wireframe documents the implemented structure; it is not evidence of live model or database execution.
## Historical graph overlay

Both the interview and reviewer surfaces include an on-demand graph control.
The modal places saved-revision and target-focus selectors above an SVG canvas,
with an inspector beside it on desktop and below it on mobile. The canvas has
its own scroll/zoom controls. Claims, conditions, hypotheses and investigation
targets occupy the venture area; program/source context has a separate band.
Node and edge selection highlights recorded relationships. The lower RAG panel
shows actual queries and retrieved passages; the graph downloads as JSON.
Opening or closing the overlay preserves the answer draft and current session.
See [graph behavior](graph.md) and [the presentation runbook](local-demo.md).
