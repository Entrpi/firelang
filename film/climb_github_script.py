"""The first relay between two Fire compiler searches using GitHub."""
TAKE_LINES=[
    'Can an agent improve another agent’s code while it’s still waiting for review?',
    'We just did.',
    'Fire’s compiler turns your code into instructions a computer understands.',
    'For these two little programs, it needed thirty-four.',
    'Our first agent tried three changes.',
    'Every version had to pass three hundred and fifty-two checks.',
    'The winner needed just twenty-one instructions.',
    'The agent shared a tiny recipe on GitHub.',
    'While it was waiting for review, a second agent rebuilt the winner, checked the answers, and tried another round.',
    'Nine instructions.',
    'Same programs. Same answers.',
    'GitHub checked both recipes independently.',
    'That’s how Fire Climbs works.',
    'Anyone with access can build on a win.',
    'You decide what to run.',
]

LINES=[s.replace("agent rebuilt", "agent built") for s in TAKE_LINES]

DIRECTION="""One warm British male natural history presenter, close to the microphone in a quiet studio. Clear conversational English, looking a friend in the eye. Read precisely the transcript with no extra words or directions. Average 170 words per minute of speech. Leave a clean half second between paragraphs to allow editing. Make the opening question irresistible, then a quiet smile on ‘We just did.’ Say Fire like a flame, GitHub as Git Hub. Give each number weight. Build the excitement gently, take a breath and land ‘Nine instructions’ with quiet astonishment. End warmly, with a little emphasis on ‘You’. No other voices, sound effects, or music."""

if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument('--record',action='store_true')
    if parser.parse_args().record:
        import town_voice
        if town_voice.VOICE!='Charon': raise SystemExit('Set TOWN_TTS_VOICE=Charon')
        town_voice.OUT=town_voice.BUILD/'github-climb'
        town_voice.take_for('## Voice direction\n'+DIRECTION+'\n\n## Transcript\n'+'\n\n'.join(TAKE_LINES),True,minimum=23)
    else:
        print('\n\n'.join(LINES))
