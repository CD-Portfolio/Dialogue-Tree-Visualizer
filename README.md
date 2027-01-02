# Dialogue Tree Visualizer

A node-based desktop editor for creating and inspecting branching dialogue graphs for narrative-driven games. Each node holds a speaker and a line of text, and each choice on a node is a directed edge to another node. Graphs can be edited on a 2D canvas, checked for structural problems, and saved to or loaded from JSON.

Built with Python and Tkinter. No external dependencies.

By Khasan Khodjaev, a third-year Software Engineering student at Sungkyunkwan University (SKKU). The tool is intended for prototyping branching dialogue and experimenting with narrative structure. It is not tied to any specific game engine.

## Features

### Graph editor

- Customizable editor theme ("theme" toolbar button or Ctrl+T): presets Dark Burgundy (default), Light, Dark Blue, Dark Green and High Contrast, plus manual colour pickers / hex fields for canvas, panel, node card, header accent, text, edges and choice labels. Changes apply live without restart, derived shades keep the scheme coherent, and the choice is saved per user (Windows `%APPDATA%\DialogueTreeVisualizer\theme.json`, macOS `~/Library/Application Support/DialogueTreeVisualizer/theme.json`, Linux `$XDG_CONFIG_HOME/dialogue-tree-visualizer/theme.json`; override with `DTV_THEME_CONFIG`). A missing or corrupt config falls back to Dark Burgundy
- Top toolbar: open, save, validate, playtest, auto layout, fit view, theme, shortcuts
- Node-based dialogue representation on a 2D canvas, with directed edges and choice labels drawn between nodes
- Drag-and-drop node positioning, mouse-wheel zoom (2% to 300%), and panning with the middle mouse button or Ctrl + left mouse button
- Node creation (button or right-click menu), duplication, deletion, and renaming, including inline rename on double-click
- Side panel for editing the selected node's ID, speaker, text, and choices, then applying the changes
- Right-click context menu on a node: rename, duplicate, set as start node, delete, jump to start
- The start node is marked on the canvas, and the start node cannot be deleted
- Automatic level-by-level layout (breadth-first from the start node) when a loaded file has no saved positions
- Choice targets are picked from a searchable drop-down of node IDs; "+ node" beside a choice creates a new node and links the choice to it
- Multi-select with Shift-click or by dragging a selection rectangle on empty canvas; drag moves the whole selection, arrow keys nudge it by 10 px
- Copy/paste (Ctrl+C / Ctrl+V) of a selected subgraph: pasted IDs are renamed (`_copy`, `_copy2`, ...) and links inside the copied set are remapped, links outside keep their target, and variables the copied choices mention are declared if missing (existing declarations win)
- Delete key (and deleting several nodes) asks for confirmation; the start node is always kept
- Keyboard: Delete, F2 inline rename, Ctrl+Shift+Z redo, arrow keys move the selection, Home fits the whole graph to the view. Press F1 or the "shortcuts" toolbar button for the full list
- Node ID format is checked while typing: letters, digits, `_` or `-`, starting with a letter (unchanged legacy IDs in old files still load and edit)

### Layout and large trees

- "auto layout" (Ctrl+L) arranges the whole graph again and can be undone. Nodes are placed by depth under their parents, ordered to reduce crossings, and never overlap. Very wide layers wrap into several rows.
- Saved positions are kept when a file is opened. Only nodes without one are placed automatically, clear of the others. New, duplicated and pasted nodes also avoid existing ones.
- Edges are routed around nearby cards (candidate elbow heights scored by how many card interiors they cross, in `core/routing.py`) and fan out from separate ports, instead of one fixed midpoint elbow that often ran behind unrelated nodes
- Only the part of the graph near the window is drawn (a uniform-grid spatial index in `core/viewport.py` keeps viewport queries fast on large trees; panning and dragging move canvas items instead of rebuilding them). Zoomed out below 55% nodes show just their ID, and below 30% they are plain boxes.

### Navigation and search

- Search window (Ctrl+F) matching node ID, speaker, dialogue text, or choice text
- Double-click or Enter on a search result to jump the view to that node

### Variables, conditions and effects

