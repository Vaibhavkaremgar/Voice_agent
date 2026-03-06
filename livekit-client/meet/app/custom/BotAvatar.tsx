'use client';

import { useRemoteParticipants } from '@livekit/components-react';
import { useEffect } from 'react';

export function BotAvatar() {
  const participants = useRemoteParticipants();

  useEffect(() => {
    const injectFallback = () => {
      const tiles = document.querySelectorAll('.lk-participant-tile');
      
      tiles.forEach((tile) => {
        const identity = tile.getAttribute('data-lk-participant-identity') || '';
        const videoTrack = tile.querySelector('video');
        const hasVideo = videoTrack && videoTrack.readyState >= 2;
        
        // Hide default placeholder
        const placeholder = tile.querySelector('.lk-participant-placeholder');
        if (placeholder) {
          (placeholder as HTMLElement).style.display = 'none';
        }
        
        const isBot = identity.toLowerCase().startsWith('bot');
        
        if (!hasVideo) {
          tile.classList.add('no-video');
          
          if (isBot) {
            // Show bot avatar with name "Maya"
            if (!tile.querySelector('.bot-avatar-overlay')) {
              const overlay = document.createElement('div');
              overlay.className = 'bot-avatar-overlay';
              overlay.innerHTML = `
                <div style="display: flex; flex-direction: column; align-items: center; gap: 16px;">
                  <svg width="120" height="120" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
                    <circle cx="12" cy="12" r="11" fill="#5bb974"/>
                    <path d="M12 2C6.48 2 2 6.48 2 12s4.48 10 10 10 10-4.48 10-10S17.52 2 12 2zm0 3c1.66 0 3 1.34 3 3s-1.34 3-3 3-3-1.34-3-3 1.34-3 3-3zm0 14.2c-2.5 0-4.71-1.28-6-3.22.03-1.99 4-3.08 6-3.08 1.99 0 5.97 1.09 6 3.08-1.29 1.94-3.5 3.22-6 3.22z" fill="white"/>
                  </svg>
                  <div style="font-size: 22px; font-weight: 600; color: #ffffff;">Maya</div>
                </div>
              `;
              tile.appendChild(overlay);
            }
          } else {
            // Show centered name for regular participants
            if (!tile.querySelector('.participant-name-fallback')) {
              const nameElement = tile.querySelector('.lk-participant-name');
              const displayName = nameElement?.textContent || 'Participant';
              
              const fallback = document.createElement('div');
              fallback.className = 'participant-name-fallback';
              fallback.textContent = displayName;
              fallback.style.cssText = `
                position: absolute;
                top: 0;
                left: 0;
                width: 100%;
                height: 100%;
                display: flex;
                align-items: center;
                justify-content: center;
                font-size: 22px;
                font-weight: 600;
                color: #ffffff;
                z-index: 50;
              `;
              tile.appendChild(fallback);
            }
          }
        } else {
          tile.classList.remove('no-video');
          // Remove fallback elements when video is on
          const fallback = tile.querySelector('.participant-name-fallback');
          if (fallback) fallback.remove();
          const botOverlay = tile.querySelector('.bot-avatar-overlay');
          if (botOverlay && !isBot) botOverlay.remove();
        }
      });
    };

    const interval = setInterval(injectFallback, 500);
    injectFallback();

    return () => clearInterval(interval);
  }, [participants]);

  return null;
}
