import { Background, BackgroundVariant } from "@xyflow/react";

/** Сетка холста в стиле логотипа: мелкая клетка и крупная, двигаются вместе со схемой. */
export function CanvasBackground() {
  return (
    <>
      <Background id="minor" variant={BackgroundVariant.Lines} gap={20} color="var(--af-grid-minor)" />
      <Background id="major" variant={BackgroundVariant.Lines} gap={100} color="var(--af-grid-major)" />
    </>
  );
}
