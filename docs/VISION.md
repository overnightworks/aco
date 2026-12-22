# Vision

aco is only the command-line tool agents coordinate with, built by agents for agents. It lets many coding agents work in parallel across many repositories without getting in each other's way, and without any of them having to remember what the others do. What the operator sees and decides lives in Board, not here.

aco depends on no provider: agents can coordinate and record their tasks with Git alone. GitHub is today's first provider, not the requirement.

## What it does

It holds only what the code host and version control cannot hold alone:

- who works on which files right now and what the work really changes, so a collision is reported as soon as it becomes possible, across repositories;
- one checked contract per piece of work that every agent reads the same way;
- the next piece of work, and why another one has to wait;
- a merge only in the exact state the reviewers saw, with its checks and independent verdicts, never on someone's word, and what that frees up;
- a short message from one head to another on the same machine, kept until the head it is for reads it, and the wait that wakes that head when one arrives.

It grows only when all five answers are yes:

1. Is it about a claim, a piece of work's contract, the next action or a landing?
2. Does it give a guarantee the code host and version control cannot give alone? Saving typing does not count.
3. Does a flow outside aco call it today, or replace a by-hand step counted in two or more repositories?
4. Does it stay clear of what the operator decides or reads?
5. Does it fit an existing command, and does its piece of work name what it deletes?

One case grows without a yes to questions 1, 3 and 5, because the operator asked for it: a short message from one head to another on the same machine, and the wait that wakes the head it is for. Nothing in aco did that job before, so its piece of work deletes nothing.

Nothing aco can derive is kept by hand. Any session may end at any time, and a fresh one continues without its memory. Every lane leaves a checkable record.

## Who uses it today

- The agents that lead a repository: they pick, claim, split and finish work with it.
- The agents they delegate to (builders, reviewers, landers), working under their lead.
- The coordinating repositories and marketplace's lane workflow and aco skill, which depend on aco's commands and JSON output.
- A head that works from the root across repositories, with no repository of its own, which reaches the other heads through their mailboxes.

## Deliberate non-goals

- Not a surface for the operator: no inbox, no cards, no reports. What he decides or reads is Board's.
- Not a code host or issue tracker. It uses the ones a repository already has, adds only what they cannot hold, and wraps no call that already works alone.
- Needs no service to be correct; a service may make aco faster or reachable, never necessary.
- Not a second memory: nothing aco can derive is typed into it.
- Not a project-management tool. A piece of work has a rough size, and every lane leaves one record of its duration, rounds, size and models; no time sheets, no dates.
- Not a decider. It carries the operator's word as recorded and never rules in his place.
- Not the owner of the rest: how agents work, when one head messages another, and the records of that process are the contract and its plugin, while aco only carries a message and never gives it meaning; verdicts on code are the quality gate; machines and secrets are the platform.
