"""All the settings you are likely to change live here."""

# ---- What to make each day ----
MAKE_LONG = True                          # the full 16:9 explainer video
MAKE_SHORT = True                         # a separate 9:16 YouTube Short for the same topic

# ---- Channel content ----
NICHE = "science and technology"          # what your channel is about
AUDIENCE = "curious beginners"            # who you are explaining to
LANGUAGE = "English"                      # script language
# Long video: ~150 words per minute of narration.  900 words ~ 6 minutes.
TARGET_WORDS = 900
SCENES = 12                               # number of scenes in the long video

# Short: keep it under 60 seconds.  110 words ~ 45 seconds.
SHORT_WORDS = 110
SHORT_SCENES = 5

# ---- Voice (edge-tts). List all voices:  edge-tts --list-voices ----
VOICE = "en-IN-NeerjaNeural"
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
# The Short goes public AFTER the long video, so the link in its description is not dead.
SHORT_PUBLISH_HOUR = 19
SHORT_PUBLISH_MINUTE = 30
CATEGORY_ID = "27"                        # 27 = Education, 28 = Science & Tech
MADE_FOR_KIDS = False
AI_DISCLOSURE = True                      # mark as altered/synthetic content
DEFAULT_TAGS = ["explained", "explainer"]
SHORT_TAGS = ["shorts", "youtubeshorts", "facts"]

# Storyboard visuals: library objects (apple, tree, ...) acting out the narration, synced to the spoken words
STORY_VISUALS = True
ON_DEMAND_LIBRARY = True      # a missing object activates the library bot during the video run
ON_DEMAND_BUDGET_S = 300       # max seconds the video run waits for it (the library bot keeps trying afterwards)
