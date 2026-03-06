import { EgressClient } from 'livekit-server-sdk';
import { NextRequest, NextResponse } from 'next/server';
import { promises as fs } from 'node:fs';
import path from 'node:path';

export async function GET(req: NextRequest) {
  try {
    const roomName = req.nextUrl.searchParams.get('roomName');

    /**
     * CAUTION:
     * for simplicity this implementation does not authenticate users and therefore allows anyone with knowledge of a roomName
     * to start/stop recordings for that room.
     * DO NOT USE THIS FOR PRODUCTION PURPOSES AS IS
     */

    if (roomName === null) {
      return new NextResponse('Missing roomName parameter', { status: 403 });
    }

    const { LIVEKIT_API_KEY, LIVEKIT_API_SECRET, LIVEKIT_URL } = process.env;
    if (!LIVEKIT_API_KEY || !LIVEKIT_API_SECRET || !LIVEKIT_URL) {
      return new NextResponse('Missing LIVEKIT_API_KEY/LIVEKIT_API_SECRET/LIVEKIT_URL', {
        status: 500,
      });
    }

    const hostURL = new URL(LIVEKIT_URL);
    if (hostURL.protocol === 'ws:') hostURL.protocol = 'http:';
    else if (hostURL.protocol === 'wss:') hostURL.protocol = 'https:';

    const egressClient = new EgressClient(hostURL.origin, LIVEKIT_API_KEY, LIVEKIT_API_SECRET);
    const allEgresses = (await egressClient.listEgress({ roomName })) as unknown as EgressInfoLike[];
    const activeEgresses = allEgresses.filter((info) => (info.status ?? 99) < 2);

    if (activeEgresses.length > 0) {
      await Promise.all(
        activeEgresses
          .filter((info) => !!info.egressId)
          .map((info) => egressClient.stopEgress(info.egressId!)),
      );
    }

    // Even if no active egress is found, try to collect already-finalized outputs.
    const relevantIds = activeEgresses
      .map((e) => e.egressId)
      .filter((id): id is string => !!id);
    const finalized =
      relevantIds.length > 0
        ? await waitForFinalizedEgresses(egressClient, roomName, relevantIds, 12, 1500)
        : allEgresses.filter((info) => !!extractFileLocation(info) || !!extractFileName(info, roomName));

    const uploads = await Promise.all(finalized.map((info) => uploadEgressToBotManager(info, roomName)));

    return NextResponse.json({
      success: true,
      hadActiveEgress: activeEgresses.length > 0,
      stoppedEgressIds: relevantIds,
      uploaded: uploads.filter((u) => u.success).length,
      uploadResults: uploads,
    });
  } catch (error) {
    console.error('Egress stop failed:', error);
    if (error instanceof Error) {
      return NextResponse.json({ success: false, error: error.message }, { status: 500 });
    }
    return NextResponse.json({ success: false, error: 'Unknown error' }, { status: 500 });
  }
}

type EgressInfoLike = {
  egressId?: string;
  status?: number;
  fileResults?: Array<{ filename?: string; location?: string }>;
  file?: { filename?: string; location?: string };
};

async function waitForFinalizedEgresses(
  egressClient: EgressClient,
  roomName: string,
  egressIds: string[],
  maxAttempts = 10,
  intervalMs = 1200,
): Promise<EgressInfoLike[]> {
  for (let i = 0; i < maxAttempts; i += 1) {
    const infos = (await egressClient.listEgress({ roomName })) as unknown as EgressInfoLike[];
    const matches = infos.filter((info) => egressIds.includes(info.egressId || ''));
    const done = matches.filter((info) => {
      const hasLocation = !!extractFileLocation(info);
      const hasFilename = !!extractFileName(info, roomName);
      return hasLocation || hasFilename;
    });
    if (done.length > 0) {
      return done;
    }
    await new Promise((resolve) => setTimeout(resolve, intervalMs));
  }
  return [];
}

function extractFileLocation(info: EgressInfoLike): string | null {
  if (Array.isArray(info.fileResults)) {
    for (const fr of info.fileResults) {
      if (fr.location) return fr.location;
    }
  }
  if (info.file?.location) return info.file.location;
  return null;
}

function extractFileName(info: EgressInfoLike, roomName: string): string {
  const normalizeName = (value: string) => {
    const normalized = value.replace(/\\/g, '/');
    const parts = normalized.split('/').filter(Boolean);
    return (parts[parts.length - 1] || value).replace(/[:]/g, '-');
  };

  if (Array.isArray(info.fileResults)) {
    for (const fr of info.fileResults) {
      if (fr.filename) return normalizeName(fr.filename);
    }
  }
  if (info.file?.filename) return normalizeName(info.file.filename);
  return `${roomName}_egress.mp4`;
}

async function uploadEgressToBotManager(info: EgressInfoLike, roomName: string) {
  const location = extractFileLocation(info);
  const filename = extractFileName(info, roomName);
  const blobFromDisk = await maybeReadLocalEgressBlob(location, filename);

  if (!location && !blobFromDisk) {
    return {
      success: false,
      egressId: info.egressId,
      reason: 'No file location returned by egress',
    };
  }

  let blob = blobFromDisk;
  if (!blob && location && /^https?:\/\//i.test(location)) {
    const recordingResp = await fetch(location);
    if (!recordingResp.ok) {
      return {
        success: false,
        egressId: info.egressId,
        location,
        reason: `Download failed: HTTP ${recordingResp.status}`,
      };
    }
    blob = await recordingResp.blob();
  }

  if (!blob) {
    return {
      success: false,
      egressId: info.egressId,
      location,
      reason: 'Could not resolve local or HTTP egress file',
    };
  }

  const form = new FormData();
  form.append('video', blob, filename);
  form.append('room_name', roomName);
  form.append('source', 'egress');

  const botManagerUrl = process.env.BOT_MANAGER_URL || 'http://localhost:5001';
  const uploadResp = await fetch(`${botManagerUrl}/upload-recording/egress`, {
    method: 'POST',
    body: form,
  });

  if (!uploadResp.ok) {
    return {
      success: false,
      egressId: info.egressId,
      location,
      reason: `Upload to bot-manager failed: HTTP ${uploadResp.status}`,
    };
  }

  let payload: unknown = null;
  try {
    payload = await uploadResp.json();
  } catch {
    payload = null;
  }

  return {
    success: true,
    egressId: info.egressId,
    location,
    payload,
  };
}

async function maybeReadLocalEgressBlob(
  location: string | null,
  filename: string,
): Promise<Blob | null> {
  const candidates: string[] = [];

  if (location && !/^https?:\/\//i.test(location)) {
    const normalized = location.replace(/\\/g, '/');
    const basename = normalized.split('/').filter(Boolean).pop();
    if (basename) {
      const outputDir = process.env.EGRESS_OUTPUT_DIR || process.cwd();
      candidates.push(path.join(outputDir, basename));
    }
    candidates.push(location);
  }

  if (filename) {
    const outputDir = process.env.EGRESS_OUTPUT_DIR || process.cwd();
    const cleanedFileName = filename.replace(/\\/g, '/').split('/').filter(Boolean).pop() || filename;
    candidates.push(path.join(outputDir, cleanedFileName));
    candidates.push(path.join(process.cwd(), cleanedFileName));
  }

  for (const candidate of candidates) {
    try {
      const absolute = path.isAbsolute(candidate) ? candidate : path.resolve(candidate);
      const data = await fs.readFile(absolute);
      return new Blob([data], { type: 'video/mp4' });
    } catch {
      // try next candidate
    }
  }

  return null;
}
