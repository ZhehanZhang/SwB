import { planExchange, type FlightJob } from './hero-exchange';
import { planPorts } from './hero-ports';

self.onmessage = ({ data: { moves, fixed, hub, limits } }: MessageEvent<FlightJob>) => {
  const tracks = planExchange(moves, hub, limits);
  if (tracks?.size) {
    const ports = planPorts(tracks, fixed, hub);
    for (const [i, track] of tracks) track.rim = ports.get(i);
  }
  self.postMessage(tracks);
};
