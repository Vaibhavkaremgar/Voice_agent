import { EgressClient, EncodedFileOutput, S3Upload } from 'livekit-server-sdk';
import { NextRequest, NextResponse } from 'next/server';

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

    const {
      LIVEKIT_API_KEY,
      LIVEKIT_API_SECRET,
      LIVEKIT_URL,
      S3_KEY_ID,
      S3_KEY_SECRET,
      S3_BUCKET,
      S3_ENDPOINT,
      S3_REGION,
    } = process.env;

    if (!LIVEKIT_API_KEY || !LIVEKIT_API_SECRET || !LIVEKIT_URL) {
      return new NextResponse('Missing LIVEKIT_API_KEY/LIVEKIT_API_SECRET/LIVEKIT_URL', {
        status: 500,
      });
    }

    const hostURL = new URL(LIVEKIT_URL);
    if (hostURL.protocol === 'ws:') hostURL.protocol = 'http:';
    else if (hostURL.protocol === 'wss:') hostURL.protocol = 'https:';

    const egressClient = new EgressClient(hostURL.origin, LIVEKIT_API_KEY, LIVEKIT_API_SECRET);

    const existingEgresses = await egressClient.listEgress({ roomName });
    if (existingEgresses.length > 0 && existingEgresses.some((e) => e.status < 2)) {
      return new NextResponse('Meeting is already being recorded', { status: 409 });
    }

    // Keep filenames OS-safe and avoid nested `recordings/recordings` path confusion.
    const safeTimestamp = new Date(Date.now()).toISOString().replace(/[:]/g, '-');
    const filepath = `${safeTimestamp}-${roomName}_egress.mp4`;
    const hasS3Config =
      !!S3_KEY_ID && !!S3_KEY_SECRET && !!S3_BUCKET && !!S3_ENDPOINT && !!S3_REGION;

    const fileOutput = new EncodedFileOutput(
      hasS3Config
        ? {
            filepath,
            output: {
              case: 's3',
              value: new S3Upload({
                endpoint: S3_ENDPOINT,
                accessKey: S3_KEY_ID,
                secret: S3_KEY_SECRET,
                region: S3_REGION,
                bucket: S3_BUCKET,
              }),
            },
          }
        : {
            // Local egress output (no cloud upload target configured).
            filepath,
          },
    );

    await egressClient.startRoomCompositeEgress(
      roomName,
      {
        file: fileOutput,
      },
      {
        layout: 'speaker',
      },
    );

    return NextResponse.json({ success: true, mode: hasS3Config ? 's3' : 'local', filepath });
  } catch (error) {
    console.error('Egress start failed:', error);
    if (error instanceof Error) {
      return NextResponse.json({ success: false, error: error.message }, { status: 500 });
    }
    return NextResponse.json({ success: false, error: 'Unknown error' }, { status: 500 });
  }
}
