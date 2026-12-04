"""All the settings you are likely to change live here."""

# ---- What to make each day ----
MAKE_LONG = True                          # the full 16:9 explainer video
MAKE_SHORT = True                         # a separate 9:16 YouTube Short on its OWN topic (short_topics.csv)

# ---- Channel content ----
NICHE = "how cars, video games, 3D graphics (Blender) and gadgets work"          # what your channel is about
AUDIENCE = "Indian teens and young adults who love cars, gaming and tech"            # who you are explaining to
LANGUAGE = "English"                       # script language ("Hinglish" = Hindi voice, "English" = Kokoro af_heart voice)
# Long video: ~150 words per minute of narration.  900 words ~ 6 minutes.
TARGET_WORDS = 900
SCENES = 12                               # number of scenes in the long video

# Short: a complete mini-explainer, 30-45 seconds.  100 words ~ 40 seconds.
SHORT_WORDS = 100
SHORT_SCENES = 5

# ---- Voice (edge-tts, free). List all voices:  edge-tts --list-voices ----
# Free Hindi voices: "hi-IN-SwaraNeural" (female) and "hi-IN-MadhurNeural" (male). Change this ONE line to switch.
VOICE = "en-US-AvaMultilingualNeural"   # edge-tts voice, also the backup if Kokoro fails. Hinglish: "hi-IN-SwaraNeural"
# Main voice for English: Kokoro (free, natural, runs on the GitHub runner CPU). Used only when LANGUAGE = "English".
TTS_ENGINE = "kokoro"                     # "kokoro" | "edge"
KOKORO_VOICE = "af_heart"                 # other good ones: af_bella, am_michael, af_nicole
KOKORO_SPEED = 1.0
# The voice reads Devanagari (real Hindi spelling) far more naturally than Roman letters; captions stay Roman.
SPEECH_DEVANAGARI = False                # only for Hinglish with a Hindi voice
VOICE_RATE = "+0%"                        # e.g. "-5%" slower, "+10%" faster
SHORT_VOICE_RATE = "+8%"                  # Shorts feel better a little faster

# ---- Video ----
FPS = 30
VISUAL_STYLE = "studio"                   # "studio" = dark premium look (like your reference) | "bright" = blue grid | "auto" = mix
ANIMATED_VISUALS = True                    # free code-drawn animations (set False = stock footage only)
# Real 3D scenes (Blender, free). Used only where Gemini picks a "3d_" visual; falls back to 2D if Blender fails.
BLENDER_3D = True
BLENDER_BIN = "blender"
BLENDER_SAMPLES = 24                      # lower = faster render, noisier
BLENDER_TIMEOUT = 1200                    # seconds per 3D scene, then fallback to 2D
MAX_3D_SCENES = 1                         # long video: max 3D scenes (render time)
MAX_3D_SCENES_SHORT = 2                   # Short: real-3D scenes allowed (like the reference). 0 = 2D only (faster)
CAPTIONS = True                           # (captions are always burned in, word-by-word highlighted)

# ---- Style learned from reference reels/shorts (see style_analyzer.py; numbers only, nothing is copied) ----
STYLE_PROFILE = "auto"                    # "auto" = learn from style_profile.json | a profile name | "off"
STYLE_CUTS = True                         # punch-in jump cuts at the learned rhythm (a cut every few seconds)
STYLE_SHOT_LEN = None                     # force seconds per shot (e.g. 2.5); None = use the learned value

# ---- Professional edit (all free) ----
MUSIC = True                              # background music generated in code (royalty-free), ducks under the voice
MUSIC_VOLUME = 0.55                       # 0.3 = quieter, 0.8 = louder
SFX = True                                # whoosh on transitions, impact on cutaways
SFX_VOLUME = 0.6
TRANSITIONS = True                        # animated transitions between scenes
BROLL = True                              # cut away to real stock footage (needs the free PEXELS_API_KEY)
BROLL_EVERY = 2                           # every 2nd scene gets a footage cutaway
BROLL_SHARE = 0.38                        # share of that scene shown as footage
BROLL_MIN_SCENE = 4.5                     # seconds; shorter scenes stay pure animation

