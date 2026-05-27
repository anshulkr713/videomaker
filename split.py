import re
import os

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
    
    scene_title = time_match.group(2).replace('*', '').strip()
    
    # Extract Narration (lines starting with >)
    narration_lines = [l.replace('>', '').strip() for l in lines[1:] if l.strip().startswith('>')]
    
    # We will split narration_lines into chunks of ~1-3 lines each
    # to yield ~3-4 sub-scenes per original scene
    chunk_size = max(1, len(narration_lines) // 3)
    if chunk_size == 0:
        chunk_size = 1
        
    chunks = [narration_lines[i:i + chunk_size] for i in range(0, len(narration_lines), chunk_size)]
    
    # sometimes last chunk is just 1 line, let's merge it back if it's too short
    if len(chunks) > 1 and len(chunks[-1]) == 1 and len(narration_lines) > 3:
        chunks[-2].extend(chunks[-1])
        chunks = chunks[:-1]
    
    for i, chunk in enumerate(chunks):
        narration = '\n'.join(chunk).strip()
        visual = f'Dramatic depiction of {scene_title}, part {i+1}. Epic scale, highly detailed.'
        
        out_md += f'\n### Scene {scene_num}\n'
        # We don't have exact time ranges, so we just give a placeholder
        # The pipeline alignment will handle actual durations
        out_md += f'**TIME**: 00:00 - 00:00\n'
        out_md += f'**VISUAL**: {visual}\n'
        out_md += f'**NARRATION**:\n{narration}\n'
        
        scene_num += 1

with open('input/ranasanga/script.md', 'w', encoding='utf-8') as f:
    f.write(out_md)

print(f'Conversion successful! Generated {scene_num - 1} scenes.')
