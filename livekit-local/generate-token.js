const { AccessToken } = require('livekit-server-sdk');

(async () => {
  const apiKey = 'devkey';
  const apiSecret = 'secret'; // MUST match --dev mode

  const token = new AccessToken(apiKey, apiSecret, {
    identity: 'candidate1',
    name: 'Candidate 1',
  });

  token.addGrant({
    room: 'sanity-room', // MUST match Python agent
    roomJoin: true,
    canPublish: true,
    canSubscribe: true,
  });

  console.log(await token.toJwt());
})();
