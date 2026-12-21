"""Prompt sets and "this picture's prompt only" metadata.

Cast Prompt Sets cuts one text into pictures (at `===` lines) and each
picture into a scene and box captions (at `---` lines). Save Image can then
keep only the run's own prompt in each file, so dragging a picture back into
ComfyUI brings back the prompt that made it, not the whole list.

Plain Python with no ComfyUI imports, so the tests run it alone.
"""

from __future__ import annotations

import copy
import re

SET_PARTS = 4  # the scene and three boxes
_NEXT_PICTURE = re.compile(r"^\s*={3,}\s*$", re.MULTILINE)
_NEXT_PART = re.compile(r"^\s*-{3,}\s*$", re.MULTILINE)


def split_sets(text):
    """[[scene, box 1, box 2, box 3], ...]: one list per picture, empty strings for parts left out."""
    text = str(text or "").replace("\r\n", "\n").replace("\r", "\n")
    sets = []
    for block in _NEXT_PICTURE.split(text):
        if not block.strip():
            continue
        parts = [part.strip() for part in _NEXT_PART.split(block)]
        while parts and not parts[-1]:
            parts.pop()
        if len(parts) > SET_PARTS:
            raise ValueError(
                "A picture in Cast Prompt Sets has {} parts; the most is {} (the scene and three boxes):\n{}".format(
                    len(parts), SET_PARTS, block.strip()[:200]))
        sets.append(parts + [""] * (SET_PARTS - len(parts)))
    return sets


def join_set(parts):
    parts = list(parts)
    while parts and not parts[-1]:
        parts.pop()
    return "\n---\n".join(parts)


# -- trimming a saved file's metadata to one run

def _one_text_lines(inputs, number, split_items, read_file=None):
    text = inputs.get("text")
    chosen = inputs.get("file")
    if isinstance(chosen, str) and chosen and chosen != "none":
        if read_file is None:
            return None
        text = read_file(chosen)
    if not isinstance(text, str):
        return None
    items = split_items(text, inputs.get("split", "each line"), inputs.get("remove_numbering", True), inputs.get("limit", 0))
    if not items:
        return None
    return items[(number - 1) % len(items)]


def _one_set(inputs, number, read_file=None):
    text = inputs.get("text")
    picked = inputs.get("file")
    if isinstance(picked, str) and picked and picked != "none":
        if read_file is None:
            return None
        text = read_file(picked)
    if not isinstance(text, str):
        return None
    try:
        sets = split_sets(text)
    except ValueError:
        return None
    if not sets:
        return None
    return join_set(sets[(number - 1) % len(sets)])


# class type -> (the text input, the widget values to write once trimmed)
# Where the file choice sits in a list node's saved widget values.
FILE_POSITION = {"AUSBOSS_NODES_CastPromptSets": 1, "AUSBOSS_NODES_TextLines": 4}

TRIMMABLE = {
    "AUSBOSS_NODES_TextLines": "text",
    "AUSBOSS_NODES_CastPromptSets": "text",
}


def _node_in(workflow, node_id):
    """A node of a saved workflow by its run id; "70:93" is node 93 inside the subgraph that node 70 uses."""
    chain = []
    nodes = workflow.get("nodes") or []
    parts = str(node_id).split(":")
    for depth, part in enumerate(parts):
        node = next((n for n in nodes if str(n.get("id")) == part), None)
        if node is None:
            return []
        definition = None
        if depth < len(parts) - 1:
            graphs = (workflow.get("definitions") or {}).get("subgraphs") or []
            definition = next((g for g in graphs if g.get("id") == node.get("type")), None)
            if definition is None:
                return []
            nodes = definition.get("nodes") or []
        chain.append((node, definition))
    return chain


def _write_widget(node, name, value, position=0):
    """Writes a widget value in both saved copies. `position` is where it sits when only the list is saved."""
    named = node.get("widgets_values_named")
    values = node.get("widgets_values")
    if isinstance(named, dict) and name in named:
        position = list(named).index(name)
        named[name] = value
        if isinstance(values, list) and position < len(values):
            values[position] = value
    elif isinstance(values, list) and position is not None and position < len(values):
        values[position] = value  # text is the first widget of both trimmable nodes


