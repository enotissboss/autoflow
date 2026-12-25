import type { DataKind, TemplateOption } from "../flow-editor/templates";

/**
 * Вопрос вместо технического названия поля: «Куда отправить» вместо «ID чата».
 * Ключ — тип блока, затем имя поля. Хранение не меняется: те же шаблоны {{ … }}.
 */
export const QUESTIONS: Record<string, Record<string, string>> = {
  "telegram.send_message": { chat_id: "Куда отправить" },
  "telegram.send_photo": { chat_id: "Куда отправить", photo: "Какое фото отправить" },
  "telegram.wait_message": {
    chat_id: "В каком чате ждать",
    from_user_id: "От кого ждём сообщение",
    reply_to_message_id: "Ответ на какое сообщение ждём",
  },
  "telegram.wait_reaction": {
    chat_id: "В каком чате ждать реакцию",
    message_id: "Реакцию на какое сообщение ждём",
  },
  "ai.ask": { photo_file_id: "Какое фото показать ИИ" },
};

type Kind = Exclude<DataKind, null>;

/** «Другое — ввести вручную» для каждого типа данных. */
export const CUSTOM_LABEL: Record<Kind, string> = {
  chat: "В другой чат — ввести ID или @канал",
  file: "Другое фото — вставить file_id",
  message: "Другое сообщение — ввести ID",
  user: "Другой человек — ввести ID",
};

/** Вариант «пусто» у необязательного поля. */
export const NONE_LABEL: Record<Kind, string> = {
  chat: "Не указывать",
  file: "Без фото",
  message: "Любое сообщение",
  user: "Любой человек",
};

/** Подпись варианта по-русски: «Тот же чат, откуда пришло сообщение («Сообщение в Telegram»)». */
export function choiceLabel(kind: Kind, o: TemplateOption, all: TemplateOption[]): string {
  // У блока несколько данных одного типа — уточняем каким полем.
  const many = all.filter((x) => x.nodeId === o.nodeId).length > 1;
  const suffix = many ? ` — ${o.label.toLowerCase()}` : "";
  switch (kind) {
    case "chat":
      return o.path === "message.chat.id"
        ? `В тот же чат, откуда пришло сообщение («${o.group}»)`
        : `В тот же чат, что в «${o.group}»${suffix}`;
    case "user":
      return `Тот же человек, что в «${o.group}»${suffix}`;
    case "message":
      return `Сообщение из «${o.group}»${suffix}`;
    case "file":
      return `${o.label} из «${o.group}»`;
  }
}