LONG_FORMAT = dict(
    name="long", width=1280, height=720, orientation="landscape", pad=0.5,
    slide_font=72, slide_wrap=24, max_3d=MAX_3D_SCENES,
    transition=0.3, cap_size=46, cap_margin=64, cap_upper=False,
    words_per_caption=5,
    caption_style="Fontname=DejaVu Sans,Fontsize=12,Bold=1,Outline=2,Shadow=0,MarginV=36",
)
SHORT_FORMAT = dict(
    name="short", width=1080, height=1920, orientation="portrait", pad=0.25,
    slide_font=96, slide_wrap=14, max_3d=MAX_3D_SCENES_SHORT,
    transition=0.2, cap_size=92, cap_margin=330, cap_upper=True,
    words_per_caption=3,                  # 2-4 big words at a time = the "Shorts look"
    # Alignment=2 = bottom-centre. MarginV is in libass units (288 = full height), so 48 puts the
    # caption baseline ~17% above the bottom: below the animation area, above the Shorts title bar.
    caption_style=("Fontname=DejaVu Sans,Fontsize=14,Bold=1,Outline=3,Shadow=0,"
                   "Alignment=2,MarginV=48,PrimaryColour=&H00FFFFFF"),
)

# ---- YouTube ----
PUBLISH_TZ = "Asia/Kolkata"
PUBLISH_HOUR = 18                         # long video goes public at 18:00 IST ...
PUBLISH_MINUTE = 0                        # ... every day
SHORT_PUBLISH_HOUR = 19
SHORT_PUBLISH_MINUTE = 30
# Random upload time: each video goes public at a different minute inside these windows (IST, 24-hour clock).
# Set RANDOM_PUBLISH = False to use the fixed times above instead.
RANDOM_PUBLISH = True
LONG_PUBLISH_WINDOW = ((16, 0), (21, 30))     # long video: between 16:00 and 21:30
SHORT_PUBLISH_WINDOW = ((13, 0), (22, 30))    # Short: between 13:00 and 22:30
MIN_GAP_MINUTES = 90                          # the long video and the Short never go public closer than this
CATEGORY_ID = "27"                        # 27 = Education, 28 = Science & Tech
MADE_FOR_KIDS = False
AI_DISCLOSURE = True                      # mark as altered/synthetic content
DEFAULT_TAGS = ["explained", "how it works", "cars", "gaming", "technology"]
SHORT_TAGS = ["shorts", "howitworks", "cars", "gaming"]

# Storyboard visuals: library objects (apple, tree, ...) acting out the narration, synced to the spoken words
STORY_VISUALS = True
ON_DEMAND_LIBRARY = True      # a missing object activates the library bot during the video run
ON_DEMAND_BUDGET_S = 150       # TOTAL seconds a whole video run may spend drawing missing objects (the nightly library bot does the rest)
ON_DEMAND_MAX = 4              # at most this many missing objects are drawn during one video run
# short search phrases for trending Shorts (a long sentence finds nothing)
TREND_QUERIES = ["cars explained", "gaming explained", "how it works", "blender 3d"]

# =====================================================================================================
# CONTENT MODE: "ramayana" = animated folk-puppet Ramayana stories (like your two reference Shorts)
#               "tech"     = the original cars / gaming / gadgets explainers (nothing above is changed)
# Everything below only overrides the settings above, so switching back is one word.
# =====================================================================================================
CONTENT_MODE = "ramayana"

