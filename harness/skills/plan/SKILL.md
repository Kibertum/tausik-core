---
name: plan
description: "Define a short task contract and useful implementation plan."
context: inline
effort: medium
---

# /plan — Define the task

1. Use the owner's specification. Ask only for information that changes the plan.
2. Search project memory for relevant decisions and failed approaches.
3. Create a task with its goal, acceptance criteria and constraints using `tausik_task_quick`.
4. Add a short plan only when useful. Epic, story, budget and impact forms are optional in standard.
5. Present the concrete plan. A request for a plan alone does not authorize implementation.

For `workflow_profile=strict`, read `strict.md` for the additional contract.

## Gotchas

- Both goal and acceptance criteria must be present before `tausik_task_start`.
- Keep criteria observable. Do not invent an error scenario for a change that has none.

Continue with `/task` after defining the goal and acceptance criteria.
