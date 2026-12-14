# Accelerate the Accelerators

*Who gets read first, and what should we ask them?*

Thirty-one months sounds like a long time to keep a customer, especially for a company that has only been selling for 38 months. In our scripted demo, a fictional startup called Gantry reports that average. Then the interviewer asks how Gantry calculated it. The founder explains that the average counts only customers who stayed.

A reviewer could easily have underlined “31 months” and moved on. Now there’s a much better question to ask. What happened to the customers who left?

Startup accelerators offer founders mentoring, introductions and a few months to test an idea. Choosing whom to invite means making two decisions under time pressure. Which applications deserve a closer look first? And once you have a founder’s attention, what’s worth asking?

We built a ranked reading queue and a written interviewer to help with those decisions. The reviewer can still read every application and chooses whom to interview. Getting the reading order right took us back to a more basic question.

## What counts as progress?

The Global Accelerator Learning Initiative follows ventures that applied to accelerator programs. Its data tells us how much revenue a business reported, how many people it employed and how those figures changed. We had to decide which changes we wanted our model to recognize.

An early rule counted doubling revenue as one way to show growth. Consider two businesses. One starts at $1,200 and adds another $1,200. The other starts at $320,000 and adds $100,000. Only the first doubles. The second gains far more revenue and misses that particular test.

We were grading our model against the same rule we had given it to learn. Even a perfect score would have told us very little about whether the rule made sense.

We changed our definition. A venture could qualify by raising substantial outside funding, increasing revenue in dollars or adding at least three full-time jobs. For funding and revenue gains, we set thresholds within each region, using the top quarter of positive amounts. An accelerator with a different mission might choose different measures.

## If you have time to read one in five

We trained a model on 6,019 earlier applications. It combines the predictions of many small decision trees using 25 structured fields a founder can supply on a form. We evaluated it on 2,982 later applications.

Across that later group, about 34 in every 100 ventures met our progress criteria. Among the highest-ranked fifth, about 64 in every 100 did. That’s 381 out of 596 ventures. The comparison measures how well we sorted past applications. It can’t tell us how much an accelerator helped a business grow. Plenty of ventures that made progress also fell outside that group, which is why the queue stays open below the reviewer’s capacity line.

## What would change your mind?

The interviewer starts with the founder’s six written answers. In live mode, Gemini proposes questions about what’s still uncertain. It can look up accelerator guidance to help frame a question. Only evidence about the venture can support a finding about that venture.

We save the founder’s words first. A separate review checks proposed changes to the interview record. If a change fails review, the system can try to repair it. This matters when the conversation moves on. A founder can give a complete account of a pilot and still have no evidence that a customer will pay.

In one live test with a fictional manufacturing startup, the founder couldn’t substantiate a rule for deciding when to build a feature. The interviewer moved on to ask what the team could reuse across deployments. One part of the summary went too far and suggested the rule didn’t exist. Those are different claims. Giving reviewers the original words alongside an interpretation lets them challenge that distinction.

## What the reviewer can check

We run the website, application API and interviewer as separate services on Google Kubernetes Engine. When a reviewer opens a summary, the API retrieves the saved interview record. The reviewer can inspect which answers were assessed and which are still waiting, without asking Gemini to reconstruct what happened.

We can measure how often our ranking brought a particular outcome near the top. We still need to learn whether our questions help people make better decisions. Our next test would give reviewers the same application with and without the interview evidence, then ask what they would investigate next and which words changed their minds.
