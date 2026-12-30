// Only inert text and decoded raster images are rendered. Never navigate to a file.
export function previewType(name, size) {
  if (!Number.isSafeInteger(size) || size <= 0 || size > 8388608) return "";
  const ext = name.split(".").at(-1).toLowerCase();
  if (["txt", "log", "csv", "md", "json"].includes(ext) && size <= 524288)
    return "text";
  if (["png", "jpg", "jpeg", "webp"].includes(ext)) return "image";
  return "";
}

export function rasterType(b) {
  if ([137, 80, 78, 71, 13, 10, 26, 10].every((v, i) => b[i] === v))
    return "image/png";
  if (b[0] === 255 && b[1] === 216 && b[2] === 255) return "image/jpeg";
  if (
    String.fromCharCode(...b.slice(0, 4)) === "RIFF" &&
    String.fromCharCode(...b.slice(8, 12)) === "WEBP"
  )
    return "image/webp";
  throw new Error("无法识别图片格式");
}
