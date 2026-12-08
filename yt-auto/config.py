"""All the settings you are likely to change live here."""

# ---- What to make each day ----
MAKE_LONG = True                          # the full 16:9 explainer video
MAKE_SHORT = True                         # a separate 9:16 YouTube Short on its OWN topic (short_topics.csv)

# ---- Channel content ----
NICHE = "how cars, video games, 3D graphics (Blender) and gadgets work"          # what your channel is about
AUDIENCE = "Indian teens and young adults who love cars, gaming and tech"            # who you are explaining to
LANGUAGE = "English"                      # default storytelling language ("English" | "Hinglish")
# Long video: ~150 words per minute of narration.  900 words ~ 6 minutes.
TARGET_WORDS = 900
SCENES = 12                               # number of scenes in the long video

# Short: complete cinematic mini-story (~75-100s). 225 words across 12 cohesive scenes.
SHORT_WORDS = 225
SHORT_SCENES = 12

# ---- Voice (100% free: Kokoro local CPU or edge-tts). List edge voices: edge-tts --list-voices ----
VOICE = "en-US-AndrewMultilingualNeural"  # natural English storyteller (edge-tts fallback / Hinglish when hi-IN)
# Main voice for English: Kokoro (free, natural, runs on the GitHub runner CPU).
TTS_ENGINE = "kokoro"                     # "kokoro" (English) | "edge" (Hinglish / fallback)
KOKORO_VOICE = "am_michael"               # grounded young male storyteller voice (alt: af_heart, am_adam)
KOKORO_SPEED = 1.0
SPEECH_DEVANAGARI = False                 # True only when speaking Hinglish with a Hindi edge voice
VOICE_RATE = "+0%"                        # e.g. "-5%" slower, "+10%" faster
SHORT_VOICE_RATE = "+3%"                  # natural expressive storytelling cadence (not rushed)

# ---- Video ----
FPS = 30
VISUAL_STYLE = "story_3d"                 # "story_3d" = full 3D character storytelling | "studio" = dark 2D | "ramayana" = 2D folk-puppet
ANIMATED_VISUALS = True                    # free code-drawn animations (fallback if Blender unavailable)
# Real 3D scenes (Blender, free). Used for ALL scenes in story_3d mode; falls back to 2D if Blender fails.
BLENDER_3D = True
# ---- Photoreal mode: AI keyframe per narration beat + depth-based cinematic camera (see photoreal.py) ----
# Falls back to the Blender/2D look automatically when keyframes cannot be made. Switch off with env PHOTOREAL=0.
PHOTOREAL = True
PHOTOREAL_MAX_IMAGES = 14                 # keyframes per video (free image quotas are limited)
PHOTOREAL_STRICT = True                   # never fall back to the cartoon 2D/3D look; stop instead of uploading a worse video
PHOTOREAL_MIN_COVERAGE = 0.7              # below this share of scenes the whole video uses the Blender/2D look
BLENDER_BIN = "blender"
BLENDER_ENGINE = "WORKBENCH"              # WORKBENCH = fast CPU 3D with studio lighting + textures; CYCLES = fallback
BLENDER_SAMPLES = 6                       # only used if falling back to CYCLES
BLENDER_TIMEOUT = 1200                    # seconds per Blender batch, then fallback to 2D
STORY_2D_BG = False                       # False = real 3D perspective sets + instanced crowds + UV sky dome (recommended)
MAX_3D_SCENES = 999                       # allow all scenes in 3D
MAX_3D_SCENES_SHORT = 999                 # allow all scenes in 3D
CAPTIONS = True                           # (captions are always burned in, word-by-word highlighted)

# ---- Style learned from reference reels/shorts (see style_analyzer.py; numbers only, nothing is copied) ----
STYLE_PROFILE = "auto"                    # "auto" = learn from style_profile.json | a profile name | "off"
STYLE_CUTS = True                         # punch-in jump cuts at the learned rhythm (a cut every few seconds)
STYLE_SHOT_LEN = None                     # force seconds per shot (e.g. 2.5); None = use the learned value

# ---- Professional edit (all free) ----
MUSIC = True                              # background music generated in code (royalty-free), ducks under the voice
MUSIC_VOLUME = 0.55                       # 0.3 = quieter, 0.8 = louder
AV_SYNC = True                            # beat-locked music + peak-aligned, content-matched SFX/ambience (av_sync.py)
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
    name="short", width=1080, height=1920, orientation="portrait", pad=0.32,
    slide_font=96, slide_wrap=14, max_3d=MAX_3D_SCENES_SHORT,
    transition=0.2, cap_size=96, cap_margin=340, cap_upper=False,
    words_per_caption=1,                  # 1 crisp centered word at a time = reference Shorts look
    caption_outline_only=True,
    # Alignment=2 = bottom-centre. MarginV is in libass units (288 = full height), so 48 puts the
    # caption baseline ~17% above the bottom: below the animation area, above the Shorts title bar.
    caption_style=("Fontname=DejaVu Sans,Fontsize=15,Bold=1,Outline=3,Shadow=0,"
                   "Alignment=2,MarginV=96,PrimaryColour=&H00FFFFFF"),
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

