# Dialogue Tree Visualizer

A node-based desktop editor for creating and inspecting branching dialogue graphs for narrative-driven games. Each node holds a speaker and a line of text, and each choice on a node is a directed edge to another node. Graphs can be edited on a 2D canvas, checked for structural problems, and saved to or loaded from JSON.

Built with Python and Tkinter. No external dependencies.

By Khasan Khodjaev, a third-year Software Engineering student at Sungkyunkwan University (SKKU). The tool is intended for prototyping branching dialogue and experimenting with narrative structure. It is not tied to any specific game engine.

## Features

### Graph editor

- Node-based dialogue representation on a 2D canvas, with directed edges and choice labels drawn between nodes
- Drag-and-drop node positioning, mouse-wheel zoom (15% to 300%), and panning with the middle mouse button or Ctrl + left mouse button
- Node creation (button or right-click menu), duplication, deletion, and renaming, including inline rename on double-click
- Side panel for editing the selected node's ID, speaker, text, and choices, then applying the changes
- Right-click context menu on a node: rename, duplicate, set as start node, delete, jump to start
- The start node is marked on the canvas, and the start node cannot be deleted
- Automatic level-by-level layout (breadth-first from the start node) when a loaded file has no saved positions

### Navigation and search

- Search window (Ctrl+F) matching node ID, speaker, dialogue text, or choice text
- Double-click or Enter on a search result to jump the view to that node

### Validation

The validate action reports structural problems:

- Broken links: a choice whose `next_node_id` does not exist in the graph
- Missing start node, and unreachable nodes that cannot be reached from the start
- Dead ends: nodes with no choices that are not marked `"is_ending": true`
- Empty speaker or text, duplicate choices to the same target, and self-loops

Nodes with errors or warnings are highlighted on the canvas and the highlights update live as you edit. The validation report lists every structured issue; double-clicking an issue (or pressing Enter) jumps to its node. Validation logic lives in `core/validation.py` and returns structured issues (severity, code, node_id, message).

### History

- Undo (Ctrl+Z) and redo (Ctrl+Y)
- Snapshot-based history covering node data, start node, and positions, keeping up to 60 undo states

### Data management

- Open (Ctrl+O) and save dialogue graphs as JSON from the editor, or start a new dialogue (Ctrl+N)
- Saved files include node positions, so the layout is restored on reopen
- `is_ending` checkbox to mark intended endings, so they are not reported as dead ends
- Unsaved-change tracking, autosave with recovery, and confirmation before closing or opening another file
- A small built-in demo dialogue is shown on first launch if no saved demo file is found

## Screenshots

### Main Editor

<img width="1920" height="1020" src="https://github.com/user-attachments/assets/977a1d3a-9718-4119-8eab-88b15f79b448" />

Core editing interface with node-based dialogue graph representation.

### Branching Dialogue

<img width="1920" height="1020" src="https://github.com/user-attachments/assets/aa89db0c-ea8d-47ec-b6e1-33d9dda605db" />

Example of branching dialogue structure with multiple paths between nodes.

### Editing Workflow

<img width="1920" height="1020" src="https://github.com/user-attachments/assets/a15595a0-44b9-4f2f-ac0b-ad36f0ac0bc3" />

Node editing workflow showing inline modifications and graph restructuring.

### Validation System

<img width="477" height="540" src="https://github.com/user-attachments/assets/f306845c-eacb-40eb-860c-c33dcb524fa3" />

Validation output highlighting structural issues in the dialogue graph.

### Validation Overview

<img width="1920" height="1020" src="https://github.com/user-attachments/assets/c1503623-f199-46b2-921f-bd4bd56b32ab" />

Graph-level validation view showing detected issues across the dialogue structure.

## Requirements

- Python 3.10 or newer
- Tkinter (included with most Python installations; on some Linux distributions it is a separate system package, for example `python3-tk`)
- No external Python dependencies, so there is nothing to install from `requirements.txt`

## Running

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

