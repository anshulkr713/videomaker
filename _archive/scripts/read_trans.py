import sys
import json
sys.stdout.reconfigure(encoding='utf-8')
with open('output/ranasanga_v4/transcript.json', 'r', encoding='utf-8') as f:
    data = json.load(f)
words = []
for word in data:
    if 400 < word['start'] < 700:
        words.append(word['word'])
print(' '.join(words))
