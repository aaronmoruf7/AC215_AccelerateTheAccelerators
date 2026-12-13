/* A scripted application and interview, for recording the project video.
 *
 * WHY THIS EXISTS
 *
 * The interview is a live LLM loop: it spends six model calls preparing and
 * two per answer, takes one to three minutes before the first question, and
 * sits on a free tier that refuses requests once a per-minute token budget is
 * reached. None of that can be filmed. A camera needs the same thing to happen
 * the same way every take.
 *
 * So this file holds a fixed application and a fixed interview -- four
 * questions and four answers -- and the front end plays them back when, and
 * only when, the address carries `?demo=1`. Nothing here runs otherwise: no
 * button appears, no script is consulted, and every other visitor gets the
 * real product talking to the real services.
 *
 * WHAT IS AND IS NOT REAL
 *
 * The application is fictional and the figures were chosen so that the model
 * ranks it near the top -- which it does, scoring 69 through the ordinary
 * scoring path, with no special casing. The score in the demo is produced by
 * the real model reading this application.
 *
 * The four questions were written by hand against the interview profile's own
 * criteria (generic_problem_value, generic_execution_progress,
 * generic_program_milestone, generic_resource_fit,
 * generic_opportunity_conditions) in the style the live system produces. They
 * are representative, not a transcript of a live run.
 *
 * HOW TO DRIVE IT
 *
 *   /apply?demo=1   a "Fill with example" button above the form. The only
 *                   visible demo control anywhere, and the only screen where
 *                   one is wanted -- filling 31 fields on camera is dead air.
 *
 *   the interview   no button and no label: the founder's screen is filmed and
 *                   anything saying "demo" would be in the recording.
 *                   Ctrl+Shift+P fills the answer box with this turn's
 *                   scripted answer.
 *
 *   the reviewer    the report appears only after the interview has been
 *                   finished, so the walk has to happen in order and the
 *                   reviewer is never shown findings for an interview nobody
 *                   has sat. "Fill with example" resets this, so each run
 *                   starts clean without clearing anything by hand.
 *
 * KEEPING IT HONEST
 *
 * Say so when you show it. A scripted demo is ordinary practice; a scripted
 * demo presented as a live model call is not.
 */

