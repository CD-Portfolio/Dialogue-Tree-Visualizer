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

- Search window (Ctrl+F) matching node ID, speaker, or dialogue text
- Double-click or Enter on a search result to jump the view to that node

### Validation

The validate action reports three kinds of structural problems:

- Broken links: a choice whose `next_node_id` does not exist in the graph
- Unreachable nodes: nodes that cannot be reached from the start node
- Dead ends: nodes with no choices

Broken-link and unreachable nodes are highlighted on the canvas, and the report can jump to the first error. Note that a deliberate ending also has no choices, so intentional endings appear in the dead-end list.

### History

- Undo (Ctrl+Z) and redo (Ctrl+Y)
- Snapshot-based history covering node data, start node, and positions, keeping up to 60 undo states

### Data management

- Open and save dialogue graphs as JSON from the editor
- Saved files include node positions, so the layout is restored on reopen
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

Start the graphical editor:

```bash
python ui/main_window.py
```

On startup the editor looks for `ui/data/demo_dialogue.json`. If that file is missing or empty, it opens with a small built-in demo dialogue instead. Use the "open json" and "save json" buttons in the side panel to load and save your own files.

There is also a small console entry point that prints a dialogue tree as text:

```bash
python main.py
```

It reads `data/example_dialogue.json` if that file exists, and otherwise prints an empty dialogue. Note that neither data file is currently included in the repository, so the editor's built-in demo and the example below are the quickest way to see the format.

## Example JSON

This example matches the format loaded by `core/dialogue_tree.py` (`load_dialogue_from_json`) and also opens in the graphical editor:

```json
{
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

- `title` is the name of the dialogue, and `start_node_id` must match the `node_id` of one of the nodes.
- Each node needs `node_id`, `speaker`, `text`, and `choices`. The core loader reads these keys directly, so a missing key raises an error.
- Each choice needs `text` (the label shown to the player) and `next_node_id` (the node it leads to).
- An empty `choices` list marks the end of a branch.
- The graphical editor additionally saves a `positions` object with canvas coordinates per node, and writes the node identifier as `id` instead of `node_id`. The editor's own loader accepts both `id` and `node_id`, but the core loader expects `node_id` (see Limitations).

## Architecture

```text
Dialogue-Tree-Visualizer/
  core/
    dialogue_tree.py   # DialogueNode, DialogueTree, and the JSON loader
  ui/
    main_window.py     # Tkinter editor: canvas, side panel, search, validation
  main.py              # console entry point that prints a tree as text
  requirements.txt     # notes only: Python 3.10+, Tkinter, no dependencies
  main.spec            # PyInstaller spec for main.py
  main_window.spec     # PyInstaller spec for the editor
  LICENSE
```

- `core/dialogue_tree.py` is the small data model: a `DialogueNode` (ID, speaker, text, list of choices), a `DialogueTree` (title, nodes, start node), and `load_dialogue_from_json`, which builds a tree from the JSON format above.
- `ui/main_window.py` is the editor. It is currently self-contained: it defines its own copy of the node and tree classes, loads and saves JSON (including canvas positions), renders nodes and edges on a Tkinter canvas, and implements editing, search, validation, and undo/redo.
- `main.py` uses the core model to print a dialogue file to the console in readable form.

## Testing status

There are no automated tests in this repository yet: there is no `tests/` folder and no test runner configuration. So far the project has been verified manually through the editor (creating, editing, connecting, validating, saving, and reopening graphs).

As a basic sanity check, all three Python modules (`main.py`, `core/dialogue_tree.py`, `ui/main_window.py`) pass a syntax check, the example JSON above loads successfully through `load_dialogue_from_json` in `core/dialogue_tree.py`, and `python main.py` runs and exits cleanly when no example data file is present. The graphical interface itself needs a display, so it is checked manually rather than in a headless environment.

Adding automated tests, starting with the JSON loader and the validation rules, is a natural next step.

## Limitations

- Desktop only: the editor is a Tkinter application and needs a display. There is no web or command-line editing interface.
- One graph at a time: the editor works on a single dialogue file, with no project or multi-file management and no autosave.
- Plain branching only: nodes carry speaker, text, and choices. There are no conditions, variables, flags, or scripting hooks, and no export format for a specific game engine.
- Validation covers structure only (broken links, unreachable nodes, dead ends). It does not check writing quality, duplicate node IDs in a hand-written file, or whether an ending was intentional.
- The core model and the editor each define their own node and tree classes, and their JSON dialects differ slightly: the editor saves the node identifier as `id` plus a `positions` object, while the core loader expects `node_id`. A file saved by the editor therefore does not load through `core/dialogue_tree.py` without renaming `id` to `node_id`. Unifying the two models is known cleanup work.
- The core loader is strict: missing keys in the JSON raise an error instead of falling back to defaults. The editor's loader is more forgiving and reports an empty or invalid file in the status bar.
- No example data files are shipped yet, even though `main.py` and the editor look for them at fixed paths (see Running). The editor falls back to a built-in demo.
- Performance with very large graphs has not been measured; every edit redraws the whole canvas.

## Related projects

This editor is one of a small set of dialogue tools:

- [Dialogue QA Evaluator](https://github.com/CD-Portfolio/dialogue-qa-evaluator) - quality checks for dialogue data
- [Dialogue Localisation Tool](https://github.com/CD-Portfolio/Dialogue-Localisation-Tool) - localisation support for dialogue content

## License

MIT License. See [LICENSE](LICENSE).
