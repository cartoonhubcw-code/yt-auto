"""Content brief: asks you what to make, then creates the my_content/ file(s) the daily bot picks up.

    python brief.py                 # asks questions in the terminal
    python brief.py --from-env      # used by the GitHub workflow form
                                    # (BRIEF_NICHE, BRIEF_MAIN, BRIEF_SUB, BRIEF_CATEGORY, BRIEF_TYPE, BRIEF_MODE, BRIEF_NOTES, PLAN_ONLY)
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


def write(main, sub, category, vtype, mode, notes="", niche_name="", domain="", plan_only=False):
    """Creates my_content/<name>.txt (two files for vtype 'all'). Returns the paths."""
    DIR.mkdir(exist_ok=True)
    plan = [("long", "long"), ("short", "short+reel")] if vtype == "all" else [("", vtype)]
    paths = []
    for suffix, vt in plan:
        if not notes.strip() and mode != "notes":
            mode = "notes"                                   # nothing to polish: the bot writes it
        name = _slug(f"{niche_name}_{domain}_{main}_{sub}") + (f"_{suffix}" if suffix else "")
        p = DIR / f"{name}.txt"
        i = 2
        while p.exists():
            p = DIR / f"{name}_{i}.txt"
            i += 1
        head = [
            f"niche: {niche_name}",
            f"domain: {domain}",
            f"main_topic: {main}",
            f"sub_topic: {sub}",
            f"category: {category}",
            f"video_type: {vt}",
            f"mode: {mode}",
            f"plan_only: {'true' if plan_only else 'false'}",
            "---",
        ]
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
    niche_name = input("\n0. Niche / Category (e.g. Mythology, Cars, Finance, Tech, or ramayana): ").strip()
    main = input("1. Main topic (e.g. Shiva, Turbochargers, Hanuman; Enter to auto-pick from trends): ").strip()
    sub = input("2. Sub topic (Enter to let the bot choose from trends): ").strip()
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
    plan_ans = input("\n7. Plan only first? (y/N): ").strip().lower() in ("y", "yes")
    for p in write(main, sub, cat, vtype, mode, notes, niche_name=niche_name, plan_only=plan_ans):
        print(f"\nCreated {p}. The next run will use it (commit and push it, or run the workflow).")


def from_env():
    g = lambda k: os.environ.get(k, "").strip()  # noqa: E731
    niche_name = g("BRIEF_NICHE")
    domain = g("BRIEF_DOMAIN")
    main = g("BRIEF_MAIN")
    sub = g("BRIEF_SUB")
    notes = g("BRIEF_NOTES")
    if not (niche_name or domain or main or sub or notes):
        print("[brief] no niche, domain or topic given - nothing to do")
        return
    cat = g("BRIEF_CATEGORY") or "story"
    cat = next((k for k, lab in CATEGORIES if cat in (k, lab, lab.split(" (")[0])), "story")
    vt = g("BRIEF_TYPE") or "short"
    vt = next((k for k, lab in TYPES if vt in (k, lab)), "short")
    md = g("BRIEF_MODE") or "notes"
    md = next((k for k, lab in MODES if md in (k, lab, lab.split(" (")[0])), "notes")
    plan_only = g("PLAN_ONLY").lower() in ("1", "true", "yes")
    for p in write(main, sub, cat, vt, md, notes, niche_name=niche_name, domain=domain, plan_only=plan_only):
        print(f"[brief] created {p.name}: {p.read_text(encoding='utf-8').splitlines()[:8]}")


if __name__ == "__main__":
    from_env() if "--from-env" in sys.argv else interactive()
