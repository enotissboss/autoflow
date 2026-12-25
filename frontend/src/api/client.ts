import createClient, { type Middleware } from "openapi-fetch";
import type { paths } from "./schema";
import { ApiError } from "./errors";
import { preferHeader, readScenario } from "./mockScenario";

export const api = createClient<paths>({ baseUrl: "", credentials: "include" });

if (import.meta.env.DEV) {
  const mock: Middleware = {
    onRequest({ request }) {
      const prefer = preferHeader(request.url, request.method, readScenario());
      if (prefer) request.headers.set("Prefer", prefer);
      return request;
    },
  };
  api.use(mock);
}

type Result<T> = { data?: T; error?: unknown; response: Response };

/** Ждёт ответ: ошибка → throw ApiError, иначе data. */
export async function unwrap<T>(promise: Promise<Result<T>>): Promise<T> {
  let res: Result<T>;
  try {
    res = await promise;
  } catch {
    throw ApiError.network();
  }
  if (!res.response.ok || res.error !== undefined) throw ApiError.fromResponse(res.response, res.error);
  return res.data as T;
}
