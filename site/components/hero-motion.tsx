'use client';

import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode, type RefObject } from 'react';
import { createHeroSequence, PAIR_ACTIVE_MS, PAIR_IDLE_MS, type HeroApp, type HeroPair } from '@/lib/live';

type Frame = { pair: HeroPair; phase: 'idle' | 'draw'; manual?: boolean };
type MotionState = Frame & {
  reduced: boolean;
  running: boolean;
  nextSlot: 'a' | 'b';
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
  const [nextSlot, setNextSlot] = useState<'a' | 'b'>('a');
  const [visible, setVisible] = useState(false);
  const [hidden, setHidden] = useState(false);
  const [held, setHeld] = useState(false);
  const [reduced, setReduced] = useState(false);
  const [activity, setActivity] = useState<{ at: number } | null>(null);
  const requested = useRef({ pair: initial, slot: 'a' as 'a' | 'b' });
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
    requested.current.slot = 'a';
    setNextSlot('a');
    setActivity(null);
    next.current = null;
  }, []);

  const choose = useCallback(async (kind: HeroApp) => {
    interact();
    const { pair: current, slot } = requested.current;
    if (kind === current.a || kind === current.b) return;
    const request = ++revision.current;
    const settled = frame.pair;
    const pair = { a: slot === 'a' ? kind : current.a, b: slot === 'b' ? kind : current.b, n: Math.max(settled.n, current.n) + 1 };
    const other = slot === 'a' ? 'b' : 'a';
    requested.current = { pair, slot: other };
    setNextSlot(other);
    const ready = reduced || await prepareExchange.current?.(pair);
    if (request !== revision.current) return;
    if (!ready) {
      requested.current = { pair: settled, slot };
      setNextSlot(slot);
      return;
    }
    setFrame({ pair, phase: reduced ? 'idle' : 'draw', manual: true });
  }, [frame.pair, interact, reduced]);

  useEffect(() => {
    if (!running || held) return;
    const start = performance.now();
    const remaining = countdown.current?.frame === frame && countdown.current.activity === activity
      ? countdown.current.remaining
      : activity ? Math.max(0, PAIR_IDLE_MS - (start - activity.at)) : PAIR_ACTIVE_MS;
    const timer = window.setTimeout(async () => {
      if (document.documentElement.hasAttribute('data-hero-float')) return;
      const request = ++revision.current;
      if (activity) {
        requested.current.slot = 'a';
        setNextSlot('a');
        setActivity(null);
      }
      if (!next.current || frame.manual) {
        next.current = createHeroSequence(Math.random, frame.pair);
        next.current();
      }
      const pair = { ...next.current(), n: frame.pair.n + 1 };
      const ready = await prepareExchange.current?.(pair);
      if (request !== revision.current) return;
      requested.current = { pair: ready ? pair : frame.pair, slot: 'a' };
      setFrame(ready ? { pair, phase: 'draw' } : { ...frame });
    }, remaining);
    return () => {
      window.clearTimeout(timer);
      countdown.current = { frame, activity, remaining: Math.max(0, remaining - (performance.now() - start)) };
    };
  }, [activity, frame, held, reduced, running]);

  return <Motion.Provider value={{ ...frame, reduced, running, nextSlot, prepareExchange, choose, clear, interact, setHeld, setVisible }}>{children}</Motion.Provider>;
}