def _write_promoted(chain, name, value, position=0):
    """A subgraph can show the inner widget on its own face; the outer value wins on load, so trim that too."""
    for depth in range(len(chain) - 2, -1, -1):
        outer, definition = chain[depth]
        inner = chain[depth + 1][0]
        inputs = definition.get("inputs") or []
        links = {link.get("id"): link for link in (definition.get("links") or []) if isinstance(link, dict)}
        promoted = None
        for slot in inner.get("inputs") or []:
            if slot.get("name") != name or slot.get("link") is None:
                continue
            link = links.get(slot["link"])
            if link and link.get("origin_id") == -10 and 0 <= link.get("origin_slot", -1) < len(inputs):
                promoted = inputs[link["origin_slot"]].get("name")
        if promoted is None:
            return
        _write_widget(outer, promoted, value, position)
        name = promoted


def own_prompt(prompt, workflow, save_id, number, split_items, read_file=None):
    """Copies of (prompt, workflow) where the list that feeds `save_id`'s number holds only run `number`.

    The list is the node wired to the number, or, when the number comes
    through other nodes first, the list found upstream of them; failing that,
    every list in the run. Only a list whose text is typed on it, or read from
    a file with `read_file`, can be trimmed; one fed by a wire is left whole. A
    set read from a file is written into the text box and the file choice
    cleared, so the saved workflow holds the prompt itself.
    """
    prompt = copy.deepcopy(prompt) if isinstance(prompt, dict) else prompt
    workflow = copy.deepcopy(workflow) if isinstance(workflow, dict) else workflow
    if not isinstance(prompt, dict):
        return prompt, workflow
    link = ((prompt.get(str(save_id)) or {}).get("inputs") or {}).get("prompt_number")
    if not (isinstance(link, list) and link):
        return prompt, workflow
    for source_id in _lists_for(prompt, str(link[0])):
        _trim(prompt, workflow, source_id, int(number), split_items, read_file)
    return prompt, workflow


def _lists_for(prompt, start):
    """The list nodes a number wired from `start` belongs to: `start` itself, the nearest upstream, or all."""
    seen, queue = set(), [start]
    while queue:
        found = []
        for node_id in queue:
            if node_id in seen:
                continue
            seen.add(node_id)
            if (prompt.get(node_id) or {}).get("class_type") in TRIMMABLE:
                found.append(node_id)
        if found:
            return found
        queue = [str(value[0]) for node_id in queue for value in ((prompt.get(node_id) or {}).get("inputs") or {}).values()
                 if isinstance(value, list) and len(value) == 2 and str(value[0]) not in seen]
    return [node_id for node_id, node in prompt.items() if isinstance(node, dict) and node.get("class_type") in TRIMMABLE]


def _trim(prompt, workflow, source_id, number, split_items, read_file):
    source = prompt.get(source_id) or {}
    field = TRIMMABLE.get(source.get("class_type"))
    inputs = source.get("inputs") or {}
    if field is None or not isinstance(inputs.get(field), str):
        return
    from_file = isinstance(inputs.get("file"), str) and inputs.get("file") not in ("", "none")
    if source["class_type"] == "AUSBOSS_NODES_CastPromptSets":
        text = _one_set(inputs, number, read_file)
    else:
        text = _one_text_lines(inputs, number, split_items, read_file)
    if text is None:
        return
    if from_file:
        inputs["file"] = "none"
    inputs[field] = text
    if source["class_type"] == "AUSBOSS_NODES_TextLines":
        inputs["limit"] = 0
    if isinstance(workflow, dict):
        chain = _node_in(workflow, source_id) or _node_in(workflow, source_id.split(":")[-1])
        if chain:
            _write_widget(chain[-1][0], field, text)
            _write_promoted(chain, field, text)
            if from_file:
                _write_widget(chain[-1][0], "file", "none", position=FILE_POSITION[source["class_type"]])
                _write_promoted(chain, "file", "none", position=None)
