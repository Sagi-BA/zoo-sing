"""The song library of the public site. A song is offered only with all of its licence details;
licensed/songs.json holds them, next to the files. A song marked "try": true is shown first, as an example
to try; the owner's own recordings go there."""
import json
from pathlib import Path

FIELDS=('file','title','creator','source','license','license_url','credit','added')
# Licences that let a song be joined to a video and shared. "No derivatives", "non commercial" and
# "share alike" ones are left out. OWN is the site's own work, PERMISSION is written permission.
ALLOWED=('CC0 1.0','CC BY 3.0','CC BY 4.0','OWN','PERMISSION')

def needs_credit_on_video(song):
    return song['license'].startswith('CC BY')

def problem(song,folder):
    """Why a song may not be offered, or nothing when it may."""
    missing=[field for field in FIELDS if not isinstance(song.get(field),str) or not song[field].strip()]
    if missing:return 'missing '+', '.join(missing)
    if song['license'] not in ALLOWED:return 'licence not allowed: '+song['license']
    if not song['license_url'].startswith('https://'):return 'licence link is not an https address'
    name=Path(song['file'])
    if name.name!=song['file'] or name.suffix.lower()!='.mp3' or not (folder/name).is_file():return 'no such mp3 file'
    # The credit is written onto the video with a Latin font.
    if needs_credit_on_video(song) and any(ord(c)>0x24f and c not in '–—‘’“”' for c in song['credit']):return 'credit must be in Latin letters'

def load(folder):
    """(songs that may be offered, what is wrong with the others)."""
    try:
        listing=json.loads((folder/'songs.json').read_text(encoding='utf-8'))
    except (OSError,ValueError):
        return [],['songs.json is missing or unreadable']
    good,bad=[],[]
    for song in listing:
        why=problem(song,folder)
        if why:bad.append(f"{song.get('file','?')}: {why}")
        else:good.append(song)
    return good,bad

def report_address(folder):
    """Where visitors report an infringement; empty until the owner chooses one."""
    try:
        return str(json.loads((folder/'site.json').read_text(encoding='utf-8')).get('report','')).strip()
    except (OSError,ValueError,AttributeError):
        return ''