# ---- Upload limits ----
DAILY_UPLOAD_LIMIT = 2                    # max scheduled/non-test uploads per day; trial runs (test_mode=true) are unlimited

# =====================================================================================================
# CONTENT MODE: "auto"     = follows your selected niche, topic, content type and output format (recommended)
#               "ramayana" = legacy automatic Ramayana rotation when no brief/niche is given
#               "tech"     = cars / gaming / gadgets explainers
# =====================================================================================================
CONTENT_MODE = "auto"
ACTIVE_NICHE = NICHE
ACTIVE_PROFILE = {}
CAPTION_FONT = "DejaVu Sans"
CAPTION_ACTIVE = "{\\1c&H0032E2FA&\\fscx108\\fscy108}"
VOICE_PITCH_OFFSET = 0
VOICE_FX = False
PUBLISH_TARGETS = {"long": ["youtube"], "short": ["youtube"]}
INSTAGRAM_PUBLISH = False
MY_CONTENT_FIRST = True
MY_CONTENT_BLOCK_CONTRADICTED = True
RECIPE_REFRESH_DAYS = 2
RECIPE_PER_FOCUS = 3
CONTENT_FOCUS = "auto"
FOCI_ENABLED = ["ramayana", "hanuman", "angad"]
TREND_REFRESH_DAYS = 3
STYLE_ONLY_RAMAYANA = False


def is_ramayana():
    """True only when the active profile/mode is explicitly the Ramayana preset."""
    if isinstance(ACTIVE_PROFILE, dict) and ACTIVE_PROFILE:
        return bool(ACTIVE_PROFILE.get("is_ramayana"))
    return CONTENT_MODE == "ramayana"


def _requested_visual_style(default="story_3d"):
    ov = __import__("os").getenv("VISUAL_STYLE_OVERRIDE", "").strip().lower()
    if ov in ("story_3d", "studio", "ramayana", "bright", "auto"):
        return ov
    return default


def apply_ramayana_preset():
    """Apply Ramayana voice/language/tags while using unified 3D animation unless overridden."""
    global NICHE, AUDIENCE, LANGUAGE, TTS_ENGINE, KOKORO_VOICE, VOICE, SPEECH_DEVANAGARI
    global VOICE_RATE, SHORT_VOICE_RATE, VOICE_PITCH_OFFSET, VOICE_FX
    global VISUAL_STYLE, BLENDER_3D, BROLL, CAPTION_FONT, CAPTION_ACTIVE
    global SHORT_WORDS, SHORT_SCENES, TARGET_WORDS, SCENES, MAX_3D_SCENES, MAX_3D_SCENES_SHORT
    global CATEGORY_ID, DEFAULT_TAGS, SHORT_TAGS, TREND_QUERIES, STYLE_ONLY_RAMAYANA

    NICHE = "Ramayana stories retold as animated 3D tales: little-known moments, a character's point of view, and the life lessons inside them"
    AUDIENCE = "Indian youth and families who love mythology, devotion and good storytelling"
    LANGUAGE = "Hinglish"
    TTS_ENGINE = "edge"
    VOICE = "hi-IN-MadhurNeural"
    SPEECH_DEVANAGARI = True
    VOICE_RATE = "-4%"
    SHORT_VOICE_RATE = "+0%"
    VOICE_PITCH_OFFSET = -3
    VOICE_FX = True
    VISUAL_STYLE = _requested_visual_style("story_3d")
    BLENDER_3D = VISUAL_STYLE == "story_3d"
    LONG_FORMAT["max_3d"] = 999 if BLENDER_3D else 0
    SHORT_FORMAT["max_3d"] = 999 if BLENDER_3D else 0
    BROLL = False
    CAPTION_FONT = "DejaVu Sans" if VISUAL_STYLE == "story_3d" else "DejaVu Serif"
    CAPTION_ACTIVE = "{\\1c&H0032E2FA&\\fscx108\\fscy108}" if VISUAL_STYLE == "story_3d" else "{\\1c&H00C8DC50&\\3c&H00101010&}"
    SHORT_FORMAT.update(
        cap_upper=False,
        words_per_caption=2 if VISUAL_STYLE == "story_3d" else 4,
        cap_size=96 if VISUAL_STYLE == "story_3d" else 92,
        caption_outline_only=(VISUAL_STYLE == "story_3d"),
    )
    LONG_FORMAT.update(
        words_per_caption=3 if VISUAL_STYLE == "story_3d" else 5,
        caption_outline_only=(VISUAL_STYLE == "story_3d"),
    )
    SHORT_WORDS = 165
    SHORT_SCENES = 11
    TARGET_WORDS = 850
    SCENES = 12
    MAX_3D_SCENES = MAX_3D_SCENES_SHORT = 999 if BLENDER_3D else 0
    CATEGORY_ID = "24"
    DEFAULT_TAGS = ["ramayan", "ramayana", "ram", "hanuman", "sita", "ravan", "indian mythology", "hindu mythology stories"]
    SHORT_TAGS = ["shorts", "ramayan", "ramayana", "hanuman", "indianmythology"]
    TREND_QUERIES = ["ramayan story", "ramayana explained", "hanuman story", "ram sita story", "ravan story"]
    STYLE_ONLY_RAMAYANA = (VISUAL_STYLE == "ramayana")


