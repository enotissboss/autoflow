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

type NodeSpec = {
  id: string;
  type: string;
  settings?: (paths: TriggerPaths) => Record<string, unknown>;
  /** Столбец на холсте: ветки схемы рядом, а не друг на друге (0 — основной). */
  x?: number;
};
type EdgeSpec = [source: string, target: string, port?: string];
/** Пути данных триггера сообщений: у версий 1 и 2 текст лежит в разных местах. */
type TriggerPaths = { text: string; photo: string | null };

const STEP_Y = 170;
const STEP_X = 300;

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
      ui: { x: (spec.x ?? 0) * STEP_X, y: (depth.get(spec.id) ?? 0) * STEP_Y },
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
  {
    id: "wallets-below-limit",
    icon: "💰",
    title: "Баланс кошельков ниже лимита",
    description:
      "Каждые 30 минут проверяет кошельки из таблицы и пишет, какие опустились ниже лимита — один раз, без повторов каждые полчаса. Отдельно — какие не удалось проверить.",
    needs: ["Google-аккаунт", "ключ Tronscan или Etherscan", "Telegram-бот", "ID чата"],
    build: (blocks) =>
      assemble(
        blocks,
        [
          { id: "n1", type: "schedule.interval", settings: () => ({ every: 30, unit: "minutes" }) },
          {
            id: "n2",
            type: "google_sheets.read_range",
            settings: () => ({ range: "A1:E200", header_row: true }),
          },
          {
            id: "n3",
            type: "crypto.balance",
            settings: () => ({ rows: "{{ n2.rows }}", address_field: "Кошелёк", asset_field: "Валюта" }),
          },
          {
            id: "n4",
            type: "transform.filter_list",
            settings: () => ({
              items: "{{ n3.items }}",
              field: "balance",
              operator: "lt",
              value_field: "row.Лимит",
            }),
          },
          // Только кошельки, что опустились ниже лимита с прошлой проверки: без повторов.
          {
            id: "n5",
            type: "list.changes",
            settings: () => ({ items: "{{ n4.items }}", key_field: "address", first_run: "all" }),
          },
          {
            id: "n6",
            type: "condition.number",
            settings: () => ({ value: "{{ n5.new_count }}", operator: "gt", number: "0" }),
          },
          {
            id: "n7",
            type: "transform.format_list",
            settings: () => ({
              items: "{{ n5.new }}",
              header: "⚠️ Баланс ниже лимита:\n",
              template:
                "{{ item.row.Описание }} {{ item.address }}\nбаланс {{ item.balance }} {{ item.asset }}, лимит {{ item.row.Лимит }}\n{{ item.url }}",
              separator: "\n\n",
            }),
          },
          { id: "n8", type: "telegram.send_message", settings: () => ({ text: "{{ n7.text }}" }) },
          {
            id: "n9",
            type: "transform.filter_list",
            x: 1,
            settings: () => ({ items: "{{ n3.items }}", field: "error", operator: "not_empty" }),
          },
          {
            id: "n10",
            type: "list.changes",
            x: 1,
            settings: () => ({ items: "{{ n9.items }}", key_field: "address", first_run: "all" }),
          },
          {
            id: "n11",
            type: "condition.number",
            x: 1,
            settings: () => ({ value: "{{ n10.new_count }}", operator: "gt", number: "0" }),
          },
          {
            id: "n12",
            type: "transform.format_list",
            x: 1,
            settings: () => ({
              items: "{{ n10.new }}",
              header: "❗ Не удалось проверить баланс:\n",
              template: "{{ item.address }} — {{ item.error }}",
            }),
          },
          {
            id: "n13",
            type: "telegram.send_message",
            x: 1,
            settings: () => ({ text: "{{ n12.text }}" }),
          },
        ],
        [
          ["n1", "n2"],
          ["n2", "n3"],
          ["n3", "n4"],
          ["n4", "n5"],
          ["n5", "n6"],
          ["n6", "n7", "true"],
          ["n7", "n8"],
          ["n3", "n9"],
          ["n9", "n10"],
          ["n10", "n11"],
          ["n11", "n12", "true"],
          ["n12", "n13"],
        ],
      ),
  },
  {
    id: "payments-confirm",
    icon: "💳",
    title: "Подтверждение оплат кнопками",
    description:
      "Каждое утро бот спрашивает по каждой неотмеченной оплате из таблицы «Пришла?» с кнопками и присылает сводку: что не пришло или осталось без ответа.",
    needs: ["Google-аккаунт", "Telegram-бот", "ID чата"],
    build: (blocks) =>
      assemble(
        blocks,
        [
          { id: "n1", type: "schedule.daily", settings: () => ({ time: "10:00", times: ["10:00"] }) },
          {
            id: "n2",
            type: "google_sheets.read_range",
            settings: () => ({ range: "A1:E300", header_row: true }),
          },
          {
            id: "n3",
            type: "transform.filter_list",
            settings: () => ({ items: "{{ n2.rows }}", field: "Статус", operator: "empty" }),
          },
          {
            id: "n4",
            type: "condition.number",
            settings: () => ({ value: "{{ n3.count }}", operator: "gt", number: "0" }),
          },
          {
            id: "n5",
            type: "telegram.ask_each",
            settings: () => ({
              items: "{{ n3.items }}",
              text: "💳 {{ item.Клиент }}: {{ item.Сумма }} ₽ от {{ item.Дата }}. Оплата пришла?",
              buttons: ["Пришла", "Не пришла"],
              timeout_minutes: 240,
            }),
          },
          // Всё, кроме «Пришла»: «Не пришла» и вопросы без ответа к концу ожидания.
          {
            id: "n6",
            type: "transform.filter_list",
            settings: () => ({
              items: "{{ n5.answers }}",
              field: "button",
              operator: "ne",
              value: "Пришла",
            }),
          },
          {
            id: "n7",
            type: "condition.number",
            settings: () => ({ value: "{{ n6.count }}", operator: "gt", number: "0" }),
          },
          {
            id: "n8",
            type: "transform.format_list",
            settings: () => ({
              items: "{{ n6.items }}",
              header: "⚠️ Оплаты не пришли или остались без ответа:\n",
              template: "• {{ item.item.Клиент }} — {{ item.item.Сумма }} ₽",
            }),
          },
          { id: "n9", type: "telegram.send_message", settings: () => ({ text: "{{ n8.text }}" }) },
          {
            id: "n10",
            type: "telegram.send_message",
            x: 1,
            settings: () => ({ text: "✅ Все оплаты подтверждены: {{ n5.answered_count }} из {{ n5.total }}." }),
          },
        ],
        [
          ["n1", "n2"],
          ["n2", "n3"],
          ["n3", "n4"],
          ["n4", "n5", "true"],
          ["n5", "n6", "done"],
          ["n5", "n6", "timeout"],
          ["n6", "n7"],
          ["n7", "n8", "true"],
          ["n8", "n9"],
          ["n7", "n10", "false"],
        ],
      ),
  },
  {
    id: "shift-screenshot",
    icon: "🧾",
    title: "Сверка смены по скриншоту",
    description:
      "Кассир присылает скриншот итогов смены. ИИ читает суммы, бот проверяет «наличные + терминал = итого» и при расхождении просит проверить, напоминает, а без ответа сообщает руководителю.",
    needs: ["Telegram-бот", "ключ OpenRouter", "ID чата руководителя"],
    build: (blocks) =>
      assemble(
        blocks,
        [
          { id: "n1", type: "telegram.message_received", settings: () => ({ albums: "join" }) },
          { id: "n2", type: "condition.boolean", settings: () => ({ value: "{{ n1.has_photo }}" }) },
          {
            id: "n3",
            type: "ai.read_photo",
            settings: () => ({
              photos: "{{ n1.photos }}",
              instruction: "Скриншот итогов смены кассы. Суммы — в рублях, без пробелов и знака валюты.",
              fields: [
                { name: "Наличные", kind: "number", required: true, hint: "Наличные за смену" },
                { name: "Терминал", kind: "number", required: true, hint: "Оплаты картой за смену" },
                { name: "Итого", kind: "number", required: true, hint: "Итог смены" },
              ],
            }),
          },
          {
            id: "n4",
            type: "telegram.send_message",
            x: 1,
            settings: () => ({
              chat_id: CHAT,
              text: "Не получилось прочитать скриншот — пришлите его целиком и чётче.",
              reply_to_trigger: true,
            }),
          },
          {
            id: "n5",
            type: "data.math",
            settings: () => ({ a: "{{ n3.field_1 }}", operation: "add", b: "{{ n3.field_2 }}" }),
          },
          {
            id: "n6",
            type: "data.math",
            settings: () => ({ a: "{{ n3.field_3 }}", operation: "sub", b: "{{ n5.result }}" }),
          },
          // Расхождение до рубля в любую сторону — сходится.
          {
            id: "n7",
            type: "condition.number",
            settings: () => ({ value: "{{ n6.result }}", operator: "between", number: "-1", number_to: "1" }),
          },
          {
            id: "n8",
            type: "telegram.send_message",
            settings: () => ({
              chat_id: CHAT,
              text: "✅ Сходится: наличные {{ n3.field_1 }} + терминал {{ n3.field_2 }} = {{ n3.field_3 }}",
              reply_to_trigger: true,
            }),
          },
          {
            id: "n9",
            type: "telegram.ask_buttons",
            x: 1,
            settings: () => ({
              chat_id: CHAT,
              text: "⚠️ Не сходится на {{ n6.result }} ₽: наличные {{ n3.field_1 }} + терминал {{ n3.field_2 }}, итого {{ n3.field_3 }}. Проверьте, пожалуйста.",
              buttons: ["Исправлю", "Всё верно"],
              timeout_minutes: 60,
              remind_times: 3,
              remind_minutes: 10,
            }),
          },
          {
            id: "n10",
            type: "telegram.send_message",
            x: 1,
            settings: () => ({
              text: "❗ Кассир не ответил: расхождение {{ n6.result }} ₽ в смене (итого {{ n3.field_3 }}).",
            }),
          },
        ],
        [
          ["n1", "n2"],
          ["n2", "n3", "true"],
          ["n3", "n4", "not_recognized"],
          ["n3", "n5", "recognized"],
          ["n5", "n6"],
          ["n6", "n7"],
          ["n7", "n8", "true"],
          ["n7", "n9", "false"],
          ["n9", "n10", "timeout"],
        ],
      ),
  },
];
