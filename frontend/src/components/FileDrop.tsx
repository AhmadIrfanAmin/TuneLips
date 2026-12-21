import { useEffect, useId, useMemo, useState, type DragEvent } from "react";

interface FileDropProps {
  label: string;
  hint: string;
  accept: string;
  kind: "video" | "audio";
  file: File | null;
  onChange: (file: File | null) => void;
  disabled?: boolean;
}

/** A file picker with drag-and-drop and a local preview (nothing is uploaded here). */
export function FileDrop({ label, hint, accept, kind, file, onChange, disabled }: FileDropProps) {
  const inputId = useId();
  const [dragging, setDragging] = useState(false);
  // A local object URL for previewing the chosen file; released when the file changes.
  const previewUrl = useMemo(() => (file ? URL.createObjectURL(file) : null), [file]);
  useEffect(
    () => () => {
      if (previewUrl) URL.revokeObjectURL(previewUrl);
    },
    [previewUrl],
  );

  function onDrop(event: DragEvent) {
    event.preventDefault();
    setDragging(false);
    if (disabled) return;
    const dropped = event.dataTransfer.files[0];
    if (dropped) onChange(dropped);
  }

  return (
    <div
      className={`drop ${dragging ? "drop--active" : ""} ${disabled ? "drop--disabled" : ""}`}
      onDragOver={(e) => {
        e.preventDefault();
        if (!disabled) setDragging(true);
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={onDrop}
    >
      <label htmlFor={inputId} className="drop__label">
        <strong>{label}</strong>
        <span className="muted">{file ? file.name : hint}</span>
      </label>
      <input
        id={inputId}
        type="file"
        accept={accept}
        disabled={disabled}
        onChange={(e) => onChange(e.target.files?.[0] ?? null)}
      />
      {previewUrl && kind === "video" && (
        <video className="drop__preview" src={previewUrl} controls muted playsInline />
      )}
      {previewUrl && kind === "audio" && (
        <audio className="drop__preview" src={previewUrl} controls />
      )}
      {file && !disabled && (
        <button type="button" className="button button--ghost" onClick={() => onChange(null)}>
          Remove
        </button>
      )}
    </div>
  );
}
