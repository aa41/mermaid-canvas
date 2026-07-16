---
name: mermaid-canvas
description: Analyze code, repository context, PRDs, requirements, and technical documents to design rigorous Mermaid flowcharts, architecture diagrams, sequence diagrams, state diagrams, ER diagrams, class diagrams, journeys, timelines, and related visuals; validate Mermaid by rendering SVG; require user confirmation before image generation; create and iteratively refine GPT Image 2 diagram artwork with automatic SVG-derived landscape, portrait, or square sizing plus compatible-provider fallback; maintain a local infinite canvas linking source context, Mermaid, optimized prompts, and image versions; and finalize approved images. Use when users ask to draw, visualize, explain, review, or turn technical/product logic into Mermaid or polished diagram images, including requests mentioning Mermaid Canvas, architecture visualization, flow visualization, sequence diagrams, GPT Image 2 diagram generation, image sizing, or infinite-canvas review.
---

# Mermaid Canvas

Build diagrams through a confirmation-gated workflow. Treat the Mermaid source as the semantic contract and generated images as presentation layers.

## Locate the CLI

Set `SKILL_DIR` to this skill directory. Run:

```bash
python3 "$SKILL_DIR/scripts/mermaid_canvas.py" doctor
```

Use `python` only when `python3` is unavailable. Keep all task artifacts under `<workspace>/.mermaid-canvas/`.

## Follow the workflow

1. Inspect the user's code, context, PRD, or requirements before drawing. Read [diagram-design.md](references/diagram-design.md) for diagram selection and rigor rules.
2. Initialize one timestamped task directory:

   ```bash
   python3 "$SKILL_DIR/scripts/mermaid_canvas.py" init \
     --workspace "$PWD" \
     --description "checkout-payment-sequence" \
     --input-file /path/to/context.md
   ```

   Pass `--request` for short input or pipe content through stdin when no input file exists.
3. Write `diagram.mmd` and `diagram.review.md` inside the returned task directory. In the review file, record scope, assumptions, omitted details, actors/components, critical branches, failure paths, and consistency checks.
4. Register and validate the Mermaid source:

   ```bash
   python3 "$SKILL_DIR/scripts/mermaid_canvas.py" set-mermaid --task "$TASK" --file "$TASK/diagram.mmd"
   python3 "$SKILL_DIR/scripts/mermaid_canvas.py" validate --task "$TASK"
   ```

   Treat validation as successful only when the official Mermaid CLI renders `diagram.svg`. Do not substitute a visual guess or regex-only check.
5. Show the Mermaid code and rendered SVG to the user. Ask whether the logic, labels, boundaries, branches, and layout need adjustment. If the user requests changes, revise Mermaid, rerun `set-mermaid` and `validate`, then ask again.
6. After explicit user approval, lock the current Mermaid hash:

   ```bash
   python3 "$SKILL_DIR/scripts/mermaid_canvas.py" confirm-mermaid --task "$TASK" --yes
   ```

   Never generate an image before this command succeeds.
7. Read [styles.md](references/styles.md), list the built-in styles, and show the user their keys, Chinese names, and intended uses before any image request:

   ```bash
   python3 "$SKILL_DIR/scripts/mermaid_canvas.py" styles
   ```

   Ask the user to select or confirm one built-in style. Do not silently choose a default, infer approval from Mermaid confirmation, or generate merely because API configuration exists. After explicit style approval, lock the selected style:

   ```bash
   python3 "$SKILL_DIR/scripts/mermaid_canvas.py" confirm-style \
     --task "$TASK" --style scientific-research --yes
   ```

   Image generation rejects a style that is not the currently confirmed style. For a custom aesthetic, confirm the closest structural built-in style and put the user's custom art direction in `--extra`.
