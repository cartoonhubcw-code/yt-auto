# Full setup (do these once, about 15 minutes)

## What you have
ONE repo (yt-auto) with two bots that run by themselves every day:
1. LIBRARY BOT (workflow "library-bot", 02:00 India time): watches trending YouTube Shorts, learns how they
   show ideas with pictures, draws the objects they use (apple, tree, battery...) and saves them to
   yt-auto/library/library.json. Missing objects: simple drawing -> detailed drawing -> free Pexels photo.
2. VIDEO BOT (workflow "daily-video", 12:00 India time): learns the editing pace of trending Shorts,
   writes the script + a storyboard for every scene, then plays the storyboard with the library objects.
   Every action happens on the exact spoken word, so the picture moves in sync with the voice.

## Step 1 - free keys (secrets)
Repo -> Settings -> Secrets and variables -> Actions. You need all of these:
GEMINI_API_KEY, PEXELS_API_KEY, YT_CLIENT_ID, YT_CLIENT_SECRET, YT_REFRESH_TOKEN (you already have these)
YOUTUBE_API_KEY  (NEW, free): console.cloud.google.com -> create/select project -> APIs & Services ->
  Library -> "YouTube Data API v3" -> Enable -> Credentials -> Create credentials -> API key -> copy it.

## Step 2 - upload files (GitHub -> Add file -> Upload files; drag the folders)
Unzip this package. Drag these into the repo root, keeping folders:
- yt-auto/   (all files + the library/ folder inside it)
- .github/   (workflows/daily.yml and workflows/library.yml)
Say yes to overwrite. Do NOT upload topics.csv / history.json (not in the package, yours are kept).
Then delete leftovers: files named like "video (1).py", "daily (1).yml", and anything duplicated inside yt-auto/.

## Step 3 - first runs
1. Actions -> library-bot -> Run workflow. Wait ~5-10 min. Check that yt-auto/library/library.json now exists
   and the log has lines starting "[library]" (e.g. "drew apple", "library now has N objects").
2. Actions -> daily-video -> Run workflow (takes up to ~60-90 min the first time). Check the log for:
   [style] ...   [trend] ...   [story] scene N: fall(a) on 'falls' at 3.92s   [blender] ...
3. Copy the log lines (or any red error) to me and I will fix anything the real run reveals.

## Missing objects while a video is being made (automatic)
If the storyboard needs an object that is not in the library yet, the video bot activates the library bot
right then, in the same run: it tries a drawing, a detailed drawing, a free Pexels photo, then simpler
alternative words, for up to ~5 minutes (config.ON_DEMAND_BUDGET_S). If it gets the object, THIS video uses it.
If not, the video carries on as usual with a labelled badge, and the video bot starts the "library-bot" workflow
(with the object names) which keeps trying until it gets them (also retried every night, up to 12 times).
This needs the "actions: write" permission already set in daily.yml; no extra secret.

## After that
Nothing. Both workflows run daily. The library grows every night; objects the video bot needed but did not have
are queued in library/wanted.json and drawn the next night (until then they show as clean labelled badges).

## Where to change things (yt-auto/config.py)
STORY_VISUALS = True   (False = old template visuals only)   NICHE = "science and technology" (what trending Shorts to learn from)

## Honest limits
- All free. Gemini free-tier limits apply; if a call fails, the run keeps going with what it has.
- Not testable by me: real Gemini storyboards/drawings, YouTube API, Pexels, edge-tts word times, Blender.
  Everything else (engine, sync logic, layout, full dry-run build) was tested.
- Visuals are clean flat 2D icons/photos, not film-quality 3D. Hard objects may become photo cards.
- Instagram Reels cannot be learned automatically (no official way). YouTube Shorts can.
