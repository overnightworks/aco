# Vision

aco is the agents' own command-line tool, built by agents for agents. It lets many coding agents work in parallel across many repositories without getting in each other's way, and without any of them having to remember what the others do. It is only that coordination tool: what the operator sees, decides or reads lives in Board.

## What it does

- Nothing lands on someone's word: only the state its reviewers saw, with its checks and the independent verdicts it needs.
- Nothing aco can derive is kept by hand. Any session may end at any time, and a fresh one continues without its memory.
- Every lane leaves a checkable record.
- aco sees what work really changes and reports a collision once it becomes possible, across repositories.

## Who uses it today

- The agents that lead a repository: they pick, claim, split and finish work with it.
- The agents they delegate to (builders, reviewers, landers), working under their lead.
- The coordinating repositories and marketplace's lane workflow and aco skill, which depend on aco's commands and JSON output.

The operator does not work in aco; his questions, his answers and the steps only he can take reach him through Board.

## What it holds

Only what the code host and version control cannot hold alone:

- who works on which files right now, so no two agents change the same thing unawares;
- one checked contract per piece of work that every agent reads the same way;
- the next piece of work, and why another one has to wait;
- a merge only in the exact state the reviewers saw, and what that frees up.

## Where the rest lives

- What the operator decides or reads, the progress of the work included: Board.
- How agents work, and the records of that process: the contract and its plugin.
- Verdicts on code: the quality gate.
- Machines and secrets: the platform.

aco wraps no code-host or version-control call that already works alone.

## The test for anything new

A new command, option or tool is built only when all five answers are yes:

1. Is it about a claim, a piece of work's contract, the next action or a landing?
2. Does it give a guarantee the code host and version control cannot give alone, such as an atomic write, a checked contract or a pinned merge? Saving typing does not count.
3. Does a flow outside aco call it today, or does it replace a by-hand step counted in two or more repositories? A plan that will call it does not count.
4. Does it stay clear of what the operator decides or reads?
5. Does it fit an existing command, and does its piece of work name what it deletes?

## What it deliberately is not

- Not a surface for the operator: no inbox, no cards, no reports; those are Board's.
- Not a code host or issue tracker. It uses the ones a repository already has and adds only what they cannot hold.
- Needs no service to be correct; a service may make aco faster or reachable, never necessary.
- Not a second memory: nothing aco can derive is typed into it.
- Not a project-management tool. A piece of work has a rough size, and every lane leaves one record of its duration, rounds, size and models for agents to compare how work was done; no time sheets, no dates.
- Not a decider. It carries the operator's word as recorded and never rules in his place.
