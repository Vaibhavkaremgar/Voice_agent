'use client';

import type {
  MessageDecoder,
  MessageEncoder,
  TrackReferenceOrPlaceholder,
  WidgetState,
} from '@livekit/components-core';
import { isEqualTrackRef, isTrackReference, isWeb, log } from '@livekit/components-core';
import {
  CarouselLayout,
  Chat,
  ConnectionQualityIndicator,
  ConnectionStateToast,
  ControlBar,
  FocusLayout,
  FocusLayoutContainer,
  FocusToggle,
  GridLayout,
  LayoutContextProvider,
  ParticipantTile,
  RoomAudioRenderer,
  TrackMutedIndicator,
  VideoTrack,
  useCreateLayoutContext,
  useIsMuted,
  useParticipantInfo,
  usePinnedTracks,
  useParticipantContext,
  useTrackRefContext,
  useTracks,
  useRoomContext,
} from '@livekit/components-react';
import { RoomEvent, Track, type Participant } from 'livekit-client';
import Image from 'next/image';
import * as React from 'react';
import type { MessageFormatter } from '@livekit/components-react';

export interface MeetVideoConferenceProps extends React.HTMLAttributes<HTMLDivElement> {
  localDisplayName?: string;
  chatMessageFormatter?: MessageFormatter;
  chatMessageEncoder?: MessageEncoder;
  chatMessageDecoder?: MessageDecoder;
  SettingsComponent?: React.ComponentType;
}

type TranscriptPayload = {
  type?: string;
  speaker?: string;
  text?: string;
  timestamp?: string;
};

type TranscriptEntry = {
  speaker: string;
  text: string;
  timestamp: string;
};

function toSpeakerLabel(rawSpeaker: string): string {
  const speaker = rawSpeaker.toLowerCase().trim();
  if (speaker === 'candidate') return 'Candidate';
  if (speaker === 'bot' || speaker === 'interviewer') return 'Interviewer';
  if (!speaker) return 'Speaker';
  return speaker.charAt(0).toUpperCase() + speaker.slice(1);
}

function isBotParticipant(participant: Participant): boolean {
  const identity = participant.identity.toLowerCase();
  const name = (participant.name ?? '').toLowerCase();

  if (identity.startsWith('bot') || name.includes('bot') || name.includes('maya')) {
    return true;
  }

  const metadata = participant.metadata;
  if (!metadata) {
    return false;
  }

  try {
    const parsed = JSON.parse(metadata) as Record<string, unknown>;
    return (
      parsed.isBot === true ||
      parsed.is_bot === true ||
      parsed.role === 'bot' ||
      parsed.type === 'bot'
    );
  } catch {
    return metadata.toLowerCase().includes('bot');
  }
}

function tryReadNameFromMetadata(metadata: string | undefined): string | undefined {
  if (!metadata) return undefined;
  try {
    const parsed = JSON.parse(metadata) as Record<string, unknown>;
    const fields = ['displayName', 'fullName', 'candidateName', 'participantName', 'name'];
    for (const key of fields) {
      const value = parsed[key];
      if (typeof value === 'string' && value.trim()) {
        return value.trim();
      }
    }
  } catch {
    return undefined;
  }
  return undefined;
}

function humanizeIdentity(identity: string): string {
  const baseIdentity = identity.split('__')[0] ?? identity;
  const withoutDomain = baseIdentity.includes('@') ? baseIdentity.split('@')[0] : baseIdentity;
  const normalized = withoutDomain.replace(/[._-]+/g, ' ').trim();
  if (!normalized) return 'Participant';
  return normalized
    .split(' ')
    .filter(Boolean)
    .map((part) => part[0].toUpperCase() + part.slice(1))
    .join(' ');
}

function resolveDisplayName(
  isBot: boolean,
  isLocalParticipant: boolean,
  localDisplayName: string | undefined,
  name: string | undefined,
  identity: string,
  metadata: string | undefined,
): string {
  if (isBot) return 'Maya';
  if (isLocalParticipant && localDisplayName?.trim()) return localDisplayName.trim();
  if (name?.trim()) return name.trim();
  const metadataName = tryReadNameFromMetadata(metadata);
  if (metadataName) return metadataName;
  return humanizeIdentity(identity);
}

