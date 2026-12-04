"""Content brief: asks you what to make, then creates the my_content/ file(s) the daily bot picks up.

    python brief.py                 # asks questions in the terminal
    python brief.py --from-env      # used by the GitHub workflow form (BRIEF_MAIN, BRIEF_SUB, BRIEF_CATEGORY, BRIEF_TYPE, BRIEF_MODE, BRIEF_NOTES)

Questions: 1 main topic  2 sub topic  3 category  4 type of video (Shorts / Reels / both / long / all)  5 who writes the text  6 your text (optional)
"""
import os
import re
import sys
from pathlib import Path

DIR = Path(__file__).parent / "my_content"

CATEGORIES = [("story", "Story (a full story with a twist or lesson)"), ("facts", "Surprising facts"),
              ("lessons", "Life lessons"), ("relatable", "Relatable / POV"), ("character", "Character profile"),
              ("myth_vs_truth", "Myth vs truth"), ("qa", "Quick question and answer")]
TYPES = [("short", "YouTube Short"), ("reel", "Instagram Reel"), ("short+reel", "Short + Reel (same video on both)"),
         ("long", "Long YouTube video (about 6 minutes)"), ("all", "Everything: a long video AND a Short + Reel")]
MODES = [("notes", "Write it for me"), ("polish", "Polish my text (keep my facts, make it more viral)"), ("exact", "Use my text exactly (only fact-check it)")]


def _slug(s):
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")[:40] or "video"


def write(main, sub, category, vtype, mode, notes=""):
    """Creates my_content/<name>.txt (two files for vtype 'all'). Returns the paths."""
    DIR.mkdir(exist_ok=True)
    plan = [("long", "long"), ("short", "short+reel")] if vtype == "all" else [("", vtype)]
    paths = []
    for suffix, vt in plan:
        if not notes.strip() and mode != "notes":
            mode = "notes"                                   # nothing to polish: the bot writes it
        name = _slug(f"{main}_{sub}") + (f"_{suffix}" if suffix else "")
        p = DIR / f"{name}.txt"
        i = 2
        while p.exists():
            p = DIR / f"{name}_{i}.txt"
            i += 1
        head = [f"main_topic: {main}", f"sub_topic: {sub}", f"category: {category}", f"video_type: {vt}", f"mode: {mode}", "---"]
        p.write_text("\n".join(head) + "\n" + notes.strip() + "\n", encoding="utf-8")
        paths.append(p)
    return paths


def _choose(question, options, default=1):
    print(f"\n{question}")
    for i, (_, label) in enumerate(options, 1):
        print(f"  {i}. {label}")
    while True:
        a = input(f"Choose 1-{len(options)} [{default}]: ").strip() or str(default)
        if a.isdigit() and 1 <= int(a) <= len(options):
            return options[int(a) - 1][0]


def interactive():
    print("Let's plan your video.")
    main = input("\n1. Main topic (e.g. Ramayana, Hanuman, Angad, or any new topic): ").strip()
    sub = input("2. Sub topic (e.g. 'Sanjeevani mountain'; Enter to let the bot choose): ").strip()
    cat = _choose("3. Category of content:", CATEGORIES)
    vtype = _choose("4. Type of video:", TYPES, default=3)
    mode = _choose("5. Who writes the text?", MODES)
    notes = ""
    if mode != "notes":
        print("\n6. Paste your text (finish with an empty line):")
        lines = []
        while True:
            ln = input()
            if not ln.strip() and lines:
                break
            lines.append(ln)
        notes = "\n".join(lines)
    for p in write(main, sub, cat, vtype, mode, notes):
        print(f"\nCreated {p}. The next run will use it (commit and push it, or run the workflow).")


def from_env():
    g = lambda k: os.environ.get(k, "").strip()  # noqa: E731
    main = g("BRIEF_MAIN")
    if not main:
        print("[brief] no main topic given - nothing to do")
        return
    cat = g("BRIEF_CATEGORY") or "story"
    cat = next((k for k, lab in CATEGORIES if cat in (k, lab, lab.split(" (")[0])), "story")
    vt = g("BRIEF_TYPE") or "short"
    vt = next((k for k, lab in TYPES if vt in (k, lab)), "short")
    md = g("BRIEF_MODE") or "notes"
    md = next((k for k, lab in MODES if md in (k, lab, lab.split(" (")[0])), "notes")
    for p in write(main, g("BRIEF_SUB"), cat, vt, md, g("BRIEF_NOTES")):
        print(f"[brief] created {p.name}: {p.read_text(encoding='utf-8').splitlines()[:5]}")


if __name__ == "__main__":
    from_env() if "--from-env" in sys.argv else interactive()
