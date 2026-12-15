"""Alternate pickups for the first 112 frames of the Fire film."""
LINES=[
    "Our compiler had children.",
    "One of them took its job.",
    "What did these two lanterns inherit from a postage stamp?",
    "Our compiler had children. One of them took its job.",
    "These two lanterns inherited a trick from a postage stamp.",
    "What happens when your compiler evolves while you're using it?",
    "Our compiler had children. One of them replaced it.",
]
DIRECTION="""One British male voice, a natural history presenter. Low, intimate, clear, a little ominous. Close microphone. Deliver these separate opening lines in English, word for word. Start each one immediately, as if sharing a secret. Each should be a fresh take. A brief, darkly amused beat after children. Precisely articulate the word compiler. Give postage stamp a sense of mystery. Conversational pace, 155 words per minute. Leave 0.8 seconds of clean silence between paragraphs for the editor. No directions, headings, music, or other sounds."""

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser()
    p.add_argument('--record',action='store_true')
    if p.parse_args().record:
        from town_voice import take_for, VOICE
        if VOICE!='Charon': raise SystemExit('Set TOWN_TTS_VOICE=Charon')
        take_for('## Voice direction\n'+DIRECTION+'\n\n## Transcript\n'+'\n\n'.join(LINES),True,minimum=12)
    else:
        print('\n'.join(LINES))
