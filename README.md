# ClipEngine AI

ClipEngine runs a video clipping and publishing studio on your Windows computer. It acquires authorized media, transcribes speech, selects highlights, reframes video, burns in word-timed captions, and writes 1080 × 1920 H.264/AAC MP4s. Sources, models, prompts, transcripts, account secrets and job records stay on this computer. Network access is used for setup, authorized source downloads and official publishing services.

## Open the studio

The [public browser editor](https://johncomputers.github.io/clipengine-ai/) trims and reframes local videos into downloadable 1080 × 1920 clips with audio. For local AI processing, creator monitoring and unattended publishing, use the [Windows release](https://github.com/JohnComputers/clipengine-ai/releases/latest).

- **On the prepared computer**, double-click **start.bat**. It opens the dashboard at [127.0.0.1:8791](http://127.0.0.1:8791).
- **On another Windows 10 or 11 computer**, extract the entire project to a writable folder and double-click **install.bat**. Keep several GB free for models and substantially more for long original videos and rendered outputs. The installer detects Python 3.11, Node.js, FFmpeg, FFprobe, Ollama and NVIDIA hardware. It asks before installing missing system dependencies, creates a private Python environment, builds the interface, downloads the local models and checks the running service. A desktop shortcut and sign-in startup are optional.
- **stop.bat** saves the current processing stage and shuts the service down. **diagnose.bat** prints dependency, storage, graphics and database information. **update.bat** rebuilds the installed release and refreshes its dependencies. **uninstall.bat** asks before removing the runtime and its startup integration. Source files, media, credentials and the database are retained.
- A fresh studio opens the setup wizard. You can reopen it under **Settings → Setup wizard**. Review the processing model, disk reserve and optional publishing connections. Local processing works before an account is connected.

## Make a clip

1. Choose **Add source**, **Upload a file** or **Bulk import**. For a first run, the project includes the original narrated video `examples/Light in Transit.mp4`.
2. Confirm your authorization. You can record the creator, permission basis, maximum clip count, content category and preferred framing. For a viewing-platform URL, supply a creator-provided downloadable original or confirm that the platform explicitly permits automated downloading as well as your right to use the content. You can also import a creator export. Paywalls, DRM, private logins and anti-bot challenges require a different authorized source.
3. Open **Processing queue** to see the stage and progress. For a failed acquisition, choose **Attach original** to supply the permitted file and resume the same job with its source credit and authorization. A finished job exposes the real timestamped transcript. The worker retains durable checkpoints so a restart resumes the unfinished stage.
4. Open **Clip library**. Select a clip to play it, inspect its source timestamps and quality results, change its metadata, regenerate the video with current editing settings, or download it. **Export publishing kit** packages the MP4, thumbnail, caption, source credit and quality report.
5. The **Publish** tab schedules a reviewed clip for a connected account. **Publishing calendar → Awaiting action** shows platform-specific exports and consent steps. Drag a scheduled entry to another day to move it while preserving its local clock time.

## Sources and Autopilot

Add an RSS or Atom creator feed with video enclosures, or an authorized YouTube channel ID URL. Set the check interval, duration bounds, authorization, target accounts and editing choices. The first check records a baseline unless you select **Include videos already in this feed**. Canonical source identifiers and content hashes prevent repeated imports.

**Autopilot** enables feed monitoring and automatic scheduling of quality-checked clips above the publication threshold. Each YouTube account needs its own explicit authorization for automatic uploads. Manual imports also run through every editing stage while Autopilot is off. TikTok's consent rules apply to each post. To stop new work and interrupt a running processing stage, use **Settings → Automation → Emergency stop**. An in-flight network chunk may finish before the publisher pauses. Remote posts already scheduled on a platform remain under that platform's controls.

Click a source's authorization status to update or withdraw its permission. Restore rights and retry its job when appropriate. Disconnecting a publishing account removes its locally stored authorization and platform analytics and requests token revocation from the provider.

## Local processing

- Faster-Whisper performs multilingual word-timed transcription with voice activity detection. Small, INT8 is the default. Compatible CUDA acceleration is attempted first in Auto mode, with CPU fallback. On an NVIDIA system the installer offers application-local CUDA 12 cuBLAS and cuDNN 9 libraries when the speech runtime is missing. [Faster-Whisper GPU requirements](https://github.com/SYSTRAN/faster-whisper#gpu) The speech process exits to release memory before further AI processing.
- Local frame sampling uses OpenCV face detection, lower-face motion, inter-frame changes and scene boundaries. Audio analysis measures energy, intensity changes, speech density and silence. Transcribed sentences, semantic shifts and scene cues define candidate boundaries.
- The studio combines eight weighted signals for a 0–100 estimate. It removes overlapping and semantically repetitive candidates with local MiniLM embeddings. An Ollama model evaluates candidate evidence, proposes titles and returns schema-validated timestamps and metadata. If the model is unavailable or its evidence validation fails, the clip identifies its transcript-based evaluation and records the concern. Review titles before publication when accuracy is important.
- Previews, downloads and publishing exports use the full 9:16 frame. The renderer accounts for phone rotation metadata and anamorphic source pixels. When a portrait crop would cut off a large detected face, Auto framing fits the full image onto a blurred background. The default output is 1080 × 1920 at 30 FPS, with 192 kbps AAC and a 9 Mbps target video bitrate. NVENC is attempted when enabled and libx264 is the CPU alternative. Framing includes tracked portrait, two-speaker split, gameplay plus facecam, dynamic speaker, manual crop and fitted footage on a blurred or solid background. Tracking uses sampled visual evidence and can miss small, profile or occluded faces.
- Caption groups use actual word times and ASS/libass rendering. Word groups and long unbroken words wrap to a measured portrait-safe width. The default leaves 116 pixels at each side and 320 pixels below the captions. Internal pause removal keeps subtitle and audio times aligned. Presets, word colors, safe margins, profanity masking, normalization, compression, noise reduction, branding and other editing choices are in **Settings → Editing**.
- The final pass decodes all audio and video, checks duration, portrait dimensions, caption generation, silence, black intervals and duplicate evidence. A recoverable visual failure retries with a fitted layout. The processing queue records specific failures.
- The generated score estimates audience appeal. Official analytics require connected accounts and available platform reports. The app keeps YouTube API measurements separate from locally learned scoring weights. At least 30 independent, creator-entered outcome ratings are required before bounded weight adjustments begin.

## Connect YouTube

1. In Google Cloud Console create a project and enable **YouTube Data API v3** and **YouTube Analytics API**. Set up the OAuth consent screen. During testing, add the Google account that owns the channel as an authorized test user.
2. Create **OAuth client ID → Desktop app** and download its JSON. In **Settings → Accounts → YouTube**, import the JSON and choose **Connect YouTube**. Complete consent in the provider's page. The app uses the channel returned for that authorization.
3. Set timezone, days, times, spacing, audience, privacy and daily limit under **Configure**. **Use five daily times** sets 9 AM, noon, 4 PM, 6 PM and 8 PM in the account timezone. Save the settings. With Autopilot and automatic uploads enabled, the scheduler reserves distinct eligible clips and sends public releases to YouTube up to 48 hours ahead. The calendar shows booked slots for today and tomorrow. The PC needs to be running and online to prepare and transfer new clips. YouTube handles releases it has already accepted.
4. Upload sessions are resumable. After interruption, the worker queries the saved session before sending more data. An uncertain final upload that cannot be reconciled requires review in YouTube Studio. Processing, visibility and public release have separate states.
5. Provider quotas, token expiry, consent-screen testing limits and channel restrictions are determined by Google. The account view reports this app's local upload-request count. The worker backs off when Google reports a quota or temporary limit.

[Google desktop authorization](https://developers.google.com/identity/protocols/oauth2/native-app) · [YouTube upload protocol](https://developers.google.com/youtube/data/guides/using_resumable_upload_protocol) · [YouTube Analytics](https://developers.google.com/youtube/analytics/reference/reports/query) · [YouTube developer policies](https://developers.google.com/youtube/terms/developer-policies)

## Content editing and original files

In **Settings → Accounts → Configure**, enable **Fill gaps** to use reserves on that channel. Autopilot assigns clips above the publication score first. It then fills remaining times today and over the next two days with eligible, quality-checked clips from completed jobs in descending score order, down to your saved minimum clip score. Existing bookings keep their times.

**Settings → Editing → General-audience edit** removes intervals around sampled frames classified locally as sexually explicit or graphically violent. The filter samples twice per second, cuts audio with the picture, mutes detected strong English words and masks them in captions and generated posting text. It skips candidates that lose over a quarter of their duration or fall below the minimum length. The first use downloads about 156 MB of [CLIP model files](https://huggingface.co/Xenova/clip-vit-base-patch32). Review your render for missed content or unnecessary cuts. Platforms decide age restrictions. The option applies to new or regenerated clips.

A YouTube handle or channel URL can be monitored in **Sources → Creator feed**. When the feed supplies viewing links and you have clipping rights, each new eligible video can wait under **Processing queue → Needs original**. Attach its creator-provided original, or sync the completed file as `VIDEO_ID.mp4` (MOV, MKV and WebM also work) into `data/originals-inbox`. Autopilot checks that folder every minute. A creator-provided RSS or Atom feed with direct video enclosures can supply originals automatically. Platform download permission is recorded separately.

## Connect TikTok

Use the TikTok developer portal to configure a desktop app, Login Kit and Content Posting API. Register the exact loopback callback shown in **Settings → Accounts → TikTok**. Choose **Enter credentials** to save the issued key and secret in the Windows-protected store, then connect the account. You can also import an existing credentials JSON with the fields below. Keep this file private.

```json
{"client_key":"your issued key","client_secret":"your issued secret","direct_approved":false,"analytics":false}
```

`video.upload` allows a supported creator-inbox transfer. Enable `direct_approved` only for a project TikTok has approved for Direct Post and reconnect to request the appropriate grant. The provider retrieves creator information and allowed privacy options before a direct post. Review the preview, edit the caption and confirm interactions, disclosures and music rights for that individual post. A private personal utility may only have inbox or export access. TikTok can restrict transfers or public visibility after authorization.

The local export works without a TikTok app or account. An inbox transfer is marked **In TikTok inbox**. Public status requires platform confirmation. Optional authorized video statistics require the `video.list` scope.

[TikTok content-sharing guidelines](https://developers.tiktok.com/docs/en/content-sharing-guidelines) · [File transfers](https://developers.tiktok.com/docs/en/content-posting-api-media-transfer-guide) · [Post status](https://developers.tiktok.com/docs/en/content-posting-api-reference-get-video-status)

## Files, storage and recovery

The local data directory contains `database`, `sources`, `transcripts`, `analysis`, `temporary`, `clips`, `thumbnails`, `exports`, `analytics`, `logs`, `models` and `configuration`. Use **Settings → Storage** to reserve free space, set original retention and back up the database. A zero-day retention setting keeps originals indefinitely. Regeneration requires the retained original.

To move the complete workspace, stop ClipEngine, copy the whole data directory, copy `.env.example` to `.env`, set `CLIPENGINE_DATA` to the copied directory and restart. Verify the library before removing an old copy. Database-only backups preserve records and checkpoints. Back up the entire data directory for recovery of the videos and models as well. Account credentials are protected with Windows DPAPI and tied to the Windows user. Reconnect accounts after moving to a different computer.

SQLite runs in WAL mode with transactional updates. Rendering uses intermediate files and atomic replacement. A single owner lock prevents a second worker from processing the same queue. Failed jobs retry with backoff. **Retry** uses the saved checkpoint. **Reprocess** starts a fresh analysis with the current settings. To intentionally change a completed clip's render, use **Clip details → Edit → Regenerate video**.

## Developer checks

Run from the project folder after setup.

```bat
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\python.exe -m pytest -q --pipeline --vertical
npm.cmd run build
```

The integration test imports the original example through the normal file endpoint. It uses local language and speech models, renders and decodes real MP4s, checks timestamped speech, checks queue entries and exercises byte-range playback and ZIP export. The test database is temporary. Provider transport and retry tests use isolated responses. A live platform upload requires the owner's approved credentials and explicit consent.

The source is organized into `backend/core.py` for storage and settings, `ingest.py` for acquisition, `speech.py` and `analysis.py` for local AI, `video.py` for rendering and QA, `worker.py` and `stages.py` for recovery, and `publishing.py` and `automation.py` for accounts and scheduling. The React/TypeScript interface is in `frontend`. FastAPI serves the production dashboard and local API together on loopback.
