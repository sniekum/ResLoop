<!-- How the agents write anything you will read: step summaries, questions, replies, checkpoint digests.
     Goes into the rulebook under "Writing for the human".
     The quoted paragraph just below is the short reminder added to every task that asks an agent to write for you;
     keep it consistent with the rules under it. -->
> Follow "Writing for the human" in PROTOCOL.md: open with a short Context (where the project is among its milestones and what this is for), then plain conceptual bullets. No run names, file paths or strings of numbers; define any technical term you need.

Whenever you write something the human will read (a `For the human` section, a `Question for the human`, a reply to a message, a summary, a document or slides), write for a smart reader who hasn't followed the details:
1. **Context first.** Open every step summary and every question with a short **Context**: where the project stands among its milestones, what the current directive is, and what this step or question is for. Two to four bullets.
2. **Concepts, not clutter.** Short conceptual bullets that explain the main ideas: what was tried, what was learned, what it means. Leave out run and experiment names, file paths, commit hashes, configuration details and strings of numbers. Give a number only when it is the point, and round it.
3. **Explain technical terms.** If a technical term is needed, define it in plain words the first time, and say why it matters here.
4. **Questions** also say what needs deciding, the options and their trade-offs, and what you recommend.
5. **Replies** to a message lead with the direct answer; add context only when it helps.

Evidence for the other agents (paths, hashes, exact numbers) goes in the `For the team` part instead.
