'use client';

import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react';
import { createHeroSequence, PAIR_ACTIVE_MS, PAIR_IDLE_MS, PAIR_RELEASE_MS, type HeroApp, type HeroPair } from '@/lib/live';

type Frame = { pair: HeroPair; phase: 'idle' | 'retract' | 'draw'; target?: HeroPair; manual?: boolean };
type MotionState = Frame & {
  reduced: boolean;
  running: boolean;
  picked: HeroApp | null;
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
    pickedRef.current = null;
    setPicked(null);
    setActivity(null);
    setFrame((current) => ({ pair: current.pair, phase: 'idle' }));
    next.current = null;
  }, []);

  const choose = useCallback((kind: HeroApp) => {
    interact();
    const first = pickedRef.current;
    if (first === kind) return;
    if (!first) {
      pickedRef.current = kind;
      setPicked(kind);
      return;
    }
    pickedRef.current = null;
    setPicked(null);
    setFrame((current) => {
      const pair = { a: first, b: kind, n: current.pair.n + 1 };
      return reduced
        ? { pair, phase: 'idle', manual: true }
        : { ...current, phase: 'retract', target: pair, manual: true };
    });
  }, [interact, reduced]);

  useEffect(() => {
    if (reduced && frame.phase === 'retract' && frame.target) {
      setFrame({ pair: frame.target, phase: 'idle', manual: frame.manual });
      return;
    }
    if (!running || (held && frame.phase !== 'retract')) return;
    const start = performance.now();
    const remaining = countdown.current?.frame === frame && countdown.current.activity === activity
      ? countdown.current.remaining
      : frame.phase === 'retract' ? PAIR_RELEASE_MS
      : activity ? Math.max(0, PAIR_IDLE_MS - (start - activity.at)) : PAIR_ACTIVE_MS;
    const timer = window.setTimeout(() => {
      if (frame.phase === 'retract' && frame.target) {
        setFrame({ pair: frame.target, phase: 'draw', manual: frame.manual });
        return;
      }
      if (activity) {
        pickedRef.current = null;
        setPicked(null);
        setActivity(null);
      }
      if (!next.current || frame.manual) {
        next.current = createHeroSequence(Math.random, frame.pair);
        next.current();
      }
      const pair = next.current();
      setFrame({ pair: frame.pair, phase: 'retract', target: { ...pair, n: frame.pair.n + 1 } });
    }, remaining);
    return () => {
      window.clearTimeout(timer);
      countdown.current = { frame, activity, remaining: Math.max(0, remaining - (performance.now() - start)) };
    };
  }, [activity, frame, held, reduced, running]);

  return <Motion.Provider value={{ ...frame, reduced, running, picked, choose, clear, interact, setHeld, setVisible }}>{children}</Motion.Provider>;
}