On startup the editor looks for `ui/data/demo_dialogue.json`. If that file is missing or empty, it opens with a small built-in demo dialogue instead. Use the "open json" and "save json" buttons in the side panel to load and save your own files.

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
  "schema_version": 1,
  "title": "Village Request",
  "start_node_id": "node_start",
  "nodes": [
    {
      "node_id": "node_start",
      "speaker": "Villager",
      "text": "Please help us. People have been disappearing in the woods.",
      "choices": [
        { "text": "I will investigate.", "next_node_id": "node_investigate" },
        { "text": "I cannot help right now.", "next_node_id": "node_decline" }
      ]
    },
    {
      "node_id": "node_investigate",
      "speaker": "Hero",
      "text": "Show me where the last person was seen.",
      "choices": []
    },
    {
      "node_id": "node_decline",
      "speaker": "Villager",
      "text": "Then we have nowhere else to turn.",
      "choices": []
    }
  ]
}
```

Format notes:

- `schema_version` is currently `1`. `title` is the name of the dialogue, and `start_node_id` must match the `node_id` of one of the nodes.
- Each node has `node_id`, `speaker`, `text`, `is_ending`, and `choices`. Each choice has `text` (the label shown to the player) and `next_node_id` (the node it leads to).
- The editor saves canvas coordinates under `layout.positions`, keyed by node ID.
- Legacy files from older editor versions (node identifier as `id`, top-level `positions`) still load and are migrated to schema v1 on the next save.
- Loading is strict and all-or-nothing: duplicate node IDs, repeated JSON keys, unknown fields (they would be lost on re-save), a missing start node, malformed choices or wrong types raise `DialogueFormatError` naming the offending field, and the current graph is never replaced by a partial load. A UTF-8 BOM is accepted, and stale legacy canvas positions for deleted nodes are ignored. Broken choice links still load so they can be fixed in the editor; validation reports them. Saving validates the tree first and writes atomically, preserving the existing file's permissions.

## Architecture

```text
Dialogue-Tree-Visualizer/
  core/
    dialogue_tree.py   # unified model + schema v1 load/save with legacy migration
    validation.py      # structured validation issues
    validate.py        # command-line validation (several files, --json)
    session.py         # dirty state, panel edit rules, autosave drafts
    layout.py          # BFS levels and canvas positions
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

## Testing status

Automated tests (143) cover the loader and migration, validation and its command line, layout, dirty state, panel edit rules, strict autosave draft reading and recovery, close confirmation, new/open/save behaviour, the clickable validation report, and the editor in a real window (under Xvfb).

```bash
pip install -e ".[dev]"
python -m pytest -m "not gui"   # headless
DTV_REQUIRE_GUI=1 xvfb-run -a python -m pytest -m gui
ruff check core ui tests main.py
```

GitHub Actions runs the headless suite and ruff on Python 3.10-3.12, plus the GUI tests under Xvfb with `DTV_REQUIRE_GUI=1` so they cannot silently skip.

## Limitations

- Desktop only: the editor is a Tkinter application and needs a display. There is no web or command-line editing interface.
- One graph at a time: the editor works on a single dialogue file, with no project or multi-file management.
- Plain branching only: nodes carry speaker, text, and choices. There are no conditions, variables, flags, or scripting hooks, and no export format for a specific game engine.
- Validation covers structure only (broken links, unreachable nodes, dead ends, empty speaker/text, duplicate choices, self-loops). It does not check writing quality.
- Running two editors at once is not coordinated: the second may offer to recover the first one's live draft.
- Autosave runs on a timer, so very recent input can be lost in a crash.
- Performance with very large graphs has not been measured; every edit redraws the whole canvas.

## Related projects

This editor is one of a small set of dialogue tools:

- [Dialogue QA Evaluator](https://github.com/CD-Portfolio/dialogue-qa-evaluator) - quality checks for dialogue data
- [Dialogue Localisation Tool](https://github.com/CD-Portfolio/Dialogue-Localisation-Tool) - localisation support for dialogue content

## License

MIT License. See [LICENSE](LICENSE).
