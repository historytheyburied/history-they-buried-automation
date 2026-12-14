# Setup Guide (simple Hinglish)

Ye guide step-by-step hai. **Koi bhi API key, password ya token chat me mat bhejna.**
Saari keys sirf GitHub Secrets me jayengi.

## Step 1 — GitHub repo banao
1. GitHub par naya **public** repo banao (public repo par Actions free/unlimited hai).
2. Is folder ki saari files repo me push karo.
3. Repo me **Settings > Secrets and variables > Actions > New repository secret**
   se neeche wale secrets ek-ek karke add karo.

## Step 2 — Gemini API key (script likhne ke liye, free)
1. Google AI Studio kholo, apne Gmail se login karo.
2. "Get API key" se free key banao. Credit card nahi lagega.
3. GitHub secret naam: `GEMINI_API_KEY`

## Step 3 — Groq key (backup script, free)
1. Groq console par free account banao, API key generate karo.
2. GitHub secret naam: `GROQ_API_KEY`

## Step 4 — OpenRouter key (dusra backup, free models)
1. OpenRouter par free account banao, key generate karo.
2. GitHub secret naam: `OPENROUTER_API_KEY`
3. Note: sirf `:free` models use honge, paisa nahi katega.

## Step 5 — Cloudflare Workers AI (images, free)
1. Cloudflare par free account banao (card nahi lagega).
2. Dashboard se **Account ID** copy karo → secret: `CLOUDFLARE_ACCOUNT_ID`
3. **Workers AI** permission wala API token banao → secret: `CLOUDFLARE_API_TOKEN`
4. Free quota: roz lagbhag 170 FLUX images. Hamara use iske andar hai.

## Step 6 — YouTube upload ke liye Google Cloud OAuth
1. Google Cloud Console me naya project banao.
2. **YouTube Data API v3** enable karo.
3. OAuth consent screen banao, phir status ko **Production** karo
   (Testing mode me refresh token 7 din me expire ho jata hai).
4. OAuth client banao (Desktop app type).
5. Client ID → secret: `YOUTUBE_CLIENT_ID`
6. Client secret → secret: `YOUTUBE_CLIENT_SECRET`
7. Ek baar apne computer par OAuth flow chala kar **refresh token** lo,
   History They Buried channel wale Google account se login karke.
   Refresh token → secret: `YOUTUBE_REFRESH_TOKEN`
8. Token kisi ko mat bhejna, sirf GitHub Secret me dalna hai.

Quota note: ek upload lagbhag 1600 units leta hai, default quota 10,000/day hai,
to roz 2 videos aaram se ho jayenge.

## Step 7 — Pehle test video
1. Repo ke **Actions** tab me jao.
2. **Test video (no upload)** workflow chalao, mock = false rakho.
3. Run khatm hone par artifact download karke video, thumbnail aur QC report dekho.
4. Quality pasand aaye tabhi daily schedule on karo.

## Step 8 — Daily automation on karo
1. **Daily documentaries** workflow apne aap roz 2 baar chalega.
2. Videos 12:00 PM aur 7:00 PM Eastern (USA time) par publish hongi,
   upload pehle se scheduled rahega, isliye GitHub late start kare to bhi time miss nahi hoga.
3. Roz tumhe kuch nahi karna. Sirf fail ho to Actions tab me artifact aur log milega.

## Safety rules
- Keys kabhi code, chat ya screenshot me mat dalo.
- Topic repeat nahi hoga; `data/ledger.json` har used topic record karta hai.
- Broken/silent/frozen video kabhi upload nahi hoga; run fail hoga aur report milegi.
