# MediaDrop
Private React/Vite + FastAPI downloader for authorized YouTube media. No database. Jobs live in memory; restart clears jobs and temporary output. One backend worker is required.

## InstaBox backend (Linux)
Upload the backend directory. In its terminal:

```sh
cd backend
sudo apt-get update
sudo apt-get install -y ffmpeg nodejs python3-venv
python3 -m venv .venv
.venv/bin/pip install -U -r requirements.txt
cp .env.example .env
```
Edit `.env`: set a long random ACCESS_CODE and FRONTEND_ORIGINS to your exact Vercel HTTPS URL (no trailing slash). Use `node --version` and install a supported Node version (22+ recommended) if the distro version is too old for yt-dlp. Run `bash start.sh`. Publish TCP port 8001 using the InstaBox UI or `instabox-port publish 8001 --name MediaDrop` if available. Use the resulting HTTPS URL. For persistent operation use the platform's supported process manager; alternatively `nohup bash start.sh > server.log 2>&1 &` for a trial (not guaranteed across restarts or suspension). Visit `/health` to check dependencies.

## Vercel frontend
Push the project to a private Git repository. Import into Vercel, select `frontend` as Root Directory, framework Vite, install `npm install`, build `npm run build`, output `dist`. Set VITE_API_URL to the published InstaBox HTTPS URL, no trailing slash. Deploy/redeploy. Set the exact resulting frontend origin in backend `.env` and restart backend. Never put ACCESS_CODE into a VITE variable; enter it in the page at runtime.

## Local testing
Backend: follow above dependency steps (on Windows use installed Python, FFmpeg and Node, `py -m venv .venv`, `.venv\Scripts\pip install -r requirements.txt`, `.venv\Scripts\python -m uvicorn main:app --port 8001`). Frontend: `cd frontend`, copy `.env.example` to `.env`, `npm install`, `npm run dev`. Open localhost:5173.

## Behavior and limits
Paste an individual video URL, enter access code, confirm permission, choose output, prepare and then Save. Browser controls final location. MP4 uses compatible MP4 video and M4A audio streams; some resolutions may be unavailable. MP3 bitrate does not improve source quality. Default 200 MB output cap, 30-minute video duration, three active/queued jobs, one processing worker, 12 total jobs, 30-minute expiry. Disk use can temporarily exceed output cap during merging; monitor disk. File URL is a random short-lived bearer token; do not share it. CORS is not authentication; access code protects job creation and polling. This is a private trial app, not a hardened public multi-user service. Do not use to bypass restrictions or download content without authorization. YouTube may reject cloud IPs or change extraction behavior; no guarantee of availability. Update yt-dlp with `.venv/bin/pip install -U 'yt-dlp[default]'`. InstaBox suspension, storage, bandwidth and proxy response limits may interrupt jobs. Do not expose the service publicly without additional rate limiting and resource controls.