function MeetParticipantTileContent({ localDisplayName }: { localDisplayName?: string }) {
  const participant = useParticipantContext();
  const trackRef = useTrackRefContext();
  const isVideoMuted = useIsMuted(trackRef);
  const participantInfo = useParticipantInfo({ participant });

  const isBot = React.useMemo(() => isBotParticipant(participant), [participant]);
  const uiName = React.useMemo(
    () =>
      resolveDisplayName(
        isBot,
        participant.isLocal,
        localDisplayName,
        participantInfo.name,
        participantInfo.identity,
        participantInfo.metadata,
      ),
    [
      isBot,
      localDisplayName,
      participant.isLocal,
      participantInfo.identity,
      participantInfo.metadata,
      participantInfo.name,
    ],
  );

  const showVideo =
    !isBot &&
    isTrackReference(trackRef) &&
    (trackRef.publication?.kind === 'video' ||
      trackRef.source === Track.Source.Camera ||
      trackRef.source === Track.Source.ScreenShare);

  return (
    <>
      {showVideo ? <VideoTrack trackRef={trackRef} /> : null}

      {isBot || isVideoMuted ? (
        <div className={`meet-tile-fallback${isBot ? ' is-bot' : ''}`}>
          {isBot ? (
            <Image
              src="/images/bot_avatar.png"
              alt={uiName}
              width={92}
              height={92}
              className="meet-bot-avatar"
              priority={false}
            />
          ) : (
            <div className="meet-user-avatar">{uiName.charAt(0).toUpperCase()}</div>
          )}
          <div className="meet-fallback-name">{uiName}</div>
        </div>
      ) : null}

      <div className="lk-participant-metadata">
        <div className="lk-participant-metadata-item">
          <TrackMutedIndicator
            trackRef={{
              participant,
              source: Track.Source.Microphone,
            }}
            show="muted"
          />
          <span className="lk-participant-name">{uiName}</span>
        </div>
        <ConnectionQualityIndicator className="lk-participant-metadata-item" />
      </div>
      <FocusToggle trackRef={trackRef} />
    </>
  );
}

