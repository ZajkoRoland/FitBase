import AsyncStorage from '@react-native-async-storage/async-storage';
import { profileRepository, WorkoutCompleteApiResponse } from '@/repositories/ProfileRepository';
import type { WorkoutCompletePayload } from '@/types/profile';

export interface QueuedWorkoutItem {
  id: string;
  userId: string;
  payload: WorkoutCompletePayload;
  queuedAt: string;
}

export class WorkoutQueueService {
  private static getQueueKey(userId: string): string {
    return `@fitbase_pending_workouts_${userId}`;
  }


  // Lekéri a felhasználóhoz tartozó várakozó, még szinkronizálatlan edzéseket.

  public static async getQueue(userId: string): Promise<QueuedWorkoutItem[]> {
    try {
      const raw = await AsyncStorage.getItem(this.getQueueKey(userId));
      return raw ? JSON.parse(raw) : [];
    } catch {
      return [];
    }
  }

  // Sorba állítja a mentésre váró edzést a helyi tárhelyen.
  // Ha ugyanarra a dátumra már van egy várakozó bejegyzés, frissíti azt.

  public static async enqueue(userId: string, payload: WorkoutCompletePayload): Promise<void> {
    try {
      const queue = await this.getQueue(userId);
      const existingIndex = queue.findIndex(
        (item) => item.payload.session_date === payload.session_date
      );

      const newItem: QueuedWorkoutItem = {
        id: `queued_${Date.now()}_${Math.random().toString(36).substring(2, 7)}`,
        userId,
        payload,
        queuedAt: new Date().toISOString(),
      };

      if (existingIndex >= 0) {
        queue[existingIndex] = newItem;
      } else {
        queue.push(newItem);
      }

      await AsyncStorage.setItem(this.getQueueKey(userId), JSON.stringify(queue));
      console.log(`[WorkoutQueueService] Edzés sikeresen sorba állítva (${payload.session_date})`);
    } catch (err) {
      console.warn('[WorkoutQueueService] Nem sikerült sorba állítani az edzést:', err);
    }
  }


  // Töröl egy feldolgozott elemet a sorból.

  public static async remove(userId: string, id: string): Promise<void> {
    try {
      const queue = await this.getQueue(userId);
      const filtered = queue.filter((item) => item.id !== id);
      await AsyncStorage.setItem(this.getQueueKey(userId), JSON.stringify(filtered));
    } catch (err) {
      console.warn('[WorkoutQueueService] Hiba a sorban lévő elem törlésekor:', err);
    }
  }


  //Feldolgozza a várakozó edzéseket: megpróbálja beküldeni őket a szerverre.
  //Sikeres beküldés esetén törli az adott elemet a várakozási sorból.

  public static async processQueue(
    userId: string,
    onSuccess?: (res: WorkoutCompleteApiResponse) => void
  ): Promise<{ syncedCount: number; remainingCount: number }> {
    const queue = await this.getQueue(userId);
    if (queue.length === 0) {
      return { syncedCount: 0, remainingCount: 0 };
    }

    let syncedCount = 0;
    const remaining: QueuedWorkoutItem[] = [];

    for (const item of queue) {
      try {
        const res = await profileRepository.completeWorkout(item.payload);
        syncedCount++;
        console.log(`[WorkoutQueueService] Offline edzés sikeresen szinkronizálva: ${item.payload.session_date}`);
        if (onSuccess) {
          onSuccess(res);
        }
      } catch {
        // Hálózat még mindig nem elérhető vagy szerverhiba: marad a sorban a következő próbálkozásig
        remaining.push(item);
      }
    }

    await AsyncStorage.setItem(this.getQueueKey(userId), JSON.stringify(remaining));
    return { syncedCount, remainingCount: remaining.length };
  }
}