def apply_general_preset(profile):
    """Apply niche-neutral settings with unified 3D character animation and English default across all niches."""
    global VISUAL_STYLE, BLENDER_3D, BROLL, CAPTION_FONT, CAPTION_ACTIVE
    global VOICE_PITCH_OFFSET, VOICE_FX, STYLE_ONLY_RAMAYANA, SHORT_WORDS, SHORT_SCENES, TARGET_WORDS, SCENES
    global LANGUAGE, TTS_ENGINE, VOICE, SPEECH_DEVANAGARI, VOICE_RATE, SHORT_VOICE_RATE
    global MAX_3D_SCENES, MAX_3D_SCENES_SHORT

    os_mod = __import__("os")
    niche_low = str((profile or {}).get("niche", "") + " " + (profile or {}).get("main_topic", "")).lower()
    is_myth = any(k in niche_low for k in ("myth", "hindu", "shiva", "krishna", "vishnu", "puran", "epic"))
    VISUAL_STYLE = _requested_visual_style("story_3d")
    BLENDER_3D = VISUAL_STYLE == "story_3d"
    MAX_3D_SCENES = MAX_3D_SCENES_SHORT = 999 if BLENDER_3D else 0
    LONG_FORMAT["max_3d"] = MAX_3D_SCENES
    SHORT_FORMAT["max_3d"] = MAX_3D_SCENES_SHORT
    BROLL = False if VISUAL_STYLE == "story_3d" else bool(os_mod.getenv("PEXELS_API_KEY", "").strip())
    CAPTION_FONT = "DejaVu Sans"
    CAPTION_ACTIVE = "{\\1c&H0032E2FA&\\fscx108\\fscy108}" if VISUAL_STYLE == "story_3d" else "{\\1c&H00141210&\\3c&H0032E2FA&\\3a&H00&}"
    STYLE_ONLY_RAMAYANA = False

    lang_ov = os_mod.getenv("LANGUAGE_OVERRIDE", "").strip().lower()
    use_hinglish = (lang_ov == "hinglish")
    if use_hinglish:
        LANGUAGE = "Hinglish"
        TTS_ENGINE = "edge"
        VOICE = "hi-IN-MadhurNeural"
        SPEECH_DEVANAGARI = True
        VOICE_RATE = "-2%" if is_myth else "+0%"
        SHORT_VOICE_RATE = "+4%" if is_myth else "+6%"
        VOICE_PITCH_OFFSET = -2 if is_myth else 0
        VOICE_FX = is_myth
    else:
        LANGUAGE = "English"
        TTS_ENGINE = "kokoro"
        VOICE = "en-US-AndrewMultilingualNeural"
        SPEECH_DEVANAGARI = False
        VOICE_RATE = "+0%"
        SHORT_VOICE_RATE = "+3%"
        VOICE_PITCH_OFFSET = -1 if is_myth else 0
        VOICE_FX = False

    SHORT_WORDS = 225
    SHORT_SCENES = 12
    TARGET_WORDS = 850
    SCENES = 12
    SHORT_FORMAT.update(
        cap_upper=False,
        words_per_caption=1 if VISUAL_STYLE == "story_3d" else 2,
        cap_size=96 if VISUAL_STYLE == "story_3d" else 92,
        caption_outline_only=(VISUAL_STYLE == "story_3d"),
    )
    LONG_FORMAT.update(
        words_per_caption=2 if VISUAL_STYLE == "story_3d" else 5,
        caption_outline_only=(VISUAL_STYLE == "story_3d"),
    )


if CONTENT_MODE == "ramayana":
    apply_ramayana_preset()
