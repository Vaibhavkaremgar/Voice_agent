'use client';

import { useEffect, useState } from 'react';
import { useLocalParticipant } from '@livekit/components-react';

export function CameraMonitor() {
  const { localParticipant } = useLocalParticipant();
  const [cameraOn, setCameraOn] = useState(false);

  useEffect(() => {
    if (!localParticipant) return;

    const checkCamera = () => {
      let hasVideo = false;
      
      for (const pub of localParticipant.videoTrackPublications.values()) {
        if (pub.track && pub.track.source === 'camera') {
          hasVideo = !pub.isMuted;
          break;
        }
      }
      
      setCameraOn(hasVideo);
    };

    checkCamera();
    const interval = setInterval(checkCamera, 2000);

    return () => clearInterval(interval);
  }, [localParticipant]);

  if (cameraOn) return null;

  return (
    <div style={{
      position: 'fixed',
      top: '16px',
      left: '50%',
      transform: 'translateX(-50%)',
      backgroundColor: '#dc2626',
      color: 'white',
      padding: '12px 24px',
      borderRadius: '8px',
      zIndex: 9998,
      fontWeight: '600',
      boxShadow: '0 4px 12px rgba(0,0,0,0.3)',
    }}>
      ⚠️ Please turn on your camera to continue the interview
    </div>
  );
}
