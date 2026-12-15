"""A short cut from the finished film. No re-rendering or extra speech generation."""
import subprocess
from eleven import MOVIE

FILM = MOVIE.with_name(MOVIE.stem+'-3D.mp4')
TEASER = FILM.with_name(FILM.stem+'-Preview.mp4')


def preview():
    # End the first three excerpts in the gaps between sentences.
    clips = [(0,120), (218,297), (360,433), (764,846), (1025,1100)]
    filters = []
    sources = []
    for i,(a,b) in enumerate(clips):
        filters.append(f'[0:v]trim=start_frame={a}:end_frame={b},setpts=PTS-STARTPTS[v{i}]')
        filters.append(f'[0:a]atrim=start_sample={a*2000}:end_sample={b*2000},asetpts=PTS-STARTPTS,'
                       f'afade=in:d=0.012,afade=out:st={(b-a)/24-.052}:d=0.05[a{i}]')
        sources.append(f'[v{i}][a{i}]')
    filters.append(''.join(sources)+f'concat=n={len(clips)}:v=1:a=1[cut][mix]')
    filters.append('[cut]scale=1280:720:flags=lanczos[out]')
    subprocess.run(['ffmpeg','-v','error','-y','-i',FILM,'-filter_complex',';'.join(filters),
        '-map','[out]','-map','[mix]','-c:v','libx264','-pix_fmt','yuv420p','-crf','17',
        '-c:a','aac','-b:a','192k','-movflags','+faststart',TEASER],check=True)

    # A compact loop of the two performances and the push through the town.
    palette = ("select='between(n,68,113)+between(n,255,296)+between(n,803,845)+between(n,1040,1073)',"
               'setpts=N/24/TB,fps=12,scale=448:252:flags=lanczos,split[o][q];'
               '[q]palettegen=max_colors=192[p];[o][p]paletteuse=dither=bayer:bayer_scale=3')
    subprocess.run(['ffmpeg','-v','error','-y','-i',FILM,'-vf',palette,
                    '-an','-loop','0',TEASER.with_suffix('.gif')],check=True)


if __name__=='__main__':
    preview()
