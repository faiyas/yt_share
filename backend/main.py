import os, re, time, uuid, shutil, threading, secrets
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, Header
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel
from dotenv import load_dotenv
import yt_dlp
load_dotenv()
ROOT=Path(os.getenv('DOWNLOAD_DIR','downloads')).resolve(); ROOT.mkdir(exist_ok=True,parents=True)
LIMIT=int(os.getenv('MAX_MB','200'))*1024*1024
TTL=int(os.getenv('TTL_SECONDS','1800')); MAX_DURATION=int(os.getenv('MAX_DURATION','1800'))
KEY=os.getenv('ACCESS_CODE',''); jobs={}; lock=threading.RLock(); pool=ThreadPoolExecutor(max_workers=1); stop=threading.Event()
def cleanup():
    while not stop.wait(30):
        with lock:
            for k,j in list(jobs.items()):
                if j['state'] in ('ready','error') and time.time()-j['updated']>TTL:
                    shutil.rmtree(ROOT/k,ignore_errors=True); jobs.pop(k,None)
@asynccontextmanager
async def lifespan(app):
    for p in ROOT.iterdir():
        if p.is_dir() and re.fullmatch(r'[a-f0-9]{32}',p.name): shutil.rmtree(p,ignore_errors=True)
    stop.clear(); threading.Thread(target=cleanup,daemon=True).start()
    yield
    stop.set()
app=FastAPI(title='Media Downloader',lifespan=lifespan)
app.add_middleware(CORSMiddleware,allow_origins=[o.strip().rstrip('/') for o in os.getenv('FRONTEND_ORIGINS','http://localhost:5173,https://yt-share-nine.vercel.app').split(',') if o.strip()],allow_methods=['GET','POST'],allow_headers=['Content-Type','X-Access-Code'])
class Request(BaseModel):
    url:str
    format:str='mp4'
    quality:int=720
    authorized:bool=False

def auth(code):
    if not KEY: raise HTTPException(503,'Configure ACCESS_CODE on the backend first.')
    if not secrets.compare_digest(code or '',KEY): raise HTTPException(401,'Incorrect access code.')
def canonical(url):
    from urllib.parse import urlparse,parse_qs
    p=urlparse(url.strip()); host=p.hostname or ''; vid=''
    if p.scheme not in ('http','https'): raise HTTPException(400,'Enter a valid YouTube URL.')
    if host=='youtu.be': vid=p.path.strip('/')
    elif host in ('youtube.com','www.youtube.com','m.youtube.com','music.youtube.com'):
        if p.path=='/watch': vid=parse_qs(p.query).get('v',[''])[0]
        elif p.path.startswith(('/shorts/','/live/')): vid=p.path.split('/')[2]
    if not re.fullmatch(r'[A-Za-z0-9_-]{11}',vid): raise HTTPException(400,'Only individual YouTube video links are supported.')
    return 'https://www.youtube.com/watch?v='+vid

def opts(): return {'quiet':True,'no_warnings':True,'noplaylist':True,'socket_timeout':20,'retries':2,'fragment_retries':2,'js_runtimes':{'node':{}}}
def update(k,**kw):
    with lock: jobs[k].update(kw,updated=time.time())
def run(k,url,fmt,q):
    folder=ROOT/k; folder.mkdir(); update(k,state='fetching',message='Checking video')
    try:
        with yt_dlp.YoutubeDL(opts()) as y: info=y.extract_info(url,download=False)
        if info.get('is_live') or not info.get('duration') or info['duration']>MAX_DURATION: raise ValueError('Live videos or videos over the duration limit are not supported.')
        update(k,title=info.get('title','Video'),state='downloading',message='Downloading media')
        def progress(d):
            size=0
            for p in folder.iterdir():
                try:
                    if p.is_file(): size+=p.stat().st_size
                except FileNotFoundError: pass
            if size>LIMIT: raise ValueError('Download exceeds storage limit.')
            if d['status']=='downloading':
                total=d.get('total_bytes') or d.get('total_bytes_estimate') or 0
                update(k,progress=min(95,round(100*d.get('downloaded_bytes',0)/total,1)) if total else 0,speed=d.get('speed') or 0,eta=d.get('eta'),message='Downloading media')
            elif d['status']=='finished': update(k,state='processing',message='Processing media')
        o=opts()|{'outtmpl':str(folder/'media.%(ext)s'),'max_filesize':LIMIT,'progress_hooks':[progress],'concurrent_fragment_downloads':3,'restrictfilenames':True}
        if fmt=='mp3': o.update(format='bestaudio/best',postprocessors=[{'key':'FFmpegExtractAudio','preferredcodec':'mp3','preferredquality':str(q)}])
        else: o.update(format=f'bestvideo[height<={q}][ext=mp4]+bestaudio[ext=m4a]/best[height<={q}][ext=mp4]/bestvideo[height<={q}]+bestaudio/best[height<={q}]',merge_output_format='mp4')
        with yt_dlp.YoutubeDL(o) as y: y.download([url])
        path=folder/f'media.{fmt}'
        if not path.is_file() or path.stat().st_size>LIMIT: raise ValueError('No compatible output or file exceeds limit.')
        update(k,state='ready',progress=100,message='Ready to save',size=path.stat().st_size)
    except Exception as e:
        shutil.rmtree(folder,ignore_errors=True); update(k,state='error',message=str(e)[:400])
@app.get('/')
@app.get('/health')
def health(): return {'status':'ok','ffmpeg':bool(shutil.which('ffmpeg')),'node':bool(shutil.which('node')),'configured':bool(KEY)}
@app.post('/api/jobs')
def create(r:Request,x_access_code:str=Header(default='')):
    auth(x_access_code); url=canonical(r.url)
    if not r.authorized: raise HTTPException(400,'Confirm permission to download.')
    if r.format not in ('mp3','mp4') or r.quality not in ({128,192,256,320} if r.format=='mp3' else {360,480,720,1080}): raise HTTPException(400,'Invalid format or quality.')
    with lock:
        if len(jobs)>=12 or sum(j['state'] not in ('ready','error') for j in jobs.values())>=3: raise HTTPException(429,'Queue full. Try later.')
        k=uuid.uuid4().hex; jobs[k]={'state':'queued','progress':0,'message':'Queued','format':r.format,'updated':time.time()}; pool.submit(run,k,url,r.format,r.quality)
    return {'id':k}
@app.get('/api/jobs/{k}')
def status(k:str,x_access_code:str=Header(default='')):
    auth(x_access_code)
    with lock:
        if k not in jobs: raise HTTPException(404,'Job expired or not found.')
        return dict(jobs[k])
@app.get('/api/jobs/{k}/file')
def file(k:str):
    # Unguessable job ID acts as a short-lived bearer download link.
    with lock:
        j=jobs.get(k)
        if not j or j['state']!='ready': raise HTTPException(404,'File unavailable.')
        j['updated']=time.time(); fmt=j['format']; name=re.sub(r'[^\w .-]','_',j.get('title') or 'media').strip(' .')[:100] or 'media'
        return FileResponse(ROOT/k/f'media.{fmt}',filename=f'{name}.{fmt}',media_type='audio/mpeg' if fmt=='mp3' else 'video/mp4',headers={'Cache-Control':'no-store','Referrer-Policy':'no-referrer'})