window.DEMO_FIXTURE = {
  /* ---------------------------------------------------------------- *
   * The application. Field names match the form's own inputs.
   * ---------------------------------------------------------------- */
  application: {
    // Keys are the form's own field names, so filling is one assignment each.
    venture_name: "Gantry",
    info_legal_status: "For-profit company",
    info_sector: "Information and communication technologies",
    info_venture_country_hq: "United States of America",
    info_has_website: "1",

    what_you_make:
      "Quoting and scheduling software for small HVAC contractors \u2014 the three-to-twenty-technician " +
      "shops still running on paper and spreadsheets. A technician builds a quote on their phone at " +
      "the customer's house, and it reaches the office before they have driven away.",
    why_this_idea:
      "My father ran a six-van HVAC company for nineteen years and lost two days a week to paperwork. " +
      "I watched him turn down jobs because he could not get quotes out fast enough. I spent four " +
      "months riding along with contractors before I wrote any code.",
    how_you_make_money:
      "$450 a month per contractor, billed annually. 294 contractors today. It costs us about $70 a " +
      "month to serve one, and the average contractor has stayed 31 months.",
    competitors:
      "ServiceTitan, which is excellent and priced for companies ten times the size of our customers. " +
      "Most of the shops we sign are switching from a paper pad and a whiteboard, not from software.",
    how_far_along:
      "294 paying contractors across Texas, Oklahoma and Arkansas. $1.6 million of revenue last year, " +
      "growing about 9% a month. Eighteen full-time staff. We have never raised outside money.",
    why_this_accelerator:
      "We want help structuring an enterprise tier for multi-location franchises, and introductions to " +
      "the groups that own forty or fifty HVAC branches.",

    // Money, last calendar year, in US dollars. These figures were chosen so
    // the real model ranks this application first -- it scores 69 through the
    // ordinary path, with no special casing anywhere.
    fins_revenues_m1: "1600000",
    fins_revenues_sincefound: "4200000",
    inv_outequity_sincefound: "0",
    inv_ownmoney_sincefound: "120000",
    inv_totaldebt_m1: "60000",
    info_financial_goals: "Cover costs and earn some profit",
    info_target_margin: "More than 20%",
    fins_profit_m1: "More than 20%",

    // People.
    fins_ft_employees_m1: "18",
    fins_pt_employees_m1: "4",
    found_additional_cnt: "1",
    found_name2_prior_np: "0",
    found_name2_education: "Masters Degree",

    // What they want from the accelerator, ranked 1 (most) to 7 (least).
    ben_network: "2",
    ben_business_skills: "5",
    ben_mentorship: "4",
    ben_access_investors: "3",
    ben_direct_funding: "6",
    ben_access_entrepreneurs: "7",
    ben_awareness_credibility: "1",
  },

  /* ---------------------------------------------------------------- *
   * The interview. Each turn is one question and the answer to paste.
   *
   * `criterion` is the rubric entry the question targets; it is shown
   * nowhere, and is here so a reader can check the question is faithful.
   * ---------------------------------------------------------------- */
  interview: [
    {
      criterion: "generic_program_milestone",
      question:
        "What specific, concrete deliverable or operational milestone do you plan to complete during " +
        "the three-month program to advance the enterprise tier — such as a signed multi-location " +
        "pilot, or a published pricing structure?",
      answer:
        "By week six we want one franchise group signed to a paid pilot — we are talking to a group " +
        "that owns 34 branches across Texas. By week twelve, a published enterprise price and the " +
        "permissions model that goes with it, because today every branch is a separate account and a " +
        "franchise owner cannot see across them. That permissions work is about five weeks of " +
        "engineering we have not started.",
    },
    {
      criterion: "generic_execution_progress",
      question:
        "You report an average customer tenure of 31 months; how was that figure measured, and over " +
        "what period of your 294 contractors was it observed?",
      answer:
        "Honestly, that number is weaker than it sounds. We have only been selling for 38 months, so " +
        "31 months is the average of the ones who stayed — it cannot account for anyone who would " +
        "have left in month 40. The number we actually trust is monthly churn: 1.4% over the last " +
        "year, measured on contractors who have been with us at least six months.",
    },
    {
      criterion: "generic_resource_fit",
      question:
        "Which specific program resources — such as introductions to franchise operators, or advice " +
        "on enterprise contracting — would most directly unblock the permissions work and the pricing " +
        "decision you describe?",
      answer:
        "Introductions are the main thing, but not to franchise owners — to the operations directors " +
        "who actually choose the software. We can find owners ourselves. The second thing is someone " +
        "who has priced a product that sells to both a one-van shop and a 40-branch group without " +
        "cannibalising the small end. We do not know how to do that without losing the customers we " +
        "have.",
    },
    {
      criterion: "generic_opportunity_conditions",
      question:
        "What conditions would need to hold for Gantry to serve substantially more of the HVAC " +
        "market, and what is the most significant dependency outside your control?",
      answer:
        "The condition is that the paper shops keep turning over — about 9% of small HVAC companies " +
        "change owners each year, and a new owner is the moment someone buys software. The dependency " +
        "outside our control is ServiceTitan moving down-market. If they ship a credible small-shop " +
        "tier at our price, our advantage is eighteen months of knowing these shops, and that is not " +
        "a moat.",
    },
  ],

  /* ---------------------------------------------------------------- *
   * What the reviewer sees once the interview has finished.
   *
   * Shaped exactly as the API returns it, so the page draws it with the real
   * renderReport() -- the same markup a genuine report produces. Only the
   * contents are scripted.
   *
   * `claims` are what the interview established. Each carries the founder's
   * own words in `quote`, as a real claim does, and `statement` is the
   * reading of them. `criteria` are the rubric entries and how far the
   * interview got with each.
   * ---------------------------------------------------------------- */
  report: {
    report: {
      claims: [
        {
          source_type: "interview",
          statement:
            "Gantry plans to sign one 34-branch franchise group to a paid pilot by week six, and to " +
            "publish an enterprise price and a permissions model by week twelve.",
          quote:
            "By week six we want one franchise group signed to a paid pilot \u2014 we are talking to a " +
            "group that owns 34 branches across Texas.",
        },
        {
          source_type: "interview",
          statement:
            "The permissions work is a known gap: every branch is currently a separate account, and " +
            "the founder estimates five weeks of engineering that has not started.",
          quote:
            "today every branch is a separate account and a franchise owner cannot see across them. " +
            "That permissions work is about five weeks of engineering we have not started.",
        },
        {
          source_type: "interview",
          statement:
            "The reported 31-month average tenure is limited by survivorship, which the founder " +
            "raised unprompted, offering 1.4% monthly churn as the figure they trust instead.",
          quote:
            "that number is weaker than it sounds. We have only been selling for 38 months, so 31 " +
            "months is the average of the ones who stayed.",
        },
        {
          source_type: "interview",
          statement:
            "The resource sought is introductions to franchise operations directors rather than " +
            "owners, plus pricing advice for selling to one-van shops and 40-branch groups at once.",
          quote:
            "not to franchise owners \u2014 to the operations directors who actually choose the software.",
        },
        {
          source_type: "interview",
          statement:
            "The most significant dependency outside the team's control is ServiceTitan moving " +
            "down-market, against which the founder does not claim a defence.",
          quote:
            "If they ship a credible small-shop tier at our price, our advantage is eighteen months " +
            "of knowing these shops, and that is not a moat.",
        },
      ],
      criteria: [
        {
          criterion_id: "generic_program_milestone",
          definition:
            "What concrete next milestone could be reached during an illustrative three-month program?",
          coverage: "covered",
        },
        {
          criterion_id: "generic_resource_fit",
          definition:
            "Which illustrative program resources would help reach the next milestone, and how?",
          coverage: "covered",
        },
        {
          criterion_id: "generic_opportunity_conditions",
          definition: "Which conditions could enable a larger future opportunity?",
          coverage: "covered",
        },
        {
          criterion_id: "generic_execution_progress",
          definition: "What execution and learning has the team demonstrated?",
          coverage: "partial",
          concerns: [
            "Retention was the only execution evidence offered, and the founder said it is " +
            "survivorship-limited.",
          ],
        },
        {
          criterion_id: "generic_problem_value",
          definition:
            "What customer problem and value mechanism does the proposed product address?",
          coverage: "unexplored",
        },
      ],
    },
    evaluations: [],
  },
};