- "variables" declares initial values, one per line: `gold = 0`, `has_key = false`, `name = "Mira"` (bool, int and string only)
- Each choice row has `if` (condition) and `do` (effects, separated by `;`) fields, for example `if gold >= 3 and not has_key`, `do gold -= 3; has_key = true`
- The expression language is parsed by hand in `core/logic.py` - no `eval`, no function calls. Comparisons, `and`/`or`/`not`, parentheses and `+ - *` arithmetic are supported; unknown variables and type mismatches are validation errors, not runtime surprises. Expressions are bounded (length, nesting, 32-bit int range) so hostile input fails cleanly instead of exhausting the parser

### Playtest

- "playtest" opens a player window starting at the start node: speaker, line, and a button per choice
- Choices whose condition is false are disabled with the reason shown; effects are applied when a choice is taken, and the current variable values are displayed
- History of visited nodes, back and restart buttons; back also rolls variable values back to before that choice, restart resets them. The current node is outlined in gold on the canvas
- Statistics: visited/total nodes, endings reached, steps taken (visited and endings accumulate across restarts)
- A choice pointing at a missing node shows a clear broken-link error in the window instead of crashing

### Export

- "export…" in the editor, or `python -m core.exporter story.json --format qa|localisation|yarn|ink [-o OUT] [--force]`
- `qa` writes Dialogue QA Evaluator entries and `localisation` writes Dialogue Localisation Tool lines (node lines and choice labels, with condition/effects in the context); both also work on a broken tree
- `yarn` and `ink` write playable Yarn Spinner / Ink scripts with declared variables, conditional choices and effects; they refuse a tree with validation errors. Text is escaped for each engine (braces, brackets, comment/command markers, line-leading syntax), node IDs that are not valid identifiers are renamed with a warning, choices on an ending node are reported as omitted, and an Ink node whose choices are all conditional gets a fallback `+ -> END` so the story cannot deadlock. Shapes Ink cannot express (reserved or knot-colliding variable names, quotes/backslashes in string values) are refused with a reason
- QA/localisation line IDs must be unique; a node named like a generated choice ID is refused instead of producing colliding lines
- Exit codes: 0 written, 1 cannot export in that format, 2 file or usage error. An existing output file needs `--force`, the input file itself is never overwritten, and writes are atomic (temp file, then rename)

### Import (Yarn / Ink)

- "open…" (Ctrl+O) also opens `.yarn` and `.ink` files, or use `python -m core.importer story.yarn -o story.json [--force]`
- Import covers what the exporter emits plus the common hand-written shapes: Yarn nodes, `<<declare>>`, options with `<<if>>`/`<<set>>`/`<<jump>>`, `<<stop>>`; Ink `VAR`, knots, conditional choices, `~` effects and diverts. Export then import round-trips the example dialogue exactly
- Anything outside that subset (other Yarn commands, Ink stitches/functions/lists/tunnels/gathers, inline logic in text, node-level effects) is refused with the line number instead of being silently dropped. Speaker detection splits on the first `": "` when the prefix looks like a name, which is the one unavoidable ambiguity
- An imported script is not linked to a file; save it as JSON to keep editing

### Validation

The validate action reports structural problems:

- Broken links: a choice whose `next_node_id` does not exist in the graph
- Missing start node, and unreachable nodes that cannot be reached from the start
- Dead ends: nodes with no choices that are not marked `"is_ending": true`
- Empty speaker or text, duplicate choices to the same target, and self-loops
- Invalid conditions or effects (unknown variable, type mismatch, syntax), and nodes where every choice is conditional

Nodes with errors or warnings are highlighted on the canvas and the highlights update live as you edit. The validation report lists every structured issue; double-clicking an issue (or pressing Enter) jumps to its node. Validation logic lives in `core/validation.py` and returns structured issues (severity, code, node_id, message).

### History

- Undo (Ctrl+Z) and redo (Ctrl+Y or Ctrl+Shift+Z)
- Snapshot-based history covering node data, start node, and positions, keeping up to 60 undo states

### Data management

- Open (Ctrl+O) and save dialogue graphs as JSON from the editor, or start a new dialogue (Ctrl+N)
- Saved files include node positions, so the layout is restored on reopen
- `is_ending` checkbox to mark intended endings, so they are not reported as dead ends
- Unsaved-change tracking, autosave with recovery, and confirmation before closing or opening another file
- A small built-in demo dialogue is shown on first launch if no saved demo file is found

## Screenshots

### Dark editor theme

![Dark editor theme](docs/screenshots/editor-dark.png)

