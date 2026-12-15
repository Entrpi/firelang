"""A single example, from a written rule to two lights on a bridge."""
from evo_script import QUESTION,WORDS

INTRO=[QUESTION,WORDS[2]]
STORY=[
    "We wrote a tiny program. At seven, both lights should be on.",
    "Fire’s compiler translates our code into instructions a computer can follow.",
    "While we kept using Fire, an AI agent changed the translator itself.",
    "We tested three versions at a time.",
    "Each had to get the answers right.",
    "The one that used the fewest steps went on to the next round.",
    "Our lighting code never changed.",
    "Seventeen instructions became five.",
    "And at seven?",
    "Both lights came on.",
    "Fire double-checks the result. You decide what to keep.",
]
DIRECTION="""One British male natural history presenter telling an intriguing, human story to a friend. Warm, low, intimate, clear English with a sense of wonder. As if the whole story hangs on those two lights. A confident, conversational brisk pace of 165 to 175 words per minute. Make the one clause about the translator itself a little surprising. A moment of suspense on 'And at seven?' Then relief and a smile on 'Both lights came on.' Clear and assured at the close. Brief pauses of about half a second between paragraphs for editing. Read the English transcript exactly once, beginning immediately. Pronounce Fire like a flame and AI as the two letters. Only the transcript, no directions, music, effects, extra words or other voices."""

CLOSE="""One intimate, low British male storyteller narrating a natural history documentary. Ordinary, conversational British English. Easy to follow on a first hearing. Leave half a second of silence between paragraphs. Speak clearly and evenly, no rushing. A calm 150 words a minute. Say seventeen and five distinctly. Make the final question about seven an exciting moment of suspense. A sense of relief and wonder when both lights come on. End with quiet confidence. Fire sounds like a flame. Read only the exact transcript once. No stage directions, extra words, sound effects or music."""
if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser()
    p.add_argument('--record',action='store_true')
    p.add_argument('--ending',action='store_true')
    args=p.parse_args()
    if args.record:
        from town_voice import VOICE,take_for
        if VOICE!='Charon': raise SystemExit('Set TOWN_TTS_VOICE=Charon')
        script=STORY[4:] if args.ending else STORY[:4]
        take_for('## Voice direction\n'+(CLOSE if args.ending else DIRECTION)+'\n\n## Transcript\n'+'\n\n'.join(script),True,minimum=10)
    else:
        print('\n\n'.join(INTRO+STORY))