export function MeetVideoConference({
  localDisplayName,
  chatMessageFormatter,
  chatMessageDecoder,
  chatMessageEncoder,
  SettingsComponent,
  ...props
}: MeetVideoConferenceProps) {
  const room = useRoomContext();
  const [widgetState, setWidgetState] = React.useState<WidgetState>({
    showChat: false,
    unreadMessages: 0,
    showSettings: false,
  });
  const [transcriptEntries, setTranscriptEntries] = React.useState<TranscriptEntry[]>([]);
  const seenTranscriptKeys = React.useRef(new Set<string>());
  const lastAutoFocusedScreenShareTrack = React.useRef<TrackReferenceOrPlaceholder | null>(null);

  const tracks = useTracks(
    [
      { source: Track.Source.Camera, withPlaceholder: true },
      { source: Track.Source.ScreenShare, withPlaceholder: false },
    ],
    { updateOnlyOn: [RoomEvent.ActiveSpeakersChanged], onlySubscribed: false },
  );

  const layoutContext = useCreateLayoutContext();
  const screenShareTracks = tracks
    .filter(isTrackReference)
    .filter((track) => track.publication.source === Track.Source.ScreenShare);
  const focusTrack = usePinnedTracks(layoutContext)?.[0];
  const carouselTracks = tracks.filter((track) => !isEqualTrackRef(track, focusTrack));

  const appendTranscriptEntry = React.useCallback((entry: TranscriptEntry) => {
    const key = `${entry.timestamp}|${entry.speaker}|${entry.text}`;
    if (seenTranscriptKeys.current.has(key)) return;
    seenTranscriptKeys.current.add(key);
    setTranscriptEntries((prev) => [...prev, entry]);
  }, []);

  React.useEffect(() => {
    const onDataReceived = (
      payload: Uint8Array,
      participant?: Participant,
      _kind?: unknown,
      topic?: string,
    ) => {
      if (topic !== 'transcript') return;

      try {
        const decoded = new TextDecoder().decode(payload);
        const parsed = JSON.parse(decoded) as TranscriptPayload;
        if (parsed.type !== 'transcript') return;

        const text = (parsed.text ?? '').trim();
        if (!text) return;
        const speaker = parsed.speaker ?? participant?.identity ?? 'speaker';
        appendTranscriptEntry({
          speaker: toSpeakerLabel(speaker),
          text,
          timestamp: parsed.timestamp ?? new Date().toISOString(),
        });
      } catch (error) {
        log.debug('Failed to parse transcript payload', { error });
      }
    };

    room.on(RoomEvent.DataReceived, onDataReceived);
    return () => {
      room.off(RoomEvent.DataReceived, onDataReceived);
    };
  }, [appendTranscriptEntry, room]);

  React.useEffect(() => {
    let cancelled = false;

    const loadFromSession = async () => {
      try {
        const roomName = room.name;
        if (!roomName) return;

        const resp = await fetch(
          `http://localhost:5001/api/transcript/live?room_name=${encodeURIComponent(roomName)}`,
        );
        if (!resp.ok) return;

        const data = (await resp.json()) as {
          transcript?: Array<{ speaker?: string; text?: string; timestamp?: string }>;
        };
        if (cancelled || !Array.isArray(data.transcript)) return;

        for (const row of data.transcript) {
          const text = (row.text ?? '').trim();
          if (!text) continue;
          appendTranscriptEntry({
            speaker: toSpeakerLabel(row.speaker ?? 'speaker'),
            text,
            timestamp: row.timestamp ?? new Date().toISOString(),
          });
        }
      } catch {
        // Keep UI functional even if bot-manager is not reachable.
      }
    };

    void loadFromSession();
    const timer = window.setInterval(() => {
      void loadFromSession();
    }, 1500);

    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [appendTranscriptEntry, room.name]);

  React.useEffect(() => {
    if (
      screenShareTracks.some((track) => track.publication.isSubscribed) &&
      lastAutoFocusedScreenShareTrack.current === null
    ) {
      log.debug('Auto set screen share focus:', { newScreenShareTrack: screenShareTracks[0] });
      layoutContext.pin.dispatch?.({ msg: 'set_pin', trackReference: screenShareTracks[0] });
      lastAutoFocusedScreenShareTrack.current = screenShareTracks[0];
    } else if (
      lastAutoFocusedScreenShareTrack.current &&
      !screenShareTracks.some(
        (track) =>
          track.publication.trackSid ===
          lastAutoFocusedScreenShareTrack.current?.publication?.trackSid,
      )
    ) {
      log.debug('Auto clearing screen share focus.');
      layoutContext.pin.dispatch?.({ msg: 'clear_pin' });
      lastAutoFocusedScreenShareTrack.current = null;
    }
    if (focusTrack && !isTrackReference(focusTrack)) {
      const updatedFocusTrack = tracks.find(
        (tr) =>
          tr.participant.identity === focusTrack.participant.identity &&
          tr.source === focusTrack.source,
      );
      if (updatedFocusTrack !== focusTrack && isTrackReference(updatedFocusTrack)) {
        layoutContext.pin.dispatch?.({ msg: 'set_pin', trackReference: updatedFocusTrack });
      }
    }
  }, [
    focusTrack,
    layoutContext.pin,
    screenShareTracks,
    tracks,
  ]);

  return (
    <div className="lk-video-conference" {...props}>
      {isWeb() && (
        <LayoutContextProvider
          value={layoutContext}
          onWidgetChange={(state) => setWidgetState(state)}
        >
          <div className="lk-video-conference-inner">
            {!focusTrack ? (
              <div className="lk-grid-layout-wrapper">
                <GridLayout tracks={tracks}>
                  <ParticipantTile>
                    <MeetParticipantTileContent localDisplayName={localDisplayName} />
                  </ParticipantTile>
                </GridLayout>
              </div>
            ) : (
              <div className="lk-focus-layout-wrapper">
                <FocusLayoutContainer>
                  <CarouselLayout tracks={carouselTracks}>
                    <ParticipantTile>
                      <MeetParticipantTileContent localDisplayName={localDisplayName} />
                    </ParticipantTile>
                  </CarouselLayout>
                  {focusTrack ? <FocusLayout trackRef={focusTrack} /> : null}
                </FocusLayoutContainer>
              </div>
            )}
            <div className="meet-transcript-tile" aria-live="polite" aria-atomic="false">
              <div className="meet-transcript-header">Live Transcript</div>
              <div className="meet-transcript-body">
                {transcriptEntries.length === 0 ? (
                  <p className="meet-transcript-placeholder">
                    Live transcription will appear here.
                  </p>
                ) : (
                  transcriptEntries.map((entry) => (
                    <p
                      key={`${entry.timestamp}|${entry.speaker}|${entry.text}`}
                      className="meet-transcript-line"
                    >
                      <span className="meet-transcript-speaker">{entry.speaker}:</span> {entry.text}
                    </p>
                  ))
                )}
              </div>
            </div>
            <ControlBar controls={{ chat: true, settings: !!SettingsComponent }} />
          </div>
          <Chat
            style={{ display: widgetState.showChat ? 'grid' : 'none' }}
            messageFormatter={chatMessageFormatter}
            messageEncoder={chatMessageEncoder}
            messageDecoder={chatMessageDecoder}
          />
          {SettingsComponent ? (
            <div
              className="lk-settings-menu-modal"
              style={{ display: widgetState.showSettings ? 'block' : 'none' }}
            >
              <SettingsComponent />
            </div>
          ) : null}
        </LayoutContextProvider>
      )}
      <RoomAudioRenderer />
      <ConnectionStateToast />
    </div>
  );
}
