import type { Achievement, PlayerRank } from "@/models/Achievement";
import { achievementsRepository } from "@/repositories/AchievementsRepository";
import { profileRepository } from "@/repositories/ProfileRepository";
import { settingsRepository } from "@/repositories/SettingsRepository";
import { achievementsService } from "@/services/AchievementsService";
import { avatarService } from "@/services/AvatarService";
import { bodyMetricsService } from "@/services/BodyMetricsService";
import { NotificationService } from "@/services/NotificationService";
import { WorkoutQueueService } from "@/services/WorkoutQueueService";
import { DateHelper } from "@/utils/DateHelper";
import type {
  Profile,
  ProfileUpdate,
  UserSettings,
  UserSettingsUpdate,
} from "@/types/profile";
import AsyncStorage from "@react-native-async-storage/async-storage";
import React, {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from "react";
import { useAuth } from "./AuthProvider";
import { useLanguage } from "./LanguageProvider";

export type { Profile };

const PROFILE_CACHE_PREFIX = "@fitbase_profile_cache";
const SETTINGS_CACHE_PREFIX = "@fitbase_settings_cache";

export interface ProfileContextType {
  profile: Profile | null;
  settings: UserSettings | null;
  achievements: Achievement[];
  playerRank: PlayerRank | null;
  loading: boolean;
  error: Error | null;
  refreshProfile: () => Promise<void>;
  updateProfile: (changes: ProfileUpdate) => Promise<Profile>;
  updateSettings: (changes: UserSettingsUpdate) => Promise<UserSettings>;
  updateWorkoutCompletion: (completed: boolean) => Promise<void>;
  recordWorkoutCompleted: (
    caloriesBurned: number,
    durationMinutes?: number,
    exercisesCompleted?: number,
    workoutTitle?: string,
    exerciseDetails?: Array<Record<string, unknown>>,
    sessionDate?: string
  ) => Promise<{ success: boolean; syncedWithServer: boolean; error?: string }>;
  resetProfileStats: () => Promise<void>;
}

export function evaluateCachedStreak(
  currentStreak: number,
  lastWorkoutDate: string | null | undefined,
  todayStr: string,
  userWeekPlan?: Array<{ type: string }> | null
): number {
  if (currentStreak <= 0 || !lastWorkoutDate) return 0;

  const lastIso = lastWorkoutDate.slice(0, 10);
  if (lastIso === todayStr) return currentStreak;

  const [tYear, tMonth, tDay] = todayStr.split('-').map(Number);
  const [lYear, lMonth, lDay] = lastIso.split('-').map(Number);
  if (!tYear || !lYear) return currentStreak;

  const todayUtc = Date.UTC(tYear, tMonth - 1, tDay);
  const lastUtc = Date.UTC(lYear, lMonth - 1, lDay);
  const diffDays = Math.round((todayUtc - lastUtc) / (1000 * 3600 * 24));

  if (diffDays <= 0 || diffDays === 1) return currentStreak;
  if (diffDays > 14) return 0;

  // A felhasználó saját heti tervének figyelembe vétele (0 = Hétfő ... 6 = Vasárnap)
  const planByWeekday: Record<number, string> = {};
  if (userWeekPlan && userWeekPlan.length === 7) {
    userWeekPlan.forEach((day, idx) => {
      planByWeekday[idx] = day.type; // 'workout' vagy 'rest'
    });
  }

  for (let offset = 1; offset < diffDays; offset++) {
    const checkDate = new Date(lYear, lMonth - 1, lDay + offset);
    const jsDay = checkDate.getDay();
    const dayOfWeek = jsDay === 0 ? 6 : jsDay - 1; // 0 = Hétfő, 6 = Vasárnap

    if (userWeekPlan && userWeekPlan.length === 7) {
      const dayType = planByWeekday[dayOfWeek] ?? 'workout';
      if (dayType === 'workout') {
        // Tervezett edzésnap maradt ki a felhasználó saját terve szerint -> a széria megszakadt
        return 0;
      }
    } else {
      // Tartalék (ha még nincs mentett egyéni terv): szerda (2), szombat (5), vasárnap (6) a pihenőnap
      const fallbackRestDays: Record<number, boolean> = {
        2: true,
        5: true,
        6: true,
      };
      if (!fallbackRestDays[dayOfWeek]) {
        return 0;
      }
    }
  }

  return currentStreak;
}

const ProfileContext = createContext<ProfileContextType | null>(null);

export const ProfileProvider = ({ children }: { children: React.ReactNode }) => {
  const { session } = useAuth();
  const { language } = useLanguage();
  const userId = session?.user?.id ?? null;

  const [profile, setProfile] = useState<Profile | null>(null);
  const [settings, setSettings] = useState<UserSettings | null>(null);
  const [dbAchievements, setDbAchievements] = useState<Achievement[] | null>(null);
  const [, setDbRank] = useState<PlayerRank | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<Error | null>(null);

  const getProfileCacheKey = useCallback(
    (uid: string) => `${PROFILE_CACHE_PREFIX}_${uid}`,
    []
  );
  const getSettingsCacheKey = useCallback(
    (uid: string) => `${SETTINGS_CACHE_PREFIX}_${uid}`,
    []
  );

  const refreshProfile = useCallback(async () => {
    if (!userId) {
      bodyMetricsService.setActiveUserId(null);
      avatarService.setActiveUserId(null);
      await NotificationService.getInstance().syncWithAccount(null);
      setProfile(null);
      setSettings(null);
      setDbAchievements(null);
      setDbRank(null);
      setError(null);
      setLoading(false);
      return;
    }

    setLoading(true);
    bodyMetricsService.setActiveUserId(userId);
    avatarService.setActiveUserId(userId);

    try {
      // Szinkronizáljuk a korábban offline tárolt, várakozó edzéseket mielőtt lekérjük az adatokat
      await WorkoutQueueService.processQueue(userId).catch(() => { });

      const [fetchedProfile, fetchedSettings, fetchedAchievements] = await Promise.all([
        profileRepository.get(),
        settingsRepository.get().catch(() => null),
        achievementsRepository.get().catch(() => null),
      ]);

      setProfile(fetchedProfile);
      await AsyncStorage.setItem(
        getProfileCacheKey(userId),
        JSON.stringify(fetchedProfile)
      ).catch(() => { });

      if (fetchedProfile.target_weight !== undefined && fetchedProfile.target_weight !== null) {
        await bodyMetricsService.saveTargetWeight(fetchedProfile.target_weight, userId);
      }

      if (fetchedSettings) {
        setSettings(fetchedSettings);
        await AsyncStorage.setItem(
          getSettingsCacheKey(userId),
          JSON.stringify(fetchedSettings)
        ).catch(() => { });
      }

      if (fetchedAchievements) {
        setDbAchievements(fetchedAchievements.achievements);
        setDbRank(fetchedAchievements.rank);
      }

      await NotificationService.getInstance().syncWithAccount(
        userId,
        fetchedSettings,
        fetchedProfile.streak || 0
      );
      setError(null);
    } catch (err) {
      console.error("Error fetching account profile from database:", err);
      // Helyi gyorsítótár használata offline módban
      try {
        const cachedRaw = await AsyncStorage.getItem(getProfileCacheKey(userId));
        if (cachedRaw) {
          const parsedProfile: Profile = JSON.parse(cachedRaw);
          if (parsedProfile.id === userId) {
            if (parsedProfile.last_workout_date) {
              const todayIso = DateHelper.getLocalDateString();
              let userPlan: Array<{ type: string }> | null = null;
              try {
                const planRaw = await AsyncStorage.getItem(`@fitbase_week_plan_${userId}`);
                if (planRaw) userPlan = JSON.parse(planRaw);
              } catch { }

              parsedProfile.streak = evaluateCachedStreak(
                parsedProfile.streak || 0,
                parsedProfile.last_workout_date,
                todayIso,
                userPlan
              );
            }
            setProfile(parsedProfile);
          }
        }
        const cachedSettingsRaw = await AsyncStorage.getItem(getSettingsCacheKey(userId));
        if (cachedSettingsRaw) {
          const parsedSettings: UserSettings = JSON.parse(cachedSettingsRaw);
          if (parsedSettings.user_id === userId) {
            setSettings(parsedSettings);
          }
        }
      } catch {
        // Gyorsítótár olvasási hiba figyelmen kívül hagyása
      }
      setError(err instanceof Error ? err : new Error(String(err)));
    } finally {
      setLoading(false);
    }
  }, [userId, getProfileCacheKey, getSettingsCacheKey]);

  const updateProfile = useCallback(
    async (changes: ProfileUpdate): Promise<Profile> => {
      const updated = await profileRepository.update(changes);
      setProfile(updated);
      if (userId) {
        await AsyncStorage.setItem(
          getProfileCacheKey(userId),
          JSON.stringify(updated)
        ).catch(() => { });
        if (changes.target_weight !== undefined) {
          await bodyMetricsService.saveTargetWeight(changes.target_weight ?? null, userId);
        }
      }
      return updated;
    },
    [userId, getProfileCacheKey]
  );

  const updateSettings = useCallback(
    async (changes: UserSettingsUpdate): Promise<UserSettings> => {
      const updated = await settingsRepository.update(changes);
      setSettings(updated);
      if (userId) {
        await AsyncStorage.setItem(
          getSettingsCacheKey(userId),
          JSON.stringify(updated)
        ).catch(() => { });
        await NotificationService.getInstance().syncWithAccount(
          userId,
          updated,
          profile?.streak || 0
        );
      }
      return updated;
    },
    [userId, getSettingsCacheKey, profile?.streak]
  );

  const recordWorkoutCompleted = useCallback(
    async (
      caloriesBurned: number,
      durationMinutes?: number,
      exercisesCompleted?: number,
      workoutTitle?: string,
      exerciseDetails?: Array<Record<string, unknown>>,
      sessionDate?: string
    ): Promise<{ success: boolean; syncedWithServer: boolean; error?: string }> => {
      if (!userId) return { success: false, syncedWithServer: false, error: "Nem található bejelentkezett felhasználó" };

      const sessionMins = durationMinutes && durationMinutes > 0 ? durationMinutes : null;
      const calBurned = caloriesBurned && caloriesBurned > 0 ? caloriesBurned : null;
      const resolvedSessionDate = sessionDate || DateHelper.getLocalDateString();

      const payload = {
        calories_burned: calBurned,
        duration_minutes: sessionMins,
        exercises_completed: exercisesCompleted ?? 1,
        workout_title: workoutTitle ?? "Workout Session",
        exercise_details: exerciseDetails || [],
        session_date: resolvedSessionDate,
      };

      try {
        const result = await profileRepository.completeWorkout(payload);

        setProfile(result.profile);
        await AsyncStorage.setItem(
          getProfileCacheKey(userId),
          JSON.stringify(result.profile)
        ).catch(() => { });

        // Jelvények és eredmények újratöltése az adatbázisból
        const syncedAch = await achievementsRepository.get().catch(() => null);
        if (syncedAch) {
          setDbAchievements(syncedAch.achievements);
          setDbRank(syncedAch.rank);
        }

        await NotificationService.getInstance().syncWithAccount(
          userId,
          settings,
          result.profile.streak || 0
        );

        return { success: true, syncedWithServer: true };
      } catch (err) {
        console.warn("Failed to record workout on server, queuing offline and updating account-scoped state:", err);

        //Biztonságos elmentés az offline várólistába (hálózat visszatérésekor automatikusan beküldésre kerül)
        await WorkoutQueueService.enqueue(userId, payload);

        // Heti terv lekérése a helyi gyorsítótárból a pontos egyéni szériaszámításhoz
        let userPlan: Array<{ type: string }> | null = null;
        try {
          const planRaw = await AsyncStorage.getItem(`@fitbase_week_plan_${userId}`);
          if (planRaw) userPlan = JSON.parse(planRaw);
        } catch { }

        // Helyi profil állapot frissítése
        setProfile((prev) => {
          if (!prev) return prev;
          const todayIso = resolvedSessionDate;
          const lastDate = prev.last_workout_date ? prev.last_workout_date.slice(0, 10) : null;
          let newStreak = prev.streak || 0;

          if (lastDate === todayIso) {
            // Ugyanarra a napra már rögzítve lett az edzés: ne duplázzuk a számlálókat
            return prev;
          } else if (lastDate) {
            const priorStreak = evaluateCachedStreak(prev.streak || 0, prev.last_workout_date, todayIso, userPlan);
            newStreak = priorStreak > 0 ? priorStreak + 1 : 1;
          } else {
            newStreak = 1;
          }

          const addedCalories = calBurned ?? 0;
          const addedMinutes = sessionMins ?? 0;
          const newBestStreak = Math.max(prev.best_streak || 0, newStreak);
          const newSessions = (prev.sessions_this_week || 0) + 1;
          const newTotalWorkouts = Math.max((prev.total_workouts || 0) + 1, newSessions);
          const baseMinutes = prev.total_minutes ?? 0;
          const newMinutes = baseMinutes + addedMinutes;
          const newHours = Math.round(newMinutes / 60);

          const fallbackUpdated: Profile = {
            ...prev,
            streak: newStreak,
            best_streak: newBestStreak,
            sessions_this_week: newSessions,
            total_workouts: newTotalWorkouts,
            estimated_calories_today: addedCalories,
            total_calories_burned: (prev.total_calories_burned || 0) + addedCalories,
            total_hours: newHours,
            total_minutes: newMinutes,
            last_workout_date: todayIso,
          };

          AsyncStorage.setItem(
            getProfileCacheKey(userId),
            JSON.stringify(fallbackUpdated)
          ).catch(() => { });

          return fallbackUpdated;
        });

        return {
          success: true,
          syncedWithServer: false,
          error: (err as any)?.message || "offline",
        };
      }
    },
    [userId, getProfileCacheKey, settings]
  );

  const updateWorkoutCompletion = useCallback(
    async (completed: boolean) => {
      if (completed) {
        await recordWorkoutCompleted(350, 45, 1, "Scheduled Workout");
      }
    },
    [recordWorkoutCompleted]
  );

  const resetProfileStats = useCallback(async () => {
    if (!userId) return;
    try {
      const updated = await profileRepository.resetStats();
      setProfile(updated);
      await AsyncStorage.setItem(
        getProfileCacheKey(userId),
        JSON.stringify(updated)
      ).catch(() => { });
    } catch (e) {
      console.warn("Failed to reset profile stats on backend:", e);
    }
  }, [userId, getProfileCacheKey]);

  useEffect(() => {
    refreshProfile();
  }, [refreshProfile]);

  const achievements = useMemo(() => {
    return achievementsService.getAchievements(profile, dbAchievements);
  }, [profile, dbAchievements, language]);

  const playerRank = useMemo(() => {
    return achievementsService.calculatePlayerRank(achievements);
  }, [achievements, language]);

  const contextValue = useMemo<ProfileContextType>(
    () => ({
      profile, settings, achievements, playerRank, loading, error,
      refreshProfile, updateProfile, updateSettings, updateWorkoutCompletion,
      recordWorkoutCompleted, resetProfileStats,
    }),
    [
      profile, settings, achievements, playerRank, loading, error,
      refreshProfile, updateProfile, updateSettings, updateWorkoutCompletion,
      recordWorkoutCompleted, resetProfileStats,
    ]
  );

  return (
    <ProfileContext.Provider value={contextValue}>
      {children}
    </ProfileContext.Provider>
  );
};

export const useProfile = () => {
  const context = useContext(ProfileContext);
  if (!context) {
    throw new Error("useProfile must be within ProfileProvider");
  }
  return context;
};
