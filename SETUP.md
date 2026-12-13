# Setup guide (Hinglish) — 100% free, ~30 minutes, ek hi baar

Kaise kaam karta hai:
1. **Claude** roz subah ~11:15 baje IST research + competitor analysis karke **aaj ka post** likhta hai.
2. **GitHub Actions** (free) post ke design images banata hai aur **Telegram** pe **dopahar 12 baje** tak bhejta hai.
3. Aap Telegram me **✅ Approve** dabao (ya `approve` likho). Badlav chahiye to `change cover pe bada text karo` likho.
4. Approve karte hi post Instagram pe publish ho jata hai (GitHub har 5 minute check karta hai, isliye 5 se 10 minute lag sakte hain).
5. Reel wale din (Thursday) script aata hai — aap reel record karke wahi Telegram chat me video bhejo, phir Approve.

---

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

## Step 4 — GitHub repo me secrets daalo
1. https://github.com/new → naam `marathidigitech-autopilot` → **Public** → Create (khali repo, README mat add karo).
   Claude Code ko bolo, wo saara code isme push kar dega.
   Public kyun? Instagram images ko public link se download karta hai, aur public repo me GitHub Actions unlimited free hai.
   Aapke tokens **Secrets** me rehte hain, wo kabhi public nahi hote.
2. Repo → **Settings → Secrets and variables → Actions → New repository secret**, ye 3 daalo:
   - `TELEGRAM_BOT_TOKEN`
   - `IG_ACCESS_TOKEN`
   - `IG_USER_ID`
3. Chat ID pata karne ke liye: **Actions** tab → "Telegram approvals -> publish" → **Run workflow**.
   Bot aapko Telegram pe `Aapka chat id: 12345` bhejega (Step 2 me /start bheja tha isliye).
   Ise 4th secret `TELEGRAM_CHAT_ID` me daalo.
4. (Optional) Token auto-refresh: GitHub → Settings → Developer settings → Fine-grained token,
   is repo pe "Secrets: Read and write" → secret `GH_PAT` me daalo. Nahi kiya to har 60 din me Step 3 se naya token daalna hoga.

## Step 5 — Test
Actions tab → "New post -> render -> Telegram" → **Run workflow**.
Telegram pe sample carousel aayega. **Approve** dabao → 5 se 10 minute me Instagram pe post ho jayega.

---

## Telegram commands
| Aap likho | Kya hota hai |
|---|---|
| ✅ button / `approve` | Post approve aur turant publish |
| `approve 2026-12-20` | Specific date ka post approve |
| ❌ button / `reject` | Post cancel |
| `change <kya badalna hai>` | Claude dopahar 3 baje wali run me naya version bhejega |
| video bhejo | Reel day ke liye video attach |
| `status` | Last 7 posts ka status |

## Sab free kaise hai
- Claude: aapke existing Claude plan ka scheduled task (koi extra API bill nahi).
- GitHub Actions: public repo me free.
- Telegram bot: free. Instagram Graph API: free (24 ghante me 100 posts tak limit).
