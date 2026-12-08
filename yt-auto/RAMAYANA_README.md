# Ramayana mode

`config.py` ends with `CONTENT_MODE = "ramayana"`. Set it to `"tech"` to get the old cars/gaming channel back (nothing else was removed).

## What changed
| Area | File | What |
|---|---|---|
| Cast | `library/ramayana_seed.py` | Ram, Sita, Lakshman, Hanuman, Ravana (10 heads), Jatayu, sage + Lanka, Ayodhya, hut, forest, boat, bow, arrow, golden deer, gada, ring, Sanjeevani mountain, throne, diya, lotus, star. Always wins over learned look-alikes (your library had a computer "ram"). |
| Look | `animations.py` | `VISUAL_STYLE = "ramayana"`: maroon night sky, stars, warm glow, vignette |
| Captions | `video.py`, `config.py` | storybook serif, spoken word lit in teal (`CAPTION_FONT`, `CAPTION_ACTIVE`) |
| Story | `ramayana_prompts.py`, `script_gen.py`, `scene_engine.py` | respectful Valmiki-faithful storytelling prompts; the director is taught to act scenes out with the cast |
| Voice | `config.py`, `tts.py`, `main.py` | male Hindi voice, slower pace, pitch -4 Hz, warm EQ + light room (`VOICE_FX`) |
| Length | `config.py` | Shorts 14 scenes / ~190 words (the references run 80-106 s) |
| Topics | `topics.csv`, `short_topics.csv` | 40 long + 74 short Ramayana topics, incl. relatable "POV / lessons" angles |
| Instagram | `viral_trends.py`, `instagram_ideas.txt`, `daily.yml` | see below |
| Subjects | `focus.py`, `topics_<subject>.csv` | Ramayana, Hanuman, Angad (+ Ravana, Sita, Lakshman) |
| Facts | `research.py` | Wikipedia reference text goes into every script prompt |
| Speed | `main.py` | scripts and renders run in parallel; `TEST_MODE` renders only 3 scenes (`TEST_SCENES`) |

## Language
`LANGUAGE = "Hinglish"` (Hindi male voice, like reference 1) or `"English"` (Kokoro male voice, like reference 2).

## Voice honesty
The voice is edge-tts / Kokoro tuned toward the references (median pitch about 100-115 Hz, calm pace, wide dramatic swings on the hook and the last line). It is close in tone, not an exact copy of the original narrator.

## Instagram access (official, free)
Instagram has no public "trending" list and scraping it breaks its terms, so there are two legitimate inputs. Use either or both:

**A. Hashtag Search (automatic).**
1. Convert your Instagram account to **Business or Creator** and link it to a **Facebook Page**.
2. Create an app at developers.facebook.com, add **Instagram Graph API**, request `instagram_basic` and **Instagram Public Content Access**.
3. Generate a user access token (Graph API Explorer) and exchange it for a **long-lived token** (about 60 days; renew it).
4. Find your **Instagram business account id** (`GET /me/accounts` then `GET /{page-id}?fields=instagram_business_account`).
5. In GitHub: Settings > Secrets > Actions, add `IG_USER_ID` and `IG_ACCESS_TOKEN`.
The bot reads top posts of the hashtags in `config.IG_HASHTAGS` (captions and counts only) every 3 days; Meta allows 30 hashtags per 7 days.

**B. Paste ideas (no setup).** Put reel captions, hashtags or ideas, one per line, in `instagram_ideas.txt`.

The LLM turns what it finds into new, original topics (never copies captions) and appends them to the topic CSVs. This module has not been tested against the live Graph API; only against mocked responses.


## Subjects (focus)
`CONTENT_FOCUS = "auto"` rotates through `FOCI_ENABLED = ["ramayana", "hanuman", "angad"]` by calendar day; the Short always differs from the long video. Use `"hanuman"` for one subject, or a list. For one manual run use the workflow input **focus**. Ravana, Sita and Lakshman are ready too; add them to `FOCI_ENABLED`. New subject: copy an entry in `focus.py`.

