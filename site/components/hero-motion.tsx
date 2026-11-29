'use client';

import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react';
import { createHeroSequence, PAIR_ACTIVE_MS, PAIR_RELEASE_MS, type HeroApp, type HeroPair } from '@/lib/live';

type Frame = { pair: HeroPair; active: boolean; previous?: HeroPair; manual?: boolean };
type MotionState = Frame & {
  initial: HeroPair;
  reduced: boolean;
  running: boolean;
  choose: (kind: HeroApp) => void;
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
  const [frame, setFrame] = useState<Frame>({ pair: initial, active: true });
  const [visible, setVisible] = useState(false);
  const [hidden, setHidden] = useState(false);
  const [held, setHeld] = useState(false);
  const [reduced, setReduced] = useState(false);
  const endpoint = useRef<'a' | 'b'>('a');
  const next = useRef<ReturnType<typeof createHeroSequence> | null>(null);
  const countdown = useRef<{ frame: Frame; remaining: number } | null>(null);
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

  const choose = useCallback((kind: HeroApp) => {
    const slot = endpoint.current;
    const other = slot === 'a' ? 'b' : 'a';
    endpoint.current = other;
    setFrame((current) => {
      const { pair } = current;
      if (pair[slot] === kind && current.active) return current;
      return {
        pair: { ...pair, [slot]: kind, [other]: pair[other] === kind ? pair[slot] : pair[other], n: pair.n + 1 },
        active: true,
        manual: true,
        previous: current.active ? pair : undefined,
      };
    });
  }, []);

  useEffect(() => {
    if (!running || held) return;
    const remaining = countdown.current?.frame === frame
      ? countdown.current.remaining
      : frame.active ? PAIR_ACTIVE_MS : PAIR_RELEASE_MS;
    const start = performance.now();
    const timer = window.setTimeout(() => {
      if (frame.active) {
        setFrame({ ...frame, active: false, previous: undefined });
        return;
      }
      if (!next.current || frame.manual) {
        next.current = createHeroSequence(Math.random, frame.pair);
        next.current();
      }
      const pair = next.current();
      setFrame({ pair: { ...pair, n: frame.pair.n + 1 }, active: true });
    }, remaining);
    return () => {
      window.clearTimeout(timer);
      countdown.current = { frame, remaining: Math.max(0, remaining - (performance.now() - start)) };
    };
  }, [frame, held, running]);

  return <Motion.Provider value={{ ...frame, active: reduced || frame.active, initial, choose, reduced, running, setHeld, setVisible }}>{children}</Motion.Provider>;
}
