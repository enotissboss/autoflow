import { Modal } from "@mantine/core";
import { useCredentialTypes } from "../../api/queries/credentials";
import type { Credential } from "../../api/types";
import { ErrorState } from "../../components/ErrorState";
import { Loader } from "../../components/Loader";
import { CredentialWizard } from "./CredentialWizard";
import { acceptedTypes } from "./guides";

type Props = {
  opened: boolean;
  onClose: () => void;
  /** Тип подключения: из блока — только он (у «telegram» — бот или аккаунт); null — человек выбирает сам. */
  type?: string | null;
  onCreated: (c: Credential) => void;
};

/** Мастер нового подключения поверх текущей страницы (редактор, «Подключения»). */
export function CredentialWizardModal({ opened, onClose, type, onCreated }: Props) {
  const types = useCredentialTypes();
  const accepted = acceptedTypes(type);
  const list = types.data?.filter((t) => !type || accepted.includes(t.type)) ?? [];
  return (
    <Modal opened={opened} onClose={onClose} title="Новое подключение" centered size="lg">
      {types.isPending ? (
        <Loader />
      ) : types.error ? (
        <ErrorState error={types.error} onRetry={() => types.refetch()} />
      ) : (
        <CredentialWizard
          // Каждое открытие — с первого шага.
          key={String(opened)}
          types={list.length ? list : types.data!}
          initialType={accepted.length === 1 ? type : null}
          onCancel={onClose}
          onDone={(c) => {
            onCreated(c);
            onClose();
          }}
        />
      )}
    </Modal>
  );
}