## Research pipeline (per subject)
1. `viral_trends.py` (daily, free): YouTube Shorts growing fastest + Instagram top hashtag posts + `instagram_ideas.txt` -> new original topics in that subject's CSVs. Needs `YOUTUBE_API_KEY` (you have it) and optionally `IG_USER_ID` / `IG_ACCESS_TOKEN`.
2. `research.py`: before each script, public reference text (Wikipedia) is fetched and given to the writer; tradition differences are labelled ("Ramcharitmanas", "kuch kathaon mein").
3. `trend_learner.py`: Gemini watches one trending Short per subject of today and stores pacing, zoom and caption style; `library/learner.py` learns how trending Shorts stage ideas. Only Ramayana references and Ramayana trends steer the look (`STYLE_ONLY_RAMAYANA`). Your two reference videos are already stored as profiles `ramayana_ref_shani` and `ramayana_ref_urmila`.
Limit: Instagram's API gives no video, so Instagram teaches topics and angles only; its visuals come from your reference reels (`python style_analyzer.py reel.mp4 --name ramayana_myreel`) and from YouTube Shorts.


## Write your own content (`my_content/`)
1. Copy `my_content/_example.txt`, rename it (no leading underscore, e.g. `angad_pair.txt`), edit the header and write your text. One file = one video. Blank lines separate scenes (or just write sentences).
2. Header: `title`, `kind` (short | long), `focus` (angad, hanuman, ...), `mode`:
   - `exact`: your words stay exactly; the bot adds voice text, picture words, description, tags and fact-checks every claim.
   - `polish` (default): keeps your facts, rewrites hook/rhythm/ending to match the viral recipes, then fact-checks.
   - `notes`: your text is rough notes; the bot writes the full script around them using research + viral patterns.
3. Your files are used BEFORE the automatic topics (`MY_CONTENT_FIRST`). After a real upload the file moves to `my_content/done/`.
4. Fact check: claims are compared with the researched reference text. `contradicted` = clearly wrong: the video is not made, the file moves to `my_content/needs_review/` with a report (turn off with `MY_CONTENT_BLOCK_CONTRADICTED = False`). `not_in_sources` (varies by telling) is only reported in Telegram.

## Viral recipes (visuals + animation of trending videos)
`trend_recipe.py` makes Gemini watch the fastest-growing Shorts for today's subjects and stores a GENERIC recipe (hook pattern, beat structure, pacing, look, motion devices, voice feel) in `trend_recipes.json`. The script writer applies the pattern to your topic and the director re-stages it with our own cast. No frames, audio, text or scenes of the source are kept or reused.
For Instagram reels: save a reel yourself, put it in `reference_videos/` (under 18 MB, named `angad_reel1.mp4`), run `python trend_recipe.py --files` on your computer (needs `GEMINI_API_KEY`), and commit only `trend_recipes.json`. The videos are git-ignored. Use reels only for learning the pattern; the bot never republishes them.


## Fully automatic learning (no manual step)
Every daily run, before the video is made:
1. `viral_trends.py` finds viral topics/hooks on YouTube and Instagram for each subject.
2. `trend_recipe.py` finds the fastest-growing YouTube Shorts for each subject of the day (`RECIPE_PER_FOCUS = 2`, refreshed every `RECIPE_REFRESH_DAYS = 2`) and has Gemini analyse their visuals and animation.
3. If `IG_USER_ID` and `IG_ACCESS_TOKEN` are set, it also tries to analyse top Instagram reels via the official Graph API: it downloads only the video URL Meta itself returns, analyses it, stores the generic recipe and deletes the file. Meta often withholds video URLs for hashtag posts; when it does, the log says so and YouTube alone is used.
4. The script writer and the director use the newest recipes for that day's subject. Manual reels in `reference_videos/` are now optional.


## Briefs: main topic, sub topic, category, video type
Three ways to tell the bot what to make (it then fact-checks, researches trends, animates and publishes):
1. **GitHub form:** Actions > daily-video > Run workflow. Fill: main topic, sub topic, category (story, facts, lessons, relatable/POV, character, myth vs truth, Q&A), video type (YouTube Short, Instagram Reel, both, long, or everything), who writes the text (write it for me / polish mine / exact), and optionally your text.
2. **On your computer:** `python brief.py` asks the same questions and creates the file in `my_content/`.
3. **By hand:** copy `my_content/_example.txt`.
Leave main topic empty and the bot picks topics itself. An unknown main topic (e.g. "Kumbhakarna") becomes a new subject automatically. Instagram: see `INSTAGRAM_SETUP.md`.
