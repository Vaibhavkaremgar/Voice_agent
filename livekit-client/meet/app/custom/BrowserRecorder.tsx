'use client';

import { useEffect, useRef } from 'react';
import { useLocalParticipant, useRoomContext } from '@livekit/components-react';
import { RoomEvent } from 'livekit-client';

const UPLOAD_URL = 'http://localhost:5001/upload-recording';
const MAX_RETRIES = 3;
const EGRESS_START_URL = '/api/record/start';
const EGRESS_STOP_URL = '/api/record/stop';

export function BrowserRecorder() {
  const room = useRoomContext();
  const { localParticipant } = useLocalParticipant();

  const recorderRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const renderRafRef = useRef<number | null>(null);
  const trackSyncIntervalRef = useRef<number | null>(null);
  const outputStreamRef = useRef<MediaStream | null>(null);
  const cameraVideoElRef = useRef<HTMLVideoElement | null>(null);
  const activeCameraTrackRef = useRef<MediaStreamTrack | null>(null);
  const stopRequestedRef = useRef(false);
  const modeRef = useRef<'egress' | 'browser' | null>(null);

  useEffect(() => {
    if (!localParticipant || !room.name) return;

    const roomName = room.name;
    let stopped = false;
    let disconnectUnsub: (() => void) | null = null;

    const findMicTrack = () => {
      for (const pub of localParticipant.audioTrackPublications.values()) {
        const mst = pub.track?.mediaStreamTrack;
        if (mst && mst.readyState === 'live') return mst;
      }
      return null;
    };

    const findLiveCameraTrack = () => {
      for (const pub of localParticipant.videoTrackPublications.values()) {
        if (pub.source !== 'camera' || pub.isMuted) continue;
        const mst = pub.track?.mediaStreamTrack;
        if (mst && mst.readyState === 'live') return mst;
      }
      return null;
    };

    const drawCanvasFrame = () => {
      if (!canvasRef.current) return;
      const canvas = canvasRef.current;
      const ctx = canvas.getContext('2d');
      if (!ctx) return;

      ctx.fillStyle = '#050505';
      ctx.fillRect(0, 0, canvas.width, canvas.height);

      const camVideo = cameraVideoElRef.current;
      const cameraTrack = activeCameraTrackRef.current;
      if (camVideo && cameraTrack && camVideo.readyState >= 2) {
        const scale = Math.max(canvas.width / camVideo.videoWidth, canvas.height / camVideo.videoHeight);
        const drawW = camVideo.videoWidth * scale;
        const drawH = camVideo.videoHeight * scale;
        const drawX = (canvas.width - drawW) / 2;
        const drawY = (canvas.height - drawH) / 2;
        ctx.drawImage(camVideo, drawX, drawY, drawW, drawH);
      } else {
        // Keep a valid video track even when camera is OFF.
        ctx.fillStyle = '#111827';
        ctx.fillRect(0, 0, canvas.width, canvas.height);
        ctx.fillStyle = '#f9fafb';
        ctx.font = '600 42px sans-serif';
        ctx.textAlign = 'center';
        ctx.fillText('Camera is off', canvas.width / 2, canvas.height / 2 - 10);
        ctx.font = '400 24px sans-serif';
        ctx.fillStyle = '#9ca3af';
        ctx.fillText('Interview recording continues', canvas.width / 2, canvas.height / 2 + 36);
      }

      renderRafRef.current = window.requestAnimationFrame(drawCanvasFrame);
    };

    const syncTracks = async () => {
      const nextCameraTrack = findLiveCameraTrack();
      if (nextCameraTrack !== activeCameraTrackRef.current) {
        activeCameraTrackRef.current = nextCameraTrack;
        if (!cameraVideoElRef.current) {
          const v = document.createElement('video');
          v.muted = true;
          v.playsInline = true;
          v.autoplay = true;
          cameraVideoElRef.current = v;
        }

        if (nextCameraTrack) {
          cameraVideoElRef.current.srcObject = new MediaStream([nextCameraTrack]);
          try {
            await cameraVideoElRef.current.play();
          } catch {
            // Browser may delay play; draw loop will retry with next sync tick.
          }
        } else if (cameraVideoElRef.current) {
          cameraVideoElRef.current.srcObject = null;
        }
      }

      const stream = outputStreamRef.current;
      if (!stream) return;

      const hasAudio = stream.getAudioTracks().length > 0;
      if (!hasAudio) {
        const micTrack = findMicTrack();
        if (micTrack) {
          stream.addTrack(micTrack);
        }
      }
    };

    const startBrowserFallback = async () => {
      if (stopped || recorderRef.current) return;

      modeRef.current = 'browser';
      console.warn(`BrowserRecorder: using browser fallback for room ${roomName}`);

      const mimeType =
        ['video/webm;codecs=vp9,opus', 'video/webm;codecs=vp8,opus', 'video/webm'].find((m) =>
          MediaRecorder.isTypeSupported(m),
        ) ?? '';

      const canvas = document.createElement('canvas');
      canvas.width = 1280;
      canvas.height = 720;
      canvasRef.current = canvas;

      const compositeStream = canvas.captureStream(30);
      outputStreamRef.current = compositeStream;

      await syncTracks();
      drawCanvasFrame();
      trackSyncIntervalRef.current = window.setInterval(() => {
        void syncTracks();
      }, 1000);

      let recorder: MediaRecorder;
      try {
        recorder = new MediaRecorder(compositeStream, {
          mimeType: mimeType || undefined,
          videoBitsPerSecond: 1_200_000,
        });
      } catch (e) {
        console.error('BrowserRecorder: MediaRecorder init failed:', e);
        return;
      }

      chunksRef.current = [];
      recorderRef.current = recorder;
      stopRequestedRef.current = false;

      recorder.ondataavailable = (e) => {
        if (e.data && e.data.size > 0) {
          chunksRef.current.push(e.data);
        }
      };

      recorder.onstop = async () => {
        const parts = chunksRef.current;
        chunksRef.current = [];
        if (parts.length === 0) {
          console.warn('BrowserRecorder: No data captured.');
          return;
        }

        const finalBlob = new Blob(parts, { type: recorder.mimeType || 'video/webm' });
        await uploadFinalRecording(finalBlob, roomName);
      };

      recorder.start();
      console.log(`Browser recording started for room: ${roomName}`);
    };

    const start = async () => {
      if (stopped || recorderRef.current) return;

      // Primary recording: server-side LiveKit egress.
      try {
        const res = await fetch(`${EGRESS_START_URL}?roomName=${encodeURIComponent(roomName)}`);
        if (res.ok || res.status === 409) {
          modeRef.current = 'egress';
          console.log(`Egress recording started for room: ${roomName}`);

          const onRoomDisconnected = () => {
            stopAndFinalize('room_disconnected');
          };
          room.on(RoomEvent.Disconnected, onRoomDisconnected);
          disconnectUnsub = () => room.off(RoomEvent.Disconnected, onRoomDisconnected);
          return;
        }

        console.warn(`BrowserRecorder: egress start returned HTTP ${res.status}, using browser fallback`);
        await startBrowserFallback();
      } catch (e) {
        console.warn('BrowserRecorder: failed to start egress, using browser fallback', e);
        await startBrowserFallback();
      }
    };

    const stopAndFinalize = (reason: string) => {
      if (stopRequestedRef.current) return;
      stopRequestedRef.current = true;

      if (modeRef.current === 'egress') {
        void fetch(`${EGRESS_STOP_URL}?roomName=${encodeURIComponent(roomName)}`, {
          keepalive: true,
        }).catch((e) => {
          console.warn('BrowserRecorder: failed to stop egress', e);
        });
        return;
      }

      const recorder = recorderRef.current;
      if (!recorder) return;
      if (recorder.state === 'recording') {
        console.log(`BrowserRecorder: stopping recorder (${reason})`);
        recorder.stop();
      }
    };

    const onPageHide = () => stopAndFinalize('pagehide');
    const onBeforeUnload = () => stopAndFinalize('beforeunload');
    window.addEventListener('pagehide', onPageHide);
    window.addEventListener('beforeunload', onBeforeUnload);

    void start();

    return () => {
      stopped = true;
      window.removeEventListener('pagehide', onPageHide);
      window.removeEventListener('beforeunload', onBeforeUnload);
      if (disconnectUnsub) disconnectUnsub();
      stopAndFinalize('component_unmount');
      recorderRef.current = null;
      modeRef.current = null;

      if (renderRafRef.current !== null) {
        cancelAnimationFrame(renderRafRef.current);
        renderRafRef.current = null;
      }
      if (trackSyncIntervalRef.current !== null) {
        window.clearInterval(trackSyncIntervalRef.current);
        trackSyncIntervalRef.current = null;
      }

      if (outputStreamRef.current) {
        for (const t of outputStreamRef.current.getTracks()) t.stop();
        outputStreamRef.current = null;
      }
      activeCameraTrackRef.current = null;
      if (cameraVideoElRef.current) {
        cameraVideoElRef.current.srcObject = null;
      }
      cameraVideoElRef.current = null;
      canvasRef.current = null;
    };
  }, [localParticipant, room]);

  return null;
}

async function uploadFinalRecording(data: Blob, roomName: string, attempt = 0): Promise<void> {
  const form = new FormData();
  form.append('video', data, `${roomName}_browser.webm`);
  form.append('room_name', roomName);

  try {
    const res = await fetch(UPLOAD_URL, { method: 'POST', body: form });
    if (!res.ok) {
      throw new Error(`HTTP ${res.status}`);
    }
    const info = await res.json();
    console.log(
      `Browser recording saved: ${roomName}_browser.webm (${info.size_mb ?? '?'} MB)`,
    );
  } catch (err) {
    if (attempt < MAX_RETRIES) {
      await sleep(1000 * (attempt + 1));
      return uploadFinalRecording(data, roomName, attempt + 1);
    }
    console.error(`BrowserRecorder: final upload failed after ${MAX_RETRIES} retries`, err);
  }
}

function sleep(ms: number) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}
