"""Check the encoded cut against the reviewed performances and frame cues."""
import json
from pathlib import Path
from subprocess import check_output

import numpy as np
from scipy import signal


def verify(movie: Path, track=None):
    from late_voice import CUT, FPS, HITS, RATE
    if track is None:
        import late_voice as track
    LINES, SECONDS, SUBS, performance = track.LINES, track.SECONDS, track.SUBS, track.performance
    from voices import stamp

    streams=json.loads(check_output(['ffprobe','-v','error','-show_streams','-of','json',movie]))['streams']
    video,=[s for s in streams if s['codec_type']=='video']
    sound,=[s for s in streams if s['codec_type']=='audio']
    if any(float(s['start_time'])!=0 or float(s['duration'])!=SECONDS for s in (video,sound)):
        raise ValueError('Audio and picture must cover the full timeline from zero')
    if (video['width'],video['height'],video['avg_frame_rate'],int(video['nb_frames']))!=(
            1920,1080,f'{FPS}/1',FPS*SECONDS):
        raise ValueError('Unexpected picture dimensions, rate or frame count')
    hz=int(sound['sample_rate'])
    if (hz,sound['channels'])!=(48000,2):
        raise ValueError('Expected stereo audio at 48 kHz')
    srt=''.join(f'{i}\n{stamp(a)} --> {stamp(b)}\n{text}\n\n'
                for i,(a,b,_,text) in enumerate(SUBS,1))
    if movie.with_suffix('.srt').read_text()!=srt:
        raise ValueError('Check dialogue, knock cue and subtitle timing')

    ff=['ffmpeg','-v','error','-nostdin']
    raw=check_output(ff+['-i',movie,'-vn','-f','f32le','-'])
    mix=np.frombuffer(raw,'<f4').reshape(-1,2)[:SECONDS*hz]
    if len(mix)!=SECONDS*hz or not np.isfinite(mix).all():
        raise ValueError('Incomplete or invalid decoded mix')

    # Isolate speech above the low score. Allow a small acoustic delay at the door.
    band=signal.butter(3,(350,3600),fs=RATE,btype='bandpass',output='sos')
    dry=signal.sosfilt(band,performance())
    mono=signal.sosfilt(band,signal.resample_poly(mix.mean(axis=1),RATE,hz))
    for a,b,_,text in LINES:
        region=slice(round(a*RATE),round(b*RATE))
        x,y=dry[region],mono[region]
        corr=signal.correlate(y,x,mode='full')
        lag=np.argmax(abs(corr))-len(x)+1
        if abs(lag)>.015*RATE or abs(corr).max()<=.4*np.linalg.norm(x)*np.linalg.norm(y):
            raise ValueError(f'Check voice sync at {a}s for {text}')

    def rms(x): return np.sqrt(np.mean(x*x))
    for frame in HITS:
        k=round(frame*hz/FPS)
        before=rms(mix[k-hz//12:k-hz//100])
        if rms(mix[k:k+hz//40])<max(.025,2*before):
            raise ValueError(f'Missing or indistinct knock at frame {frame}')

    # Leave a short margin for AAC overlap at the edges of the eight black frames.
    if abs(mix[CUT*hz//FPS+hz//80:(CUT+8)*hz//FPS-hz//80]).max()>.001:
        raise ValueError('Check silence across the cut')
    black=check_output(ff+['-ss',str(CUT/FPS),'-i',movie,'-frames:v','8','-an',
                           '-pix_fmt','gray','-f','rawvideo','-'])
    if len(black)!=8*1920*1080 or np.frombuffer(black,'u1').max()>6:
        raise ValueError(f'Expected eight black frames from {CUT}')
    print(f'{len(LINES)} voice cues, {len(SUBS)} captions, knocks at {HITS} and silent cut verified.')
