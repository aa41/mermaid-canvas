# Workspace Contract

Each workspace owns one `.mermaid-canvas/` directory:

```text
<workspace>/.mermaid-canvas/
├── .mermaid.env
├── config.json
└── YYYYMMDD-HHMMSS-description/
    ├── request.md
    ├── diagram.mmd
    ├── diagram.review.md
    ├── diagram.svg
    ├── diagram.validation.json
    ├── task.json
    ├── prompts/
    │   ├── prompt-v001.md
    │   └── prompt-v001.json
    ├── images/
    │   ├── image-v001.png
    │   └── image-v001.json
    ├── final-images/
    ├── logs/
    └── canvas/
        ├── index.html
        ├── app.js
        ├── styles.css
        └── canvas-data.json
```

`task.json` is the state authority. Expected phases:

```text
mermaid_draft
  -> mermaid_pending_confirmation
  -> mermaid_confirmed
  -> image_review
  -> image_confirmed
  -> finalized
```

Changing Mermaid resets validation, Mermaid confirmation, image confirmation, and finalization. Generating or editing an image resets image confirmation. A Mermaid confirmation stores the validated source SHA-256; image commands reject a changed source.

`style_confirmation` is a separate gate containing the selected built-in style and confirmation time. `generate` and `restyle` reject unconfirmed or mismatched styles. Updating Mermaid clears the style confirmation so the agent must show and confirm the styles again.

Every image version records:

- version number and relative path;
- `generations` or `edits` API operation;
- style and user feedback or edit instruction;
- parent image version when applicable;
- prompt file and response metadata file;
- creation timestamp.
- selected image size, SVG ratio and orientation, size policy, request attempts, and any compatible-provider fallback reason.

`build-canvas` regenerates the canvas data and copies the static viewer assets. The viewer displays input context, Mermaid SVG/source, optimized prompt versions, image versions, operations, and final selection on a pan-and-zoom surface.
