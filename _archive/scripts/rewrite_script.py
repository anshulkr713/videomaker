import os
import sys
from pathlib import Path

# Add project root to sys.path so we can import agents
sys.path.insert(0, str(Path.cwd()))
from agents.gemini_client import GeminiClient, MODEL_PRO

with open('script/ranasanga.md', 'r', encoding='utf-8') as f:
    original_script = f.read()

with open('agents/prompts/scriptwriter.md', 'r', encoding='utf-8') as f:
    system_prompt = f.read()

user_prompt = f'''
Here is the original narration script for the Rana Sanga documentary.
Please rewrite this script into the strictly formatted Markdown structure required.
CRITICAL: Apply the dynamic visual pacing rule! Break the narration down into as many scenes as needed (40, 50, or more) to match the pacing of the words. Fast action = 3-4 images in 10 seconds. Emotional holds = 1 image for 30-40 seconds.

Original Script:
{original_script}
'''

client = GeminiClient()
try:
    print('Calling Gemini to intelligently rewrite and pace the script...')
    result = client.call(
        user_prompt,
        system=system_prompt,
        model=MODEL_PRO,
        temperature=0.7,
        max_tokens=8000
    )
    
    # Extract markdown block if present
    if '`markdown' in result:
        result = result.split('`markdown')[1].split('`')[0].strip()
        
    with open('input/ranasanga/script.md', 'w', encoding='utf-8') as f:
        f.write(result)
        
    print('Successfully rewritten script.md with dynamic pacing!')
except Exception as e:
    print(f'Error: {e}')
