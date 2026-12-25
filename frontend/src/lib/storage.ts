// localStorage может быть недоступен (приватный режим, запрет cookie) — тогда просто ничего не помним.

export function readStorage(key: string): string | null {
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
}

export function writeStorage(key: string, value: string | null) {
  try {
    if (value === null) window.localStorage.removeItem(key);
    else window.localStorage.setItem(key, value);
  } catch {
    // нет хранилища — настройка живёт до перезагрузки
  }
}

/** То же для sessionStorage: живёт до закрытия вкладки. */
export function readSession(key: string): string | null {
  try {
    return window.sessionStorage.getItem(key);
  } catch {
    return null;
  }
}

export function writeSession(key: string, value: string | null) {
  try {
    if (value === null) window.sessionStorage.removeItem(key);
    else window.sessionStorage.setItem(key, value);
  } catch {
    // нет хранилища — открытая тема живёт до перезагрузки
  }
}
