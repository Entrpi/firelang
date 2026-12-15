"""The compiler's family tree. Offline unless explicitly recording a performance."""
WORDS=[
    "What if we could use natural selection",
    "to build a programming language?",
    "This is Fire. A programming language for AI agents.",
    "You write the rules. Fire checks the code your agent writes.",
    "The compiler turns that code into machine instructions.",
    "And the compiler itself? That's written in Fire, too.",
    "So we tried Darwinian evolution.",
    "We gave it two tiny programs. Pick a route. Count the stamps.",
    "Together, thirty-four instructions.",
    "An agent changed one compiler rule, three different ways.",
    "Each version had to pass three hundred and fifty-two tests.",
    "Fewest instructions wins.",
    "Twenty-one. That's our new parent.",
    "Next generation? Nine.",
    "One more round. Nothing beat nine.",
    "Same programs. Same answers. Twenty-five instructions gone.",
    "Imagine building a language this way.",
    "You set the goal. Agents evolve the compiler.",
]
DIRECTION="""One voice, speaking English. Read only the transcript below, absolutely verbatim. A British natural history presenter telling a dark, startling true story, low intimate voice in a quiet room. Close mic, conversational, with restrained intensity. Start abruptly with a secret. Let the first question hang in the air. Let the story build in pace, emphasizing Twenty-one, Nine, then slow down with quiet wonder for the last two lines. Sound like a living person. Pronounce Fire like a flame, and the letters A I. Aim for 165 words per minute with a clean half second of silence after each paragraph for editing. No music or other sounds. Never say the directions or headings."""
QUESTION=' '.join(WORDS[:2])
OPEN_DIRECTION='''One British male narrator, a natural history documentary presenter, speaking intimate, clear English into a close microphone. A little ominous at first. Let the curiosity grow as you ask this single question, with distinct emphasis on natural selection, and land with genuine wonder on programming language. One continuous four-second read, about 170 words per minute. Start straight away. Speak only the exact question once. No music or effects.'''
if __name__=='__main__':
    import argparse
    from town_voice import take_for,VOICE
    parser=argparse.ArgumentParser()
    parser.add_argument('--record',action='store_true')
    parser.add_argument('--opening',action='store_true')
    args=parser.parse_args()
    if not args.record: print(QUESTION if args.opening else '\n'.join(WORDS))
    else:
        if VOICE!='Charon': raise SystemExit('Set TOWN_TTS_VOICE=Charon')
        if args.opening:
            take_for('## Voice direction\n'+OPEN_DIRECTION+'\n\n## Transcript\n'+QUESTION,True,minimum=2)
        else:
            take_for('## Voice direction\n'+DIRECTION+'\n\n## Transcript\n'+'\n\n'.join(WORDS),True,minimum=30)

PICKUPS=[
    "The compiler turns that code into instructions your computer runs.",
    "And the compiler itself? That's written in Fire, too.",
    "When can the processor skip a trip to memory?",
    "The version with the fewest instructions wins.",
]

STORY=[
    "Think of the tests as their environment.",
    "An agent changed one rule in the compiler, three different ways.",
    "When could it skip a trip to memory?",
    "Every child had to pass the same three hundred and fifty-two tests.",
    "Of the ones that passed, we kept the one that produced the smallest code.",
    "That one improved the route.",
    "Its children inherited that trick. One learned to handle postage, too.",
    "Now here's the part I love.",
    "While they evolved, we kept using Fire.",
    "In the very same session, we were building a third program.",
    "At seven in the evening, two lanterns should come on.",
    "None of the compilers had trained on this.",
    "The winner took over on the next build.",
    "Same two lights. Less code.",
    "Imagine building a language this way.",
    "You set the rules. Agents evolve the compiler while you work.",
]
