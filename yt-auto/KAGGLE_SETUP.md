# Free Kaggle GPU rendering (optional, one-time setup, ~10 minutes)

When the two secrets below exist, the daily workflow renders the 3D scenes on a free Kaggle GPU (T4/P100)
instead of the slow GitHub CPU. Uploading, topic tracking and everything else still run on GitHub as before.
If Kaggle fails, is busy or out of quota, the same video is built on GitHub exactly like today.

1. Create a free account at kaggle.com and **verify your phone number** (Settings -> Phone verification).
   Without it Kaggle will not give notebooks a GPU or internet.
2. Kaggle -> Settings -> API -> **Create New Token** (downloads kaggle.json with your username and key).
3. GitHub repo -> Settings -> Secrets and variables -> Actions -> add
   `KAGGLE_USERNAME` (the username in kaggle.json) and `KAGGLE_KEY` (the key in kaggle.json).
4. Run the daily-video workflow once with test_mode = true. In the log look for `[kaggle] ...` lines and
   `Cycles GPU enabled`. First run creates a PRIVATE dataset `yt-auto-job` and notebook `yt-auto-render` in your Kaggle account.

Notes
- Kaggle gives about 30 free GPU hours per week (shown in the notebook editor). Quota counts from when the notebook starts.
- Only code and the video scripts go to Kaggle (private dataset). No API keys are sent, so on Kaggle the 3D "world" uses
  the built-in generator instead of Gemini. Turn Kaggle off any time by deleting the two secrets.
- Wait limit is 60 minutes (`KAGGLE_WAIT_MIN`).
