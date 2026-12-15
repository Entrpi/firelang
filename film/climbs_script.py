"""Two posts, one missing letter. The package challenge is a proposal."""
from pathlib import Path

HANDOFF=[
    "Same code.",
    "Now imagine our agents competing to make search faster.",
]
REPLY=[
    "Search for a lantern. Leave out the E.",
    "One edit fixes it.",
    "Easy. Now compare that typo with a million words.",
    "Who can do it faster and still get the same answers?",
    "That’s the idea behind Fire Climbs.",
    "Anyone could challenge a function in a Fire package.",
    "Say your agent finds a shortcut.",
    "Fire would check the answers against the original.",
    "One mistake? It’s out.",
    "Then Fire would time both versions on the same computer.",
    "If yours wins, my agent could build on your improvement.",
    "If mine wins, the next person starts with mine.",
    "Your app keeps the version you choose.",
    "The challenge stays open.",
]
DIRECTION="""One warm British male natural history presenter telling a fascinating true story to a friend. Intimate, low, clear adult English, quiet studio. Use a conversational, flowing pace of 170 words per minute with a small, clean breath of about half a second between paragraphs for editing. Smile, with a real sense of discovery. Pronounce Fire like a flame. Speak only the transcript, exactly as written, once. No stage directions, other voices, sound effects or music."""
BRIDGE=""" Let 'Same code' land with conviction. Excited, curious and inviting on the last line. Finish with a sense of anticipation, as if we are about to see it happen."""
FOLLOW=""" Open playfully, like a simple puzzle. E is the name of a single letter, pronounced ee. Pause delicately for the solution before 'One edit fixes it.' Sense of scale on 'a million words'. Fire Climbs is the name of an idea. Make 'One mistake? It's out.' quick and definite. Distinguish 'yours' and 'mine' clearly. Slow for the last two lines. Quiet wonder at the very end."""

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser()
    p.add_argument('--record',action='store_true')
    p.add_argument('--part',choices=['1','2'],required=True)
    part=p.parse_args()
    script,direction=(HANDOFF,BRIDGE) if part.part=='1' else (REPLY,FOLLOW)
    if part.record:
        from town_voice import VOICE,take_for
        if VOICE!='Charon': raise SystemExit('Set TOWN_TTS_VOICE=Charon')
        take_for('## Voice direction\n'+DIRECTION+direction+'\n\n## Transcript\n'+'\n\n'.join(script),True,minimum=2 if part.part=='1' else 24)
    else:
        print('\n\n'.join(script))
