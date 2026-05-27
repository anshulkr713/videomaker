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

# Keywords that indicate fast pacing (action/battle)
action_keywords = ['युद्ध', 'हमला', 'तलवार', 'तोप', 'तीर', 'मार', 'आक्रमण', 'कटे', 'रक्त', 'वीरगति', 'दौड़े', 'प्रहार']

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
    
    # Intelligently split narration
    chunks = []
    current_chunk = []
    
    for line in narration_lines:
        is_action = any(kw in line for kw in action_keywords)
        # If it's an action line, we make it its own fast-paced scene
        if is_action:
            if current_chunk:
                chunks.append(current_chunk)
                current_chunk = []
            chunks.append([line])
        else:
            current_chunk.append(line)
            # Hold up to 3 lines for slow pacing
            if len(current_chunk) >= 3:
                chunks.append(current_chunk)
                current_chunk = []
                
    if current_chunk:
        chunks.append(current_chunk)
    
    for i, chunk in enumerate(chunks):
        narration = '\n'.join(chunk).strip()
        if not narration: continue
        
        # Adjust visual description slightly
        is_action_chunk = any(any(kw in l for kw in action_keywords) for l in chunk)
        if is_action_chunk:
            visual = f'Action shot: {scene_title}. High energy, kinetic, intense.'
        else:
            visual = f'Cinematic establishing shot: {scene_title}. Emotional, dramatic lighting.'
            
        out_md += f'\n### Scene {scene_num}\n'
        out_md += f'**TIME**: 00:00 - 00:00\n'
        out_md += f'**VISUAL**: {visual}\n'
        out_md += f'**NARRATION**:\n{narration}\n'
        
        scene_num += 1

with open('input/ranasanga/script.md', 'w', encoding='utf-8') as f:
    f.write(out_md)

print(f'Successfully re-chunked entire original script into {scene_num - 1} scenes!')
