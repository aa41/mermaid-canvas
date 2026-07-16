# Built-in Image Styles

The canonical style definitions live in `assets/styles.json`. Use:

```bash
python3 "$SKILL_DIR/scripts/mermaid_canvas.py" styles
```

Before every first generation, present the built-in list to the user and obtain an explicit selection. Lock it before calling the Images API:

```bash
python3 "$SKILL_DIR/scripts/mermaid_canvas.py" confirm-style \
  --task "$TASK" --style anime-cel --yes
```

`generate` and `restyle` must fail when their `--style` does not match the confirmed style. When the user requests a new overall style, confirm the new style before running `restyle`. Mermaid approval does not imply style approval.

The bundled library contains at least these styles:

- `serious-enterprise`: restrained executive architecture presentation
- `scientific-research`: publication-grade scientific systems figure
- `academic-publication`: textbook or conference-paper diagram
- `medical-clinical`: precise clinical workflow visualization
- `minimal-editorial`: high-whitespace editorial information design
- `playful-vibrant`: friendly, lively product education graphic
- `anime-cel`: clean anime cel-shaded visual system
- `chibi-kawaii`: compact, rounded, approachable character language
- `cyberpunk-sci-fi`: dark futuristic systems interface
- `isometric-3d`: spatial isometric component visualization
- `blueprint-technical`: engineering blueprint and specification style
- `chinese-ink`: restrained Chinese ink-and-paper aesthetic
- `retro-pixel`: deliberate 8-bit pixel-art system map
- `watercolor`: soft watercolor educational illustration
- `dark-luxury`: premium dark presentation with metallic accents
- `hand-drawn-workshop`: sketchbook and facilitation-board aesthetic

Each prompt is tailored for diagrams and adds non-negotiable constraints for exact topology, labels, arrow direction, grouping, and reading order. Add user-requested style details after the built-in style rather than replacing its structural constraints.

The category survey was informed by the community collection [YouMind-OpenLab/awesome-gpt-image-2](https://github.com/YouMind-OpenLab/awesome-gpt-image-2), licensed CC BY 4.0. The bundled prompts are newly written for Mermaid-to-diagram rendering; preserve the attribution in `NOTICE.md` when redistributing this skill.

When the user asks for a style absent from the library, compose a custom style with:

1. medium and rendering technique;
2. palette and contrast;
3. typography and label treatment;
4. node, container, and connector language;
5. density and whitespace;
6. professional domain cues;
7. prohibited artifacts;
8. the unchanged semantic contract.