8. Prefer the private workspace `.mermaid.env` and let the user enter secrets locally:

   ```bash
   python3 "$SKILL_DIR/scripts/mermaid_canvas.py" mermaid-env --workspace "$PWD" --init
   python3 "$SKILL_DIR/scripts/mermaid_canvas.py" mermaid-env --workspace "$PWD" --interactive
   ```

   The interactive command hides API Key input and stores `.mermaid-canvas/.mermaid.env` with `0600` permissions when supported. Never ask the user to paste an API key into chat or echo it in commentary. Keep `MERMAID_CANVAS_SIZE=auto` by default, use the relay-safe `standard` policy unless the user explicitly wants exact SVG-ratio sizing, and inspect the recommendation when useful:

   ```bash
   python3 "$SKILL_DIR/scripts/mermaid_canvas.py" recommend-size --task "$TASK"
   ```

   Use the JSON `config` command only for non-secret provider options that cannot be represented in `.mermaid.env`. Read [api-and-config.md](references/api-and-config.md) before changing provider-specific fields.
9. Generate the first image with `images/generations` using exactly the confirmed style:

   ```bash
   python3 "$SKILL_DIR/scripts/mermaid_canvas.py" generate \
     --task "$TASK" \
     --style scientific-research \
     --extra "Use bilingual section headings"
   ```

10. Rebuild and serve the local infinite canvas when needed:

   ```bash
   python3 "$SKILL_DIR/scripts/mermaid_canvas.py" build-canvas --task "$TASK"
   python3 "$SKILL_DIR/scripts/mermaid_canvas.py" serve --task "$TASK"
   ```

   Use the canvas to review the chain from input context to Mermaid, optimized prompt, and every image version.
11. Ask the user whether to keep the image, change its overall style, or make a localized adjustment.
12. Route revisions precisely:

    - Before `restyle`, show the built-ins again when useful and run `confirm-style` for the newly selected style. Then call `restyle`; it uses `images/generations` again from the locked Mermaid contract.
    - Use `edit` for localized node appearance, spacing, emphasis, label rendering, icon, color, or masked-region changes. This calls `images/edits` with the current image and optional mask.
    - Return to the Mermaid stage for any semantic change to nodes, edges, actors, steps, states, messages, data relationships, or business rules. Do not hide semantic changes inside image edits.

    ```bash
    python3 "$SKILL_DIR/scripts/mermaid_canvas.py" restyle \
      --task "$TASK" --style anime-cel --feedback "Keep the hierarchy restrained"

    python3 "$SKILL_DIR/scripts/mermaid_canvas.py" edit \
      --task "$TASK" --instruction "Emphasize the payment retry node only" \
      --mask /path/to/optional-mask.png
    ```

13. After explicit final approval, confirm and finalize:

    ```bash
    python3 "$SKILL_DIR/scripts/mermaid_canvas.py" confirm-image --task "$TASK" --yes
    python3 "$SKILL_DIR/scripts/mermaid_canvas.py" finalize --task "$TASK"
    ```

    Report the absolute `final-images/` directory and the selected final image path.

## Preserve rigor

- Select one primary question per diagram. Split diagrams when one canvas mixes deployment, runtime sequence, data model, and business flow without a clear reading order.
- Preserve exact identifiers, actors, service boundaries, decisions, loops, retries, timeouts, error paths, and asynchronous edges supported by the source.
- Mark inferred content as an assumption. Do not invent missing business rules.
- Keep labels concise while retaining domain meaning. Use notes or subgraphs for detail instead of unreadably dense nodes.
- Prefer deterministic direction and stable identifiers. Quote labels containing punctuation that Mermaid may parse specially.
- Treat a successful SVG render as syntax validation, not proof of semantic correctness. Complete the review checklist and obtain user confirmation.
- Keep API keys out of prompts, logs, task JSON, HTML, and generated metadata.
- Treat Mermaid confirmation and style confirmation as separate gates. Never infer one from the other.

## Load references only as needed

- Read [diagram-design.md](references/diagram-design.md) before producing or reviewing Mermaid.
- Read [styles.md](references/styles.md) before choosing or extending image styles.
- Read [api-and-config.md](references/api-and-config.md) for GPT Image 2 endpoint behavior and configuration.
- Read [workspace-contract.md](references/workspace-contract.md) when diagnosing task state, directories, version history, or finalization.
