# Instagram setup (about 30-45 minutes, one time)

What this gives you: (a) trend research on Instagram hashtags, (b) automatic posting of your Shorts as **Reels**. Both use Meta's official API. Nothing logs into Instagram or scrapes it.

## What you need
- An Instagram account (can be new).
- A Facebook account (needed to create the Facebook Page and the Meta developer app).
- Your GitHub repo secrets page: Settings > Secrets and variables > Actions.

## Steps

**1. Make the Instagram account Professional**
Instagram app > Profile > menu > Settings > Account type and tools > Switch to professional account > Creator (or Business). Pick any category.

**2. Create a Facebook Page and link it**
Facebook > Pages > Create new Page (any name, e.g. your channel name). Then Instagram app > Settings > Account type and tools (or "Accounts Center") > link the Page. Or: Page > Settings > Linked accounts > Instagram > Connect.

**3. Create a Meta developer account**
developers.facebook.com > Get Started > accept the terms, verify your phone/email.

**4. Create the app**
My Apps > Create App > use case "Other" (or "Business") > app type **Business** > name it > Create. Keep it in **Development mode**. As the app's admin you can use your own account without App Review.
Add the product **Instagram** (called "Instagram Graph API" / "Instagram API with Facebook Login"; Meta renames things often). Note your **App ID** and **App Secret** (Settings > Basic).

**5. Get an access token (Graph API Explorer)**
developers.facebook.com/tools/explorer > choose your app > "User Token" > add permissions:
`instagram_basic`, `instagram_content_publish`, `pages_show_list`, `pages_read_engagement`, and (for hashtag research) the **Instagram Public Content Access** feature if offered > Generate Access Token > log in and allow your Page and Instagram account.

**6. Make the token last about 60 days**
Open in a browser (replace the capitals):
`https://graph.facebook.com/v21.0/oauth/access_token?grant_type=fb_exchange_token&client_id=APP_ID&client_secret=APP_SECRET&fb_exchange_token=SHORT_TOKEN`
Copy the `access_token` in the answer. This is your **IG_ACCESS_TOKEN**.

**7. Find your Instagram account id**
In the Graph API Explorer (with your new token): `GET me/accounts` > copy your Page `id`, then `GET PAGE_ID?fields=instagram_business_account` > the `id` inside is your **IG_USER_ID**.

**8. Add GitHub secrets**
Add `IG_USER_ID`, `IG_ACCESS_TOKEN`. Optional but recommended: `IG_APP_ID` and `IG_APP_SECRET` (lets the bot warn you on Telegram when the token has under 10 days left).
**Renew the token about every 50 days:** repeat step 5-6 and replace the `IG_ACCESS_TOKEN` secret.

**9. Switch publishing on**
In `config.py` set `INSTAGRAM_PUBLISH = True`. To post every Short as a Reel automatically also set `PUBLISH_TARGETS = {"long": ["youtube"], "short": ["youtube", "instagram"]}`. (Or choose "Instagram Reel" / "Short + Reel" per video in the workflow form.)

**10. Test**
Run the workflow with **test_mode on**: the YouTube part uploads privately, and the Reel is skipped (Instagram has no private upload). Then run once with test mode OFF for a real Reel and check the Telegram message for the link.

## Limits and rules (Meta's, not ours)
- Posting through the API: about 100 posts per 24 hours. Hashtag search: 30 different hashtags per 7 days (the bot uses few).
- Reels: vertical 9:16 MP4, up to 3 minutes. The bot's Shorts (about 60-100 s) fit.
- Hashtag search can return the video link for a reel or withhold it. If withheld, trend learning for visuals uses YouTube Shorts.
- Captions: up to 2200 characters; the bot adds at most 5 hashtags and the "narration is AI-generated" line.
- If something fails, the Telegram message says which step. Common causes: expired token, the Instagram account not linked to the Page, a missing permission.
