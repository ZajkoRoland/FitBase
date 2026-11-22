import { useState, useEffect, useCallback } from 'react';

export type WorkoutTimerPhase = 'work' | 'rest';

export interface UseWorkoutTimerResult {
  timeLeft: number;
  isRunning: boolean;
  mode: WorkoutTimerPhase;
  toggleTimer: () => void;
  setWork: () => void;
  setRest: () => void;
  resetTimer: () => void;
  formatTime: (seconds: number) => string;
}

// Saját React hook az edzésközbeni stopper és pihenőidő-visszaszámláló állapotkezeléséhez
export function useWorkoutTimer(initialSeconds = 60): UseWorkoutTimerResult {
  const [timeLeft, setTimeLeft] = useState<number>(initialSeconds);
  const [isRunning, setIsRunning] = useState<boolean>(false);
  const [mode, setMode] = useState<WorkoutTimerPhase>('rest');

  useEffect(() => {
    let interval: ReturnType<typeof setInterval> | null = null;
    if (isRunning && timeLeft > 0) {
      interval = setInterval(() => {
        setTimeLeft((prev) => prev - 1);
      }, 1000);
    } else if (timeLeft === 0) {
      setIsRunning(false);
    }
    return () => {
      if (interval) clearInterval(interval);
    };
  }, [isRunning, timeLeft]);

  const toggleTimer = useCallback(() => {
    if (timeLeft > 0) {
      setIsRunning((prev) => !prev);
    }
  }, [timeLeft]);

  const setWork = useCallback(() => {
    setTimeLeft(40);
    setMode('work');
    setIsRunning(false);
  }, []);

  const setRest = useCallback(() => {
    setTimeLeft(60);
    setMode('rest');
    setIsRunning(false);
  }, []);

  const resetTimer = useCallback(() => {
    setTimeLeft(mode === 'work' ? 40 : 60);
    setIsRunning(false);
  }, [mode]);

  const formatTime = useCallback((seconds: number) => {
    const m = Math.floor(seconds / 60);
    const s = seconds % 60;
    return `${m}:${s.toString().padStart(2, '0')}`;
  }, []);

  return {
    timeLeft,
    isRunning,
    mode,
    toggleTimer,
    setWork,
    setRest,
    resetTimer,
    formatTime,
  };
}
