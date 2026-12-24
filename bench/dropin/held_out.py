# Nobody who tunes the tools may open, decode or print this file, person or agent. These are the held-out
# queries of bench_corpora.py. They show whether a gain on `dev` is general, and only while the one who
# tunes has never seen them (AGENTS.md rule 6). One that was seen is burnt: whoever keeps this file, and
# does no tuning, replaces it. Do not repeat a query in a commit message, a report or another file.
#
# They are packed so that a grep over this directory does not show them. To change one, run in this directory
#   python3 -B -c "import held_out as h; q = h.queries(); q['KEY'] = 'NEW'; print(h.pack(q))"
# and paste the output into PACKED. A key is the first argument of ask() in bench_corpora.py.
from base64 import b64decode, b64encode
import json
import zlib

PACKED = """
eNpNUGtrwjAU/SuXUEStfbgX2LnBYBv4Zfu+poyYxlqItyW9OtH635e0WzcIuSc355z7ODPZHFgCKfPmd2wGNsR96O8bltloVKGOwabUpIwls4
jzaJxXst0JnFgcTjkPx8Wp3dJOT1LgnLIIzoC+Dxd4eXu2uDYlEiBcnLEurZPQ/y2l0ApzYaKB6131ZGoOwddWGeV43i0sH2ARxzGMRuDNYQmc
IWd/quvZoPwp03QDGkV7g4B7rWsy9+6/UPRuVtgoQ697lFRW2M0rXFcouretqfVh10otsGh1uZac+/aw3704RkN5kqQiOH1m/jJ9Cj4szPxHx1
FHUtgMTi61yYNBmcbBIrPbk3XtdS3pau3y0xVuqmlIObt8Awm2fJ0=
"""


def queries():
    return json.loads(zlib.decompress(b64decode(PACKED)))


def pack(q):
    return b64encode(zlib.compress(json.dumps(q).encode(), 9)).decode()
