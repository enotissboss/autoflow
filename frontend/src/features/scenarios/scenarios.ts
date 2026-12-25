import { getDefaultFormState, type RJSFSchema } from "@rjsf/utils";
import validator from "@rjsf/validator-ajv8";
import type { Graph } from "../../api/types";
import { blockOf, type BlockCatalog } from "../flow-editor/blockCatalog";
import { schemaPaths } from "../flow-editor/templates";

/**
 * Готовые сценарии: схема создаётся собранной из последних версий блоков каталога,
 * остаётся выбрать подключения (подсказки «Не выбран бот» ведут в мастер).
 */
export type Scenario = {
  id: string;
  icon: string;
  title: string;
  description: string;
  /** Что понадобится подключить — для карточки. */
  needs: string[];
  /** null — в каталоге нет нужного блока. */
  build: (blocks: BlockCatalog) => Graph | null;
};

type NodeSpec = { id: string; type: string; settings?: (paths: TriggerPaths) => Record<string, unknown> };
type EdgeSpec = [source: string, target: string, port?: string];
/** Пути данных триггера сообщений: у версий 1 и 2 текст лежит в разных местах. */
type TriggerPaths = { text: string; photo: string | null };

const STEP_Y = 170;

function triggerPaths(blocks: BlockCatalog): TriggerPaths {
  const def = blockOf(blocks, "telegram.message_received");
  const paths = def ? schemaPaths(def.output_schema as Parameters<typeof schemaPaths>[0]) : [];
  return {
    text: paths.includes("text") ? "text" : "message.text",
    photo: paths.includes("photo.file_id") ? "photo.file_id" : null,
  };
}

/** Собирает схему: настройки — по умолчанию из settings_schema + свои (только поля, что есть в схеме блока). */
function assemble(blocks: BlockCatalog, nodes: NodeSpec[], edges: EdgeSpec[]): Graph | null {
  const paths = triggerPaths(blocks);
  const depth = new Map<string, number>([[nodes[0].id, 0]]);
  for (const [s, t] of edges) depth.set(t, (depth.get(s) ?? 0) + 1);
  const built = [];
  for (const spec of nodes) {
    const def = blockOf(blocks, spec.type);
    if (!def) return null;
    const schema = def.settings_schema as RJSFSchema;
    const known = Object.keys(schema.properties ?? {});
    const own = Object.fromEntries(
      Object.entries(spec.settings?.(paths) ?? {}).filter(([k]) => known.includes(k)),
    );
    const defaults = (getDefaultFormState(validator, schema, {}) ?? {}) as Record<string, unknown>;
    built.push({
      id: spec.id,
      type: def.type,
      version: def.version,
      settings: { ...defaults, ...own },
      ui: { x: 0, y: (depth.get(spec.id) ?? 0) * STEP_Y },
    });
  }
  return {
    schema_version: 1,
    nodes: built,
    edges: edges.map(([source, target, port], i) => ({
      id: `e${i + 1}`,
      source,
      source_port: port ?? "default",
      target,
    })),
  };
}

const t = (paths: TriggerPaths, key: keyof TriggerPaths) => `{{ n1.${paths[key]} }}`;
const CHAT = "{{ n1.message.chat.id }}";

export const SCENARIOS: Scenario[] = [
  {
    id: "ai-reply",
    icon: "✨",
    title: "ИИ отвечает на сообщения в чате",
    description: "Бот получает сообщение, ИИ пишет ответ, бот отвечает в том же чате.",
    needs: ["Telegram-бот", "ключ OpenRouter"],
    build: (blocks) =>
      assemble(
        blocks,
        [
          { id: "n1", type: "telegram.message_received", settings: () => ({ content: "text" }) },
          {
            id: "n2",
            type: "ai.ask",
            settings: (p) => ({
              system: "Ты вежливый помощник компании. Отвечай кратко и по делу, на русском языке.",
              prompt: t(p, "text"),
            }),
          },
          {
            id: "n3",
            type: "telegram.send_message",
            settings: () => ({ chat_id: CHAT, text: "{{ n2.text }}", reply_to_trigger: true }),
          },
        ],
        [
          ["n1", "n2"],
          ["n2", "n3"],
        ],
      ),
  },
  {
    id: "photo-to-sheet",
    icon: "📷",
    title: "Фото из чата в Google Таблицу",
    description: "Каждое фото из чата — строкой в таблицу: дата, автор, подпись, фото. Бот подтверждает.",
    needs: ["Telegram-бот", "Google-аккаунт"],
    build: (blocks) =>
      triggerPaths(blocks).photo
        ? assemble(
            blocks,
            [
              {
                id: "n1",
                type: "telegram.message_received",
                settings: () => ({ content: "photo", only_text: false }),
              },
              {
                id: "n2",
                type: "google_sheets.append_row",
                settings: (p) => ({
                  values: [
                    "{{ n1.message.date }}",
                    "{{ n1.message.from.first_name }}",
                    t(p, "text"),
                    t(p, "photo"),
                  ],
                }),
              },
              {
                id: "n3",
                type: "telegram.send_message",
                settings: () => ({
                  chat_id: CHAT,
                  text: "Фото сохранено в таблицу ✅",
                  reply_to_trigger: true,
                }),
              },
            ],
            [
              ["n1", "n2"],
              ["n2", "n3"],
            ],
          )
        : null,
  },
  {
    id: "daily-reminder",
    icon: "⏰",
    title: "Ежедневное напоминание в канал",
    description: "Каждый день в 09:00 бот пишет сообщение в канал или группу.",
    needs: ["Telegram-бот", "ID канала или группы"],
    build: (blocks) =>
      assemble(
        blocks,
        [
          { id: "n1", type: "schedule.daily", settings: () => ({ time: "09:00", times: ["09:00"] }) },
          {
            id: "n2",
            type: "telegram.send_message",
            settings: () => ({ text: "Доброе утро! Не забудьте отметить задачи на сегодня 🙂" }),
          },
        ],
        [["n1", "n2"]],
      ),
  },
  {
    id: "requests-to-sheet",
    icon: "📝",
    title: "Заявки из чата в таблицу",
    description: "Сообщения со словом «заявка» записываются в Google Таблицу, бот отвечает «Заявка принята».",
    needs: ["Telegram-бот", "Google-аккаунт"],
    build: (blocks) =>
      assemble(
        blocks,
        [
          { id: "n1", type: "telegram.message_received" },
          {
            id: "n2",
            type: "condition.text_contains",
            settings: (p) => ({ value: t(p, "text"), contains: "заявка" }),
          },
          {
            id: "n3",
            type: "google_sheets.append_row",
            settings: (p) => ({
              values: ["{{ n1.message.date }}", "{{ n1.message.from.first_name }}", t(p, "text")],
            }),
          },
          {
            id: "n4",
            type: "telegram.send_message",
            settings: () => ({
              chat_id: CHAT,
              text: "Заявка принята, скоро ответим!",
              reply_to_trigger: true,
            }),
          },
        ],
        [
          ["n1", "n2"],
          ["n2", "n3", "true"],
          ["n3", "n4"],
        ],
      ),
  },
];
