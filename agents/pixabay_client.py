"""Pixabay API client for downloading video overlays."""

import os
import requests
from pathlib import Path

def download_overlay(query: str, dest_dir: Path) -> Path | None:
    """Download a video overlay from Pixabay.
    
    Args:
        query: Search term (e.g., "light rays", "film grain").
        dest_dir: Directory to save the downloaded file.
        
    Returns:
        Path to the downloaded file, or None if failed.
    """
    api_key = os.environ.get("PIXABAY_API_KEY")
    if not api_key:
        return None
        
    # Pixabay API endpoint for videos
    url = "https://pixabay.com/api/videos/"
    params = {
        "key": api_key,
        "q": query,
        "video_type": "film",
        "safesearch": "true",
        "per_page": 3
    }
    
    try:
        response = requests.get(url, params=params, timeout=10)
        response.raise_for_status()
        data = response.json()
        
        if not data.get("hits"):
            return None
            
        # Get the first result
        video_data = data["hits"][0]
        
        # Prefer medium or large quality
        videos = video_data.get("videos", {})
        video_url = None
        for quality in ["medium", "large", "small"]:
            if quality in videos and videos[quality].get("url"):
                video_url = videos[quality]["url"]
                break
                
        if not video_url:
            return None
            
        # Download the video
        print(f"    ⏳ Downloading '{query}' from Pixabay ({(videos.get('medium', {}).get('size', 0) / 1024 / 1024):.1f} MB)...")
        vid_response = requests.get(video_url, stream=True, timeout=30)
        vid_response.raise_for_status()
        
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest_path = dest_dir / f"{query}.mp4"
        
        with open(dest_path, "wb") as f:
            for chunk in vid_response.iter_content(chunk_size=8192):
                f.write(chunk)
                
        return dest_path
        
    except Exception as e:
        print(f"    ⚠ Pixabay download failed: {e}")
        return None
