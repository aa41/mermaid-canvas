# GPT Image 2 API and Configuration

## Configuration

Prefer secrets and standard GPT Image settings in `<workspace>/.mermaid-canvas/.mermaid.env`. Initialize and enter values locally:

```bash
python3 "$SKILL_DIR/scripts/mermaid_canvas.py" mermaid-env --workspace "$PWD" --init
python3 "$SKILL_DIR/scripts/mermaid_canvas.py" mermaid-env --workspace "$PWD" --interactive
```

The interactive API Key prompt is hidden. Do not request API keys through chat. Store compatible-provider headers and other structured settings in `<workspace>/.mermaid-canvas/config.json` with permissions restricted to the current user when possible.

Supported `.mermaid.env` values:

```dotenv
MERMAID_CANVAS_BASE_URL=https://api.openai.com/v1
MERMAID_CANVAS_MODEL=gpt-image-2
MERMAID_CANVAS_API_KEY=
MERMAID_CANVAS_SIZE=auto
MERMAID_CANVAS_SIZE_POLICY=standard
MERMAID_CANVAS_SIZE_FALLBACK=standard
MERMAID_CANVAS_SIZE_LONG_EDGE=1536
MERMAID_CANVAS_QUALITY=high
MERMAID_CANVAS_OUTPUT_FORMAT=png
MERMAID_CANVAS_BACKGROUND=opaque
MERMAID_CANVAS_MODERATION=auto
MERMAID_CANVAS_INPUT_FIDELITY=high
MERMAID_CANVAS_TIMEOUT_SECONDS=600
```

The optional JSON configuration supports:

Supported fields:

```json
{
  "base_url": "https://api.openai.com/v1",
  "model": "gpt-image-2",
  "api_key": "",
  "api_key_env": "OPENAI_API_KEY",
  "size": "auto",
  "size_policy": "standard",
  "size_fallback": "standard",
  "size_long_edge": 1536,
  "quality": "high",
  "output_format": "png",
  "background": "opaque",
  "moderation": "auto",
  "input_fidelity": "high",
  "timeout_seconds": 600,
  "extra_headers": {}
}
```

Resolve values in this order: real process environment, workspace `.mermaid.env`, then `config.json`. Resolve the API key as `MERMAID_CANVAS_API_KEY`, the configured `api_key_env`, then JSON `api_key`. Set `MERMAID_CANVAS_ENV_FILE` to load a different environment-file path. Migrate the legacy `.mermaid-canvas/.env` file to `.mermaid.env` automatically when the new file does not yet exist.

## Automatic size policy

Keep `MERMAID_CANVAS_SIZE=auto` to derive the target from the validated `diagram.svg` `viewBox` (or numeric SVG width and height). Inspect the decision without making an API request:

```bash
python3 "$SKILL_DIR/scripts/mermaid_canvas.py" recommend-size --task "$TASK"
```

The default `standard` policy is orientation-aware and safest for OpenAI-compatible relays:

- SVG ratio `>= 1.15`: landscape `1536x1024`.
- SVG ratio `<= 0.87`: portrait `1024x1536`.
- Otherwise: square `1024x1024`.

Set `MERMAID_CANVAS_SIZE_POLICY=adaptive` to preserve the SVG ratio more closely. The long edge defaults to `1536`, dimensions are rounded to multiples of 16, and extreme ratios are clamped to the documented `1:3` through `3:1` range. If an adaptive request receives an HTTP 400/422 size-related rejection, retry once with the orientation-aware standard size. Set `MERMAID_CANVAS_SIZE_FALLBACK=WIDTHxHEIGHT` to use a fixed retry size instead.

Set `MERMAID_CANVAS_SIZE=WIDTHxHEIGHT` to bypass automatic selection completely. This explicit fixed value is the preferred emergency setting for a relay whose accepted sizes are inconsistent or undocumented.

Do not embed API keys in task files, prompts, HTML, logs, or source control. Prefer `api_key_env`.

## Endpoint routing

- Call `POST <base_url>/images/generations` with JSON for the first image and overall style regeneration.
- Call `POST <base_url>/images/edits` with multipart form data for localized or masked changes.
- Expect GPT Image models to return base64 image data in `data[].b64_json`; also accept `data[].url` for compatible proxy providers.

The default model is `gpt-image-2`. The pinned model `gpt-image-2-2026-04-21` may be configured when reproducibility is more important than following the alias.

## Current GPT Image 2 constraints

- Accept prompts up to 32,000 characters.
- Accept `low`, `medium`, `high`, or `auto` quality.
- Accept `png`, `jpeg`, or `webp` output.
- Support arbitrary `WIDTHxHEIGHT` sizes when both dimensions are divisible by 16 and the aspect ratio is between 1:3 and 3:1, subject to current pixel and edge limits. Resolutions above `2560x1440` are experimental and the documented maximum envelope is `3840x2160`. Standard sizes include `1024x1024`, `1536x1024`, and `1024x1536`.
- Do not request a transparent background from `gpt-image-2`; use `opaque` or `auto`.
- For edits, accept PNG, WebP, or JPEG inputs under 50 MB, up to 16 input images. This skill sends one current image plus an optional PNG mask.
- Use `input_fidelity=high` for localized diagram edits unless the user explicitly wants a loose reinterpretation.

These fields were cross-checked against the OpenAI OpenAPI repository and the generated `openai-python` Images resource available at implementation time. Because compatible providers can diverge, retain `base_url`, `model`, `extra_headers`, and timeout configurability.

Schema verification source (OpenAI `openai-python` main commit `f16fbbd2bd25dc1ff150b5f78dbd15ff6bab6d91`): [image generation size field](https://github.com/openai/openai-python/blob/f16fbbd2bd25dc1ff150b5f78dbd15ff6bab6d91/src/openai/types/image_generate_params.py#L103-L117) and [image edit size field](https://github.com/openai/openai-python/blob/f16fbbd2bd25dc1ff150b5f78dbd15ff6bab6d91/src/openai/types/image_edit_params.py#L117-L130).

## Routing rule

Use generation when the requested change invalidates the overall rendering concept. Use edit when the current image is the desired base and only a bounded visual region or property should change. Return to Mermaid whenever the semantic graph changes.
