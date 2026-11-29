'use client';

import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode, type RefObject } from 'react';
import { createHeroSequence, PAIR_ACTIVE_MS, PAIR_IDLE_MS, type HeroApp, type HeroPair } from '@/lib/live';

type Frame = { pair: HeroPair; phase: 'idle' | 'draw'; manual?: boolean };
type MotionState = Frame & {
  reduced: boolean;
  running: boolean;
  picked: HeroApp | null;
  prepareExchange: RefObject<((pair: HeroPair) => Promise<boolean>) | null>;
  choose: (kind: HeroApp) => void;
  clear: () => void;
  interact: () => void;
  setVisible: (visible: boolean) => void;
  setHeld: (held: boolean) => void;
};
const Motion = createContext<MotionState | null>(null);

export function useHeroMotion() {
  const frame = useContext(Motion);
  if (!frame) throw new Error('Hero motion is missing');
  return frame;
}

export function HeroMotion({ initial, children }: { initial: HeroPair; children: ReactNode }) {
  const [frame, setFrame] = useState<Frame>({ pair: initial, phase: 'idle' });
  const [picked, setPicked] = useState<HeroApp | null>(null);
  const [visible, setVisible] = useState(false);
  const [hidden, setHidden] = useState(false);
  const [held, setHeld] = useState(false);
  const [reduced, setReduced] = useState(false);
  const [activity, setActivity] = useState<{ at: number } | null>(null);
  const pickedRef = useRef<HeroApp | null>(null);
  const prepareExchange = useRef<((pair: HeroPair) => Promise<boolean>) | null>(null);
  const revision = useRef(0);
  const next = useRef<ReturnType<typeof createHeroSequence> | null>(null);
  const countdown = useRef<{ frame: Frame; activity: typeof activity; remaining: number } | null>(null);
  const running = visible && !hidden && !reduced;

  useEffect(() => {
    const preference = window.matchMedia('(prefers-reduced-motion: reduce)');
    const updatePreference = () => setReduced(preference.matches);
    const updateVisibility = () => setHidden(document.hidden);
    updatePreference();
    updateVisibility();
    preference.addEventListener('change', updatePreference);
    document.addEventListener('visibilitychange', updateVisibility);
    return () => {
      preference.removeEventListener('change', updatePreference);
      document.removeEventListener('visibilitychange', updateVisibility);
    };
  }, []);

  const interact = useCallback(() => setActivity({ at: performance.now() }), []);

  const clear = useCallback(() => {
    revision.current++;
    pickedRef.current = null;
    setPicked(null);
    setActivity(null);
    setFrame((current) => ({ pair: current.pair, phase: 'idle' }));
    next.current = null;
  }, []);

  const choose = useCallback(async (kind: HeroApp) => {
    interact();
    const request = ++revision.current;
    const first = pickedRef.current;
    if (first === kind) return;
    if (!first) {
      pickedRef.current = kind;
      setPicked(kind);
      return;
    }
    pickedRef.current = null;
    setPicked(null);
    const pair = { a: first, b: kind, n: frame.pair.n + 1 };
    if ((reduced || await prepareExchange.current?.(pair)) && request === revision.current) {
      setFrame({ pair, phase: reduced ? 'idle' : 'draw', manual: true });
    }
  }, [frame.pair.n, interact, reduced]);

  useEffect(() => {
    if (!running || held) return;
    const start = performance.now();
    const remaining = countdown.current?.frame === frame && countdown.current.activity === activity
      ? countdown.current.remaining
      : activity ? Math.max(0, PAIR_IDLE_MS - (start - activity.at)) : PAIR_ACTIVE_MS;
    const timer = window.setTimeout(async () => {
      const request = ++revision.current;
      if (activity) {
        pickedRef.current = null;
        setPicked(null);
        setActivity(null);
      }
      if (!next.current || frame.manual) {
        next.current = createHeroSequence(Math.random, frame.pair);
        next.current();
      }
      const pair = { ...next.current(), n: frame.pair.n + 1 };
      const ready = await prepareExchange.current?.(pair);
      if (request === revision.current) setFrame(ready ? { pair, phase: 'draw' } : { ...frame });
    }, remaining);
    return () => {
      window.clearTimeout(timer);
      countdown.current = { frame, activity, remaining: Math.max(0, remaining - (performance.now() - start)) };
    };
  }, [activity, frame, held, reduced, running]);

  return <Motion.Provider value={{ ...frame, reduced, running, picked, prepareExchange, choose, clear, interact, setHeld, setVisible }}>{children}</Motion.Provider>;
}
