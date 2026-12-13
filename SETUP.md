# Setup guide (Hinglish) — 100% free, ~30 minutes, ek hi baar

Kaise kaam karta hai:
1. Roj **11:15 AM IST** GitHub (free) **Gemini AI** la aajchya news + aapla content plan deto, ani to **aajcha post** lihito.
2. GitHub post che design images banvto ani **dupari 12 paryant** **Telegram** var pathavto.
3. Tumhi **✅ Approve** daba (kiva `approve` liha). Badal hava asel tar `change cover var mothe text kara` liha. Navin version 3 vajta yeil.
4. Approve kelyavar post laagech Instagram var publish hoto (GitHub dar 5 minitanni check karto, mhanun 5 te 10 minit lagtat).
5. Reel chya divashi (guruvar) script yete. Reel record karun tyach Telegram chat madhe video pathva, mag Approve kara.
Laptop band asla tari he sagla chalta.

## Step 1 — Instagram ko Professional account banao
Instagram app → Settings → **Account type and tools** → **Switch to professional account** → Creator ya Business.
(Pehle se hai to skip karo.)

## Step 2 — Telegram bot banao (2 minute)
1. Telegram me **@BotFather** search karo → `/newbot` bhejo.
2. Naam do (jaise `Marathidigitech Approvals`) aur username (`marathidigitech_approve_bot`).
3. BotFather ek **token** dega (`123456:ABC...`). Ise copy karo → ye `TELEGRAM_BOT_TOKEN` hai.
4. Apne naye bot ko open karo aur **/start** bhejo.

## Step 3 — Instagram API token (free, Meta for Developers)
1. https://developers.facebook.com → apne Facebook login se **My Apps → Create app**.
2. Use case: **"Manage messaging & content on Instagram"** choose karo → app banao.
3. App dashboard → **Instagram → API setup with Instagram login**.
4. **"Generate access tokens" → Add account** → @marathidigitech se login karke allow karo.
   (Permission `instagram_business_content_publish` on hona chahiye.)
5. Wahan dikhne wala **token** copy karo → `IG_ACCESS_TOKEN`.
   Account ke saath dikhne wala number (Instagram user ID) copy karo → `IG_USER_ID`.
   App ko "Live" karne ya review ki zarurat nahi — apne khud ke account ke liye development mode me chalta hai.

## Step 4 — Gemini free key (1 minute)
https://aistudio.google.com/apikey → Google login → **Create API key** → copy karun theva → `GEMINI_API_KEY`.

## Step 5 — GitHub repo madhe files ani secrets
Repo: https://github.com/digitaldipak-web/marathidigitech-autopilot (public aahe, chaan).
1. **Files upload:** repo → **Add file → Upload files** → Desktop var `claude jr\upload-to-github` madhle
   `scripts`, `queue`, `state` he 3 folders drag kara → **Commit changes**.
2. **Workflows (4 files):** repo → **Add file → Create new file**. Naav madhe `.github/workflows/daily-generate.yml` liha,
   `upload-to-github\workflow-files\daily-generate.yml` Notepad madhe ughdun sagla copy-paste kara → Commit.
   Asach `new-post.yml`, `telegram-poll.yml`, `refresh-token.yml` sathi kara.
3. **Secrets:** repo → **Settings → Secrets and variables → Actions → New repository secret**, he 4 taka:
   `TELEGRAM_BOT_TOKEN`, `IG_ACCESS_TOKEN`, `IG_USER_ID`, `GEMINI_API_KEY`.
4. **Chat ID:** **Actions** tab → "Telegram approvals -> publish" → **Run workflow**. Bot Telegram var
   `Aapka chat id: 12345` pathvel. To 5 va secret `TELEGRAM_CHAT_ID` mhanun taka.
5. (Optional) Token auto-refresh: GitHub → Settings → Developer settings → Fine-grained token,
   ya repo var "Secrets: Read and write" → secret `GH_PAT`. Nahi kela tar dar 60 divsanni Step 3 madhun navin token takava lagel.

## Step 6 — Test
Actions tab → "Daily post (Gemini) -> Telegram" → **Run workflow**.
Telegram var aajcha post yeil. **Approve** dabao → 5 se 10 minute me Instagram pe post ho jayega.

---

## Telegram commands
| Aap likho | Kya hota hai |
|---|---|
| ✅ button / `approve` | Post approve aur turant publish |
| `approve 2026-12-20` | Specific date ka post approve |
| ❌ button / `reject` | Post cancel |
| `change <kya badalna hai>` | 3 vajta navin version yeil |
| video bhejo | Reel day ke liye video attach |
| `status` | Last 7 posts ka status |

## Sab free kaise hai
- Gemini API: free key (free plan madhe Google tumche prompts vaparu shakto, he lakshat theva).
- GitHub Actions: public repo me free.
- Telegram bot: free. Instagram Graph API: free (24 ghante me 100 posts tak limit).
