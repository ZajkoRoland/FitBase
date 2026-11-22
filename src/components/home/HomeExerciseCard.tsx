import React, { useState, useEffect, useMemo } from 'react';
import { Text, TouchableOpacity, View, Pressable } from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import { Colors } from '@/constants/Colors';
import { useLanguage } from '@/context/LanguageProvider';
import { Exercise, PlanService } from '@/services/PlanService';
import { exerciseLookupService } from '@/services/ExerciseLookupService';
import type { ExerciseDetail } from '@/types/exercise';
import { ExercisePoseMotionPlayer } from '@/components/common/ExercisePoseMotionPlayer';
import { timerStyle } from './TimerBlock.styles';

export interface HomeExerciseCardProps {
  readonly exercise: Exercise;
  readonly index: number;
  readonly isChecked: boolean;
  readonly canInteract: boolean;
  readonly isViewingToday: boolean;
  readonly exCalories: number;
  readonly onToggleCheck: () => void;
  readonly onEditSets: () => void;
}

export function HomeExerciseCard({
  exercise,
  index,
  isChecked,
  canInteract,
  isViewingToday,
  exCalories,
  onToggleCheck,
  onEditSets,
}: HomeExerciseCardProps): React.JSX.Element {
  const { t, i18n } = useLanguage();
  const [isExpanded, setIsExpanded] = useState<boolean>(false);
  const [detail, setDetail] = useState<ExerciseDetail | null>(null);

  useEffect(() => {
    if (isExpanded && !detail) {
      let isMounted = true;
      exerciseLookupService
        .resolveExerciseDetails(exercise)
        .then((data) => {
          if (isMounted) setDetail(data);
        })
        .catch((err) => {
          console.warn('[HomeExerciseCard] Failed to load exercise detail:', err);
        });
      return () => {
        isMounted = false;
      };
    }
  }, [isExpanded, detail, exercise]);

  const exerciseSets = useMemo(() => PlanService.ensureExerciseSets(exercise), [exercise]);
  const exerciseVolume = useMemo(() => PlanService.calculateTotalVolume(exerciseSets), [exerciseSets]);
  const exerciseBest1RM = useMemo(() => {
    return exerciseSets.reduce(
      (max, s) => Math.max(max, PlanService.calculateEstimated1RM(s.weightKg, s.reps)),
      0
    );
  }, [exerciseSets]);

  const startImageUrl = detail?.images?.start || exercise.startImageUrl;
  const peakImageUrl = detail?.images?.peak || exercise.peakImageUrl;
  const localizedTitle = i18n.translateExerciseTitle(exercise.title, exercise.slug);

  return (
    <View
      style={[
        timerStyle.exerciseCardContainer,
        isChecked && timerStyle.exerciseItemChecked,
        !canInteract && timerStyle.exerciseItemLocked,
      ]}
    >
      {/* Kattintható fejlécsor: lenyitás és összecsukás */}
      <Pressable
        style={timerStyle.exerciseCardHeader}
        onPress={() => setIsExpanded((prev) => !prev)}
      >
        <View style={timerStyle.exerciseLeftCol}>
          <Text
            style={[
              timerStyle.exerciseIndex,
              isChecked && timerStyle.exerciseTextMuted,
            ]}
          >
            {String(index + 1).padStart(2, '0')}
          </Text>
        </View>

        <View style={timerStyle.exerciseMidCol}>
          <Text
            style={[
              timerStyle.exerciseTitle,
              isChecked && timerStyle.exerciseTitleChecked,
            ]}
            numberOfLines={1}
          >
            {localizedTitle}
          </Text>
          <View style={timerStyle.exerciseMetaRow}>
            {exercise.details ? (
              <Text style={timerStyle.exerciseDetails} numberOfLines={1}>
                {i18n.translateExerciseDetails(exercise.details)}
              </Text>
            ) : null}
            {exercise.badgeText ? (
              <View style={timerStyle.exerciseBadge}>
                <Text style={timerStyle.exerciseBadgeText} numberOfLines={1}>
                  {i18n.translateBadgeText(exercise.badgeText)}
                </Text>
              </View>
            ) : null}
          </View>
        </View>

        {/* Jobb oldali gombok */}
        <View style={timerStyle.exerciseRightActions}>
          {/* Befejezést jelölő pipa */}
          <TouchableOpacity
            disabled={!canInteract}
            style={[
              timerStyle.checkBtn,
              isChecked && timerStyle.checkBtnChecked,
              !isViewingToday && timerStyle.checkBtnReadOnly,
            ]}
            activeOpacity={0.7}
            onPress={onToggleCheck}
            hitSlop={{ top: 8, bottom: 8, left: 8, right: 8 }}
          >
            {isChecked ? (
              <Ionicons name="checkmark" size={16} color="#FFFFFF" />
            ) : !isViewingToday ? (
              <Ionicons name="lock-closed" size={11} color="#4A6282" />
            ) : null}
          </TouchableOpacity>

          {/* Nyíl ikon */}
          <View style={timerStyle.chevronWrapper}>
            <Ionicons
              name={isExpanded ? 'chevron-up' : 'chevron-down'}
              size={14}
              color={isExpanded ? Colors.accent.blue : '#506888'}
            />
          </View>
        </View>
      </Pressable>

      {/* Kinyitott részletek */}
      {isExpanded && (
        <View style={timerStyle.expandedContent}>
          <View style={timerStyle.expandedDivider} />

          {/* Gyakorlat animáció */}
          {(startImageUrl || peakImageUrl) ? (
            <View style={timerStyle.motionPlayerWrapper}>
              <ExercisePoseMotionPlayer
                startImageUrl={startImageUrl}
                peakImageUrl={peakImageUrl}
                exerciseTitle={localizedTitle}
                cycleDurationMs={2000}
                height={160}
              />
            </View>
          ) : null}

          {/* Sorozatok és súlyok részletezése */}
          <View style={timerStyle.setsBlock}>
            <View style={timerStyle.setsBlockHeader}>
              <View style={timerStyle.setsBlockTitleRow}>
                <Ionicons name="barbell-outline" size={14} color={Colors.accent.blue} />
                <Text style={timerStyle.setsBlockTitle}>{t('plan.setsSummaryHeading')}</Text>
              </View>

              {canInteract && (
                <TouchableOpacity
                  activeOpacity={0.75}
                  onPress={onEditSets}
                  style={timerStyle.editSetsChip}
                >
                  <Ionicons name="create-outline" size={12} color={Colors.accent.blue} />
                  <Text style={timerStyle.editSetsChipText}>{t('plan.editSetsBtnShort')}</Text>
                </TouchableOpacity>
              )}
            </View>

            {/* Sorozat címkék */}
            <View style={timerStyle.setBadgesRow}>
              {exerciseSets.map((s) => (
                <View key={s.setNumber} style={timerStyle.setPill}>
                  <Text style={timerStyle.setPillNum}>#{s.setNumber}</Text>
                  <Text style={timerStyle.setPillText}>
                    {s.weightKg > 0
                      ? `${s.reps} × ${s.weightKg} kg`
                      : `${s.reps} ${t('plan.repsSuffix')}`}
                  </Text>
                </View>
              ))}
            </View>

            {/* Pihenőidő, kalória és volumen */}
            <View style={timerStyle.setsMetaRow}>
              <View style={timerStyle.setsMetaLeft}>
                <View style={timerStyle.restBadge}>
                  <Ionicons name="time-outline" size={12} color="#60A5FA" />
                  <Text style={timerStyle.restBadgeText}>
                    {exercise.restSeconds || 60} {t('plan.restSuffix')}
                  </Text>
                </View>

                <View style={timerStyle.calorieBadge}>
                  <Ionicons name="flame" size={11} color={Colors.accent.orange} />
                  <Text style={timerStyle.calorieBadgeText}>~{exCalories} kcal</Text>
                </View>
              </View>

              {exerciseVolume > 0 && (
                <Text style={timerStyle.volumeText}>
                  {t('plan.totalVolumeBadge', { vol: exerciseVolume.toLocaleString() })}
                  {exerciseBest1RM > 0 ? ` · ${t('plan.best1RMBadge', { oneRm: exerciseBest1RM })}` : ''}
                </Text>
              )}
            </View>
          </View>

          {/* Rövid leírás */}
          {detail?.description ? (
            <View style={timerStyle.shortDescBox}>
              <Text style={timerStyle.shortDescText} numberOfLines={3}>
                {detail.description}
              </Text>
            </View>
          ) : null}
        </View>
      )}
    </View>
  );
}
