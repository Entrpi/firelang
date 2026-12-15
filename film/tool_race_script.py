"""A spoken coda for Fire Climbs, with the five measured utility comparisons."""
LINES=[
    'So we put five Fire tools to the test.',
    'First time around, we lost all five.',
    'We changed how they worked, checked the answers, and timed them again.',
    'This time, Fire won all five.',
    'Adding up a million rows went from eighty milliseconds to eight.',
    'And now you can use that faster code in Fire itself.',
    'One line. The exact same answer.',
    'Next, how do you check another agent’s work?',
]
STYLE="""One warm British male natural history presenter speaking to a friend in a quiet studio. Low, clear English with restrained excitement. Keep a crisp conversational pace of about 185 words a minute. Speak only the transcript exactly as written. Pause for a short, clean half second between paragraphs to allow editing. Fire is pronounced like a flame. A little dry humour when you say 'lost all five'. Quiet delight on 'won all five'. Emphasize the contrast between 'eighty' and 'eight', pronounce each clearly. Keep the final question light and inviting. No other voices, stage directions, music, extra words or effects."""
if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument('--record',action='store_true')
    if parser.parse_args().record:
        from town_voice import VOICE,take_for
        if VOICE!='Charon': raise SystemExit('Set TOWN_TTS_VOICE=Charon')
        take_for('## Voice direction\n'+STYLE+'\n\n## Transcript\n'+'\n\n'.join(LINES),True,minimum=10)
    else:
        print('\n\n'.join(LINES))
