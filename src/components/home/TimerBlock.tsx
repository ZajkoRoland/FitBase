import React, { useState, useMemo, useCallback } from 'react';
import { Text, TouchableOpacity, View } from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import { LinearGradient } from 'expo-linear-gradient';
import { useRouter } from 'expo-router';
import { Colors } from '@/constants/Colors';
import { useLanguage } from '@/context/LanguageProvider';
import { usePlan } from '@/context/PlanProvider';
import { useProfile } from '@/context/ProfileProvider';
import { calorieService } from '@/services/CalorieService';
import { Exercise } from '@/services/PlanService';
import { EditExerciseSetsModal } from '@/components/plan/EditExerciseSetsModal';
import { useWorkoutTimer } from '@/hooks/useWorkoutTimer';
import { useWorkoutFinalization } from '@/hooks/useWorkoutFinalization';
import { HomeExerciseCard } from './HomeExerciseCard';
import { timerStyle } from './TimerBlock.styles';

export type TimerBlockMode = 'timer' | 'exercises';

export function TimerBlock(): React.JSX.Element {
  const router = useRouter();
  const { language, t, i18n, isHungarian } = useLanguage();
  const { profile } = useProfile();
  const {
    weekPlan,
    setActiveDayIndex,
    completedExerciseIds,
    toggleExerciseCompletion,
    isTodayWorkoutFinalized,
    finalizeTodayWorkout,
    todayIndex,
    selectedHomeDayIndex,
    setSelectedHomeDayIndex,
    updateExerciseInDay,
  } = usePlan();

  // Nézetmód: edzésstopper vagy gyakorlatlista áttekintés
  const [activeMode, setActiveMode] = useState<TimerBlockMode>('exercises');
  const [editingExercise, setEditingExercise] = useState<Exercise | null>(null);

  const {
    timeLeft, isRunning, mode, toggleTimer, setWork, setRest, resetTimer, formatTime,
  } = useWorkoutTimer(60);

  const isViewingToday = selectedHomeDayIndex === todayIndex;
  const currentWorkoutDay = weekPlan?.[selectedHomeDayIndex];
  const exercises = currentWorkoutDay?.exercises ?? [];
  const isRestDay = currentWorkoutDay?.type === 'rest';

  const dayForms = i18n.getDayForms(selectedHomeDayIndex);
  const selectedDayName = dayForms.full;

  const checkedCount = useMemo(() => {
    if (!isViewingToday) return 0;
    return exercises.filter((e) => Boolean(completedExerciseIds[e.id])).length;
  }, [isViewingToday, exercises, completedExerciseIds]);

  const {
    doneNotice,
    handleFinishWorkout,
    handleToggleExercise,
  } = useWorkoutFinalization({
    isViewingToday, isTodayWorkoutFinalized,
    checkedCount, finalizeTodayWorkout, toggleExerciseCompletion, t,
  });

  const handleOpenPlan = useCallback(() => {
    setActiveDayIndex(selectedHomeDayIndex);
    router.navigate('/(tabs)/plan');
  }, [selectedHomeDayIndex, setActiveDayIndex, router]);

  const routineHeaderText = activeMode === 'timer'
    ? t('home.timer.workoutTimerHeader')
    : isViewingToday
      ? t('home.timer.todaysRoutineHeader')
      : t('home.timer.dayRoutineHeader', {
        day: isHungarian ? dayForms.adjectival.toUpperCase() : dayForms.full.toUpperCase(),
      });

  const localizedWorkoutTitle = currentWorkoutDay?.workoutTitle
    ? i18n.translateWorkoutTitle(currentWorkoutDay.workoutTitle)
    : undefined;

  return (
    <View key={language} style={timerStyle.container}>
      {/* Fejlécsor címmel és nézetváltóval */}
      <View style={timerStyle.headerRow}>
        <Text style={timerStyle.headerText}>
          {routineHeaderText}
        </Text>

        <View style={timerStyle.switchContainer}>
          <TouchableOpacity
            style={[
              timerStyle.switchBtn,
              activeMode === 'timer' && timerStyle.switchBtnActive,
            ]}
            activeOpacity={0.75}
            onPress={() => setActiveMode('timer')}
          >
            <Text
              style={[
                timerStyle.switchText,
                activeMode === 'timer' && timerStyle.switchTextActive,
              ]}
            >
              {t('home.timer.tabTimer')}
            </Text>
          </TouchableOpacity>

          <TouchableOpacity
            style={[
              timerStyle.switchBtn,
              activeMode === 'exercises' && timerStyle.switchBtnActive,
            ]}
            activeOpacity={0.75}
            onPress={() => setActiveMode('exercises')}
          >
            <Text
              style={[
                timerStyle.switchText,
                activeMode === 'exercises' && timerStyle.switchTextActive,
              ]}
            >
              {t('home.timer.tabRoutine')}
            </Text>
          </TouchableOpacity>
        </View>
      </View>

      {/* Időzítő nézet */}
      {activeMode === 'timer' ? (
        <View style={timerStyle.timerBody}>
          <TouchableOpacity
            style={[
              timerStyle.timerCircle,
              isRunning && {
                borderColor: Colors.accent.blue,
                backgroundColor: 'rgba(74, 184, 248, 0.05)',
              },
            ]}
            activeOpacity={0.8}
            onPress={toggleTimer}
          >
            <Text
              style={[
                timerStyle.timerValue,
                isRunning && { color: Colors.accent.blue },
              ]}
            >
              {formatTime(timeLeft)}
            </Text>
            <Text
              style={[
                timerStyle.tapToStart,
                isRunning && { color: Colors.accent.green },
              ]}
            >
              {timeLeft === 0
                ? t('home.timer.done')
                : isRunning
                  ? t('home.timer.tapToPause')
                  : t('home.timer.tapToStart')}
            </Text>
          </TouchableOpacity>

          <View style={timerStyle.controlsRow}>
            <TouchableOpacity
              style={[
                timerStyle.pillBtn,
                mode === 'work' && {
                  borderColor: Colors.accent.blue,
                  backgroundColor: 'rgba(74, 184, 248, 0.08)',
                },
              ]}
              activeOpacity={0.7}
              onPress={setWork}
            >
              <Text
                style={[
                  timerStyle.pillValue,
                  mode === 'work' && { color: Colors.text.primary },
                ]}
              >
                {t('home.timer.seconds40')}
              </Text>
              <Text
                style={[
                  timerStyle.pillLabel,
                  mode === 'work' && { color: Colors.accent.blue },
                ]}
              >
                {t('home.timer.work')}
              </Text>
            </TouchableOpacity>

            <TouchableOpacity
              style={[
                timerStyle.pillBtn,
                mode === 'rest' && {
                  borderColor: Colors.accent.blue,
                  backgroundColor: 'rgba(74, 184, 248, 0.08)',
                },
              ]}
              activeOpacity={0.7}
              onPress={setRest}
            >
              <Text
                style={[
                  timerStyle.pillValue,
                  mode === 'rest' && { color: Colors.text.primary },
                ]}
              >
                {t('home.timer.seconds60')}
              </Text>
              <Text
                style={[
                  timerStyle.pillLabel,
                  mode === 'rest' && { color: Colors.accent.blue },
                ]}
              >
                {t('home.timer.rest')}
              </Text>
            </TouchableOpacity>

            <TouchableOpacity
              style={timerStyle.resetBtn}
              activeOpacity={0.7}
              onPress={resetTimer}
            >
              <Ionicons name="refresh-outline" size={24} color="#4A6282" />
            </TouchableOpacity>
          </View>
        </View>
      ) : (
        /* ================================================================ */
        /* 2. nézet: Mai edzés gyakorlatai */
        /* ================================================================ */
        <View style={timerStyle.exercisesBody}>
          {isRestDay ? (
            <View style={[timerStyle.restContainer, !isViewingToday && timerStyle.previewDimmed]}>
              <View style={timerStyle.restIconWrapper}>
                <Ionicons name="moon" size={24} color={Colors.accent.amber} />
              </View>
              <Text style={timerStyle.restTitle}>
                {isViewingToday
                  ? t('home.routine.restAndRecovery')
                  : t('home.routine.dayRestDay', { day: selectedDayName })}
              </Text>
              <Text style={timerStyle.restDesc}>
                {isViewingToday
                  ? t('home.routine.restTodayDesc')
                  : t('home.routine.restOtherDayDesc', {
                    day: isHungarian ? dayForms.sublative : selectedDayName,
                  })}
              </Text>

              <View style={timerStyle.restBtnRow}>
                {!isViewingToday ? (
                  <TouchableOpacity
                    style={[timerStyle.actionBtn, timerStyle.actionBtnSecondary, { flex: 1 }]}
                    activeOpacity={0.7}
                    onPress={() => setSelectedHomeDayIndex(todayIndex)}
                  >
                    <Ionicons name="arrow-back-circle-outline" size={16} color={Colors.text.primary} style={{ marginRight: 6 }} />
                    <Text style={timerStyle.actionBtnSecText}>{t('home.routine.backToToday')}</Text>
                  </TouchableOpacity>
                ) : (
                  <TouchableOpacity
                    style={[timerStyle.actionBtn, timerStyle.actionBtnSecondary, { flex: 1 }]}
                    activeOpacity={0.7}
                    onPress={handleOpenPlan}
                  >
                    <Text style={timerStyle.actionBtnSecText}>{t('home.routine.viewFullPlan')}</Text>
                  </TouchableOpacity>
                )}
              </View>
            </View>
          ) : exercises.length === 0 ? (
            <View style={timerStyle.routineContainer}>
              <View style={timerStyle.routineTopRow}>
                <View style={{ flex: 1, marginRight: 8 }}>
                  <Text style={timerStyle.routineTitle} numberOfLines={1}>
                    {localizedWorkoutTitle || t('home.routine.workoutDefault')}
                  </Text>
                </View>
                <Text style={timerStyle.routineCount}>{i18n.formatExerciseCount(0)}</Text>
              </View>

              <View style={[timerStyle.restContainer, !isViewingToday && timerStyle.previewDimmed]}>
                <View style={[timerStyle.restIconWrapper, { backgroundColor: 'rgba(74, 184, 248, 0.12)' }]}>
                  <Ionicons name="barbell-outline" size={24} color={Colors.accent.blue} />
                </View>
                <Text style={timerStyle.restTitle}>
                  {isViewingToday
                    ? t('home.routine.emptyWorkoutTitle')
                    : t('home.routine.dayWorkoutTitle', { day: selectedDayName })}
                </Text>
                <Text style={timerStyle.restDesc}>
                  {isViewingToday
                    ? t('home.routine.emptyTodayDesc')
                    : t('home.routine.emptyOtherDayDesc', {
                      day: isHungarian ? dayForms.adjectival : selectedDayName,
                    })}
                </Text>

                <View style={timerStyle.restBtnRow}>
                  {!isViewingToday && (
                    <TouchableOpacity
                      style={[timerStyle.actionBtn, timerStyle.actionBtnSecondary, { flex: 1 }]}
                      activeOpacity={0.7}
                      onPress={() => setSelectedHomeDayIndex(todayIndex)}
                    >
                      <Ionicons name="arrow-back-circle-outline" size={16} color={Colors.text.primary} style={{ marginRight: 6 }} />
                      <Text style={timerStyle.actionBtnSecText}>{t('home.routine.backToToday')}</Text>
                    </TouchableOpacity>
                  )}
                  <TouchableOpacity
                    style={[timerStyle.actionBtn, { flex: 1 }]}
                    activeOpacity={0.7}
                    onPress={handleOpenPlan}
                  >
                    <Text style={timerStyle.actionBtnText}>{t('home.routine.addExercisesBtn')}</Text>
                  </TouchableOpacity>
                </View>
              </View>
            </View>
          ) : (
            <View style={timerStyle.routineContainer}>
              <View style={timerStyle.routineTopRow}>
                <View style={{ flex: 1, marginRight: 8 }}>
                  <Text style={timerStyle.routineTitle} numberOfLines={1}>
                    {localizedWorkoutTitle ||
                      t('home.routine.daySessionFallback', {
                        day: isHungarian ? dayForms.adjectivalCap : selectedDayName,
                      })}
                  </Text>
                  {!isViewingToday && (
                    <View style={timerStyle.previewBadgeRow}>
                      <Ionicons name="eye-outline" size={12} color="#60A5FA" />
                      <Text style={timerStyle.previewBadgeText}>{t('home.routine.previewReadOnly')}</Text>
                    </View>
                  )}
                </View>
                <Text style={timerStyle.routineCount}>
                  {i18n.formatExerciseCount(exercises.length)}
                </Text>
              </View>

              {/* Gyakorlatok listája */}
              <View style={[timerStyle.exerciseList, !isViewingToday && timerStyle.previewDimmed]}>
                {exercises.map((ex, index) => {
                  const isChecked = isViewingToday && Boolean(completedExerciseIds[ex.id]);
                  const exCalories = calorieService.calculateExerciseCalories(
                    ex,
                    profile?.weight || 75
                  );
                  const canInteract = isViewingToday && !isTodayWorkoutFinalized;

                  return (
                    <HomeExerciseCard
                      key={ex.id}
                      exercise={ex}
                      index={index}
                      isChecked={isChecked}
                      canInteract={canInteract}
                      isViewingToday={isViewingToday}
                      exCalories={exCalories}
                      onToggleCheck={() => handleToggleExercise(ex.id)}
                      onEditSets={() => setEditingExercise(ex)}
                    />
                  );
                })}
              </View>

              {/* Edzés befejezése gomb */}
              <View style={timerStyle.routineFooter}>
                {doneNotice && (
                  <View style={timerStyle.doneNoticeBox}>
                    <Text style={timerStyle.doneNoticeText}>{doneNotice}</Text>
                  </View>
                )}

                {!isViewingToday ? (
                  <TouchableOpacity
                    style={timerStyle.returnToTodayBtn}
                    activeOpacity={0.8}
                    onPress={() => setSelectedHomeDayIndex(todayIndex)}
                  >
                    <Ionicons name="arrow-back-circle-outline" size={18} color="#60A5FA" />
                    <Text style={timerStyle.returnToTodayText}>{t('home.routine.backToTodayRoutine')}</Text>
                  </TouchableOpacity>
                ) : isTodayWorkoutFinalized ? (
                  <View style={timerStyle.doneSuccessCard}>
                    <View style={timerStyle.doneSuccessIconRow}>
                      <Ionicons name="checkmark-circle" size={20} color={Colors.accent.green} />
                      <Text style={timerStyle.doneSuccessTitle}>{t('home.routine.workoutCompletedBadge')}</Text>
                    </View>
                    <Text style={timerStyle.doneSuccessSub}>
                      {t('home.routine.completedSummaryLocked', {
                        checked: checkedCount,
                        total: exercises.length,
                      })}
                    </Text>
                  </View>
                ) : (
                  <TouchableOpacity
                    style={[
                      timerStyle.finishWorkoutBtn,
                      checkedCount > 0 && timerStyle.finishWorkoutBtnActive,
                    ]}
                    activeOpacity={0.8}
                    onPress={handleFinishWorkout}
                  >
                    <LinearGradient
                      colors={checkedCount > 0 ? [Colors.accent.green, '#059669'] : ['#1E2D4A', '#162238']}
                      start={{ x: 0, y: 0 }}
                      end={{ x: 1, y: 0 }}
                      style={timerStyle.finishBtnGradient}
                    >
                      <Ionicons
                        name={checkedCount > 0 ? 'checkmark-circle' : 'flag-outline'}
                        size={20}
                        color={checkedCount > 0 ? '#0D1528' : '#627A9B'}
                      />
                      <Text
                        style={[
                          timerStyle.finishBtnText,
                          checkedCount > 0 && timerStyle.finishBtnTextActive,
                        ]}
                      >
                        {t('home.routine.doneBtn')}
                      </Text>
                    </LinearGradient>
                  </TouchableOpacity>
                )}
              </View>
            </View>
          )}
        </View>
      )}

      {/* Sorozatok és súlyok szerkesztése modál */}
      {Boolean(editingExercise) && (
        <EditExerciseSetsModal
          visible={Boolean(editingExercise)}
          exercise={editingExercise}
          onClose={() => setEditingExercise(null)}
          onSave={async (updatedSets, restSeconds) => {
            if (editingExercise) {
              try {
                await updateExerciseInDay(selectedHomeDayIndex, editingExercise.id, {
                  sets: updatedSets,
                  restSeconds,
                });
              } catch (err) {
                console.warn('[TimerBlock] Failed to save deviation sets:', err);
              } finally {
                setEditingExercise(null);
              }
            }
          }}
        />
      )}
    </View>
  );
}
