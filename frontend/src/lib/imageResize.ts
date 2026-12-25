/** Длинная сторона картинки, которую отправляем ИИ (ТЗ «удобство», п. 6). */
export const MAX_IMAGE_SIDE = 1600;

/**
 * Уменьшить картинку перед отправкой: длинная сторона до 1600 px, JPEG.
 * Маленькие картинки и всё, что браузер не смог прочитать, уходят как есть.
 */
export async function shrinkImage(file: File, maxSide = MAX_IMAGE_SIDE): Promise<File> {
  if (!file.type.startsWith("image/") || file.type === "image/gif") return file;
  let bitmap: ImageBitmap;
  try {
    bitmap = await createImageBitmap(file);
  } catch {
    return file;
  }
  const scale = Math.min(1, maxSide / Math.max(bitmap.width, bitmap.height));
  if (scale === 1 && file.size < 1.5 * 1024 * 1024) {
    bitmap.close();
    return file;
  }
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(bitmap.width * scale);
  canvas.height = Math.round(bitmap.height * scale);
  canvas.getContext("2d")?.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  bitmap.close();
  const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.85));
  if (!blob) return file;
  return new File([blob], file.name.replace(/\.\w+$/, "") + ".jpg", { type: "image/jpeg" });
}
