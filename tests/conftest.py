import json

import pytest


@pytest.fixture
def legacy():
    """A file exactly as the old editor wrote it: "id" and top-level "positions"."""
    box = {"x1": 10, "y1": 20, "x2": 210, "y2": 128}
    return {
        "title": "Old", "start_node_id": "a", "positions": {"a": box},
        "nodes": [
            {"id": "a", "speaker": "Геральт", "text": "Привет…",
             "choices": [{"text": "Go", "next_node_id": "b"}]},
            {"id": "b", "speaker": "Villager", "text": "Bye", "choices": []},
        ],
    }


@pytest.fixture
def write(tmp_path):
    def _write(data, name="d.json", encoding="utf-8"):
        path = tmp_path / name
        text = data if isinstance(data, str) else json.dumps(data, ensure_ascii=False)
        path.write_text(text, encoding=encoding)
        return path
    return _write
