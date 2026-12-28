import type { MealCompositionState } from "./mealFlow";

export type ScheduledLocal = { date: string; time: string };

export type DraftMealData = Omit<MealCompositionState, "image_base64" | "image_url"> & {
  confidence: number | null;
  source_type: string;
  telegram_file_id: string | null;
  user_text?: string | null;
};

export interface PhotoMealDraft {
  id: string;
  userId: number;
  image: Blob;
  capturedAt: number;
  scheduled: ScheduledLocal;
  comment: string;
  corrections: string[];
  revision: number;
  result?: DraftMealData;
  pendingAnalysis?: { correction?: string; operationId?: string };
  pendingSave?: boolean;
}

const DATABASE = "mealmentor-photo-drafts";
const STORE = "drafts";

function openDraftDatabase(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open(DATABASE, 1);
    request.onupgradeneeded = () => {
      request.result.createObjectStore(STORE, { keyPath: "id" }).createIndex("userId", "userId");
    };
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

async function transact<T>(
  mode: IDBTransactionMode,
  run: (store: IDBObjectStore, result: (value: T) => void, abort: (error: Error) => void) => void,
): Promise<T> {
  const db = await openDraftDatabase();
  try {
    return await new Promise<T>((resolve, reject) => {
      const tx = db.transaction(STORE, mode);
      let value: T;
      let error: Error | undefined;
      tx.oncomplete = () => resolve(value);
      tx.onabort = () => reject(error ?? tx.error ?? new Error("Не удалось сохранить черновик."));
      run(tx.objectStore(STORE), (nextValue) => { value = nextValue; }, (cause) => {
        error = cause;
        tx.abort();
      });
    });
  } finally {
    db.close();
  }
}

export function listPhotoDrafts(userId: number): Promise<PhotoMealDraft[]> {
  return transact("readonly", (store, result) => {
    const request = store.index("userId").getAll(userId);
    request.onsuccess = () => result(
      (request.result as PhotoMealDraft[]).sort((a, b) => b.capturedAt - a.capturedAt),
    );
  });
}

export function addPhotoDraft(draft: PhotoMealDraft): Promise<PhotoMealDraft> {
  return transact("readwrite", (store, result) => {
    store.add(draft);
    result(draft);
  });
}

type DraftChanges = Partial<Pick<PhotoMealDraft,
  "scheduled" | "comment" | "corrections" | "result" | "pendingAnalysis" | "pendingSave"
>>;

export function updatePhotoDraft(draft: PhotoMealDraft, changes: DraftChanges): Promise<PhotoMealDraft> {
  return transact("readwrite", (store, result, abort) => {
    const request = store.get(draft.id);
    request.onsuccess = () => {
      const current = request.result as PhotoMealDraft | undefined;
      if (!current || current.userId !== draft.userId || current.revision !== draft.revision) {
        abort(new Error("Черновик изменился. Откройте его заново из списка."));
        return;
      }
      const next = { ...current, ...changes, revision: current.revision + 1 };
      // Keep generic evidence only. Re-evaluate against the signed-in profile on restore.
      if (next.result) {
        const { allergen_review: _, ...result } = next.result;
        store.put({ ...next, result });
      } else store.put(next);
      result(next);
    };
  });
}

export function removePhotoDraft(draft: PhotoMealDraft): Promise<void> {
  return transact("readwrite", (store, result, abort) => {
    const request = store.get(draft.id);
    request.onsuccess = () => {
      const current = request.result as PhotoMealDraft | undefined;
      if (current && (current.userId !== draft.userId || current.revision !== draft.revision)) {
        abort(new Error("Черновик изменился. Откройте его заново из списка."));
        return;
      }
      store.delete(draft.id);
      result(undefined);
    };
  });
}
