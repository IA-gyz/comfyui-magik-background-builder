# Magik Background Builder

Extract this folder into ComfyUI/custom_nodes/, restart ComfyUI, then refresh the browser.
Find the node under **Magik/Prompt**.

Builds a random background prompt: it picks `how_many` keywords without repeats from the
comma-separated `random_text` pool, then joins them — after the optional `location_type`
word and the fixed `fix` text — into one comma-separated `background` string. Typical use:
feed `background` into a prompt or text-concat node.

- Inputs: `fix` (multiline, default empty, always kept verbatim), `random_text`
  (multiline keyword pool), `how_many` (1–50, default 1), `location_type`
  (`indoors`/`outdoors`, default `indoors`), `include_location` (default on).
- Output: `background` (STRING). If the pool runs out before `how_many`, fewer
  keywords are returned.
- A token ending in a number (e.g. `doctor 3`) adds that keyword 3 times to the pool,
  raising its selection chance; each distinct keyword still appears at most once.
- A fresh random pick is produced on every queued run: the node's input fingerprint is
  a timestamp, so results are never cached, and there is no seed widget.
- Frontend panel (`js/`) replaces the `location_type`, `how_many` and
  `include_location` widgets with large controls: a "How Many" number box, a 🔢 Count
  button (counts comma-separated keywords in the pool), and an INDOORS/OUTDOORS toggle
  with a small ✓ Include / ✕ Ignore button. Node opens at 600×960 with fixed-size panel.
- Presets: 💾 Save Preset writes `presets/<name>.json` inside this pack, named from the
  first token of `fix` (split at `,` or newline); saving over an existing name asks to
  confirm overwrite. 📂 Load Preset lists every JSON file in `presets/` and applies it.
  A bundled `hospital` preset shows the format. Presets are served by the pack's own
  server endpoints (`/magik_background_builder/*`).

No extra dependencies (uses the NumPy already shipped with ComfyUI).
