# Aaron Moruf — my MS5 list

Just my items. The full picture, including Yicheng's and Aaron Mc's, is in
[`ms5-plan.md`](ms5-plan.md). Updated 5 Dec 2026.

**Showcase Mon 14 Dec. Everything due Tue 15 Dec, 10:00 pm ET. No late submissions.**

---

## Blocking other people — do these first

- [ ] **Nothing right now.** The cluster is up, so Aaron Mc is unblocked on the scaling
      demo (#43). Keep it that way: if the cluster goes down, he stops.

## This week — the critical path

- [ ] **Merge PR #48** (`aaron/k8s-deployment` → `main`) once CI is green
- [ ] **CD: deploy to the cluster on merge to main.** The MS5 requirement is literally
      *"deploy updates to the Kubernetes cluster upon merging changes into the main branch."*
      `main` is now populated (63 commits), so this is unblocked
- [ ] **Workload Identity Federation** so GitHub Actions can authenticate to GCP without a
      long-lived key. You are `roles/owner`, so you can make these grants yourself — the
      `NEEDS_OWNER` path in `scripts/deploy-api.sh` does not apply to you
- [ ] **W&B pull in `src/api-service/build.sh`.** It copies the model from `data/models/$VARIANT`
      on local disk today, so which model lands in the image depends on the build machine.
      This is the one thing blocking api-service from auto-deploying, since CI builds that
      image with a placeholder model on purpose
- [ ] **Automated retraining.** The pipeline is submitted by hand (`python pipeline.py --submit`).
      MS5 wants it triggered by new data or by code changes
- [ ] **Document the model threshold.** The gate already exists — `evaluate()` in
      `src/ml-workflow/pipeline.py:155`, `test_auc >= 0.65`. It needs to be written up as a
      deliverable, not left as a code comment

## The grade — 95% of it, none of it started

- [ ] **Video, 6 min, MP4, ≥720p — 50%.** Problem and solution, technical architecture, live
      demo, challenges and solutions. You frame it; everyone covers their own part
- [ ] **Blog post, 600–800 words — 30%.** General audience, with visuals
- [ ] **README — part of the 10%.** Kubernetes deployment section is yours. Usage examples and
      known issues are Aaron Mc's (#44)
- [ ] **Self and peer review forms — 5%.** Not open yet; watch for them
- [ ] **Showcase, 14 Dec — booth, QR code, flair.** All three of you

## Decisions only you can make

- [ ] **Demo mode.** The deployed interview service runs `INTERVIEW_MODE: demo` with no API key
      at all, so its questions are templates and one contains the word "illustrative". A
      visitor at the booth will see it. Flip it to real Gemini, or say it upfront
- [ ] **`investigation_max_calls` → about 8** before any live Gemini demo. It defaults near the
      top of its range, and $37 of the $51 that ran the credit out was Gemini tokens
- [ ] **Authentication.** MS5 does not ask for it, but the app is public now, so anyone with
      `34.23.98.253/review` sees the whole queue. The cheap version is a reviewer password
      checked by the API — roughly an hour. Recommend doing it after CD
- [ ] **Cloud Run: retire or keep?** Three services still running. They cost almost nothing
      (scale to zero) and are a fallback if the cluster misbehaves at the showcase
- [ ] **The `xfail` test.** A blank profit margin is documented as dropped from training and is
      no longer being dropped. Fixing it changes which rows train the model
- [ ] **Who presents what** at the booth

## Small, and still yours

- [ ] **Fix the stale dates in `OUTSTANDING.md`** — it says MS5 is due 12/11 and the showcase is
      Dec 10. The real dates are 12/15 and 12/14
- [ ] **README says `data-processor` has 14 tests, the deck says 15.** It is 14 passing plus one
      expected-to-fail. Make them agree
- [ ] **Post on Ed about the billing outage.** Nobody else has reported it, and it is MS5-relevant
- [ ] **Ask on Ed about the template repository.** The MS5 page says *Template Repository:
      [ADD LINK]* and it has never been posted. It may dictate a structure we do not have
- [ ] **Tell the team the shared `docker-compose.yml` changed** in #31
- [ ] **Rotate the W&B API key.** It was pasted into a transcript
- [ ] **PR #23** — Yicheng's, stale since 13 Nov, targets `milestone3`. Merge it or close it

## After the grade is in — 16 Dec

- [ ] **Turn off everything that costs money.** About $4/day, roughly $120/month if left
      running. Commands are in [`ms5-plan.md`](ms5-plan.md) under "After submission".
      Cluster first; it is almost all of the cost. **Not before 15 December** — the submission
      is graded from a live URL