Charcoal canvas, burgundy accent, top toolbar, node cards and the editing panel.

### Playtest

![Playtest window](docs/screenshots/playtest-dark.png)

Playing the dialogue from the start node, with conditions, effects and history.

### Large example (600 nodes)

![Large example dialogue](docs/screenshots/large-example-dark.png)

`data/large_example_dialogue.json` - a deterministic 600-node branching quest
(regenerate with `python tools/generate_large_example.py`) for trying layout,
fit view and edge routing at scale.

### Theme settings and Light preset

![Theme settings window](docs/screenshots/theme-settings.png)

Presets and manual per-role colours; everything applies live and is saved
automatically.

![Light preset](docs/screenshots/editor-light.png)

The Light preset: same editor, warm paper canvas and panels.

### Keyboard shortcuts

![Keyboard shortcuts window](docs/screenshots/shortcuts-dark.png)

F1 or the "shortcuts" toolbar button lists every shortcut.

## Requirements

- Python 3.10 or newer
- Tkinter (included with most Python installations; on some Linux distributions it is a separate system package, for example `python3-tk`)
- No external Python dependencies, so there is nothing to install from `requirements.txt`

## Running

### Windows exe (no Python needed)

A ready `DialogueTreeVisualizer.exe` is attached to each
[GitHub Release](https://github.com/CD-Portfolio/Dialogue-Tree-Visualizer/releases).
It is built by the `Release Windows exe` workflow
(`.github/workflows/release.yml`) on a Windows runner with PyInstaller
when a `v*` tag is pushed, or manually from the Actions tab. The exe
exists only after that workflow has run for the version; if no release
is listed yet, run the editor from source below.

### From source

Clone the repository:

```bash
git clone https://github.com/CD-Portfolio/Dialogue-Tree-Visualizer.git
cd Dialogue-Tree-Visualizer
```

Start the graphical editor (either form works):

```bash
python ui/main_window.py
# or
python -m ui.main_window
```

On startup the editor looks for `ui/data/demo_dialogue.json`. If that file is missing or empty, it opens with a small built-in demo dialogue instead. Use the "open…" and "save" buttons in the side panel to load and save your own files.

There is also a small console entry point that prints a dialogue tree as text:

```bash
python main.py
```

It reads `data/example_dialogue.json` (included in the repository), or a file path passed as an argument: `python main.py path/to/dialogue.json`. Invalid files print a clear error and exit with code 2.

## Saving and recovery

- `*` in the window title means there are unsaved changes. Panel edits that are not applied yet count.
- Panel edits are applied automatically when you switch nodes, save, validate or undo. If they are invalid (a choice missing its text or target, an empty or duplicate ID, an ending with choices), a message explains why and your input stays in the panel. "revert panel edits" discards it.
- Completely blank choice rows are dropped.
- "save" and Ctrl+S write to the current file without asking (a dialog appears only for an unnamed document); "save as" and Ctrl+Shift+S always ask for a file name. Confirming a close or open with "save" also writes to the current path directly.
- Every 15 seconds unsaved work, including unapplied panel input, is written to a draft in `~/.dialogue_tree_visualizer/autosave/` (override with `DTV_AUTOSAVE_DIR`). Your own files are never written by autosave.
- After a crash, the next start offers to recover the draft. A recovered document is not linked to a file, so you choose where to save it. Changes from the last 15 seconds before a crash can be lost.
- Opening a file or starting a new dialogue clears the undo history. A file is loaded and checked before you are asked about unsaved work, so a broken file never prompts you to discard anything.

## Validation from the command line

```bash
python -m core.validate path/to/dialogue.json [more.json ...]
python -m core.validate --json path/to/dialogue.json
```

Several files can be checked in one run; every file is reported, and a load failure (exit 2) outranks validation issues (exit 1). `--json` prints one machine-readable report with per-file issues and a summary.

| Exit code | Meaning |
|---|---|
| 0 | Valid (info notes such as self-loops are allowed) |
| 1 | Errors or warnings found |
| 2 | File missing or unreadable, bad format, or wrong usage |

## Example JSON

This example matches the format loaded by `core/dialogue_tree.py` (`load_dialogue_from_json`) and also opens in the graphical editor:

```json
{
  "schema_version": 2,
  "title": "Village Request",
  "start_node_id": "node_start",
  "variables": {
    "trust": 0,
    "has_map": false
  },
  "nodes": [
    {
      "node_id": "node_start",
      "speaker": "Villager",
      "text": "Please help us. People have been disappearing in the woods.",
      "is_ending": false,
      "choices": [
        {
          "text": "I will investigate.",
          "next_node_id": "node_investigate",
          "effects": [
            "trust += 1"
          ]
        },
        {
          "text": "Show me the map first.",
          "next_node_id": "node_map",
          "condition": "not has_map",
          "effects": [
            "has_map = true"
          ]
        },
        {
          "text": "I cannot help right now.",
          "next_node_id": "node_decline"
        }
      ]
    },
    {
      "node_id": "node_map",
      "speaker": "Villager",
      "text": "Here. The last tracks were by the river.",
      "is_ending": false,
      "choices": [
        {
          "text": "Then I will start there.",
          "next_node_id": "node_investigate"
        }
      ]
    },
    {
      "node_id": "node_investigate",
      "speaker": "Hero",
      "text": "Show me where the last person was seen.",
      "is_ending": true,
      "choices": []
    },
    {
      "node_id": "node_decline",
      "speaker": "Villager",
      "text": "Then we have nowhere else to turn.",
      "is_ending": true,
      "choices": []
    }
  ]
}
```

Format notes:

- `schema_version` is currently `2`. `variables` holds initial bool/int/string values; a choice may carry a `condition` string and an `effects` list (omitted when empty). Schema v1 files still load and migrate to v2 on save. `title` is the name of the dialogue, and `start_node_id` must match the `node_id` of one of the nodes.
- Each node has `node_id`, `speaker`, `text`, `is_ending`, and `choices`. Each choice has `text` (the label shown to the player), `next_node_id` (the node it leads to), and optionally `condition` / `effects`.
- The editor saves canvas coordinates under `layout.positions`, keyed by node ID.
- Legacy files from older editor versions (node identifier as `id`, top-level `positions`) and schema v1 files still load and are migrated to schema v2 on the next save. A v1 file cannot contain `variables`, `condition` or `effects` - those fields are unknown there and rejected.
- Loading is strict and all-or-nothing: duplicate node IDs, repeated JSON keys, unknown fields (they would be lost on re-save), a missing start node, malformed choices or wrong types raise `DialogueFormatError` naming the offending field, and the current graph is never replaced by a partial load. A UTF-8 BOM is accepted, and stale legacy canvas positions for deleted nodes are ignored. Broken choice links still load so they can be fixed in the editor; validation reports them. Saving validates the tree first and writes atomically, preserving the existing file's permissions.

## Architecture

```text
Dialogue-Tree-Visualizer/
  core/
    dialogue_tree.py   # unified model + schema v2 load/save, v1/legacy migration
    logic.py           # variables, conditions, effects (hand-written parser, no eval)
    exporter.py        # QA / localisation / Yarn / Ink export + CLI
    validation.py      # structured validation issues
    validate.py        # command-line validation (several files, --json)
    session.py         # dirty state, panel edit rules, autosave drafts
    editing.py         # ID format, selection rectangle, copy/paste subgraph
    playtest.py        # playtest session: walk, conditions, effects, rollback
    layout.py          # layered, overlap-free canvas positions
    viewport.py        # what to draw: grid-index culling and level of detail
    synthetic.py       # large deterministic trees for benchmarks and tests
    theme.py           # theme presets, custom colours, per-user config
  bench/bench.py       # layout and canvas benchmark
  ui/
    main_window.py     # Tkinter editor: canvas, side panel, search, validation UI
  tests/               # core, validation, layout and GUI smoke tests
  data/
    example_dialogue.json
  main.py              # console entry point that prints a tree as text
  pyproject.toml       # metadata, dev dependencies, pytest/ruff config
  .github/workflows/ci.yml
  LICENSE
```

- `core/` is the single source of truth for the model (`DialogueNode`, `Choice`, `DialogueTree`), strict JSON loading/saving, validation and layout. It has no GUI dependencies.
- `ui/main_window.py` imports the model from `core`; importing it does not create a window (call `main()`), and it renders nodes and edges on a Tkinter canvas with editing, search, validation and undo/redo.
- `main.py` uses the core model to print a dialogue file to the console in readable form.

## Performance

`bench/bench.py` builds synthetic trees and drives the real editor with generated mouse events:

```bash
python bench/bench.py            # needs a display; on headless Linux use xvfb-run -a
python bench/bench.py --no-gui   # layout only
```

Measured on 1 January 2027 on one Linux container under Xvfb, 5,000 nodes:

| | 4.0.0 | 4.1.0 |
|---|---|---|
| Open file | 995 ms | 315 ms |
| Pan step | 799 ms | 3 ms |
| Drag step | node did not follow | 3 ms |
| Full redraw | 790 ms | 33 ms |
| Canvas items after opening | 51,989 | 787 |
| Auto-layout size | 142,760 x 4,288 px | 20,617 x 13,612 px |
| Layout time | 6 ms | 37 ms |
| Viewport query | linear scan | 0.03 ms grid vs 0.34 ms linear |

With edge routing (4.3.0) a full redraw at 5,000 nodes measured about 45 ms on the same setup, against 33 ms for the old fixed elbow; pan and drag steps are unchanged because they move canvas items. Your numbers will differ, and a real display draws differently from Xvfb. After an edit the editor still checks the whole document for unsaved changes and validation errors (about 75 ms at 5,000 nodes).

## Testing status

Automated tests (296) cover theme presets, custom-colour validation, theme persistence and corrupt-config fallback, live theme application in the GUI, Yarn/Ink import round-trips, edge routing around cards, the 600-node example, layout overlap, grid-index viewport culling, dragging, variables/conditions/effects and export, the loader and migration, validation and its command line, layout, dirty state, panel edit rules, strict autosave draft reading and recovery, close confirmation, new/open/save behaviour, the clickable validation report, multi-select/marquee/copy-paste, the choice target drop-down, playtest (including broken links), and the editor in a real window (under Xvfb).

```bash
pip install -e ".[dev]"
python -m pytest -m "not gui"   # headless
DTV_REQUIRE_GUI=1 xvfb-run -a python -m pytest -m gui
ruff check core ui tests bench tools main.py
```

GitHub Actions runs the headless suite and ruff on Python 3.10-3.12, plus the GUI tests under Xvfb with `DTV_REQUIRE_GUI=1` so they cannot silently skip.

## Limitations

- Edge routing avoids nearby cards where an elbow route can, but it is not full graph routing: on very dense wrapped layers some edges still pass behind nodes, and there is no edge bundling.
- Auto-layout replaces every saved position. It does not arrange only a selection.
- Desktop only: the editor is a Tkinter application and needs a display. There is no web or command-line editing interface.
- One graph at a time: the editor works on a single dialogue file, with no project or multi-file management.
- Conditions and effects are a small expression language (comparisons, boolean logic, `+ - *`, assignment); there are no functions, floats, or scripting hooks beyond that. Ink export was checked on 31 December 2026 by compiling and playing generated stories (including escaped text, conditional choices, effects and the all-conditional fallback) with inkjs 2.4.1; that is a manual check, not part of CI. Yarn export is regression-tested as text only and was not compiled by Yarn Spinner in this build.
- Validation covers structure and logic syntax/types; reachability ignores conditions, so a choice that can never become true is not detected. It does not check writing quality.
- Running two editors at once is not coordinated: the second may offer to recover the first one's live draft.
- Autosave runs on a timer, so very recent input can be lost in a crash.
- Trees beyond 5,000 nodes have not been measured.
- Copy/paste uses an internal clipboard only; it does not exchange nodes with other applications or editor windows.
- The single-node "delete node" button deletes immediately; confirmation is asked for the Delete key and for deleting several nodes at once.
- Theme customization covers the editor and its own dialogs; native file open/save and message boxes keep the operating system styling, and hand-picked colours are not checked for contrast - a text colour close to the panel colour can make labels hard to read (reset buttons in the theme window restore a preset).
- Playtest reads the live tree: editing nodes while the playtest window is open is reflected on the next playtest action, not instantly.

## Related projects

This editor is one of a small set of dialogue tools:

- [Dialogue QA Evaluator](https://github.com/CD-Portfolio/dialogue-qa-evaluator) - quality checks for dialogue data
- [Dialogue Localisation Tool](https://github.com/CD-Portfolio/Dialogue-Localisation-Tool) - localisation support for dialogue content

## License

MIT License. See [LICENSE](LICENSE).
