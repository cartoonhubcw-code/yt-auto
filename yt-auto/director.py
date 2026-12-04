"""Director: writes a rich, motion-filled storyboard for every scene, then checks it and retries thin ones.

The script writer only writes narration; this separate step (a focused prompt, small batches) gives much better
storyboards than asking for them inside the script prompt. Never fails the video: if a scene's storyboard cannot be
made, that scene keeps its template visual.
"""
import json
import re

import llm
import scene_engine
import trend_recipe

BATCH = 5
MOTION_MIN = 2


def _norm(w):
    return re.sub(r"[^\w]", "", str(w).lower(), flags=re.U)


def thin(story, narration):
    """Why a storyboard is too weak (None if it is good enough)."""
    if not isinstance(story, dict):
        return "no storyboard"
    objs = [o for o in (story.get("objects") or []) if isinstance(o, dict)]
    acts = [a for a in (story.get("actions") or []) if isinstance(a, dict)]
    if len(objs) < 3:
        return "needs at least 3 related objects"
    moves = [a for a in acts if str(a.get("do", "")).lower() != "appear"]
    if len(moves) < MOTION_MIN + 1:
        return "needs at least 3 motion actions besides appear (move, flow, connect, grow, highlight, flatten, fall...)"
    words = {_norm(w) for w in narration.split()}
    bad = [a for a in acts if _norm(a.get("word")) not in words]
    if len(bad) > 0.3 * max(1, len(acts)):
        return "every action's word must be an exact word from the narration"
    ids = {str(o.get("id")) for o in objs}
    if any(str(a.get("id")) not in ids for a in acts):
        return "actions must use object ids that exist"
    return None


def _ask(items, portrait, feedback=None):
    """items: [(scene_index, narration)] -> {index: story}"""
    lines = "\n".join(f'scene {i}: "{n}"' for i, n in items)
    fb = ""
    if feedback:
        fb = "\nYour previous storyboards were too weak:\n" + "\n".join(f"- scene {i}: {r}" for i, r in feedback.items()) + "\nFix these.\n"
    prompt = f"""You are the motion director of an explainer {'Short (vertical)' if portrait else 'video'}.
{scene_engine.story_prompt()}
{trend_recipe.director_block(portrait)}
{'IMPORTANT: the picture area of this vertical video is tall and narrow: lay objects out top to bottom (or in two columns), keep x between 0.2 and 0.8, and keep objects well apart so links between them are visible.' if portrait else 'The picture area is wide: lay objects out left to right with clear gaps.'}

Write one storyboard for EACH scene below (the narration may be Hinglish; keep the words exactly as written).
{lines}
{fb}
Return ONLY JSON: {{"scenes":[{{"i": <scene number>, "story": {{...}}}}, ...]}}"""
    d = llm.generate_json(prompt, validate=lambda x: x["scenes"])
    return {int(s["i"]): s["story"] for s in d["scenes"] if isinstance(s, dict) and "i" in s and "story" in s}


def direct(script, portrait):
    """Adds scene['story'] to every scene of the script (in place) and returns it."""
    scenes = script["scenes"]
    try:
        todo = [(i, s["narration"]) for i, s in enumerate(scenes)]
        feedback = None
        for rnd in range(2):                                  # round 2 retries only the thin scenes
            got = {}
            for k in range(0, len(todo), BATCH):
                try:
                    got.update(_ask(todo[k:k + BATCH], portrait, feedback))
                except Exception as e:  # noqa: BLE001
                    print(f"[director] batch failed: {str(e)[:160]}")
            weak = {}
            for i, narr in todo:
                st = got.get(i)
                why = thin(st, narr)
                if st is not None and (why is None or rnd == 1 or "story" not in scenes[i]):
                    scenes[i]["story"] = st
                if why:
                    weak[i] = why
            todo = [(i, n) for i, n in todo if i in weak]
            feedback = weak
            if not todo:
                break
            print(f"[director] round {rnd + 1}: {len(todo)} scene(s) too thin, asking again")
        for i, s in enumerate(scenes):
            st = s.get("story") or {}
            print(f"[director] scene {i}: {len(st.get('objects') or [])} objects, {len(st.get('actions') or [])} actions"
                  + ("  (weak)" if i in feedback else ""))
    except Exception as e:  # noqa: BLE001
        print(f"[director] failed ({str(e)[:160]}) - scenes keep their template visuals")
    return script
