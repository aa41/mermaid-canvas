# Diagram Design and Review

## Choose the diagram by its primary question

| Primary question | Prefer | Preserve explicitly |
| --- | --- | --- |
| What happens and where can it branch? | Flowchart | decisions, joins, loops, terminal states, failure exits |
| Who calls whom over time? | Sequence diagram | actors, ordering, sync/async messages, returns, retries, alt/opt/loop blocks |
| What runs where? | Architecture flowchart | trust/deployment boundaries, protocols, ownership, data stores, external systems |
| How does an entity change? | State diagram | states, transition events, guards, invalid or terminal transitions |
| What data relates to what? | ER diagram | entities, keys, cardinality, optionality, ownership |
| What types and contracts exist? | Class diagram | inheritance, composition, public contracts, multiplicity |
| What does a user experience? | Journey | persona, phases, actions, pain points, ownership |
| What changes over calendar time? | Timeline or Gantt | ordering, dates, dependencies, milestones |
| How are ideas grouped? | Mindmap | hierarchy, scope, sibling consistency |

Split the output when the user is asking more than one of these questions and combining them would make verification harder.

## Analyze before drawing

1. State the diagram's audience and decision it should support.
2. Identify authoritative facts from code, PRD, interfaces, schemas, or user statements.
3. Separate facts from assumptions and unresolved questions.
4. Define the system boundary and time horizon.
5. Inventory actors, components, data stores, states, or entities.
6. Trace the happy path end to end.
7. Add meaningful alternatives: validation failures, permissions, retries, cancellation, timeout, rollback, partial failure, idempotency, concurrency, and observability when supported by the source.
8. Remove implementation trivia that does not help the diagram's primary question.

## Mermaid authoring rules

- Use stable ASCII IDs and human-readable labels: `payment_api["Payment API"]`.
- Quote labels that contain parentheses, colons, slashes, brackets, or other punctuation.
- Use subgraphs for real boundaries such as client, edge, application, data, third party, or region. Do not use subgraphs as decoration.
- Use edge labels for conditions, events, protocols, or payloads when they matter.
- Keep one edge direction consistent for the main path. Route exception paths visibly without creating avoidable crossings.
- Use `alt`, `opt`, `loop`, `par`, `critical`, and `break` in sequence diagrams when they match the behavior.
- Show asynchronous behavior distinctly and name queues, topics, events, or callbacks.
- Show terminal outcomes. A decision with an unexplained branch is incomplete.
- Avoid unsupported custom directives, remote scripts, and Mermaid `click` actions in portable artifacts.

## Required review record

Write `diagram.review.md` with these headings:

```markdown
# Diagram review

## Purpose and audience
## Evidence used
## Scope and boundaries
## Assumptions
## Main path
## Alternatives and failure paths
## Consistency checks
## Deliberately omitted detail
## Questions for user confirmation
```

## Semantic review checklist

- Every required actor/component/entity appears exactly once unless duplication is intentional.
- Every arrow direction matches ownership and causality.
- Every decision branch has a condition and destination.
- Loops have an exit condition or bounded retry rule when known.
- Error, timeout, cancellation, and fallback behavior are represented when material.
- Sequence messages occur in an implementable order; returns do not precede requests.
- Architecture boundaries do not imply deployment, security, or ownership facts absent from evidence.
- ER cardinalities match schemas or are labeled as assumptions.
- State transitions name the triggering event and do not bypass required states.
- Labels use the user's domain language consistently.
- The diagram remains readable at normal SVG zoom.

After the SVG renders, ask the user to verify the checklist items that require domain authority.
