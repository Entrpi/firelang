"""The code you write today could run faster tomorrow."""
from simple_script import INTRO

STORY=[
    "The code you write today could run faster tomorrow.",
    "Without you changing a line.",
    "Take these lights. At seven, both should be on.",
    "Fire’s compiler turns that rule into steps your computer follows.",
    "In our experiment, an AI agent suggested a change to the compiler.",
    "Fire tested different versions.",
    "Of those that passed, the one with the fewest steps became the starting point for the next round.",
    "Seconds later, we rebuilt the same code.",
    "We timed the lighting rule.",
    "It took thirty-one percent less time to run.",
    "Your code stayed the same.",
    "Fire evolved.",
]
DIRECTION="""Warm, intimate British male natural history documentary narrator. A clear, low voice, sharing something remarkable that really happened with a friend. A brisk, flowing conversational pace of 170 words a minute. Keep it very human, subtle and curious, with a flicker of wonder. Give the first two lines the thrill of a discovery. Make the explanation clear and easy, like talking to an interested child. Hit 'seconds later' with quiet surprise. Emphasise 'thirty-one percent less time' with a little space around it. Let the final two lines settle. Speak the transcript once, exactly as written. Fire sounds like a flame, AI is two letters. Leave a short clean gap of roughly half a second between paragraphs for editing. No directions, music, effects or other words."""

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser()
    p.add_argument('--record',action='store_true')
    args=p.parse_args()
    if args.record:
        from town_voice import VOICE,take_for
        if VOICE!='Charon': raise SystemExit('Set TOWN_TTS_VOICE=Charon')
        take_for('## Voice direction\n'+DIRECTION+'\n\n## Transcript\n'+'\n\n'.join(STORY),True,minimum=24)
    else:
        print('\n\n'.join(INTRO+STORY))
