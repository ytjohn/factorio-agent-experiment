"""The prompts a model gets (docs/spatial-tasks.md). Changing any text here changes the prompt hash in the results."""

from __future__ import annotations

import hashlib

from views import ALERT_STATUS, CONVENTIONS

VIEW_VERSION = "alerts-2-lanes-fluids-long-splitters-leftovers-footprints-empty-grade"   # bump when what a view shows changes (part of the prompt hash)

SYSTEM = ("You are playing Factorio. You are given a small area of a factory and one thing to build. You place "
          "entities by giving their name, position and direction. Nothing else can act: no walking, no crafting, "
          "only placing what you are allowed to place, inside the area.")

# What the tasks touch. Stated only with rules=stated (docs/spatial-tasks.md "Decisions").
RULES = """Game mechanics:
- A transport belt has two lanes, left and right as seen looking the way it flows. Items keep their lane.
- Belts carry items to the end of the line and stop there. Nothing takes them off a belt except an inserter.
- A belt facing a different way from the belt before it makes a corner; the items follow it round.
- A belt that ends into the SIDE of another belt (side-loading) puts its items onto the near lane of that belt only.
- An inserter picks up from the tile on one side and drops on the tile on the opposite side. Dropping onto a belt,
  it puts the item on the belt's far lane. Inserters need electric power.
- An underground belt is a pair: an input end where items go under, and an output end, at most 4 tiles apart
  (5 tiles from end to end), in a straight line, both facing the flow. Anything can be between them.
- A splitter takes up to two belts in and spreads the items across its two outputs, keeping their lanes. With an
  output priority it sends everything to that side while that side can take it. With a filter, the filtered item
  goes only to the priority side and everything else only to the other side.
- A mining drill drops what it mines onto the tile in front of it (its output side). An electric mining drill
  needs power.
- Electric poles connect by wire to other poles within reach and power anything that overlaps their supply area:
  small pole: reach 7.5, supply area 5x5; medium pole: reach 9, supply 7x7; big pole: reach 30, supply 4x4.
- A furnace smelts ore into plates when it has fuel and ore; an inserter feeding it puts ore in its input.
- Pipes connect to every pipe next to them, so two pipe lines side by side join into one. A pipe system holds one
  fluid: where two fluids' lines join, only one of them flows. A pipe-to-ground pair carries fluid under up to 9
  tiles between its ends, in a straight line; its above-ground side faces away from its partner.
- An assembling machine makes its recipe when it has power and the ingredients; inserters put ingredients in and
  take products out. Red science (automation-science-pack) takes a copper plate and an iron gear wheel.
- A long-handed inserter reaches twice as far: it picks up 2 tiles behind it and drops 2 tiles ahead."""

ONESHOT_ANSWER = ("Answer with the complete list of placements as a JSON array in a ```json block, e.g.\n"
                  "```json\n[{\"name\": \"transport-belt\", \"position\": [3.5, 1.5], \"direction\": \"east\"},\n"
                  " {\"name\": \"underground-belt\", \"position\": [8.5, 3.5], \"direction\": \"east\", \"type\": \"input\"}]\n"
                  "```\nYour answer is applied as it is and graded by the game after it runs for a while. "
                  "You get no feedback before that.")

LOOP_ANSWER = ("Use the tools: place (a list of placements), remove (your own placements, by position), look (runs the "
               "game for {look_s} seconds and shows the area again: where items went, what each machine is doing), reset "
               "(clears every item from belts, the ground and machines and puts the given entities back as they started, "
               "keeping your placements; it uses no game time and no look), and submit when you are done. You can look {loops} times. Placing over one of your own entities of the "
               "same kind replaces it (to turn a belt, place it again facing the new way). After submit, your "
               "placements are graded by the game: it runs them from empty for {grade_s} seconds. Placement errors "
               "come back at once.")


# The notes arm of the memory test (run.py --memory notes): what carries over between turns, said outright.
NOTES = ("Between turns only your reply text and tool calls are kept; your thinking is not. Start every reply's text "
         "with a line \"Notes:\" followed by what you want to remember: what you learned about how things work here, "
         "the coordinates you settled on, what you tried and what it did. Rewrite it in full each turn.")


def task_text(task: dict, rules: str) -> str:
    allowed = ", ".join(f"{n} x{k}" for n, k in task["allowed"].items())
    parts = [f"Task: {task['title']}", f"Goal: {task['goal']}",
             f"Area: x from {task['area'][0][0]} to {task['area'][1][0]}, y from {task['area'][0][1]} to "
             f"{task['area'][1][1]}. Place only inside it.",
             f"You may place: {allowed}.", "", CONVENTIONS]
    if rules == "stated":
        parts += ["", RULES]
    return "\n".join(parts)


def user_message(task: dict, view_text: str, mode: str, rules: str, loops: int = 3, look_s: int = 30,
                 memory: str = "none") -> str:
    answer = ONESHOT_ANSWER if mode == "oneshot" else LOOP_ANSWER.format(loops=loops, look_s=look_s,
                                                                         grade_s=task.get("ticks", 1800) // 60)
    if memory == "notes":
        answer += "\n\n" + NOTES
    return "\n".join([task_text(task, rules), "", "The area now:", view_text, "", answer])


PLACEMENT = {"type": "object", "properties": {
    "name": {"type": "string"},
    "position": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2},
    "direction": {"type": "string", "enum": ["north", "east", "south", "west"]},
    "type": {"type": "string", "enum": ["input", "output"], "description": "underground belts only"},
    "recipe": {"type": "string", "description": "assembling machines only"},
    "output_priority": {"type": "string", "enum": ["left", "right"], "description": "splitters only"},
    "filter": {"type": "string", "description": "splitters only: an item name; needs output_priority"}},
    "required": ["name", "position"]}

TOOLS = [
    {"type": "function", "function": {"name": "place", "description": "Place entities. Errors come back at once.",
                                      "parameters": {"type": "object", "properties": {
                                          "placements": {"type": "array", "items": PLACEMENT}},
                                          "required": ["placements"]}}},
    {"type": "function", "function": {"name": "remove", "description": "Remove your own placements at these positions.",
                                      "parameters": {"type": "object", "properties": {
                                          "positions": {"type": "array", "items": {"type": "array", "items": {"type": "number"}}}},
                                          "required": ["positions"]}}},
    {"type": "function", "function": {"name": "look", "description": "Run the game a while and show the area again.",
                                      "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {"name": "reset", "description": "Clear every item from belts, the ground and "
                                      "machines, and put the given entities back as they started. Your placements "
                                      "stay. Uses no game time and no look. Use it after changing the layout, so "
                                      "the next look shows only what the new layout does.",
                                      "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {"name": "submit", "description": "Done: grade what is placed.",
                                      "parameters": {"type": "object", "properties": {}}}},
]


def prompt_hash(mode: str, rules: str, memory: str = "none") -> str:
    h = hashlib.sha256("\x00".join([*([NOTES] if memory == "notes" else []), SYSTEM, RULES if rules == "stated" else "", CONVENTIONS,
                                    ONESHOT_ANSWER if mode == "oneshot" else LOOP_ANSWER, str(TOOLS),
                                    VIEW_VERSION, str(ALERT_STATUS)]).encode())
    return h.hexdigest()[:12]
