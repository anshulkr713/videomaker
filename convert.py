import re

with open('script/ranasanga.md', 'r', encoding='utf-8') as f:
    text = f.read()

scenes_text = re.split(r'### \*\*\[', text)[1:]

out_md = '''# महाराणा सांगा — मेवाड़ का घायल सिंह

## META
- topic: Rana Sanga
- era: 16th Century
- language: hindi
- art_style: Rajput / Cinematic
- tone: Heroic-epic narration, slightly bardic
- target_duration: 15 min

## CHARACTERS
- राणा सांगा: A battle-hardened Rajput warrior king with one eye, one arm, and one crippled leg, covered in battle scars, wearing traditional 16th-century Mewar armor.
- बाबर: Mughal emperor in 16th-century central Asian armor.
- महमूद ख़िलजी: Malwa Sultan, regal but wounded, in royal 16th-century Islamic attire.

## SCENES
'''

scene_num = 1
for s in scenes_text:
    lines = s.strip().split('\n')
    header_line = lines[0]
    time_match = re.match(r'([^\]]+)\]\s*(.*)\*\*', header_line)
    if not time_match:
        time_match = re.match(r'([^\]]+)\]\s*(.*)', header_line)
        if not time_match:
            continue
    time_range = time_match.group(1).replace('–', '-').strip()
    scene_title = time_match.group(2).replace('*', '').strip()
    
    # Extract Narration (lines starting with >)
    narration_lines = [l.replace('>', '').strip() for l in lines[1:] if l.strip().startswith('>')]
    narration = '\n'.join(narration_lines).strip()
    
    # Extract Visual (lines starting with *()
    visual_lines = [l.replace('*(', '').replace(')*', '').strip() for l in lines[1:] if l.strip().startswith('*(')]
    visual = ' '.join(visual_lines).strip()
    if not visual:
        visual = f'Dramatic depiction of {scene_title}'
    
    out_md += f'\n### Scene {scene_num}\n'
    out_md += f'**TIME**: {time_range}\n'
    out_md += f'**VISUAL**: {visual}\n'
    out_md += f'**NARRATION**:\n{narration}\n'
    
    scene_num += 1

# Ensure directory exists
import os
os.makedirs('input/ranasanga', exist_ok=True)
with open('input/ranasanga/script.md', 'w', encoding='utf-8') as f:
    f.write(out_md)

print('Conversion successful!')
