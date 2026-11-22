import { useState, useCallback } from 'react';

interface UseWorkoutFinalizationParams {
  isViewingToday: boolean;
  isTodayWorkoutFinalized: boolean;
  checkedCount: number;
  finalizeTodayWorkout: () => Promise<{
    success: boolean;
    syncedWithServer?: boolean;
    error?: string;
  }>;
  toggleExerciseCompletion: (id: string) => void;
  t: (key: string, params?: Record<string, string | number>) => string;
}

export interface UseWorkoutFinalizationResult {
  doneNotice: string | null;
  handleFinishWorkout: () => Promise<void>;
  handleToggleExercise: (id: string) => void;
}

// Saját React hook a napi edzés pipálásának, lezárásának és a visszajelző üzeneteknek a kezeléséhez
export function useWorkoutFinalization({
  isViewingToday,
  isTodayWorkoutFinalized,
  checkedCount,
  finalizeTodayWorkout,
  toggleExerciseCompletion,
  t,
}: UseWorkoutFinalizationParams): UseWorkoutFinalizationResult {
  const [doneNotice, setDoneNotice] = useState<string | null>(null);

  const handleFinishWorkout = useCallback(async () => {
    if (!isViewingToday || isTodayWorkoutFinalized) return;
    if (checkedCount === 0) {
      setDoneNotice(t('home.routine.checkAtLeastOneNotice'));
      setTimeout(() => setDoneNotice(null), 3500);
      return;
    }
    const res = await finalizeTodayWorkout();
    if (res.success) {
      if (res.syncedWithServer) {
        setDoneNotice(t('home.routine.completedStreakNotice'));
      } else {
        setDoneNotice(
          'Edzés elmentve! Offline módban rögzítve, internetkapcsolat esetén automatikusan szinkronizáljuk.'
        );
      }
      setTimeout(() => setDoneNotice(null), 4000);
    } else {
      setDoneNotice(res.error || 'Nem sikerült az edzés mentése. Kérlek, próbáld újra!');
      setTimeout(() => setDoneNotice(null), 4000);
    }
  }, [isViewingToday, isTodayWorkoutFinalized, checkedCount, finalizeTodayWorkout, t]);

  const handleToggleExercise = useCallback(
    (id: string) => {
      if (!isViewingToday) {
        setDoneNotice(t('home.routine.onlyTodayCheckNotice'));
        setTimeout(() => setDoneNotice(null), 3000);
        return;
      }
      toggleExerciseCompletion(id);
    },
    [isViewingToday, toggleExerciseCompletion, t]
  );

  return {
    doneNotice,
    handleFinishWorkout,
    handleToggleExercise,
  };
}