if CONTENT_MODE == "ramayana":
    NICHE = "Ramayana stories retold as short animated folk-puppet tales: little-known moments, a character's point of view, and the life lessons inside them"
    AUDIENCE = "Indian youth and families who love mythology, devotion and good storytelling"
    # --- language / voice. Reference Short 1 = Hindi, Reference Short 2 = English. Switch with ONE word:
    LANGUAGE = "Hinglish"                 # "Hinglish" = Hindi male voice below | "English" = Kokoro male storyteller voice
    if LANGUAGE == "English":
        TTS_ENGINE = "kokoro"
        KOKORO_VOICE = "am_michael"       # deeper male voice (reference narrator median pitch is about 100-115 Hz)
        VOICE = "en-IN-PrabhatNeural"     # edge-tts backup voice
        SPEECH_DEVANAGARI = False
    else:
        TTS_ENGINE = "edge"
        VOICE = "hi-IN-MadhurNeural"      # male Hindi voice
        SPEECH_DEVANAGARI = True          # the voice reads real Devanagari far more naturally; captions stay Roman
    VOICE_RATE = "-6%"                    # calm storyteller pace
    SHORT_VOICE_RATE = "-3%"
    VOICE_PITCH_OFFSET = -4               # Hz, added to every scene's pitch: deeper, like the reference narrator
    VOICE_FX = True                       # warm low end + a touch of room (ffmpeg), timings unchanged

    # --- look: dark maroon night sky, warm glow, stars, vignette, folk-puppet cast (library/ramayana_seed.py)
    VISUAL_STYLE = "ramayana"
    BLENDER_3D = False
    LONG_FORMAT["max_3d"] = 0
    SHORT_FORMAT["max_3d"] = 0
    BROLL = False                         # no stock footage: the story is told by the animated cast
    CAPTION_FONT = "DejaVu Serif"         # storybook serif like reference 2 ...
    CAPTION_ACTIVE = "{\\1c&H00C8DC50&\\3c&H00101010&}"   # ... with the spoken word lit in teal
    SHORT_FORMAT.update(cap_upper=False, words_per_caption=4)
    LONG_FORMAT.update(words_per_caption=5)

    # --- length: the reference Shorts run 80-106 seconds with a new picture every 3-6 seconds
    SHORT_WORDS = 190
    SHORT_SCENES = 14
    TARGET_WORDS = 900
    SCENES = 14
    MAX_3D_SCENES = MAX_3D_SCENES_SHORT = 0

    # --- YouTube metadata
    CATEGORY_ID = "24"                    # Entertainment
    DEFAULT_TAGS = ["ramayan", "ramayana", "ram", "hanuman", "sita", "ravan", "indian mythology", "hindu mythology stories"]
    SHORT_TAGS = ["shorts", "ramayan", "ramayana", "hanuman", "indianmythology"]
    TREND_QUERIES = ["ramayan story", "ramayana explained", "hanuman story", "ram sita story", "ravan story"]

    # --- WHAT each day's videos are about. Each subject has its own topic lists, trend-search words, fact sources and cast (focus.py).
    #     "auto" = rotate through FOCI_ENABLED (the Short always differs from the long video) | "hanuman" | ["hanuman", "angad"]
    #     Available: ramayana, hanuman, angad, ravana, sita, lakshman. You can also pick one for a single run (workflow input "focus").
    # --- WHERE each format is published. "instagram" = Instagram Reels (needs the setup in INSTAGRAM_SETUP.md and INSTAGRAM_PUBLISH = True).
    #     Your brief / my_content file can override this per video ("video_type: reel | short | short+reel | long").
    PUBLISH_TARGETS = {"long": ["youtube"], "short": ["youtube"]}      # e.g. "short": ["youtube", "instagram"] to cross-post every Short
    INSTAGRAM_PUBLISH = False              # safety switch: nothing is posted to Instagram until you set this to True

    # --- your own content: text files in my_content/ are used BEFORE the auto topics (see my_content.py and my_content/_example.txt)
    MY_CONTENT_FIRST = True
    MY_CONTENT_BLOCK_CONTRADICTED = True   # a fact check that finds a clear error stops that video and moves the file to my_content/needs_review/
    RECIPE_REFRESH_DAYS = 2                # how often trend_recipe.py learns new viral recipes per subject (each uses free Gemini quota)
    RECIPE_PER_FOCUS = 2                   # trending videos analysed per subject per refresh (YouTube Shorts and, if the API returns them, Instagram reels)

    CONTENT_FOCUS = "auto"
    FOCI_ENABLED = ["ramayana", "hanuman", "angad"]
    TREND_REFRESH_DAYS = 3                # how often viral_trends.py re-researches each subject

    # --- Instagram trend ideas (see instagram_trends.py). Needs IG_USER_ID + IG_ACCESS_TOKEN secrets, or paste ideas into
    # instagram_ideas.txt. With neither, this step is silently skipped.
    # (hashtags and YouTube search words now come from each subject in focus.py)
    STYLE_ONLY_RAMAYANA = True            # learn pacing/zoom/captions only from Ramayana references and Ramayana trends
