import type { FlightJob } from './hero-exchange';
import { planFlight } from './hero-ports';

self.onmessage = ({ data }: MessageEvent<FlightJob>) => {
  self.postMessage(planFlight(data));
};
